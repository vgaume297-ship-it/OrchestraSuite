"""
tempo.py — Carte de tempo exacte (secondes ↔ ticks ↔ noires), vectorisée.

Remplace ``pm.estimate_tempo()`` (estimation d'après les attaques, souvent
fausse : 156 BPM sur un fichier écrit à 60 BPM) par les changements de
tempo réellement écrits dans le fichier.
"""

from __future__ import annotations

from typing import Union

import numpy as np
import pretty_midi
from numpy.typing import NDArray

ArrayLike = Union[float, NDArray[np.float64]]


class TempoMap:
    """Conversion temps ↔ ticks d'après la carte de tempo d'un PrettyMIDI."""

    def __init__(self, pm: pretty_midi.PrettyMIDI) -> None:
        self.resolution = int(pm.resolution)
        scales = list(getattr(pm, "_tick_scales", None) or [(0, 60.0 / (120.0 * self.resolution))])
        ticks = np.array([float(t) for t, _ in scales])
        spt = np.array([float(s) for _, s in scales])  # secondes par tick
        times = np.zeros(len(ticks))
        for i in range(1, len(ticks)):
            times[i] = times[i - 1] + (ticks[i] - ticks[i - 1]) * spt[i - 1]
        self._ticks, self._spt, self._times = ticks, spt, times

    @classmethod
    def constant(cls, bpm: float = 120.0, resolution: int = 480) -> "TempoMap":
        """Carte à tempo fixe (pour traiter des notes hors de tout fichier)."""
        tm = cls.__new__(cls)
        tm.resolution = int(resolution)
        tm._ticks = np.array([0.0])
        tm._spt = np.array([60.0 / (bpm * resolution)])
        tm._times = np.array([0.0])
        return tm

    @property
    def first_bpm(self) -> float:
        return 60.0 / (self._spt[0] * self.resolution)

    def _segment_from_time(self, t: NDArray[np.float64]) -> NDArray[np.int64]:
        return np.clip(np.searchsorted(self._times, t, side="right") - 1, 0, len(self._times) - 1)

    def time_to_tick(self, t: ArrayLike) -> ArrayLike:
        """Position en ticks (non arrondie) d'un ou plusieurs instants en secondes."""
        tt = np.asarray(t, dtype=np.float64)
        i = self._segment_from_time(tt)
        return self._ticks[i] + (tt - self._times[i]) / self._spt[i]

    def tick_to_time(self, tick: ArrayLike) -> ArrayLike:
        kk = np.asarray(tick, dtype=np.float64)
        i = np.clip(np.searchsorted(self._ticks, kk, side="right") - 1, 0, len(self._ticks) - 1)
        return self._times[i] + (kk - self._ticks[i]) * self._spt[i]

    def time_to_beats(self, t: ArrayLike) -> ArrayLike:
        """Position en noires depuis le début."""
        return self.time_to_tick(t) / self.resolution

    def seconds_per_beat_at(self, t: ArrayLike) -> ArrayLike:
        """Durée d'une noire (s) au tempo en vigueur à l'instant ``t``."""
        tt = np.asarray(t, dtype=np.float64)
        return self._spt[self._segment_from_time(tt)] * self.resolution
