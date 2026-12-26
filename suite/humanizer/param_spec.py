"""
param_spec.py — Source unique de vérité pour les paramètres du Humanizer.

Ce module définit :
  - PARAM_SPEC : type et bornes de chaque paramètre
  - DEFAULTS : valeurs par défaut
  - PARAM_UI : libellé, explication, pas, unité et groupe (servis par GET /api/humanizer/spec)
  - GLOBAL_ONLY : paramètres lus uniquement au niveau "default" (jamais par piste)
  - les constantes nommées des seuils internes
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# Constantes nommées (seuils internes)
# ---------------------------------------------------------------------------

MIN_NOTE_DURATION_S: float = 0.01
VELOCITY_JUMP_MULTIPLIER: float = 1.2
VELOCITY_SMOOTHING_PASSES: int = 5
CC_FINE_NOISE_RATIO: float = 0.35
VELOCITY_FINE_NOISE_RATIO: float = 0.20
TIMING_FINE_NOISE_RATIO: float = 0.30
CC_DEDUP_THRESHOLD_S: float = 0.02
CC_AFTER_NOTE_TRIM_S: float = 2.0
CURVE_RESIDUAL_NOISE_RATIO: float = 0.15
DEFAULT_TICKS_PER_BEAT: int = 480
RDP_EPSILON: float = 1.0
MAX_UPLOAD_BYTES: int = 50 * 1024 * 1024  # 50 Mo
NOTE_FLOOR_S: float = 0.5
NOTE_FREE_S: float = 2.0
CC_RESOLUTION_MIN_MS: float = 200.0
GENERATED_CC_MIN: int = 40
# CC jamais allégés ni tronqués : sustain, All Sound Off, Reset All Controllers, All Notes Off
PROTECTED_CC: Set[int] = {64, 120, 121, 123}

# ---------------------------------------------------------------------------
# Spécification des paramètres (clé -> type, bornes)
# ("float", min, max) | ("int", min, max) | ("bool",) | ("list_int", max_val)
# | ("enum", {valeurs}) | ("nullable_int", min, max)
# ---------------------------------------------------------------------------

PARAM_SPEC: Dict[str, tuple] = {
    "enabled": ("bool",),
    "seed": ("nullable_int", None, None),
    "exclude_below": ("nullable_int", 0, 127),
    "exclude_above": ("nullable_int", 0, 127),
    "group_same_instrument": ("bool",),
    # --- Vélocité ---
    "velocity_mode": ("enum", {"add", "replace"}),
    "velocity_base": ("float", 1, 127),
    "velocity_std": ("float", 0, 40),
    "velocity_walk": ("float", 0, 0.95),
    "accent_strength": ("float", -30, 30),
    "downbeat_period": ("float", 0.05, 12),
    # --- Micro-timing ---
    "timing_std_ms": ("float", 0, 80),
    "timing_walk": ("float", 0, 0.95),
    "timing_noise_model": ("enum", {"random_walk", "arfima"}),
    "arfima_d": ("float", 0, 0.5),
    "swing": ("float", 0, 2),
    "swing_unit": ("enum", {0.125, 0.25, 0.5, 0.75, 1.0}),
    "swing_ratio": ("float", 1, 5),
    "drift_amount": ("float", 0, 50),
    "drift_seed": ("nullable_int", None, None),
    "drift_step_ms": ("float", 10, 5000),
    # --- Legato / Gap ---
    "preserve_legato": ("bool",),
    "legato_gap_threshold_ms": ("float", 0, 400),
    "gap_ms": ("float", 0, 200),
    # --- CC existants ---
    "humanize_cc": ("list_int", 127),
    "cc_std": ("float", 0, 40),
    "cc_walk": ("float", 0, 0.95),
    # --- CC généré ---
    "generate_cc": ("list_int", 127),
    "generate_cc_mode": ("enum", {"if_missing", "always"}),
    "generate_cc_base": ("float", 0, 127),
    "generate_cc_range": ("float", 0, 63),
    "generate_cc_walk": ("float", 0, 0.95),
    "generate_cc_resolution_ms": ("float", 200, 2000),
    "generate_cc_phrase_seconds": ("float", 1, 90),
    # --- Ensemble ---
    "ensemble_coherence": ("float", 0, 1),
    "ensemble_walk": ("float", 0, 0.99),
    "ensemble_phrase_seconds": ("float", 1, 90),
    # --- Courbe de phrase ---
    "curve_target_strength": ("float", 0, 1),
    "curve_residual_noise_std": ("float", 0, 20),
    "curve_auto_generate": ("bool",),
    "curve_generation_method": ("enum", {"heuristic", "llm"}),
    "curve_max_llm_phrases": ("int", 1, 20),
}

# Paramètres qui décrivent un phénomène commun à tout le fichier : seuls les
# blocs "default" les lisent ; dans un bloc de piste, ils sont ignorés.
GLOBAL_ONLY: Set[str] = {
    "group_same_instrument",
    "drift_seed", "drift_step_ms",
    "ensemble_walk", "ensemble_phrase_seconds",
    "curve_auto_generate", "curve_generation_method", "curve_max_llm_phrases",
}

# ---------------------------------------------------------------------------
# Valeurs par défaut
# ---------------------------------------------------------------------------

DEFAULTS: Dict[str, Any] = {
    "velocity_std": 8.0,
    "velocity_walk": 0.6,
    "accent_strength": 6.0,
    "downbeat_period": 0.5,
    "timing_std_ms": 10.0,
    "timing_walk": 0.5,
    "timing_noise_model": "random_walk",
    "arfima_d": 0.25,
    "swing": 0.0,
    "swing_unit": 0.25,
    "swing_ratio": 2.0,
    "drift_amount": 0.0,
    "drift_seed": None,
    "drift_step_ms": 500.0,
    "exclude_below": None,
    "exclude_above": None,
    "group_same_instrument": False,
    "preserve_legato": True,
    "legato_gap_threshold_ms": 60.0,
    "gap_ms": 0.0,
    "humanize_cc": [],
    "cc_std": 6.0,
    "cc_walk": 0.6,
    "generate_cc": [1, 11],
    "generate_cc_mode": "if_missing",
    "generate_cc_base": 85.0,
    "generate_cc_range": 22.0,
    "generate_cc_walk": 0.85,
    "generate_cc_resolution_ms": 300.0,
    "generate_cc_phrase_seconds": 5.0,
    "enabled": True,
    "seed": None,
    "velocity_mode": "add",
    "velocity_base": 85.0,
    "ensemble_coherence": 0.55,
    "ensemble_walk": 0.5,
    "ensemble_phrase_seconds": 6.0,
    "curve_target_strength": 0.0,
    "curve_residual_noise_std": 2.0,
    "curve_auto_generate": False,
    "curve_generation_method": "heuristic",
    "curve_max_llm_phrases": 3,
}

# ---------------------------------------------------------------------------
# Description pour l'interface (GET /api/humanizer/spec)
# ---------------------------------------------------------------------------

GROUPS: List[Dict[str, str]] = [
    {"id": "general", "label": "Piste"},
    {"id": "velocite", "label": "Vélocité"},
    {"id": "timing", "label": "Micro-timing"},
    {"id": "swing", "label": "Swing"},
    {"id": "derive", "label": "Dérive de tempo"},
    {"id": "legato", "label": "Legato et espacement"},
    {"id": "cc_existants", "label": "CC existants"},
    {"id": "cc_generes", "label": "CC générés"},
    {"id": "ensemble", "label": "Ensemble"},
    {"id": "courbe", "label": "Courbe de dynamique"},
]

# clé -> (groupe, libellé, explication, pas, unité, libellés des options d'enum)
PARAM_UI: Dict[str, Tuple[str, str, str, Optional[float], Optional[str], Optional[Dict[Any, str]]]] = {
    "enabled": (
        "general", "Humaniser",
        "Désactivée, la piste est recopiée telle quelle dans le fichier de sortie.",
        None, None, None),
    "seed": (
        "general", "Graine de la piste",
        "Fixe les variations de cette piste pour les reproduire. Sans valeur, la piste utilise une graine dérivée de la graine globale.",
        1, None, None),
    "group_same_instrument": (
        "general", "Grouper les pistes d'un même instrument",
        "Les pistes qui ne diffèrent que par l'articulation en suffixe (Saxophone alto Legato, Saxophone alto "
        "Staccato…) sont humanisées comme une seule piste : même dynamique, même placement, mêmes CC. "
        "Saxophone alto et saxophone ténor, Violons 1 et Violons 2 restent séparés.",
        None, None, None),
    "exclude_below": (
        "general", "Ignorer les notes sous",
        "Les notes plus graves que cette hauteur (keyswitches en général) ne sont ni déplacées ni modifiées.",
        1, "note MIDI", None),
    "exclude_above": (
        "general", "Ignorer les notes au-dessus",
        "Les notes plus aiguës que cette hauteur ne sont ni déplacées ni modifiées.",
        1, "note MIDI", None),
    "velocity_mode": (
        "velocite", "Mode de vélocité",
        "« Ajouter » varie autour des vélocités écrites ; « Remplacer » les recrée autour d'une valeur centrale, "
        "utile quand la saisie d'origine est uniforme ou peu fiable.",
        None, None, {"add": "Ajouter aux vélocités d'origine", "replace": "Remplacer les vélocités"}),
    "velocity_base": (
        "velocite", "Vélocité centrale",
        "Niveau autour duquel les vélocités sont recréées en mode « Remplacer » (sans effet en mode « Ajouter »).",
        1, None, None),
    "velocity_std": (
        "velocite", "Variation de vélocité",
        "Amplitude typique (écart-type) des écarts aléatoires de vélocité ; 0 = vélocités et accents écrits conservés.",
        0.5, None, None),
    "velocity_walk": (
        "velocite", "Continuité de la vélocité",
        "Près de 0, chaque note varie indépendamment. Près de 1, la vélocité évolue progressivement.",
        0.01, None, None),
    "accent_strength": (
        "velocite", "Accent métrique",
        "Vélocité ajoutée aux notes placées sur les temps forts, dégressive en s'en éloignant ; négatif = temps forts adoucis.",
        1, None, None),
    "downbeat_period": (
        "velocite", "Période des temps forts",
        "Intervalle entre deux temps accentués : durée d'une noire (60 / tempo) pour chaque temps, "
        "d'une mesure pour le seul premier temps.",
        0.05, "s", None),
    "timing_std_ms": (
        "timing", "Imprécision rythmique",
        "Écart-type du décalage des attaques. Essayez 5 à 15 ms, puis vérifiez la précision des passages rapides.",
        0.5, "ms", None),
    "timing_walk": (
        "timing", "Continuité du décalage",
        "Près de 1, le musicien reste en avance ou en retard sur plusieurs notes au lieu de varier à chaque note "
        "(modèle « Marche lissée » uniquement).",
        0.01, None, None),
    "timing_noise_model": (
        "timing", "Modèle de décalage",
        "La marche lissée relie les notes successives. Le modèle ARFIMA corrèle les décalages sur une période plus longue.",
        None, None, {"random_walk": "Marche lissée", "arfima": "ARFIMA (mémoire longue)"}),
    "arfima_d": (
        "timing", "Mémoire ARFIMA",
        "Persistance du décalage dans le modèle ARFIMA : 0 = décalages indépendants, 0.5 = tendance très durable.",
        0.01, None, None),
    "swing": (
        "swing", "Swing",
        "Intensité du retard des contretemps : 0 = jeu droit, 1 = retard complet défini par le ratio, 2 = retard doublé.",
        0.05, None, None),
    "swing_unit": (
        "swing", "Unité du swing",
        "Subdivision swinguée, exprimée en noires et placée d'après le tempo du fichier.",
        None, "noire", {0.125: "Triple croche", 0.25: "Double croche", 0.5: "Croche",
                        0.75: "Croche pointée", 1.0: "Noire"}),
    "swing_ratio": (
        "swing", "Ratio du swing",
        "Rapport de durée entre le temps et son contretemps : 1 = droit, 2 = ternaire (triolet), 3 = shuffle appuyé.",
        0.1, None, None),
    "drift_amount": (
        "derive", "Dérive de tempo",
        "Avance ou retard maximal partagé par toutes les pistes. Réglez à 0 pour désactiver la dérive.",
        0.5, "ms", None),
    "drift_seed": (
        "derive", "Graine de la dérive",
        "Fixe la courbe de dérive. Sans valeur, le moteur utilise la graine globale.",
        1, None, None),
    "drift_step_ms": (
        "derive", "Pas de la dérive",
        "Intervalle entre deux points de la courbe de dérive : court = fluctuations rapides, long = évolution lente.",
        10, "ms", None),
    "preserve_legato": (
        "legato", "Préserver le legato",
        "Garde les notes liées jointives après décalage, pour ne pas casser les transitions legato des banques de sons.",
        None, None, None),
    "legato_gap_threshold_ms": (
        "legato", "Seuil de liaison",
        "Deux notes séparées de moins que cet écart sont considérées liées (legato et phrases du CC généré).",
        5, "ms", None),
    "gap_ms": (
        "legato", "Silence minimal",
        "Raccourcit une note qui s'approche à moins de cet écart de la note suivante de même hauteur ; 0 = désactivé.",
        5, "ms", None),
    "humanize_cc": (
        "cc_existants", "CC existants à varier",
        "Numéros des contrôleurs déjà écrits dont les valeurs reçoivent de légères variations (ex. 1, 11).",
        None, None, None),
    "cc_std": (
        "cc_existants", "Variation des CC",
        "Amplitude typique, en valeur de CC, des variations ajoutées aux CC listés.",
        0.5, None, None),
    "cc_walk": (
        "cc_existants", "Continuité des CC",
        "Près de 1, variations lentes et lissées ; près de 0, variations indépendantes à chaque point.",
        0.01, None, None),
    "generate_cc": (
        "cc_generes", "CC à générer",
        "Numéros des contrôleurs pour lesquels une courbe de phrasé est créée (1 = dynamique/modulation, 11 = expression).",
        None, None, None),
    "generate_cc_mode": (
        "cc_generes", "Si le CC existe déjà",
        "« Seulement s'il manque » conserve une courbe déjà écrite ; « Toujours » la supprime et la remplace.",
        None, None, {"if_missing": "Seulement s'il manque", "always": "Toujours (remplace l'existant)"}),
    "generate_cc_base": (
        "cc_generes", "Niveau central",
        "Valeur moyenne de la courbe générée ; les valeurs générées ne sont jamais relevées artificiellement, y compris dans les phrases liées.",
        1, None, None),
    "generate_cc_range": (
        "cc_generes", "Amplitude",
        "Écart typique de la courbe générée autour du niveau central.",
        1, None, None),
    "generate_cc_walk": (
        "cc_generes", "Continuité",
        "Près de 1, la courbe évolue lentement d'un point d'ancrage à l'autre ; près de 0, changements plus francs.",
        0.01, None, None),
    "generate_cc_resolution_ms": (
        "cc_generes", "Résolution",
        "Espacement visé entre deux points écrits (plus serré sur les pistes très denses) ; "
        "les points redondants sont ensuite supprimés.",
        10, "ms", None),
    "generate_cc_phrase_seconds": (
        "cc_generes", "Durée d'un mouvement",
        "Intervalle entre deux points d'ancrage de la courbe : long = mouvements lents et amples.",
        0.5, "s", None),
    "ensemble_coherence": (
        "ensemble", "Cohérence d'ensemble",
        "Part des variations de vélocité et de CC commune à toutes les pistes : 0 = pistes indépendantes, "
        "1 = tout l'ensemble respire ensemble (0.4 à 0.7 conseillé pour un orchestre).",
        0.05, None, None),
    "ensemble_walk": (
        "ensemble", "Continuité du souffle commun",
        "Près de 1, le souffle commun change lentement d'une phrase à l'autre.",
        0.01, None, None),
    "ensemble_phrase_seconds": (
        "ensemble", "Durée d'une phrase",
        "Longueur d'une phrase, utilisée par le souffle commun et par les courbes de dynamique (une courbe par phrase).",
        0.5, "s", None),
    "curve_target_strength": (
        "courbe", "Attraction vers la courbe",
        "Rapproche la vélocité de chaque note de la courbe de dynamique : 0 = courbe ignorée, 1 = vélocité égale à la courbe.",
        0.05, None, None),
    "curve_residual_noise_std": (
        "courbe", "Variation autour de la courbe",
        "Petite variation aléatoire conservée autour de la courbe pour éviter des vélocités mécaniques.",
        0.5, None, None),
    "curve_auto_generate": (
        "courbe", "Générer la courbe si absente",
        "Sans courbe dessinée, en calcule une d'après le MIDI avant d'humaniser.",
        None, None, None),
    "curve_generation_method": (
        "courbe", "Méthode de génération",
        "L’heuristique utilise le contour mélodique et la densité. L’option IA transmet les descriptions de phrases "
        "au service configuré. Les appels OpenRouter peuvent être facturés.",
        None, None, {"heuristic": "Heuristique", "llm": "Assistant IA"}),
    "curve_max_llm_phrases": (
        "courbe", "Phrases confiées au modèle",
        "Nombre maximal de phrases confiées au modèle. L’heuristique traite les suivantes.",
        1, None, None),
}

_TYPE_NAMES = {
    "float": "float", "int": "int", "bool": "bool", "list_int": "list_int",
    "enum": "enum", "nullable_int": "int",
}


def _sorted_options(values: set) -> list:
    return sorted(values, key=lambda v: (isinstance(v, str), v))


def ui_spec() -> Dict[str, Any]:
    """Description complète des paramètres pour générer l'interface."""
    params: List[Dict[str, Any]] = []
    for key, spec in PARAM_SPEC.items():
        group, label, help_text, step, unit, option_labels = PARAM_UI[key]
        kind = spec[0]
        entry: Dict[str, Any] = {
            "key": key,
            "type": _TYPE_NAMES[kind],
            "nullable": kind == "nullable_int",
            "min": None, "max": None, "step": step,
            "default": DEFAULTS[key],
            "options": None,
            "unit": unit,
            "group": group,
            "scope": "global" if key in GLOBAL_ONLY else "piste",
            "label": label,
            "help": help_text,
        }
        if kind in ("float", "int", "nullable_int"):
            entry["min"], entry["max"] = spec[1], spec[2]
        elif kind == "list_int":
            entry["min"], entry["max"] = 0, spec[1]
        elif kind == "enum":
            labels = option_labels or {}
            entry["options"] = [{"value": v, "label": labels.get(v, str(v))} for v in _sorted_options(spec[1])]
        params.append(entry)
    return {"groups": GROUPS, "params": params}


