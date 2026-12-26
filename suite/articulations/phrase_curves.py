"""Courbes de phrase (dynamique / détaché) et tirage pondéré, pour le dispatch.

À ne pas confondre avec ``suite.humanizer.curve_generation`` (autre outil).

Les groupes de notes d'un instrument sont découpés en phrases (silence de
plus de ``phrase_gap_qn`` noires). Pour chaque phrase, l’assistant peut proposer
deux courbes indépendantes : DYNAMIQUE (0 = pp, 1 = ff) et DÉTACHÉ
(0 = lié, 1 = staccatissimo). Elles servent uniquement à départager les
articulations sans signal fiable dans le MIDI (long/marcato, et les
différentes articulations courtes) : un seul tirage par phrase, pour éviter
le papillotement d'articulation. Sans LLM, des courbes plates sont utilisées.
"""

from __future__ import annotations

import json
import logging
import math
import random
from typing import Any, Callable, Dict, List, Optional

import pretty_midi

from ..core import llm

log = logging.getLogger("suite.articulations")

# Articulations sans signal MIDI fiable (départagées par tirage) / détectées.
NO_SIGNAL_ARTS = {"long", "marcato", "staccato", "staccatissimo", "spiccato", "pizzicato"}
DETECTED_ARTS = {"legato", "tremolo"}

PIZZICATO_RARITY = 0.08
CURVE_TIMEOUT_S = 300


# ── Temps musical ────────────────────────────────────────────────────

def seconds_to_qn(pm: pretty_midi.PrettyMIDI, seconds: float) -> float:
    """Position absolue (s) -> noires depuis le début, via la carte de tempo."""
    return pm.time_to_tick(max(0.0, seconds)) / pm.resolution


def span_qn(pm: Optional[pretty_midi.PrettyMIDI], start: float, end: float) -> float:
    """Durée en noires d'un intervalle [start, end] à SA position (négatif si end < start)."""
    if pm is None:
        return (end - start) * 2.0  # 120 BPM par défaut
    sign = 1.0
    if end < start:
        start, end, sign = end, start, -1.0
    return sign * (seconds_to_qn(pm, end) - seconds_to_qn(pm, start))


def segment_phrases_qn(groups: List[list], gap_after: List[float],
                       pm: Optional[pretty_midi.PrettyMIDI], phrase_gap_qn: float = 1.0) -> List[List[int]]:
    """Découpe les groupes en phrases (silence > phrase_gap_qn noires). Indices de groupes."""
    if not groups:
        return []
    phrases: List[List[int]] = []
    current = [0]
    for i in range(len(groups) - 1):
        end_i = min(n.end for n in groups[i])
        gap_qn = span_qn(pm, end_i, end_i + gap_after[i])
        if gap_qn > phrase_gap_qn:
            phrases.append(current)
            current = []
        current.append(i + 1)
    phrases.append(current)
    return phrases


# ── Courbes ──────────────────────────────────────────────────────────

def sanitize_points(points: Any) -> Optional[List[Dict[str, float]]]:
    """Points {position, value} triés par position, bornés à [0, 1] ; None si < 2 points."""
    if not isinstance(points, list):
        return None
    clean = {}
    for pt in points:
        if not isinstance(pt, dict):
            continue
        try:
            x = float(pt.get("position"))
            y = float(pt.get("value"))
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(x) and math.isfinite(y):
            clean[min(1.0, max(0.0, x))] = min(1.0, max(0.0, y))
    if len(clean) < 2:
        return None
    return [{"position": x, "value": clean[x]} for x in sorted(clean)]


def make_interpolator(points: List[Dict[str, float]]) -> Callable[[float], float]:
    """Interpolation linéaire entre points (triés et bornés au préalable)."""
    pts = sanitize_points(points) or []
    if not pts:
        return lambda x: 0.5
    xs = [p["position"] for p in pts]
    ys = [p["value"] for p in pts]

    def interp(x: float) -> float:
        if x <= xs[0]:
            return ys[0]
        if x >= xs[-1]:
            return ys[-1]
        for j in range(len(xs) - 1):
            if xs[j] <= x <= xs[j + 1]:
                width = xs[j + 1] - xs[j]
                if width <= 0:
                    return ys[j + 1]
                return ys[j] + (x - xs[j]) / width * (ys[j + 1] - ys[j])
        return ys[-1]

    return interp


