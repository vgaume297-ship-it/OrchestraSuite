"""Session de calibration : fichiers, mesures, snapshot, tutti, export ZIP.

Aucune dépendance HTTP ici (l'API n'est qu'une couche fine) : les erreurs
sont des ``CalibrationError(status, message)`` en français.

Concurrence :
* ``self.lock`` (RLock) protège tout l'état mutable ; les calculs lourds
  (mesure, écriture, mix, ZIP) se font hors verrou ;
* ``self._cal_lock`` sérialise les calibrations ;
* le snapshot ``Calibration`` est immuable : un export en cours garde sa
  référence même si une nouvelle calibration / un « Vider » arrive ;
* chaque version de mix a son propre verrou et un fichier temporaire unique.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import statistics
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..core.files import atomic_output, safe_filename
from . import mix as mixlib
from . import report as rep
from . import settings as cfg
from . import step1, step2
from . import weights as wtable
from .aiff_chunks import copy_extra_chunks

log = logging.getLogger("suite.calibration")

ALLOWED_EXT = (".aif", ".aiff", ".wav", ".flac", ".mp3")
EXT_HINT = "wav, aiff, flac, mp3"
MIX_KEEP = 3      # versions de mix gardées : une lecture en cours survit aux invalidations
CAL_KEEP = 2      # dossiers de fichiers calibrés gardés (courant + précédent)
MEDIA_TYPES = {".wav": "audio/wav", ".aif": "audio/aiff", ".aiff": "audio/aiff",
               ".flac": "audio/flac", ".mp3": "audio/mpeg"}


def measure_workers() -> int:
    """Limiter le nombre de lectures et de suréchantillonnages simultanés."""
    return max(1, min(4, os.cpu_count() or 2))


class CalibrationError(Exception):
    def __init__(self, status: int, message: str, extra: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra or {}


class _Superseded(Exception):
    """Export remplacé par un job plus récent."""


def _unlink(path) -> None:
    if path is None:
        return
    try:
        os.unlink(str(path))
    except OSError:
        pass


# ------------------------------------------------------------------ mesures

class MeasureCache:
    """Cache disque des mesures (JSON), clé = nom stocké + mtime + taille.

    Le True Peak et les métadonnées ne dépendent pas de ``skip_ms`` : ils sont
    gardés une fois par fichier ; seul le LUFS est indexé par ``skip_ms``.
    """

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        self.entries: Dict[str, Dict[str, Any]] = {}
        self._load()

    @staticmethod
    def _valid(entry):
        def number(x):
            return type(x) in (float, int) and -1e24 < x < 1e24

        if not isinstance(entry, dict):
            return False
        tp, levels = entry.get("tp"), entry.get("lufs")
        return (isinstance(tp, dict) and isinstance(levels, dict)
                and all(number(tp.get(key)) for key in ("peak", "duration", "rate", "channels", "frames"))
                and -300 <= tp["peak"] <= 240 and tp["duration"] > 0
                and all(isinstance(v, list) and len(v) == 2 and number(v[0])
                        and -1000 <= v[0] <= 240 and isinstance(v[1], bool) for v in levels.values()))

    def _load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("version") == 3 and isinstance(data.get("entries"), dict):
                self.entries = {k: v for k, v in data["entries"].items() if self._valid(v)}
        except (OSError, ValueError):
            self.entries = {}

    def _save(self) -> None:
        try:
            with atomic_output(self.path) as tmp:
                tmp.write_text(json.dumps({"version": 3, "entries": self.entries},
                                          ensure_ascii=False, allow_nan=False), encoding="utf-8")
        except (OSError, ValueError) as exc:
            log.warning("Impossible d’enregistrer le cache de mesures. %s", exc)

    def prune(self, keep_names) -> None:
        keep = set(keep_names)
        with self.lock:
            before = len(self.entries)
            self.entries = {k: v for k, v in self.entries.items() if k in keep}
            if len(self.entries) != before:
                self._save()

    @staticmethod
    def _stamp(path: Path) -> Tuple[int, int]:
        st = path.stat()
        return st.st_mtime_ns, st.st_size

    def get(self, path: Path, skip_ms: int) -> Optional[Dict[str, Any]]:
        try:
            mtime, size = self._stamp(path)
        except OSError:
            return None
        with self.lock:
            e = self.entries.get(path.name)
            if not e or e.get("mtime") != mtime or e.get("size") != size:
                return None
            lufs = (e.get("lufs") or {}).get(str(int(skip_ms)))
            if not e.get("tp") or lufs is None:
                return None
            return dict(e["tp"], lufs=lufs[0], fallback=lufs[1])

    def measure(self, path: Path, skip_ms: int) -> Dict[str, Any]:
        """Mesure (ou relit) ``path`` ; ne recalcule que ce qui manque."""
        hit = self.get(path, skip_ms)
        if hit is not None:
            return hit
        mtime, size = self._stamp(path)
        with self.lock:
            e = self.entries.get(path.name)
            if not e or e.get("mtime") != mtime or e.get("size") != size:
                e = {"mtime": mtime, "size": size, "tp": None, "lufs": {}}
            tp = e.get("tp")
        tp, lufs, fallback = step1.measure_file(path, skip_ms, tp)
        if self._stamp(path) != (mtime, size):
            raise ValueError("Le fichier a changé pendant la mesure.")
        with self.lock:
            cur = self.entries.get(path.name)
            if cur and cur.get("mtime") == mtime and cur.get("size") == size:
                e = cur
            e["tp"] = tp
            e.setdefault("lufs", {})[str(int(skip_ms))] = [lufs, fallback]
            self.entries[path.name] = e
            self._save()
        return dict(tp, lufs=lufs, fallback=fallback)


# ------------------------------------------------------------------ modèle

@dataclass
class FileEntry:
    id: str
    name: str          # nom d'origine nettoyé (NFC), extension comprise
    label: str         # libellé d'articulation unique dans la session
    ext: str
    path: Path
    muted: bool = False


@dataclass(frozen=True)
class Calibration:
    """Snapshot immuable d'une calibration : tout rapport/export ne lit QUE ceci."""

    version: int
    created_at: str
    settings: cfg.Settings
    target_step1: float
    target: float
    target_drop_db: float
    drop_limited: bool
    reference_id: Optional[str]
    reference_label: Optional[str]
    clamped: Tuple[str, ...]
    counts: Dict[str, int]
    tracks: Tuple[Dict[str, Any], ...]
    failures: Tuple[Dict[str, str], ...]
    out_dir: Path
    by_id: Dict[str, Dict[str, Any]] = field(default_factory=dict)