# ---------------------------------------------------------------------------
# Validation et coercion
# ---------------------------------------------------------------------------

_NULL = object()


def coerce_one(spec: tuple, value: Any) -> Any:
    """Convertit une valeur brute vers le type spécifié (None = illisible, _NULL = null explicite)."""
    kind = spec[0]
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("true", "vrai", "1", "yes", "oui", "on")
        return bool(value)
    if kind == "enum":
        allowed = spec[1]
        if isinstance(value, str):
            v = value.strip().lower()
            for a in allowed:
                if isinstance(a, float):
                    try:
                        if abs(float(v) - a) < 1e-6:
                            return a
                    except ValueError:
                        pass
                elif v == str(a):
                    return a
        elif not isinstance(value, bool):
            try:
                fv = float(value)
                for a in allowed:
                    if isinstance(a, float) and abs(fv - a) < 1e-6:
                        return a
            except (TypeError, ValueError):
                pass
        return None
    if kind == "list_int":
        max_val = spec[1]
        out: List[int] = []
        if isinstance(value, str):
            value = [v.strip() for v in value.split(",") if v.strip()]
        elif not isinstance(value, (list, tuple)):
            value = [value]
        for item in value:
            try:
                iv = int(round(float(item)))
            except (TypeError, ValueError):
                continue
            if 0 <= iv <= max_val and iv not in out:
                out.append(iv)
        return out
    if kind == "nullable_int":
        if value is None or (isinstance(value, str) and not value.strip()):
            return _NULL
        try:
            f = float(value)
        except (TypeError, ValueError):
            return None
        lo, hi = spec[1], spec[2]
        if lo is not None:
            f = max(lo, f)
        if hi is not None:
            f = min(hi, f)
        return int(round(f))
    # float / int scalaires
    if isinstance(value, bool):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    lo, hi = spec[1], spec[2]
    f = max(lo, min(hi, f))
    if kind == "int":
        return int(round(f))
    return round(f, 4)


