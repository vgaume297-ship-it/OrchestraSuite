"""Routes HTTP du module Calibration (Balance + OrchestraCal fusionnés).

Couche fine au-dessus de ``CalibrationSession`` : validation des entrées,
codes HTTP, en-têtes de téléchargement. Référence dans docs/wiki/api.md.
"""

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Body, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from starlette.background import BackgroundTask

from ..core.audio import browser_preview
from ..core.files import safe_filename, save_upload
from . import settings as cfg
from . import weights as wtable
from .session import ALLOWED_EXT, EXT_HINT, MEDIA_TYPES, CalibrationError, CalibrationSession

MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024   # 2 Go par fichier


def content_disposition(filename: str, kind: str = "attachment") -> str:
    """En-tête Content-Disposition avec repli ASCII + ``filename*`` RFC 5987 (UTF-8)."""
    nfc = unicodedata.normalize("NFC", filename)
    ascii_name = "".join(c for c in unicodedata.normalize("NFKD", nfc) if not unicodedata.combining(c))
    ascii_name = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in ascii_name) or "fichier"
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(nfc, safe='')}"


def _unlink_quiet(path: Path) -> None:
    try:
        Path(path).unlink()
    except OSError:
        pass


def _error(exc: CalibrationError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": exc.message, **exc.extra})


def _which(value: str) -> str:
    if value not in ("original", "calibrated"):
        raise HTTPException(422, "« which » doit valoir original ou calibrated.")
    return value


def create_router(data_dir: Path) -> APIRouter:
    router = APIRouter(prefix="/api/calibration", tags=["calibration"])
    session = CalibrationSession(Path(data_dir))

    # ------------------------------------------------------------ description
    @router.get("/spec")
    def spec() -> dict:
        try:
            weights = wtable.summary()
        except wtable.WeightsError as exc:
            raise HTTPException(500, str(exc)) from None
        return {
            "parameters": cfg.spec(),
            "formats": list(ALLOWED_EXT),
            "max_file_mb": MAX_FILE_BYTES // (1024 * 1024),
            "weights": weights,
        }

    # ------------------------------------------------------------ état
    @router.get("/state")
    def state() -> dict:
        return session.state()

    @router.post("/settings")
    def set_settings(body: Dict[str, Any] = Body(default={})):
        try:
            session.update_settings(body)
            session.ensure_measured()
        except CalibrationError as exc:
            return _error(exc)
        return session.state()

    # ------------------------------------------------------------ fichiers
    @router.post("/upload")
    async def upload(files: List[UploadFile] = File(...)):
        expected_reset = session.reset_count
        saved, rejected = [], []
        for f in files:
            name = safe_filename(f.filename, "")
            ext = Path(name).suffix.lower()
            if not name or ext not in ALLOWED_EXT:
                rejected.append({"name": f.filename or "?", "error": f"format non pris en charge ({EXT_HINT})"})
                continue
            fid = session.new_id()
            try:
                path = await save_upload(f, session.upload_dir, MAX_FILE_BYTES, name=f"{fid}{ext}")
            except HTTPException as exc:
                rejected.append({"name": name, "error": str(exc.detail)})
                continue
            saved.append((fid, name, ext, path))
        result = await run_in_threadpool(session.add_files, saved, expected_reset) if saved else {"accepted": [], "rejected": []}
        state = await run_in_threadpool(session.state)
        by_id = {f["id"]: f for f in state["files"]}
        return {
            "accepted": [by_id[i] for i in result["accepted"] if i in by_id],
            "rejected": rejected + result["rejected"],
            "state": state,
        }

    @router.post("/mute")
    def mute(body: Dict[str, Any] = Body(...)):
        fid = str(body.get("id") or "")
        if "muted" not in body:
            return JSONResponse(status_code=422, content={"detail": "Champ « muted » manquant."})
        if not isinstance(body["muted"], bool):
            raise HTTPException(422, "Le champ « muted » doit être un booléen.")
        try:
            session.set_mute(fid, body["muted"])
        except CalibrationError as exc:
            return _error(exc)
        st = session.state()
        return {
            "id": fid,
            "muted": sorted(f["id"] for f in st["files"] if f["muted"]),
            "mix_version": st["mix_version"],
            "export": st["export"],
        }

    @router.post("/clear")
    def clear() -> dict:
        session.clear()
        return session.state()

    # ------------------------------------------------------------ calibration
    @router.post("/calibrate")
    def calibrate(body: Optional[Dict[str, Any]] = Body(default=None)):
        try:
            session.calibrate(body or {})
            out = session.report()
        except CalibrationError as exc:
            return _error(exc)
        out["state"] = session.state()
        return out

    @router.get("/report")
    def report():
        try:
            return session.report()
        except CalibrationError as exc:
            return _error(exc)

    # ------------------------------------------------------------ audio
    @router.get("/audio/{fid}")
    def audio(fid: str, which: str = Query("original")):
        try:
            path, name = session.audio_path(fid, _which(which))
        except CalibrationError as exc:
            return _error(exc)
        # l'AIFF n'est lu que par Safari : pré-écoute convertie en WAV pour les autres navigateurs
        preview = browser_preview(path, Path(data_dir) / "preview")
        if preview != path:
            name = Path(name).with_suffix(".wav").name
        return FileResponse(preview, media_type=MEDIA_TYPES.get(preview.suffix.lower(), "application/octet-stream"),
                            headers={"Content-Disposition": content_disposition(name, "inline")})

    @router.get("/download/{fid}")
    def download(fid: str):
        try:
            path, name = session.audio_path(fid, "calibrated")
        except CalibrationError as exc:
            return _error(exc)
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
                            headers={"Content-Disposition": content_disposition(name)})

    # ------------------------------------------------------------ tutti
    def _mix_response(which: str, v: Optional[int], attachment: bool):
        try:
            path, info = session.ensure_mix(_which(which), v)
        except CalibrationError as exc:
            return _error(exc)
        name = "tutti_calibre.wav" if which == "calibrated" else "tutti_original.wav"
        headers = {
            "Content-Disposition": content_disposition(name, "attachment" if attachment else "inline"),
            "X-Mix-Version": str(info["version"]),
            "X-Mix-Attenuation-dB": "%.2f" % info["attenuation_db"],
        }
        return FileResponse(path, media_type="audio/wav", headers=headers)

    @router.get("/mix")
    def mix(which: str = Query("calibrated"), v: Optional[int] = Query(None)):
        return _mix_response(which, v, attachment=False)

    @router.get("/mix/download")
    def mix_download(which: str = Query("calibrated"), v: Optional[int] = Query(None)):
        return _mix_response(which, v, attachment=True)

    @router.get("/mix/info")
    def mix_info(which: str = Query("calibrated"), v: Optional[int] = Query(None)) -> dict:
        return session.mix_info(_which(which), v)

    # ------------------------------------------------------------ export ZIP
    @router.get("/export/status")
    def export_status() -> dict:
        return session.export_status()

    @router.post("/export/start")
    def export_start():
        try:
            return session.ensure_export_started()
        except CalibrationError as exc:
            return _error(exc)

    @router.get("/export/download")
    def export_download(revision: Optional[str] = Query(None)):
        """Télécharge le ZIP demandé ou attend celui du calcul courant en l’absence de révision."""
        try:
            path = session.saved_export(revision) if revision is not None else session.wait_export()
        except CalibrationError as exc:
            return _error(exc)
        return FileResponse(path, media_type="application/zip",
                            headers={"Content-Disposition": content_disposition("calibration_calibree.zip")},
                            background=BackgroundTask(_unlink_quiet, path))

    router.session = session  # accès pour les tests
    return router