def _effective(s: cfg.Settings) -> Dict[str, Any]:
    """Paramètres qui influencent réellement le résultat (pour « stale »)."""
    d = s.to_dict()
    if s.mode != "reference":
        d["reference"] = None
    if s.mode != "fixed":
        d["fixed_lufs"] = None
    if not s.step2:
        d["table"] = d["lam"] = d["lam_estimate"] = None
        d["perc_offset"] = d["perc_offset_db"] = None
    elif not s.perc_offset:
        d["perc_offset_db"] = None
    if not s.crest_comp:
        d["crest_comp_amount"] = None
    return d


# ------------------------------------------------------------------ session

class CalibrationSession:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.upload_dir = self.data_dir / "uploads"
        self.calibrated_dir = self.data_dir / "calibrated"
        self.mix_dir = self.data_dir / "mix"
        self.export_dir = self.data_dir / "export"
        self.manifest_path = self.data_dir / "files.json"
        self.export_path = self.export_dir / "calibration.zip"
        for d in (self.upload_dir, self.calibrated_dir, self.mix_dir, self.export_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._cal_lock = threading.Lock()
        self._export_cond = threading.Condition(self.lock)
        self.settings = cfg.Settings()
        # réglages par défaut choisis dans l'onglet Réglages
        from ..core.prefs import get_store
        store = get_store()
        if store is not None and store.get("calibration"):
            try:
                self.settings = cfg.merge(self.settings, {k: v for k, v in store.get("calibration").items() if k != "reference"})
            except cfg.SettingsError:
                pass
        self.files: Dict[str, FileEntry] = {}
        self.files_gen = 0
        self.calibration: Optional[Calibration] = None
        # Les caches précédents expirent lors de la rotation ordinaire. Ne jamais
        # effacer un ZIP terminé à l'ouverture ou lors d'une nouvelle tentative.
        self._cal_counter = max((int(d.name[1:]) for d in self.calibrated_dir.iterdir()
                                 if re.fullmatch(r"c[0-9]{1,14}", d.name)), default=0)
        self.mix_version = 1 + max((int(p.stem.rpartition("_v")[2]) for p in self.mix_dir.iterdir()
                                    if re.fullmatch(r"(original|calibrated)_v[0-9]{1,14}\.(wav|json)", p.name)), default=0)
        self._mix_locks: Dict[Tuple[str, int], threading.Lock] = {}
        self._export = {"job": 0, "status": "idle", "error": None, "worker": False, "built_job": None}
        self.cache = MeasureCache(self.data_dir / "measure_cache.json")
        self._load_manifest()
        self._restore_measurements = bool(self.files)
        self._restore_lock = threading.Lock()
        self.reset_count = 0

    # ---------------------------------------------------------------- persistance du lot
    def _load_manifest(self) -> None:
        try:
            items = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            items = []
        for it in items if isinstance(items, list) else []:
            try:
                fid, ext = str(it["id"]), str(it["ext"])
                path = self.upload_dir / f"{fid}{ext}"
                if re.fullmatch(r"[a-f0-9]{8}", fid) and ext in ALLOWED_EXT and not path.is_symlink() and path.is_file():
                    name = safe_filename(str(it["name"]))
                    label = self._unique_label(safe_filename(str(it["label"]), "piste"),
                                               [e.label for e in self.files.values()])
                    self.files[fid] = FileEntry(fid, name, label, ext, path, it.get("muted") is True)
            except (KeyError, TypeError):
                continue
        self.cache.prune(e.path.name for e in self.files.values())

    def _save_manifest(self) -> None:
        items = [{"id": e.id, "name": e.name, "label": e.label, "ext": e.ext, "muted": e.muted}
                 for e in self.files.values()]
        with atomic_output(self.manifest_path) as tmp:
            tmp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")

    # ---------------------------------------------------------------- utilitaires
    def ordered(self) -> List[FileEntry]:
        with self.lock:
            return sorted(self.files.values(), key=lambda e: (e.label.casefold(), e.id))

    def entry(self, fid: str) -> FileEntry:
        with self.lock:
            e = self.files.get(str(fid))
        if e is None:
            raise CalibrationError(404, "Fichier inconnu.")
        return e

    def new_id(self) -> str:
        with self.lock:
            while True:
                fid = uuid.uuid4().hex[:8]
                if fid not in self.files:
                    return fid

    def _unique_label(self, base: str, taken) -> str:
        label, n = base or "piste", 2
        folded = {"tutti_calibre", *(t.casefold() for t in taken)}
        while label.casefold() in folded:
            label = f"{base} ({n})"
            n += 1
        return label

    def _measure_many(self, paths: List[Path], skip_ms: int) -> List[Any]:
        """Mesures parallèles ; chaque élément = dict de mesure ou Exception."""
        def one(p):
            try:
                return self.cache.measure(p, skip_ms)
            except Exception as exc:
                return exc
        if not paths:
            return []
        with ThreadPoolExecutor(max_workers=measure_workers()) as pool:
            return list(pool.map(one, paths))

    # ---------------------------------------------------------------- fichiers
    def add_files(self, saved: List[Tuple[str, str, str, Path]], expected_reset=None) -> Dict[str, Any]:
        """``saved`` = [(id, nom d'origine nettoyé, ext, chemin)] déjà écrits sur disque."""
        with self.lock:
            skip = self.settings.skip_ms
        results = self._measure_many([p for _, _, _, p in saved], skip)
        accepted, rejected = [], []
        with self.lock:
            if expected_reset is not None and expected_reset != self.reset_count:
                for _, name, _, path in saved:
                    _unlink(path)
                    rejected.append({"name": name, "error": "Le lot a été vidé pendant l’import."})
                self.cache.prune(e.path.name for e in self.files.values())
                return {"accepted": [], "rejected": rejected}
            taken = [e.label for e in self.files.values()]
            for (fid, name, ext, path), res in zip(saved, results):
                if isinstance(res, Exception):
                    _unlink(path)
                    rejected.append({"name": name, "error": str(res) if isinstance(res, ValueError) else
                                     "Fichier audio illisible. Vérifiez le format ou exportez une nouvelle copie en WAV."})
                    continue
                label = self._unique_label(step1.clean_label(name), taken)
                taken.append(label)
                self.files[fid] = FileEntry(fid, name, label, ext, path)
                accepted.append(fid)
            if accepted:
                self.files_gen += 1
                self._reset_calibration_locked()
                self._save_manifest()
        return {"accepted": accepted, "rejected": rejected}

    def set_mute(self, fid: str, muted: bool) -> None:
        with self.lock:
            e = self.entry(fid)
            if e.muted == bool(muted):
                return
            e.muted = bool(muted)
            self._bump_mix_locked()
            self._save_manifest()
            if self.calibration is not None:
                self._start_export_locked(delay=0.5)   # rafale de mutes → un seul export

    def clear(self) -> None:
        with self.lock:
            self.files.clear()
            self.reset_count += 1
            self.files_gen += 1
            self._reset_calibration_locked()
            for d in (self.upload_dir, self.calibrated_dir, self.mix_dir, self.export_dir):
                shutil.rmtree(d, ignore_errors=True)
                d.mkdir(parents=True, exist_ok=True)
            self._mix_locks.clear()
            self._save_manifest()
            self.cache.prune(())

    # ---------------------------------------------------------------- paramètres
    def update_settings(self, raw: Optional[Dict[str, Any]]) -> cfg.Settings:
        try:
            with self.lock:
                self.settings = cfg.merge(self.settings, raw)
                return self.settings
        except cfg.SettingsError as exc:
            raise CalibrationError(422, str(exc)) from None

    def ensure_measured(self) -> None:
        """Mesure (cache) les fichiers pour le skip_ms courant — appelé après un POST."""
        with self.lock:
            skip = self.settings.skip_ms
            paths = [e.path for e in self.files.values()]
        missing = [p for p in paths if self.cache.get(p, skip) is None]
        self._measure_many(missing, skip)

    def stale_reasons(self) -> List[str]:
        with self.lock:
            cal, cur = self.calibration, self.settings
        if cal is None:
            return []
        a, b = _effective(cal.settings), _effective(cur)
        reasons = []
        for k, v in a.items():
            # le curseur des percussions est ignoré tant que la case au-dessus
            # est décochée (côté snapshot OU côté courant)
            if k == "perc_offset_db" and (a.get("perc_offset") is not True
                                          or b.get("perc_offset") is not True):
                continue
            # idem pour la compensation des attaques : le curseur de part
            # n'est pas pertinent tant que la case n'est pas cochée des deux côtés
            if k == "crest_comp_amount" and (a.get("crest_comp") is not True
                                             or b.get("crest_comp") is not True):
                continue
            if v != b[k]:
                reasons.append(k)
        return reasons

    # ---------------------------------------------------------------- calibration
    def _reset_calibration_locked(self) -> None:
        self.calibration = None
        self._bump_mix_locked()
        self._invalidate_export_locked()

    def calibrate(self, raw: Optional[Dict[str, Any]] = None) -> Calibration:
        with self._cal_lock:
            settings = self.update_settings(raw)
            with self.lock:
                entries = self.ordered()
                files_gen = self.files_gen
            if not entries:
                raise CalibrationError(400, "Aucun fichier à calibrer.")
            try:
                wtable.load_weights()
            except wtable.WeightsError as exc:
                raise CalibrationError(500, str(exc)) from None

            failures: List[Dict[str, str]] = []
            measures = self._measure_many([e.path for e in entries], settings.skip_ms)
            ok_entries, recs = [], {}
            for e, m in zip(entries, measures):
                if isinstance(m, Exception):
                    failures.append({"id": e.id, "name": e.name, "error": f"mesure impossible : {m}"})
                else:
                    ok_entries.append(e)
                    recs[e.id] = m
            if not ok_entries:
                raise CalibrationError(400, "Aucun fichier mesurable.", {"failures": failures})

            # Comme Balance : gains calculés sur les mesures arrondies au centième
            # (LUFS au plus proche, True Peak arrondi VERS LE HAUT pour ne jamais
            # dépasser la limite à cause de l'arrondi).
            lufs_map = {e.id: round(recs[e.id]["lufs"], 2) for e in ok_entries}
            peak_map = {e.id: math.ceil(recs[e.id]["peak"] * 100 - 1e-9) / 100 for e in ok_entries}
            order = [e.id for e in ok_entries]
            try:
                target, ref_id = step1.step1_target(lufs_map, mode=settings.mode, reference=settings.reference,
                                                    fixed=settings.fixed_lufs, order=order)
            except ValueError as exc:
                raise CalibrationError(422, str(exc)) from None

            # Crête de chaque piste (true peak − LUFS) : mesurées AVANT tout gain,
            # donc indépendantes du gain appliqué. skip_ms ne touche pas au True
            # Peak (le paramètre ne rogne que la mesure LUFS).
            crest_map = {e.id: recs[e.id]["peak"] - recs[e.id]["lufs"] for e in ok_entries}
            crest_ref = None
            corrections = {e.id: 0.0 for e in ok_entries}
            crest_limited = {e.id: False for e in ok_entries}

            weights, gains2 = {}, {}
            for e in ok_entries:
                res = wtable.resolve(e.label, table=settings.table)
                weights[e.id] = res
                gains2[e.id] = step2.step2_gain(res, enabled=settings.step2, lam=settings.lam,
                                                lam_estimate=settings.lam_estimate,
                                                perc_offset=settings.perc_offset,
                                                perc_offset_db=settings.perc_offset_db)
            # Offset percussions réellement appliqué par piste (0 dB si la piste
            # n'est pas une percussion ou si l'option est éteinte) — pour le
            # rapport et l'UI, pas pour recalculer quoi que ce soit.
            perc_applied = {
                e.id: (min(0.0, step2.clamp_perc_offset(settings.perc_offset_db))
                       if settings.step2 and settings.perc_offset
                       and step2.perc_offset_applies(weights[e.id]) else 0.0)
                for e in ok_entries
            }
            if settings.crest_comp:
                if settings.mode == "reference" and ref_id in crest_map:
                    crest_ref = crest_map[ref_id]          # crête du fichier de référence
                else:
                    crest_ref = float(statistics.median(list(crest_map.values())))  # médiane du lot
                for e in ok_entries:
                    # tous les instruments : les percussions cumulent avec
                    # leur offset (borne −12 dB ci-dessous), célesta et
                    # vibraphone sont compensées même sans offset.
                    corrections[e.id] = step2.crest_comp_correction(
                        crest_map[e.id], crest_ref, settings.crest_comp_amount)
                    # borne cumulée : offset + correction ≥ PERC_OFFSET_MIN
                    # (−12 dB, même borne que l'offset seul).
                    if perc_applied[e.id] + corrections[e.id] < step2.PERC_OFFSET_MIN:
                        corrections[e.id] = step2.PERC_OFFSET_MIN - perc_applied[e.id]
                        crest_limited[e.id] = True

            gains1, totals, meta = step2.resolve_gains(
                lufs_map, peak_map, gains2, target, true_peak_limit=settings.true_peak_limit,
                max_target_drop=settings.max_target_drop)
            # Compensation des attaques : ajoutée une seule fois, après λ,
            # indépendamment de l'activation de l'étape 2. Elle ne fait QUE
            # baisser le gain (correction ≤ 0) : la limite de True Peak reste
            # donc respectée, et le gain exporté dans le ZIP l'inclut déjà.
            for e in ok_entries:
                totals[e.id] += corrections[e.id]

            with self.lock:
                self._cal_counter += 1
                version = self._cal_counter
            out_dir = self.calibrated_dir / f"c{version}"
            out_dir.mkdir(parents=True, exist_ok=True)

            def write(e: FileEntry) -> Dict[str, Any]:
                fmt, subtype, out_ext = step1.output_format(e.path)
                dest = out_dir / f"{e.id}{out_ext}"
                track = {
                    "id": e.id, "name": e.name, "label": e.label,
                    "download_name": f"{e.label}{out_ext}",
                    "lufs": lufs_map[e.id], "peak": peak_map[e.id],
                    "duration": recs[e.id]["duration"], "fallback": recs[e.id]["fallback"],
                    "gain1_db": gains1[e.id], "gain2_db": gains2[e.id], "gain_total_db": totals[e.id],
                    "perc_offset_db": perc_applied[e.id],
                    "crest_db": crest_map[e.id],
                    "crest_ref_db": crest_ref,
                    "crest_comp_db": corrections[e.id] if settings.crest_comp else None,
                    "crest_comp_limited": (crest_limited[e.id] if settings.crest_comp else None),
                    "lufs_after": lufs_map[e.id] + totals[e.id],
                    "peak_after": peak_map[e.id] + totals[e.id],
                    "peak_limited": e.id in meta["clamped"],
                    "weight": wtable.to_dict(weights[e.id]),
                    "output_format": f"{fmt} {subtype}",
                    "output_ext": out_ext,
                    "path": None, "ok": False, "error": None, "chunks_copied": [],
                }
                try:
                    step1.write_gain(e.path, dest, totals[e.id], fmt, subtype)
                    if fmt == "AIFF":
                        track["chunks_copied"] = copy_extra_chunks(e.path, dest)
                    track["path"] = str(dest)
                    track["ok"] = True
                except Exception as exc:
                    _unlink(dest)
                    track["error"] = f"écriture impossible : {exc}"
                return track

            with ThreadPoolExecutor(max_workers=measure_workers()) as pool:
                tracks = list(pool.map(write, ok_entries))
            failures += [{"id": t["id"], "name": t["name"], "error": t["error"]} for t in tracks if not t["ok"]]
            with self.lock:
                changed = self.files_gen != files_gen
            if changed:
                shutil.rmtree(out_dir, ignore_errors=True)
                raise CalibrationError(409, "Le lot a changé pendant la calibration. Relancez le calcul.")
            if not any(t["ok"] for t in tracks):
                shutil.rmtree(out_dir, ignore_errors=True)
                raise CalibrationError(500, "Écriture des fichiers calibrés impossible.", {"failures": failures})

            ref_label = next((e.label for e in ok_entries if e.id == ref_id), None)
            cal = Calibration(
                version=version,
                created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                settings=settings,
                target_step1=float(target),
                target=float(meta["target"]),
                target_drop_db=float(meta["target_drop_db"]),
                drop_limited=bool(meta["drop_limited"]),
                reference_id=ref_id,
                reference_label=ref_label,
                clamped=tuple(meta["clamped"]),
                counts=step2.summarize(weights.values()),
                tracks=tuple(tracks),
                failures=tuple(failures),
                out_dir=out_dir,
                by_id={t["id"]: t for t in tracks},
            )
            with self.lock:
                if self.files_gen != files_gen:
                    shutil.rmtree(out_dir, ignore_errors=True)
                    raise CalibrationError(409, "Le lot a changé pendant la calibration. Relancez le calcul.")
                self.calibration = cal
                self._bump_mix_locked()
                self._purge_calibrated_locked()
                self._start_export_locked()
            return cal

    def _purge_calibrated_locked(self) -> None:
        dirs = []
        for d in self.calibrated_dir.iterdir():
            if d.is_dir() and not d.is_symlink() and re.fullmatch(r"c[0-9]{1,14}", d.name):
                dirs.append((int(d.name[1:]), d))
        for _, d in sorted(dirs, reverse=True)[CAL_KEEP:]:
            shutil.rmtree(d, ignore_errors=True)

    # ---------------------------------------------------------------- état (lecture seule)
    def file_record(self, e: FileEntry, cal: Optional[Calibration], skip_ms: int, table: str,
                    rows: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
        m = self.cache.get(e.path, skip_ms) or {}
        try:
            weight = wtable.to_dict(wtable.resolve(e.label, table=table))
        except wtable.WeightsError:
            weight = None
        t = cal.by_id.get(e.id) if cal else None
        calibrated = bool(t and t["ok"])
        return {
            "id": e.id,
            "name": e.name,
            "label": e.label,
            "ext": e.ext,
            "duration": rep.r2(m.get("duration")) if m.get("duration") is not None else None,
            "rate": m.get("rate"),
            "channels": m.get("channels"),
            "lufs": rep.r2(m.get("lufs")),
            "peak": rep.r2(m.get("peak")),
            "fallback": m.get("fallback"),
            "measured": bool(m),
            "muted": e.muted,
            "weight": weight,
            "calibrated": calibrated,
            "gain_db": rep.r2(t["gain_total_db"]) if t else None,
            "gain1_db": rep.r2(t["gain1_db"]) if t else None,
            "gain2_db": rep.r2(t["gain2_db"]) if t else None,
            "lufs_after": rep.r2(t["lufs_after"]) if t else None,
            "peak_limited": t["peak_limited"] if t else None,
            "error": t["error"] if t else None,
            "calibration": (rows or {}).get(e.id) if t else None,
        }

    def state(self) -> Dict[str, Any]:
        if self._restore_measurements:
            with self._restore_lock:
                if self._restore_measurements:
                    self.ensure_measured()
                    self._restore_measurements = False
        with self.lock:
            entries = self.ordered()
            settings = self.settings
            cal = self.calibration
            mixv = self.mix_version
        muted = {e.id for e in entries if e.muted}
        rows = {r["id"]: r for r in rep.report_rows(cal, muted)} if cal else {}
        files = [self.file_record(e, cal, settings.skip_ms, settings.table, rows) for e in entries]
        stale = self.stale_reasons()
        try:
            counts = step2.summarize(wtable.resolve(e.label, table=settings.table) for e in entries)
            weights_error = None
        except wtable.WeightsError as exc:
            counts, weights_error = {}, str(exc)
        return {
            "settings": settings.to_dict(),
            "files": files,
            "calibration": rep.calibration_summary(cal) if cal else None,
            "stale": bool(stale),
            "stale_reasons": stale,
            "mix_version": mixv,
            "export": self.export_status(),
            "counts": counts,
            "weights_error": weights_error,
        }

    def report(self) -> Dict[str, Any]:
        with self.lock:
            cal = self.calibration
            muted = {e.id for e in self.files.values() if e.muted}
        if cal is None:
            raise CalibrationError(400, "Lancez d’abord la calibration.")
        return {
            "calibration": rep.calibration_summary(cal),
            "report": rep.report_rows(cal, muted),
            "daw": rep.daw_rows(cal),
            "stale": bool(self.stale_reasons()),
        }

    # ---------------------------------------------------------------- fichiers servis
    def audio_path(self, fid: str, which: str) -> Tuple[Path, str]:
        e = self.entry(fid)
        if which == "original":
            return e.path, e.name
        with self.lock:
            cal = self.calibration
        t = cal.by_id.get(e.id) if cal else None
        if not t or not t["ok"] or not t["path"] or not Path(t["path"]).is_file():
            raise CalibrationError(404, "Fichier pas encore calibré.")
        return Path(t["path"]), t["download_name"]

    # ---------------------------------------------------------------- tutti
    def _bump_mix_locked(self) -> None:
        self.mix_version += 1
        self._purge_mix_locked()

    def _mix_paths(self, which: str, v: int) -> Tuple[Path, Path]:
        base = self.mix_dir / f"{which}_v{v}"
        return base.with_suffix(".wav"), base.with_suffix(".json")

    def _purge_mix_locked(self) -> None:
        keep_from = self.mix_version - MIX_KEEP + 1
        for p in list(self.mix_dir.glob("*_v*.*")):
            ver = p.stem.rpartition("_v")[2]
            if re.fullmatch(r"(original|calibrated)_v[0-9]{1,14}\.(wav|json)", p.name) and int(ver) < keep_from:
                p.unlink(missing_ok=True)
        for key in [k for k in self._mix_locks if k[1] < keep_from]:
            self._mix_locks.pop(key, None)

    @staticmethod
    def _cached_mix(wav, meta):
        if not wav.is_file() or not meta.is_file():
            return None
        try:
            value = json.loads(meta.read_text(encoding="utf-8"))
            if isinstance(value, dict) and {"rate", "duration", "channels", "version"} <= value.keys():
                return value
        except (ValueError, OSError):
            pass
        return None

    def mix_info(self, which: str, v: Optional[int] = None) -> Dict[str, Any]:
        with self.lock:
            current = self.mix_version
        v = current if v is None else int(v)
        wav, meta = self._mix_paths(which, v)
        data = self._cached_mix(wav, meta)
        return {**(data or {}), "which": which, "version": v, "current_version": current, "ready": data is not None}

    def ensure_mix(self, which: str, v: Optional[int] = None,
                   should_cancel: Optional[Callable[[], bool]] = None) -> Tuple[Path, Dict[str, Any]]:
        """Chemin du tutti ``which`` à la version ``v`` (génère la version courante si besoin).

        Une version passée n'est jamais régénérée avec l'état courant : servie
        si elle existe encore sur disque, sinon 410.
        """
        if which not in ("original", "calibrated"):
            raise CalibrationError(422, "« which » doit valoir original ou calibrated.")
        with self.lock:
            current = self.mix_version
            v = current if v is None else int(v)
            wav, meta = self._mix_paths(which, v)
            info = self._cached_mix(wav, meta)
            if info is not None:
                return wav, info
            if v != current:
                if 0 < v < current:
                    raise CalibrationError(410, "Cette version du mix a expiré. Rechargez le tutti.")
                raise CalibrationError(404, "Version de mix inconnue.")
            cal = self.calibration
            if which == "calibrated":
                if cal is None:
                    raise CalibrationError(400, "Lancez d’abord la calibration.")
                muted = {e.id for e in self.files.values() if e.muted}
                paths = [Path(t["path"]) for t in cal.tracks if t["ok"] and t["id"] not in muted]
            else:
                paths = [e.path for e in self.ordered() if not e.muted]
            limit = cal.settings.true_peak_limit if cal else step1.TARGET_TRUE_PEAK_DB
            lock = self._mix_locks.setdefault((which, v), threading.Lock())
        if not paths:
            raise CalibrationError(400, "Aucun fichier à mixer (toutes les pistes sont muettes ?).")
        with lock:
            info = self._cached_mix(wav, meta)
            if info is not None:
                return wav, info
            try:
                with atomic_output(wav) as tmp:
                    info = mixlib.write_mix(paths, tmp, limit, should_cancel)
                    data = {"which": which, "version": v, **info}
                    with atomic_output(meta) as tmp_meta:
                        tmp_meta.write_text(json.dumps(data, allow_nan=False), encoding="utf-8")
            except mixlib.MixCancelled:
                raise
            except Exception as exc:
                meta.unlink(missing_ok=True)
                raise CalibrationError(500, f"Impossible de créer le mix. {exc}") from None
            return wav, data

    # ---------------------------------------------------------------- export ZIP
    def _invalidate_export_locked(self) -> None:
        self._export["job"] += 1
        self._export["status"] = "busy" if self._export["worker"] else "idle"
        self._export["error"] = None
        self._export["built_job"] = None
        self._export_cond.notify_all()

    def _archive_info(self) -> Optional[Dict[str, Any]]:
        try:
            if self.export_path.is_symlink() or not self.export_path.is_file():
                return None
            info = self.export_path.stat()
        except OSError:
            return None
        return {"revision": f"{info.st_mtime_ns}-{info.st_size}", "size": info.st_size,
                "created_at": datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat(timespec="seconds")}

    def saved_export(self, revision: str) -> Path:
        """Isoler le ZIP annoncé, même si un autre calcul se termine pendant son envoi."""
        with self.lock:
            info = self._archive_info()
            if info is None or revision != info["revision"]:
                raise CalibrationError(409, "L’archive a changé. Actualisez la page pour télécharger le dernier export.")
            served = self.export_dir / f"download_{uuid.uuid4().hex}.zip"
            try:
                os.link(self.export_path, served)
            except OSError:
                try:
                    shutil.copyfile(self.export_path, served)
                except OSError as exc:
                    _unlink(served)
                    raise CalibrationError(507, "Impossible de préparer le téléchargement du ZIP.") from exc
            return served

    def export_status(self) -> Dict[str, Any]:
        with self.lock:
            info = self._archive_info()
            ready = self._export["status"] == "ready" and info is not None
            return {
                "status": "idle" if not info and self._export["status"] == "ready" else self._export["status"],
                "ready": ready,
                "busy": self._export["status"] == "busy",
                "error": self._export["error"],
                "size": info["size"] if ready else 0,
                "revision": info["revision"] if ready else None,
                "previous": info if not ready else None,
                "calibration_version": self._export.get("cal_version") if ready else None,
            }

    def start_export(self, delay: float = 0.0) -> Dict[str, Any]:
        """(Re)lance la génération du ZIP en tâche de fond."""
        with self.lock:
            if self.calibration is None:
                raise CalibrationError(400, "Lancez d’abord la calibration.")
            self._start_export_locked(delay)
        return self.export_status()

    def _start_export_locked(self, delay: float = 0.0) -> None:
        self._export["job"] += 1
        self._export["status"] = "busy"     # posé AVANT le démarrage du thread (pas de course)
        self._export["error"] = None
        if not self._export["worker"]:
            self._export["worker"] = True
            try:
                threading.Thread(target=self._export_worker, args=(delay,), daemon=True,
                                 name="calibration-export").start()
            except RuntimeError as exc:
                message = "L’export du ZIP n’a pas pu démarrer. Relancez l’export."
                self._export.update(worker=False, status="error", error=message)
                self._export_cond.notify_all()
                log.warning("%s (%s)", message, exc)

    def ensure_export_started(self) -> Dict[str, Any]:
        with self.lock:
            st = self._export["status"]
            if st == "busy" or (st == "ready" and self._archive_info()):
                return self.export_status()
        return self.start_export()

    def _export_worker(self, delay: float) -> None:
        if delay:
            time.sleep(delay)
        while True:
            with self.lock:
                job = self._export["job"]
                cal = self.calibration
                if cal is None:
                    self._export.update(worker=False, status="idle")
                    self._export_cond.notify_all()
                    return
                muted = {e.id for e in self.files.values() if e.muted}
                mixv = self.mix_version
            def cancelled(expected=job) -> bool:
                return self._export["job"] != expected

            tmp = None
            try:
                self.export_dir.mkdir(parents=True, exist_ok=True)
                fd, tmp = tempfile.mkstemp(dir=str(self.export_dir), suffix=".zip.part")
                os.close(fd)
                self._build_zip(tmp, cal, muted, mixv, cancelled)
            except (_Superseded, mixlib.MixCancelled):
                _unlink(tmp)
                continue
            except Exception as exc:
                _unlink(tmp)
                with self.lock:
                    if cancelled():
                        continue          # l'état a changé : on régénère, sans erreur
                    log.warning("Export ZIP impossible : %s", exc)
                    msg = exc.message if isinstance(exc, CalibrationError) else str(exc)
                    self._export.update(worker=False, status="error", error=msg)
                    self._export_cond.notify_all()
                    return
            with self.lock:
                if cancelled():
                    _unlink(tmp)
                    continue
                try:
                    os.replace(tmp, self.export_path)
                except OSError as exc:
                    _unlink(tmp)
                    self._export.update(worker=False, status="error", error=str(exc))
                    self._export_cond.notify_all()
                    return
                self._export.update(worker=False, status="ready", error=None, built_job=job,
                                    cal_version=cal.version)
                self._export_cond.notify_all()
                return

    def _build_zip(self, dest: str, cal: Calibration, muted, mixv: int, cancelled) -> None:
        def check():
            if cancelled():
                raise _Superseded()

        tutti_info = None
        active = [t for t in cal.tracks if t["ok"] and t["id"] not in muted]
        with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            for t in cal.tracks:
                if not t["ok"]:
                    continue
                check()
                zf.write(t["path"], arcname=t["download_name"], compress_type=zipfile.ZIP_STORED)
            if active:
                check()
                try:
                    path, tutti_info = self.ensure_mix("calibrated", mixv, should_cancel=cancelled)
                except CalibrationError:
                    check()
                    raise
                zf.write(str(path), arcname="tutti_calibre.wav", compress_type=zipfile.ZIP_STORED)
            check()
            zf.writestr("calibration.json", rep.calibration_json(cal, muted, tutti_info))
            zf.writestr("DAW_LOGIC.txt", rep.daw_text(cal))
            zf.writestr("rapport.csv", rep.report_csv(cal, muted))

    def wait_export(self, timeout: float = 600.0) -> Path:
        """Démarre l'export si besoin et attend qu'il soit prêt (filet du téléchargement)."""
        self.ensure_export_started()
        deadline = time.monotonic() + timeout
        with self.lock:
            while True:
                st = self._export["status"]
                if st == "ready":
                    info = self._archive_info()
                    if info is not None:
                        return self.saved_export(info["revision"])
                    self._start_export_locked()
                if st == "error":
                    raise CalibrationError(500, f"Export impossible : {self._export['error']}")
                if st == "idle":
                    if self.calibration is None:
                        raise CalibrationError(400, "Lancez d’abord la calibration.")
                    self.start_export()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CalibrationError(503, "L’export du ZIP dépasse le délai prévu. Réessayez.")
                self._export_cond.wait(min(remaining, 1.0))