def _clean_params(block: dict, where: str, fixes: List[str], track_level: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, v in block.items():
        spec = PARAM_SPEC.get(k)
        if spec is None:
            fixes.append(f"{where}.{k} : clé inconnue, ignorée")
            continue
        if track_level and k in GLOBAL_ONLY:
            fixes.append(f"{where}.{k} : réglage global, ignoré au niveau d'une piste")
            continue
        cv = coerce_one(spec, v)
        if cv is _NULL:
            out[k] = None
            continue
        if cv is None:
            fixes.append(f"{where}.{k} : valeur illisible ({v!r}), ignorée")
            continue
        out[k] = cv
    return out


def sanitize_block(block: Any, valid_track_indices: Optional[Set[str]] = None) -> Tuple[Dict[str, Any], List[str]]:
    """
    Nettoie un bloc {"default": {...}, "tracks": {"<clé>": {...}}} arbitraire.
    Retourne (bloc_propre, liste_des_corrections). Le résultat a toujours
    les deux clés "default" et "tracks".
    """
    fixes: List[str] = []
    clean: Dict[str, Any] = {"default": {}, "tracks": {}}
    if not isinstance(block, dict):
        return clean, ["bloc racine invalide (ignoré)"]

    default_in = block.get("default", {})
    if isinstance(default_in, dict):
        clean["default"] = _clean_params(default_in, "default", fixes, track_level=False)
    elif default_in is not None:
        fixes.append("default : bloc invalide, ignoré")

    tracks_in = block.get("tracks", {})
    if isinstance(tracks_in, dict):
        for tkey, tblock in tracks_in.items():
            tk = str(tkey)
            if valid_track_indices is not None and tk not in valid_track_indices:
                fixes.append(f"tracks.{tk} : piste inexistante, ignorée")
                continue
            if not isinstance(tblock, dict):
                fixes.append(f"tracks.{tk} : bloc invalide, ignoré")
                continue
            tb = _clean_params(tblock, f"tracks.{tk}", fixes, track_level=True)
            if tb:
                clean["tracks"][tk] = tb
    elif tracks_in is not None:
        fixes.append("tracks : bloc invalide, ignoré")
    return clean, fixes
