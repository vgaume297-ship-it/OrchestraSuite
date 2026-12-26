"""Routes HTTP de l'outil OCR : file de traitement en arrière-plan avec progression."""

from __future__ import annotations

import logging
import threading
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from ..core.files import atomic_output, clear_dir, save_upload, resolve_inside, safe_filename
from . import engine
from .output import write_text

log = logging.getLogger("suite.ocr")

MAX_FILE_BYTES = 100 * 1024 * 1024
JOB_TTL_S = 3600
ALLOWED_ROTATIONS = {0, 90, 180, 270}
# PDFium n'est pas thread-safe et Vision sature le processeur : un seul document à la fois
ENGINE_LOCK = threading.Lock()
_warm = {"started": False}


def warm_up() -> None:
    """Charge le modèle Vision en arrière-plan (le premier appel prend ~30 s)."""
    if _warm["started"]:
        return
    _warm["started"] = True

    def run() -> None:
        try:
            from PIL import Image

            with ENGINE_LOCK:
                engine.ocr_image(Image.new("RGB", (64, 32), "white"), ["fr-FR"])
            log.info("Moteur Vision prêt.")
        except Exception as exc:  # préchauffage facultatif
            log.debug("Préchauffage OCR ignoré : %s", exc)

    try:
        threading.Thread(target=run, daemon=True, name="ocr-initialisation").start()
    except RuntimeError as exc:
        _warm["started"] = False
        log.debug("Préchauffage OCR indisponible (%s).", exc)


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()

    def create(self, **fields) -> str:
        jid = uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock:
            self._prune(now)
            self._jobs[jid] = {"id": jid, "status": "running", "started": now, "updated": now, **fields}
        return jid

    def update(self, jid: str, **fields) -> None:
        with self._lock:
            self._jobs[jid].update(fields, updated=time.time())

    def snapshot(self, jid: str) -> Optional[dict]:
        with self._lock:
            job = self._jobs.get(jid)
            return None if job is None else {k: (list(v) if isinstance(v, list) else v) for k, v in job.items()}

    def cancel(self, jid: str) -> None:
        with self._lock:
            job = self._jobs.get(jid)
            if job is None:
                raise HTTPException(404, "Tâche inconnue ou expirée.")
            if job["status"] == "running":
                job["cancel"] = True

    def reset(self, directory: Path) -> None:
        with self._lock:
            if any(j["status"] == "running" for j in self._jobs.values()):
                raise HTTPException(409, "Un traitement est encore en cours.")
            clear_dir(directory)
            self._jobs.clear()

    def _prune(self, now: float) -> None:
        stale = [j for j, v in self._jobs.items() if v["status"] != "running" and now - v["updated"] > JOB_TTL_S]
        for j in stale:
            del self._jobs[j]


class JobCancelled(Exception):
    """Annulation demandée entre deux pages."""


def run_job(store: JobStore, jid: str, items: list[tuple[str, Path]], opts: dict, out_dir: Path) -> None:
    try:
        _run_job(store, jid, items, opts, out_dir)
    except Exception as exc:  # une tâche ne doit jamais rester « en cours » indéfiniment
        log.exception("[%s] échec de la tâche", jid)
        store.update(jid, status="error", error=f"Erreur interne : {exc}")
    finally:
        for _, path in items:
            path.unlink(missing_ok=True)


def _run_job(store: JobStore, jid: str, items: list[tuple[str, Path]], opts: dict, out_dir: Path) -> None:
    results = list(store.snapshot(jid)["results"])
    merged_parts: list[str] = []
    merged_indices: list[int] = []
    job_start = time.time()

    cancelled = False
    completed = 0
    for index, (name, pdf_path) in enumerate(items):
        store.update(jid, file=name, page=0, pages=0, done_files=index)
        started = time.time()
        try:
            def progress(page: int, total: int, _name: str = name) -> None:
                if store.snapshot(jid).get("cancel"):
                    raise JobCancelled()
                store.update(jid, page=page, pages=total, file=_name)

            with ENGINE_LOCK:
                progress(0, 0)
                texts = engine.process_pdf(pdf_path, opts["langs"], opts, progress)
            text = "\n\n".join(texts)
            entry = {"name": name, "pages": len(texts), "chars": len(text),
                     "seconds": round(time.time() - started, 1), "text": text}
            if opts["merge"]:
                pages = "page" if len(texts) == 1 else "pages"
                merged_parts.append(f"===== {name} ({len(texts)} {pages}) =====\n\n{text}")
                merged_indices.append(len(results))
            else:
                target = write_text(out_dir, Path(name).stem, text)
                entry["download"] = target.name
            results.append(entry)
            log.info("[%s] %s : %d page(s), %d car.", jid, name, len(texts), len(text))
        except JobCancelled:
            cancelled = True
            break
        except Exception as exc:  # on continue avec les fichiers suivants
            log.warning("[%s] échec %s : %s", jid, name, exc)
            results.append({"name": name, "error": str(exc)})
        completed += 1

    if merged_parts:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        merged = write_text(out_dir, f"fusion_{stamp}", "\n\n".join(merged_parts))
        for i in merged_indices:
            results[i]["download"] = merged.name

    archive = None
    outputs = [r["download"] for r in results if "download" in r]
    if not opts["merge"] and len(outputs) > 1:
        archive = f"documents_{jid}.zip"
        with atomic_output(out_dir / archive) as tmp, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name in outputs:
                z.write(out_dir / name, arcname=name)
    store.update(jid, status="cancelled" if cancelled else "done", results=results,
                 archive=archive, done_files=completed,
                 elapsed=round(time.time() - job_start, 1))


