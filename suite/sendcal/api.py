"""Routes HTTP de SendCal : dépôt des paires d'exports, analyse, cible, exports."""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, List, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from ..core.files import atomic_output, clear_dir, save_upload, safe_filename
from .core import AUDIO_EXT, AnalysisError, LinearityError, analyze_pair, parse_db
from .pairing import pair_files
from .report import (ALERT_DEFAULT_DB, BASE_ENERGY, BASES, apply_base, build_target, enrich, json_safe, to_csv,
                     to_json)

MAX_FILE_BYTES = 2 * 1024 * 1024 * 1024  # 2 Go par export
MIN_S1_DB = 0.5  # en deçà, W0 et W1 sont indiscernables : calcul impossible


def _load_mapping(path: Path) -> dict:
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
        return values if isinstance(values, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_mapping(path: Path, values: dict) -> None:
    with atomic_output(path) as tmp:
        tmp.write_text(json.dumps(values, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


class ConfigBody(BaseModel):
    target: Optional[Any] = "__unset__"
    alert_threshold: Optional[Any] = None
    base: Optional[str] = None


class AnchorBody(BaseModel):
    instrument: str
    on: bool


class S1Body(BaseModel):
    instrument: str
    s1: Optional[Any] = None


class SendCalSession:
    """État d'une session SendCal (une seule session locale à la fois)."""

    def __init__(self, data_dir: Path) -> None:
        self.upload_dir = data_dir / "uploads"
        self.config_path = data_dir.parent / "sendcal_config.json"  # survit aux nouvelles sessions
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.config = self._load_config()
        self.overrides_path = data_dir / "overrides.json"
        self.s1_overrides: dict[str, float] = {}
        for name, value in _load_mapping(self.overrides_path).items():
            try:
                db = parse_db(value)
            except ValueError:
                continue
            if abs(db) >= MIN_S1_DB:
                self.s1_overrides[name] = db
        self.cache: dict[str, tuple] = {}

    # ---- configuration persistante
    def _load_config(self) -> dict:
        cfg = _load_mapping(self.config_path)
        base = cfg.get("base")
        if not isinstance(base, str) or base not in BASES:
            base = BASE_ENERGY
        try:
            seuil = abs(parse_db(cfg.get("alert_threshold")))
        except ValueError:
            seuil = ALERT_DEFAULT_DB
        try:
            target = parse_db(cfg.get("target_manual"))
        except ValueError:
            target = None
        anchors = cfg.get("anchors")
        if not isinstance(anchors, list):
            anchors = []
        return {"target_manual": target, "anchors": sorted({a for a in anchors if isinstance(a, str) and a}),
                "alert_threshold": round(seuil, 3), "base": base}

    def save_config(self, config: dict) -> None:
        _save_mapping(self.config_path, config)
        self.config = config

    def install(self, staged: list[Path], replace: bool) -> None:
        """Publie les fichiers validés entre deux analyses, sans exposer de fichier partiel."""
        with self.lock:
            intersect = [p.name for p in staged if (self.upload_dir / p.name).exists()]
            if intersect and not replace:
                raise HTTPException(409, "Fichiers déjà présents — " + ", ".join(intersect))
            for path in staged:
                path.replace(self.upload_dir / path.name)

    # ---- fichiers
    def uploads(self) -> list[str]:
        if not self.upload_dir.is_dir():
            return []
        return sorted(str(p) for p in self.upload_dir.iterdir()
                      if not p.is_symlink() and p.is_file() and p.suffix.lower() in AUDIO_EXT)

    def clear(self) -> int:
        removed = len(self.uploads())
        clear_dir(self.upload_dir)
        self.cache.clear()
        self.overrides_path.unlink(missing_ok=True)
        self.s1_overrides.clear()
        return removed

    # ---- analyse
    def _analyze_cached(self, pair: dict, s1: float) -> dict:
        def stamp(path: Optional[str]):
            if not path:
                return None
            try:
                stat = os.stat(path)
                return path, stat.st_mtime_ns, stat.st_size, stat.st_ino
            except OSError:
                return None

        key = (stamp(pair["w0"]), stamp(pair["w1"]), s1, stamp(pair.get("w2")), pair.get("s2"))
        name = pair["instrument"]
        if name not in self.cache or self.cache[name][0] != key:
            result = analyze_pair(pair["w0"], pair["w1"], s1, name=name,
                                  w2_path=pair.get("w2"), s2=pair.get("s2"))
            self.cache[name] = (key, result)
        return copy.deepcopy(self.cache[name][1])

    def state(self) -> dict:
        with self.lock:
            paths = self.uploads()
            raw_pairs, unpaired = pair_files(paths)
            current = {pair["instrument"] for pair in raw_pairs}
            self.cache = {name: item for name, item in self.cache.items() if name in current}
            results, errors = [], []
            for pair in raw_pairs:
                s1 = self.s1_overrides.get(pair["instrument"], pair["s1"])
                try:
                    res = self._analyze_cached(pair, s1)
                except LinearityError as exc:
                    try:
                        res = self._analyze_cached(dict(pair, w2=None, s2=None), s1)
                        res["warnings"].append(f"3ᵉ export ignoré ({os.path.basename(pair['w2'])}) : {exc}")
                    except AnalysisError as inner:
                        errors.append({"instrument": pair["instrument"], "error": str(inner)})
                        continue
                except AnalysisError as exc:
                    errors.append({"instrument": pair["instrument"], "error": str(exc), "s1": s1,
                                   "s1_source": "manuel" if pair["instrument"] in self.s1_overrides else "nom"})
                    continue
                res["s1"] = s1
                res["s1_source"] = "manuel" if pair["instrument"] in self.s1_overrides else "nom"
                res["notes"] = pair.get("notes", [])
                res["w2"] = os.path.basename(pair["w2"]) if pair.get("w2") else None
                for k in ("w0", "w1"):
                    if isinstance(res.get(k), str):
                        res[k] = os.path.basename(res[k])
                results.append(res)

            anchors = set(self.config["anchors"])
            base = self.config["base"]
            seuil = self.config["alert_threshold"]
            apply_base(results, base)
            target = build_target(results, anchors, manual=self.config["target_manual"])
            enrich(results, target, base=base, alert_threshold=seuil)
            present = {r["name"] for r in results}
            return json_safe({
                "pairs": results,
                "errors": errors,
                "unpaired": [os.path.basename(p) for p in unpaired],
                "target": target,
                "target_manual": self.config["target_manual"],
                "alert_threshold": seuil,
                "base": base,
                "anchors": sorted(a for a in anchors if a in present),
                "anchors_absent": sorted(a for a in anchors if a not in present),
                "n_files": len(paths),
                "filenames": [os.path.basename(p) for p in paths],
            })


def create_router(data_dir: Path) -> APIRouter:
    router = APIRouter(prefix="/api/sendcal", tags=["sendcal"])
    session = SendCalSession(data_dir)

    @router.post("/upload")
    async def upload(files: List[UploadFile] = File(...), replace: bool = False) -> dict:
        staged, rejected, seen = [], [], set()
        with tempfile.TemporaryDirectory(dir=data_dir) as tmp:
            for file in files:
                name = safe_filename(file.filename, "")
                if not name or Path(name).suffix.lower() not in AUDIO_EXT or name.casefold() in seen:
                    rejected.append(file.filename or "?")
                    continue
                seen.add(name.casefold())
                staged.append(await save_upload(file, Path(tmp), MAX_FILE_BYTES, name))
            await run_in_threadpool(session.install, staged, replace)
        return {"accepted": [p.name for p in staged], "rejected": rejected}

    @router.get("/state")
    def state() -> dict:
        return session.state()

    @router.post("/s1")
    def set_s1(body: S1Body) -> dict:
        with session.lock:
            overrides = session.s1_overrides.copy()
            if body.s1 is None or body.s1 == "":
                overrides.pop(body.instrument, None)
            else:
                try:
                    value = parse_db(body.s1)
                except ValueError:
                    raise HTTPException(422, "Niveau d’envoi invalide. Saisissez une valeur en dB, par exemple −15.") from None
                if abs(value) < MIN_S1_DB:
                    raise HTTPException(422, "Écartez le second envoi de 0 dB d’au moins 0,5 dB.")
                overrides[body.instrument] = value
            _save_mapping(session.overrides_path, overrides)
            session.s1_overrides = overrides
        return {"ok": True}

    @router.post("/anchor")
    def set_anchor(body: AnchorBody) -> dict:
        with session.lock:
            anchors = set(session.config["anchors"])
            (anchors.add if body.on else anchors.discard)(body.instrument)
            session.save_config({**session.config, "anchors": sorted(anchors)})
            return {"ok": True, "anchors": session.config["anchors"]}

    @router.post("/config")
    def set_config(body: ConfigBody) -> dict:
        with session.lock:
            config = session.config.copy()
            if body.target != "__unset__":
                if body.target is None or body.target == "":
                    config["target_manual"] = None
                else:
                    try:
                        config["target_manual"] = round(parse_db(body.target), 3)
                    except ValueError:
                        raise HTTPException(422, "Cible invalide.") from None
            if body.alert_threshold is not None:
                try:
                    config["alert_threshold"] = round(abs(parse_db(body.alert_threshold)), 3)
                except ValueError:
                    raise HTTPException(422, "Seuil d'alerte invalide.") from None
            if body.base is not None:
                if body.base not in BASES:
                    raise HTTPException(422, "Base invalide (energy ou k).")
                config["base"] = body.base
            session.save_config(config)
            return {"ok": True, "config": session.config}

    def _export(kind: str) -> Response:
        st = session.state()
        if not st["pairs"]:
            raise HTTPException(400, "Aucun résultat à exporter.")
        if kind == "csv":
            data, mime = to_csv(st["pairs"], st["target"], st["anchors"]), "text/csv; charset=utf-8"
        else:
            data, mime = to_json(st["pairs"], st["target"], st["anchors"]), "application/json"
        return Response(data, media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="sendcal_resultats.{kind}"'})

    @router.get("/export.csv")
    def export_csv() -> Response:
        return _export("csv")

    @router.get("/export.json")
    def export_json() -> Response:
        return _export("json")

    @router.post("/clear")
    def clear() -> dict:
        with session.lock:
            return {"ok": True, "removed": session.clear()}

    router.session = session  # accès pour les tests
    return router
