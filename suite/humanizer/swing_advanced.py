"""
swing_advanced.py — Swing ratio avancé pour l'humanisation MIDI.

Inspiré de MusicManipulations.jl (jazz.jl) et du swing ratio analysis.

Le swing est un décalage rythmique où les notes faibles d'une subdivision
sont décalées vers la droite (retardées) par rapport à leur position
théorique. Le "swing ratio" contrôle l'amplitude de ce décalage :

  - 1:1 = straight (pas de swing, notes équi-spacées)
  - 2:1 = swing jazz classique (note faible à 2/3 de la durée)
  - 3:1 = shuffle (note faible à 3/4 de la durée)
  - n:1 = ratio personnalisé

Ce module calcule le décalage temporel à appliquer aux notes faibles
en fonction du ratio et de la subdivision rythmique.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, List, Tuple

import numpy as np
import pretty_midi
from numpy.typing import NDArray

if TYPE_CHECKING:
    from .tempo import TempoMap


def swing_offset_for_note(
    note_tick: int,
    swing_ratio: float,
    subdivision_ticks: int,
    tpq: int = 480,
) -> float:
    """Calcule le décalage swing (en ticks) pour une note donnée.

    Pour des croches en swing :
      - 1ère croche (temps fort) : pas de décalage
      - 2ème croche (temps faible) : décalage vers la droite

    Le ratio définit la proportion de la durée totale occupée par la
    première note de la paire.

    Args:
        note_tick: Position de la note en ticks.
        swing_ratio: Ratio swing (1=straight, 2=swing, 3=shuffle).
        subdivision_ticks: Taille d'une subdivision en ticks
                          (ex: croche = tpq/2, double croche = tpq/4).
        tpq: Ticks par noire.

    Returns:
        Décalage en ticks à appliquer (positif = retard).
    """
    if swing_ratio <= 1.0 or subdivision_ticks <= 0:
        return 0.0

    # Position dans le cycle complet de la subdivision
    # Pour des croches : le cycle complet est tpq (une noire = 2 croches)
    # La 1ère croche est dans [0, subdivision_ticks)
    # La 2ème croche est dans [subdivision_ticks, 2*subdivision_ticks)
    pos_in_cycle = note_tick % (2 * subdivision_ticks)

    # Si la note est dans la première moitié du cycle → temps fort → pas de swing
    if pos_in_cycle < subdivision_ticks:
        return 0.0

    # Note faible (deuxième moitié du cycle)
    # Position normale de la note faible : subdivision_ticks après le début du cycle
    normal_weak_pos = subdivision_ticks

    # Position décalée selon le ratio
    # Si ratio = 2:1, la paire dure subdivision_ticks*2 ticks au total
    # La note forte dure 2/3, la note faible commence à 2/3
    pair_duration = 2 * subdivision_ticks
    strong_duration = pair_duration * (swing_ratio / (swing_ratio + 1.0))
    weak_pos = strong_duration

    # Le décalage = weak_pos - normal_weak_pos
    offset_ticks = weak_pos - normal_weak_pos

    return offset_ticks


def swing_offset_for_note_bpm(
    note_tick: int,
    swing_ratio: float,
    subdivision_ticks: int,
    tempo_bpm: float,
    tpq: int = 480,
) -> float:
    """Calcule le décalage swing en secondes avec le tempo réel.

    Args:
        note_tick: Position de la note en ticks.
        swing_ratio: Ratio swing.
        subdivision_ticks: Taille d'une subdivision en ticks.
        tempo_bpm: Tempo en BPM.
        tpq: Ticks par noire.

    Returns:
        Décalage en secondes.
    """
    offset_ticks = swing_offset_for_note(note_tick, swing_ratio, subdivision_ticks, tpq)
    seconds_per_tick = 60.0 / (tpq * tempo_bpm)
    return offset_ticks * seconds_per_tick


def swing_offsets_seconds(
    starts: NDArray[np.float64],
    unit_beats: float,
    swing_ratio: float,
    tempo_map: "TempoMap",
) -> NDArray[np.float64]:
    """Décalage swing (s, positif = retard) pour chaque attaque, d'après la vraie carte de tempo.

    ``unit_beats`` est la subdivision swinguée en noires (0.5 = croches,
    0.25 = doubles croches). Chaque attaque est rattachée au point de grille
    le plus proche (arrondi) ; les points de rang impair sont les contretemps,
    retardés de unit * (ratio - 1) / (ratio + 1) — soit la position
    ratio / (ratio + 1) de la paire (2 → croches de triolet).
    """
    starts = np.asarray(starts, dtype=np.float64)
    if swing_ratio <= 1.0 or unit_beats <= 0 or starts.size == 0:
        return np.zeros(starts.shape)
    sub_ticks = unit_beats * tempo_map.resolution
    ticks = np.round(tempo_map.time_to_tick(starts))
    grid_index = np.round(ticks / sub_ticks).astype(np.int64)
    weak = (grid_index % 2) == 1
    offset_ticks = sub_ticks * (swing_ratio - 1.0) / (swing_ratio + 1.0)
    seconds_per_tick = tempo_map.seconds_per_beat_at(starts) / tempo_map.resolution
    return np.where(weak, offset_ticks * seconds_per_tick, 0.0)


def apply_swing_to_instrument(
    inst: pretty_midi.Instrument,
    swing_ratio: float,
    subdivision: str = "eighth",
    tempo_bpm: float = 120.0,
    tpq: int = 480,
    strength: float = 1.0,
) -> int:
    """Applique un décalage swing à toutes les notes d'un instrument.

    Args:
        inst: Instrument pretty_midi (modifié en place).
        swing_ratio: Ratio swing (1=straight, 2=swing, 3=shuffle).
        subdivision: "eighth" (croche), "sixteenth" (double croche), "quarter" (noire).
        tempo_bpm: Tempo en BPM.
        tpq: Ticks par noire.
        strength: Intensité du swing (0=aucun, 1=complet).

    Returns:
        Nombre de notes modifiées.
    """
    if swing_ratio <= 1.0 or strength <= 0.0:
        return 0

    sub_map = {
        "quarter": tpq,
        "eighth": tpq // 2,
        "sixteenth": tpq // 4,
    }
    subdivision_ticks = sub_map.get(subdivision, tpq // 2)

    modified = 0
    for note in inst.notes:
        # Convertir le temps en ticks
        note_tick = int(note.start * tpq * tempo_bpm / 60.0)

        offset = swing_offset_for_note_bpm(
            note_tick, swing_ratio, subdivision_ticks, tempo_bpm, tpq,
        )
        if abs(offset) > 1e-6:
            note.start += offset * strength
            note.end += offset * strength
            modified += 1

    return modified


def average_swing_ratio(
    notes: List[pretty_midi.Note],
    subdivision_ticks: int,
    tpq: int = 480,
) -> Tuple[float, float]:
    """Calcule le ratio swing moyen d'une performance.

    Inspiré de jazz.jl : average_swing_ratio.

    Args:
        notes: Liste de notes triées par temps.
        subdivision_ticks: Taille d'une subdivision en ticks.
        tpq: Ticks par noire.

    Returns:
        (moyenne, écart-type) des ratios swing mesurés.
    """
    if len(notes) < 2:
        return 0.0, 0.0

    ratios = []
    sorted_notes = sorted(notes, key=lambda n: n.start)

    for i in range(len(sorted_notes) - 1):
        n1 = sorted_notes[i]
        n2 = sorted_notes[i + 1]

        tick1 = int(n1.start * tpq * 120.0 / 60.0)
        tick2 = int(n2.start * tpq * 120.0 / 60.0)

        pos1 = tick1 % subdivision_ticks
        pos2 = tick2 % subdivision_ticks

        if pos2 < pos1:
            cycle_start = tick1 - pos1
            rel2 = tick2 - cycle_start

            if 0 < rel2 < subdivision_ticks:
                ratio = rel2 / (subdivision_ticks - rel2)
                if 0.5 < ratio < 5.0:
                    ratios.append(ratio)

    if not ratios:
        return 0.0, 0.0

    return float(np.mean(ratios)), float(np.std(ratios))
