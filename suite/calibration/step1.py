"""Mesure LUFS, contrôle des crêtes et ajustement des niveaux par articulation.

Pour les sons de moins de 400 ms, la pondération K est appliquée à tout
le signal sans seuil de sélection. Le silence est représenté par −120 LUFS.
"""

from __future__ import annotations

import os
import re

import numpy as np
import soundfile as sf

from ..core.audio import loudness_blocks, peak_amplitude, stream_peak

TARGET_TRUE_PEAK_DB = -1.0
MIN_LUFS_REMAIN_MS = 50.0   # matière minimale après skip pour calculer le LUFS
SILENCE_LUFS = -120.0
TP_BLOCK = 1 << 18          # échantillons par bloc pour le True Peak


def true_peak_db(data, block: int = TP_BLOCK) -> float:
    """Crête en dBTP de la piste, suréchantillonnée quatre fois."""
    samples = np.asarray(data)
    if samples.size == 0:
        return SILENCE_LUFS
    if samples.dtype not in (np.float32, np.float64):
        samples = samples.astype(np.float32)
    peak = peak_amplitude(len(samples), lambda lo, hi: samples[lo:hi], block=block)
    return float(20 * np.log10(peak + 1e-12))


def clean_label(name) -> str:
    """Nom d'articulation lisible : sans extension ni suffixe __hex8."""
    stem = os.path.splitext(os.path.basename(str(name)))[0]
    return re.sub(r"__[0-9a-fA-F]{8}$", "", stem)


def _offset(length, rate, skip_ms):
    """Ignorer une attaque uniquement si la plage restante mesure au moins 50 ms."""
    start = int(rate * float(skip_ms or 0) / 1000)
    return start if start > 0 and length - start >= rate * MIN_LUFS_REMAIN_MS / 1000 else 0


def measure_lufs(data, rate, skip_ms=0):
    """Renvoyer le niveau en LUFS et l’indicateur de mesure sans seuil."""
    samples = np.asarray(data)[_offset(len(data), rate, skip_ms):]
    if samples.ndim == 1:
        samples = samples[:, None]
    blocks = (samples[i:i + TP_BLOCK] for i in range(0, len(samples), TP_BLOCK))
    return loudness_blocks(blocks, rate, samples.shape[1])


def measure_file(path, skip_ms, tp=None):
    """Mesurer une piste par blocs. Le saut de l’attaque ne touche jamais les crêtes."""
    with sf.SoundFile(str(path)) as stream:
        n, rate = len(stream), stream.samplerate
        if not n:
            raise ValueError("fichier vide (0 échantillon)")
        if not 1 <= stream.channels <= 5:
            raise ValueError("La mesure LUFS accepte de un à cinq canaux.")
        if tp is None:
            peak = stream_peak(stream, block=TP_BLOCK)
            tp = {"peak": float(20 * np.log10(peak + 1e-12)), "duration": n / rate,
                  "rate": rate, "channels": stream.channels, "frames": n}
        start = _offset(n, rate, skip_ms)
        stream.seek(start)
        blocks = stream.blocks(blocksize=65536, frames=n - start, dtype="float64", always_2d=True)
        lufs, fallback = loudness_blocks(blocks, rate, stream.channels)
        return tp, lufs, fallback


def measure(data, rate, skip_ms=0):
    """(lufs, peak_db, duration, fallback).

    skip_ms ne rogne que le LUFS ; le True Peak porte toujours sur le fichier
    entier (anti-clipping). Lève ValueError sur un fichier vide (0
    échantillon donnerait un LUFS NaN qui contaminerait tout le lot).
    """
    n = len(data) if getattr(data, "ndim", 1) >= 1 else 0
    if n == 0:
        raise ValueError("fichier vide (0 échantillon)")
    duration = n / float(rate)
    peak = true_peak_db(data)
    lufs, fallback = measure_lufs(data, rate, skip_ms)
    return float(lufs), float(peak), float(duration), fallback


def load_file(path, dtype: str = "float32"):
    """Lecture complète (float32 par défaut : moitié moins de mémoire)."""
    data, rate = sf.read(str(path), always_2d=False, dtype=dtype)
    return data, rate


# ----------------------------------------------------------------- écriture

_NATIVE = {".aif": "AIFF", ".aiff": "AIFF", ".wav": "WAV", ".flac": "FLAC"}


def output_format(src_path) -> tuple:
    """(format soundfile, sous-type, extension) du fichier calibré.

    Même format et même résolution que la source quand c'est possible. Les
    sources que libsndfile lit mais ne sait pas réécrire telles quelles
    (MP3, sous-type exotique…) sont écrites en **WAV 24 bits** avec
    l'extension ``.wav`` — jamais silencieusement abandonnées.
    """
    ext = os.path.splitext(str(src_path))[1].lower()
    try:
        subtype = sf.info(str(src_path)).subtype
    except Exception:
        subtype = None
    fmt = _NATIVE.get(ext)
    if fmt and subtype and sf.check_format(fmt, subtype):
        return fmt, subtype, ext
    if subtype in ("FLOAT", "DOUBLE"):
        return "WAV", subtype, ".wav"
    return "WAV", "PCM_24", ".wav"


def write_gain(src_path, dest_path, gain_db: float, fmt: str, subtype: str,
               block: int = 1 << 18) -> None:
    """Écrit ``src × 10^(gain/20)`` (écrêté à ±1) par blocs, mémoire bornée."""
    factor = float(10 ** (gain_db / 20.0))
    info = sf.info(str(src_path))
    with sf.SoundFile(str(src_path)) as src, sf.SoundFile(
        str(dest_path), "w", samplerate=info.samplerate, channels=info.channels,
        format=fmt, subtype=subtype,
    ) as dst:
        while True:
            chunk = src.read(block, dtype="float64", always_2d=True)
            if not len(chunk):
                break
            dst.write(np.clip(chunk * factor, -1.0, 1.0))


# ----------------------------------------------------------------- cibles

def step1_target(lufs_map, mode="reference", reference=None, fixed=None, order=None):
    """Cible brute de l'étape 1, AVANT anti-clipping → (target, reference_id).

    Mêmes trois modes que Balance : "reference", "fixed", "mean" (médiane).
    """
    if not lufs_map:
        raise ValueError("Aucun fichier à calibrer")

    ids = list(order) if order else list(lufs_map.keys())
    ids = [i for i in ids if i in lufs_map] or list(lufs_map.keys())

    if mode == "reference":
        reference_id = reference if reference in lufs_map else ids[0]
        target = lufs_map[reference_id]
    elif mode == "fixed":
        try:
            target = float(fixed)
        except (TypeError, ValueError) as exc:
            raise ValueError("fixed_lufs invalide") from exc
        if not np.isfinite(target):
            raise ValueError("fixed_lufs invalide")
        reference_id = reference if reference in lufs_map else None
    elif mode == "mean":
        target = float(np.median(list(lufs_map.values())))
        reference_id = reference if reference in lufs_map else None
    else:
        raise ValueError(f"Mode LUFS inconnu : {mode}")

    return float(target), reference_id


def step1_gains_for_target(lufs_map, peak_map, target, true_peak_limit=TARGET_TRUE_PEAK_DB):
    """Gains d'étape 1 bornés par piste (anti-clipping Balance) → (gains, capped)."""
    gains = {}
    capped = set()
    for fid, lufs in lufs_map.items():
        gain = target - lufs
        if peak_map[fid] + gain > true_peak_limit:
            gain = true_peak_limit - peak_map[fid]
            capped.add(fid)
        gains[fid] = gain
    return gains, capped
