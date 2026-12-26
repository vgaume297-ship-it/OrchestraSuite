"""Routes HTTP du Humanizer (préfixe /api/humanizer). Référence dans docs/wiki/api.md."""

from __future__ import annotations

import base64
import io
import logging
import os
import random
import threading
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote
from uuid import uuid4

import pretty_midi
from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ..core import llm
from ..core.files import check_extension, read_upload, safe_filename
from . import humanize_midi as engine
from .curve_generation import generate_curves_for_all_tracks, pick_reference_track
from .grouping import describe_groups, group_label
from .llm_advisor import extract_features, request_ai_profile
from .midi_io import (
    MidiValidationError,
    capture_original,
    display_name,
    sanitize_for_daw,
    validate_bytes,
    write_midi,
)
from .param_spec import DEFAULTS, MAX_UPLOAD_BYTES, PARAM_SPEC, coerce_one, sanitize_block, ui_spec

log = logging.getLogger("suite.humanizer")

MIDI_EXTENSIONS = (".mid", ".midi")
MAX_PROMPT_CHARS = 2000


# ---------------------------------------------------------------------------
# État (un fichier chargé par routeur)
# ---------------------------------------------------------------------------


@dataclass
class LoadedFile:
    name: str
    data: bytes
    pm: pretty_midi.PrettyMIDI  # Chaque humanisation relit une copie fraîche.
    source_id: str = field(default_factory=lambda: uuid4().hex)


