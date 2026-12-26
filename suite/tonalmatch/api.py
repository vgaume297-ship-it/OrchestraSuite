"""Analyse spectrale, cibles, égalisation et écoute comparative."""

from __future__ import annotations

from pathlib import Path
from typing import List

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse

from ..core.audio import browser_preview
from ..core.files import safe_filename, save_upload
from .session import ALLOWED_EXT, EXT_HINT, MEDIA_TYPES, MAX_FILES, TonalError, TonalSession

MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024   # 2 Go par fichier


def create_router(data_dir: Path) -> APIRouter:
    router = APIRouter(prefix="/api/tonalmatch", tags=["tonalmatch"])
    session = TonalSession(Path(data_dir))

    def _error(exc: TonalError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"detail": exc.message})

    # ------------------------------------------------------------ description
    @router.get("/spec")
    def spec() -> dict:
        return {
            "formats": [ext.lstrip(".") for ext in ALLOWED_EXT],
            "ext_hint": EXT_HINT,
            "max_file_mb": MAX_FILE_BYTES // (1024 * 1024),
            "max_files": MAX_FILES,
            "grids": [{"ratio": 3, "label": "tiers d'octave"}, {"ratio": 12, "label": "douzièmes d'octave"}],
        }

    # ------------------------------------------------------------ état
    @router.get("/state")
    def state() -> dict:
        return session.state()

    # ------------------------------------------------------------ analyse
    @router.post("/analyze")
    async def analyze(files: List[UploadFile] = File(...)) -> dict:
        accepted, rejected = [], []
        state = await run_in_threadpool(session.state)
        available = MAX_FILES - sum(not item.get("source") for item in state["files"])
        for upload in files:
            name = safe_filename(upload.filename, "")
            ext = Path(name).suffix.lower()
            if not name or ext not in ALLOWED_EXT:
                rejected.append({"name": upload.filename or "?", "error": f"format non pris en charge ({EXT_HINT})"})
                continue
            if len(accepted) >= available:
                rejected.append({"name": name, "error": f"au plus {MAX_FILES} fichiers par session."})
                continue
            fid = session.new_id()
            try:
                path = await save_upload(upload, session.upload_dir, MAX_FILE_BYTES, name=f"{fid}{ext}")
            except HTTPException as exc:
                rejected.append({"name": name, "error": str(exc.detail)})
                continue
            except OSError:
                rejected.append({"name": name, "error": "Échec de la copie. Vérifiez l’espace disque et les droits d’écriture."})
                continue
            try:
                record = await run_in_threadpool(session.register, fid, path, name)
                accepted.append(record)
            except TonalError as exc:
                path.unlink(missing_ok=True)
                rejected.append({"name": name, "error": exc.message})
        return {"accepted": accepted, "rejected": rejected, "state": await run_in_threadpool(session.state)}

    @router.post("/analyze/range")
    async def analyze_range(payload: dict = None) -> dict:
        """Analyse restreinte à ``[t0, t1]`` (B4) : nouvelle entrée dérivée.

        Le fichier d'origine reste tel quel ; la portion devient un élément de
        session sélectionnable comme A ou comme B (règle C2 : deux portions se
        comparent si elles couvrent la même durée).
        """
        body = payload or {}
        try:
            t0, t1 = float(body.get("t0")), float(body.get("t1"))
        except (TypeError, ValueError, OverflowError):
            return JSONResponse(status_code=422,
                                content={"detail": "Plage invalide : t0 et t1 en secondes."})
        try:
            record = await run_in_threadpool(session.range_analysis, str(body.get("id", "")), t0, t1)
        except TonalError as exc:
            return _error(exc)
        return {"file": record, "state": await run_in_threadpool(session.state)}

    @router.post("/analyze/mode")
    async def analyze_mode(payload: dict = None) -> dict:
        """Mode d'agrégation de la session (« Tutti » = ``loud``, C1/B4) + réanalyse."""
        body = payload or {}
        try:
            state = await run_in_threadpool(session.reanalyze_mode, str(body.get("mode", "")))
        except TonalError as exc:
            return _error(exc)
        return {"state": state}

    @router.get("/analysis/{fid}")
    def analysis(fid: str, ratio: int = 3) -> dict:
        try:
            return session.spectrum(fid, ratio)
        except TonalError as exc:
            return _error(exc)

    # ------------------------------------------------------------ égalisation
    @router.post("/eq/compute")
    async def eq_compute(payload: dict = None) -> dict:
        body = payload or {}
        try:
            strength = float(body.get("strength", 1.0))
            if not isinstance(body.get("optimize", True), bool):
                raise TonalError("L’option d’optimisation doit être un booléen.")
            eq = await run_in_threadpool(session.compute, str(body.get("a", "")),
                                         str(body.get("b", "")), body.get("target"),
                                         body.get("seed"), bool(body.get("optimize", True)),
                                         body.get("profile"),
                                         strength)
        except (ValueError, TypeError, OverflowError):
            return _error(TonalError("Force de correction invalide."))
        except TonalError as exc:
            return _error(exc)
        return {"eq": eq, "state": await run_in_threadpool(session.state)}

    @router.post("/eq/eval")
    async def eq_eval(payload: dict = None) -> dict:
        body = payload or {}
        filters = body.get("filters")     # clé absente (None) → recherche complète
        if filters is not None and not isinstance(filters, list):
            return _error(TonalError("Liste de filtres invalide : un tableau est attendu."))
        try:
            eq = await run_in_threadpool(session.eval, filters, body.get("eq_id"))
        except TonalError as exc:
            return _error(exc)
        return {"eq": eq, "state": await run_in_threadpool(session.state)}

    @router.post("/eq/verify")
    async def eq_verify(payload: dict = None) -> dict:
        body = payload or {}
        try:
            if isinstance(body.get("target_tp_db"), bool):
                raise ValueError
            target = float(body.get("target_tp_db", -1.0))
        except (ValueError, TypeError, OverflowError):
            return _error(TonalError("Plafond de crête invalide."))
        try:
            eq = await run_in_threadpool(session.verify, target, body.get("eq_id"))
        except TonalError as exc:
            return _error(exc)
        return {"eq": eq}

    @router.get("/eq/export")
    def eq_export(fmt: str = "txt", eq_id: str = None):
        try:
            content, media, name = session.export(fmt, eq_id)
        except TonalError as exc:
            return _error(exc)
        from fastapi.responses import Response

        return Response(content=content, media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @router.get("/eq/wav")
    def eq_wav(eq_id: str = None):
        try:
            path = session.corrected_path(eq_id)
        except TonalError as exc:
            return _error(exc)
        return FileResponse(path, media_type="audio/wav",
                            filename="tonalmatch-corrigé.wav")

    @router.get("/eq/preview")
    def eq_preview(which: str = "b", eq_id: str = None):
        try:
            path, _ = session.preview_path(which, eq_id)
        except TonalError as exc:
            return _error(exc)
        preview = browser_preview(path, session.data_dir / "preview")
        media = MEDIA_TYPES.get(preview.suffix.lower(), "application/octet-stream")
        return FileResponse(preview, media_type=media)

    @router.get("/eq/solo")
    def eq_solo(which: str = "a", f: float = 1000.0, q: float = 1.0, eq_id: str = None):
        """Passe-bande d'écoute autour de ``f``, nivelé contre A (B5)."""
        try:
            path = session.solo_path(which, f, q, eq_id)
        except TonalError as exc:
            return _error(exc)
        return FileResponse(path, media_type="audio/wav")

    @router.get("/audio/{fid}")
    def audio(fid: str):
        try:
            path, name = session.audio_path(fid)
        except TonalError as exc:
            return _error(exc)
        # l'AIFF n'est lu que par Safari : pré-écoute convertie en WAV pour les autres navigateurs
        preview = browser_preview(path, session.data_dir / "preview")
        if preview != path:
            name = Path(name).with_suffix(".wav").name
        media = MEDIA_TYPES.get(preview.suffix.lower(), "application/octet-stream")
        return FileResponse(preview, media_type=media)

    # ------------------------------------------------------------ bibliothèque de cibles (B3)
    @router.get("/targets")
    def targets_list() -> dict:
        return {"targets": session.list_targets()}

    @router.get("/targets/{tid}")
    def targets_detail(tid: str) -> dict:
        try:
            return {"target": session.target_detail(tid)}
        except TonalError as exc:
            return _error(exc)

    @router.post("/targets")
    async def targets_create(payload: dict = None) -> dict:
        body = payload or {}
        ids = body.get("ids")
        if isinstance(ids, str):
            ids = [ids]
        if not isinstance(ids, list):
            ids = []
        try:
            target = await run_in_threadpool(session.save_target,
                                             [str(i) for i in ids],
                                             str(body.get("name") or ""),
                                             str(body.get("remarks") or ""))
        except TonalError as exc:
            return _error(exc)
        return {"target": target, "state": await run_in_threadpool(session.state)}

    @router.delete("/targets/{tid}")
    async def targets_delete(tid: str) -> dict:
        try:
            removed = await run_in_threadpool(session.delete_target, tid)
        except TonalError as exc:
            return _error(exc)
        return {"removed": removed, "state": await run_in_threadpool(session.state)}

    @router.post("/targets/blend")
    async def targets_blend(payload: dict = None) -> dict:
        body = payload or {}
        try:
            p = float(body.get("p", 0.5))
        except (TypeError, ValueError, OverflowError):
            return _error(TonalError("Le mélange p doit être un nombre entre 0 et 1."))
        try:
            target = await run_in_threadpool(session.blend_targets,
                                             str(body.get("a") or ""),
                                             str(body.get("b") or ""),
                                             p, bool(body.get("save", False)),
                                             str(body.get("name") or ""))
        except TonalError as exc:
            return _error(exc)
        return {"target": target}

    # ------------------------------------------------------------ remise à zéro
    @router.post("/clear")
    def clear() -> dict:
        removed = session.clear()
        return {"removed": removed, "state": session.state()}

    router.session = session   # accès pour les tests
    return router
