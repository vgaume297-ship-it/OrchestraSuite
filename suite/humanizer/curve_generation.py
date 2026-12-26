"""
curve_generation.py — Génération automatique de courbes de dynamique par phrase.

Priorité des signaux :
  1. CC1 (modulation/dynamique) / CC11 (expression) existants dans le MIDI
  2. Heuristique structurelle (contour mélodique, densité rythmique, vélocités)
  3. Assistant activé par l’utilisateur, phrase par phrase

Usage : point de départ éditable dans l'UI, pas un remplacement de l'édition manuelle.
"""

from __future__ import annotations

import json
import logging
import math
from typing import Any, Dict, List, Optional, Tuple

import pretty_midi

from ..core import llm

log = logging.getLogger("suite.humanizer.curves")


# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

N_SAMPLE_POINTS: int = 8  # points par phrase pour la courbe générée
MIN_NOTES_FOR_ANALYSIS: int = 3  # en dessous, courbe plate


# ---------------------------------------------------------------------------
# Path 1 : CC1 / CC11
# ---------------------------------------------------------------------------

def _extract_cc_curve(
    inst: pretty_midi.Instrument,
    t_start: float,
    t_end: float,
    cc_numbers: List[int],
) -> Optional[List[Dict[str, float]]]:
    """
    Extrait une courbe interpolée à partir de CC existants dans une plage temporelle.
    Retourne une liste de points {x: 0-1, y: 1-127} ou None si pas de CC.
    """
    cc_events = []
    for c in inst.control_changes:
        if c.number in cc_numbers and t_start <= c.time <= t_end:
            cc_events.append((c.time, float(c.value)))

    if len(cc_events) < 2:
        return None

    cc_events.sort(key=lambda e: e[0])
    duration = t_end - t_start
    if duration <= 0:
        return None

    points = []
    for t, v in cc_events:
        x = (t - t_start) / duration
        points.append({"x": max(0.0, min(1.0, x)), "y": max(1, min(127, round(v)))})

    # Assurer les bornes
    if points[0]["x"] > 0.01:
        points.insert(0, {"x": 0.0, "y": points[0]["y"]})
    if points[-1]["x"] < 0.99:
        points.append({"x": 1.0, "y": points[-1]["y"]})

    return points


# ---------------------------------------------------------------------------
# Path 2 : Heuristique structurelle
# ---------------------------------------------------------------------------

def _phrase_notes(
    inst: pretty_midi.Instrument,
    t_start: float,
    t_end: float,
) -> List[pretty_midi.Note]:
    """Retourne les notes d'un instrument dans une plage temporelle, triées par start."""
    return [n for n in inst.notes if n.start >= t_start - 0.001 and n.start < t_end + 0.001]


def _heuristic_curve(notes: List[pretty_midi.Note], t_start: float, t_end: float) -> List[Dict[str, float]]:
    """
    Génère une courbe heuristique à partir du contour mélodique et de la densité rythmique.

    Signaux utilisés :
    - Contour de hauteur : notes plus hautes → légère montée de dynamique
    - Densité rythmique : plus de notes par unité de temps → plus d'énergie
    - Lissage de la vélocité existante comme baseline
    """
    duration = t_end - t_start
    if duration <= 0 or not notes:
        return [{"x": 0.0, "y": 64}, {"x": 1.0, "y": 64}]

    n = len(notes)
    if n < MIN_NOTES_FOR_ANALYSIS:
        avg_vel = sum(nv.velocity for nv in notes) / n
        return [{"x": 0.0, "y": round(avg_vel)}, {"x": 1.0, "y": round(avg_vel)}]

    # Découper en NSamplePoints segments
    seg_duration = duration / N_SAMPLE_POINTS
    points = []

    pitches_all = [nv.pitch for nv in notes]
    p_min, p_max = min(pitches_all), max(pitches_all)
    p_range = max(p_max - p_min, 1)

    for si in range(N_SAMPLE_POINTS):
        seg_t_start = t_start + si * seg_duration
        seg_t_end = seg_t_start + seg_duration
        seg_notes = [nv for nv in notes if nv.start >= seg_t_start - 0.001 and nv.start < seg_t_end + 0.001]

        x = (si + 0.5) / N_SAMPLE_POINTS

        if not seg_notes:
            # Pas de notes : pas de point, la courbe interpole entre les voisins
            continue

        # Signal 1 : vélocité moyenne lissée (baseline)
        avg_vel = sum(nv.velocity for nv in seg_notes) / len(seg_notes)

        # Signal 2 : contour de hauteur (note la plus haute influence la dynamique)
        avg_pitch = sum(nv.pitch for nv in seg_notes) / len(seg_notes)
        pitch_factor = (avg_pitch - p_min) / p_range  # 0..1
        pitch_boost = pitch_factor * 15 - 7.5  # -7.5 à +7.5

        # Signal 3 : densité rythmique (nombre de notes / durée du segment)
        density = len(seg_notes) / max(seg_duration, 0.01)
        # Normaliser par la densité moyenne de la phrase
        avg_density = n / max(duration, 0.01)
        density_ratio = density / max(avg_density, 0.01)
        density_boost = (density_ratio - 1.0) * 8  # ±8 environ

        # Combinaison
        target = avg_vel + pitch_boost + density_boost
        target = max(1, min(127, round(target)))
        points.append({"x": round(x, 4), "y": target})

    if not points:
        avg_vel = round(sum(nv.velocity for nv in notes) / n)
        return [{"x": 0.0, "y": avg_vel}, {"x": 1.0, "y": avg_vel}]

    # Lisser la courbe (moyenne glissante)
    if len(points) >= 3:
        ys = [p["y"] for p in points]
        smoothed = []
        for i in range(len(ys)):
            window = []
            for j in range(max(0, i - 1), min(len(ys), i + 2)):
                window.append(ys[j])
            smoothed.append(round(sum(window) / len(window)))
        for i, p in enumerate(points):
            p["y"] = max(1, min(127, smoothed[i]))

    # S'assurer que les bornes sont présentes
    if points[0]["x"] > 0.01:
        points.insert(0, {"x": 0.0, "y": points[0]["y"]})
    if points[-1]["x"] < 0.99:
        points.append({"x": 1.0, "y": points[-1]["y"]})

    return points


