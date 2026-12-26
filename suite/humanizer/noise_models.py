"""Variations de placement, de vélocité et de contrôleurs dans Humanizer.

Les deux modèles utilisent le générateur du projet pour reproduire une prise.
Les références historiques figurent dans THIRD_PARTY_NOTICES.md.
"""

from __future__ import annotations

from typing import Optional

import numpy as np
from numpy.typing import NDArray
from scipy.fft import irfft, next_fast_len, rfft
from scipy.signal import lfilter


def _centered(values: NDArray[np.float64], spread: float) -> NDArray[np.float64]:
    """Ajuster en place la série. Une seule observation ne définit pas de variation."""
    if len(values) < 2 or spread == 0:
        values.fill(0)
        return values
    values -= values.mean()
    scale = values.std()
    if scale <= 1e-12:
        values.fill(0)
    else:
        values *= spread / scale
    return values


def fractional_diff_weights(n: int, d: float) -> NDArray[np.float64]:
    """Coefficients du développement de (1 − L)⁻ᵈ pour les retards de 0 à n − 1."""
    if not 0 <= d <= 0.5:
        raise ValueError("Le paramètre de mémoire doit être compris entre 0 et 0,5.")
    weights = np.ones(n, dtype=np.float64)
    if n > 1:
        lag = np.arange(1, n, dtype=np.float64)
        np.divide(lag - 1 + d, lag, out=weights[1:])
        np.cumprod(weights, out=weights)
    return weights


def arfima_noise(
    n: int,
    d: float = 0.25,
    oversample: int = 4,
    rng: Optional[np.random.Generator] = None,
) -> NDArray[np.float64]:
    """Simuler ARFIMA(0, d, 0) en gardant la fin de la convolution causale."""
    if oversample < 1:
        raise ValueError("Le facteur de prolongement doit être positif.")
    generator = rng if rng is not None else np.random.default_rng()
    if d == 0 or n == 0:
        return _centered(generator.standard_normal(n), 1.0)

    size = n * oversample
    # Seuls les indices [size − n, size[ sont lus. À partir de size + n − 1
    # points de FFT, les retours de fin de convolution tombent avant cette plage.
    length = next_fast_len(size + n - 1, real=True)
    spectrum = rfft(fractional_diff_weights(size, d), length)
    spectrum *= rfft(generator.standard_normal(size), length)
    tail = irfft(spectrum, length, overwrite_x=True)[size - n:size].copy()
    return _centered(tail, 1.0)


def smoothed_random_walk(
    n: int,
    smoothness: float,
    std: float,
    rng: np.random.Generator,
) -> NDArray[np.float64]:
    """Lisser un bruit indépendant par un filtre autorégressif du premier ordre."""
    values = rng.standard_normal(n)
    if n > 1:
        values = lfilter([1 - smoothness], [1, -smoothness], values)
    return _centered(values, std)


def generate_noise(
    n: int,
    model: str,
    std: float = 1.0,
    smoothness: float = 0.5,
    arfima_d: float = 0.25,
    rng: Optional[np.random.Generator] = None,
) -> NDArray[np.float64]:
    """Produire une suite de décalages dans l’unité de l’écart-type demandé."""
    generator = rng if rng is not None else np.random.default_rng()
    if model == "random_walk":
        return smoothed_random_walk(n, smoothness, std, generator)
    if model == "arfima":
        values = arfima_noise(n, d=arfima_d, rng=generator)
        values *= std
        return values
    raise ValueError(f"Modèle inconnu « {model} ». Choisissez random_walk ou arfima.")
