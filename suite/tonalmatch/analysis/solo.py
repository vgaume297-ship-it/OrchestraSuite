"""Solo de bande et nivellement d'écoute (B5).

Un solo filtre le signal autour d'une fréquence (passe-bande RBJ, largeur
donnée par ``q``), puis le niveau est égalisé avec ``render.gain_for_preview``
contre le solo de A : A, B et le corrigé s'écoutent **au même loudness**, sans
jamais dépasser le True Peak cible. Filtrage linéaire strict — aucune
dynamique, aucune séparation de source, aucun LLM.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Tuple

import numpy as np
import soundfile as sf
from .render import apply_eq, render_audio, safe_gain, true_peak_db
from tempfile import TemporaryDirectory

MIN_F_HZ = 10.0
MAX_F_HZ = 20000.0
MIN_Q, MAX_Q = 0.3, 8.0
DEFAULT_Q = 1.0


def check_band(f: float, q: float) -> Tuple[float, float]:
    """Valide la fréquence et la largeur du solo (B5) — lève ``ValueError``."""
    if not math.isfinite(f) or not (MIN_F_HZ <= f <= MAX_F_HZ):
        raise ValueError(f"Fréquence de solo invalide : {f:g} Hz "
                         f"(attendu {MIN_F_HZ:g}–{MAX_F_HZ:g} Hz).")
    if not math.isfinite(q) or not (MIN_Q <= q <= MAX_Q):
        raise ValueError(f"Largeur de solo invalide : q = {q:g} "
                         f"(attendu {MIN_Q:g}–{MAX_Q:g}).")
    return float(f), float(q)


def bandpass_solo(src: Path, dst: Path, f: float, q: float = DEFAULT_Q) -> None:
    """Écoute par bande avec filtrage continu et contrôle de crête avant conversion PCM."""
    f, q = check_band(f, q)
    with TemporaryDirectory(dir=Path(dst).parent) as work:
        filtered = Path(work) / "solo.wav"
        with sf.SoundFile(str(src)) as audio:
            if f >= audio.samplerate / 2:
                raise ValueError(f"Pour ce fichier, choisissez une fréquence inférieure à {audio.samplerate / 2:g} Hz.")
            w0 = 2.0 * math.pi * f / audio.samplerate
            alpha = math.sin(w0) / (2.0 * q)
            a0 = 1.0 + alpha
            sos = np.array([[alpha / a0, 0.0, -alpha / a0, 1.0,
                             -2.0 * math.cos(w0) / a0, (1.0 - alpha) / a0]])
            render_audio(audio, filtered, sos, subtype="FLOAT")
        apply_gain(filtered, dst, min(0.0, safe_gain(-1.0, true_peak_db(filtered))))


def apply_gain(src: Path, dst: Path, gain_db: float) -> None:
    """Écrire le signal avec le gain demandé, y compris si src et dst sont identiques."""
    apply_eq(src, dst, [], gain_db=gain_db)
