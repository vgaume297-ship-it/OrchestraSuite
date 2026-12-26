"""Somme des pistes actives, alignées à l’échantillon zéro.

Le mix utilise la fréquence la plus élevée du lot. Les échantillons sont
additionnés en double précision avant une unique atténuation de crête.
"""

from __future__ import annotations

import math
import tempfile
from contextlib import ExitStack
from fractions import Fraction
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from ..core.audio import stream_peak
from .step1 import TARGET_TRUE_PEAK_DB, true_peak_db

PEAK_LIMIT_DB = TARGET_TRUE_PEAK_DB
MIX_BLOCK = 131072


class MixCancelled(Exception):
    """Génération interrompue car une version plus récente a été demandée."""


def _check(should_cancel):
    if should_cancel is not None and should_cancel():
        raise MixCancelled()


def _describe(paths):
    if not paths:
        raise ValueError("Aucune piste à sommer.")
    infos = [sf.info(str(p)) for p in paths]
    rate = max(i.samplerate for i in infos)
    channels = max(i.channels for i in infos)
    frames = max(math.ceil(i.frames * rate / i.samplerate) for i in infos)
    if not frames:
        raise ValueError("Les pistes sont vides.")
    return {"files": len(paths), "channels": channels, "rate": rate, "frames": frames}


def _slice(stream, start, stop, rate):
    """Ramener un intervalle du mix à la source, en préservant la phase du filtre."""
    if rate == stream.samplerate:
        if start >= len(stream):
            return None
        stream.seek(start)
        return stream.read(stop - start, always_2d=True, dtype="float64")
    ratio = Fraction(rate, stream.samplerate)
    up, down = ratio.numerator, ratio.denominator
    if start * down >= len(stream) * up:
        return None
    # Aligner l'origine sur un multiple du dénominateur pour retrouver la
    # grille temporelle absolue. La marge couvre les deux côtés du FIR.
    left = max(0, ((start * down // up - 32) // down) * down)
    right = min(len(stream), (stop * down + up - 1) // up + 32)
    stream.seek(left)
    data = stream.read(right - left, always_2d=True, dtype="float64")
    converted = resample_poly(data, up, down, axis=0)
    pos = start - left * up // down
    return converted[pos:pos + stop - start]


def _mixed_blocks(paths, info, gains_db, should_cancel):
    if gains_db is not None and len(gains_db) != len(paths):
        raise ValueError("Chaque fichier doit avoir un gain.")
    gains = [1.0] * len(paths) if gains_db is None else [10 ** (float(db) / 20) for db in gains_db]
    with ExitStack() as stack:
        # Préserver des descripteurs pour les autres requêtes quand le lot est très grand.
        streams = ([stack.enter_context(sf.SoundFile(str(p))) for p in paths] if len(paths) <= 64 else [])
        for start in range(0, info["frames"], MIX_BLOCK):
            stop = min(start + MIX_BLOCK, info["frames"])
            mix = np.zeros((stop - start, info["channels"]), dtype=np.float64)
            for i, path in enumerate(paths):
                _check(should_cancel)
                if streams:
                    data = _slice(streams[i], start, stop, info["rate"])
                else:
                    with sf.SoundFile(str(path)) as stream:
                        data = _slice(stream, start, stop, info["rate"])
                if data is None:
                    continue
                if not np.isfinite(data).all():
                    raise ValueError(f"Signal invalide dans « {Path(path).name} ».")
                # Une piste mono est dupliquée. Les canaux absents d'une piste
                # multicanal restent silencieux.
                width = info["channels"] if data.shape[1] == 1 else data.shape[1]
                mix[:len(data), :width] += data * gains[i]
            yield mix


def mix_files(paths, gains_db=None, should_cancel=None):
    """Renvoyer le mix en mémoire pour les appels Python sur de courtes pistes."""
    info = _describe(paths)
    mix = np.empty((info["frames"], info["channels"]), dtype=np.float64)
    pos = 0
    for block in _mixed_blocks(paths, info, gains_db, should_cancel):
        mix[pos:pos + len(block)] = block
        pos += len(block)
    return mix, info["rate"], {k: info[k] for k in ("files", "channels", "rate")}


def write_mix(paths, dest, limit_db=PEAK_LIMIT_DB, should_cancel=None):
    """Rendre le tutti par blocs en PCM 24 bits, sans écrêter la somme intermédiaire."""
    info = _describe(paths)
    rate, channels = info["rate"], info["channels"]
    with tempfile.TemporaryDirectory(dir=Path(dest).parent) as temp:
        raw = Path(temp) / "sum.w64"
        with sf.SoundFile(str(raw), "w", samplerate=rate, channels=channels, format="W64", subtype="DOUBLE") as f:
            for block in _mixed_blocks(paths, info, None, should_cancel):
                f.write(block)
        _check(should_cancel)
        with sf.SoundFile(str(raw)) as src:
            peak = stream_peak(src, block=MIX_BLOCK, before_read=lambda: _check(should_cancel))
            attenuation = min(0.0, limit_db - 20 * math.log10(peak + 1e-12))
            gain = 10 ** (attenuation / 20.0)
            fmt = "RF64" if len(src) * channels * 3 >= 2**32 - 4096 else "WAV"
            src.seek(0)
            with sf.SoundFile(str(dest), "w", samplerate=rate, channels=channels, format=fmt, subtype="PCM_24") as dst:
                for samples in src.blocks(blocksize=MIX_BLOCK, dtype="float64", always_2d=True):
                    _check(should_cancel)
                    dst.write(samples * gain)
    return {"files": len(paths), "rate": rate, "channels": channels, "duration": round(info["frames"] / rate, 3),
            "attenuation_db": round(attenuation, 2), "true_peak_limit_db": limit_db}


def true_peak(mix):
    """True Peak (dBTP, ×4) de la somme — canal par canal, pour limiter la mémoire.

    Même mesure que celle de l'étape 1 : un simple pic d'échantillon raterait
    les dépassements inter-échantillons.
    """
    if mix.size == 0:
        return -120.0
    if mix.ndim == 1:
        return float(true_peak_db(mix))
    return max(
        float(true_peak_db(np.ascontiguousarray(mix[:, c])))
        for c in range(mix.shape[1])
    )


def normalize_true_peak(mix, limit_db=PEAK_LIMIT_DB):
    """(audio, atténuation_dB) — une seule atténuation uniforme sur la somme.

    Une correction commune préserve les rapports de niveau entre pistes.
    """
    tp = true_peak(mix)
    if tp <= limit_db:
        return mix, 0.0
    attenuation = limit_db - tp
    return mix * float(10.0 ** (attenuation / 20.0)), float(attenuation)
