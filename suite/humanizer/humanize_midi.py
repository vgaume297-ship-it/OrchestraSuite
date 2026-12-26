#!/usr/bin/env python3
"""
humanize_midi.py — Humanisation de fichiers MIDI (vélocité, micro-timing, CC)
avec réglages par piste, protection du legato et exclusion des keyswitches.

Modèle de configuration :
    {"default": {<paramètres communs>}, "tracks": {"<indice>": {<surcharges>}}}
Résolution pour la piste i : DEFAULTS → "default" → "drums" (pistes batterie)
→ "tracks"["i"] (ou, à défaut, une clé contenue dans le nom de la piste).
Les paramètres de GLOBAL_ONLY ne sont lus que dans "default".

Ligne de commande : ``python -m suite.humanizer.humanize_midi --help``.
"""

from __future__ import annotations

import argparse
import copy
import glob
import io
import json
import logging
import math
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import pretty_midi

from ..core.files import atomic_output, validate_outputs
from .drift import build_drift_curve
from .gap_enforcement import enforce_gaps
from .grouping import group_tracks
from .noise_models import generate_noise, smoothed_random_walk
from .param_spec import (
    CC_FINE_NOISE_RATIO,
    CC_RESOLUTION_MIN_MS,
    CURVE_RESIDUAL_NOISE_RATIO,
    DEFAULTS,
    GENERATED_CC_MIN,
    GLOBAL_ONLY,
    MIN_NOTE_DURATION_S,
    NOTE_FLOOR_S,
    NOTE_FREE_S,
    PARAM_SPEC,
    TIMING_FINE_NOISE_RATIO,
    VELOCITY_FINE_NOISE_RATIO,
    VELOCITY_JUMP_MULTIPLIER,
    VELOCITY_SMOOTHING_PASSES,
    sanitize_block,
)
from .swing_advanced import swing_offsets_seconds
from .tempo import TempoMap

__version__ = "4.1.0"

log = logging.getLogger("suite.humanizer")

EnergyFn = Callable[[Any], Any]
CurveData = List[List[Dict[str, float]]]

__all__ = [
    "HumanizeReport", "smoothed_random_walk", "metric_accent", "sanitize_curve_data",
    "build_curve_phrase_fn", "apply_curve_target", "resolve_track_config",
    "humanize_instrument_notes", "humanize_instrument_cc", "generate_instrument_cc",
    "build_shared_energy_fn", "humanize_file", "summarize_changes", "main",
]


@dataclass
class HumanizeReport:
    """Ce que humanize_file a réellement traité (pour les statistiques et le nettoyage des CC)."""

    processed_notes: Dict[int, List[pretty_midi.Note]] = field(default_factory=dict)
    cc_lanes: Dict[int, Set[int]] = field(default_factory=dict)       # CC humanisés ou générés
    generated_cc: Dict[int, Set[int]] = field(default_factory=dict)
    enabled_tracks: List[int] = field(default_factory=list)
    groups: List[List[int]] = field(default_factory=list)        # pistes humanisées ensemble (>= 2)
    group_warnings: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------


def metric_accent(start_time: float, downbeat_period: float, accent_strength: float) -> float:
    """Accent maximal sur le temps fort, décroissant linéairement jusqu'à 0 à mi-période."""
    if downbeat_period <= 0 or accent_strength == 0:
        return 0.0
    phase = (start_time % downbeat_period) / downbeat_period
    dist = min(phase, 1 - phase)
    return accent_strength * (0.5 - dist) * 2


def _metric_accents(starts: np.ndarray, downbeat_period: float, accent_strength: float) -> np.ndarray:
    if downbeat_period <= 0 or accent_strength == 0:
        return np.zeros(len(starts))
    phase = np.mod(starts, downbeat_period) / downbeat_period
    return accent_strength * (0.5 - np.minimum(phase, 1 - phase)) * 2


def _smooth_velocity_noise(noise: np.ndarray, velocity_std: float) -> np.ndarray:
    """Adoucit les sauts de bruit trop brusques entre notes voisines.

    Ne s'applique qu'au bruit ajouté : les nuances et accents écrits dans le
    fichier ne sont jamais aplatis. Sans variation (std = 0), rien à lisser.
    """
    if velocity_std <= 0 or len(noise) < 2:
        return noise
    max_jump = velocity_std * VELOCITY_JUMP_MULTIPLIER
    v = noise.tolist()
    for _pass in range(VELOCITY_SMOOTHING_PASSES):
        changed = False
        for i in range(len(v) - 1):
            a, b = v[i], v[i + 1]
            if abs(a - b) > max_jump:
                mid = (a + b) / 2
                v[i] = mid + (a - mid) * 0.5
                v[i + 1] = mid + (b - mid) * 0.5
                changed = True
        if not changed:
            break
    return np.asarray(v)


# ---------------------------------------------------------------------------
# Courbe de dynamique dessinée (une courbe par phrase)
# ---------------------------------------------------------------------------

MAX_CURVE_PHRASES = 5000
MAX_CURVE_POINTS = 256


