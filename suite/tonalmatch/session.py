"""Session locale, index des sources et bibliothèque de cibles de TonalMatch.

Le premier accès restaure les pistes et les portions depuis un index local.
Les filtres et rendus sont recalculés à la demande. Les cibles sont indépendantes.
"""

from __future__ import annotations

import json
import logging
import math
import re
import shutil
import threading
import unicodedata
import uuid
from functools import wraps
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..core.files import atomic_output
from .analysis import Analysis, Spectrum, analyze_file, blend, composite, compute_eq, verification
from .analysis.eq import DEFAULT_PROFILE, MAX_FILTERS, NAME_TO_KIND, PROFILES
from .analysis.render import apply_eq, gain_for_preview, integrated_loudness, safe_gain, true_peak_db
from .analysis.spectrum import DEFAULT_MODE, MODES

log = logging.getLogger("suite.tonalmatch")

ALLOWED_EXT = (".wav", ".aif", ".aiff", ".flac", ".mp3", ".ogg")
EXT_HINT = "wav, aiff, flac, mp3, ogg"
MEDIA_TYPES = {
    ".wav": "audio/wav", ".aif": "audio/aiff", ".aiff": "audio/aiff",
    ".flac": "audio/flac", ".mp3": "audio/mpeg", ".ogg": "audio/ogg",
}
MAX_FILES = 32          # fichiers déposés simultanément
DEFAULT_RATIO = 3       # grille affichée par défaut : tiers d'octave
EQ_RATIO = 12           # grille de travail de l'égalisation : douzièmes
TARGET_TP_DB = -1.0      # True Peak visé avant tout maximizer


