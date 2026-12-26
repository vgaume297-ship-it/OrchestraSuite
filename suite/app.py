"""Application FastAPI unique regroupant tous les outils d'Orchestra Suite."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
DEFAULT_DATA_DIR = ROOT / "data"

log = logging.getLogger("suite")


def _local_docs(app: FastAPI) -> None:
    """Servir Swagger sans charger de scripts, de styles ou de validateur distants."""
    from swagger_ui_bundle import swagger_ui_path

    @app.get("/api/docs", include_in_schema=False)
    def documentation() -> FileResponse:
        return FileResponse(WEB_DIR / "swagger.html")

    @app.get("/swagger-ui-bundle.js", include_in_schema=False)
    def swagger_js() -> FileResponse:
        return FileResponse(swagger_ui_path / "swagger-ui-bundle.js", media_type="application/javascript")

    @app.get("/swagger-ui.css", include_in_schema=False)
    def swagger_css() -> FileResponse:
        return FileResponse(swagger_ui_path / "swagger-ui.css", media_type="text/css")


def create_app(data_dir: Optional[Path] = None, fresh_session: bool = False) -> FastAPI:
    """Construit l'application.

    ``data_dir`` : dossier de travail (fichiers déposés, résultats). Chaque
    outil y dispose d'un sous-dossier. ``fresh_session`` vide ces dossiers
    au démarrage. La scène et les cibles enregistrées sont conservées.
    """
    from .articulations.api import create_router as articulations_router
    from .calibration.api import create_router as calibration_router
    from .core import llm, logbuffer, prefs as prefs_mod, testrunner
    from .core.llm import create_router as llm_router
    from .core.manual import manual
    from .humanizer.api import create_router as humanizer_router
    from .ocr.api import create_router as ocr_router
    from .sendcal.api import create_router as sendcal_router
    from .stagecal.api import create_router as stage_router
    from .tonalmatch.api import create_router as tonal_router

    data_dir = Path(data_dir or os.environ.get("SUITE_DATA_DIR") or DEFAULT_DATA_DIR)
    data_dir.mkdir(parents=True, exist_ok=True)
    if fresh_session:
        from .core.files import clear_dir

        for sub in ("calibration", "sendcal", "ocr", "articulations"):
            clear_dir(data_dir / sub)
        tonal = data_dir / "tonalmatch"
        for sub in ("uploads", "eq", "preview"):
            clear_dir(tonal / sub)
        (tonal / "session.json").unlink(missing_ok=True)
        log.info("Nouvelle session. Les cibles et le projet de scène sont conservés.")

    # préférences (onglet Réglages) et journal : avant les routeurs, qui s'en servent à leur création
    store = prefs_mod.init_store(data_dir / "preferences.json")
    llm.configure(store.get("llm"))
    store.on_change(lambda section, values: llm.configure(values) if section == "llm" else None)
    handler = logbuffer.install()

    app = FastAPI(title="Orchestra Suite", version=__version__, docs_url=None, redoc_url=None)
    _local_docs(app)
    app.include_router(prefs_mod.create_router(store))
    app.include_router(logbuffer.create_router(handler))
    app.include_router(testrunner.create_router(ROOT))

    app.include_router(llm_router())
    app.include_router(humanizer_router())
    app.include_router(articulations_router(data_dir / "articulations"))
    app.include_router(calibration_router(data_dir / "calibration"))
    app.include_router(sendcal_router(data_dir / "sendcal"))
    app.include_router(ocr_router(data_dir / "ocr"))
    app.include_router(stage_router(data_dir / "stagecal"))
    app.include_router(tonal_router(data_dir / "tonalmatch"))

    @app.get("/api/manuel")
    def get_manual() -> dict:
        """Guides du manuel et référence HTTP livrés avec cette version."""
        return manual(llm.language.get())

    @app.get("/api/version")
    def version() -> dict:
        import platform
        import sys
        return {"application": "orchestra-suite", "version": __version__, "python": platform.python_version(), "platform": platform.platform(terse=True),
                "data_dir": str(data_dir), "executable": sys.executable}

    @app.exception_handler(ValueError)
    async def value_error(_request: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.middleware("http")
    async def local_access(request: Request, call_next):
        host = request.url.hostname
        testing = host == "testserver" and request.client and request.client.host == "testclient"
        if not testing and host not in ("localhost", "127.0.0.1", "::1"):
            return JSONResponse(status_code=403, content={"detail": "Utilisez l’adresse locale d’Orchestra Suite."})
        if request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if ((origin and origin != str(request.base_url).rstrip("/"))
                    or request.headers.get("sec-fetch-site") == "cross-site"):
                return JSONResponse(status_code=403, content={"detail": "Ouvrez l’interface depuis le serveur local."})
        token = llm.language.set("en" if request.headers.get("x-orchestra-language") == "en" else "fr")
        try:
            response = await call_next(request)
        finally:
            llm.language.reset(token)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Content-Security-Policy", (
            "default-src 'self'; connect-src 'self' blob:; img-src 'self' data: blob:; "
            "style-src 'self' 'unsafe-inline'; font-src 'self' data:; media-src 'self' blob:; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
        ))
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        else:  # interface : toujours revalidée (pas de JS/CSS périmé après une mise à jour)
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

    # Les anciens favoris ouvrent désormais les outils dans la fenêtre commune.
    @app.get("/stagecal/", include_in_schema=False)
    @app.get("/tonalmatch/", include_in_schema=False)
    def legacy_page(request: Request):
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/#/" + request.url.path.strip("/"))

    app.mount("/", StaticFiles(directory=WEB_DIR), name="web")
    return app
