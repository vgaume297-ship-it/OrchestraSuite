"""Rendu audio par blocs, contrôle des crêtes et compensation de niveau A/B."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional, Sequence

import numpy as np
import soundfile as sf
from scipy.signal import sosfilt

from ...core.audio import loudness_blocks, stream_peak
from ...core.files import atomic_output


# ------------------------------------------------------------------ filtres
def sos_matrix(filters: Sequence[dict], rate: int) -> np.ndarray:
    """Cascade ``(n, 6)`` des filtres RBJ (coefficient ``a0`` normalisé à 1)."""
    from .eq import NAME_TO_KIND, design_biquads

    if not filters:
        return np.zeros((0, 6))
    kinds = [NAME_TO_KIND.get(str(f.get("type", "bell")), 0) for f in filters]
    f = np.array([float(f.get("freq", 1000.0)) for f in filters])
    g = np.array([float(f.get("gain", 0.0)) for f in filters])
    q = np.array([float(f.get("q", 1.0)) for f in filters])
    b, a = design_biquads(f, g, q, kinds, int(rate))
    return np.hstack([b, a]).astype(np.float64)


def apply_eq(src, dst, filters: Sequence[dict], gain_db: float = 0.0,
             subtype: str = "PCM_24", block: int = 1 << 16) -> dict:
    """Applique les filtres (+ gain) au fichier ``src`` → ``dst`` (WAV).

    Lecture et écriture par blocs : la mémoire reste bornée même pour un
    fichier de plusieurs gigaoctets. Retourne les statistiques de sortie
    (crête, surcharge éventuelle) pour décider d'une atténuation de sécurité.
    """
    with sf.SoundFile(str(src)) as f_in:
        sos = sos_matrix(filters, f_in.samplerate)
        return render_audio(f_in, dst, sos, gain_db, subtype, block)


def render_audio(f_in, dst, sos, gain_db=0.0, subtype="PCM_24", block=1 << 16):
    """Filtrer en continu. Le WAV flottant préserve les crêtes au-delà de 0 dBFS."""
    if not math.isfinite(gain_db) or not np.isfinite(sos).all():
        raise ValueError("Gain ou coefficients de filtrage non finis.")
    gain = 10.0 ** (float(gain_db) / 20.0)
    rate, channels = int(f_in.samplerate), int(f_in.channels)
    zi = np.zeros((len(sos), 2, channels), dtype=np.float64)
    peak, clipped, frames = 0.0, 0, 0
    with atomic_output(Path(dst)) as tmp, sf.SoundFile(
        str(tmp), "w", samplerate=rate, channels=channels, subtype=subtype, format="WAV"
    ) as f_out:
        for y in f_in.blocks(blocksize=block, dtype="float64", always_2d=True):
            if len(sos):
                y, zi = sosfilt(sos, y, axis=0, zi=zi)
            if gain != 1.0:
                y *= gain
            if not np.isfinite(y).all():
                raise ValueError("Le filtrage a produit des valeurs non finies.")
            if subtype not in ("FLOAT", "DOUBLE"):
                count = int(np.count_nonzero(np.abs(y) > 1.0))
                if count:
                    clipped += count
                    np.clip(y, -1.0, 1.0, out=y)
            peak = max(peak, float(np.max(np.abs(y))))
            f_out.write(y)
            frames += len(y)
    return {"rate": rate, "channels": channels, "frames": frames,
            "peak_db": round(20.0 * math.log10(max(peak, 1e-9)), 2),
            "clipped_samples": clipped, "gain_db": float(gain_db)}


def true_peak_db(path, oversample: int = 4, block: int = 1 << 18,
                 margin: int = 64) -> float:
    """Crête en dBTP sur le signal complet, y compris les jonctions de blocs."""
    with sf.SoundFile(str(path)) as f:
        peak = stream_peak(f, block=block, oversample=oversample, margin=margin)
    return 20.0 * math.log10(max(peak, 1e-9))


def integrated_loudness(path, block_s: float = 0.400, hop_s: float = 0.100,
                        bounds: Optional[Sequence[float]] = None) -> float:
    """Niveau intégré, avec limites de lecture facultatives en secondes."""
    with sf.SoundFile(str(path)) as f:
        rate = f.samplerate
        start, stop = 0, len(f)
        if bounds is not None:
            start = max(start, int(bounds[0] * rate))
            stop = min(stop, int(bounds[1] * rate))
            if start >= stop:
                raise ValueError("Extrait audio vide.")
        f.seek(start)
        blocks = f.blocks(blocksize=65536, frames=stop - start, dtype="float64", always_2d=True)
        return loudness_blocks(blocks, rate, f.channels, block_s, hop_s)[0]


def safe_gain(target_db, peak_db):
    """Arrondir vers le bas pour que la valeur affichée respecte le plafond."""
    return math.floor((target_db - peak_db) * 100) / 100


def gain_for_preview(original, corrected, tp_limit_db: float = -1.0, *, bounds=None, peak_db=None) -> dict:
    """Recaler le niveau de la préécoute sans dépasser le plafond de crête."""
    lufs_a = integrated_loudness(original, bounds=bounds)
    lufs_b = integrated_loudness(corrected, bounds=bounds)
    tp_b = true_peak_db(corrected) if peak_db is None else peak_db
    match = round(lufs_a - lufs_b, 2)
    gain = min(match, safe_gain(tp_limit_db, tp_b))
    return {"lufs_original": round(lufs_a, 2), "lufs_corrected": round(lufs_b, 2),
            "match_db": match, "true_peak_db": round(tp_b, 2),
            "preview_gain_db": gain, "limited_by_peak": gain < match}
