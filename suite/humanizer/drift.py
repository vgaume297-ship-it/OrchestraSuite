"""Dérive temporelle commune aux pupitres, en secondes."""

from __future__ import annotations

import math
from typing import Callable, Optional, Tuple, Union

import numpy as np
from numpy.typing import NDArray

ArrayLike = Union[float, NDArray[np.float64]]


def cosine_interpolate(a: ArrayLike, b: ArrayLike, t: ArrayLike) -> ArrayLike:
    """Raccord à pente nulle aux deux extrémités d’un intervalle."""
    weight = np.sin(np.asarray(t) * (np.pi / 2)) ** 2
    return a + (b - a) * weight


def build_drift_curve(
    duration_s: float,
    step_ticks: int,
    amount: float,
    seed: Optional[int],
    tpq: int = 480,
    tempo_bpm: Optional[float] = None,
    step_s: Optional[float] = None,
) -> Callable[[ArrayLike], ArrayLike]:
    """Créer une courbe reproductible. Les temps hors du morceau sont ramenés aux bornes."""
    if step_s is None:
        if tpq <= 0 or step_ticks <= 0 or (tempo_bpm is not None and tempo_bpm <= 0):
            raise ValueError("Le pas, la résolution MIDI et le tempo doivent être positifs.")
        step_s = 60 * step_ticks / ((tempo_bpm or 120) * tpq)
    if not all(map(math.isfinite, (step_s, amount, duration_s))) or step_s <= 0:
        raise ValueError("Paramètres de dérive invalides.")

    span = max(0.0, duration_s)
    amplitude = max(0.0, amount) if span else 0.0
    # Un point supplémentaire permet de traiter la dernière note comme toutes les autres.
    intervals = math.floor(span / step_s) + 1 if amplitude else 1
    if intervals > 10_000_000:
        raise ValueError("Durée excessive pour le pas de dérive demandé.")
    offsets = np.random.default_rng(seed).uniform(-amplitude, amplitude, intervals + 1)

    def evaluate(times: ArrayLike) -> ArrayLike:
        values = np.asarray(times, dtype=np.float64)
        if amplitude:
            # La grille est régulière. L’indice se calcule directement en O(1) par note.
            phase, start = np.modf(np.clip(values, 0, span) / step_s)
            left = start.astype(np.intp)
            result = cosine_interpolate(offsets[left], offsets[left + 1], phase)
        else:
            result = np.zeros_like(values)
        return float(result) if values.ndim == 0 else result

    return evaluate


def build_drift_curve_array(
    duration_s: float,
    step_ticks: int,
    amount: float,
    seed: Optional[int],
    tpq: int = 480,
    tempo_bpm: Optional[float] = None,
    resolution_ms: float = 1.0,
    step_s: Optional[float] = None,
) -> Tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Échantillonner la dérive pour l’affichage en incluant le dernier instant."""
    if not math.isfinite(resolution_ms) or resolution_ms <= 0:
        raise ValueError("La résolution doit être positive.")
    curve = build_drift_curve(duration_s, step_ticks, amount, seed, tpq, tempo_bpm, step_s)
    duration_s = max(duration_s, 0.0)
    count = math.ceil(duration_s * 1000 / resolution_ms) + 1
    if count > 10_000_000:
        raise ValueError("Réduisez la résolution d’affichage de la dérive.")
    times = np.linspace(0, duration_s, count)
    return times, np.asarray(curve(times))