# ---------------------------------------------------------------------------
# Path 3 : LLM local — raisonnement musical contextuel
# ---------------------------------------------------------------------------

CURVE_LLM_SYSTEM = (
    "Tu es un chef d'orchestre et arrangeur expérimenté. Tu analyses des phrases "
    "musicales MIDI et proposes des courbes de dynamique (vélocité) pour rendre "
    "la performance plus musicale et expressive.\n"
    "Tu réponds UNIQUEMENT avec un objet JSON valide, sans texte autour, sans "
    "markdown."
)


def _build_phrase_summary(
    notes: List[pretty_midi.Note],
    t_start: float,
    t_end: float,
    phrase_idx: int,
    total_phrases: int,
    prev_notes: Optional[List[pretty_midi.Note]] = None,
    next_notes: Optional[List[pretty_midi.Note]] = None,
) -> str:
    """Construit un résumé structuré d'une phrase pour le prompt LLM."""
    duration = t_end - t_start
    n = len(notes)

    # Position dans la forme
    if total_phrases <= 1:
        position = "unique"
    elif phrase_idx == 0:
        position = "début"
    elif phrase_idx == total_phrases - 1:
        position = "fin"
    elif phrase_idx <= total_phrases * 0.33:
        position = "début/milieu"
    elif phrase_idx >= total_phrases * 0.66:
        position = "milieu/fin"
    else:
        position = "milieu"

    # Caractéristiques de la phrase
    if n == 0:
        return json.dumps({"erreur": "pas de notes dans cette phrase"}, ensure_ascii=False)

    pitches = [nv.pitch for nv in notes]
    vels = [nv.velocity for nv in notes]

    # Densité
    density = n / max(duration, 0.01)

    # Contour : monter, descendre, ou stable ?
    first_half = notes[:n // 2] if n > 1 else notes
    second_half = notes[n // 2:] if n > 1 else notes
    avg_pitch_first = sum(nv.pitch for nv in first_half) / len(first_half)
    avg_pitch_second = sum(nv.pitch for nv in second_half) / len(second_half)
    avg_vel_first = sum(nv.velocity for nv in first_half) / len(first_half)
    avg_vel_second = sum(nv.velocity for nv in second_half) / len(second_half)

    if avg_pitch_second > avg_pitch_first + 2:
        contour = "montant"
    elif avg_pitch_second < avg_pitch_first - 2:
        contour = "descendant"
    else:
        contour = "stable"

    summary = {
        "phrase": f"{phrase_idx + 1}/{total_phrases}",
        "position_dans_forme": position,
        "duree_s": round(duration, 2),
        "nb_notes": n,
        "densite_notes_par_s": round(density, 2),
        "hauteur_min_max": f"{min(pitches)}-{max(pitches)}",
        "hauteur_moyenne": round(sum(pitches) / n, 1),
        "velocite_moyenne": round(sum(vels) / n, 1),
        "velocite_min_max": f"{min(vels)}-{max(vels)}",
        "contour_melodique": contour,
        "delta_velocite_debut_fin": round(avg_vel_second - avg_vel_first, 1),
    }

    # Contexte des phrases voisines (résumé très condensé)
    if prev_notes:
        pp = [nv.pitch for nv in prev_notes]
        pv = [nv.velocity for nv in prev_notes]
        summary["phrase_precedente"] = {
            "nb_notes": len(prev_notes),
            "vel_moy": round(sum(pv) / len(pv), 1) if pv else 0,
            "hauteur_moy": round(sum(pp) / len(pp), 1) if pp else 0,
        }
    if next_notes:
        np_ = [nv.pitch for nv in next_notes]
        nv_ = [nv.velocity for nv in next_notes]
        summary["phrase_suivante"] = {
            "nb_notes": len(next_notes),
            "vel_moy": round(sum(nv_) / len(nv_), 1) if nv_ else 0,
            "hauteur_moy": round(sum(np_) / len(np_), 1) if np_ else 0,
        }

    return json.dumps(summary, ensure_ascii=False, indent=1)


def _build_curve_llm_prompt(phrase_summary: str) -> str:
    return f"""Voici le résumé d'une phrase musicale (MIDI) à dynamiser :

{phrase_summary}

Propose une courbe de dynamique (vélocité cible) pour cette phrase.

Contraintes :
- Tu dois proposer entre 3 et 5 points de contrôle
- Chaque point a une position x (0.0 = début de phrase, 1.0 = fin) et une vélocité y (1-127)
- Les points doivent être triés par x croissant
- Justifie CHAQUE point en 1 phrase courte (fonction musicale : montée, climax, résolution, transition, etc.)
- Pense à la FONCTION de cette phrase dans la forme globale (introduction, développement, climax, conclusion, transition)
- Considère les phrases voisines pour la continuité dynamique

Format JSON EXACT (rien d'autre) :
{{"points": [
  {{"x": 0.0, "y": 70, "justification": "début en douceur pour poser le thème"}},
  {{"x": 0.5, "y": 95, "justification": "climax de la phrase, montée vers le pic"}},
  {{"x": 1.0, "y": 60, "justification": "résolution, retour au calme avant la phrase suivante"}}
]}}"""


def _parse_curve_llm_response(raw: str) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Parse la réponse LLM en liste de points + erreur éventuelle.
    Retourne (points, erreur).
    """
    parsed = llm.extract_json(raw)
    if parsed is None:
        return [], "La réponse de l’assistant ne contient aucune courbe exploitable."

    points_raw = parsed.get("points")
    if not isinstance(points_raw, list) or len(points_raw) < 2:
        return [], "La courbe reçue contient moins de deux points."

    points = []
    for p in points_raw:
        if not isinstance(p, dict):
            continue
        try:
            x = float(p["x"])
            y = int(round(float(p["y"])))
            just = str(p.get("justification", ""))
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(x):
            continue
        x = max(0.0, min(1.0, x))
        y = max(1, min(127, y))
        points.append({"x": round(x, 4), "y": y, "justification": just})

    # Deux points à la même abscisse ne définissent pas une courbe.
    distinct = {point["x"]: point for point in points}
    points = [distinct[x] for x in sorted(distinct)]

    if len(points) < 2:
        return [], "La réponse contient moins de deux points valides."

    return points, None


def _llm_curve_for_phrase(
    notes: List[pretty_midi.Note],
    t_start: float,
    t_end: float,
    phrase_idx: int,
    total_phrases: int,
    prev_notes: Optional[List[pretty_midi.Note]] = None,
    next_notes: Optional[List[pretty_midi.Note]] = None,
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Appelle le LLM pour générer une courbe de dynamique pour une phrase.
    Retourne (points_avec_justification, erreur).
    """
    summary = _build_phrase_summary(notes, t_start, t_end, phrase_idx, total_phrases, prev_notes, next_notes)
    prompt = _build_curve_llm_prompt(summary)

    messages = [
        {"role": "system", "content": CURVE_LLM_SYSTEM},
        {"role": "user", "content": prompt},
    ]

    try:
        raw, done_reason = llm.chat(messages, timeout=120, temperature=0.3)
    except llm.LlmError as e:
        return [], f"Assistant indisponible. {e}"

    if done_reason == "length":
        return [], "La réponse de l’assistant a atteint la limite de jetons."

    points, err = _parse_curve_llm_response(raw)
    if err:
        return [], err

    return points, None


# ---------------------------------------------------------------------------
# API publique
# ---------------------------------------------------------------------------

def generate_curve_for_track(
    pm: pretty_midi.PrettyMIDI,
    inst: pretty_midi.Instrument,
    phrase_s: float,
    method: str = "heuristic",
    max_llm_phrases: int = 3,
) -> Tuple[List[List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """
    Génère une courbe de dynamique par phrase de ``phrase_s`` secondes pour un instrument.

    method : "heuristic" ou "llm" (le LLM n'est sollicité que s'il répond ;
    au plus ``max_llm_phrases`` phrases, les suivantes en heuristique).
    Une phrase sans note sur cet instrument reste non dessinée (liste vide).

    Retourne (curves, meta) :
      - curves : liste de phrases, chacune une liste de points {x, y} (+ justification si LLM)
      - meta : une entrée par phrase {"phrase", "method", ...}
    """
    phrase_s = max(float(phrase_s), 1.0)
    total_end = pm.get_end_time()
    if total_end <= 0:
        return [[{"x": 0.0, "y": 64}, {"x": 1.0, "y": 64}]], []

    use_llm = method == "llm"
    llm_unavailable: Optional[str] = None
    if use_llm and not llm.feature_enabled("humanizer_curves"):
        use_llm = False
        llm_unavailable = "Courbes IA désactivées dans les réglages."
    status = llm.status() if use_llm else {}
    if use_llm and (not status.get("ok") or not status.get("model_available", True)):
        use_llm = False
        llm_unavailable = f"Assistant IA indisponible ({llm.OLLAMA_URL})"

    n_phrases = max(1, int(total_end / phrase_s) + 1)
    curves: List[List[Dict[str, Any]]] = []
    meta: List[Dict[str, Any]] = []

    # Pré-calculer toutes les phrases pour le contexte voisin
    all_phrase_notes: List[List[pretty_midi.Note]] = []
    all_phrase_times: List[Tuple[float, float]] = []
    for pi in range(n_phrases):
        t_start = pi * phrase_s
        t_end = min((pi + 1) * phrase_s, total_end)
        all_phrase_notes.append(_phrase_notes(inst, t_start, t_end))
        all_phrase_times.append((t_start, t_end))

    llm_count = 0
    for pi in range(n_phrases):
        t_start, t_end = all_phrase_times[pi]
        phrase_notes = all_phrase_notes[pi]

        # Path 1 : CC1/CC11 (toujours prioritaire)
        cc_curve = _extract_cc_curve(inst, t_start, t_end, [1, 11])
        if cc_curve and len(cc_curve) >= 2:
            curves.append(cc_curve)
            meta.append({"method": "cc", "phrase": pi})
            continue

        if not phrase_notes:
            curves.append([])
            meta.append({"method": "vide", "phrase": pi})
            continue

        if use_llm and llm_count < max_llm_phrases:
            prev_notes = all_phrase_notes[pi - 1] if pi > 0 else None
            next_notes = all_phrase_notes[pi + 1] if pi < n_phrases - 1 else None
            points, err = _llm_curve_for_phrase(
                phrase_notes, t_start, t_end, pi, n_phrases, prev_notes, next_notes)
            llm_count += 1
            if err:
                log.warning("LLM phrase %d : %s — repli heuristique", pi, err)
                curves.append(_heuristic_curve(phrase_notes, t_start, t_end))
                meta.append({"method": "heuristic_fallback", "phrase": pi, "llm_error": err})
            else:
                curves.append(points)
                justifications = [{"x": p["x"], "y": p["y"], "texte": p.get("justification", "")} for p in points]
                meta.append({"method": "llm", "phrase": pi, "justifications": justifications})
        else:
            curves.append(_heuristic_curve(phrase_notes, t_start, t_end))
            entry: Dict[str, Any] = {"method": "heuristic", "phrase": pi}
            if llm_unavailable:
                entry["llm_error"] = llm_unavailable
            meta.append(entry)

    return curves, meta


def pick_reference_track(pm: pretty_midi.PrettyMIDI) -> Optional[int]:
    """Indice de la piste servant de référence : la piste mélodique la plus fournie."""
    candidates = [i for i, inst in enumerate(pm.instruments) if not inst.is_drum and inst.notes]
    if not candidates:
        candidates = [i for i, inst in enumerate(pm.instruments) if inst.notes]
    if not candidates:
        return None
    return max(candidates, key=lambda i: len(pm.instruments[i].notes))


def generate_curves_for_all_tracks(
    pm: pretty_midi.PrettyMIDI,
    phrase_s: float,
    method: str = "heuristic",
    max_llm_phrases: int = 3,
) -> Tuple[List[List[Dict[str, Any]]], List[Dict[str, Any]]]:
    """
    Génère les courbes (communes à toutes les pistes) d'après la piste de
    référence (voir pick_reference_track). Retourne (curves, meta).
    """
    ref = pick_reference_track(pm)
    if ref is None:
        return [[{"x": 0.0, "y": 64}, {"x": 1.0, "y": 64}]], []
    return generate_curve_for_track(pm, pm.instruments[ref], phrase_s, method, max_llm_phrases)