class HumanizerState:
    """État mono-utilisateur, protégé par un verrou."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._file: Optional[LoadedFile] = None
        self._result: Optional[Tuple[str, bytes]] = None

    def load(self, data: bytes, name: str) -> LoadedFile:
        pm = _parse_midi(data)
        if not any(inst.notes for inst in pm.instruments):
            raise HTTPException(400, f"« {name} » ne contient aucune note à humaniser.")
        loaded = LoadedFile(name=name, data=data, pm=pm)
        with self._lock:
            self._file = loaded
            self._result = None
        log.info("Humanizer : fichier chargé %s (%d pistes)", name, len(pm.instruments))
        return loaded

    def current(self, source_id: Optional[str] = None) -> LoadedFile:
        with self._lock:
            if self._file is None:
                raise HTTPException(400, "Aucun fichier MIDI chargé : déposez d'abord un fichier.")
            if source_id is not None and source_id != self._file.source_id:
                raise HTTPException(409, "Un autre fichier a été chargé. Actualisez la page.")
            return self._file

    def peek(self) -> Optional[LoadedFile]:
        with self._lock:
            return self._file

    def set_result(self, name: str, data: bytes, source: LoadedFile) -> None:
        with self._lock:
            if self._file is not source:
                raise HTTPException(409, "Le fichier a changé pendant le calcul. Relancez l’humanisation.")
            self._result = (name, data)

    def result(self) -> Tuple[str, bytes]:
        with self._lock:
            if self._result is None:
                raise HTTPException(404, "Aucun résultat : lancez d'abord une humanisation.")
            return self._result


def _parse_midi(data: bytes) -> pretty_midi.PrettyMIDI:
    try:
        return pretty_midi.PrettyMIDI(io.BytesIO(data))
    except Exception as exc:  # pretty_midi/mido lèvent des exceptions variées
        raise HTTPException(400, "Fichier MIDI invalide. Vérifiez que le fichier est complet ou exportez de nouveau la partition au format MIDI.") from exc


# ---------------------------------------------------------------------------
# Modèles de requête
# ---------------------------------------------------------------------------


class SourceRequest(BaseModel):
    source_id: Optional[str] = None


class HumanizeRequest(SourceRequest):
    config: Dict[str, Any] = Field(default_factory=dict)
    seed: Optional[Any] = None
    curve_data: Optional[List[Any]] = None


class AiProfileRequest(SourceRequest):
    prompt: str = ""


class CurvesRequest(SourceRequest):
    method: str = "heuristic"
    max_phrases: Optional[int] = None
    phrase_seconds: Optional[float] = None


# ---------------------------------------------------------------------------
# Descriptions renvoyées à l'interface
# ---------------------------------------------------------------------------


def _track_name(inst: pretty_midi.Instrument) -> str:
    return display_name(inst.name) or pretty_midi.program_to_instrument_name(inst.program) or "(sans nom)"


def tracks_info(pm: pretty_midi.PrettyMIDI) -> List[Dict[str, Any]]:
    tracks: List[Dict[str, Any]] = []
    for i, inst in enumerate(pm.instruments):
        vels = [n.velocity for n in inst.notes]
        pitches = [n.pitch for n in inst.notes]
        tracks.append({
            "indice": i,
            "nom": _track_name(inst),
            "batterie": inst.is_drum,
            "programme": int(inst.program),
            "notes": len(inst.notes),
            "vel_min": min(vels) if vels else None,
            "vel_max": max(vels) if vels else None,
            "pitch_min": min(pitches) if pitches else None,
            "pitch_max": max(pitches) if pitches else None,
            "cc": sorted({c.number for c in inst.control_changes}),
            "debut_s": round(min((n.start for n in inst.notes), default=0.0), 3),
            "duree_s": round(max((n.end for n in inst.notes), default=0.0), 2),
        })
    return tracks


def global_info(pm: pretty_midi.PrettyMIDI) -> Dict[str, Any]:
    _times, tempi = pm.get_tempo_changes()
    ts = None
    if pm.time_signature_changes:
        t0 = pm.time_signature_changes[0]
        ts = f"{int(t0.numerator)}/{int(t0.denominator)}"
    return {
        "duree_s": round(pm.get_end_time(), 2),
        "tempo_bpm": round(float(tempi[0]), 2) if len(tempi) else None,
        "changements_tempo": int(len(tempi)),
        "mesure": ts,
        "resolution": int(pm.resolution),
        "nb_pistes": len(pm.instruments),
        "nb_notes": sum(len(i.notes) for i in pm.instruments),
    }


def _file_payload(loaded: LoadedFile) -> Dict[str, Any]:
    return {"nom": loaded.name, "source_id": loaded.source_id, "global": global_info(loaded.pm), "pistes": tracks_info(loaded.pm),
            "groupes": describe_groups(loaded.pm.instruments, _track_name)}


def _parse_seed(value: Any, fixes: List[str]) -> int:
    if value is None or (isinstance(value, str) and not value.strip()):
        return random.randint(0, 999_999)
    try:
        return int(round(float(value)))
    except (TypeError, ValueError, OverflowError):
        fixes.append(f"graine illisible ({value!r}) : graine aléatoire utilisée")
        return random.randint(0, 999_999)


def _output_name(name: str) -> str:
    stem = os.path.splitext(safe_filename(name, "fichier.mid"))[0]
    return f"{stem}_humanise.mid"


# ---------------------------------------------------------------------------
# Routeur
# ---------------------------------------------------------------------------


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/humanizer", tags=["humanizer"])
    state = HumanizerState()

    @router.get("/spec")
    def spec() -> Dict[str, Any]:
        out = ui_spec()
        out["defaults"] = DEFAULTS
        return out

    @router.get("/defaults")
    def defaults() -> Dict[str, Any]:
        return {"defaults": DEFAULTS}

    @router.get("/state")
    def current_state() -> Dict[str, Any]:
        loaded = state.peek()
        if loaded is None:
            return {"charge": False}
        return {"charge": True, **_file_payload(loaded)}

    @router.get("/original")
    def original_midi(source_id: Optional[str] = None) -> Response:
        """Relire le MIDI en mémoire pour restaurer la grille de notes après un rechargement."""
        loaded = state.current(source_id)
        return Response(loaded.data, media_type="audio/midi", headers={"Cache-Control": "no-store"})

    @router.post("/upload")
    async def upload(file: UploadFile = File(...)) -> Dict[str, Any]:
        name = safe_filename(file.filename, "fichier.mid")
        check_extension(name, MIDI_EXTENSIONS)
        data = await read_upload(file, MAX_UPLOAD_BYTES)
        loaded = await run_in_threadpool(state.load, data, name)
        return _file_payload(loaded)

    @router.post("/humanize")
    def humanize(body: HumanizeRequest) -> Dict[str, Any]:
        loaded = state.current(body.source_id)
        n_tracks = len(loaded.pm.instruments)
        valid_keys = {str(i) for i in range(n_tracks)} | {"drums"}
        clean, fixes = sanitize_block(body.config or {}, valid_keys)
        seed = _parse_seed(body.seed, fixes)
        curve_data, curve_fixes = engine.sanitize_curve_data(body.curve_data)
        fixes.extend(curve_fixes)

        pm = _parse_midi(loaded.data)
        original = capture_original(pm)
        global_cfg = {**DEFAULTS, **clean["default"]}

        generated_curves = None
        curve_meta: List[Dict[str, Any]] = []
        if curve_data is None and global_cfg.get("curve_auto_generate"):
            generated_curves, curve_meta = generate_curves_for_all_tracks(
                pm, float(global_cfg["ensemble_phrase_seconds"]),
                str(global_cfg["curve_generation_method"]), int(global_cfg["curve_max_llm_phrases"]))
            curve_data, _ = engine.sanitize_curve_data(generated_curves)

        report = engine.HumanizeReport()
        engine.humanize_file(pm, DEFAULTS, clean, seed, curve_data=curve_data, report=report)
        fixes.extend(report.group_warnings)
        removed = sanitize_for_daw(pm, report.cc_lanes, report.groups)
        result = write_midi(loaded.data, pm, original)
        try:
            validate_bytes(result.data)
        except MidiValidationError as exc:
            raise HTTPException(500, f"Le MIDI généré est invalide : {exc}") from exc

        out_name = _output_name(loaded.name)
        state.set_result(out_name, result.data, loaded)
        log.info("Humanisation : graine %d, écriture %s, %d CC allégés", seed, result.writer, removed)

        response: Dict[str, Any] = {
            "nom_sortie": out_name,
            "midi_b64": base64.b64encode(result.data).decode("ascii"),
            "graine": seed,
            "writer": result.writer,
            "writer_detail": result.detail,
            "stats": engine.summarize_changes(original.values_by_id(), report),
            "cc_nettoyes": removed,
            "corrections": fixes,
            "config_appliquee": clean,
            "groupes_appliques": [{"nom": group_label(_track_name(pm.instruments[g[0]])), "pistes": g} for g in report.groups],
        }
        if generated_curves is not None:
            response["generated_curves"] = generated_curves
            response["curve_meta"] = curve_meta
        return response

    @router.get("/result")
    def download_result() -> Response:
        name, data = state.result()
        return Response(
            content=data, media_type="audio/midi",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}"},
        )

    @router.post("/curves")
    def curves(body: CurvesRequest) -> Dict[str, Any]:
        loaded = state.current(body.source_id)
        if body.method not in ("heuristic", "llm"):
            raise HTTPException(422, "Méthode inconnue : « heuristic » ou « llm » attendu.")
        phrase_s = body.phrase_seconds if body.phrase_seconds is not None else DEFAULTS["ensemble_phrase_seconds"]
        phrase_s = coerce_one(PARAM_SPEC["ensemble_phrase_seconds"], phrase_s)
        max_phrases = body.max_phrases if body.max_phrases is not None else DEFAULTS["curve_max_llm_phrases"]
        max_phrases = coerce_one(PARAM_SPEC["curve_max_llm_phrases"], max_phrases)
        curves_out, meta = generate_curves_for_all_tracks(loaded.pm, phrase_s, body.method, max_phrases)
        ref = pick_reference_track(loaded.pm)
        return {
            "curves": curves_out,
            "meta": meta,
            "phrase_seconds": phrase_s,
            "method": body.method,
            "piste_reference": ref,
            "nom_piste_reference": _track_name(loaded.pm.instruments[ref]) if ref is not None else None,
        }

    @router.get("/technical-profile")
    def technical_profile() -> Dict[str, Any]:
        return extract_features(state.current().pm)

    @router.post("/ai/profile")
    def ai_profile(body: AiProfileRequest) -> Any:
        loaded = state.current(body.source_id)
        if not llm.feature_enabled("humanizer_suggestions"):
            raise HTTPException(403, "Suggestions IA désactivées dans les Réglages (Assistant IA).")
        status = llm.status()
        if not status["ok"]:
            if status.get("error"):
                raise HTTPException(503, status["error"])
            provider = "OpenRouter" if llm.OLLAMA_URL == llm.openrouter.URL else "Ollama"
            raise HTTPException(503, f"{provider} est indisponible. Vérifiez la connexion dans Réglages.")
        if not status.get("model_available", True):
            raise HTTPException(503, f"Le modèle « {llm.MODEL} » est indisponible avec ce service.")
        prompt = (body.prompt or "").strip()[:MAX_PROMPT_CHARS]
        try:
            analyse, suggestions, fixes, raw = request_ai_profile(loaded.pm, prompt)
        except llm.LlmError as exc:
            raise HTTPException(503, f"L’assistant ne répond pas. {exc}") from exc
        if not suggestions:
            return JSONResponse(status_code=422, content={
                "detail": "Le modèle n'a pas renvoyé de suggestion exploitable.",
                "analyse": analyse or "",
                "brut": (raw or "")[:1500],
                "corrections": fixes,
            })
        return {"analyse": analyse, "suggestions": suggestions, "corrections": fixes, "modele": llm.MODEL}

    return router