def sanitize_curve_data(raw: Any) -> Tuple[Optional[CurveData], List[str]]:
    """Valide les courbes reçues : x borné à [0, 1], y à [1, 127], points triés par x.

    Une phrase vide (ou illisible) reste « non dessinée ». Retourne (courbes ou
    None si rien d'exploitable, corrections).
    """
    fixes: List[str] = []
    if raw is None:
        return None, fixes
    if not isinstance(raw, list):
        return None, ["curve_data : liste de phrases attendue, ignorée"]
    if len(raw) > MAX_CURVE_PHRASES:
        fixes.append(f"curve_data : {len(raw)} phrases, seules les {MAX_CURVE_PHRASES} premières sont lues")
    out: CurveData = []
    for pi, phrase in enumerate(raw[:MAX_CURVE_PHRASES]):
        if not phrase:
            out.append([])
            continue
        if not isinstance(phrase, list):
            fixes.append(f"curve_data[{pi}] : liste de points attendue, phrase ignorée")
            out.append([])
            continue
        pts: List[Dict[str, float]] = []
        bad = 0
        for p in phrase[:MAX_CURVE_POINTS]:
            try:
                x, y = float(p["x"]), float(p["y"])
            except (KeyError, TypeError, ValueError):
                bad += 1
                continue
            if not (math.isfinite(x) and math.isfinite(y)):
                bad += 1
                continue
            pts.append({"x": min(1.0, max(0.0, x)), "y": min(127.0, max(1.0, y))})
        if bad:
            fixes.append(f"curve_data[{pi}] : {bad} point(s) sans x/y numériques ignoré(s)")
        pts.sort(key=lambda q: q["x"])
        out.append(pts)
    if not any(out):
        return None, fixes
    return out, fixes


