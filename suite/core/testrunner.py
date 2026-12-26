"""Lancement de la suite de tests depuis l'interface (onglet Réglages → Tests)."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, HTTPException

log = logging.getLogger("suite.tests")

MODULES = {"stagecal": "Stage Calibrator", "tonalmatch": "TonalMatch", "articulations": "Articulations", "calibration": "Niveaux (Calibration)", "humanizer": "Humanizer",
           "sendcal": "Réverbération (SendCal)", "ocr": "OCR", "core": "Socle (réglages, journal, IA)"}


def _module_of(classname: str) -> str:
    """« tests.test_humanizer_engine.TestSwing » → « humanizer » (le fichier, pas la classe)."""
    for group in ("stagecal", "tonalmatch"):
        if group in classname.split("."):
            return group
    part = next((p for p in classname.split(".") if p.startswith("test_")), classname)
    part = part.replace("test_", "", 1)
    for key in MODULES:
        if part.startswith(key):
            return key
    return "core"


def parse_junit(path: Path) -> Dict[str, Any]:
    tree = ET.parse(str(path))
    by: Dict[str, Dict[str, Any]] = {}
    failures = []
    for case in tree.iter("testcase"):
        mod = _module_of(case.get("classname", ""))
        entry = by.setdefault(mod, {"module": mod, "label": MODULES.get(mod, "Autres"), "total": 0, "passed": 0,
                                    "failed": 0, "skipped": 0, "seconds": 0.0})
        entry["total"] += 1
        entry["seconds"] += float(case.get("time") or 0)
        failed = case.find("failure") if case.find("failure") is not None else case.find("error")
        if failed is not None:
            entry["failed"] += 1
            failures.append({"module": mod, "test": f"{case.get('classname')}::{case.get('name')}",
                             "message": (failed.get("message") or "")[:400],
                             "detail": (failed.text or "")[-2000:]})
        elif case.find("skipped") is not None:
            entry["skipped"] += 1
        else:
            entry["passed"] += 1
    for e in by.values():
        e["seconds"] = round(e["seconds"], 1)
    ordered = [by[k] for k in list(MODULES) + ["autres"] if k in by]
    return {"modules": ordered, "failures": failures,
            "total": sum(e["total"] for e in ordered), "passed": sum(e["passed"] for e in ordered),
            "failed": sum(e["failed"] for e in ordered), "skipped": sum(e["skipped"] for e in ordered)}


class TestRunner:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()
        self.state: Dict[str, Any] = {"status": "idle", "result": None, "started": None, "finished": None,
                                      "seconds": None, "slow": False, "output": ""}

    def available(self) -> bool:
        return (self.root / "tests").is_dir()

    def start(self, slow: bool) -> Dict[str, Any]:
        with self.lock:
            if self.state["status"] == "running":
                raise RuntimeError("Les tests sont déjà en cours.")
            self.state.update(status="running", result=None, started=time.time(), finished=None, seconds=None, slow=slow, output="")
        try:
            threading.Thread(target=self._run, args=(slow,), daemon=True, name="suite-tests").start()
        except RuntimeError as exc:
            with self.lock:
                self.state.update(status="error", finished=time.time(), output=str(exc))
            raise
        return self.snapshot()

    def _run(self, slow: bool) -> None:
        t0 = time.time()
        xml = None
        try:
            fd, name = tempfile.mkstemp(suffix=".xml")
            os.close(fd)
            xml = Path(name)
            cmd = [sys.executable, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-o", "addopts=",
                   f"--junitxml={xml}"]
            if not slow:
                cmd += ["-m", "not slow"]
            log.info("Tests lancés (%s)", "tous les tests" if slow else "sans les tests lents")
            proc = subprocess.run(cmd, cwd=str(self.root), capture_output=True, text=True, timeout=1800,
                                  env={**{k: v for k, v in os.environ.items() if k not in {"OPENROUTER_API_KEY", "SUITE_DATA_DIR", "STAGECAL_ENSEMBLES_USER"}},
                                       "PYTHONDONTWRITEBYTECODE": "1"})
            result = parse_junit(xml) if xml.exists() and xml.stat().st_size else None
            status = "done" if result and proc.returncode in (0, 1) else "error"
            output = (proc.stdout or "")[-4000:] + (proc.stderr or "")[-2000:]
        except Exception as exc:  # pytest absent, délai dépassé…
            result, status, output = None, "error", str(exc)
        finally:
            if xml is not None:
                try:
                    xml.unlink(missing_ok=True)
                except OSError:
                    log.warning("Impossible de supprimer le rapport temporaire.")
        seconds = round(time.time() - t0, 1)
        with self.lock:
            self.state.update(status=status, result=result, finished=time.time(), seconds=seconds, output=output)
        if result:
            log.log(logging.WARNING if result["failed"] else logging.INFO,
                    "Tests terminés : %d réussis, %d échec(s), %d ignoré(s) en %.1f s",
                    result["passed"], result["failed"], result["skipped"], seconds)
        else:
            log.error("Les tests n'ont pas pu s'exécuter : %s", output[-300:])

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return dict(self.state)


def create_router(root: Path) -> APIRouter:
    router = APIRouter(prefix="/api/tests", tags=["tests"])
    runner = TestRunner(root)

    @router.get("")
    def status() -> dict:
        return {"available": runner.available(), **runner.snapshot()}

    @router.post("/run")
    def run(body: Optional[dict] = Body(default=None)) -> dict:
        if not runner.available():
            raise HTTPException(404, "Dossier des tests introuvable.")
        slow = (body or {}).get("slow", False)
        if type(slow) is not bool:
            raise HTTPException(422, "Le champ « slow » doit être un booléen.")
        try:
            return runner.start(slow)
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc

    return router
