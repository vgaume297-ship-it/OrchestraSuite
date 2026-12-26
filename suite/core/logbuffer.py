"""Journal de l'application en mémoire (onglet Réglages → Journal)."""

from __future__ import annotations

import collections
import logging
import re
import threading
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

LEVELS = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}
TOOLS = {
    "suite.articulations": "articulations", "articulations": "articulations",
    "suite.humanizer": "humanizer", "humanizer": "humanizer",
    "suite.calibration": "calibration", "calibration": "calibration",
    "suite.sendcal": "sendcal", "sendcal": "sendcal",
    "suite.stagecal": "stagecal", "suite.tonalmatch": "tonalmatch",
    "suite.ocr": "ocr", "suite.llm": "llm", "suite.core.llm": "llm",
    "suite.prefs": "app", "suite.tests": "tests", "suite": "app",
}


def tool_of(name: str) -> str:
    best = ""
    for prefix in TOOLS:
        if (name == prefix or name.startswith(prefix + ".")) and len(prefix) > len(best):
            best = prefix
    return TOOLS.get(best, "app")


class BufferHandler(logging.Handler):
    def __init__(self, capacity: int = 3000) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: "collections.deque[Dict[str, Any]]" = collections.deque(maxlen=capacity)
        self.lock2 = threading.Lock()
        self.seq = 0

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            if record.exc_info:
                msg += " — " + str(record.exc_info[1])
        except Exception:
            msg = str(record.msg)
        msg = re.sub(r"(?i)(?:sk-or-|Bearer\s+)[^\s,;’\'\"]+", "[identifiant masqué]", msg)
        with self.lock2:
            self.seq += 1
            self.records.append({"id": self.seq, "t": record.created, "level": record.levelname,
                                 "logger": record.name, "tool": tool_of(record.name), "message": msg})

    def query(self, level: str = "INFO", tool: str = "", q: str = "", after: int = 0, limit: int = 1000) -> List[Dict[str, Any]]:
        minimum = LEVELS.get(level.upper(), 20)
        q = q.lower().strip()
        with self.lock2:
            items = list(self.records)
        out = [r for r in items if r["id"] > after and LEVELS.get(r["level"], 20) >= minimum
               and (not tool or r["tool"] == tool) and (not q or q in r["message"].lower() or q in r["logger"].lower())]
        return out[-limit:]

    def clear(self) -> None:
        with self.lock2:
            self.records.clear()


_HANDLER: Optional[BufferHandler] = None


def install() -> BufferHandler:
    """Attache le tampon au journal racine (une seule fois par processus)."""
    global _HANDLER
    if _HANDLER is None:
        _HANDLER = BufferHandler()
        root = logging.getLogger()
        root.addHandler(_HANDLER)
        if root.level > logging.INFO or root.level == logging.NOTSET:
            root.setLevel(logging.INFO)
    return _HANDLER


def set_detail(detailed: bool) -> None:
    logging.getLogger().setLevel(logging.DEBUG if detailed else logging.INFO)


def _fmt(r: Dict[str, Any]) -> str:
    return f"{time.strftime('%H:%M:%S', time.localtime(r['t']))}  {r['level']:<7} {r['tool']:<13} {r['message']}"


def create_router(handler: BufferHandler) -> APIRouter:
    router = APIRouter(prefix="/api/logs", tags=["journal"])

    @router.get("")
    def logs(level: str = "INFO", tool: str = "", q: str = "", after: int = 0) -> dict:
        items = handler.query(level, tool, q, after)
        return {"lines": [{**r, "text": _fmt(r)} for r in items], "last": handler.seq,
                "detail": logging.getLogger().level <= logging.DEBUG}

    @router.get("/export")
    def export(level: str = "DEBUG", tool: str = "", q: str = "") -> Response:
        text = "\n".join(_fmt(r) for r in handler.query(level, tool, q, 0, 100000)) + "\n"
        return Response(text, media_type="text/plain; charset=utf-8",
                        headers={"Content-Disposition": 'attachment; filename="orchestra-suite-journal.txt"'})

    @router.delete("")
    def clear() -> dict:
        handler.clear()
        return {"ok": True}

    @router.post("/detail")
    def detail(body: dict) -> dict:
        detailed = body.get("detailed")
        if type(detailed) is not bool:
            raise HTTPException(422, "Le champ « detailed » doit être un booléen.")
        set_detail(detailed)
        return {"detail": detailed}

    return router
