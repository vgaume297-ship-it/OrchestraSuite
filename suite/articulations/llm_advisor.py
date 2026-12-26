"""Assistant de réglage du dispatch : profil musical compact du MIDI, suggestion
de rôles et de seuils par le LLM local (Ollama, via ``suite.core.llm``), avec
repli déterministe (heuristique) quand Ollama est indisponible.

Le modèle ne touche JAMAIS au MIDI : il propose des seuils, des rôles et des
noms de pistes de sortie, tous validés/bornés par :func:`sanitize_dispatch_config`.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..core import llm
from ..core.midi import display_name
from . import naming
from .dispatch_by_articulation import (
    DEFAULTS, INSTRUMENT_ALLOWED_ROLES, SETTINGS_BY_KEY, DispatchOptions, _resolve_instrument_id,
    plan_file,
)

LLM_TIMEOUT_S = 900
VALID_ROLES = {"melody", "accompaniment", "bass", "fx", "pad", "auto"}
NO_DISPATCH = "pas_de_dispatch"

# --- Programme General MIDI -> (genre, famille) ---
_GM_FAMILIES = [
    (range(0, 8), "Piano", "clavier"), (range(8, 16), "Chromatic Percussion", "percussion"),
    (range(16, 24), "Organ", "clavier"), (range(24, 32), "Guitar", "corde"),
    (range(32, 40), "Bass", "corde"), (range(40, 41), "Violin", "corde"), (range(41, 42), "Viola", "corde"),
    (range(42, 43), "Cello", "corde"), (range(43, 44), "Contrabass", "corde"),
    (range(44, 52), "Strings", "corde"), (range(52, 56), "Choir", "voix"),
    (range(56, 57), "Trumpet", "cuivre"), (range(57, 58), "Trombone", "cuivre"), (range(58, 59), "Tuba", "cuivre"),
    (range(59, 60), "Muted Trumpet", "cuivre"), (range(60, 61), "French Horn", "cuivre"),
    (range(61, 64), "Brass Section", "cuivre"), (range(64, 65), "Soprano Sax", "anche"),
    (range(65, 66), "Alto Sax", "anche"), (range(66, 67), "Tenor Sax", "anche"),
    (range(67, 68), "Baritone Sax", "anche"), (range(68, 69), "Oboe", "anche"),
    (range(69, 70), "English Horn", "anche"), (range(70, 71), "Bassoon", "anche"),
    (range(71, 72), "Clarinet", "anche"), (range(72, 80), "Flute", "pipe"), (range(80, 88), "Lead", "synth"),
    (range(88, 96), "Pad", "synth"), (range(96, 104), "FX", "effet"), (range(104, 108), "Ethnic", "corde"),
    (range(108, 109), "Kalimba", "percussion"), (range(109, 112), "Ethnic", "anche"),
    (range(112, 120), "Percussive", "percussion"), (range(120, 128), "Sound FX", "effet"),
]


def get_instrument_family(program: int) -> Tuple[str, str]:
    """(genre, famille) pour un programme General MIDI."""
    program = int(program) & 0x7F
    for rng, genre, famille in _GM_FAMILIES:
        if program in rng:
            return genre, famille
    return "Unknown", "other"


def _percentile(values: List[float], q: float) -> Optional[float]:
    if not values:
        return None
    values = sorted(values)
    return values[min(len(values) - 1, int(len(values) * q))]


def _std(values: List[float]) -> float:
    if not values:
        return 0.0
    m = sum(values) / len(values)
    return (sum((v - m) ** 2 for v in values) / len(values)) ** 0.5


def extract_features(pm) -> Dict[str, Any]:
    """Profil compact du fichier, regroupé par instrument de base (noms lisibles)."""
    tempo_times, tempi = pm.get_tempo_changes()
    ts = pm.time_signature_changes[0] if pm.time_signature_changes else None
    total_end = max(pm.get_end_time(), 0.001)

    groups: Dict[str, Dict[str, Any]] = {}
    for i, inst in enumerate(pm.instruments):
        shown = display_name(inst.name) or f"programme {int(inst.program)}"
        base, art = naming.split_track_name(shown)
        g = groups.setdefault(base, {"notes": [], "arts": [], "tracks": [], "ccs": set(),
                                     "program": int(inst.program), "drum": False})
        g["notes"].extend(inst.notes)
        if art and art not in g["arts"]:
            g["arts"].append(art)
        g["tracks"].append({"i": i, "art": art or "-"})
        g["ccs"].update(c.number for c in inst.control_changes)
        g["drum"] = g["drum"] or naming.is_percussion(shown, inst.is_drum)

    out = []
    for base, g in groups.items():
        notes = sorted(g["notes"], key=lambda n: n.start)
        n = len(notes)
        genre, famille = get_instrument_family(g["program"])
        entry: Dict[str, Any] = {
            "instrument": base, "programme": g["program"], "famille": famille, "genre": genre,
            "percussion": g["drum"], "nb_pistes": len(g["tracks"]), "articulations": g["arts"],
            "pistes": g["tracks"], "notes_total": n,
        }
        if n:
            connected = sum(1 for j in range(1, n) if notes[j].start - notes[j - 1].end <= 0.06)
            gaps = [notes[j].start - notes[j - 1].end for j in range(1, n)]
            gaps = [x for x in gaps if -0.01 < x < 0.5]
            entry.update({
                "duree_note_moyenne_s": round(sum(nt.end - nt.start for nt in notes) / n, 3),
                "densite_notes_par_s": round(n / total_end, 2),
                "hauteur_min": int(min(nt.pitch for nt in notes)),
                "hauteur_max": int(max(nt.pitch for nt in notes)),
                "velocite_moyenne": round(sum(nt.velocity for nt in notes) / n, 1),
                "velocite_ecart_type": round(_std([nt.velocity for nt in notes]), 1),
                "pct_notes_liees": round(100.0 * connected / n, 1),
                "notes_sous_c2": sum(1 for nt in notes if nt.pitch < 36),
                "gaps_entre_notes_ms": {
                    q: (round(_percentile(gaps, v) * 1000, 1) if gaps else None)
                    for q, v in (("p10", 0.1), ("p50", 0.5), ("p90", 0.9))
                },
            })
        entry["controleurs_cc"] = sorted(g["ccs"])
        out.append(entry)

    return {
        "fichier": {
            "duree_totale_s": round(total_end, 2),
            "tempo_bpm": round(float(tempi[0]), 1) if len(tempi) else None,
            "changements_tempo": int(len(tempi)),
            "mesure": f"{ts.numerator}/{ts.denominator}" if ts else None,
            "nb_pistes": len(pm.instruments),
            "nb_notes_total": sum(len(i.notes) for i in pm.instruments),
        },
        "groupes_instruments": out,
    }


# ---------------------------------------------------------------------------
# Validation / bornage de la réponse du modèle
# ---------------------------------------------------------------------------

def sanitize_dispatch_config(raw: Any) -> Tuple[Dict[str, Any], List[str]]:
    """Config proposée -> (config propre, corrections). Bornes = SETTINGS_SPEC."""
    fixes: List[str] = []
    clean: Dict[str, Any] = {}
    if not isinstance(raw, dict):
        return {}, ["config racine invalide (ignorée)"]
    for inst_name, inst_cfg in raw.items():
        name = str(inst_name).strip()
        if isinstance(inst_cfg, str) and inst_cfg.strip().lower() == NO_DISPATCH:
            clean[name] = NO_DISPATCH
            continue
        if not isinstance(inst_cfg, dict):
            fixes.append(f"{name} : config invalide, ignorée")
            continue
        ic: Dict[str, Any] = {}
        for key, spec in SETTINGS_BY_KEY.items():
            v = inst_cfg.get(key)
            if v is None:
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                fixes.append(f"{name}.{key} : valeur invalide ({v!r}), ignorée")
                continue
            if fv != fv:
                fixes.append(f"{name}.{key} : valeur invalide, ignorée")
                continue
            bounded = max(spec["min"], min(spec["max"], fv))
            if bounded != fv:
                fixes.append(f"{name}.{key} : {v} -> {bounded} (borné)")
            ic[key] = int(round(bounded)) if isinstance(spec["step"], int) else bounded
        names = inst_cfg.get("articulation_names")
        if isinstance(names, dict):
            clean_names = {}
            for label, out_name in names.items():
                lab = str(label).strip().lower()
                if lab not in naming.LABELS:
                    fixes.append(f"{name}.articulation_names : label inconnu « {label} », ignoré")
                    continue
                if not isinstance(out_name, str) or not out_name.strip():
                    fixes.append(f"{name}.articulation_names.{label} : nom vide, ignoré")
                    continue
                clean_names[lab] = out_name.strip()
            if clean_names:
                ic["articulation_names"] = clean_names
            else:
                fixes.append(f"{name} : aucun nom d'articulation valide")
        if ic:
            clean[name] = ic
    return clean, fixes


def sanitize_roles(raw: Any) -> Dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    return {str(k): str(v).strip().lower() for k, v in raw.items()
            if isinstance(v, str) and str(v).strip().lower() in VALID_ROLES}


def normalize_llm_response(parsed: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]], List[str]]:
    """Accepte les deux formats du modèle : ``{"suggestions": [...]}`` (3 suggestions)
    ou une suggestion « plate » ``{"roles": {...}, "instruments": {...}}``."""
    analyse = parsed.get("analyse") or parsed.get("message") or parsed.get("description")
    analyse = analyse.strip() if isinstance(analyse, str) and analyse.strip() else \
        "(le modèle n'a pas fourni d'analyse textuelle)"
    root_roles = parsed.get("roles")
    raw_list = parsed.get("suggestions")
    if not isinstance(raw_list, list) or not raw_list:
        if isinstance(parsed.get("instruments"), dict) and parsed["instruments"]:
            raw_list = [{"nom": "Suggestion IA", "description": analyse[:160],
                         "instruments": parsed["instruments"], "roles": root_roles}]
        else:
            raw_list = []
    suggestions, fixes = [], []
    for s in raw_list:
        if not isinstance(s, dict):
            continue
        inst_clean, f = sanitize_dispatch_config(s.get("instruments", {}))
        fixes.extend(f)
        roles = sanitize_roles(s.get("roles") if isinstance(s.get("roles"), dict) else root_roles)
        if not roles and not any(inst_clean.values()):
            fixes.append("Suggestion sans réglage applicable ignorée.")
            continue
        suggestions.append({
            "nom": str(s.get("nom") or "Suggestion"),
            "description": str(s.get("description") or ""),
            "instruments": inst_clean,
            "roles": roles,
        })
    return analyse, suggestions, fixes


# ---------------------------------------------------------------------------
# Rôles déterministes (repli sans LLM)
# ---------------------------------------------------------------------------

def infer_roles_from_features(features: Dict[str, Any]) -> Dict[str, str]:
    """Rôle par instrument depuis le profil extrait, sans LLM.

    Normalise le registre par famille et applique INSTRUMENT_ALLOWED_ROLES.
    """
    roles = {}
    for g in features.get("groupes_instruments") or features.get("instruments", []):
        inst = g["instrument"]
        programme = g.get("programme", 0)
        pitch_pct = _compute_family_pitch_percentile(programme, inst, g.get("hauteur_min", 0),
                                                     g.get("hauteur_max", 127))
        role = _infer_role_from_data(g.get("famille", "other"), programme, g.get("notes_total", 0),
                                     pitch_pct)
        allowed = INSTRUMENT_ALLOWED_ROLES.get(_resolve_instrument_id(programme, inst) or "")
        if allowed and role not in allowed:
            role = sorted(allowed)[0]
        roles[inst] = role
    return roles


def _compute_family_pitch_percentile(programme, inst_name, hauteur_min, hauteur_max) -> float:
    family_ranges = [
        (range(40, 44), (36, 76)), (range(44, 52), (36, 96)), (range(56, 61), (34, 88)),
        (range(64, 72), (34, 91)), (range(72, 80), (50, 108)), (range(24, 32), (40, 88)),
        (range(32, 40), (28, 60)),
    ]
    for rng, (lo, hi) in family_ranges:
        if programme in rng:
            return ((hauteur_min + hauteur_max) / 2.0 - lo) / (hi - lo)
    return 0.5


def _infer_role_from_data(famille, programme, notes_total, pitch_percentile=0.5) -> str:
    if famille == "cuivre":
        if programme == 58:
            return "bass"
        if programme == 57:
            return "bass" if pitch_percentile < 0.3 else "melody" if pitch_percentile > 0.7 else "accompaniment"
        if programme in (56, 59, 60):
            return "accompaniment" if notes_total > 500 and pitch_percentile < 0.4 else "melody"
        return "melody" if notes_total < 300 else "accompaniment"
    if famille == "anche":
        return "melody" if notes_total < 400 else "accompaniment"
    if famille == "corde":
        if programme == 43:
            return "bass"
        if programme == 42:
            if pitch_percentile < 0.3:
                return "bass"
            return "melody" if pitch_percentile > 0.6 and notes_total < 300 else "accompaniment"
        if 44 <= programme <= 51:
            return "melody" if notes_total < 200 and pitch_percentile > 0.6 else "pad"
        if programme in (40, 41):
            return "melody"
        if 24 <= programme <= 31:
            return "accompaniment"
        if 32 <= programme <= 39:
            return "bass"
        return "melody"
    if famille == "pipe":
        return "melody"
    if famille == "synth":
        return "pad" if 88 <= programme <= 95 else "melody"
    if famille in ("effet", "percussion"):
        return "fx"
    if famille == "clavier":
        return "melody" if notes_total < 200 else "accompaniment"
    if famille == "voix":
        return "pad"
    return "auto"


def heuristic_profile(pm, catalog: Optional[Dict[str, List[str]]] = None,
                      reglages: Optional[dict] = None) -> Dict[str, Any]:
    """Suggestion déterministe : rôles inférés + seuils effectifs + noms de sortie."""
    features = extract_features(pm)
    roles = infer_roles_from_features(features)
    # Seulement les noms de sortie : figer ici les seuils globaux actuels les ferait
    # passer au niveau « instrument », qui l'emporte ensuite sur les réglages avancés.
    # Les pistes conservées ne sont pas listées (pas de « pas_de_dispatch » qui
    # rendrait l'option « Forcer » inopérante).
    instruments: Dict[str, Any] = {}
    for plan in plan_file(pm, DispatchOptions(catalog=catalog)):
        if plan["action"] == "dispatch":
            instruments.setdefault(plan["base"], {"articulation_names": plan["sorties"]})
    n_disp = len(instruments)
    analyse = (f"Suggestion calculée sans IA : {n_disp} instrument(s) à dispatcher, rôles déduits de la "
               f"famille d'instrument, du registre et du nombre de notes ; seuils actuels conservés.")
    return {
        "source": "heuristique",
        "analyse": analyse,
        "suggestions": [{"nom": "Heuristique", "description": "Rôles déduits de la famille et du registre ; seuils et pistes conservées inchangés.",
                         "instruments": instruments,
                         "roles": {k: v for k, v in roles.items() if k in instruments}}],
        "corrections": [],
        "modele": None,
    }


# ---------------------------------------------------------------------------
# Appel du modèle
# ---------------------------------------------------------------------------

def _build_messages(features: Dict[str, Any], intention: str,
                    catalog: Optional[Dict[str, List[str]]]) -> List[Dict[str, str]]:
    compact = []
    for g in features.get("groupes_instruments", []):
        cg = {k: g[k] for k in ("instrument", "famille", "programme", "notes_total", "articulations",
                                "percussion", "hauteur_min", "hauteur_max", "densite_notes_par_s",
                                "pct_notes_liees", "velocite_moyenne", "notes_sous_c2") if k in g}
        if "gaps_entre_notes_ms" in g:
            cg["gaps_ms"] = g["gaps_entre_notes_ms"]
        compact.append(cg)
    data = json.dumps({"fichier": features.get("fichier", {}), "instruments": compact},
                      ensure_ascii=False, indent=1)
    bounds = ", ".join(f"{k} ({s['min']}-{s['max']})" for k, s in SETTINGS_BY_KEY.items()
                       if k in ("legato_gap_threshold_ms", "staccato_threshold_ms", "staccatissimo_threshold_ms"))
    system = (
        "Tu es ingénieur du son spécialisé MIDI/samples.\n\n"
        f"Données d'un fichier MIDI :\n{data}\n\n"
        "RÔLES (un par instrument) : melody, accompaniment, bass, fx, pad, auto.\n"
        "Labels : " + ", ".join(naming.LABELS) + ".\n"
        f"Seuils autorisés : {bounds}.\n"
        f"Instruments sans articulations (piano, guitare, percussions) ou déjà articulés -> \"{NO_DISPATCH}\".\n"
        "Noms de sortie au format \"<Instrument> <Articulation>\" (ex. \"Horns Legato\").\n\n"
        "Réponds UNIQUEMENT avec un JSON valide :\n"
        '{"analyse": "diagnostic en 2-3 phrases", "suggestions": [{"nom": "...", "description": "...", '
        '"roles": {"Instrument": "melody"}, "instruments": {"Instrument": {"legato_gap_threshold_ms": 60, '
        '"staccato_threshold_ms": 300, "articulation_names": {"legato": "Instrument Legato"}}}}]}\n'
        "Propose 3 suggestions de caractères différents (prudente, adaptée aux écarts réels, musicale)."
    )
    if catalog:
        lines = [f"  {base}: {', '.join(arts)}" for base, arts in catalog.items() if arts]
        system += "\nARTICULATIONS DISPONIBLES PAR INSTRUMENT :\n" + "\n".join(lines) + \
            "\nNe propose QUE ces articulations.\n"
    user = "Analyse ce MIDI, détermine les rôles et propose les seuils de dispatch."
    if intention and intention.strip():
        user += f"\nINTENTION : {intention.strip()}"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


class UnusableResponse(ValueError):
    def __init__(self, message: str, raw: str):
        super().__init__(message)
        self.raw = raw


def request_ai_profile(pm, intention: str = "", catalog: Optional[Dict[str, List[str]]] = None,
                       chat: Optional[Callable] = None) -> Dict[str, Any]:
    """Suggestion par le LLM. Lève ``llm.LlmError`` (injoignable) ou
    :class:`UnusableResponse` (réponse sans suggestion exploitable)."""
    chat = chat or llm.chat
    raw, done_reason = chat(_build_messages(extract_features(pm), intention, catalog),
                            timeout=LLM_TIMEOUT_S, temperature=0.25)
    parsed = llm.extract_json(raw)
    if not parsed:
        why = ("réponse tronquée par la limite de tokens" if done_reason == "length"
               else "réponse du modèle sans JSON exploitable")
        raise UnusableResponse(why, raw)
    analyse, suggestions, fixes = normalize_llm_response(parsed)
    if not suggestions:
        raise UnusableResponse("le modèle n'a renvoyé aucune suggestion exploitable", raw)
    return {"source": "ia", "analyse": analyse, "suggestions": suggestions, "corrections": fixes,
            "modele": llm.MODEL}


def suggest_profile(pm, intention: str = "", catalog: Optional[Dict[str, List[str]]] = None,
                    reglages: Optional[dict] = None, chat: Optional[Callable] = None,
                    check_alive: bool = True) -> Dict[str, Any]:
    """LLM si disponible (``source: "ia"``), sinon repli heuristique (``source: "heuristique"``)."""
    if check_alive and chat is None and not llm.status().get("ok"):
        result = heuristic_profile(pm, catalog, reglages)
        result["avertissement"] = "Assistant IA indisponible : suggestion heuristique (sans IA)."
        return result
    try:
        return request_ai_profile(pm, intention, catalog, chat=chat)
    except llm.LlmError as exc:
        result = heuristic_profile(pm, catalog, reglages)
        result["avertissement"] = f"Échec de l'appel au modèle ({exc}) : suggestion heuristique."
        return result
    except UnusableResponse as exc:
        result = heuristic_profile(pm, catalog, reglages)
        result["avertissement"] = f"Réponse IA inexploitable ({exc}) : suggestion heuristique."
        result["brut"] = (exc.raw or "")[:1500]
        return result


__all__ = ["extract_features", "sanitize_dispatch_config", "normalize_llm_response", "infer_roles_from_features",
           "heuristic_profile", "request_ai_profile", "suggest_profile", "DEFAULTS"]
