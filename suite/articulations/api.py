"""API HTTP de l'outil Articulations (préfixe ``/api/articulations``).

Référence des routes dans ``docs/wiki/api.md``.

Une session par routeur : un seul fichier MIDI à la fois, protégé par un
verrou. Les octets d'ORIGINE sont conservés (retour possible à tout moment) à
côté de la version de TRAVAIL modifiée par fusion/dispatch. Le dispatch tourne
dans un fil d'arrière-plan (progression, annulation).
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, File, HTTPException, UploadFile
from fastapi.responses import Response

from ..core.files import check_extension, safe_filename
from ..core.midi import MidiError, channel_of, load_midi, write_midi
from ..core import llm
from ..core.prefs import get_store
from . import llm_advisor, naming

REMOVED_SETTINGS = {"tremolo_max_duration_ms"}
from .dispatch_by_articulation import (
    DEFAULTS, LABEL_DEFINITIONS, ROLE_DEFINITIONS, ROLE_PROFILES, SETTINGS_SPEC, Cancelled,
    DispatchOptions, Role, clamp_setting, detect_roles, dispatch_pm, plan_file, resolve_settings,
)
from .merge_tracks_by_name import merge_pm
from .validate_articulations import (
    catalog_instruments, load_bundled_catalog, names_from_json, parse_catalog,
    validate_track_names,
)

MAX_MIDI_BYTES = 50 * 1024 * 1024
MAX_CATALOG_BYTES = 5 * 1024 * 1024
MIDI_EXTENSIONS = (".mid", ".midi", ".smf")
CATALOG_EXTENSIONS = (".rtf", ".txt", ".csv", ".json", ".text")
JOBS_KEEP = 20
JOBS_TTL_S = 3600.0
REVIEW_ITEMS_IN_JOB = 500
EXAMPLE_CONFIG = Path(__file__).with_name("exemple_dispatch_articulation.json")


def _read_upload_sync(upload: UploadFile, max_bytes: int) -> bytes:
    chunks, total = [], 0
    while True:
        chunk = upload.file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(413, f"« {upload.filename} » dépasse la taille maximale "
                                     f"({max_bytes // (1024 * 1024)} Mo).")
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(400, f"« {upload.filename} » est vide.")
    return data


def _global_info(pm) -> Dict[str, Any]:
    times, tempi = pm.get_tempo_changes()
    ts = pm.time_signature_changes[0] if pm.time_signature_changes else None
    return {
        "duree_s": round(pm.get_end_time(), 2),
        "tempo_bpm": round(float(tempi[0]), 1) if len(tempi) else None,
        "changements_tempo": int(len(tempi)),
        "mesure": f"{int(ts.numerator)}/{int(ts.denominator)}" if ts else None,
        "nb_pistes": sum(1 for i in pm.instruments if i.notes or i.control_changes or i.pitch_bends),
        "nb_notes": sum(len(i.notes) for i in pm.instruments),
    }


def _tracks_info(pm, catalog: Optional[Dict[str, List[str]]] = None) -> List[Dict[str, Any]]:
    plans = plan_file(pm, DispatchOptions(catalog=catalog))
    tracks = []
    for inst, plan in zip(pm.instruments, plans):
        vels = [n.velocity for n in inst.notes]
        pitches = [n.pitch for n in inst.notes]
        tracks.append({
            "indice": plan["indice"],
            "nom": plan["nom"] or "(sans nom)",
            "nom_brut": plan["nom_brut"],
            "encodage_repare": plan["nom"] != plan["nom_brut"],
            "base": plan["base"],
            "articulation": plan["articulation"] or None,
            "already_articulated": plan["already_articulated"],
            "batterie": naming.is_percussion(plan["nom"], inst.is_drum),
            "programme": int(inst.program),
            "canal": channel_of(inst),
            "notes": len(inst.notes),
            "vel_min": min(vels) if vels else None,
            "vel_max": max(vels) if vels else None,
            "pitch_min": min(pitches) if pitches else None,
            "pitch_max": max(pitches) if pitches else None,
            "cc": sorted({c.number for c in inst.control_changes}),
            "nb_cc": len(inst.control_changes),
            "duree_s": round(max((n.end for n in inst.notes), default=0.0), 2),
            "dispatch_prevu": plan["action"] == "dispatch",
            "raison_conservation": plan["raison"],
            "sorties_prevues": list(plan["sorties"].values()),
        })
    return tracks


def _recommended_mode(tracks: List[Dict[str, Any]]) -> Dict[str, Any]:
    melodic = [t for t in tracks if t["notes"] and not t["batterie"]]
    articulated = [t for t in melodic if t["already_articulated"]]
    mode = "valider" if melodic and len(articulated) * 2 >= len(melodic) else "dispatcher"
    return {"mode_recommande": mode, "nb_pistes_articulees": len(articulated),
            "nb_pistes_melodiques": len(melodic)}


class _Session:
    """État d'une session (un fichier). Toujours manipulé sous ``lock``."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.reglages: Dict[str, Any] = {}
        # profils de rôle : réglage global (onglet Réglages), conservé d'un fichier à l'autre
        self.role_profiles: Dict[str, List[str]] = {}
        self.catalog_names: Optional[List[str]] = None
        self.catalog_file: Optional[str] = None
        self.reset_file()
        store = get_store()
        if store is not None:
            saved = store.get("articulations")
            for key, value in (saved.get("reglages") or {}).items():
                try:
                    self.reglages[key] = clamp_setting(key, value)
                except ValueError:
                    continue
            self.role_profiles = {r: list(a) for r, a in (saved.get("role_profiles") or {}).items()
                                  if r in ROLE_DEFINITIONS and isinstance(a, list) and a}

    def persist(self) -> None:
        """Enregistre réglages et profils dans les préférences (s'il y a une application)."""
        store = get_store()
        if store is not None:
            store.update("articulations", {"reglages": dict(self.reglages), "role_profiles": dict(self.role_profiles)})

    def reset_file(self) -> None:
        self.generation = uuid.uuid4().hex
        self.original: Optional[bytes] = None
        self.working: Optional[bytes] = None
        self.name: Optional[str] = None
        self.roles: Dict[str, str] = {}
        self.last_report: List[dict] = []
        self.last_summary: Optional[dict] = None
        self.history: List[Dict[str, Any]] = []

    def catalog(self) -> Optional[Dict[str, List[str]]]:
        return catalog_instruments(self.catalog_names) if self.catalog_names else None

    def check_revision(self, revision: Optional[str]) -> None:
        if revision is not None and revision != self.generation:
            raise HTTPException(409, "Le MIDI a changé dans un autre onglet. Rechargez la page.")

    def require_file(self) -> bytes:
        if not self.working:
            raise HTTPException(400, "Aucun fichier MIDI chargé. Déposez un fichier pour commencer.")
        return self.working