class TonalError(Exception):
    """Erreur de traitement présentée à l’utilisateur."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _serialized(operation):
    """Sérialiser les modifications sans bloquer la consultation du dernier état stable."""
    @wraps(operation)
    def run(self, *args, **kwargs):
        with self._work:
            if operation.__name__ != "clear":
                self._restore()
            return operation(self, *args, **kwargs)
    return run


class TonalSession:
    """Dépôts + analyses (verrou partagé entre les routes et les travaux d'arrière-plan)."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.upload_dir = self.data_dir / "uploads"
        self.targets_dir = self.data_dir / "targets"
        self.eq_dir = self.data_dir / "eq"
        for directory in (self.upload_dir, self.targets_dir, self.eq_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._work = threading.RLock()
        self.analyses: Dict[str, Dict[str, Any]] = {}   # id -> état JSON
        self._spectra: Dict[str, Analysis] = {}          # id -> analyse complète
        self.eq: Optional[dict] = None                   # égalisation en cours
        self._eq_ids: Tuple[Optional[str], Optional[str]] = (None, None)
        self._eq_target: Any = None                      # cible (id ou mélange) si retenue (B3)
        self.mode: str = DEFAULT_MODE                    # mode d'agrégation de la session (B4)

        self._index = self.data_dir / "session.json"
        self._restored = not self._index.exists()
        self._restoring = False

    def _save_index(self, records: dict, mode: str) -> None:
        """Enregistrer les modifications avant de les rendre visibles dans la session."""
        if self._restoring:
            return
        files = [{"id": r["id"], "name": r["name"], "file": r["file"],
                  "source": r.get("source"), "range": r["analysis"].get("range")}
                 for r in records.values()]
        try:
            with atomic_output(self._index) as tmp:
                tmp.write_text(json.dumps({"mode": mode, "files": files}, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            raise TonalError("Enregistrement de la session impossible. Vérifiez l’espace disque et les droits d’écriture.",
                             status=507) from exc

    def _register_analysis(self, record: dict, analysis: Analysis) -> None:
        fid = record["id"]
        with self.lock:
            self._save_index({**self.analyses, fid: record}, self.mode)
            self.analyses[fid] = record
            self._spectra[fid] = analysis

    def _restore(self):
        """Différer l’analyse des fichiers conservés jusqu’à l’ouverture de l’outil."""
        if self._restored:
            return
        with self._work:
            if self._restored or self._restoring:
                return
            self._restoring = True
            try:
                index = json.loads(self._index.read_text(encoding="utf-8"))
                if not isinstance(index, dict) or not isinstance(index.get("files"), list):
                    raise ValueError("Format de session inconnu.")
                if index.get("mode") in MODES and index["mode"] != "range":
                    self.mode = index["mode"]
                for r in index["files"]:
                    try:
                        if not isinstance(r, dict):
                            raise ValueError("Entrée de session incorrecte.")
                        if r.get("source"):
                            self.range_analysis(r["source"], *r["range"])
                            continue
                        fid, name = r["id"], r["file"]
                        if not (re.fullmatch(r"[a-f0-9]{12}", fid) and name in {fid + ext for ext in ALLOWED_EXT}):
                            raise ValueError("Nom de fichier de session incorrect.")
                        path = self.upload_dir / name
                        if not path.is_file() or path.is_symlink():
                            raise ValueError("Fichier audio manquant.")
                        self.register(fid, path, str(r["name"]))
                    except (KeyError, ValueError, TypeError, TonalError) as exc:
                        log.warning("Source non restaurée : %s", exc)
            except (OSError, ValueError, TypeError) as exc:
                log.warning("Index de session illisible : %s", exc)
            finally:
                self._restoring = False
                self._restored = True

    # ------------------------------------------------------------- identifiants
    def new_id(self) -> str:
        return uuid.uuid4().hex[:12]

    # ------------------------------------------------------------- dépôt
    @_serialized
    def register(self, fid: str, path: Path, name: str) -> Dict[str, Any]:
        """Analyse ``path`` et l'ajoute à la session. Lève ``TonalError`` si l'analyse échoue.

        L'analyse utilise le mode courant de la session (B4) : déposer un
        fichier de plus après avoir choisi « Tutti » ne revient pas en
        arrière silencieusement.
        """
        if fid not in self.analyses and sum(not r.get("source") for r in self.analyses.values()) >= MAX_FILES:
            raise TonalError(f"Limite de {MAX_FILES} fichiers atteinte. Videz la session avant un nouvel envoi.")
        mode = self.mode
        try:
            analysis = analyze_file(path, mode=mode)
        except ValueError as exc:
            raise TonalError(f"« {name} » : {exc}") from exc
        except Exception as exc:  # format illisible, tronqué, non audio…
            raise TonalError(f"« {name} » : lecture impossible ({exc}).") from exc
        record = {"id": fid, "name": name, "file": path.name, "analysis": analysis.to_dict(DEFAULT_RATIO)}
        self._register_analysis(record, analysis)
        log.info("Équilibre tonal : « %s » analysé (%d fenêtres utiles, mode « %s »).",
                 name, analysis.frames_used, mode)
        return record

    # ------------------------------------------------------- portions (B4)
    @_serialized
    def range_analysis(self, fid: str, t0: float, t1: float) -> Dict[str, Any]:
        """Analyse restreinte à ``[t0, t1]`` (mode « range ») : nouvelle entrée dérivée.

        Le fichier d'origine reste intact ; la portion devient un élément de
        session à part entière, sélectionnable comme A ou comme B. Deux
        portions se comparent si elles couvrent la même durée (B4).
        """
        with self.lock:
            record = self.analyses.get(fid)
        if record is None:
            raise TonalError("Fichier inconnu dans cette session.")
        if record.get("source"):
            raise TonalError("Choisissez le fichier entier pour créer un extrait.")
        duration = float(record["analysis"]["duration_s"])
        if not (0.0 <= float(t0) < float(t1) <= duration + 1e-6):
            raise TonalError(f"Plage invalide : {float(t0):g}–{float(t1):g} s "
                             f"(le fichier dure {duration:.1f} s).")
        # arrondi à la dixième (pas de l'interface) : deux portions choisies à
        # la même durée se comparent exactement (B4)
        t0 = round(max(0.0, float(t0)), 1)
        t1 = round(min(duration, float(t1)), 1)
        if t1 <= t0:
            raise TonalError(f"Plage trop courte : {float(t0):g}–{float(t1):g} s "
                             f"(arrondi à 0,1 s).")
        pid = f"{fid}-p{int(round(t0 * 10))}-{int(round(t1 * 10))}"
        if pid in self.analyses:
            return self.analyses[pid]
        if sum(bool(r.get("source")) for r in self.analyses.values()) >= MAX_FILES:
            raise TonalError(f"Limite de {MAX_FILES} extraits par session atteinte.")
        path = self.upload_dir / record["file"]
        if not path.exists():
            raise TonalError("Fichier absent du disque.")
        base = re.sub(r"\s*\[[^\]]*s\]$", "", record["name"])     # retire un suffixe de portion
        span = f"{t0:.1f}–{t1:.1f} s".replace(".", ",")
        name = f"{base} [{span}]"
        try:
            analysis = analyze_file(path, mode="range", t0=t0, t1=t1)
        except ValueError as exc:
            raise TonalError(f"« {name} » : {exc}") from exc
        except Exception as exc:
            raise TonalError(f"« {name} » : lecture impossible ({exc}).") from exc
        derived = {"id": pid, "name": name, "file": path.name, "source": fid,
                   "analysis": analysis.to_dict(DEFAULT_RATIO)}
        self._register_analysis(derived, analysis)
        log.info("Portion « %s » : %.1f–%.1f s (%d/%d fenêtres, %.0f %% de l'énergie).",
                 name, t0, t1, analysis.frames_used, analysis.frames_total,
                 100.0 * analysis.energy_share)
        return derived

    @_serialized
    def reanalyze_mode(self, mode: str) -> Dict[str, Any]:
        """Change le mode d'agrégation de la session (C1/B4) et réanalyse les fichiers.

        Les portions déjà créées (mode « range ») gardent leur plage : elles se
        comparent entre elles, pas aux fichiers entiers (règle C2/A2 conservée).
        """
        if mode not in MODES or mode == "range":
            raise TonalError(f"Mode d'agrégation inconnu : {mode!r} "
                             f"(attendu : {', '.join(m for m in MODES if m != 'range')}).")
        with self.lock:
            base = [(fid, r) for fid, r in self.analyses.items() if not r.get("source")]
        updated = {}
        for fid, record in base:
            path = self.upload_dir / record["file"]
            if not path.exists():
                raise TonalError(f"« {record['name']} » : fichier absent du disque.")
            try:
                analysis = analyze_file(path, mode=mode)
            except ValueError as exc:
                raise TonalError(f"« {record['name']} » : {exc}") from exc
            except Exception as exc:
                raise TonalError(f"« {record['name']} » : lecture impossible ({exc}).") from exc
            updated[fid] = ({**record, "analysis": analysis.to_dict(DEFAULT_RATIO)}, analysis)
        with self.lock:
            self._save_index(self.analyses, mode)
            for fid, (record, analysis) in updated.items():
                self.analyses[fid] = record
                self._spectra[fid] = analysis
            self.mode = mode
            self.eq = None
            self._eq_ids = (None, None)
            self._eq_target = None
            self._drop_rendered()
        log.info("Mode %s appliqué à %d fichiers.", mode, len(updated))
        return self.state()

    # ------------------------------------------------------------- état
    def state(self) -> Dict[str, Any]:
        self._restore()
        with self.lock:
            return {
                "files": [dict(r) for r in self.analyses.values()],
                "eq": dict(self.eq) if self.eq else None,
                "formats": list(ALLOWED_EXT),
                "mode": self.mode,
            }

    def spectrum(self, fid: str, ratio: int = DEFAULT_RATIO) -> Dict[str, Any]:
        """Courbe d'un fichier sur une grille donnée (3 = tiers d'octave, 12 = douzièmes)."""
        self._restore()
        with self.lock:
            record = self.analyses.get(fid)
            analysis = self._spectra.get(fid)
        if record is None or analysis is None:
            raise TonalError("Fichier inconnu dans cette session.")
        if ratio not in analysis.bands:
            raise TonalError(f"Grille indisponible : 1/{ratio} d'octave.")
        out = dict(record)
        out["analysis"] = analysis.to_dict(ratio)
        return out

    def audio_path(self, fid: str) -> Tuple[Path, str]:
        self._restore()
        with self.lock:
            record = self.analyses.get(fid)
        if not record:
            raise TonalError("Fichier inconnu dans cette session.")
        path = self.upload_dir / record["file"]
        if not path.exists():
            raise TonalError("Fichier absent du disque.")
        return path, record["name"]

    # ------------------------------------------------------- bibliothèque de cibles (B3)
    @staticmethod
    def _slug(name: str) -> str:
        s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "cible"

    def _target_path(self, tid: str) -> Path:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", str(tid)):
            raise TonalError("Identifiant de cible invalide.")
        path = self.targets_dir / f"{tid}.json"
        if path.is_symlink():
            raise TonalError("Une cible doit être un fichier de la bibliothèque.")
        return path

    def _unique_target_id(self, name: str) -> str:
        base = self._slug(name)[:160]
        n, tid = 1, base
        while self._target_path(tid).exists():
            n += 1
            tid = f"{base}-{n}"
        return tid

    @staticmethod
    def _target_view(spec: Spectrum) -> dict:
        """Cible prête à consommer : métadonnées + courbe et tolérance (grille 1/12)."""
        d = spec.to_dict()
        return {
            "id": spec.id, "name": spec.name, "date": spec.date,
            "mode": spec.mode, "range": list(spec.range_s) if spec.range_s else None,
            "n_tracks": spec.n_tracks, "sources": [dict(s) for s in spec.sources],
            "remarks": spec.remarks,
            "extras": {k: (round(float(v), 2) if v is not None else None)
                       for k, v in (spec.extras or {}).items()},
            "centers": d["centers"], "curve": d["curve_db"],
            "sigma": [round(float(v), 3) for v in spec.sigma_db],
        }

    def list_targets(self) -> List[Dict[str, Any]]:
        """Métadonnées de toutes les cibles enregistrées (fichiers invalides ignorés)."""
        out: List[Dict[str, Any]] = []
        with self.lock:
            paths = sorted(self.targets_dir.glob("*.json"))
        for path in paths:
            try:
                spec = self.load_target(path.stem)
                out.append({
                    "id": path.stem, "name": spec.name, "date": spec.date,
                    "mode": spec.mode, "n_tracks": spec.n_tracks,
                    "sources": [dict(item) for item in spec.sources], "remarks": spec.remarks,
                })
            except (TonalError, TypeError, ValueError):
                log.warning("Cible illisible : %s", path.name)
        return out

    def load_target(self, tid: str) -> Spectrum:
        """Lit ``data/targets/<id>.json`` et reconstruit la cible (B3)."""
        tid = str(tid or "").strip()
        if not tid or tid in (".", "..") or "/" in tid or "\\" in tid:
            raise TonalError("Identifiant de cible invalide.")
        path = self._target_path(tid)
        if not path.exists():
            raise TonalError(f"Cible inconnue : « {tid} ».")
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            spec = Spectrum.from_dict(d)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError) as exc:
            raise TonalError(f"Cible « {tid} » illisible : {exc}") from exc
        spec.id = tid
        return spec

    def target_detail(self, tid: str) -> Dict[str, Any]:
        """Cible complète (métadonnées + courbe affichable)."""
        return self._target_view(self.load_target(tid))

    @_serialized
    def save_target(self, ids: Sequence[str], name: str, remarks: str = "") -> Dict[str, Any]:
        """Enregistre une cible composite à partir de fichiers déjà déposés (B3)."""
        name = str(name or "").strip()
        if not name:
            raise TonalError("Donnez un nom à cette cible.")
        ids = [str(i) for i in (ids or []) if str(i).strip()]
        if not ids:
            raise TonalError("Choisissez au moins un fichier à inclure dans la cible.")
        analyses, sources = [], []
        with self.lock:
            for fid in ids:
                a = self._spectra.get(fid)
                rec = self.analyses.get(fid)
                if a is None or rec is None:
                    raise TonalError(f"Fichier inconnu dans cette session : « {fid} ».")
                analyses.append(a)
                sources.append({"id": fid, "name": rec["name"]})
        try:
            spec = composite(analyses, name=name, sources=sources, remarks=str(remarks or ""))
        except ValueError as exc:
            raise TonalError(str(exc)) from exc
        tid = self._unique_target_id(name)
        spec.id = tid
        path = self._target_path(tid)
        with self.lock, atomic_output(path) as tmp:
            tmp.write_text(json.dumps(spec.to_dict(), ensure_ascii=False, indent=1, allow_nan=False),
                           encoding="utf-8")
        log.info("Cible enregistrée : « %s » (%d piste(s) → %s.json).",
                 name, spec.n_tracks, tid)
        return self.target_detail(tid)

    @_serialized
    def delete_target(self, tid: str) -> str:
        """Supprime une cible de la bibliothèque (les fichiers de session ne sont pas touchés)."""
        spec_id = str(tid or "").strip()
        if not spec_id:
            raise TonalError("Identifiant de cible invalide.")
        path = self._target_path(spec_id)
        if not path.exists():
            raise TonalError(f"Cible inconnue : « {spec_id} ».")
        with self.lock:
            path.unlink()
        log.info("Cible supprimée : %s.", spec_id)
        return spec_id

    @_serialized
    def blend_targets(self, id_a: str, id_b: str, p: float, save: bool = False,
                      name: str = "") -> Dict[str, Any]:
        """Mélange deux cibles enregistrées (``p = 0`` → A, ``p = 1`` → B) — B3."""
        t1, t2 = self.load_target(id_a), self.load_target(id_b)
        try:
            spec = blend(t1, t2, p, name=str(name or ""))
        except ValueError as exc:
            raise TonalError(str(exc)) from exc
        if not save:
            return self._target_view(spec)
        tid = self._unique_target_id(spec.name)
        spec.id = tid
        with self.lock, atomic_output(self._target_path(tid)) as tmp:
            tmp.write_text(json.dumps(spec.to_dict(), ensure_ascii=False, indent=1, allow_nan=False),
                           encoding="utf-8")
        log.info("Mélange de cibles enregistré : %s (%s.json).", spec.name, tid)
        return self.target_detail(tid)

    def resolve_target(self, spec: Any) -> Spectrum:
        """``spec`` : identifiant de cible, ou mélange ``{"blend": [a, b], "p": 0..1}``."""
        if isinstance(spec, str):
            return self.load_target(spec)
        if isinstance(spec, dict):
            ids = spec.get("blend")
            if not isinstance(ids, (list, tuple)) or len(ids) != 2:
                raise TonalError("Mélange de cibles invalide : deux identifiants attendus.")
            try:
                p = float(spec.get("p", 0.5))
            except (TypeError, ValueError) as exc:
                raise TonalError("Le paramètre p du mélange doit être un nombre.") from exc
            try:
                out = blend(self.load_target(str(ids[0])), self.load_target(str(ids[1])), p)
            except ValueError as exc:
                raise TonalError(str(exc)) from exc
            return out
        raise TonalError("Cible invalide : identifiant de cible ou mélange attendu.")

    def _reference(self, b_id: str, target: Any) -> Tuple[Any, Dict[str, Any], Any]:
        """Renvoie ``(référence, métadonnées, spécification)`` — fichier B ou cible (B3)."""
        if target is not None:
            spec = self.resolve_target(target)
            return spec, {"id": spec.id, "name": spec.name, "kind": "target"}, target
        with self.lock:
            b = self._spectra.get(b_id)
            rec = self.analyses.get(b_id)
        if b is None or rec is None:
            raise TonalError("Morceau ou référence inconnu dans cette session.")
        return b, {"id": b_id, "name": rec["name"], "kind": "file"}, None

    # ------------------------------------------------------------- égalisation
    def _analysis(self, fid: str) -> Analysis:
        with self.lock:
            a = self._spectra.get(fid)
        if a is None:
            raise TonalError("Morceau ou référence inconnu dans cette session.")
        return a

    def _pair(self, a_id: str, b_id: str) -> Tuple[Analysis, Analysis]:
        with self.lock:
            a, b = self._spectra.get(a_id), self._spectra.get(b_id)
        if a is None or b is None:
            raise TonalError("Morceau ou référence inconnu dans cette session.")
        if a_id == b_id:
            raise TonalError("Le morceau à corriger et la référence doivent être deux fichiers différents.")
        return a, b

    @_serialized
    def compute(self, a_id: str, b_id: str = "", target: Any = None, seed: Any = None,
                optimize: bool = True, profile: Optional[str] = None,
                strength: float = 1.0) -> Dict[str, Any]:
        """Calcule l'égalisation A → référence (fichier B **ou** cible enregistrée, B3).

        * ``target`` absent : référence = fichier ``b_id`` (comportement antérieur) ;
        * ``target`` = identifiant de cible, ou mélange
          ``{"blend": [id_a, id_b], "p": 0..1}``.
        """
        a = self._analysis(a_id)
        if not math.isfinite(strength) or not 0 <= strength <= 1:
            raise TonalError("La force de correction doit être comprise entre 0 et 1.")
        if profile is not None and (not isinstance(profile, str) or profile not in PROFILES):
            raise TonalError("Profil de correction inconnu.")
        self._check_filters(seed, a.rate)
        if target is None and a_id == b_id:
            raise TonalError("Le morceau à corriger et la référence doivent être deux fichiers différents.")
        ref, meta, spec = self._reference(b_id, target)
        try:
            eq = compute_eq(a, ref, ratio=EQ_RATIO, seed=seed, optimize=optimize,
                            profile=profile or DEFAULT_PROFILE, strength=strength)
        except ValueError as exc:
            raise TonalError(str(exc)) from exc
        return self._store_eq(eq, a_id, meta, spec)

    @staticmethod
    def _check_filters(filters, rate):
        if filters is None:
            return
        if not isinstance(filters, list) or len(filters) > MAX_FILTERS:
            raise TonalError(f"Indiquez une liste de {MAX_FILTERS} filtres maximum.")
        for item in filters:
            if not isinstance(item, dict) or str(item.get("type", "bell")) not in NAME_TO_KIND:
                raise TonalError("Type de filtre non reconnu.")
            try:
                freq, q, gain = float(item["freq"]), float(item["q"]), float(item["gain"])
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise TonalError("Chaque filtre nécessite une fréquence, un gain et un facteur Q.") from exc
            if any(isinstance(item[k], bool) for k in ("freq", "q", "gain")) or not (
                    0 < freq < rate / 2 and 0 < q < math.inf and math.isfinite(gain)):
                raise TonalError("Vérifiez la fréquence, le gain et le facteur Q du filtre.")

    def _store_eq(self, eq: Dict[str, Any], a_id: str, meta: Dict[str, Any],
                  spec: Any = None) -> Dict[str, Any]:
        """Complète un résultat de ``compute_eq`` (identifiants, gain de canal)
        et l'installe comme égalisation courante de la session.

        ``meta`` décrit la référence (``kind`` : ``file`` ou ``target``) ;
        ``spec`` est la spécification de cible retenue (B3), conservée pour que
        ``eval`` et ``verify`` rejouent exactement la même référence.
        """
        a_path, _ = self.audio_path(a_id)
        eq["id"] = self.new_id()
        eq["a"] = {"id": a_id, "name": self.analyses[a_id]["name"]}
        eq["b"] = {"id": meta["id"], "name": meta["name"], "kind": meta["kind"]}
        eq["target"] = spec          # None si référence = fichier B (champ additif B3)
        eq["makeup_gain_db"] = self._makeup_gain(a_path, eq["filters"], eq.get("range"))
        eq["verify"] = None
        with self.lock:
            self.eq = eq
            self._eq_ids = (a_id, meta["id"] if meta["kind"] == "file" else None)
            self._eq_target = spec
            self._drop_rendered()
        log.info("Égalisation calculée : %d filtre(s), résiduel %.2f dB RMS (%s).",
                 eq["stats"]["n_filters"], eq["stats"]["rms_final"], eq["stats"]["reason"])
        return dict(eq)

    def _makeup_gain(self, a_path: Path, filters: list, rng: Optional[list]) -> float:
        """Compenser la différence de niveau sur la plage effectivement sélectionnée."""
        if not filters:
            return 0.0
        with TemporaryDirectory(dir=self.eq_dir) as work:
            filtered = Path(work) / "filtered.wav"
            apply_eq(a_path, filtered, filters, subtype="FLOAT")
            before = integrated_loudness(a_path, bounds=rng)
            after = integrated_loudness(filtered, bounds=rng)
            return round(before - after, 2)

    @_serialized
    def eval(self, filters: Optional[list], eq_id=None) -> Dict[str, Any]:
        """Filtres fournis à la main — ou recherche complète si ``filters`` est absent.

        * ``filters == []`` : **aucune EQ** — courbe plate, métriques de
          l'original, gain de recalage nul, aucune recherche (A4-fix) ;
        * ``filters`` absent (``None``) : même chose que ``compute``
          (recherche complète) ;
        * sinon : évaluation des filtres donnés (optimisation désactivée).
        """
        a_id, b_id = self._eq_ids
        if not a_id:
            raise TonalError("Aucune comparaison en cours : choisissez d'abord A et B.")
        self._check_eq_id(eq_id)
        a = self._analysis(a_id)
        self._check_filters(filters, a.rate)
        ref, meta, spec = self._reference(b_id, self._eq_target)   # fichier B ou cible (B3)
        try:
            eq = compute_eq(a, ref, ratio=EQ_RATIO, profile=self.eq["profile"],
                            strength=self.eq["strength"], seed=filters, optimize=filters is None)
        except (ValueError, KeyError, TypeError) as exc:
            raise TonalError(f"Paramètres d'égalisation invalides : {exc}") from exc
        return self._store_eq(eq, a_id, meta, spec)

    # ------------------------------------------------------------- vérification
    def _check_eq_id(self, eq_id):
        if eq_id is not None and (not self.eq or eq_id != self.eq["id"]):
            raise TonalError("L’égalisation a changé dans un autre onglet. Relancez le calcul.")

    @_serialized
    def verify(self, target_tp_db: float = TARGET_TP_DB, eq_id=None) -> Dict[str, Any]:
        """Applique les filtres au fichier A, ré-analyse le résultat, mesure l'écart réel."""
        self._check_eq_id(eq_id)
        eq = self.eq
        if not eq or not eq.get("filters"):
            raise TonalError("Aucune égalisation à vérifier.")
        a_id, b_id = self._eq_ids
        a_path, _ = self.audio_path(a_id)
        if b_id:
            self._pair(a_id, b_id)      # la référence fichier doit toujours exister ;
        # avec une cible (B3), la courbe de référence vit dans ``eq`` : la
        # vérification reste possible même si la cible est retirée du disque

        if not math.isfinite(target_tp_db) or not -60 <= target_tp_db <= 0:
            raise TonalError("Le plafond de crête doit être compris entre −60 et 0 dBTP.")
        mode = eq.get("mode") or "energy"
        rng = eq.get("range")
        t0, t1 = rng if rng else (None, None)
        with TemporaryDirectory(dir=self.eq_dir) as work:
            raw = Path(work) / "intermediate.wav"
            corrected = Path(work) / "corrected.wav"
            preview_file = Path(work) / "preview.wav"
            # La crête est mesurée avant toute conversion en PCM borné.
            apply_eq(a_path, raw, eq["filters"], subtype="FLOAT")
            safety = min(0.0, safe_gain(target_tp_db, true_peak_db(raw)))
            info = apply_eq(raw, corrected, [], gain_db=safety)
            tp = true_peak_db(corrected)
            if info["clipped_samples"] or tp > target_tp_db + 1e-4:
                raise TonalError("Le rendu dépasse le plafond de crête demandé.")
            try:
                analysis = analyze_file(corrected, mode=mode, t0=t0, t1=t1)
                verify = verification(eq, analysis)
            except ValueError as exc:
                raise TonalError(str(exc)) from exc
            preview = gain_for_preview(a_path, corrected, tp_limit_db=target_tp_db, bounds=rng, peak_db=tp)
            # La préécoute part d'un WAV déjà atténué. La piste du séquenceur
            # part du fichier source filtré, donc les deux gains s'y additionnent.
            preview_gain = preview["preview_gain_db"]
            channel_gain = round(safety + preview_gain, 2)
            apply_eq(corrected, preview_file, [], gain_db=preview_gain)
            verify.update({
                "true_peak_before_db": round(true_peak_db(a_path), 2),
                "true_peak_after_db": round(tp, 2), "target_tp_db": target_tp_db,
                "safety_gain_db": safety, "clipped_samples": info["clipped_samples"],
                "ab": preview, "makeup_gain_db": eq["makeup_gain_db"], "channel_gain_db": channel_gain,
            })
            with self.lock:
                corrected.replace(self.eq_dir / f"corrected_{self.eq['id']}.wav")
                preview_file.replace(self.eq_dir / f"preview_{self.eq['id']}.wav")
                for path in self.eq_dir.glob("solo_corrected_*.wav"):
                    path.unlink(missing_ok=True)
                self.eq = eq = {**eq, "verify": verify}
        log.info("Vérification : correspondance réelle %.1f %% (résiduel %.2f dB RMS).",
                 verify["match"], verify["rms_residual"])
        return dict(eq)

    # ------------------------------------------------------------- fichiers de sortie
    def _drop_rendered(self) -> None:
        for p in self.eq_dir.glob("*.wav"):
            p.unlink(missing_ok=True)

    @_serialized
    def corrected_path(self, eq_id=None) -> Path:
        self._check_eq_id(eq_id)
        if not self.eq or not self.eq.get("verify"):
            raise TonalError("Vérifiez d'abord l'égalisation pour générer le fichier corrigé.")
        path = self.eq_dir / f"corrected_{self.eq['id']}.wav"
        if not path.exists():
            raise TonalError("Fichier corrigé absent du disque : relancez la vérification.")
        return path

    @_serialized
    def preview_path(self, which: str = "b", eq_id=None) -> Tuple[Path, str]:
        self._check_eq_id(eq_id)
        if which not in ("a", "b"):
            raise TonalError("Choisissez la version originale (a) ou corrigée (b).")
        if which == "a":
            a_id, _ = self._eq_ids
            if not a_id:
                raise TonalError("Aucune comparaison en cours.")
            path, name = self.audio_path(a_id)
            return path, name
        if not self.eq or not self.eq.get("verify"):
            raise TonalError("Vérifiez l'égalisation avant l'écoute A/B.")
        path = self.eq_dir / f"preview_{self.eq['id']}.wav"
        if not path.exists():
            raise TonalError("Pré-écoute absente du disque : relancez la vérification.")
        return path, "corrigé"

    # ------------------------------------------------------- solo de bande (B5)
    @_serialized
    def solo_path(self, which: str, f: float, q: float = 1.0, eq_id=None) -> Path:
        """Passe-bande d'écoute autour de ``f`` (B5), **nivelé contre A**.

        * ``which="a"`` : le morceau original (c'est le niveau de référence) ;
        * ``which="b"`` : la référence fichier (refus si B est une cible) ;
        * ``which="corrected"`` : le corrigé vérifié (vérification exigée).

        Les solos de B et du corrigé sont recalés sur le loudness du solo de A
        avec ``render.gain_for_preview`` : la comparaison se fait **à niveau
        égal**, sans jamais dépasser le True Peak cible. Filtrage linéaire
        strict, aucune dynamique — voir ``analysis/solo.py``.
        """
        from .analysis.solo import apply_gain, bandpass_solo, check_band

        self._check_eq_id(eq_id)
        if which not in ("a", "b", "corrected"):
            raise TonalError("Solo invalide : choisissez a, b ou corrected.")
        try:
            f, q = check_band(float(f), float(q))
        except ValueError as exc:
            raise TonalError(str(exc)) from exc
        a_id, b_id = self._eq_ids
        if not a_id:
            raise TonalError("Aucune comparaison en cours : choisissez d'abord A et B.")
        if which == "a":
            src, _ = self.audio_path(a_id)
        elif which == "b":
            if not b_id:
                raise TonalError("La référence est une cible enregistrée : pas de fichier B à isoler.")
            src, _ = self.audio_path(b_id)
        else:
            src = self.corrected_path()          # exige la vérification (B5)
        tag = f"solo_{which}_{self.eq['id']}_{f:g}_{q:g}".replace(".", "p")
        out = self.eq_dir / f"{tag}.wav"
        if out.exists():
            return out
        try:
            with atomic_output(out) as tmp:
                bandpass_solo(src, tmp, f, q)
                if which != "a":
                    ref = self.solo_path("a", f, q)
                    gain = gain_for_preview(ref, tmp)["preview_gain_db"]
                    if gain:
                        apply_gain(tmp, tmp, gain)
        except ValueError as exc:
            raise TonalError(str(exc)) from exc
        return out

    # ------------------------------------------------------------- exports
    @_serialized
    def export(self, fmt: str, eq_id=None) -> Tuple[str, str, str]:
        """Retourne ``(contenu, media_type, nom_de_fichier)``."""
        from .exports import export_csv, export_json, export_logic, export_text

        self._check_eq_id(eq_id)
        if not self.eq or not self.eq.get("filters"):
            raise TonalError("Aucune égalisation à exporter.")
        base = "tonalmatch-eq"
        makers = {
            "txt": (export_text, "text/plain; charset=utf-8", f"{base}.txt"),
            "csv": (export_csv, "text/csv; charset=utf-8", f"{base}.csv"),
            "json": (export_json, "application/json", f"{base}.json"),
            "logic": (export_logic, "text/plain; charset=utf-8", f"{base}-logic.txt"),
        }
        if fmt not in makers:
            raise TonalError(f"Format d'export inconnu : {fmt}")
        fn, media, name = makers[fmt]
        return fn(self.eq), media, name

    # ------------------------------------------------------------- remise à zéro
    @_serialized
    def clear(self) -> int:
        """Vide le dépôt (uploads + analyses) ; renombre les fichiers retirés.

        Les cibles enregistrées dans ``targets/`` (bibliothèque de
        références) ne sont **plus** supprimées : elles ne sont pas des
        fichiers de session (C8).
        """
        with self.lock:
            removed = 0
            if self.upload_dir.exists():
                removed += sum(1 for p in self.upload_dir.rglob("*") if p.is_file())
                shutil.rmtree(self.upload_dir, ignore_errors=True)
            self.upload_dir.mkdir(parents=True, exist_ok=True)
            self.targets_dir.mkdir(parents=True, exist_ok=True)   # conservé tel quel
            self._drop_rendered()
            self.analyses.clear()
            self._spectra.clear()
            self.eq = None
            self._eq_ids = (None, None)
            self._eq_target = None
            self.mode = DEFAULT_MODE
            self._restored = True
            self._index.unlink(missing_ok=True)
            preview = self.data_dir / "preview"
            if preview.is_dir():
                shutil.rmtree(preview)
        if removed:
            log.info("TonalMatch : session vidée (%d fichier(s)).", removed)
        return removed