def fallback_curves() -> Dict[str, List[Dict[str, float]]]:
    return {
        "dynamics": [{"position": 0.0, "value": 0.5}, {"position": 1.0, "value": 0.5}],
        "detachment": [{"position": 0.0, "value": 0.3}, {"position": 1.0, "value": 0.3}],
    }


CURVE_SYSTEM_PROMPT = """Tu es un orchestrateur qui analyse le phrasé d'une ligne instrumentale pour en
déduire deux courbes indépendantes sur l'ensemble de chaque phrase :
1. DYNAMIQUE : niveau d'intensité (0 = pianissimo, 1 = fortissimo)
2. DETACHE : caractère d'articulation (0 = pleinement lié, 1 = staccatissimo)
Les deux axes sont indépendants. Pour chaque axe, propose 3 points selon la
position de la phrase dans la forme, la tension et le rôle de la ligne.
Réponds uniquement en JSON valide. Chaque point porte position (0 à 1) et value (0 à 1)."""

CURVE_EXAMPLE = """{"courbes": [{"phrase_id": "inst_p0",
  "dynamics": [{"position": 0.0, "value": 0.35}, {"position": 0.55, "value": 0.75}, {"position": 1.0, "value": 0.5}],
  "detachment": [{"position": 0.0, "value": 0.1}, {"position": 0.5, "value": 0.7}, {"position": 1.0, "value": 0.2}]}]}"""


def _phrase_summary(groups, phrase_indices, phrase_id, role, pm, max_notes=20) -> Dict[str, Any]:
    notes = [n for i in phrase_indices for n in groups[i]]
    start = min(n.start for n in notes)
    end = max(n.end for n in notes)
    span = max(end - start, 1e-6)
    tempo_times, tempi = pm.get_tempo_changes()
    bpm = float(tempi[0]) if len(tempi) else 120.0
    for t, b in zip(tempo_times, tempi):
        if t <= start:
            bpm = float(b)
    meter = "4/4"
    for ts in pm.time_signature_changes:
        if ts.time <= start:
            meter = f"{ts.numerator}/{ts.denominator}"
    items = [{"pos": round((n.start - start) / span, 3), "pitch": n.pitch,
              "dur_ms": round((n.end - n.start) * 1000), "vel": n.velocity} for n in notes]
    if len(items) > max_notes:
        step = len(items) // max_notes
        items = items[::step][:max_notes]
    return {
        "phrase": phrase_id,
        "role": role,
        "duree_s": round(end - start, 2),
        "nb_notes": len(notes),
        "hauteur_min_max": f"{min(n.pitch for n in notes)}-{max(n.pitch for n in notes)}",
        "velocite_moyenne": round(sum(n.velocity for n in notes) / len(notes)),
        "duree_moyenne_ms": round(sum(n.end - n.start for n in notes) / len(notes) * 1000),
        "mesure_tempo": f"{meter}, {round(bpm)} bpm",
        "notes": items,
    }


def parse_curve_batch(raw: str) -> Dict[str, Dict[str, list]]:
    """Réponse LLM -> {phrase_id: {dynamics, detachment}} (points triés et bornés).

    Accepte un tableau ou un objet contenant un tableau (``format: json``
    d'Ollama impose un objet racine).
    """
    text = llm.strip_think(raw or "")
    data: Any = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        for open_c, close_c in (("{", "}"), ("[", "]")):
            s, e = text.find(open_c), text.rfind(close_c)
            if s >= 0 and e > s:
                try:
                    data = json.loads(text[s:e + 1])
                    break
                except json.JSONDecodeError:
                    continue
    if isinstance(data, dict):
        if "phrase_id" in data:
            data = [data]
        elif "courbes" in data:
            data = data["courbes"]
        else:
            data = next((v for v in data.values() if isinstance(v, list)), None)
    result: Dict[str, Dict[str, list]] = {}
    if not isinstance(data, list):
        return result
    for item in data:
        if not isinstance(item, dict) or not item.get("phrase_id"):
            continue
        dyn = sanitize_points(item.get("dynamics"))
        det = sanitize_points(item.get("detachment"))
        if dyn and det:
            result[str(item["phrase_id"])] = {"dynamics": dyn, "detachment": det}
    return result