def build_curve_phrase_fn(
    curve_data: Optional[CurveData],
    phrase_s: float,
    total_duration: Optional[float] = None,
) -> Optional[Callable[[float], Optional[float]]]:
    """
    Construit t (s) → vélocité cible d'après les courbes par phrase.

    La phrase k couvre [k·phrase_s, (k+1)·phrase_s[ ; chaque courbe est une
    liste de points {"x": 0-1, "y": 1-127}. Retourne None si aucune courbe ;
    la fonction retourne None pour un instant situé dans une phrase non
    dessinée (les notes correspondantes ne sont pas modifiées).
    ``total_duration`` est conservé pour compatibilité et n'est plus utilisé.
    """
    if not curve_data or not any(curve_data) or phrase_s <= 0:
        return None

    phrases: List[Optional[Tuple[np.ndarray, np.ndarray]]] = []
    for pts in curve_data:
        if pts:
            ordered = sorted(pts, key=lambda p: p["x"])
            phrases.append((np.array([p["x"] for p in ordered], dtype=float),
                            np.array([p["y"] for p in ordered], dtype=float)))
        else:
            phrases.append(None)

    def curve_target(t: float) -> Optional[float]:
        idx = max(0, int(t // phrase_s))
        if idx >= len(phrases) or phrases[idx] is None:
            return None
        xs, ys = phrases[idx]
        local_t = min(1.0, max(0.0, (t - idx * phrase_s) / phrase_s))
        return float(np.interp(local_t, xs, ys))

    return curve_target


def apply_curve_target(
    notes: Sequence[pretty_midi.Note],
    included_idx: Sequence[int],
    cfg: Dict[str, Any],
    rng: np.random.Generator,
    curve_data: Optional[CurveData],
    phrase_s: float,
    total_duration: Optional[float] = None,
) -> None:
    """
    Rapproche la vélocité des notes incluses de la courbe cible :
      vel = originale + force · (cible − originale) + bruit résiduel, bornée à [1, 127].
    Les notes situées dans une phrase non dessinée ne sont pas modifiées.
    """
    strength = float(cfg.get("curve_target_strength", 0.0))
    if strength <= 0 or not curve_data:
        return
    curve_fn = build_curve_phrase_fn(curve_data, phrase_s)
    if curve_fn is None:
        return
    residual_std = float(cfg.get("curve_residual_noise_std", 2.0)) * CURVE_RESIDUAL_NOISE_RATIO
    residuals = rng.normal(0, residual_std, size=len(included_idx))
    for pos, i in enumerate(included_idx):
        note = notes[i]
        target = curve_fn(note.start)
        if target is None:
            continue
        blended = note.velocity + strength * (target - note.velocity) + residuals[pos]
        note.velocity = max(1, min(127, int(round(blended))))


# ---------------------------------------------------------------------------
# Résolution de la configuration
# ---------------------------------------------------------------------------


def resolve_track_config(
    base_defaults: Dict[str, Any],
    config_json: Optional[Dict[str, Any]],
    track_index: int,
    track_name: str,
    is_drum: bool,
) -> Dict[str, Any]:
    """Réglages effectifs d'une piste : base → "default" → "drums" → piste (indice ou nom).

    Un bloc de piste ne contient que les clés qui diffèrent du "default" :
    toute clé présente dans un bloc de piste l'emporte sur le réglage global.
    """
    cfg = dict(base_defaults)
    if not config_json:
        return cfg
    cfg.update(config_json.get("default") or {})
    tracks_cfg = config_json.get("tracks") or {}
    if is_drum and "drums" in tracks_cfg:
        cfg.update(tracks_cfg["drums"])
    match = None
    if str(track_index) in tracks_cfg:
        match = tracks_cfg[str(track_index)]
    else:
        name_lower = (track_name or "").lower()
        if name_lower:
            for key, val in tracks_cfg.items():
                if key.isdigit() or key == "drums":
                    continue
                if key.lower() in name_lower:
                    match = val
                    break
    if match:
        cfg.update(match)
    return cfg


# ---------------------------------------------------------------------------
# Humanisation des notes
# ---------------------------------------------------------------------------


def humanize_instrument_notes(
    inst: pretty_midi.Instrument,
    cfg: Dict[str, Any],
    rng: np.random.Generator,
    shared_energy_fn: Optional[EnergyFn] = None,
    drift_curve: Optional[Callable[[Any], Any]] = None,
    curve_data: Optional[CurveData] = None,
    tempo_map: Optional[TempoMap] = None,
    phrase_s: Optional[float] = None,
) -> List[pretty_midi.Note]:
    """Humanise vélocité et timing des notes d'un instrument (modifiées en place).

    ``drift_curve`` est une courbe d'amplitude unitaire, mise à l'échelle par
    ``drift_amount`` (ms) de la piste. Retourne les notes traitées (hors notes exclues).
    """
    notes = sorted(inst.notes, key=lambda n: n.start)
    lo, hi = cfg.get("exclude_below"), cfg.get("exclude_above")
    included = [nt for nt in notes
                if not ((lo is not None and nt.pitch < lo) or (hi is not None and nt.pitch > hi))]
    n = len(included)
    if n == 0:
        return []
    tempo_map = tempo_map or TempoMap.constant()
    starts = np.array([nt.start for nt in included], dtype=float)
    ends = np.array([nt.end for nt in included], dtype=float)
    vels = np.array([nt.velocity for nt in included], dtype=float)
    pitches = np.array([nt.pitch for nt in included], dtype=int)

    # --- Vélocité : marche lissée (individuelle + souffle commun) + bruit fin, lissée, + accent
    vel_std = float(cfg["velocity_std"])
    coherence = min(max(float(cfg.get("ensemble_coherence", 0.0)), 0.0), 1.0)
    individual = smoothed_random_walk(n, cfg["velocity_walk"], 1.0, rng)
    if shared_energy_fn is not None and coherence > 0:
        shared = np.asarray(shared_energy_fn(starts), dtype=float)
        combined = np.sqrt(coherence) * shared + np.sqrt(1 - coherence) * individual
    else:
        combined = individual
    vel_noise = combined * vel_std + rng.normal(0, vel_std * VELOCITY_FINE_NOISE_RATIO, size=n)
    vel_noise = _smooth_velocity_noise(vel_noise, vel_std)
    accents = _metric_accents(starts, float(cfg["downbeat_period"]), float(cfg["accent_strength"]))
    if cfg.get("velocity_mode", "add") == "replace":
        new_v = float(cfg["velocity_base"]) + vel_noise + accents
    else:
        new_v = vels + vel_noise + accents
    new_vels = np.clip(np.round(new_v), 1, 127).astype(int)

    # --- Micro-timing
    std_s = float(cfg["timing_std_ms"]) / 1000.0
    if cfg.get("timing_noise_model", "random_walk") == "arfima":
        time_walk = generate_noise(n, model="arfima", std=std_s, arfima_d=cfg.get("arfima_d", 0.25), rng=rng)
    else:
        time_walk = smoothed_random_walk(n, cfg["timing_walk"], std_s, rng)
    delta = time_walk + rng.normal(0, std_s * TIMING_FINE_NOISE_RATIO, size=n)

    drift_ms = float(cfg.get("drift_amount", 0.0) or 0.0)
    if drift_curve is not None and drift_ms > 0:
        delta = delta + np.asarray(drift_curve(starts), dtype=float) * (drift_ms / 1000.0)

    swing = float(cfg.get("swing", 0.0) or 0.0)
    if swing > 0:
        delta = delta + swing * swing_offsets_seconds(
            starts, float(cfg.get("swing_unit", 0.25)), float(cfg.get("swing_ratio", 2.0)), tempo_map)

    new_starts = np.maximum(0.0, starts + delta)
    new_ends = new_starts + np.maximum(ends - starts, MIN_NOTE_DURATION_S)

    # --- Legato : une note liée à la suivante garde le même écart (ou chevauchement)
    if cfg["preserve_legato"] and n > 1:
        threshold = float(cfg["legato_gap_threshold_ms"]) / 1000.0
        gaps = starts[1:] - ends[:-1]
        linked = gaps <= threshold
        desired = np.maximum(new_starts[1:] - gaps, new_starts[:-1] + MIN_NOTE_DURATION_S)
        new_ends[:-1] = np.where(linked, desired, new_ends[:-1])

    # --- Deux notes de même hauteur qui ne se chevauchaient pas ne doivent pas se chevaucher
    if n > 1:
        order = np.lexsort((new_starts, pitches))
        a, b = order[:-1], order[1:]
        fix = ((pitches[a] == pitches[b]) & (ends[a] <= starts[b] + 1e-9)
               & (new_ends[a] > new_starts[b]))
        if fix.any():
            fa, fb = a[fix], b[fix]
            new_ends[fa] = np.maximum(new_starts[fb], new_starts[fa] + MIN_NOTE_DURATION_S)

    for k, nt in enumerate(included):
        nt.velocity = int(new_vels[k])
        nt.start = float(new_starts[k])
        nt.end = float(new_ends[k])

    # --- Espace minimal entre notes de même hauteur
    gap_s = float(cfg.get("gap_ms", 0.0) or 0.0) / 1000.0
    if gap_s > 0:
        enforce_gaps(included, gap_s, poly_mode=True)

    # --- Courbe de phrase dessinée
    if curve_data and float(cfg.get("curve_target_strength", 0.0)) > 0:
        ps = phrase_s if phrase_s else max(float(cfg.get("ensemble_phrase_seconds", 6.0)), 1.0)
        apply_curve_target(included, range(n), cfg, rng, curve_data, ps)
    return included


def humanize_instrument_cc(
    inst: pretty_midi.Instrument,
    cfg: Dict[str, Any],
    rng: np.random.Generator,
) -> Set[int]:
    """Ajoute des variations aux CC existants listés dans humanize_cc. Retourne les CC modifiés."""
    touched: Set[int] = set()
    for cc_num in cfg.get("humanize_cc") or []:
        ccs = sorted((c for c in inst.control_changes if c.number == cc_num), key=lambda c: c.time)
        n = len(ccs)
        if n == 0:
            continue
        walk = smoothed_random_walk(n, cfg["cc_walk"], cfg["cc_std"], rng)
        fine = rng.normal(0, cfg["cc_std"] * CC_FINE_NOISE_RATIO, size=n)
        values = np.clip(np.round(np.array([c.value for c in ccs]) + walk + fine), 0, 127).astype(int)
        for cc, val in zip(ccs, values):
            cc.value = int(val)
        touched.add(int(cc_num))
    return touched


def _nearest_index(grid: np.ndarray, t: np.ndarray) -> np.ndarray:
    idx = np.clip(np.searchsorted(grid, t), 1, len(grid) - 1)
    left_closer = (t - grid[idx - 1]) <= (grid[idx] - t)
    return np.where(left_closer, idx - 1, idx)


def _governing_notes(starts: np.ndarray, ends: np.ndarray, times: np.ndarray) -> np.ndarray:
    """Pour chaque instant, indice de la note qui le couvre (-1 si aucune).

    La note de début le plus tardif l'emporte ; si elle est déjà finie, la
    note tenue la plus longue parmi les précédentes (pédale sous un trait).
    """
    idx = np.searchsorted(starts, times, side="right") - 1
    valid = idx >= 0
    safe = np.where(valid, idx, 0)
    run_end = np.maximum.accumulate(ends)
    run_arg = np.maximum.accumulate(np.where(ends >= run_end, np.arange(len(ends)), 0))
    gov = np.where(ends[safe] >= times, safe, np.where(run_end[safe] >= times, run_arg[safe], -1))
    return np.where(valid, gov, -1)


def generate_instrument_cc(
    inst: pretty_midi.Instrument,
    cfg: Dict[str, Any],
    rng: np.random.Generator,
    shared_energy_fn: Optional[EnergyFn] = None,
) -> Set[int]:
    """Génère une courbe de phrasé pour chaque CC de generate_cc. Retourne les CC générés.

    Pendant une note, la courbe suit un fondu en cosinus entre ses valeurs au
    début et à la fin de la note (valeur figée pour les notes courtes) ;
    les valeurs générées ne sont jamais relevées artificiellement, y compris
    dans les phrases liées. Seuls les CC générés ici sont concernés : les
    autres CC de la piste restent intacts.
    """
    cc_numbers = cfg.get("generate_cc") or []
    if not cc_numbers or not inst.notes:
        return set()

    ordered = sorted(inst.notes, key=lambda n: n.start)
    starts = np.array([n.start for n in ordered], dtype=float)
    ends = np.array([n.end for n in ordered], dtype=float)
    t_start, t_end = float(starts.min()), float(ends.max())
    mode = cfg.get("generate_cc_mode", "if_missing")
    coherence = min(max(float(cfg.get("ensemble_coherence", 0.0)), 0.0), 1.0)
    base, amp = float(cfg["generate_cc_base"]), float(cfg["generate_cc_range"])

    n_bounds = len(np.unique(np.concatenate([starts, ends])))
    resolution = max(float(cfg["generate_cc_resolution_ms"]), CC_RESOLUTION_MIN_MS) / 1000.0
    n_write = max(n_bounds, int((t_end - t_start) / resolution) + 1)
    write_times = np.linspace(t_start, t_end, n_write)

    # Géométrie commune à tous les CC générés
    gov = _governing_notes(starts, ends, write_times)
    covered = gov >= 0
    g = np.where(covered, gov, 0)
    durations = ends - starts
    start_idx = _nearest_index(write_times, starts)
    end_idx = _nearest_index(write_times, ends)
    long_note = durations[g] >= NOTE_FLOOR_S
    blend = np.clip((durations[g] - NOTE_FLOOR_S) / (NOTE_FREE_S - NOTE_FLOOR_S), 0.0, 1.0)
    progress = np.clip((write_times - starts[g]) / np.maximum(durations[g], 1e-9), 0.0, 1.0)
    ease = 0.5 - 0.5 * np.cos(progress * np.pi)

    generated: Set[int] = set()
    for cc_num in cc_numbers:
        existing = any(c.number == cc_num for c in inst.control_changes)
        if existing and mode == "if_missing":
            continue
        if existing:
            inst.control_changes = [c for c in inst.control_changes if c.number != cc_num]

        phrase_s = max(float(cfg.get("generate_cc_phrase_seconds", 5.0)), 1.0)
        n_phrase = max(2, int((t_end - t_start) / phrase_s) + 1)
        phrase_times = np.linspace(t_start, t_end, n_phrase)
        phrase_vals = smoothed_random_walk(n_phrase, cfg["generate_cc_walk"], 1.0, rng)
        if shared_energy_fn is not None and coherence > 0:
            shared = np.asarray(shared_energy_fn(phrase_times), dtype=float)
            phrase_vals = np.sqrt(coherence) * shared + np.sqrt(1 - coherence) * phrase_vals

        background = np.interp(write_times, phrase_times, phrase_vals)
        raw = np.clip(np.round(base + background * amp), GENERATED_CC_MIN, 127)

        start_val = raw[start_idx][g]
        end_val = raw[end_idx][g]
        shaped = np.where(long_note, np.round(start_val + (end_val - start_val) * ease * blend), start_val)
        values = np.where(covered, shaped, raw)
        values = np.clip(values, 0, 127).astype(int)

        inst.control_changes.extend(
            pretty_midi.ControlChange(number=int(cc_num), value=int(v), time=float(t))
            for t, v in zip(write_times, values))
        generated.add(int(cc_num))

    if generated:
        inst.control_changes.sort(key=lambda c: c.time)
    return generated


# ---------------------------------------------------------------------------
# Pistes groupées (un même instrument réparti sur plusieurs pistes d'articulation)
# ---------------------------------------------------------------------------


# Réglages propres à chaque piste d'un groupe (le reste vient de la première piste active)
_PER_TRACK_KEYS = ("exclude_below", "exclude_above")


def _merged_instrument(members: Sequence[pretty_midi.Instrument],
                       cfgs: Optional[Sequence[Dict[str, Any]]] = None) -> pretty_midi.Instrument:
    """Piste temporaire portant les MÊMES objets note que les pistes du groupe : l'humanisation
    de la piste fusionnée modifie donc directement les notes de chaque piste d'origine.

    ``cfgs`` (un par piste) : les notes que la piste exclut elle-même (keyswitches sous
    ``exclude_below``…) restent hors de la piste fusionnée, donc intactes."""
    first = members[0]
    tmp = pretty_midi.Instrument(program=first.program, is_drum=first.is_drum, name=first.name)
    for k, m in enumerate(members):
        lo = hi = None
        if cfgs is not None:
            lo, hi = cfgs[k].get("exclude_below"), cfgs[k].get("exclude_above")
        tmp.notes.extend(nt for nt in m.notes
                         if not ((lo is not None and nt.pitch < lo) or (hi is not None and nt.pitch > hi)))
    return tmp


def humanize_group_cc(members: Sequence[pretty_midi.Instrument], cfg: Dict[str, Any],
                      rng: np.random.Generator) -> Set[int]:
    """Comme humanize_instrument_cc, mais le même écart s'applique aux CC de même numéro et de
    même instant dans toutes les pistes du groupe (leurs courbes restent identiques)."""
    touched: Set[int] = set()
    for cc_num in cfg.get("humanize_cc") or []:
        events = [c for m in members for c in m.control_changes if c.number == cc_num]
        if not events:
            continue
        times = sorted({round(float(c.time), 6) for c in events})
        walk = smoothed_random_walk(len(times), cfg["cc_walk"], cfg["cc_std"], rng)
        fine = rng.normal(0, cfg["cc_std"] * CC_FINE_NOISE_RATIO, size=len(times))
        delta = {t: float(w + f) for t, w, f in zip(times, walk, fine)}
        for c in events:
            c.value = int(np.clip(round(c.value + delta[round(float(c.time), 6)]), 0, 127))
        touched.add(int(cc_num))
    return touched


def generate_group_cc(members: Sequence[pretty_midi.Instrument], cfg: Dict[str, Any],
                      rng: np.random.Generator, shared_energy_fn: Optional[EnergyFn],
                      warnings: Optional[List[str]] = None) -> Set[int]:
    """Génère UNE courbe de CC d'après toutes les notes du groupe et la recopie sur chaque piste.

    Comme pour une piste seule, « if_missing » ne génère pas un CC déjà présent ; ici « présent »
    veut dire présent sur au moins une piste du groupe.
    """
    if warnings is not None and cfg.get("generate_cc_mode", "if_missing") == "if_missing":
        # CC déjà présents mais différents d'une piste à l'autre : conservés (« if_missing »),
        # donc les pistes du groupe n'auront pas la même dynamique -> on le dit
        for cc_num in cfg.get("generate_cc") or []:
            curves = [tuple((round(float(c.time), 4), int(c.value)) for c in sorted(m.control_changes, key=lambda c: c.time)
                            if c.number == cc_num) for m in members]
            if any(curves) and any(cv != curves[0] for cv in curves):
                warnings.append(
                    f"Groupe « {members[0].name} » : le CC{cc_num} existe déjà et diffère d'une piste à l'autre ; "
                    f"conservé tel quel. Réglez « Si le CC existe déjà » sur « Toujours » (réglages fins, CC générés) "
                    f"pour lui donner la même courbe sur toutes les pistes du groupe.")
    tmp = _merged_instrument(members)
    tmp.control_changes = [c for m in members for c in m.control_changes]
    generated = generate_instrument_cc(tmp, cfg, rng, shared_energy_fn)
    if not generated:
        return set()
    fresh = [c for c in tmp.control_changes if c.number in generated]
    for m in members:
        m.control_changes = [c for c in m.control_changes if c.number not in generated]
        m.control_changes.extend(
            pretty_midi.ControlChange(number=c.number, value=c.value, time=c.time) for c in fresh)
        m.control_changes.sort(key=lambda c: c.time)
    return generated


# ---------------------------------------------------------------------------
# Orchestration principale
# ---------------------------------------------------------------------------


def build_shared_energy_fn(
    pm: pretty_midi.PrettyMIDI,
    base_defaults: Dict[str, Any],
    global_seed: Optional[int],
) -> EnergyFn:
    """Souffle commun à toutes les pistes : marche lissée échantillonnée une fois par phrase."""
    total_end = pm.get_end_time()
    if total_end <= 0:
        return lambda t: 0.0 if np.ndim(t) == 0 else np.zeros(np.shape(t))

    phrase_s = max(float(base_defaults.get("ensemble_phrase_seconds", 6.0)), 1.0)
    n_anchors = max(2, int(total_end / phrase_s) + 1)
    anchor_times = np.linspace(0, total_end, n_anchors)
    shared_rng = np.random.default_rng(global_seed) if global_seed is not None else np.random.default_rng()
    anchor_values = smoothed_random_walk(n_anchors, base_defaults.get("ensemble_walk", 0.5), 1.0, shared_rng)

    def shared_energy_fn(t: Any) -> Any:
        values = np.interp(t, anchor_times, anchor_values)
        return float(values) if np.ndim(values) == 0 else values

    return shared_energy_fn


def _track_rng(cfg: Dict[str, Any], global_seed: Optional[int], idx: int) -> np.random.Generator:
    track_seed = cfg.get("seed")
    if track_seed is None:
        track_seed = global_seed
    if track_seed is None:
        return np.random.default_rng()
    return np.random.default_rng(int(round(float(track_seed))) + idx * 7919)


def humanize_file(
    pm: pretty_midi.PrettyMIDI,
    base_defaults: Dict[str, Any],
    config_json: Optional[Dict[str, Any]],
    global_seed: Optional[int],
    curve_data: Optional[CurveData] = None,
    report: Optional[HumanizeReport] = None,
) -> pretty_midi.PrettyMIDI:
    """Humanise toutes les pistes actives de ``pm`` (en place) et retourne ``pm``.

    Les réglages globaux (dérive, souffle commun, durée de phrase) sont lus
    dans ``base_defaults`` complété par ``config_json["default"]``.
    """
    config_json = config_json or {}
    global_cfg = dict(base_defaults)
    global_cfg.update(config_json.get("default") or {})

    tempo_map = TempoMap(pm)
    shared_energy_fn = build_shared_energy_fn(pm, global_cfg, global_seed)
    phrase_s = max(float(global_cfg.get("ensemble_phrase_seconds", 6.0)), 1.0)

    # Courbe de dérive d'amplitude unitaire, commune à toutes les pistes
    drift_curve = None
    total_end = pm.get_end_time()
    if total_end > 0:
        drift_seed = global_cfg.get("drift_seed")
        if drift_seed is None:
            drift_seed = global_seed
        drift_curve = build_drift_curve(
            duration_s=total_end, step_ticks=0, amount=1.0, seed=drift_seed,
            step_s=float(global_cfg.get("drift_step_ms", 500.0)) / 1000.0)

    def track_cfg(idx: int) -> Dict[str, Any]:
        inst = pm.instruments[idx]
        name = inst.name if inst.name else pretty_midi.program_to_instrument_name(inst.program)
        cfg = resolve_track_config(base_defaults, config_json, idx, name, inst.is_drum)
        for key in GLOBAL_ONLY:
            if key in global_cfg:
                cfg[key] = global_cfg[key]
        return cfg

    if global_cfg.get("group_same_instrument"):
        units = group_tracks(pm.instruments)
    else:
        units = [[i] for i in range(len(pm.instruments))]

    for unit in units:
        cfgs = {idx: track_cfg(idx) for idx in unit}
        active = [idx for idx in unit if cfgs[idx].get("enabled", True)]
        if not active:
            continue
        idx = active[0]
        cfg = cfgs[idx]

        if len(active) == 1:
            inst = pm.instruments[idx]
            rng = _track_rng(cfg, global_seed, idx)
            processed = humanize_instrument_notes(
                inst, cfg, rng, shared_energy_fn, drift_curve, curve_data, tempo_map, phrase_s)
            touched = humanize_instrument_cc(inst, cfg, rng)
            generated = generate_instrument_cc(inst, cfg, rng, shared_energy_fn)
            owners = {idx: processed}
            lanes = {idx: (touched, generated)}
        else:
            members = [pm.instruments[i] for i in active]
            def _shared(c):
                return {k: v for k, v in c.items() if k not in _PER_TRACK_KEYS}

            for other in active[1:]:
                if _shared(cfgs[other]) != _shared(cfg):
                    if report is not None:
                        report.group_warnings.append(
                            f"Groupe « {members[0].name or idx} » : les réglages propres de la piste {other} "
                            f"sont ignorés, ceux de la piste {idx} s'appliquent à tout le groupe.")
            rng = _track_rng(cfg, global_seed, idx)
            merged = _merged_instrument(members, [cfgs[i] for i in active])
            processed = humanize_instrument_notes(
                merged, {**cfg, "exclude_below": None, "exclude_above": None}, rng, shared_energy_fn, drift_curve, curve_data, tempo_map, phrase_s)
            touched = humanize_group_cc(members, cfg, rng)
            generated = generate_group_cc(members, cfg, rng, shared_energy_fn,
                                           report.group_warnings if report is not None else None)
            done = {id(nt) for nt in processed}
            owners = {i: [nt for nt in pm.instruments[i].notes if id(nt) in done] for i in active}
            lanes = {i: (touched, generated) for i in active}
            if report is not None:
                report.groups.append(list(active))

        if report is not None:
            for i, notes in owners.items():
                t, g = lanes[i]
                report.enabled_tracks.append(i)
                report.processed_notes[i] = notes
                report.cc_lanes[i] = t | g
                report.generated_cc[i] = g

    return pm


def summarize_changes(
    original_values: Dict[int, Tuple[float, float, int]],
    report: HumanizeReport,
) -> Dict[str, Any]:
    """Statistiques sur les seules notes traitées, comparées note à note (par identité).

    ``original_values`` : id(note) → (début, fin, vélocité) avant humanisation.
    """
    dv: List[float] = []
    dt: List[float] = []
    changed = 0
    for notes in report.processed_notes.values():
        for nt in notes:
            before = original_values.get(id(nt))
            if before is None:
                continue
            d_t = abs(float(nt.start) - before[0]) * 1000.0
            d_v = abs(int(nt.velocity) - int(before[2]))
            dt.append(d_t)
            dv.append(d_v)
            if d_v or d_t > 1e-6 or abs(nt.end - before[1]) > 1e-9:
                changed += 1
    stats: Dict[str, Any] = {
        "pistes_traitees": len(report.enabled_tracks),
        "notes_traitees": len(dv),
        "notes_modifiees": changed,
    }
    if dv:
        stats.update({
            "delta_velocite_moyen": round(float(sum(dv)) / len(dv), 2),
            "delta_temps_moyen_ms": round(float(sum(dt)) / len(dt), 1),
            "delta_temps_max_ms": round(float(max(dt)), 1),
        })
    return stats


def describe_tracks(pm: pretty_midi.PrettyMIDI) -> List[str]:
    lines = [f"{len(pm.instruments)} piste(s) détectée(s) :"]
    for i, inst in enumerate(pm.instruments):
        name = inst.name if inst.name else pretty_midi.program_to_instrument_name(inst.program)
        drum_tag = " [DRUM]" if inst.is_drum else ""
        vels = [n.velocity for n in inst.notes]
        pitches = [n.pitch for n in inst.notes]
        vel_range = f"{min(vels)}-{max(vels)}" if vels else "—"
        pitch_range = f"{min(pitches)}-{max(pitches)}" if pitches else "—"
        cc_nums = sorted({c.number for c in inst.control_changes})
        lines.append(f"  [{i}] {(name or '(nom vide)'):<28}{drum_tag:<7} notes={len(inst.notes):5d}  "
                     f"vel={vel_range:<9}  pitch={pitch_range:<9}  cc={cc_nums}")
    return lines


# ---------------------------------------------------------------------------
# Ligne de commande
# ---------------------------------------------------------------------------

_CC_LIST_RE = re.compile(r"^\s*\d{1,3}(\s*,\s*\d{1,3})*\s*$")
# Paramètres exposés en options : --velocity-std, --timing-std-ms, etc.
_CLI_KEYS = [
    "velocity_mode", "velocity_base", "velocity_std", "velocity_walk", "accent_strength", "downbeat_period",
    "timing_std_ms", "timing_walk", "timing_noise_model", "arfima_d", "swing", "swing_unit", "swing_ratio",
    "drift_amount", "drift_seed", "drift_step_ms", "exclude_below", "exclude_above",
    "legato_gap_threshold_ms", "gap_ms", "humanize_cc", "cc_std", "cc_walk",
    "generate_cc", "generate_cc_mode", "generate_cc_base", "generate_cc_range", "generate_cc_walk",
    "generate_cc_resolution_ms", "generate_cc_phrase_seconds",
    "ensemble_coherence", "ensemble_walk", "ensemble_phrase_seconds",
]


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m suite.humanizer.humanize_midi",
        description="Humanise un fichier MIDI (vélocité, micro-timing, CC), avec réglages globaux ou par piste. "
                    "Les options de paramètres l'emportent sur le bloc \"default\" du fichier --config.",
    )
    p.add_argument("input", help="Fichier MIDI d'entrée (.mid) ou motif glob (ex : '*.mid')")
    p.add_argument("output", nargs="?", help="Fichier MIDI de sortie, ou dossier de sortie en mode batch")
    p.add_argument("--list-tracks", action="store_true", help="Affiche la liste des pistes et quitte.")
    p.add_argument("--config", default=None,
                   help="Fichier JSON {\"default\": {...}, \"tracks\": {\"<indice|nom|drums>\": {...}}}.")
    p.add_argument("--batch", action="store_true", help="Traite tous les fichiers correspondant au motif d'entrée.")
    p.add_argument("--dry-run", action="store_true", help="Affiche ce qui serait fait sans écrire de fichier.")
    p.add_argument("--seed", type=int, default=None, help="Graine globale (résultat reproductible).")
    p.add_argument("--tracks", default=None, help="N'humaniser que ces indices de piste (ex : 0,2,5).")
    p.add_argument("--no-legato-protect", action="store_true", help="Désactive la préservation du legato.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    for key in _CLI_KEYS:
        kind = PARAM_SPEC[key][0]
        flag = "--" + key.replace("_", "-")
        if kind == "float":
            p.add_argument(flag, dest=key, type=float, default=None, help=f"défaut : {DEFAULTS[key]}")
        elif kind in ("int", "nullable_int"):
            p.add_argument(flag, dest=key, type=int, default=None)
        elif kind == "enum":
            choices = sorted(str(v) for v in PARAM_SPEC[key][1])
            p.add_argument(flag, dest=key, default=None, choices=choices, help=f"défaut : {DEFAULTS[key]}")
        else:  # list_int
            p.add_argument(flag, dest=key, default=None, help="numéros de CC séparés par des virgules (ex : 1,11)")
    return p.parse_args(argv)


def _cli_overrides(args: argparse.Namespace) -> Dict[str, Any]:
    values: Dict[str, Any] = {}
    for key in _CLI_KEYS:
        val = getattr(args, key)
        if val is None:
            continue
        if PARAM_SPEC[key][0] == "list_int" and not _CC_LIST_RE.match(val):
            raise SystemExit(f"Format invalide pour --{key.replace('_', '-')} : '{val}' "
                             "(attendu : nombres séparés par des virgules, ex : 1,11)")
        values[key] = val
    if args.no_legato_protect:
        values["preserve_legato"] = False
    return values


def build_cli_config(args: argparse.Namespace) -> Tuple[Dict[str, Any], List[str]]:
    """Configuration effective : fichier --config nettoyé, puis options de la ligne de commande."""
    raw: Dict[str, Any] = {"default": {}, "tracks": {}}
    if args.config:
        with open(args.config, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    config, fixes = sanitize_block(raw)
    cli, cli_fixes = sanitize_block({"default": _cli_overrides(args)})
    config["default"].update(cli["default"])
    return config, fixes + cli_fixes


def process_one_file(input_path: str, output_path: str, config: Dict[str, Any], seed: Optional[int],
                     tracks_filter: Optional[Set[int]], dry_run: bool) -> bool:
    from .midi_io import capture_original, sanitize_for_daw, validate_bytes, write_midi

    try:
        with open(input_path, "rb") as fh:
            raw = fh.read()
        pm = pretty_midi.PrettyMIDI(io.BytesIO(raw))
    except Exception as e:  # fichier illisible : on passe au suivant
        log.error("Erreur de lecture de '%s' : %s", input_path, e)
        return False

    for line in describe_tracks(pm):
        log.info(line)

    effective = copy.deepcopy(config)
    if tracks_filter is not None:
        for i in range(len(pm.instruments)):
            if i not in tracks_filter:
                effective["tracks"].setdefault(str(i), {})["enabled"] = False

    if dry_run:
        log.info("[dry-run] %s → %s", input_path, output_path)
        return True

    original = capture_original(pm)
    report = HumanizeReport()
    humanize_file(pm, DEFAULTS, effective, seed, report=report)
    removed = sanitize_for_daw(pm, report.cc_lanes, report.groups)
    result = write_midi(raw, pm, original)
    validate_bytes(result.data)

    try:
        validate_outputs([input_path], [output_path])
        with atomic_output(Path(output_path)) as destination:
            destination.write_bytes(result.data)
    except (OSError, ValueError) as exc:
        log.error("Enregistrement du MIDI impossible. %s", exc)
        return False
    stats = summarize_changes(original.values_by_id(), report)
    log.info("Écrit : %s (écriture %s, %d note(s) modifiée(s), %d CC nettoyé(s))",
             output_path, result.writer, stats["notes_modifiees"], removed)
    return True


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = parse_args(argv)

    if args.list_tracks:
        try:
            pm = pretty_midi.PrettyMIDI(args.input)
        except Exception as e:
            log.error("Erreur de lecture de '%s' : %s", args.input, e)
            return 1
        print("\n".join(describe_tracks(pm)))
        return 0

    try:
        config, fixes = build_cli_config(args)
    except (OSError, ValueError) as e:
        log.error("Configuration illisible : %s", e)
        return 1
    for fix in fixes:
        log.warning("Correction de configuration : %s", fix)

    tracks_filter: Optional[Set[int]] = None
    if args.tracks:
        try:
            tracks_filter = {int(x) for x in args.tracks.split(",") if x.strip()}
        except ValueError:
            log.error("Format invalide pour --tracks : '%s' (attendu : 0,2,5)", args.tracks)
            return 1

    if args.batch or any(c in args.input for c in "*?["):
        files = sorted(f for f in glob.glob(args.input, recursive=True) if f.lower().endswith((".mid", ".midi")))
        if not files:
            log.error("Aucun fichier MIDI ne correspond à '%s'", args.input)
            return 1
        out_dir = Path(args.output or ".")
        outputs = [out_dir / f"{Path(f).stem}_humanise.mid" for f in files]
    else:
        if not args.output:
            log.error("Indiquez un fichier de sortie ou utilisez --list-tracks.")
            return 1
        if not os.path.isfile(args.input):
            log.error("Fichier introuvable. %s", args.input)
            return 1
        files, outputs = [args.input], [Path(args.output)]

    if not args.dry_run:
        try:
            validate_outputs([*files, args.config], outputs)
        except (OSError, ValueError) as exc:
            log.error("Vérifiez les fichiers de destination. %s", exc)
            return 1
    success = sum(process_one_file(f, str(out), config, args.seed, tracks_filter, args.dry_run)
                  for f, out in zip(files, outputs))
    if len(files) > 1:
        log.info("Traitement terminé pour %d fichiers sur %d.", success, len(files))
    return 0 if success == len(files) else 1


if __name__ == "__main__":
    sys.exit(main())
