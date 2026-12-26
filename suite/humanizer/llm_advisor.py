"""
llm_advisor.py — Profil musical d'un MIDI + suggestions de réglages par le LLM local.

L'appel au modèle passe par ``suite.core.llm`` (Ollama). Les réponses sont
validées et bornées par ``param_spec.sanitize_block`` avant d'être renvoyées.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Set, Tuple

import pretty_midi

from ..core import llm
from .midi_io import display_name
from .param_spec import sanitize_block

log = logging.getLogger("suite.humanizer.llm")

LLM_TEMPERATURE = 0.25

# Mots d'articulation repérés dans les noms de piste (« Horns Staccato »…)
ARTICULATION_WORDS: Set[str] = {
    "staccatissimo", "staccato", "tenuto", "marcato",
    "legato", "long", "short", "sustain",
}


def split_instrument_name(name: str) -> Tuple[str, str]:
    """Sépare « Horns Staccato » en (« Horns », « Staccato »)."""
    base_tokens, art_tokens = [], []
    for tok in name.split():
        clean = "".join(ch for ch in tok.lower() if ch.isalpha())
        if clean in ARTICULATION_WORDS:
            art_tokens.append(tok)
        else:
            base_tokens.append(tok)
    return (" ".join(base_tokens) if base_tokens else name, " ".join(art_tokens))


# ---------------------------------------------------------------------------
# Extraction de caractéristiques musicales
# ---------------------------------------------------------------------------


def _std(values: List[float]) -> float:
    if not values:
        return 0.0
    m = sum(values) / len(values)
    return (sum((v - m) ** 2 for v in values) / len(values)) ** 0.5


def extract_features(pm: pretty_midi.PrettyMIDI) -> Dict[str, Any]:
    """Profil technique du fichier, pistes regroupées par instrument de base."""
    _times, tempi = pm.get_tempo_changes()
    bpm = float(tempi[0]) if len(tempi) else None
    ts = None
    bar_s = None
    beat_s = 60.0 / bpm if bpm else None
    if pm.time_signature_changes:
        t0 = pm.time_signature_changes[0]
        ts = f"{int(t0.numerator)}/{int(t0.denominator)}"
        if beat_s:
            bar_s = beat_s * t0.numerator * 4.0 / t0.denominator

    total_end = max(pm.get_end_time(), 0.001)

    groups: Dict[str, Dict[str, Any]] = {}
    for i, inst in enumerate(pm.instruments):
        raw_name = display_name(inst.name) or pretty_midi.program_to_instrument_name(inst.program)
        base, suffix = split_instrument_name(raw_name)
        g = groups.setdefault(base, {"notes": [], "arts": {}, "tracks": [], "ccs": set()})
        g["notes"].extend(inst.notes)
        if suffix:
            g["arts"][suffix] = g["arts"].get(suffix, 0) + 1
        g["tracks"].append({"i": i, "art": suffix or "-"})
        g["ccs"].update(c.number for c in inst.control_changes)

    tracks_out: List[Dict[str, Any]] = []
    for base, g in groups.items():
        notes = sorted(g["notes"], key=lambda n: n.start)
        n = len(notes)
        entry: Dict[str, Any] = {
            "instrument": base,
            "nb_pistes": len(g["tracks"]),
            "articulations": sorted(g["arts"]),
            "pistes": g["tracks"],
            "notes_total": n,
        }
        if n:
            connected = sum(1 for j in range(1, n) if notes[j].start - notes[j - 1].end <= 0.06)
            entry.update({
                "duree_note_moyenne_s": round(sum(nt.end - nt.start for nt in notes) / n, 3),
                "densite_notes_par_s": round(n / total_end, 2),
                "hauteur_min": int(min(nt.pitch for nt in notes)),
                "hauteur_max": int(max(nt.pitch for nt in notes)),
                "velocite_moyenne": round(sum(nt.velocity for nt in notes) / n, 1),
                "velocite_ecart_type": round(_std([nt.velocity for nt in notes]), 1),
                "pct_notes_liees": round(100.0 * connected / n, 1),
                "notes_sous_c2": sum(1 for nt in notes if nt.pitch < 36),
            })
        entry["controleurs_cc"] = sorted(g["ccs"])
        tracks_out.append(entry)

    return {
        "fichier": {
            "duree_totale_s": round(total_end, 2),
            "tempo_bpm": round(bpm, 1) if bpm else None,
            "nb_changements_tempo": int(len(tempi)),
            "mesure": ts,
            "duree_noire_s": round(beat_s, 4) if beat_s else None,
            "duree_mesure_s": round(bar_s, 4) if bar_s else None,
            "nb_pistes": len(pm.instruments),
            "nb_notes_total": sum(len(inst.notes) for inst in pm.instruments),
        },
        "groupes_instruments": tracks_out,
    }


# ---------------------------------------------------------------------------
# Prompt LLM
# ---------------------------------------------------------------------------

ALLOWED_PARAMS_DOC = """\
Clés autorisées dans "default" et dans chaque entrée de "tracks" (toutes optionnelles,
n'inclus que celles que tu veux modifier) :
  enabled (bool)                          activer/désactiver la piste
  velocity_mode ("add"|"replace")         replace = regénère toute la vélocité (saisie peu fiable)
  velocity_base (1-127)                   centre de vélocité en mode replace
  velocity_std (0-40)                     amplitude globale des variations de vélocité
  velocity_walk (0-0.95)                  corrélation du phrasé lent de vélocité
  accent_strength (-30..30)               accent métrique sur les temps forts
  downbeat_period (s)                     période des temps forts, EN SECONDES (voir repères de tempo)
  timing_std_ms (0-80)                    écart-type du décalage temporel humain
  timing_walk (0-0.95)                    corrélation du décalage dans le temps
  timing_noise_model ("random_walk"|"arfima")  arfima = mémoire longue, plus naturel
  swing (0-2)                             intensité du swing appliqué aux contretemps
  swing_unit (0.25|0.5)                   subdivision swinguée en noires (0.5 = croches, 0.25 = doubles)
  swing_ratio (1-5)                       2 = ternaire, 3 = shuffle appuyé
  drift_amount (0-50 ms)                  dérive lente de tempo commune à tout l'ensemble
  preserve_legato (bool)                  protéger les transitions legato
  legato_gap_threshold_ms                 seuil de connexion legato
  gap_ms (0-200)                          silence minimal entre deux notes de même hauteur
  generate_cc ([numéros])                 générer une courbe de phrasé (ex: [1] dynamics/modwheel, [11] expression)
  generate_cc_base (0-127)                niveau central de la courbe générée
  generate_cc_range (0-63)                amplitude du phrasé dynamique
  generate_cc_phrase_seconds              vitesse du mouvement (grand = lent et naturel)
  generate_cc_mode ("if_missing"|"always") always EFFACE la courbe existante : à éviter
  humanize_cc ([numéros])                 perturber des courbes CC EXISTANTES
  cc_std, cc_walk                         amplitude/corrélation de cette perturbation
  ensemble_coherence (0-1)                1 = toutes les pistes respirent ensemble (recommandé 0.4-0.7 pour orchestre)
  ensemble_phrase_seconds                 durée du grand souffle commun (réglage global, "default" seulement)
  exclude_below / exclude_above (0-127)   NE PAS toucher aux notes hors de cette plage (KEYSWITCHES !)
"""


SYSTEM_PROMPT = (
    "Tu es ingénieur du son et programmeur MIDI senior, spécialisé dans la "
    "production au sample (orchestre, jazz, rock, électro). Ta spécialité : rendre "
    "des séquences MIDI programmées crédibles et musicales (jeu humain : vélocité, "
    "micro-timing, phrasé de dynamique via CC, articulations).\n"
    "Tu réponds UNIQUEMENT avec un objet JSON valide, sans texte autour, sans "
    "markdown. Donne directement la réponse."
)


def _tempo_hints(features: Dict[str, Any]) -> str:
    f = features.get("fichier", {})
    beat, bar, bpm = f.get("duree_noire_s"), f.get("duree_mesure_s"), f.get("tempo_bpm")
    if not beat:
        return ("Repères de tempo : tempo inconnu ; downbeat_period = 60 / tempo pour une noire "
                "(0.5 pour une noire à 120 BPM, 1.0 pour une blanche).")
    parts = [f"Repères de tempo (fichier à {bpm} BPM) : downbeat_period = {beat:g} pour accentuer chaque noire, "
             f"{2 * beat:g} pour chaque blanche"]
    if bar:
        parts.append(f", {bar:g} pour le seul premier temps de chaque mesure ({f.get('mesure')})")
    return "".join(parts) + "."


def build_user_prompt(features: Dict[str, Any], user_prompt: str) -> str:
    p: List[str] = []
    p.append("Voici le profil technique d'un fichier MIDI à humaniser :\n")
    p.append(json.dumps(features, ensure_ascii=False, indent=1))
    p.append("\n\n" + ALLOWED_PARAMS_DOC)
    p.append(_tempo_hints(features) + "\n")
    p.append("""\
Consignes :
- Le fichier peut contenir BEAUCOUP de pistes : elles sont regroupées par
  instrument de base, avec la liste des pistes individuelles (champ "pistes",
  où "i" est l'indice à utiliser dans "tracks" et "art" l'articulation).
  Règle l'essentiel au niveau "default", puis affine PAR PISTE (par indice)
  UNIQUEMENT quand c'est musicalement décisif : un staccato ne se phrase pas
  comme un legato (attaques plus nettes, timing plus serré, pas de courbe
  liée), une articulation "Marcato" demande plus d'attaque et d'accent qu'un
  "Tenuto", plus égal et soutenu.
- IMPORTANT pour tenir dans ta limite de sortie : chaque suggestion ne peut
  détailler AU MAXIMUM 8 entrées dans "tracks" (les plus importantes). Tout
  ce qui n'est pas détaillé hérite de "default". Sois économe : n'inclus
  dans chaque bloc que les clés réellement nécessaires ; une clé d'une piste
  remplace la valeur de "default" pour cette piste.
- Les notes très graves et rares sont probablement des KEYSWITCHES :
  utilise exclude_below pour ne jamais les humaniser.
- Pour des instruments expressifs (cordes, vents, guitare...), génère une
  courbe de dynamique via generate_cc [1] et/ou [11] si aucun CC n'existe
  (generate_cc_mode "if_missing" ; une seule entrée "tracks" suffit alors,
  sur l'instrument concerné).
- Reste MODÉRÉ : l'objectif est du réalisme subtil, pas de l'aléatoire criard.

Propose EXACTEMENT 3 suggestions de caractères DIFFÉRENTS, adaptées au
contexte détecté et à la direction artistique éventuelle. Par exemple :
une sobre et réaliste, une expressive/lyrique, une plus affirmée/cinématique.
Nomme chaque suggestion et décris son caractère en une phrase.

Format de réponse EXIGÉ (JSON strict, rien d'autre) :
{"analyse": "ton diagnostic musical en 3-5 phrases",
 "suggestions": [
   {"nom": "nom court", "description": "caractère en 1 phrase",
    "parametres": {"default": {...}, "tracks": {"<indice>": {...}}}},
   ... exactement 3 ...
 ]}
""")
    if user_prompt and user_prompt.strip():
        p.append(f"\nDirection artistique donnée par l'utilisateur (à respecter en priorité) :\n"
                 f"« {user_prompt.strip()} »\n")
    return "\n".join(p)


# ---------------------------------------------------------------------------
# Appel du modèle et validation
# ---------------------------------------------------------------------------


def _with_default_cc(params: Dict[str, Any], name: str, fixes: List[str]) -> None:
    """Ajoute une courbe CC1 « si absente » quand le modèle n'en propose aucune."""
    d = params.setdefault("default", {})
    if d.get("generate_cc") or any(t.get("generate_cc") for t in params.get("tracks", {}).values()):
        return
    d["generate_cc"] = [1]
    d["generate_cc_mode"] = "if_missing"
    d.setdefault("generate_cc_base", 68)
    d.setdefault("generate_cc_range", 25)
    d.setdefault("generate_cc_phrase_seconds", 5)
    fixes.append(f"{name} : generate_cc [1] ajouté (si absent du fichier)")


def parse_ai_response(raw: str, n_tracks: int, done_reason: Optional[str] = None
                      ) -> Tuple[Optional[str], Optional[List[Dict[str, Any]]], List[str]]:
    """Valide la réponse brute du modèle. Retourne (analyse, suggestions ou None, corrections)."""
    parsed = llm.extract_json(raw)
    if not parsed:
        if done_reason == "length":
            return None, None, ["réponse tronquée par la limite de tokens — réessaie avec une direction plus courte"]
        return None, None, ["réponse du modèle inexploitable (pas de JSON)"]

    valid_idx = {str(i) for i in range(n_tracks)}
    analyse = parsed.get("analyse")
    if not isinstance(analyse, str) or not analyse.strip():
        analyse = "(le modèle n'a pas fourni d'analyse textuelle)"
    analyse = analyse.strip()

    suggestions_raw = parsed.get("suggestions")
    if not isinstance(suggestions_raw, list) or not suggestions_raw:
        if isinstance(parsed.get("parametres"), dict):
            params, fixes = sanitize_block(parsed["parametres"], valid_idx)
            if not params["default"] and not any(params["tracks"].values()):
                return analyse, None, fixes + ["aucune suggestion exploitable"]
            _with_default_cc(params, "Proposition", fixes)
            return analyse, [{"nom": "Proposition", "description": "", "parametres": params}], fixes
        return analyse, None, ["aucune suggestion exploitable"]

    suggestions: List[Dict[str, Any]] = []
    fixes: List[str] = []
    for s in suggestions_raw:
        if not isinstance(s, dict):
            continue
        name = str(s.get("nom") or "Suggestion")
        params, f = sanitize_block(s.get("parametres", {}), valid_idx)
        fixes.extend(f"{name} : {x}" for x in f)
        if not params["default"] and not any(params["tracks"].values()):
            fixes.append(f"{name} : aucun paramètre applicable")
            continue
        _with_default_cc(params, name, fixes)
        suggestions.append({"nom": name, "description": str(s.get("description") or ""), "parametres": params})
    if not suggestions:
        return analyse, None, fixes + ["suggestions illisibles"]
    return analyse, suggestions, fixes


def request_ai_profile(pm: pretty_midi.PrettyMIDI, user_prompt: str = ""
                       ) -> Tuple[Optional[str], Optional[List[Dict[str, Any]]], List[str], str]:
    """Interroge le modèle. Retourne (analyse, suggestions, corrections, réponse brute).

    Lève ``llm.LlmError`` si Ollama ne répond pas.
    """
    features = extract_features(pm)
    system = SYSTEM_PROMPT
    if llm.language.get() == "fr":
        system += "\nRédige l’analyse, les noms et les descriptions en français."
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": build_user_prompt(features, user_prompt)},
    ]
    log.info("Appel LLM (%s)…", llm.MODEL)
    raw, done_reason = llm.chat(messages, temperature=LLM_TEMPERATURE)
    analyse, suggestions, fixes = parse_ai_response(raw, len(pm.instruments), done_reason)
    if suggestions:
        log.info("LLM : %d suggestion(s) reçue(s)", len(suggestions))
    return analyse, suggestions, fixes, raw
