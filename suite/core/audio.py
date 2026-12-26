"""Mesure des crêtes et conversion par blocs pour l’écoute dans le navigateur."""

from __future__ import annotations

import hashlib
import math
import threading
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import lfilter, resample_poly

from .files import atomic_output

BROWSER_FORMATS = {".wav", ".mp3", ".flac", ".m4a", ".ogg"}
_lock = threading.Lock()


def browser_preview(path: Path, cache_dir: Path) -> Path:
    """Chemin d'un fichier lisible par tous les navigateurs (l'original s'il l'est déjà)."""
    path = Path(path)
    if path.suffix.lower() in BROWSER_FORMATS:
        return path
    stat = path.stat()
    digest = hashlib.sha1(f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}".encode()).hexdigest()[:16]
    target = cache_dir / f"{digest}.wav"
    if target.exists():
        return target
    with _lock:
        if target.exists():
            return target
        cache_dir.mkdir(parents=True, exist_ok=True)
        info = sf.info(str(path))
        subtype = "FLOAT" if info.subtype in ("FLOAT", "DOUBLE") else "PCM_24" if "24" in info.subtype or "32" in info.subtype else "PCM_16"
        with atomic_output(target) as tmp, sf.SoundFile(str(path)) as src, sf.SoundFile(
            str(tmp), "w", samplerate=src.samplerate, channels=src.channels, format="WAV", subtype=subtype
        ) as dst:
            for data in src.blocks(blocksize=65536, dtype="float32", always_2d=True):
                dst.write(data)
    return target


def peak_amplitude(length, read, *, block=1 << 18, oversample=4, margin=64):
    """Crête linéaire par blocs pour une source qui fournit les échantillons [début, fin[.

    Le contexte est lu des deux côtés. Seules les valeurs centrales contribuent
    au maximum, sans omettre le début du signal ou les jonctions de blocs.
    """
    if block < 1 or oversample < 1:
        raise ValueError("Bloc et facteur de suréchantillonnage doivent être positifs.")
    margin = max(16, margin)
    peak = 0.0
    for start in range(0, length, block):
        stop = min(length, start + block)
        lo = max(0, start - margin)
        hi = min(length, stop + margin)
        data = read(lo, hi)
        if len(data) != hi - lo or not np.isfinite(data).all():
            raise ValueError("Signal audio vide, tronqué ou contenant des valeurs non finies.")
        peak = max(peak, float(np.max(np.abs(data))))
        if oversample > 1:
            up = resample_poly(data, up=oversample, down=1, axis=0)
            central = up[(start - lo) * oversample:(stop - lo) * oversample]
            peak = max(peak, float(np.max(np.abs(central))))
    return peak


def stream_peak(stream, *, before_read=None, **kwargs):
    """Amplitude de crête pour un fichier ouvert, sans lecture intégrale en mémoire."""
    def read(lo, hi):
        if before_read:
            before_read()
        stream.seek(lo)
        return stream.read(hi - lo, dtype="float64", always_2d=True)

    return peak_amplitude(len(stream), read, **kwargs)


def k_weights(rate: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Pondération K (classe « K-weighting » de pyloudnorm, mêmes coefficients)."""
    from pyloudnorm.iirfilter import IIRfilter

    pre = IIRfilter(4.0, 1.0 / math.sqrt(2.0), 1500.0, int(rate), "high_shelf")
    rlb = IIRfilter(0.0, 0.5, 38.0, int(rate), "high_pass")
    return np.asarray(pre.b, dtype=np.float64), np.asarray(pre.a, dtype=np.float64), \
        np.asarray(rlb.b, dtype=np.float64), np.asarray(rlb.a, dtype=np.float64)


def loudness_blocks(blocks, rate, channels, block_s=0.400, hop_s=0.100):
    """Renvoyer le niveau intégré en LUFS et indiquer si la mesure a dû ignorer les seuils.

    Les états des deux filtres et les fenêtres incomplètes traversent les
    jonctions. Un son trop court ou sous le seuil absolu est mesuré en entier.
    """
    if not 1 <= channels <= 5:
        raise ValueError("La mesure LUFS accepte de un à cinq canaux.")
    if not 4000 <= rate <= 768000:
        raise ValueError("Fréquence d’échantillonnage non prise en charge.")
    frame = int(round(block_s * rate))
    hop = int(round(hop_s * rate))
    if not 0 < hop <= frame:
        raise ValueError("Le pas doit être positif et inférieur ou égal à la durée d’un bloc.")
    b1, a1, b2, a2 = k_weights(rate)
    zi1 = np.zeros((2, channels), dtype=np.float64)
    zi2 = np.zeros_like(zi1)
    weights = np.array([1., 1., 1., 1.41, 1.41][:channels])
    buf = np.empty(0)
    energies = []
    total, length = 0.0, 0
    for data in blocks:
        if not len(data):
            continue
        if not np.isfinite(data).all() or np.max(np.abs(data)) > 1e12:
            raise ValueError("Le signal contient des échantillons invalides.")
        y, zi1 = lfilter(b1, a1, data, axis=0, zi=zi1)
        y, zi2 = lfilter(b2, a2, y, axis=0, zi=zi2)
        power = np.einsum("ij,ij,j->i", y, y, weights)
        total += float(power.sum())
        length += len(power)
        buf = np.concatenate((buf, power))
        count = 1 + (len(buf) - frame) // hop
        if count > 0:
            starts = np.arange(count) * hop
            sums = np.cumsum(np.concatenate(([0.0], buf)))
            energies.append((sums[starts + frame] - sums[starts]) / frame)
            buf = buf[count * hop:]
    if not length:
        raise ValueError("Fichier audio vide.")
    if energies:
        # Même arrondi du nombre de fenêtres que pyloudnorm pour la dernière fraction de pas.
        if round((length - frame) / hop) > (length - frame) // hop:
            energies.append(np.array([buf.sum() / frame]))
        z = np.concatenate(energies)
        absolute = 10.0 ** ((-70.0 + 0.691) / 10.0)
        above = z[z >= absolute]
        if len(above):
            kept = above[above > max(absolute, float(above.mean()) / 10.0)]
            if len(kept):
                return -0.691 + 10.0 * math.log10(float(kept.mean())), False
    return (-0.691 + 10.0 * math.log10(total / length) if total > 0 else -120.0), True
