"""Routes HTTP de l'application : projet, profils, analyse, exports du rapport.

Une session locale = un projet, un profil courant, un dernier rapport.
Le projet et les profils survivent aux relances ; rien n'est envoyé ailleurs.
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel
from typing import Any, Literal, Optional

from ..core.files import atomic_output
from . import checker, layouts, model, redistribution, report

log = logging.getLogger("suite.stagecal")
HTTP_422 = 422


def _lire_json(path: Path, defaut):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return defaut
    except (OSError, ValueError) as exc:
        raise HTTPException(422, f"Lecture impossible de {path.name}. Vérifiez le fichier avant de poursuivre.") from exc


def _ecrire_json(path: Path, contenu) -> None:
    try:
        with atomic_output(path) as tmp:
            tmp.write_text(json.dumps(contenu, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        raise HTTPException(507, f"Impossible d’enregistrer {path.name}. Vérifiez les droits et l’espace disque.") from exc


def _tolerance_reception(brut_disposition):
    """Tolérance (pans) d'une disposition d'UI : nombre, ou chaîne « 12,5 ».

    Absente → défaut 10,0. Chaîne illisible, booléen, type inattendu ou valeur
    non finie → 422 explicite : la tolérance n'est jamais ignorée en silence.
    Les bornes (0–128) restent appliquées ensuite par profil_depuis_disposition,
    comme pour un nombre transmis directement.
    """
    tol = brut_disposition.get("tolerance")
    if tol is None:
        return 10.0
    if isinstance(tol, bool):
        raise HTTPException(HTTP_422, "tolérance : nombre attendu (reçu un booléen)")
    if not isinstance(tol, (int, float, str)):
        raise HTTPException(HTTP_422, f"tolérance de type inattendu : {type(tol).__name__}")
    if isinstance(tol, str):
        s = tol.strip().replace("−", "-").replace("–", "-").replace(",", ".")
        try:
            n = float(s)
        except ValueError:
            raise HTTPException(HTTP_422, f"tolérance illisible : {tol!r}") from None
    else:
        n = float(tol)
    if not math.isfinite(n):
        raise HTTPException(HTTP_422, "tolérance non finie (NaN ou infini)")
    return round(n, 3)


class ProjetBody(BaseModel):
    projet: Any


class AnalyseBody(BaseModel):
    projet: Optional[dict] = None
    apercu: bool = False
    profil_id: Optional[str] = None
    profil: Optional[Any] = None
    disposition: Optional[Any] = None   # {type, variante, tolerance?} — profil dérivé du fichier


class RedistribBody(BaseModel):
    disposition: Any                    # {type, variante} — obligatoire
    pans_avant: Optional[Any] = None    # {id de piste : {pan, instrument, nom} | pan} avant la modification


class ProfilBody(BaseModel):
    profil: Any


def create_router(data_dir: Path) -> APIRouter:
    router = APIRouter(prefix="/api/stagecal", tags=["stagecal"])
    lock = threading.RLock()

    projet_path = data_dir / "stagecal_projet.json"
    rapport_path = data_dir / "stagecal_rapport.json"
    profils_path = data_dir / "profils.json"
    profil_courant_path = data_dir / "stagecal_profil_actuel.json"

    def catalogue():
        return layouts.load_layouts(user_path=os.environ.get("STAGECAL_ENSEMBLES_USER") or data_dir / "ensembles.json")

    # profils d'exemple : une seule fois, si aucun profil sauvegardé n'existe
    if not profils_path.exists():
        exemples = Path(__file__).resolve().parent / "exemples" / "profils.json"
        if exemples.exists():
            profils_path.parent.mkdir(parents=True, exist_ok=True)
            profils_path.write_text(exemples.read_text(encoding="utf-8"), encoding="utf-8")

    # ---------------------------------------------------------------- projet

    @router.get("/projet")
    def get_projet():
        with lock:
            sauvegarde = _lire_json(projet_path, None)
            if sauvegarde is None:
                return {"projet": None}
            projet = model.parse_projet(sauvegarde)
            choix = sauvegarde.get("disposition")
            if not choix:
                # Compatibilité avec les projets antérieurs à la sauvegarde du choix.
                ancien = _lire_json(rapport_path, {}) or {}
                dispo = ancien.get("disposition") or {}
                if dispo.get("type"):
                    choix = {"type": dispo["type"], "variante": dispo.get("variante"),
                             "tolerance": (ancien.get("profil") or {}).get("tolerance_defaut", 10)}
            return {"projet": projet, "disposition": choix}

    @router.put("/projet")
    def put_projet(body: ProjetBody):
        with lock:
            projet = model.parse_projet(body.projet)  # ErreurDonnees -> 422
            _ecrire_json(projet_path, projet)
            rapport_path.unlink(missing_ok=True)
            return {"projet": projet}

    @router.post("/redistribuer")
    def post_redistribuer(body: RedistribBody):
        """Propositions de pans après ajout/suppression de pistes.

        Ne modifie jamais le projet : l'UI affiche l'aperçu (avant → après,
        écart, raison, conflits de verrous) et seule la validation par l’utilisateur
        enregistre les nouvelles positions dans le projet.
        """
        with lock:
            brut_projet = _lire_json(projet_path, None)
            if brut_projet is None:
                raise HTTPException(409, "aucun projet enregistré : remplir d'abord les pistes")
            projet = model.parse_projet(brut_projet)
            if not isinstance(body.disposition, dict):
                raise HTTPException(HTTP_422, "disposition {type, variante} attendue")
            dispo = _disposition_reception(
                {k: body.disposition.get(k) for k in ("type", "variante")})
            pans_avant = body.pans_avant if isinstance(body.pans_avant, dict) else {}
            return redistribution.redistribuer(projet["pistes"], dispo, pans_avant)

    # ---------------------------------------------------------------- profils

    def _profils() -> dict:
        return _lire_json(profils_path, {"profils": []})

    def _sauver_profils(store: dict) -> None:
        _ecrire_json(profils_path, store)

    @router.get("/profils")
    def list_profils():
        with lock:
            store = _profils()
            return {"profils": [{k: p.get(k) for k in ("id", "nom", "description")} for p in store["profils"]]}

    @router.get("/profils/{profil_id}")
    def get_profil(profil_id: str):
        with lock:
            for p in _profils()["profils"]:
                if p.get("id") == profil_id:
                    return {"profil": p}
            raise HTTPException(404, f"profil « {profil_id} » introuvable")

    @router.put("/profils/{profil_id}")
    def put_profil(profil_id: str, body: ProfilBody):
        """Créer ou remplacer un profil ; l'id de la route fait foi."""
        with lock:
            if not isinstance(body.profil, dict):
                raise HTTPException(HTTP_422, "profil : objet attendu")
            brut = dict(body.profil)
            brut["id"] = profil_id
            profil = _profil_valide(brut)
            store = _profils()
            profils = [p for p in store["profils"] if p.get("id") != profil_id]
            profils.append(profil)
            profils.sort(key=lambda p: str(p.get("id")))
            _sauver_profils({"profils": profils})
            return {"profil": profil}

    @router.delete("/profils/{profil_id}")
    def delete_profil(profil_id: str):
        with lock:
            store = _profils()
            restants = [p for p in store["profils"] if p.get("id") != profil_id]
            if len(restants) == len(store["profils"]):
                raise HTTPException(404, f"profil « {profil_id} » introuvable")
            _sauver_profils({"profils": restants})
            return {"supprime": profil_id}

    def _profil_valide(brut) -> dict:
        from .model import ErreurDonnees
        from .profile import normalize_profil
        try:
            return normalize_profil(brut)
        except ErreurDonnees as exc:
            raise HTTPException(HTTP_422, str(exc)) from exc

    # ------------------------------------------------------------- dispositions

    @router.get("/layouts")
    def list_layouts():
        """Types d'ensemble et leurs variantes (fichiers de disposition fusionnés)."""
        with lock:
            try:
                return layouts.resume(catalogue())
            except layouts.LayoutsError as exc:
                raise HTTPException(500, str(exc)) from exc

    @router.get("/layouts/{type_id}")
    def get_layout(type_id: str, variante: str = None):
        """Instruments (x, y, z, spread_m, players) de la variante choisie.

        Sans variante : default_variant du type. La variante par défaut est
        présélectionnée côté UI ; ici la variante transmise fait foi.
        """
        with lock:
            try:
                disposition = layouts.choisir(type_id, variante, catalogue())
            except layouts.LayoutsError as exc:
                if "inconnu" in str(exc):
                    raise HTTPException(404, str(exc)) from exc
                raise HTTPException(500, str(exc)) from exc
            return {
                "type": disposition["type"],
                "type_label": disposition["type_label"],
                "variante": disposition["variante"],
                "variante_label": disposition["variante_label"],
                "coordinate_system": disposition["coordinate_system"],
                "instruments": disposition["instruments"],
            }

    def _disposition_reception(brut):
        """Choix d'UI {type, variante} revalidé depuis les fichiers de disposition (422 si inconnu)."""
        try:
            return layouts.disposition_demandee(brut, catalogue())
        except layouts.LayoutsError as exc:
            raise HTTPException(HTTP_422, str(exc)) from exc

    # ---------------------------------------------------------------- analyse

    @router.post("/analyse")
    def analyser(body: AnalyseBody, fmt: Optional[Literal["txt", "csv", "json"]] = None):
        """Calcule le plan. Un aperçu ou un téléchargement direct avec fmt ne modifie aucun fichier."""
        with lock:
            disposition = None
            if body.disposition is not None:
                disposition = _disposition_reception(body.disposition)
            brut_projet = body.projet if body.projet is not None else _lire_json(projet_path, None)
            projet = model.parse_projet(brut_projet) if brut_projet is not None else None
            if body.profil is not None:
                if not isinstance(body.profil, dict):
                    raise HTTPException(HTTP_422, "Profil attendu sous forme d’objet.")
                brut = dict(body.profil)
                brut["id"] = brut.get("id") or body.profil_id or "profil_ad_hoc"
                profil = _profil_valide(brut)
            elif body.profil_id:
                profil = _profil_valide(_profil_par_id(body.profil_id))
            elif disposition is not None:
                tolerance = _tolerance_reception(body.disposition)
                pans = redistribution.pans_effectif(projet["pistes"], disposition) if projet else None
                brut_profil, _, _ = layouts.profil_depuis_disposition(
                    disposition["type"], disposition["variante"], tolerance,
                    data=catalogue(), pans_effectif=pans)
                profil = _profil_valide(brut_profil)
            else:
                profil = _lire_json(profil_courant_path, None)
                if profil is None:
                    raise HTTPException(404, "Aucun profil sélectionné.")
            if projet is None:
                raise HTTPException(409, "Aucun projet enregistré. Ajoutez des pistes.")
            rapport = checker.analyze(projet, profil)
            if disposition is not None:
                rapport["disposition"] = disposition
                projet["disposition"] = {"type": disposition["type"], "variante": disposition["variante"],
                                         "tolerance": profil.get("tolerance_defaut", 10)}
            if fmt is not None:
                return _exporter(rapport, fmt)
            if not body.apercu:
                if body.projet is not None or disposition is not None:
                    _ecrire_json(projet_path, projet)
                _ecrire_json(profil_courant_path, profil)
                _ecrire_json(rapport_path, rapport)
                log.info("Scène enregistrée · %d pistes · profil %s", len(projet["pistes"]), profil["id"])
            return rapport

    def _profil_par_id(profil_id: str) -> dict:
        for p in _profils()["profils"]:
            if p.get("id") == profil_id:
                return p
        raise HTTPException(404, f"profil « {profil_id} » introuvable")

    # ---------------------------------------------------------------- rapport

    @router.get("/rapport")
    def get_rapport():
        with lock:
            rapport = _lire_json(rapport_path, None)
            if rapport is None:
                raise HTTPException(404, "Aucun rapport disponible. Lancez une analyse.")
            return rapport

    def _exporter(rapport: dict, fmt: str) -> Response:
        encoder, mime = {
            "txt": (report.to_text, "text/plain; charset=utf-8"),
            "csv": (report.to_csv, "text/csv; charset=utf-8"),
            "json": (report.to_json, "application/json"),
        }[fmt]
        return Response(encoder(rapport), media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="rapport-stage.{fmt}"'})

    @router.get("/rapport.txt", response_class=Response)
    def rapport_txt():
        return _exporter(get_rapport(), "txt")

    @router.get("/rapport.csv", response_class=Response)
    def rapport_csv():
        return _exporter(get_rapport(), "csv")

    @router.get("/rapport.json", response_class=Response)
    def rapport_json():
        return _exporter(get_rapport(), "json")

    # ---------------------------------------------------------------- exemples

    @router.get("/exemples/projet")
    def exemple_projet():
        exemples = Path(__file__).resolve().parent / "exemples" / "projet_exemple.json"
        return Response(exemples.read_bytes(), media_type="application/json")

    return router