def generate_phrase_curves(pm, inst, groups, phrase_indices_list, role="auto", batch_size=15,
                           cancelled: Optional[Callable[[], bool]] = None,
                           chat: Optional[Callable] = None,
                           stats: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """Courbes par phrase, par lots de ``batch_size`` phrases par appel LLM.

    Toute phrase sans réponse exploitable reçoit des courbes plates ; ``stats``
    (facultatif) compte les phrases traitées et celles réellement issues du modèle.
    """
    chat = chat or llm.chat
    results: List[Dict[str, Any]] = []
    name = inst.name or "piste"
    for b0 in range(0, len(phrase_indices_list), batch_size):
        if cancelled and cancelled():
            break
        batch = list(enumerate(phrase_indices_list[b0:b0 + batch_size], start=b0))
        payload = [_phrase_summary(groups, idx, f"{name}_p{k}", role, pm) for k, idx in batch]
        user = ("Phrases consécutives d'un même instrument. Propose les courbes DYNAMIQUE et "
                "DETACHE pour CHACUNE, en tenant compte de leur enchaînement.\n\n"
                f"{json.dumps(payload, ensure_ascii=False)}\n\nExemple de réponse :\n{CURVE_EXAMPLE}\n\n"
                'Réponds avec {"courbes": [{"phrase_id": "...", "dynamics": [...], "detachment": [...]}]} '
                "— un objet par phrase, dans le même ordre.")
        try:
            raw, done = chat([{"role": "system", "content": CURVE_SYSTEM_PROMPT},
                              {"role": "user", "content": user}], timeout=CURVE_TIMEOUT_S, temperature=0.3)
            curves = parse_curve_batch(raw) if done != "length" else {}
        except llm.LlmError as exc:
            log.warning("Courbes IA (%s) : %s — courbes plates", name, exc)
            curves = {}
        for k, idx in batch:
            c = curves.get(f"{name}_p{k}")
            if stats is not None:
                stats["phrases"] += 1
                stats["ia"] += 1 if c else 0
            c = c or fallback_curves()
            results.append({
                "indices": idx,
                "dynamics_interp": make_interpolator(c["dynamics"]),
                "detachment_interp": make_interpolator(c["detachment"]),
                "dynamics_points": c["dynamics"],
                "detachment_points": c["detachment"],
            })
    return results


def build_curve_lookup(groups: List[list], phrase_results: List[Dict[str, Any]]) -> List[Dict[str, float]]:
    """Cibles de courbe par index de groupe (mêmes groupes que ceux classés)."""
    lookup: List[Optional[Dict[str, float]]] = [None] * len(groups)
    for phrase in phrase_results:
        indices = [i for i in phrase["indices"] if 0 <= i < len(groups)]
        if not indices:
            continue
        start = min(n.start for i in indices for n in groups[i])
        end = max(n.end for i in indices for n in groups[i])
        span = max(end - start, 1e-6)
        for i in indices:
            pos = min(1.0, max(0.0, (min(n.start for n in groups[i]) - start) / span))
            lookup[i] = {"dynamics_target": phrase["dynamics_interp"](pos),
                         "detachment_target": phrase["detachment_interp"](pos)}
    return [x or {"dynamics_target": 0.5, "detachment_target": 0.3} for x in lookup]


# ── Tirage pondéré ───────────────────────────────────────────────────

def sample_long_group(dynamics_target: float, rng: random.Random) -> str:
    """Long ou marcato : intensité haute -> marcato plus probable."""
    marcato_w = 0.15 + min(1.0, max(0.0, dynamics_target)) * 0.40
    return rng.choices(["long", "marcato"], weights=[1.0 - marcato_w, marcato_w])[0]


def sample_short_group(detachment_target: float, rng: random.Random, allow_pizzicato: bool = True) -> str:
    """Staccatissimo / staccato / spiccato selon le détaché ; pizzicato rare si autorisé."""
    if allow_pizzicato and rng.random() < PIZZICATO_RARITY:
        return "pizzicato"
    d = min(1.0, max(0.0, detachment_target))
    return rng.choices(["staccatissimo", "staccato", "spiccato"],
                       weights=[d * 0.6, 0.3 + (1.0 - d) * 0.3, 0.15 + (1.0 - d) * 0.15])[0]