def create_router(data_dir: Path) -> APIRouter:
    router = APIRouter(prefix="/api/ocr", tags=["ocr"])
    upload_dir = data_dir / "uploads"
    out_dir = data_dir / "outputs"
    upload_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    store = JobStore()

    @router.get("/status")
    def status() -> dict:
        ok, reason = engine.ocr_available()
        if not ok:
            try:
                engine._pdfium()
                text_layer = True
            except engine.OcrUnavailable:
                text_layer = False
            return {"available": False, "text_layer": text_layer, "reason": reason, "languages": [], "default": []}
        langs = engine.available_languages()
        warm_up()
        return {"available": True, "text_layer": True, "reason": "", "languages": list(langs), "default": engine.default_languages(langs)}

    @router.post("/jobs")
    async def start_job(
        files: List[UploadFile] = File(...),
        langs: str = Form(""),
        output: str = Form("single"),
        rotate: int = Form(0),
        deskew: bool = Form(False),
        clean: bool = Form(False),
        bg: bool = Form(False),
        force: bool = Form(False),
        pages: str = Form(""),
        dpi: int = Form(engine.DEFAULT_DPI),
    ) -> dict:
        ok, reason = engine.ocr_available()
        if not ok and force:
            raise HTTPException(503, reason)
        if output not in ("single", "merge"):
            raise HTTPException(422, "Choisissez une sortie séparée ou fusionnée.")
        if rotate not in ALLOWED_ROTATIONS:
            raise HTTPException(422, "Rotation attendue : 0, 90, 180 ou 270.")
        if not 72 <= dpi <= 600:
            raise HTTPException(422, "Résolution attendue entre 72 et 600 DPI.")
        if pages.strip():
            try:
                engine.page_ranges(pages)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        available = engine.available_languages() if ok else ()
        requested = [c for c in langs.split(",") if c.strip()]
        languages = engine.normalize_languages(requested, available) or engine.default_languages(available)
        opts = {"langs": languages, "merge": output == "merge", "rotate": rotate, "deskew": deskew,
                "clean": clean, "bg": bg, "force": force, "pages": pages.strip() or None, "dpi": dpi}

        items: list[tuple[str, Path]] = []
        early: list[dict] = []
        batch = uuid.uuid4().hex[:8]
        for index, upload in enumerate(files):
            name = safe_filename(upload.filename, "document.pdf")
            if not name.lower().endswith(".pdf"):
                early.append({"name": name, "error": "Ce n'est pas un fichier PDF."})
                continue
            try:
                if await upload.read(4) != b"%PDF":
                    early.append({"name": name, "error": "Contenu PDF invalide."})
                    continue
                await upload.seek(0)
                path = await save_upload(upload, upload_dir, MAX_FILE_BYTES, name=f"{batch}_{index}.pdf")
            except HTTPException as exc:
                early.append({"name": name, "error": exc.detail})
                continue
            except OSError as exc:
                for _, path in items:
                    path.unlink(missing_ok=True)
                raise HTTPException(507, "Impossible de copier les documents sur le disque.") from exc
            items.append((name, path))

        jid = store.create(files=len(items), done_files=0, file="", page=0, pages=0,
                           results=early, options={k: v for k, v in opts.items() if k != "merge"} | {"output": output})
        if not items:
            store.update(jid, status="done", elapsed=0.0)
            return {"job": jid}
        log.info("[%s] %d fichier(s), langues=%s", jid, len(items), languages)
        try:
            threading.Thread(target=run_job, args=(store, jid, items, opts, out_dir),
                             daemon=True, name="ocr-documents").start()
        except RuntimeError as exc:
            message = "Le traitement des documents n’a pas pu démarrer. Réessayez."
            store.update(jid, status="error", error=message)
            for _, path in items:
                path.unlink(missing_ok=True)
            raise HTTPException(503, message) from exc
        return {"job": jid}

    @router.get("/jobs/{jid}")
    def job_status(jid: str) -> dict:
        snap = store.snapshot(jid)
        if snap is None:
            raise HTTPException(404, "Tâche inconnue ou expirée.")
        if snap["status"] == "running":
            snap.pop("results", None)
        return snap

    @router.post("/jobs/{jid}/cancel")
    def cancel(jid: str) -> dict:
        store.cancel(jid)
        return {"ok": True}

    @router.get("/download/{name}")
    def download(name: str) -> FileResponse:
        path = resolve_inside(out_dir, name)
        if not path.is_file():
            raise HTTPException(404, "Fichier introuvable (session terminée ?).")
        media = "application/zip" if path.suffix == ".zip" else "text/plain; charset=utf-8"
        return FileResponse(path, filename=path.name, media_type=media)

    @router.post("/reset")
    def reset() -> dict:
        store.reset(out_dir)
        return {"ok": True}

    return router