def _load(data: bytes):
    try:
        return load_midi(data)
    except MidiError as exc:
        raise HTTPException(400, str(exc)) from exc


def _download_name(name: Optional[str]) -> str:
    stem = Path(safe_filename(name or "fichier.mid", "fichier.mid")).stem or "fichier"
    if stem.lower().endswith("_articulations"):
        stem = stem[: -len("_articulations")]
    return f"{stem}_articulations.mid"


def create_router(data_dir: Path) -> APIRouter:
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    router = APIRouter(prefix="/api/articulations", tags=["articulations"])
    session = _Session()
    jobs: Dict[str, Dict[str, Any]] = {}
    jobs_lock = threading.RLock()

    # ------------------------------------------------------------------ jobs
    def purge_jobs() -> None:
        now = time.time()
        with jobs_lock:
            finished = sorted((j for j in jobs.values() if j["finished_at"] is not None),
                              key=lambda j: j["finished_at"])
            for j in finished:
                if now - j["finished_at"] > JOBS_TTL_S:
                    jobs.pop(j["id"], None)
            finished = [j for j in finished if j["id"] in jobs]
            for j in finished[:max(0, len(finished) - JOBS_KEEP)]:
                jobs.pop(j["id"], None)

    def finish(job: Dict[str, Any], status: str, **fields: Any) -> None:
        with jobs_lock:
            job.update(status=status, finished_at=time.time(), **fields)

    def run_job(job, data, opts) -> None:
        try:
            with jobs_lock:
                if job["cancel"].is_set():
                    raise Cancelled()
                job["status"] = "running"
            curves_note = None
            if opts.use_curves and not llm.feature_enabled("articulations"):
                opts.use_curves = False
                curves_note = "Les courbes de l’assistant sont désactivées dans les réglages."
            if opts.use_curves:
                status = llm.status()
                if not status.get("ok") or not status.get("model_available", True):
                    opts.use_curves = False
                    curves_note = "Assistant indisponible. Tri effectué sans courbes générées."
            if job["cancel"].is_set():
                raise Cancelled()
            pm = load_midi(data)

            def progress(done: int, total: int, current: str) -> None:
                with jobs_lock:
                    job["progress"] = {"done": done, "total": total, "current": current}

            result = dispatch_pm(pm, opts, progress=progress, cancelled=job["cancel"].is_set)
            dry_run = job["dry_run"]
            if job["cancel"].is_set():
                raise Cancelled()
            out_bytes = None if dry_run else write_midi(pm)
            review = [r for r in result["report"] if r["needs_review"]]
            payload = {
                "dry_run": dry_run,
                "pistes_avant": result["pistes_avant"],
                "pistes_apres": result["pistes_apres"],
                "instruments_dispatches": result["instruments_dispatches"],
                "log": result["log"],
                "plan": result["plan"],
                "resume": result["resume"],
                "review_items": review[:REVIEW_ITEMS_IN_JOB],
                "review_total": len(review),
                "pistes": _tracks_info(pm, opts.catalog),
                "global": _global_info(pm),
                "telechargement_modifie": not dry_run,
                "courbes": result.get("courbes"),
            }
            cs = result.get("courbes")
            if cs and cs["phrases"] and cs["ia"] < cs["phrases"]:
                curves_note = (f"Courbes IA : {cs['ia']} phrase(s) sur {cs['phrases']} proposées par le modèle, "
                               "les autres en courbes plates (réponse absente ou illisible, voir le Journal).")
            if curves_note:
                payload["avertissement_courbes"] = curves_note
            # Le dernier contrôle et la publication sont indivisibles face à une annulation.
            with session.lock, jobs_lock:
                if job["cancel"].is_set():
                    raise Cancelled()
                if session.generation != job["revision"]:
                    finish(job, "error", error="Le MIDI a changé pendant le tri. Le résultat a été écarté.")
                    return
                session.last_report = result["report"]
                session.last_summary = {**result["resume"], "dry_run": dry_run}
                if not dry_run:
                    session.working = out_bytes
                    session.generation = uuid.uuid4().hex
                    session.history.append({"operation": "dispatch", "pistes_avant": result["pistes_avant"],
                                            "pistes_apres": result["pistes_apres"]})
                payload["revision"] = session.generation
                finish(job, "done", result=payload)
        except Cancelled:
            finish(job, "cancelled")
        except HTTPException as exc:
            finish(job, "error", error=str(exc.detail))
        except Exception as exc:  # erreur inattendue : remontée à l'interface, pas de plantage du fil
            finish(job, "error", error=f"Erreur pendant le tri. {exc}")

    # -------------------------------------------------------------- lecture
    @router.get("/spec")
    def spec() -> dict:
        return {
            "reglages": SETTINGS_SPEC,
            "articulations": [{"label": k, **v} for k, v in LABEL_DEFINITIONS.items()],
            "roles": [{"role": k, **v} for k, v in ROLE_DEFINITIONS.items()],
            "vocabulaire_noms": sorted(naming.ARTICULATION_WORDS),
            "limites": {"midi_max_mo": MAX_MIDI_BYTES // (1024 * 1024),
                        "catalogue_max_mo": MAX_CATALOG_BYTES // (1024 * 1024),
                        "extensions_midi": list(MIDI_EXTENSIONS),
                        "extensions_catalogue": list(CATALOG_EXTENSIONS)},
        }

    @router.get("/etat")
    def state() -> dict:
        with session.lock:
            with jobs_lock:
                running = [j["id"] for j in jobs.values() if j["revision"] == session.generation
                           and j["status"] in ("queued", "running", "cancelling")]
            return {
                "revision": session.generation,
                "fichier_charge": session.working is not None,
                "nom": session.name,
                "modifie": session.working is not None and session.working != session.original,
                "historique": list(session.history),
                "catalogue_charge": session.catalog_names is not None,
                "catalogue_fichier": session.catalog_file,
                "jobs_en_cours": running,
            }

    @router.get("/catalogue")
    def get_catalogue() -> dict:
        with session.lock:
            return {"exemple": load_bundled_catalog(), "charge": session.catalog_names,
                    "fichier": session.catalog_file}

    @router.get("/dispatch-config")
    def get_dispatch_config() -> dict:
        with open(EXAMPLE_CONFIG, "r", encoding="utf-8") as fh:
            return json.load(fh)

    # -------------------------------------------------------------- fichier
    @router.post("/upload")
    def upload(file: UploadFile = File(...)) -> dict:
        name = safe_filename(file.filename, "fichier.mid")
        check_extension(name, MIDI_EXTENSIONS)
        data = _read_upload_sync(file, MAX_MIDI_BYTES)
        pm = _load(data)
        with session.lock:
            with jobs_lock:
                for job in jobs.values():
                    if job["finished_at"] is None:
                        job["cancel"].set()
            session.reset_file()
            session.original = data
            session.working = data
            session.name = name
            revision = session.generation
            catalog = session.catalog()
        tracks = _tracks_info(pm, catalog)
        return {"revision": revision, "nom": name, "global": _global_info(pm), "pistes": tracks, **_recommended_mode(tracks)}

    @router.get("/pistes")
    def current_tracks(revision: Optional[str] = None) -> dict:
        """Pistes du fichier de travail (lecture seule), plan recalculé avec le catalogue courant."""
        with session.lock:
            session.check_revision(revision)
            if session.working is None:
                raise HTTPException(400, "Aucun fichier MIDI chargé.")
            data, catalog, name = session.working, session.catalog(), session.name
            revision = session.generation
        pm = _load(data)
        tracks = _tracks_info(pm, catalog)
        return {"revision": revision, "nom": name, "global": _global_info(pm), "pistes": tracks, **_recommended_mode(tracks)}

    @router.post("/revert")
    def revert(revision: Optional[str] = None) -> dict:
        with session.lock:
            session.check_revision(revision)
            if session.original is None:
                raise HTTPException(400, "Aucun fichier MIDI chargé.")
            session.working = session.original
            revision = session.generation = uuid.uuid4().hex
            session.last_report = []
            session.last_summary = None
            session.history.append({"operation": "retour_original"})
            data, catalog = session.working, session.catalog()
        pm = _load(data)
        return {"ok": True, "revision": revision, "global": _global_info(pm), "pistes": _tracks_info(pm, catalog)}

    @router.get("/download")
    def download(original: bool = False, revision: Optional[str] = None) -> Response:
        with session.lock:
            session.check_revision(revision)
            data = session.original if original else session.working
            name = session.name
        if not data:
            raise HTTPException(400, "Aucun fichier MIDI chargé.")
        filename = _download_name(name) if not original else safe_filename(name, "fichier.mid")
        ascii_name = filename.encode("ascii", "replace").decode("ascii").replace("?", "_")
        disposition = f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"
        return Response(content=data, media_type="audio/midi",
                        headers={"Content-Disposition": disposition})

    @router.post("/merge")
    def merge(revision: Optional[str] = None) -> dict:
        with session.lock:
            session.check_revision(revision)
            data = session.require_file()
            generation = session.generation
            catalog = session.catalog()
        pm = _load(data)
        stats = merge_pm(pm)
        out = write_midi(pm) if stats["fusions"] else data  # rien à fusionner : fichier inchangé
        with session.lock:
            if session.generation != generation:
                raise HTTPException(409, "Le fichier a changé pendant la fusion. Relancez la fusion.")
            if stats["fusions"]:
                session.last_report = []
                session.last_summary = None
                session.generation = uuid.uuid4().hex
            revision = session.generation
            session.working = out
            session.history.append({"operation": "fusion", "pistes_avant": stats["pistes_avant"],
                                    "pistes_apres": stats["pistes_apres"]})
        return {**stats, "revision": revision, "pistes": _tracks_info(pm, catalog), "global": _global_info(pm)}

    # ------------------------------------------------------------ catalogue
    @router.post("/upload-articulations")
    def upload_articulations(file: UploadFile = File(...)) -> dict:
        name = safe_filename(file.filename, "catalogue.txt")
        check_extension(name, CATALOG_EXTENSIONS)
        data = _read_upload_sync(file, MAX_CATALOG_BYTES)
        try:
            names = parse_catalog(data, name)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if not names:
            raise HTTPException(422, "Aucun nom d'instrument ou d'articulation trouvé dans ce fichier.")
        with session.lock:
            session.catalog_names = names
            session.catalog_file = name
        return {"ok": True, "nom": name, "noms": names, "nb_noms": len(names),
                "instruments": catalog_instruments(names), "nb_instruments": len(catalog_instruments(names))}

    @router.get("/articulations")
    def get_articulations() -> dict:
        with session.lock:
            names = session.catalog_names
            return {"loaded": names is not None, "nom": session.catalog_file, "noms": names or [],
                    "instruments": catalog_instruments(names) if names else {}}

    @router.delete("/articulations")
    def clear_articulations() -> dict:
        with session.lock:
            session.catalog_names = None
            session.catalog_file = None
        return {"ok": True}

    # ------------------------------------------------------- rôles/réglages
    def roles_payload() -> dict:
        defaults = {r.value: list(p.articulations) for r, p in ROLE_PROFILES.items()
                    if r not in (Role.AUTO, Role.AMBIGUOUS)}
        return {"available_roles": ROLE_DEFINITIONS, "assigned_roles": dict(session.roles),
                "role_profiles": {**defaults, **session.role_profiles}, "role_profiles_defaut": defaults}

    @router.get("/roles")
    def get_roles() -> dict:
        with session.lock:
            return roles_payload()

    @router.post("/roles")
    def set_roles(body: dict = Body(default={}), revision: Optional[str] = None) -> dict:
        roles = body.get("roles", {})
        profiles = body.get("role_profiles", {})
        if not isinstance(roles, dict) or not isinstance(profiles, dict):
            raise HTTPException(422, "« roles » et « role_profiles » doivent être des objets.")
        bad = sorted({str(v) for v in roles.values() if not isinstance(v, str) or v not in ROLE_DEFINITIONS})
        if bad:
            raise HTTPException(422, f"Rôle(s) inconnu(s) : {', '.join(bad)}.")
        clean_profiles = {}
        for role, arts in profiles.items():
            if role not in ROLE_DEFINITIONS or not isinstance(arts, list):
                raise HTTPException(422, f"Profil de rôle invalide : « {role} ».")
            unknown = [a for a in arts if not isinstance(a, str) or a not in naming.LABELS]
            if unknown:
                raise HTTPException(422, f"Articulation(s) inconnue(s) pour « {role} » : {', '.join(map(str, unknown))}.")
            if not arts:
                raise HTTPException(422, f"Le rôle « {ROLE_DEFINITIONS[role]['label']} » doit garder au moins une articulation.")
            clean_profiles[role] = list(arts)
        with session.lock:
            session.check_revision(revision)
            # fusion : modifier un rôle ou un profil ne doit pas effacer les autres.
            # « replace: true » remplace l'ensemble des rôles (application d'une suggestion).
            if body.get("replace"):
                session.roles = {}
            for name, role in roles.items():
                if role == "auto":
                    session.roles.pop(str(name), None)
                else:
                    session.roles[str(name)] = str(role)
            if clean_profiles:
                session.role_profiles = {**(session.role_profiles or {}), **clean_profiles}
                session.persist()
            return {"ok": True, **roles_payload()}

    @router.get("/roles/detection")
    def roles_detection(force: bool = False, revision: Optional[str] = None) -> dict:
        """Rôles que le dispatch utiliserait (détection automatique ou choix manuel), sans rien modifier."""
        with session.lock:
            session.check_revision(revision)
            if session.working is None:
                raise HTTPException(400, "Aucun fichier MIDI chargé.")
            data, catalog = session.working, session.catalog()
            opts = DispatchOptions(catalog=catalog, roles=dict(session.roles), force_articulated=force,
                                   reglages=dict(session.reglages))
        result = detect_roles(_load(data), opts)
        return {"mode": result["mode"], "pistes": {str(k): v for k, v in result["pistes"].items()}}

    @router.delete("/roles/profiles")
    def reset_role_profiles() -> dict:
        with session.lock:
            session.role_profiles = {}
            session.persist()
            return {"ok": True, **roles_payload()}

    def reglages_payload() -> dict:
        values, sources = resolve_settings(None, session.reglages)
        return {"valeurs": values, "saisis": dict(session.reglages), "defauts": dict(DEFAULTS),
                "provenance": sources}

    @router.get("/reglages")
    def get_reglages() -> dict:
        with session.lock:
            return reglages_payload()

    @router.post("/reglages")
    def set_reglages(body: dict = Body(default={})) -> dict:
        updates = {}
        for key, value in body.items():
            if key in REMOVED_SETTINGS:      # réglage retiré : ancien état enregistré, ignoré
                continue
            if value is None:
                updates[key] = None
                continue
            try:
                updates[key] = clamp_setting(key, value)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        with session.lock:
            for key, value in updates.items():
                if value is None:
                    session.reglages.pop(key, None)
                else:
                    session.reglages[key] = value
            session.persist()
            return {"ok": True, **reglages_payload()}

    @router.delete("/reglages")
    def reset_reglages() -> dict:
        with session.lock:
            session.reglages = {}
            session.persist()
            return {"ok": True, **reglages_payload()}

    # -------------------------------------------------------------- dispatch
    @router.post("/dispatch")
    def start_dispatch(body: dict = Body(default={}), revision: Optional[str] = None) -> dict:
        config = body.get("config", {})
        if not isinstance(config, dict) or not isinstance(config.get("instruments", {}), dict):
            raise HTTPException(422, "« config.instruments » doit être un objet {nom de piste: réglages}.")
        tracks = body.get("pistes")
        if tracks is not None and (not isinstance(tracks, list) or any(type(i) is not int or i < 0 for i in tracks)):
            raise HTTPException(422, "Les indices des pistes doivent être des entiers positifs ou nuls.")
        if any(type(body.get(k, False)) is not bool for k in ("use_curves", "dry_run", "force_articulated")):
            raise HTTPException(422, "Les options du tri doivent être des booléens.")
        purge_jobs()
        job = {"id": str(uuid.uuid4()), "status": "queued", "progress": {"done": 0, "total": 0, "current": None},
               "result": None, "error": None, "created_at": time.time(), "finished_at": None,
               "cancel": threading.Event(), "dry_run": bool(body.get("dry_run", False))}
        with session.lock, jobs_lock:
            session.check_revision(revision)
            data = session.require_file()
            job["revision"] = session.generation
            for other in jobs.values():
                if other["finished_at"] is not None or other["revision"] != session.generation:
                    continue
                if not other["dry_run"]:
                    raise HTTPException(409, "Un tri est déjà en cours pour ce fichier.")
                other["cancel"].set()
            opts = DispatchOptions(
                instruments_cfg=dict(config.get("instruments", {})),
                roles=dict(session.roles),
                role_profiles=dict(session.role_profiles),
                reglages=dict(session.reglages),
                catalog=session.catalog(),
                force_articulated=body.get("force_articulated", False),
                use_curves=body.get("use_curves", False) and not job["dry_run"],
                tracks=tracks,
            )
            jobs[job["id"]] = job
        try:
            threading.Thread(target=run_job, args=(job, data, opts), daemon=True, name="articulations").start()
        except RuntimeError as exc:
            finish(job, "error", error="Impossible de lancer le tri.")
            raise HTTPException(503, "Impossible de lancer le tri. Réessayez.") from exc
        return {"job_id": job["id"]}

    @router.get("/dispatch/status/{job_id}")
    def dispatch_status(job_id: str) -> dict:
        with jobs_lock:
            job = jobs.get(job_id)
            if job is None:
                raise HTTPException(404, "Tâche introuvable (terminée depuis longtemps ou serveur redémarré).")
            return {"job_id": job_id, "status": job["status"], "dry_run": job["dry_run"],
                    "progress": dict(job["progress"]), "result": job["result"], "error": job["error"]}

    @router.post("/dispatch/cancel/{job_id}")
    def dispatch_cancel(job_id: str) -> dict:
        with jobs_lock:
            job = jobs.get(job_id)
            if job is None:
                raise HTTPException(404, "Tâche introuvable.")
            if job["status"] not in ("queued", "running"):
                raise HTTPException(409, f"Tâche à l'état « {job['status']} » : annulation impossible.")
            job["cancel"].set()
            job["status"] = "cancelling"
        return {"ok": True}

    @router.get("/rapport")
    def rapport(review_only: bool = False, instrument: Optional[str] = None,
                offset: int = 0, limit: int = 0, revision: Optional[str] = None) -> dict:
        with session.lock:
            session.check_revision(revision)
            report = list(session.last_report)
            summary = session.last_summary
        review = [r for r in report if r["needs_review"]]
        details = review if review_only else report
        if instrument:
            details = [r for r in details if r["instrument"] == instrument]
        total = len(details)
        details = details[max(0, offset):]
        if limit > 0:
            details = details[:limit]
        return {"total_notes": len(report), "needs_review": len(review),
                "auto_classified": len(report) - len(review), "resume": summary,
                "total_filtre": total, "details": details}

    # ------------------------------------------------------------ validation
    @router.post("/validate")
    def validate(body: dict = Body(default={}), revision: Optional[str] = None) -> dict:
        with session.lock:
            session.check_revision(revision)
            data = session.require_file()
            loaded = session.catalog_names
        catalog_list = body.get("catalogue")
        if catalog_list is not None:
            try:
                catalog, source = names_from_json(catalog_list), "corps"
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        elif body.get("source") == "exemple" or not loaded:
            catalog, source = load_bundled_catalog(), "exemple"
        else:
            catalog, source = loaded, "fichier"
        pm = _load(data)
        return {**validate_track_names([i.name for i in pm.instruments], catalog), "source_catalogue": source}

    # ------------------------------------------------------------------- IA
    @router.post("/ia/profil")
    def ia_profil(body: dict = Body(default={}), revision: Optional[str] = None) -> dict:
        with session.lock:
            session.check_revision(revision)
            data = session.require_file()
            catalog = session.catalog()
            reglages = dict(session.reglages)
        pm = _load(data)
        if not llm.feature_enabled("articulations"):
            result = llm_advisor.heuristic_profile(pm, catalog, reglages)
            result["avertissement"] = "L’assistant est désactivé. La proposition provient des règles locales."
            return result
        return llm_advisor.suggest_profile(pm, intention=str(body.get("intention") or "")[:4000],
                                           catalog=catalog, reglages=reglages)

    @router.get("/ia/profil-technique")
    def ia_profil_technique() -> dict:
        with session.lock:
            data = session.require_file()
        return llm_advisor.extract_features(_load(data))

    return router
