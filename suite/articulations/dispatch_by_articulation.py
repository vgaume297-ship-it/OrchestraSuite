"""Dispatch par articulation : redistribue les notes d'une piste (une piste par
instrument) vers des pistes de SORTIE nommées « <instrument> <Articulation> ».

Mode 1 du README (fichier sans articulations nommées). Pour un fichier dont
les pistes portent déjà une articulation, ces pistes sont conservées telles
quelles (sauf option ``force``) : utiliser plutôt la validation (mode 2).

Classification par groupe de notes simultanées (accord = un groupe), couche 1
purement fondée sur le MIDI (durée, écart, vélocité, intervalle, répétition),
couche 2 contrainte par le rôle musical (mélodie, basse, accompagnement…).

Articulations détectées : legato, long, staccato, staccatissimo, marcato,
spiccato, pizzicato, tremolo. Tenuto et harmoniques ne sont pas détectables
depuis le MIDI seul.

Usage :
    python -m suite.articulations.dispatch_by_articulation entree.mid sortie.mid [--config cfg.json]
"""

from __future__ import annotations

import bisect
import argparse
import json
import math
import random
import re
import sys
from bisect import bisect_left
from collections import Counter, OrderedDict, defaultdict
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..core.files import atomic_output, validate_outputs
from ..core.midi import MidiError, derive_instrument, display_name, load_midi, raw_name, write_midi
from . import naming
from . import phrase_curves as pc

# ---------------------------------------------------------------------------
# Réglages : SOURCE UNIQUE des valeurs par défaut et des bornes
# ---------------------------------------------------------------------------


def _s(key, default, lo, hi, step, label, description):
    return {"key": key, "default": default, "min": lo, "max": hi, "step": step,
            "label": label, "description": description}


SETTINGS_SPEC: List[Dict[str, Any]] = [
    _s("legato_gap_threshold_ms", 80, 20, 200, 5, "Écart legato maximal (ms, à 120 BPM)",
       "Deux notes seules successives qui se chevauchent, ou séparées par un silence inférieur ou égal "
       "à cette valeur, sont classées legato (jamais un accord)."),
    _s("legato_max_overlap_ratio", 0.5, 0.1, 1.0, 0.05, "Chevauchement legato maximal (ratio)",
       "Un chevauchement plus long que cette fraction de la plus courte des deux notes, une note qui "
       "en contient une autre, ou une autre voix qui sonne en même temps ne sont pas une liaison : "
       "c'est de la polyphonie, pas du legato."),
    _s("legato_orphan_gap_factor", 2.0, 1.0, 4.0, 0.25, "Tolérance des notes orphelines (× écart legato)",
       "Une note isolée entre deux notes legato, ou qui prolonge une ligne legato, est rattachée au "
       "legato si ses silences ne dépassent pas ce multiple de l'écart legato maximal."),
    _s("legato_min_duration_qn", 0, 0, 4, 0.25, "Durée minimale legato (noires)",
       "En cas de simple contact sans chevauchement, la note doit durer au moins cette valeur en noires "
       "pour être classée legato ; 0 désactive cette garde."),
    _s("staccato_threshold_ms", 400, 100, 600, 10, "Seuil court / long (ms, à 120 BPM)",
       "Un groupe dont la note la plus longue dure moins que ce seuil est court (staccato et dérivés) ; "
       "à partir de ce seuil il est long."),
    _s("staccatissimo_threshold_ms", 200, 50, 300, 10, "Seuil staccatissimo (ms, à 120 BPM)",
       "Un groupe dont la note la plus longue dure moins que ce seuil est classé staccatissimo plutôt "
       "que staccato."),
    _s("tremolo_min_repeats", 3, 2, 8, 1, "Répétitions minimales tremolo",
       "Nombre de groupes précédents consécutifs partageant une hauteur avec le groupe courant à partir "
       "duquel une note brève est classée tremolo."),
    _s("tremolo_max_duration_qn", 0.25, 0.0, 1.0, 0.0625, "Durée maximale tremolo (noires)",
       "Note répétée candidate au tremolo si sa durée vaut au plus cette valeur en noires "
       "(0,25 = double croche au maximum), quel que soit le tempo."),
    _s("pizzicato_min_interval_semitones", 7, 3, 24, 1, "Saut minimal pizzicato (demi-tons)",
       "Une note brève arrivant après un saut d'au moins cet intervalle depuis le groupe précédent est "
       "classée pizzicato."),
    _s("pizzicato_max_duration_ms", 300, 100, 500, 10, "Durée maximale pizzicato (ms, à 120 BPM)",
       "Au-delà de cette durée, une note ne peut pas être classée pizzicato."),
    _s("marcato_min_velocity", 88, 60, 127, 1, "Vélocité minimale marcato",
       "Vélocité moyenne du groupe requise pour un marcato (en plus d'une note isolée suivie d'un silence)."),
    _s("marcato_min_gap_after_ms", 300, 100, 1000, 10, "Silence après marcato (ms, à 120 BPM)",
       "Silence minimal après le groupe pour qu'il puisse être classé marcato."),
    _s("spiccato_max_duration_ms", 250, 50, 400, 10, "Durée maximale spiccato (ms, à 120 BPM)",
       "Un groupe isolé plus court que cette durée (et que le seuil court/long), assez fort, est candidat "
       "spiccato."),
    _s("spiccato_min_velocity", 70, 30, 110, 1, "Vélocité minimale spiccato",
       "Vélocité moyenne minimale du groupe pour un spiccato."),
    _s("spiccato_max_duration_qn", 0.25, 0.0625, 1.0, 0.0625, "Durée maximale spiccato (noires)",
       "Dans une suite régulière et rapide, une note au plus aussi longue que cette valeur en noires "
       "(0,25 = double croche au maximum) est candidate spiccato si elle reste détachée."),
    _s("spiccato_min_duration_qn", 0.0625, 0.0, 1.0, 0.03125, "Durée minimale spiccato (noires)",
       "Plus court que cette valeur en noires, une note de suite reste staccatissimo (les notes les "
       "plus courtes ne sont pas des sauts d'archet)."),
    _s("spiccato_max_ioi_qn", 0.75, 0.25, 4.0, 0.125, "Suite rapide spiccato (noires)",
       "Écart maximal entre attaques de la suite pour que ses notes soient candidates spiccato."),
    _s("spiccato_min_ratio_qn", 0.2, 0.05, 0.9, 0.05, "Saut détaché spiccato minimal",
       "Rapport minimal durée/écart entre attaques : en dessous, la note est trop espacée (staccato)."),
    _s("spiccato_max_ratio_qn", 0.6, 0.1, 0.95, 0.05, "Saut détaché spiccato maximal",
       "Rapport maximal durée/écart entre attaques : au-dessus, la note chevauche ou colle à la voisine."),
    _s("isolated_threshold_s", 0.5, 0.1, 2.0, 0.05, "Seuil d'isolement (s, à 120 BPM)",
       "Un groupe est « isolé » si le silence avant ET après dépasse cette durée ; condition de marcato "
       "et de spiccato."),
    _s("confidence_threshold", 0.6, 0.3, 0.95, 0.05, "Seuil de confiance du rapport",
       "Les notes classées avec une confiance inférieure sont signalées « à vérifier » dans le rapport ; "
       "aucun effet sur le dispatch."),
    _s("polyphony_review_max", 2, 1, 8, 1, "Polyphonie maximale (solistes)",
       "Sur un bois, un cuivre ou une voix soliste, un accord de plus de notes que cette valeur est "
       "signalé « à vérifier » ; aucun effet sur le dispatch."),
    _s("phrase_gap_qn", 1.0, 0.25, 4.0, 0.25, "Silence de fin de phrase (noires)",
       "Avec les courbes de phrase, un silence plus long que cette valeur termine une phrase ; une seule "
       "articulation est tirée par phrase pour les notes sans signal fiable."),
]
_TREMOLO_FALLBACK_MS = 150  # repli sans carte de tempo (jamais atteint via l'API)
SETTINGS_BY_KEY = {s["key"]: s for s in SETTINGS_SPEC}
DEFAULTS: Dict[str, Any] = {s["key"]: s["default"] for s in SETTINGS_SPEC}
THRESHOLD_KEYS = list(DEFAULTS)


def clamp_setting(key: str, value: Any) -> Any:
    """Valeur bornée au domaine du réglage (ValueError si clé ou valeur invalide)."""
    spec = SETTINGS_BY_KEY.get(key)
    if spec is None:
        raise ValueError(f"Réglage inconnu : « {key} ».")
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Valeur invalide pour « {key} » : {value!r}.") from None
    if v != v:
        raise ValueError(f"Valeur invalide pour « {key} » : {value!r}.")
    v = max(spec["min"], min(spec["max"], v))
    return int(round(v)) if isinstance(spec["step"], int) else v


def resolve_settings(instrument_cfg: Optional[dict] = None, reglages: Optional[dict] = None
                     ) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Seuils effectifs : instrument > réglages globaux saisis > défauts.

    Seules les clés explicitement présentes (non nulles) écrasent le niveau
    inférieur. Retourne (valeurs, provenance par clé).
    """
    values = dict(DEFAULTS)
    source = {k: "defaut" for k in DEFAULTS}
    for level, cfg in (("reglages", reglages or {}), ("instrument", instrument_cfg or {})):
        for key in THRESHOLD_KEYS:
            if cfg.get(key) is None:
                continue
            try:
                values[key] = clamp_setting(key, cfg[key])
                source[key] = level
            except ValueError:
                continue
    # cohérence : « staccatissimo » est plus court que « staccato » (jamais l'inverse)
    if values["staccatissimo_threshold_ms"] > values["staccato_threshold_ms"]:
        values["staccatissimo_threshold_ms"] = values["staccato_threshold_ms"]
    return values, source


# ---------------------------------------------------------------------------
# Vocabulaire articulations : courtes (detachées) vs tenues
# Utilises par resolve_articulation() et _pick_available_fallback()
# ---------------------------------------------------------------------------

_SHORT_ARTICULATIONS = {"staccato", "staccatissimo", "spiccato", "pizzicato"}
_LONG_ONLY_ARTICULATIONS = {"long"}

# priorités de substitution quand une articulation est absente du catalogue
_SHORT_FALLBACK_PRIORITY = ["staccato", "staccatissimo", "spiccato",
                            "pizzicato", "marcato", "tremolo"]
_LONG_FALLBACK_PRIORITY = ["long", "legato", "tremolo", "marcato"]

# ---------------------------------------------------------------------------
# Roles musicaux et profils d'articulation
# ---------------------------------------------------------------------------

class Role(Enum):
    AUTO = "auto"
    MELODY = "melody"
    ACCOMPANIMENT = "accompaniment"
    BASS = "bass"
    FX = "fx"
    PAD = "pad"
    AMBIGUOUS = "ambiguous"


# ---------------------------------------------------------------------------
# Ambitus typiques par famille d'instrument (MIDI note numbers)
# Utilises pour normaliser le pitch_percentile par rapport a la tessiture
# reelle de l'instrument, pas a l'echelle MIDI absolue.
# ---------------------------------------------------------------------------

INSTRUMENT_FAMILY_RANGES = {
    # Cordes
    "Violin":       (55, 100),   # G3 - Ab7
    "Viola":        (48, 91),    # C3 - Bb6
    "Cello":        (36, 76),    # C2 - E5
    "Contrabass":   (28, 60),    # E1 - C4
    "Strings":      (36, 96),    # C2 - C7 (section, large)
    "Guitar":       (40, 88),    # E2 - E6
    "Bass":         (28, 60),    # E1 - C4
    # Cuivres
    "Trumpet":      (55, 88),    # G3 - E6
    "Trombone":     (40, 72),    # E2 - C5
    "Tuba":         (28, 55),    # E1 - G3
    "French Horn":  (34, 77),    # A#1 - F5
    "Muted Trumpet": (55, 88),
    "Brass Section": (34, 88),
    # Anches
    "Soprano Sax":  (55, 88),    # G3 - E6
    "Alto Sax":     (48, 81),    # C3 - A5
    "Tenor Sax":    (40, 73),    # E2 - D5
    "Baritone Sax": (34, 67),    # A#1 - F4
    "Oboe":         (58, 91),    # Bb3 - Bb6
    "English Horn": (52, 84),    # E3 - C6
    "Bassoon":      (34, 75),    # A#1 - D#5
    "Clarinet":     (50, 91),    # D3 - Bb6
    # Pipes
    "Piccolo":      (74, 108),   # D5 - C8
    "Flute":        (60, 96),    # C4 - C7
    "Recorder":     (60, 96),
    # Voix
    "Choir":        (40, 84),    # E2 - C6
}


# ---------------------------------------------------------------------------
# Rôles autorisés par instrument — filtre a priori
# Élimine les classifications structurellement impossibles avant le scoring.
# Basé sur la physique/fonction de l'instrument dans orchestre/big band.
# ---------------------------------------------------------------------------

INSTRUMENT_ALLOWED_ROLES = {
    # --- Orchestre ---
    "violin_1":       {"melody", "accompaniment"},
    "violin_2":       {"melody", "accompaniment", "pad"},
    "viola":          {"accompaniment", "melody", "pad"},
    "cello":          {"melody", "accompaniment", "bass", "pad"},
    "double_bass":    {"bass", "accompaniment", "fx"},
    "harp":           {"accompaniment", "pad", "fx"},
    "flute":          {"melody", "fx"},
    "oboe":           {"melody", "accompaniment"},
    "english_horn":   {"melody", "accompaniment", "pad"},
    "clarinet":       {"melody", "accompaniment", "fx"},
    "bass_clarinet":  {"bass", "accompaniment", "melody"},
    "bassoon":        {"bass", "accompaniment", "melody"},
    "contrabassoon":  {"bass", "pad"},
    "horn":           {"melody", "pad", "accompaniment", "bass"},
    "trumpet":        {"melody", "accompaniment", "fx"},   # section : souvent en harmonie
    "trombone":       {"melody", "accompaniment", "bass"},
    "bass_trombone":  {"bass"},
    "tuba":           {"bass", "pad"},
    "percussion":     {"fx"},
    "timpani":        {"fx"},
    # --- Big band ---
    "alto_sax":       {"melody", "accompaniment"},
    "tenor_sax":      {"melody", "accompaniment"},
    "bari_sax":       {"accompaniment", "bass", "melody"},
    "lead_trumpet":   {"melody", "accompaniment", "fx"},
    "trombone_section": {"melody", "accompaniment", "bass"},
    "bass_trombone_bb": {"bass", "accompaniment"},
    "piano_comping":  {"accompaniment", "pad", "fx"},
    "guitar":         {"accompaniment", "melody", "fx"},
    "upright_bass":   {"bass"},
    "drums":          {"fx"},
    # --- Périphériques ---
    "strings_pad":    {"pad"},
    "choir_pad":      {"pad"},
    "synth_lead":     {"melody", "fx"},
    "synth_pad":      {"pad"},
}


# ---------------------------------------------------------------------------
# Résolution du nom d'instrument Logic Pro / MIDI → instrument_id canonique
# ---------------------------------------------------------------------------

_NAME_TO_ID = [
    # --- saxes (chercher AVANT alto/viola pour éviter les faux positifs) ---
    (r"\bbari.?sax",          "bari_sax"),
    (r"\bbaritone.?sax",      "bari_sax"),
    (r"\bbaryton.?sax",       "bari_sax"),  # français
    (r"\balto.?sax",          "alto_sax"),
    (r"\btenor.?sax",         "tenor_sax"),
    (r"\bsaxophone",          "alto_sax"),  # défaut
    (r"\bsax\b",              "alto_sax"),
    # --- cordes (anglais, français, chiffres arabes ou romains, pluriels) ---
    (r"\bviol(?:in|on)s?\W*(?:2|ii)\b|\b(?:2nd|second|seconds?)\W+viol(?:in|on)s?\b", "violin_2"),
    (r"\bviol(?:in|on)s?\W*(?:1|i)\b|\b(?:1st|first|premiers?)\W+viol(?:in|on)s?\b", "violin_1"),
    (r"\bviol(?:in|on)s?\b",  "violin_1"),     # défaut si pas de numéro
    (r"\bviolas?\b|\baltos?\b|\bbratschen?\b", "viola"),
    (r"\bvioloncell",         "cello"),
    (r"\bcell(?:o|os|i)\b",   "cello"),
    (r"\bcontrabass|\bcontrebasses?\b|\bkontrabass", "double_bass"),
    (r"\bdouble.?bass",       "double_bass"),
    (r"\bupright.?bass",      "upright_bass"),
    (r"\bbass\b",             "upright_bass"),  # défaut big band
    (r"\bharp\b",             "harp"),
    # --- bois ---
    (r"\bpiccolos?\b",        "flute"),
    (r"\bflutes?\b|\bflûtes?\b", "flute"),
    (r"\benglish.?horn|\bcor\W+anglais", "english_horn"),
    (r"\boboes?\b|\bhautbois\b", "oboe"),
    (r"\bbass.?clarinet|\bclarinette\W+basse", "bass_clarinet"),
    (r"\bclarinet",           "clarinet"),
    (r"\bcontrabassoon|\bcontrebasson", "contrabassoon"),
    (r"\bbassoons?\b|\bbassons?\b", "bassoon"),
    # --- cuivres ---
    (r"\bfrench.?horn",       "horn"),
    (r"\bhorns?\b|\bcors\b|\bcor\b(?!\W+anglais)", "horn"),
    (r"\btrumpets?\b|\btrompettes?\b", "trumpet"),
    (r"\bbass.?trombone",     "bass_trombone"),
    (r"\btrombones?\b",       "trombone"),
    (r"\btuba\b",             "tuba"),
    # --- percussions / autres ---
    (r"\bpiano\b",            "piano_comping"),
    (r"\bguitar\b",           "guitar"),
    (r"\btimpani\b",          "timpani"),
    (r"\bdrum",               "drums"),
    (r"\bcongas?\b",          "percussion"),
    (r"\bclaves?\b",          "percussion"),
    (r"\btimbales?\b",        "percussion"),
    (r"\bguiro\b",            "percussion"),
    (r"\bg[uü]iro\b",         "percussion"),  # français/espagnol
    (r"\bpercussion",         "percussion"),
    # --- synth / pads ---
    (r"\bsynth.?lead",        "synth_lead"),
    (r"\bsynth.?pad",         "synth_pad"),
    (r"\bpad\b",              "synth_pad"),
    (r"\bstrings?\b",         "strings_pad"),
    (r"\bchoir\b",            "choir_pad"),
]


def _resolve_instrument_id(program, inst_name=""):
    """Resout l'identifiant canonique d'un instrument a partir du nom Logic Pro / MIDI.

    Retourne un instrument_id (cle dans INSTRUMENT_ALLOWED_ROLES) ou None.
    """
    name_lower = (inst_name or "").lower()
    if not name_lower:
        return None
    for pattern, iid in _NAME_TO_ID:
        if re.search(pattern, name_lower):
            return iid
    return None


def _resolve_instrument_family(program, inst_name=""):
    """Resout la famille d'instrument a partir du programme MIDI et du nom.

    Retourne (family_name, (range_min, range_max)) ou (None, None) si inconnu.
    """
    name = inst_name or ""
    # chercher d'abord par nom exact dans les ranges
    for key, rng in INSTRUMENT_FAMILY_RANGES.items():
        if key.lower() in name.lower():
            return key, rng
    # fallback sur le programme General MIDI
    PROGRAM_FAMILY = {
        range(40, 44): ("Violin/Viola/Cello/Contrabass", INSTRUMENT_FAMILY_RANGES["Cello"]),
        range(44, 52): ("Strings", INSTRUMENT_FAMILY_RANGES["Strings"]),
        range(56, 61): ("Brass", INSTRUMENT_FAMILY_RANGES["Trumpet"]),
        range(64, 72): ("Woodwind", INSTRUMENT_FAMILY_RANGES["Clarinet"]),
        range(72, 80): ("Woodwind", INSTRUMENT_FAMILY_RANGES["Flute"]),
        range(24, 32): ("Guitar", INSTRUMENT_FAMILY_RANGES["Guitar"]),
        range(32, 40): ("Bass", INSTRUMENT_FAMILY_RANGES["Bass"]),
    }
    for rng, (fam, r) in PROGRAM_FAMILY.items():
        if program in rng:
            return fam, r
    return None, None


@dataclass
class RoleProfile:
    """Profil d'un role musical : articulations priorites + heuristiques de detection."""
    articulations: list = field(default_factory=list)  # ordre = priorite
    # heuristiques pour le mode auto (legacy, garde pour compatibilite)
    detect_max_polyphony: int = None
    detect_min_polyphony: int = None
    detect_note_length: str = None
    detect_pitch_range: str = None
    # poids par articulation pour le fallback de resolve_articulation()
    # (utilise quand le candidat du scoring n'est pas dans le vocabulaire du role)
    bias: dict = field(default_factory=dict)
    # cibles gaussiennes pour le scoring par fenetre glissante
    targets: 'RoleTarget' = None


@dataclass
class RoleTarget:
    """Cibles gaussiennes pour la classification par role (features normalisees 0-1).

    Chaque feature est un tuple (mean, std). L'ecart-type std est une information
    utile : un std eleve signale une grande variabilite acceptee pour ce role
    (ex. gate_ratio pour bass qui peut etre staccato OU tenue en pedale).
    """
    pitch_percentile: tuple = (0.5, 0.2)   # (mean, std) position relative a la tessiture familiale
    polyphony: tuple = (1.0, 0.3)          # notes simultanees moyennes
    note_density: tuple = (2.0, 1.0)       # attaques par seconde
    gate_ratio: tuple = (0.5, 0.2)         # duree note / intervalle jusqu'a la suivante
    overlap_ratio: tuple = (0.1, 0.1)      # chevauchement moyen
    pitch_repetition_rate: tuple = (0.2, 0.15)  # taux de notes sur meme hauteur
    interval_variance: tuple = (0.3, 0.2)  # variance des intervals melodiques (normalisee)
    onset_regularity: tuple = (0.5, 0.25)  # regularite rythmique
    weights: dict = field(default_factory=lambda: {
        "pitch_percentile": 1.2,
        "polyphony": 1.0,
        "note_density": 0.9,
        "gate_ratio": 1.3,
        "overlap_ratio": 1.1,
        "pitch_repetition_rate": 0.7,
        "interval_variance": 0.8,
        "onset_regularity": 0.6,
    })


@dataclass
class WindowFeatures:
    """Features extraites d'une fenetre de notes."""
    pitch_mean: float = 0.0
    pitch_percentile: float = 0.5
    pitch_range: float = 0.0
    polyphony: float = 1.0
    note_density: float = 0.0
    avg_duration: float = 0.0
    gate_ratio: float = 0.0
    overlap_ratio: float = 0.0
    interval_variance: float = 0.0
    pitch_repetition_rate: float = 0.0
    onset_regularity: float = 0.0


ROLE_PROFILES = {
    Role.AUTO: RoleProfile(
        articulations=["legato", "staccato", "long", "marcato",
                        "pizzicato", "spiccato", "staccatissimo", "tremolo"],
        bias={},
        targets=None,
    ),
    Role.AMBIGUOUS: RoleProfile(
        articulations=["legato", "staccato", "long"],
        bias={},
        targets=None,
    ),
    Role.MELODY: RoleProfile(
        articulations=["legato", "staccato", "long", "marcato"],
        detect_max_polyphony=1,
        detect_note_length="variable",
        detect_pitch_range="high",
        bias={
            "legato": 0.40, "marcato": 0.20, "long": 0.20,
            "staccato": 0.10, "spiccato": 0.05, "tremolo": 0.05,
        },
        targets=RoleTarget(
            pitch_percentile=(0.65, 0.15),   # registre relatif eleve dans la famille
            polyphony=(1.0, 0.2),             # quasi-monophonique
            note_density=(2.0, 1.0),          # moderee
            gate_ratio=(0.55, 0.2),           # notes variables
            overlap_ratio=(0.15, 0.12),       # legato modere
            pitch_repetition_rate=(0.15, 0.1),# peu de repetitions
            interval_variance=(0.4, 0.2),     # mouvement melodique marque
            onset_regularity=(0.45, 0.2),     # rythme libre (rubato possible)
        ),
    ),
    Role.ACCOMPANIMENT: RoleProfile(
        # legato et trémolo : courants en accompagnement (cordes, pupitres), et signaux fiables
        # (chevauchement des notes, notes répétées) — sans eux, le legato détecté devenait staccato
        articulations=["legato", "staccato", "long", "marcato", "pizzicato", "spiccato", "staccatissimo", "tremolo"],
        detect_min_polyphony=2,
        detect_note_length="short",
        bias={
            "staccato": 0.30, "spiccato": 0.25, "legato": 0.15,
            "long": 0.15, "marcato": 0.05, "tremolo": 0.05,
        },
        targets=RoleTarget(
            pitch_percentile=(0.5, 0.2),      # registre médian
            polyphony=(2.0, 0.6),             # polyphonique (arpèges, accords)
            note_density=(3.5, 1.5),          # elevee
            gate_ratio=(0.3, 0.15),           # notes detachées
            overlap_ratio=(0.05, 0.08),       # peu de chevauchement
            pitch_repetition_rate=(0.25, 0.15),# repetitions moderees
            interval_variance=(0.25, 0.15),   # figures repetitives
            onset_regularity=(0.6, 0.2),      # grille stricte
        ),
    ),
    Role.BASS: RoleProfile(
        articulations=["legato", "staccato", "long", "marcato", "pizzicato"],
        detect_max_polyphony=1,
        detect_pitch_range="low",
        bias={
            "staccato": 0.35, "spiccato": 0.20, "marcato": 0.15,
            "legato": 0.20, "long": 0.05, "pizzicato": 0.05,
        },
        targets=RoleTarget(
            pitch_percentile=(0.2, 0.15),     # registre grave relatif
            polyphony=(1.0, 0.25),            # monophonique
            note_density=(1.5, 1.0),          # faible-moderée
            gate_ratio=(0.5, 0.25),           # std large : staccato OU pedale tenue
            overlap_ratio=(0.08, 0.1),        # legato possible mais pas dominant
            pitch_repetition_rate=(0.2, 0.15),# ostinato possible
            interval_variance=(0.2, 0.15),    # mouvement modere
            onset_regularity=(0.6, 0.2),      # regulier (fondation)
        ),
    ),
    Role.FX: RoleProfile(
        articulations=["staccato", "long", "marcato", "pizzicato", "tremolo", "spiccato", "staccatissimo"],
        detect_note_length="variable",
        bias={
            "tremolo": 0.30, "pizzicato": 0.20, "staccato": 0.20,
            "marcato": 0.15, "legato": 0.05, "long": 0.05,
        },
        targets=RoleTarget(
            pitch_percentile=(0.5, 0.25),     # variable
            polyphony=(1.0, 0.3),             # monophonique
            note_density=(1.0, 0.8),          # faible-intermittent
            gate_ratio=(0.3, 0.2),            # courtes
            overlap_ratio=(0.05, 0.08),       # peu de chevauchement
            pitch_repetition_rate=(0.45, 0.2),# forte repetition (ostinato/tremolo)
            interval_variance=(0.15, 0.1),    # peu de mouvement
            onset_regularity=(0.3, 0.2),      # irregulier
        ),
    ),
    Role.PAD: RoleProfile(
        articulations=["legato", "long", "tremolo"],
        detect_note_length="long",
        bias={
            "long": 0.50, "legato": 0.35, "staccato": 0.05,
            "tremolo": 0.05, "spiccato": 0.05,
        },
        targets=RoleTarget(
            pitch_percentile=(0.5, 0.2),      # median
            polyphony=(1.5, 0.5),             # peut etre monophonique ou legèrement polyphonique
            note_density=(0.4, 0.3),          # tres faible (tenues)
            gate_ratio=(0.85, 0.1),           # tres tenues
            overlap_ratio=(0.3, 0.15),        # chevauchement fort (legato)
            pitch_repetition_rate=(0.1, 0.1), # tres peu de repetitions
            interval_variance=(0.1, 0.1),     # statique
            onset_regularity=(0.3, 0.2),      # libre
        ),
    ),
}


# ---------------------------------------------------------------------------
# Définitions exposées à l'interface (GET /api/articulations/spec)
# ---------------------------------------------------------------------------

LABEL_DEFINITIONS: Dict[str, Dict[str, str]] = {
    "legato": {"nom": "Legato", "definition":
               "Note seule liée à la précédente ou à la suivante : chevauchement, ou silence ≤ écart legato "
               "(jamais sur un accord)."},
    "long": {"nom": "Long", "definition":
             "Groupe dont la note la plus longue atteint le seuil court/long, sans autre motif détecté."},
    "staccato": {"nom": "Staccato", "definition":
                 "Groupe dont la note la plus longue est plus courte que le seuil court/long."},
    "staccatissimo": {"nom": "Staccatissimo", "definition":
                      "Groupe dont la note la plus longue est plus courte que le seuil staccatissimo."},
    "marcato": {"nom": "Marcato", "definition":
                "Vélocité ≥ seuil marcato, groupe isolé (silences avant et après > seuil d'isolement) et "
                "silence après ≥ silence marcato."},
    "spiccato": {"nom": "Spiccato", "definition":
                 "Groupe bref (< durée max spiccato et < seuil court/long), isolé, de vélocité ≥ seuil spiccato."},
    "pizzicato": {"nom": "Pizzicato", "definition":
                  "Note brève (< durée max pizzicato) arrivant après un saut ≥ saut minimal pizzicato."},
    "tremolo": {"nom": "Tremolo", "definition":
                "Note brève (< durée max tremolo) répétant une hauteur des groupes précédents au moins "
                "« répétitions minimales » fois de suite."},
}

ROLE_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "auto": {"label": "Auto (analyse)", "description":
             "Rôle déduit des notes par fenêtres de 2 s (registre relatif à la tessiture, polyphonie, "
             "densité, tenue). Si toutes les pistes sont en auto, mélodie et basse sont attribuées à une "
             "seule piste à la fois."},
    "melody": {"label": "Mélodie", "description":
               "Ligne principale, quasi monophonique, dans le haut de la tessiture de l'instrument."},
    "bass": {"label": "Basse", "description":
             "Ligne grave monophonique, rythme régulier ; notes tenues ou détachées."},
    "accompaniment": {"label": "Accompagnement", "description":
                      "Accords, arpèges ou figures répétées, plutôt détachés et réguliers."},
    "pad": {"label": "Pad / nappe", "description":
            "Notes longues et liées, peu de mouvement, faible densité d'attaques."},
    "fx": {"label": "Effets", "description":
           "Interventions ponctuelles et répétitives (ostinato, tremolo, impacts), rythme irrégulier."},
}


def _profile_articulations(role: str) -> List[str]:
    try:
        return list(ROLE_PROFILES[Role(role)].articulations)
    except (ValueError, KeyError):
        return []


for _role_key, _role_def in ROLE_DEFINITIONS.items():
    _role_def["articulations"] = _profile_articulations(_role_key)


def _window_bounds(onsets: List[float], t: float, window_s: float) -> Tuple[int, int]:
    return bisect_left(onsets, t), bisect_left(onsets, t + window_s)


def _detect_role(inst, window_s: float = 2.0, hop_s: float = 0.5):
    """Rôle d'un instrument (mode auto) par fenêtres glissantes et vote lissé."""
    notes = sorted(inst.notes, key=lambda n: n.start)
    if not notes:
        return Role.AUTO
    name = display_name(inst.name)
    _family, family_range = _resolve_instrument_family(inst.program, name)
    instrument_id = _resolve_instrument_id(inst.program, name)
    allowed_roles = INSTRUMENT_ALLOWED_ROLES.get(instrument_id) if instrument_id else None
    if family_range:
        ref_min, ref_max = family_range
    else:
        ref_min, ref_max = min(n.pitch for n in notes), max(n.pitch for n in notes)

    onsets = [n.start for n in notes]
    window_roles = []
    t, end_time = notes[0].start, max(n.end for n in notes)
    while t < end_time:
        lo, hi = _window_bounds(onsets, t, window_s)
        if hi > lo:
            features = _extract_window_features(notes[lo:hi], t, t + window_s, ref_min, ref_max)
            role, _conf, _gap = _classify_role(features, allowed_roles=allowed_roles)
            window_roles.append(role)
        t += hop_s
    if not window_roles:
        return Role.AUTO
    counts = Counter(r for r in _smooth_role_sequence(window_roles, window_size=5) if r != Role.AMBIGUOUS)
    if not counts:
        return Role.AMBIGUOUS
    return counts.most_common(1)[0][0]


def _extract_window_features(notes, win_start, win_end, pitch_min_ref, pitch_max_ref):
    """Extrait les features d'une fenetre de notes.

    pitch_min_ref / pitch_max_ref : borne de reference pour le pitch_percentile.
    Si une famille d'instrument est connue, ce sont ses bornes typiques.
    Sinon, ce sont les bornes de la piste elle-meme.
    """
    if not notes:
        return WindowFeatures()

    durations = [n.end - n.start for n in notes]
    pitches = [n.pitch for n in notes]

    # pitch features — percentile RELATIF a la reference (famille ou piste)
    pitch_mean = sum(pitches) / len(pitches)
    ref_range = pitch_max_ref - pitch_min_ref
    pitch_percentile = (pitch_mean - pitch_min_ref) / ref_range if ref_range > 0 else 0.5
    pitch_percentile = max(0.0, min(1.0, pitch_percentile))  # borner 0-1

    pitch_range_local = (max(pitches) - min(pitches)) / ref_range if ref_range > 0 else 0

    # polyphonie : nombre moyen de notes simultanees
    sorted_notes = sorted(notes, key=lambda n: n.start)
    max_simul = 1
    total_simul = 0
    active = []
    for n in sorted_notes:
        active = [a for a in active if a.end > n.start]
        active.append(n)
        total_simul += len(active)
        max_simul = max(max_simul, len(active))
    polyphony = total_simul / len(sorted_notes) if sorted_notes else 1.0

    # note density : attaques par seconde
    win_duration = win_end - win_start
    note_density = len(notes) / win_duration if win_duration > 0 else 0

    # duree moyenne
    avg_duration = sum(durations) / len(durations)

    # gate ratio : duree note / intervalle jusqu'a la suivante
    gate_ratios = []
    for i in range(len(sorted_notes) - 1):
        gap = sorted_notes[i + 1].start - sorted_notes[i].end
        note_dur = sorted_notes[i].end - sorted_notes[i].start
        if gap > 0:
            gate_ratios.append(note_dur / (note_dur + gap))
    gate_ratio = sum(gate_ratios) / len(gate_ratios) if gate_ratios else 0.5

    # overlap ratio : chevauchement moyen entre notes
    overlaps = []
    for i in range(len(sorted_notes) - 1):
        overlap_start = max(sorted_notes[i].start, sorted_notes[i + 1].start)
        overlap_end = min(sorted_notes[i].end, sorted_notes[i + 1].end)
        if overlap_end > overlap_start:
            overlap_len = overlap_end - overlap_start
            note_dur = sorted_notes[i].end - sorted_notes[i].start
            overlaps.append(overlap_len / note_dur if note_dur > 0 else 0)
    overlap_ratio = sum(overlaps) / len(overlaps) if overlaps else 0

    # interval variance : mouvement melodique
    intervals = []
    for i in range(len(sorted_notes) - 1):
        intervals.append(abs(sorted_notes[i + 1].pitch - sorted_notes[i].pitch))
    if intervals:
        mean_int = sum(intervals) / len(intervals)
        interval_variance = sum((x - mean_int) ** 2 for x in intervals) / len(intervals)
    else:
        interval_variance = 0

    # pitch repetition rate : taux de notes sur meme hauteur
    pitch_counts = Counter(pitches)
    repeated = sum(1 for p in pitches if pitch_counts[p] > 1)
    pitch_repetition_rate = repeated / len(pitches) if pitches else 0

    # onset regularity : regularite rythmique
    onsets = [n.start for n in sorted_notes]
    if len(onsets) > 2:
        gaps = [onsets[i + 1] - onsets[i] for i in range(len(onsets) - 1)]
        mean_gap = sum(gaps) / len(gaps)
        onset_regularity = 1.0 / (1.0 + sum((g - mean_gap) ** 2 for g in gaps) / len(gaps)) if mean_gap > 0 else 0.5
    else:
        onset_regularity = 0.5

    return WindowFeatures(
        pitch_mean=pitch_mean,
        pitch_percentile=pitch_percentile,
        pitch_range=pitch_range_local,
        polyphony=polyphony,
        note_density=note_density,
        avg_duration=avg_duration,
        gate_ratio=gate_ratio,
        overlap_ratio=overlap_ratio,
        interval_variance=min(interval_variance / 25.0, 1.0),  # normaliser
        pitch_repetition_rate=pitch_repetition_rate,
        onset_regularity=onset_regularity,
    )


def _gaussian_match(value, target_mean, target_std):
    """Score de similarite gaussien (0-1)."""
    if target_std <= 0:
        return 1.0 if value == target_mean else 0.0
    z = (value - target_mean) / target_std
    return math.exp(-0.5 * z * z)


def _score_role(features, role_target):
    """Score de compatibilite entre features et un profil de role."""
    score = 0
    for feat_name, weight in role_target.weights.items():
        value = getattr(features, feat_name)
        mean, std = getattr(role_target, feat_name)
        score += _gaussian_match(value, mean, std) * weight
    total_weight = sum(role_target.weights.values())
    return score / total_weight if total_weight > 0 else 0


def _classify_role(features, allowed_roles=None, ambiguity_threshold=0.12):
    """Classe le role d'une fenetre de features.

    allowed_roles : set de Role autorises (filtre a priori). Si None, tous les
    roles sauf AUTO/AMBIGUOUS sont considers.

    Retourne (role, confidence, confidence_gap).
    Si le gap entre le meilleur et le 2e est < ambiguity_threshold,
    retourne Role.AMBIGUOUS.
    """
    best_role = Role.AUTO
    best_score = -1
    scores = {}

    for role, profile in ROLE_PROFILES.items():
        if role in (Role.AUTO, Role.AMBIGUOUS) or profile.targets is None:
            continue
        # filtre a priori : si des roles sont specifies, ignorer les autres
        if allowed_roles is not None and role.value not in allowed_roles:
            continue
        score = _score_role(features, profile.targets)
        scores[role] = score
        if score > best_score:
            best_score = score
            best_role = role

    # confidence : softmax normalise
    if scores:
        max_score = max(scores.values())
        exp_scores = {r: math.exp(s - max_score) for r, s in scores.items()}
        total = sum(exp_scores.values())
        confidence = exp_scores[best_role] / total if total > 0 else 0

        # confidence gap : difference avec le 2e meilleur
        sorted_scores = sorted(scores.items(), key=lambda x: -x[1])
        if len(sorted_scores) >= 2:
            second_score = sorted_scores[1][1]
            gap = best_score - second_score
        else:
            gap = best_score
    else:
        confidence = 0
        gap = 0

    # ambiguous si le gap est trop faible
    if gap < ambiguity_threshold and len(scores) >= 2:
        return Role.AMBIGUOUS, confidence, gap

    return best_role, confidence, gap


def _smooth_role_sequence(roles, window_size=5):
    """Filtre median pour lisser la sequence de roles."""
    if len(roles) <= window_size:
        return roles

    smoothed = []
    half = window_size // 2
    for i in range(len(roles)):
        start = max(0, i - half)
        end = min(len(roles), i + half + 1)
        neighborhood = roles[start:end]
        counts = Counter(neighborhood)
        smoothed.append(counts.most_common(1)[0][0])
    return smoothed


def _classify_role_scores(features, allowed_roles=None):
    """Retourne {Role: score} pour tous les roles valides.

    Contrairement a _classify_role() qui retourne le meilleur, celui-ci
    retourne tous les scores pour la resolution d'ensemble.
    """
    scores = {}
    for role, profile in ROLE_PROFILES.items():
        if role in (Role.AUTO, Role.AMBIGUOUS) or profile.targets is None:
            continue
        if allowed_roles is not None and role.value not in allowed_roles:
            continue
        scores[role] = _score_role(features, profile.targets)
    return scores



EXCLUSIVE_ROLES = {Role.MELODY, Role.BASS}


def resolve_roles_ensemble(instruments, window_s: float = 2.0, hop_s: float = 0.5, fixed=None):
    """Rôles de toutes les pistes résolus ensemble, fenêtre par fenêtre.

    Mélodie et basse sont exclusives (une seule piste par fenêtre) ; au moins
    une mélodie est imposée quand c'est possible. ``fixed`` = {position: Role}
    pour les pistes dont l'utilisateur a imposé le rôle : elles occupent ce
    rôle dans chaque fenêtre où elles jouent (une basse imposée empêche donc
    une autre piste d'être basse au même moment).
    Retourne ({position dans ``instruments``: [Role par fenêtre]}, (début, hop, fenêtre)).
    """
    data = {}
    global_start, global_end = float("inf"), float("-inf")
    for k, inst in enumerate(instruments):
        notes = sorted(inst.notes, key=lambda n: n.start)
        if not notes:
            continue
        name = display_name(inst.name)
        _family, family_range = _resolve_instrument_family(inst.program, name)
        instrument_id = _resolve_instrument_id(inst.program, name)
        ref = family_range or (min(n.pitch for n in notes), max(n.pitch for n in notes))
        data[k] = {
            "notes": notes,
            "onsets": [n.start for n in notes],
            "allowed": INSTRUMENT_ALLOWED_ROLES.get(instrument_id) if instrument_id else None,
            "ref": ref,
        }
        global_start = min(global_start, notes[0].start)
        global_end = max(global_end, max(n.end for n in notes))
    if not data:
        return {}, (0.0, hop_s, window_s)

    n_windows = max(1, int((global_end - global_start) / hop_s) + 1)
    roles_by_inst: Dict[int, list] = {k: [] for k in data}
    for w in range(n_windows):
        t = global_start + w * hop_s
        scores_by_inst = {}
        for k, d in data.items():
            lo, hi = _window_bounds(d["onsets"], t, window_s)
            if hi > lo:
                features = _extract_window_features(d["notes"][lo:hi], t, t + window_s, *d["ref"])
                scores_by_inst[k] = _classify_role_scores(features, d["allowed"])
        assignments: Dict[int, Role] = {}
        claimed = set()
        for k, role in (fixed or {}).items():
            if k in scores_by_inst:          # la piste imposée joue dans cette fenêtre
                assignments[k] = role
                if role in EXCLUSIVE_ROLES:
                    claimed.add(role)
        candidates = sorted(((k, role, s) for k, rs in scores_by_inst.items() for role, s in rs.items()
                             if k not in assignments), key=lambda x: -x[2])
        remaining = set(scores_by_inst) - set(assignments)
        for k, role, _score in candidates:
            if k not in remaining:
                continue
            if role in EXCLUSIVE_ROLES:
                if role in claimed:
                    continue
                claimed.add(role)
            assignments[k] = role
            remaining.discard(k)
        if Role.MELODY not in claimed and scores_by_inst:
            melody = sorted(((k, rs[Role.MELODY]) for k, rs in scores_by_inst.items()
                             if Role.MELODY in rs and k not in (fixed or {})), key=lambda x: -x[1])
            if melody and melody[0][1] > 0:
                assignments[melody[0][0]] = Role.MELODY
        for k in data:
            roles_by_inst[k].append(assignments.get(k, Role.AUTO))
    for k in roles_by_inst:
        roles_by_inst[k] = _smooth_role_sequence(roles_by_inst[k], window_size=5)
    return roles_by_inst, (global_start, hop_s, window_s)


def _get_role_profile(role, role_profiles=None):
    """RoleProfile d'un rôle, avec vocabulaire éventuellement redéfini par l'utilisateur.

    AMBIGUOUS est redirigé vers AUTO (vocabulaire complet).
    """
    if role == Role.AMBIGUOUS:
        role = Role.AUTO
    profile = ROLE_PROFILES.get(role, ROLE_PROFILES[Role.AUTO])
    if role_profiles and role_profiles.get(role.value) is not None and len(role_profiles[role.value]) > 0:
        profile = replace(profile, articulations=list(role_profiles[role.value]))
    return profile


# ---------------------------------------------------------------------------
# Groupement et contexte
# ---------------------------------------------------------------------------

def group_simultaneous(notes, tol_s: float = 0.005):
    """Regroupe les notes qui démarrent quasi au même instant (accords)."""
    groups, current = [], []
    for note in sorted(notes, key=lambda n: (n.start, n.pitch)):
        if current and note.start - current[0].start > tol_s:
            groups.append(current)
            current = []
        current.append(note)
    if current:
        groups.append(current)
    return groups


def _build_context(groups, cfg=None, pm=None):
    """Mesures par groupe : écarts, durées, vélocité, intervalle, répétitions, polyphonie."""
    cfg = cfg or {}
    n = len(groups)
    isolated_threshold = cfg.get("isolated_threshold_s", DEFAULTS["isolated_threshold_s"])

    gap_after = [float("inf")] * n
    gap_before = [float("inf")] * n
    for i in range(n - 1):
        gap = min(nt.start for nt in groups[i + 1]) - min(nt.end for nt in groups[i])
        gap_after[i] = gap
        gap_before[i + 1] = gap

    duration_mins, duration_maxs, duration_spreads, duration_qn = [], [], [], []
    for g in groups:
        durs = [nt.end - nt.start for nt in g]
        d_min, d_max = min(durs), max(durs)
        duration_mins.append(d_min)
        duration_maxs.append(d_max)
        duration_spreads.append(d_max / d_min if d_min > 0 else float("inf"))
        shortest = min(g, key=lambda nt: nt.end - nt.start)
        duration_qn.append(pc.span_qn(pm, shortest.start, shortest.end) if pm is not None else float("inf"))

    velocities = [sum(nt.velocity for nt in g) / len(g) for g in groups]
    intervals = [0] * n
    for i in range(1, n):
        intervals[i] = min(abs(a.pitch - b.pitch) for a in groups[i - 1] for b in groups[i])

    # écart entre attaques (IOI) en noires, à la position locale (tempo du passage)
    ioi_qn = [float("inf")] * n
    for i in range(n - 1):
        start, nxt = groups[i][0].start, groups[i + 1][0].start
        if nxt > start:
            ioi_qn[i] = pc.span_qn(pm, start, nxt)

    pitch_sets = [{nt.pitch for nt in g} for g in groups]
    repeat_counts = [0] * n
    for i in range(1, n):
        count = 0
        for j in range(i - 1, max(-1, i - 9), -1):
            if pitch_sets[i] & pitch_sets[j]:
                count += 1
            else:
                break
        repeat_counts[i] = count

    # voix étrangères qui sonnent encore quand le groupe j attaque (hors groupe j-1 : un
    # chevauchement de liaison est normal) ; sert à distinguer legato et polyphonie
    group_end = [max(nt.end for nt in g) for g in groups]
    group_start = [min(nt.start for nt in g) for g in groups]
    foreign_active = [False] * n
    active: List[int] = []
    for j in range(n):
        active = [k for k in active if group_end[k] > group_start[j] + EPS]
        foreign_active[j] = any(k != j - 1 for k in active)
        active.append(j)

    # Normalisation du tempo : les seuils en ms valent « à 120 BPM » (1 noire = 0,5 s). On
    # ramène écarts et durées à cette référence pour que le résultat ne dépende pas du tempo
    # (à 60 BPM une croche dure 500 ms, à 120 BPM 250 ms : même musique, même étiquette).
    gap_after_s = list(gap_after)   # secondes réelles (segmentation en phrases)
    if pm is not None and n:
        scale = []
        for g in groups:
            t0 = min(nt.start for nt in g)
            q = pc.span_qn(pm, t0, t0 + 1.0)
            scale.append(2.0 / q if q > 0 else 1.0)     # (s/noire) / 0,5
        # écart / durée convertis à la position locale
        gap_after = [gap_after[i] / scale[i] if gap_after[i] != float("inf") else gap_after[i] for i in range(n)]
        gap_before = [float("inf")] + [gap_after[i - 1] for i in range(1, n)]
        duration_mins = [d / scale[i] for i, d in enumerate(duration_mins)]
        duration_maxs = [d / scale[i] for i, d in enumerate(duration_maxs)]
        isolated_ref = isolated_threshold
    else:
        scale = [1.0] * n
        isolated_ref = isolated_threshold

    polyphony = [len(g) for g in groups]
    polyphony_pair = [max(polyphony[i], polyphony[i + 1]) for i in range(n - 1)] + ([polyphony[-1]] if n else [])
    return {
        "gap_after": gap_after,
        "gap_after_s": gap_after_s,
        "tempo_scale": scale,
        "gap_before": gap_before,
        "durations": duration_mins,
        "duration_mins": duration_mins,
        "duration_maxs": duration_maxs,
        "duration_spreads": duration_spreads,
        "duration_qn": duration_qn,
        "velocities": velocities,
        "intervals": intervals,
        "ioi_qn": ioi_qn,
        "repeat_counts": repeat_counts,
        "isolated": [gap_before[i] > isolated_ref and gap_after[i] > isolated_ref for i in range(n)],
        "polyphony": polyphony,
        "polyphony_pair": polyphony_pair,
        "foreign_active": foreign_active,
        "group_end": group_end,
        "group_start": group_start,
    }


# ---------------------------------------------------------------------------
# Classification (couche 1 : uniquement les données MIDI)
# ---------------------------------------------------------------------------

STRONG_PATTERNS = {"tremolo", "pizzicato", "marcato", "spiccato"}
EPS = 1e-6  # tolérance des comparaisons de durée (durées issues de conversions tick -> s)


def _score_group(ctx, i, cfg):
    """Meilleure articulation non-legato du groupe i et sa confiance (0-1).

    Le legato est décidé dans :func:`classify_groups` (liaison entre groupes).
    """
    c = {**DEFAULTS, **(cfg or {})}
    dur = ctx["durations"][i]
    dur_max = ctx["duration_maxs"][i]
    vel = ctx["velocities"][i]
    gap_aft = ctx["gap_after"][i]
    interval = ctx["intervals"][i]
    repeat = ctx["repeat_counts"][i]
    isolated = ctx["isolated"][i]
    staccato_s = c["staccato_threshold_ms"] / 1000.0 - EPS

    scores = {}
    if repeat >= c["tremolo_min_repeats"]:
        # durée en noires quand la carte de tempo est connue (indépendante du tempo),
        # millisecondes sinon (repli historique)
        dur_qn = ctx["duration_qn"][i]
        if dur_qn == float("inf"):  # pas de pm : heuristique en ms (repli)
            short_enough = dur < _TREMOLO_FALLBACK_MS / 1000.0 - EPS
        else:
            short_enough = dur_qn <= c["tremolo_max_duration_qn"] + EPS
        if short_enough:
            # au-dessus de staccatissimo (0.8) : dès le minimum de répétitions réglé
            scores["tremolo"] = min(0.95, 0.82 + (repeat - c["tremolo_min_repeats"]) * 0.03)
    if interval >= c["pizzicato_min_interval_semitones"] and dur < c["pizzicato_max_duration_ms"] / 1000.0 - EPS:
        scores["pizzicato"] = min(0.95, 0.75 + (interval - c["pizzicato_min_interval_semitones"]) * 0.02)
    if vel >= c["marcato_min_velocity"] and isolated and gap_aft > c["marcato_min_gap_after_ms"] / 1000.0:
        scores["marcato"] = min(0.85, 0.6 + (vel - c["marcato_min_velocity"]) * 0.005)
    if (dur_max < c["spiccato_max_duration_ms"] / 1000.0 - EPS and dur_max < staccato_s and isolated
            and vel >= c["spiccato_min_velocity"]):
        scores["spiccato"] = 0.78
    dur_qn = ctx["duration_qn"][i]
    if dur_qn != float("inf"):
        # spiccato « saut de l'archet » : note brève non liée, dans une suite régulière et
        # rapide (pas isolée), vélocité moyenne. Seuils exprimés en noires (tempo-local).
        # Les plus courtes restent staccatissimo (0.80 > 0.78) ; les notes plus espacées
        # (détachés larges) restent staccato.
        ioi_bef = ctx["ioi_qn"][i - 1] if i > 0 else float("inf")
        ioi = min(ioi_bef, ctx["ioi_qn"][i])
        ratio = dur_qn / ioi if ioi > 0 and ioi != float("inf") else 0.0
        if (not isolated and gap_aft > 0 and ctx["gap_before"][i] > 0 and ctx["polyphony"][i] == 1
                and dur_max < staccato_s and vel >= c["spiccato_min_velocity"]
                and dur_qn <= c["spiccato_max_duration_qn"] + EPS
                and ioi <= c["spiccato_max_ioi_qn"] + EPS
                and c["spiccato_min_ratio_qn"] <= ratio <= c["spiccato_max_ratio_qn"] + EPS):
            # 0.82 : la suite régulière et détachée l'emporte sur staccatissimo (0.80),
            # sauf pour les notes les plus courtes (<= spiccato_min_duration_qn : pas de score)
            if dur_qn > c["spiccato_min_duration_qn"] + EPS:
                scores["spiccato"] = 0.82
    if dur_max < c["staccatissimo_threshold_ms"] / 1000.0 - EPS:
        scores["staccatissimo"] = 0.8
    if dur_max < staccato_s:
        scores["staccato"] = 0.75
    if dur_max >= staccato_s:
        # poids de sélection historiques (marcato doit pouvoir l'emporter)
        scores["long"] = 0.65 if gap_aft > dur_max * 2 else 0.5
    if not scores:  # durée non numérique (NaN)
        return "long", 0.3

    label, conf = max(scores.items(), key=lambda kv: kv[1])
    if label == "long" and gap_aft >= 0:
        # note tenue sans chevauchement : classement sûr (pas de « à vérifier »)
        conf = 0.75 if gap_aft > dur_max * 2 else 0.7
    return label, conf


def _pair_linkable(ctx, i: int, c, gap_s: float, qn: float) -> bool:
    """Liaison legato entre les groupes i et i+1 (voir legato_links)."""
    n = len(ctx["gap_after"])
    if i < 0 or i >= n - 1 or ctx["polyphony_pair"][i] != 1:
        return False
    # intervals[i+1] = ecart de hauteur minimal (i -> i+1) : 0 = meme hauteur,
    # une re-attaque de la meme note ne peut pas etre liee
    if ctx["intervals"][i + 1] == 0:
        return False
    gap = ctx["gap_after"][i]
    if gap < 0:
        # polyphonie, pas legato : une autre voix sonne deja, la note i+1 est contenue dans
        # la note i, ou le chevauchement est trop long par rapport a la plus courte des deux
        if ctx["foreign_active"][i + 1]:
            return False
        if ctx["group_end"][i] > ctx["group_end"][i + 1] + EPS:
            return False
        shortest = min(ctx["duration_maxs"][i], ctx["duration_maxs"][i + 1])
        if shortest > 0 and -gap > c["legato_max_overlap_ratio"] * shortest + EPS:
            return False
        return True
    return gap <= gap_s and qn >= c["legato_min_duration_qn"]


def _pair_links(ctx, cfg) -> List[bool]:
    """link[i] : liaison legato entre les groupes i et i+1."""
    c = {**DEFAULTS, **(cfg or {})}
    gap_s = c["legato_gap_threshold_ms"] / 1000.0
    n = len(ctx["gap_after"])
    # la meme liaison (i, i+1) est evaluee avec la meme duree des deux cotes
    return [_pair_linkable(ctx, i, c, gap_s, ctx["duration_qn"][i]) for i in range(n)]


def legato_links(ctx, cfg) -> List[bool]:
    """Groupes liés (legato) : groupe ET voisin monophoniques, chevauchement bref ou contact,
    ET hauteur differente (une note repetee avec re-attaque n'est pas une liaison).
    Un chevauchement de voix (polyphonie) n'est pas une liaison."""
    link = _pair_links(ctx, cfg)
    n = len(link)
    return [ctx["polyphony"][i] == 1 and ((i < n - 1 and link[i]) or (i > 0 and link[i - 1]))
            for i in range(n)]


def _demote_lonely_legato(results, base, link, ctx):
    """Un legato est une liaison ENTRE deux notes : une note dont tous les partenaires de
    liaison ont recu une autre articulation (tremolo, spiccato, pizzicato…) n'est pas
    legato — elle serait seule sur la piste Legato. Elle reprend son label propre.
    Repete jusqu'a stabilite (retirer une note peut isoler sa voisine)."""
    out = list(results)
    n = len(out)
    changed = True
    while changed:
        changed = False
        for i in range(n):
            if out[i][0] != "legato":
                continue
            ok = ((i < n - 1 and link[i] and out[i + 1][0] == "legato")
                  or (i > 0 and link[i - 1] and out[i - 1][0] == "legato"))
            if not ok:
                out[i] = base[i]
                changed = True
    return out


def _near_pair(ctx, lo: int, gap_s: float) -> bool:
    """Groupes lo et lo+1 : voisins immediats, monophoniques, hauteur differente, sans voix
    etrangere ni inclusion, silence <= gap_s (liaison au sens large)."""
    hi = lo + 1
    if hi >= len(ctx["gap_after"]):
        return False
    if ctx["polyphony"][lo] != 1 or ctx["polyphony"][hi] != 1 or ctx["intervals"][hi] == 0:
        return False
    if ctx["foreign_active"][hi] or ctx["group_end"][lo] > ctx["group_end"][hi] + EPS:
        return False
    return ctx["gap_after"][lo] <= gap_s


def enforce_legato_partners(final, ctx, cfg, relabel):
    """Passe finale, apres le repli par role et les courbes : une note « legato » detectee
    doit avoir un partenaire de liaison lui aussi legato, sinon elle serait seule sur la
    piste Legato. Elle prend alors ``relabel(i)`` (label propre, sans legato).

    ``final`` : [(label, conf, source)] ; seules les notes de source « detected » sont
    touchees (un legato impose par le programme ou tire par phrase est volontaire).
    Retourne (nouvelle liste, nombre de notes corrigees).
    """
    c = {**DEFAULTS, **(cfg or {})}
    link = _pair_links(ctx, c)
    gap_s = c["legato_gap_threshold_ms"] / 1000.0 * max(1.0, c["legato_orphan_gap_factor"])
    out = list(final)
    n = len(out)
    fixed = 0

    def strict(i):  # i est legato ET relie par une vraie liaison a un voisin legato
        return out[i][0] == "legato" and (
            (i < n - 1 and link[i] and out[i + 1][0] == "legato")
            or (i > 0 and link[i - 1] and out[i - 1][0] == "legato"))

    def partner(i, j):  # j voisin de i
        lo = min(i, j)
        if out[j][0] != "legato":
            return False
        # liaison stricte, ou liaison au sens large (note rattachee) mais seulement vers une
        # note qui appartient reellement a une ligne liee : deux notes « larges » ne
        # se soutiennent pas entre elles
        return link[lo] or (_near_pair(ctx, lo, gap_s) and strict(j))

    changed = True
    while changed:
        changed = False
        for i in range(n):
            if out[i][0] != "legato" or out[i][2] != "detected":
                continue
            if (i > 0 and partner(i, i - 1)) or (i < n - 1 and partner(i, i + 1)):
                continue
            label, conf = relabel(i)
            out[i] = (label, conf, "detected")
            fixed += 1
            changed = True
    return out, fixed


def _absorb_orphans(results, ctx, cfg):
    """Rattache au legato les notes orphelines d'une ligne liee.

    - une note faible (long/staccato…) entre deux notes legato (X Y X), dont les silences
      restent sous ``legato_orphan_gap_factor`` x l'ecart legato, devient legato ;
    - une note « long » qui prolonge directement une ligne legato (un seul voisin) aussi.
    Jamais sur un accord, une note repetee ou une voix etrangere ; jamais sur un motif fort.
    """
    c = {**DEFAULTS, **(cfg or {})}
    factor = c["legato_orphan_gap_factor"]
    if factor <= 1.0:
        return results
    gap_s = c["legato_gap_threshold_ms"] / 1000.0 * factor
    n = len(results)
    out = list(results)

    def near(i: int, j: int) -> bool:
        return _near_pair(ctx, min(i, j), gap_s)

    weak = {"long", "staccato", "staccatissimo"}
    for _ in range(3):
        changed = False
        for i in range(n):
            if out[i][0] not in weak or ctx["polyphony"][i] != 1:
                continue
            prev_leg = i > 0 and out[i - 1][0] == "legato" and near(i - 1, i)
            next_leg = i < n - 1 and out[i + 1][0] == "legato" and near(i, i + 1)
            if (prev_leg and next_leg) or ((prev_leg or next_leg) and out[i][0] == "long"):
                out[i] = ("legato", 0.7)
                changed = True
        if not changed:
            break
    return out


def classify_groups(groups, ctx, cfg):
    """[(label, confiance)] par groupe.

    Priorité : motif fort (tremolo, pizzicato, marcato, spiccato ≥ 0.6) >
    legato (groupes monophoniques liés) > durée (staccato…/long).
    """
    connected = legato_links(ctx, cfg)
    link = _pair_links(ctx, cfg)
    results, base = [], []
    for i in range(len(groups)):
        label, conf = _score_group(ctx, i, cfg)
        base.append((label, conf))
        # un spiccato exige une note NON chevauchant son voisin : un contact simple
        # (suite régulière détachée, écart <= seuil legato) n'est pas une liaison de ce
        # point de vue, sinon les sauts d'archet rapides resteraient en legato
        if (label in STRONG_PATTERNS and conf >= 0.6 and
                not (label in ("spiccato", "pizzicato") and connected[i]
                     and (ctx["gap_after"][i] < 0 or (i > 0 and ctx["gap_before"][i] < 0)))):
            results.append((label, conf))
        elif connected[i]:
            results.append(("legato", 0.95))
        else:
            results.append((label, conf))
    results = _demote_lonely_legato(results, base, link, ctx)
    return _absorb_orphans(results, ctx, cfg)


# ---------------------------------------------------------------------------
# Calcul d'intensite
# ---------------------------------------------------------------------------

def _calc_intensity(notes):
    """Calcule l'intensite d'un ensemble de notes (0.0 - 1.0).

    Composite de :
    - Velocite moyenne (poids 0.4)
    - Densite de notes par seconde (poids 0.3)
    - Registre (poids 0.2) : plus aigu = plus intense
    - Variance de velocite (poids 0.1) : plus de contraste = plus intense

    Valeur utilisee uniquement pour le rapport, pas pour le scoring.
    """
    if not notes:
        return 0.5

    # 1. Velocite moyenne (0-127 -> 0-1)
    vels = [n.velocity for n in notes]
    vel_avg = sum(vels) / len(vels) / 127.0

    # 2. Densite : notes par seconde
    if len(notes) >= 2:
        duration = max(n.end for n in notes) - min(n.start for n in notes)
        density = len(notes) / max(duration, 0.001)
        density_norm = min(1.0, density / 10.0)
    else:
        density_norm = 0.3

    # 3. Registre : pitch moyen (21-108 -> 0-1)
    pitches = [n.pitch for n in notes]
    pitch_avg = sum(pitches) / len(pitches)
    register_norm = (pitch_avg - 21) / (108 - 21)

    # 4. Variance de velocite
    if len(vels) >= 2:
        mean = sum(vels) / len(vels)
        variance = sum((v - mean) ** 2 for v in vels) / len(vels)
        vel_var = min(1.0, (variance ** 0.5) / 30.0)
    else:
        vel_var = 0.0

    # score final (poids fixes, utilis uniquement pour le rapport)
    intensity = (
        vel_avg * 0.40 +
        density_norm * 0.30 +
        register_norm * 0.20 +
        vel_var * 0.10
    )
    return max(0.0, min(1.0, intensity))


def resolve_articulation(candidate, confidence, role_profile, dur_max=0.0, staccato_s=0.4, polyphony=1,
                         allow_legato=True):
    """Couche 2 : contraint le candidat feature-driven par le role.

    - si candidate est dans le vocabulaire coche du role -> garder
    - sinon -> fallback vers l'articulation du vocab au poids de bias le plus eleve
    - confidence preservee sauf si fallback (plancher a 0.5)
    - si dur_max >= staccato_s : exclure les articulations courtes du pool
      de fallback (une note tenue ne peut pas etre staccato)
    - un accord (polyphony > 1) ne retombe jamais sur legato : la liaison
      presuppose des notes simples ; voir legato_links()
    """
    vocab = set(role_profile.articulations)

    # aucune restriction definie pour ce role -> ne rien filtrer
    if not vocab or candidate in vocab:
        return candidate, confidence

    # candidat hors du vocabulaire coche pour ce role : fallback par bias
    bias = role_profile.bias or {}

    # si la note est reellement longue, exclure les articulations courtes
    is_long_note = dur_max >= staccato_s
    fallback_vocab = set(vocab)
    if is_long_note:
        fallback_vocab -= _SHORT_ARTICULATIONS
        if not fallback_vocab:
            fallback_vocab = {"long"}  # dernier recours si tout est exclude

    # accord (ou note sans partenaire de liaison) : pas de legato dans le pool de fallback
    # (sauf s'il n'y a que lui)
    if polyphony > 1 or not allow_legato:
        chord_pool = fallback_vocab - {"legato"}
        if chord_pool:
            fallback_vocab = chord_pool

    best_art, best_weight = None, -1
    for art in sorted(fallback_vocab):
        w = bias.get(art, 0.0)
        if w > best_weight:
            best_weight, best_art = w, art

    if best_art is None:
        best_art = sorted(fallback_vocab)[0]

    return best_art, max(confidence, 0.5)


def _fallback_order(avail, dur_max, staccato_s):
    """Pistes de sortie `avail`, de la meilleure substitution a la moins bonne pour une
    articulation absente du catalogue (une note courte ne doit jamais atterrir sur "long"
    faute de piste dediee, et inversement)."""
    avail = set(avail)
    if dur_max is not None and staccato_s is not None and dur_max < staccato_s:
        pool = avail - _LONG_ONLY_ARTICULATIONS or avail
        priority = _SHORT_FALLBACK_PRIORITY
    else:
        pool = avail - _SHORT_ARTICULATIONS or avail
        priority = _LONG_FALLBACK_PRIORITY
    order = [art for art in priority if art in pool]
    order += sorted(pool - set(order))
    order += sorted(avail - set(order))      # derniers recours : pistes écartées par la durée
    return order


def _pick_available_fallback(avail, dur_max, staccato_s, default="long"):
    """Meilleure substitution (premiere de _fallback_order), ou ``default`` sans piste."""
    order = _fallback_order(avail, dur_max, staccato_s)
    return order[0] if order else default


class _MonoTimeline:
    """Notes deja rangees sur une piste monophonique (Legato) : dit si un groupe de notes
    peut y etre ajoute sans creer de polyphonie (chevauchement de voix ou accord)."""

    def __init__(self, overlap_ratio: float):
        self.ratio = overlap_ratio
        self.starts: List[float] = []
        self.spans: List[Tuple[float, float]] = []

    def add(self, notes):
        for nt in notes:
            k = bisect.bisect_left(self.starts, nt.start)
            self.starts.insert(k, nt.start)
            self.spans.insert(k, (nt.start, nt.end))

    def accepts(self, group) -> bool:
        if len(group) > 1:                       # un accord n'est pas une ligne liee
            return False
        nt = group[0]
        k = bisect.bisect_left(self.starts, nt.start)
        dur = nt.end - nt.start
        if k > 0:                                # voisine precedente : chevauchement bref seulement
            s0, e0 = self.spans[k - 1]
            ov = e0 - nt.start
            if ov > self.ratio * min(dur, e0 - s0) + EPS or e0 > nt.end + EPS:
                return False
        if k < len(self.spans):                  # voisine suivante
            s1, e1 = self.spans[k]
            ov = nt.end - s1
            if ov > self.ratio * min(dur, e1 - s1) + EPS or nt.end > e1 + EPS:
                return False
        return True


# familles pour la compatibilite duree du label tire par phrase.
# "tremolo" volontairement absent des deux familles : peut etre tenu ou
# ponctuel, on ne tranche pas arbitrairement sa compatibilite duree.
_LONG_FAMILY = {"long", "marcato", "legato"}
_SHORT_FAMILY = {"staccato", "staccatissimo", "spiccato", "pizzicato"}


def _phrase_label_duration_incompatible(label, duration_max_s, staccato_s):
    """Un label de phrase issu du vote peut etre physiquement incompatible
    avec la duree reelle d'UN groupe particulier de cette phrase.
    Frontiere unique = staccato_s, identique a celle de resolve_articulation
    (is_long_note = dur_max >= staccato_s), pour ne pas dupliquer de seuil."""
    if label in _LONG_FAMILY and duration_max_s < staccato_s:
        return True
    if label in _SHORT_FAMILY and duration_max_s >= staccato_s:
        return True
    return False



# ---------------------------------------------------------------------------
# Traitement d'un instrument
# ---------------------------------------------------------------------------

MIN_VALID_NOTE_S = 0.005          # en dessous : artefact/keyswitch, laissé sur la piste source
DURATION_SPREAD_THRESHOLD = 3.0   # accord dont la note la plus longue dure > 3x la plus courte
VALID_ROLES = {r.value for r in Role}
PIZZICATO_GM_PROGRAM = 45         # GM : Pizzicato Strings
PIZZICATO_PROGRAM_CONF = 0.95     # confiance d'un label imposé par le programme MIDI


def _pizzicato_program_override(inst, shown: str, n_groups: int, force: bool = True):
    """Label forcé de la piste entière, ou None.

    Programme GM 45 (Pizzicato Strings) : toutes les notes sont pizzicato avec
    confiance élevée, avant les heuristiques. Garde-tous : une piste déjà nommée
    avec une articulation n'est pas forcée (elle suit son nom) ; aucune note -> pas
    d'effet ; ``force`` doit être False pour une piste qui n'est pas un fragment
    (fichier fusionné ayant hérité du programme du premier fragment).
    """
    if force and int(inst.program) == PIZZICATO_GM_PROGRAM and not naming.is_articulated(shown) and n_groups > 0:
        return "pizzicato", PIZZICATO_PROGRAM_CONF
    return None


def _pizzicato_program_fragment(inst, instruments) -> bool:
    """Programme 45 est significatif si une autre piste de même base existe avec
    un autre programme : la piste 45 est alors un fragment d'articulation
    (violine « pizz » séparé par l'export). Une piste 45 isolée (fusion ayant
    hérité du programme du premier fragment) ne doit pas tout devenir pizzicato.
    """
    if int(inst.program) != PIZZICATO_GM_PROGRAM:
        return False
    base = naming.normalize(naming.split_track_name(inst.name or "")[0])
    return any(o is not inst and int(o.program) != PIZZICATO_GM_PROGRAM
               and naming.normalize(naming.split_track_name(o.name or "")[0]) == base
               for o in instruments)


def _sample_phrase(phrase_indices, curve_lookup, classifications, rng, duration_maxs, allow_pizzicato=True):
    """UN label pour toute une phrase : vote pondéré (durée x confiance), puis
    tirage selon les courbes si le gagnant n'a pas de signal fiable."""
    weight = defaultdict(float)
    for idx in phrase_indices:
        label, conf = classifications[idx]
        weight[label] += duration_maxs[idx] * conf
    if not weight:
        return "long", "detected"
    best = max(weight, key=weight.get)
    if best not in pc.NO_SIGNAL_ARTS:
        return best, "detected"
    dyn = sum(curve_lookup[i]["dynamics_target"] for i in phrase_indices) / len(phrase_indices)
    det = sum(curve_lookup[i]["detachment_target"] for i in phrase_indices) / len(phrase_indices)
    if best in ("long", "marcato"):
        return pc.sample_long_group(dyn, rng), "weighted_random"
    return pc.sample_short_group(det, rng, allow_pizzicato=allow_pizzicato), "weighted_random"


_PLAYING_TECHNIQUES = {"tremolo", "pizzicato", "spiccato"}
_STRING_FAMILY_RE = re.compile(r"viol|cell|contrabass|double\s*bass|harp|guitar|string|banjo|mandol|ukulele", re.I)


def _technique_available(label, out_names, shown_name) -> bool:
    """Le label existe-t-il pour cet instrument ? Catalogue : sa liste ; sinon : famille des cordes."""
    if out_names:
        return label in out_names
    return bool(_STRING_FAMILY_RE.search(shown_name or ""))


def process_instrument(inst, cfg, out_names, *, role="auto", role_profiles=None, role_sequence=None,
                       window_params=None, pm=None, curve_fn=None, seed=42, passthrough_name=None,
                       force_pizzicato_program=True):
    """Classe et répartit les notes d'un instrument.

    ``cfg`` : seuils effectifs (voir :func:`resolve_settings`).
    ``out_names`` : {label: nom de piste de sortie (brut)} ; un label absent est
    redirigé vers l'articulation disponible la plus proche (courte/longue).
    ``curve_fn(inst, groups, phrases, role)`` : courbes de phrase (optionnel),
    calculées sur les MÊMES groupes que ceux classés.
    Les notes de moins de 5 ms restent sur la piste source (``passthrough_name``).

    Retourne (sorties {nom brut: [notes]}, rapport [une entrée par note], infos).
    """
    c = {**DEFAULTS, **(cfg or {})}
    keep_name = inst.name if passthrough_name is None else passthrough_name
    shown = display_name(inst.name)
    out_names = dict(out_names or {})
    role_profiles = role_profiles or {}

    valid, invalid = [], []
    for n in inst.notes:
        d = n.end - n.start
        (valid if d == d and d >= MIN_VALID_NOTE_S else invalid).append(n)

    result: "OrderedDict[str, list]" = OrderedDict()
    report: List[dict] = []
    intensity = _calc_intensity(valid or list(inst.notes))
    info = {"role": "auto", "intensity": round(intensity, 3), "notes_courtes_conservees": len(invalid),
            "phrases": 0}
    if invalid:
        result[keep_name] = list(invalid)

    if valid:
        use_windows = role_sequence is not None and window_params is not None
        if use_windows:
            role_name, profile = "ensemble", ROLE_PROFILES[Role.AUTO]
        else:
            role_enum = Role(role) if role in VALID_ROLES else Role.AUTO
            if role_enum == Role.AUTO:
                detected = _detect_role(_RefInstrument(inst, pm) if pm is not None else inst)
                role_enum = Role.AUTO if detected == Role.AMBIGUOUS else detected
            role_name = role_enum.value
            profile = _get_role_profile(role_enum, role_profiles)
        info["role"] = role_name

        groups = group_simultaneous(valid)
        ctx = _build_context(groups, c, pm)
        raw = classify_groups(groups, ctx, c)
        forced_pizz = _pizzicato_program_override(inst, shown, len(groups), force=force_pizzicato_program)
        if forced_pizz is not None:
            raw = [forced_pizz] * len(groups)
        staccato_s = c["staccato_threshold_ms"] / 1000.0

        # Articulations « de jeu » (tremolo, pizzicato, spiccato) : détectées seulement si
        # l'instrument les possède (catalogue chargé : celles de sa liste ; sinon : cordes).
        def _degrade(i, lab):
            """Technique de jeu absente de l'instrument -> articulation de durée équivalente."""
            if lab == "staccatissimo" and out_names and "staccatissimo" not in out_names:
                return "staccato"
            if lab not in _PLAYING_TECHNIQUES or _technique_available(lab, out_names, shown):
                return lab
            dm = ctx["duration_maxs"][i]
            if dm < c["staccatissimo_threshold_ms"] / 1000.0 - EPS:
                return "staccatissimo"
            return "staccato" if dm < staccato_s - EPS else "long"

        if forced_pizz is None:
            raw = [(_degrade(i, lab),) + tuple(rest) for i, (lab, *rest) in enumerate(raw)]

        classifications, group_roles, group_profiles = [], [], []
        for i, (group, (label, conf)) in enumerate(zip(groups, raw)):
            if use_windows:
                start, hop, _w = window_params
                t = (group[0].start + group[-1].end) / 2
                if pm is not None:
                    t = _ref_time(pm, t)
                w = max(0, min(int((t - start) / hop), len(role_sequence) - 1))
                grp_profile = _get_role_profile(role_sequence[w], role_profiles)
                group_roles.append(role_sequence[w].value)
            else:
                grp_profile = profile
                group_roles.append(role_name)
            group_profiles.append(grp_profile)
            dur_max = ctx["duration_maxs"][i]
            if forced_pizz is not None:
                # label imposé par le programme MIDI : pas de contrainte de vocab de rôle
                # (le repli catalogue habituel s'applique plus bas à la répartition)
                classifications.append(forced_pizz)
                continue
            classifications.append(resolve_articulation(label, conf, grp_profile, dur_max=dur_max,
                                                        staccato_s=staccato_s, polyphony=ctx["polyphony"][i]))

        final = [(label, conf, "programme" if forced_pizz is not None else "detected")
                 for label, conf in classifications]
        if curve_fn is not None:
            phrases = pc.segment_phrases_qn(groups, ctx["gap_after_s"], pm, c["phrase_gap_qn"])
            lookup = pc.build_curve_lookup(groups, curve_fn(inst, groups, phrases, role_name))
            rng = random.Random(seed)
            allow_pizz = "pizzicato" in out_names or not out_names
            for phrase in phrases:
                p_label, p_source = _sample_phrase(phrase, lookup, classifications, rng, ctx["duration_maxs"],
                                                   allow_pizzicato=allow_pizz)
                for i in phrase:
                    label, conf = classifications[i]
                    if (label in pc.NO_SIGNAL_ARTS and forced_pizz is None
                            and not (p_label == "legato" and ctx["polyphony"][i] > 1)
                            and not _phrase_label_duration_incompatible(
                                p_label, ctx["duration_maxs"][i], staccato_s)):
                        final[i] = (p_label, max(conf, 0.45), p_source)
            info["phrases"] = len(phrases)

        if forced_pizz is None:
            def _relabel(i):
                lab, cf = _score_group(ctx, i, c)   # meilleur label non-legato du groupe
                return resolve_articulation(lab, cf, group_profiles[i], dur_max=ctx["duration_maxs"][i],
                                            staccato_s=staccato_s, polyphony=ctx["polyphony"][i],
                                            allow_legato=False)
            final, fixed = enforce_legato_partners(final, ctx, c, _relabel)
            info["legato_orphelins_corriges"] = fixed

        if forced_pizz is None:
            final = [(_degrade(i, f[0]),) + tuple(f[1:]) for i, f in enumerate(final)]

        base_for_family = naming.split_track_name(shown)[0]
        monophonic = naming.is_monophonic_instrument(base_for_family, int(inst.program))

        # Piste de sortie de chaque groupe. Une articulation absente de la liste est rangee par
        # repli sur une piste voisine ; la piste Legato est une ligne liee monophonique : un repli
        # n'y entre que s'il ne cree ni chevauchement de voix ni accord (sinon piste suivante,
        # et en dernier recours la piste d'origine).
        legato_out = out_names.get("legato")
        mono = _MonoTimeline(c["legato_max_overlap_ratio"])
        outs: List[Optional[str]] = [None] * len(groups)
        fallbacks: List[int] = []
        for i, group in enumerate(groups):
            direct = out_names.get(final[i][0])
            if direct is not None:
                outs[i] = direct
                if direct == legato_out:
                    mono.add(group)
            elif out_names:
                fallbacks.append(i)
            else:
                outs[i] = keep_name
        for i in fallbacks:
            chosen = None
            for lab in _fallback_order(out_names.keys(), ctx["duration_maxs"][i], staccato_s):
                cand = out_names.get(lab)
                if cand is None:
                    continue
                if cand == legato_out and not mono.accepts(groups[i]):
                    continue
                chosen = cand
                break
            outs[i] = chosen if chosen is not None else keep_name
            if outs[i] == legato_out:
                mono.add(groups[i])

        for i, group in enumerate(groups):
            label, conf, source = final[i]
            needs_review, reason = False, None
            if conf < c["confidence_threshold"]:
                needs_review, reason = True, "confiance_sous_seuil"
            if ctx["duration_spreads"][i] > DURATION_SPREAD_THRESHOLD:
                needs_review, reason = True, "duree_incoherente_dans_accord"
            if monophonic and len(group) > c["polyphony_review_max"]:
                needs_review, reason = True, "polyphonie_anormale"

            out = outs[i]
            # articulation de la piste où la note atterrit réellement : avec une liste
            # d'articulations incomplète, elle diffère du label détecté (repli sur une piste voisine)
            routed = next((lab for lab in naming.LABELS if out_names.get(lab) == out),
                          "non_triee" if out_names and out == keep_name else label)
            result.setdefault(out, []).extend(group)
            out_shown = display_name(out)
            for note in group:
                report.append({
                    "instrument": shown,
                    "role": group_roles[i],
                    "pitch": note.pitch,
                    "start_s": round(note.start, 4),
                    "end_s": round(note.end, 4),
                    "velocity": note.velocity,
                    "articulation": label,
                    "articulation_sortie": routed,
                    "confidence": round(conf, 3),
                    "intensity": round(intensity, 3),
                    "needs_review": needs_review,
                    "review_reason": reason,
                    "output_track": out_shown,
                    "source": source,
                })

    keep_shown = display_name(keep_name)
    for n in invalid:
        report.append({
            "instrument": shown, "role": info["role"], "pitch": n.pitch,
            "start_s": round(n.start, 4), "end_s": round(n.end, 4), "velocity": n.velocity,
            "articulation": "duree_invalide", "confidence": 0.0, "intensity": round(intensity, 3),
            "needs_review": True, "review_reason": "note_trop_courte_conservee",
            "output_track": keep_shown, "source": "conserve",
        })
    return result, report, info


# ---------------------------------------------------------------------------
# Plan de dispatch (quelles pistes, vers quels noms)
# ---------------------------------------------------------------------------

@dataclass
class DispatchOptions:
    instruments_cfg: Dict[str, Any] = field(default_factory=dict)   # {nom: {seuils…, articulation_names}}
    roles: Dict[str, str] = field(default_factory=dict)             # {nom: rôle}
    role_profiles: Dict[str, List[str]] = field(default_factory=dict)
    reglages: Dict[str, Any] = field(default_factory=dict)          # réglages globaux SAISIS (pas les défauts)
    catalog: Optional[Dict[str, List[str]]] = None                  # {base: [articulations]} (Unicode)
    force_articulated: bool = False
    use_curves: bool = False
    seed: int = 42
    tracks: Optional[List[int]] = None                              # indices à traiter (None = toutes)


class Cancelled(Exception):
    """Dispatch annulé à la demande de l'utilisateur."""


def lookup_by_name(mapping: Optional[dict], *candidates: Optional[str]):
    """Valeur pour le premier nom candidat : égalité exacte, puis égalité normalisée
    (casse/accents). Jamais de correspondance par préfixe."""
    if not mapping:
        return None
    for cand in candidates:
        if cand and cand in mapping:
            return mapping[cand]
    norm = {}
    for key, value in mapping.items():
        norm.setdefault(naming.normalize(key), value)
    for cand in candidates:
        if cand and naming.normalize(cand) in norm:
            return norm[naming.normalize(cand)]
    # clé écrite avec une articulation (« Horns Long ») : comparée par sa base, exactement
    by_base = {}
    for key, value in mapping.items():
        base, art = naming.split_track_name(key)
        if art:
            by_base.setdefault(naming.normalize(base), value)
    for cand in candidates:
        if cand and naming.normalize(cand) in by_base:
            return by_base[naming.normalize(cand)]
    return None


def _catalog_entry(catalog: Optional[Dict[str, List[str]]], base: str):
    if not catalog:
        return None
    target = naming.normalize(base)
    for cat_base, arts in catalog.items():
        if naming.normalize(cat_base) == target:
            return cat_base, list(arts or [])
    return None


def plan_instrument(inst, index: int, opts: DispatchOptions) -> Dict[str, Any]:
    """Décide si une piste est dispatchée et vers quels noms de sortie."""
    raw = inst.name or ""
    shown = display_name(raw)
    base, art = naming.split_track_name(shown)
    base_raw = naming.split_track_name(raw)[0] if art else raw
    explicit = lookup_by_name(opts.instruments_cfg, shown, raw, base)
    plan = {"indice": index, "nom": shown, "nom_brut": raw, "base": base, "articulation": art,
            "already_articulated": bool(art), "action": "conserver", "raison": None, "sorties": {},
            "_out": {}, "_cfg": explicit if isinstance(explicit, dict) else None}

    if not inst.notes:
        plan["raison"] = "Aucune note."
    elif naming.is_percussion(shown, inst.is_drum):
        plan["raison"] = "Batterie / percussion : jamais dispatchée."
    elif explicit == "pas_de_dispatch" or (isinstance(explicit, dict) and explicit.get("dispatch") is False):
        plan["raison"] = "Exclue par la configuration (pas de dispatch)."
    elif opts.tracks is not None and index not in opts.tracks:
        plan["raison"] = "Piste non sélectionnée."
    elif art and not opts.force_articulated:
        plan["raison"] = "Déjà nommée avec une articulation : conservée (utiliser la validation)."
    elif naming.is_polyphonic_instrument(base, int(inst.program)) and plan["_cfg"] is None:
        plan["raison"] = "Instrument polyphonique (piano, guitare, harpe…) : pas d'articulation à dispatcher."
    else:
        names: Dict[str, str] = {}
        cfg_names = (plan["_cfg"] or {}).get("articulation_names")
        if isinstance(cfg_names, dict) and cfg_names:
            for label, out in cfg_names.items():
                label = str(label).strip().lower()
                if label in naming.LABELS and isinstance(out, str) and out.strip():
                    names[label] = raw_name(out.strip())
        else:
            entry = _catalog_entry(opts.catalog, base)
            if entry is not None:
                cat_base, arts = entry
                by_key = {"".join(ch for ch in a.lower() if ch.isalpha()): a for a in arts}
                for label in naming.LABELS:
                    for syn in naming.LABEL_SYNONYMS[label]:
                        if syn in by_key:
                            names[label] = raw_name(f"{cat_base} {by_key[syn]}")
                            break
                if not names:
                    plan["raison"] = "Aucune articulation détectable au catalogue pour cet instrument : conservée."
            else:
                names = {label: naming.default_output_name(base_raw, label) for label in naming.LABELS}
        if names:
            plan["action"] = "dispatch"
            plan["_out"] = names
            plan["sorties"] = {label: display_name(n) for label, n in names.items()}
    return plan


def public_plan(plan: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in plan.items() if not k.startswith("_")}


def plan_file(pm, opts: Optional[DispatchOptions] = None) -> List[Dict[str, Any]]:
    opts = opts or DispatchOptions()
    return [public_plan(plan_instrument(inst, i, opts)) for i, inst in enumerate(pm.instruments)]


def summarize_role_sequence(sequence) -> Dict[str, Any]:
    """Rôle dominant d'une suite de rôles par fenêtre + répartition en %.

    Les fenêtres sans décision (auto / ambigu) sont exclues du vote ; si aucune
    fenêtre n'est décidée, le rôle reste « auto ».
    """
    values = [r.value if isinstance(r, Role) else str(r) for r in sequence]
    decided = [v for v in values if v not in (Role.AUTO.value, Role.AMBIGUOUS.value)]
    if not decided:
        return {"role": Role.AUTO.value, "repartition": {}}
    counts = Counter(decided)
    total = len(decided)
    repartition = {role: round(100.0 * n / total) for role, n in counts.most_common()}
    return {"role": counts.most_common(1)[0][0], "repartition": repartition}


def _ref_time(pm, t: float) -> float:
    """Temps `t` (s) ramené à la référence 120 BPM (1 noire = 0,5 s) : indépendant du tempo."""
    return pm.time_to_tick(t) / pm.resolution * 0.5


class _RefNote:
    __slots__ = ("pitch", "velocity", "start", "end")

    def __init__(self, n, pm):
        self.pitch, self.velocity = n.pitch, n.velocity
        self.start, self.end = _ref_time(pm, n.start), _ref_time(pm, n.end)


class _RefInstrument:
    def __init__(self, inst, pm):
        self.name, self.program, self.is_drum = inst.name, inst.program, inst.is_drum
        self.notes = [_RefNote(n, pm) for n in inst.notes]
        self.control_changes, self.pitch_bends = [], []


def _resolve_roles(instruments, plans, opts, pm=None):
    """(rôle demandé par piste, séquences d'ensemble, paramètres de fenêtres) pour les pistes à dispatcher."""
    todo = [i for i, p in enumerate(plans) if p["action"] == "dispatch"]
    roles = {}
    for i in todo:
        r = lookup_by_name(opts.roles, plans[i]["nom"], plans[i]["nom_brut"], plans[i]["base"])
        roles[i] = r if r in VALID_ROLES else "auto"
    ensemble, window_params = {}, None
    if any(roles[i] == "auto" for i in todo):
        # analyse commune ; les rôles imposés à la main servent de contraintes
        fixed = {k: Role(roles[i]) for k, i in enumerate(todo) if roles[i] != "auto"}
        # fenêtres et caractéristiques en temps de référence (indépendant du tempo)
        src = [_RefInstrument(instruments[i], pm) if pm is not None else instruments[i] for i in todo]
        seqs, window_params = resolve_roles_ensemble(src, fixed=fixed)
        ensemble = {todo[k]: seq for k, seq in seqs.items() if roles[todo[k]] == "auto"}
    return todo, roles, ensemble, window_params


def detect_roles(pm, opts: Optional[DispatchOptions] = None) -> Dict[str, Any]:
    """Rôles tels que le dispatch les utiliserait, sans rien modifier.

    Pour chaque piste à dispatcher : rôle retenu, provenance (« manuel » si
    l'utilisateur l'a fixé, « ensemble » quand toutes les pistes sont en auto et
    analysées ensemble fenêtre par fenêtre, « piste » sinon) et répartition des
    rôles par fenêtre de 2 s. Les pistes conservées sont listées sans rôle.
    """
    opts = opts or DispatchOptions()
    instruments = list(pm.instruments)
    plans = [plan_instrument(inst, i, opts) for i, inst in enumerate(instruments)]
    todo, roles, ensemble, _wp = _resolve_roles(instruments, plans, opts, pm)
    out: Dict[int, Dict[str, Any]] = {}
    for i in todo:
        if roles[i] != "auto":
            out[i] = {"role": roles[i], "source": "manuel", "repartition": {}}
        elif i in ensemble:
            out[i] = {**summarize_role_sequence(ensemble[i]), "source": "ensemble"}
        else:
            detected = _detect_role(_RefInstrument(instruments[i], pm))
            role = Role.AUTO.value if detected in (Role.AUTO, Role.AMBIGUOUS) else detected.value
            out[i] = {"role": role, "source": "piste", "repartition": {}}
    return {"mode": "ensemble" if ensemble else "piste", "pistes": out}


def _has_content(inst) -> bool:
    return bool(inst.notes or inst.control_changes or inst.pitch_bends)


def dispatch_pm(pm, opts: Optional[DispatchOptions] = None,
                progress: Optional[Callable[[int, int, str], None]] = None,
                cancelled: Optional[Callable[[], bool]] = None,
                chat: Optional[Callable] = None) -> Dict[str, Any]:
    """Dispatch de tout un fichier ; modifie ``pm.instruments`` en place.

    Pistes conservées telles quelles : percussions, pistes déjà articulées
    (sauf ``force_articulated``), instruments polyphoniques sans config
    explicite, pistes exclues. Chaque note se retrouve dans exactement une
    piste de sortie ; une sortie qui porte le nom d'une piste existante est
    fusionnée avec elle (pas de doublon de nom).
    Lève :class:`Cancelled` si ``cancelled()`` devient vrai.
    """
    opts = opts or DispatchOptions()
    instruments = list(pm.instruments)
    before = sum(1 for i in instruments if _has_content(i))
    plans = [plan_instrument(inst, i, opts) for i, inst in enumerate(instruments)]
    todo, roles, ensemble, window_params = _resolve_roles(instruments, plans, opts, pm)

    curve_stats = {"phrases": 0, "ia": 0}

    def _curves(inst, groups, phrases, role):
        return pc.generate_phrase_curves(pm, inst, groups, phrases, role=role, cancelled=cancelled, chat=chat,
                                         stats=curve_stats)

    curve_fn = _curves if opts.use_curves else None

    # programme 45 = « Pizzicato Strings » n'est probant que pour un fragment
    # d'articulation (fusion par nom possible…) : voir _pizzicato_program_fragment
    pizz_fragment = [_pizzicato_program_fragment(inst, instruments) for inst in instruments]

    slots: List[list] = []
    registry: Dict[str, Any] = {}
    for i, inst in enumerate(instruments):
        if plans[i]["action"] == "dispatch":
            slots.append([])
        else:
            slots.append([inst])
            registry.setdefault(inst.name, inst)

    report: List[dict] = []
    log: List[dict] = []
    for i, inst in enumerate(instruments):
        plan = plans[i]
        if plan["action"] != "dispatch":
            log.append({"instrument": plan["nom"], "action": "conservee", "raison": plan["raison"],
                        "notes": len(inst.notes)})
            continue
        if cancelled and cancelled():
            raise Cancelled()
        settings, sources = resolve_settings(plan["_cfg"], opts.reglages)
        result, rep, info = process_instrument(
            inst, settings, plan["_out"], role=roles[i], role_profiles=opts.role_profiles,
            role_sequence=ensemble.get(i), window_params=window_params if i in ensemble else None,
            pm=pm, curve_fn=curve_fn, seed=opts.seed, force_pizzicato_program=pizz_fragment[i])
        merged_into = []
        order = list(plan["_out"].values())
        ordered = sorted(result.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else -1)
        for out_name, notes in ordered:
            target = registry.get(out_name)
            if target is not None and target is not inst:
                target.notes.extend(notes)
                target.notes.sort(key=lambda n: (n.start, n.pitch))
                merged_into.append(display_name(out_name))
            else:
                new = derive_instrument(inst, out_name, notes)
                registry[out_name] = new
                slots[i].append(new)
        report.extend(rep)
        # rôle lisible : en mode « ensemble », rôle dominant des fenêtres (et non « ensemble »)
        if i in ensemble:
            summary = summarize_role_sequence(ensemble[i])
            role_shown, role_source, repartition = summary["role"], "ensemble", summary["repartition"]
        else:
            role_shown, role_source, repartition = info["role"], ("manuel" if roles[i] != "auto" else "piste"), {}
        log.append({
            "instrument": plan["nom"], "action": "dispatchee", "role": role_shown,
            "role_source": role_source, "role_repartition": repartition,
            "notes": len(inst.notes), "intensity": info["intensity"],
            "pistes_sortie": [display_name(n) for n, _ in ordered],
            "fusion_avec_existante": merged_into,
            "notes_courtes_conservees": info["notes_courtes_conservees"],
            "legato_orphelins_corriges": info.get("legato_orphelins_corriges", 0),
            "reglages_instrument": sorted(k for k, s in sources.items() if s == "instrument"),
        })
        if progress:
            progress(len([e for e in log if e["action"] == "dispatchee"]), len(todo), plan["nom"])

    pm.instruments = [inst for slot in slots for inst in slot]
    after = sum(1 for i in pm.instruments if _has_content(i))
    needs = sum(1 for r in report if r["needs_review"])
    return {
        "pistes_avant": before,
        "pistes_apres": after,
        "instruments_dispatches": len(todo),
        "plan": [public_plan(p) for p in plans],
        "log": log,
        "report": report,
        "resume": {
            "total_notes": len(report),
            "needs_review": needs,
            "auto_classified": len(report) - needs,
            "articulations": dict(Counter(r["articulation"] for r in report)),
            "articulations_sortie": dict(Counter(r.get("articulation_sortie", r["articulation"]) for r in report)),
            "motifs_verification": dict(Counter(r["review_reason"] for r in report if r["review_reason"])),
        },
        "courbes": curve_stats if opts.use_curves else None,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _load_json(path: Optional[str]) -> dict:
    if not path:
        return {}
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("La configuration doit être un objet JSON.")
    return data


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", help="Fichier MIDI (pistes déjà fusionnées)")
    p.add_argument("output", help="Fichier MIDI de sortie")
    p.add_argument("--config", help='JSON {"instruments": {...}, "reglages": {...}, "roles": {...}}')
    p.add_argument("--catalog", help="Catalogue d'articulations (.json, .rtf, .txt, .csv) pour nommer les sorties")
    p.add_argument("--force", action="store_true", help="Redispatcher aussi les pistes déjà articulées")
    p.add_argument("--report", help="Écrit le rapport JSON à ce chemin")
    p.add_argument("--dry-run", action="store_true", help="Analyse seulement, n'écrit pas de MIDI")
    args = p.parse_args(argv)

    from .validate_articulations import catalog_instruments, load_catalog

    try:
        validate_outputs([args.input, args.config, args.catalog],
                         [None if args.dry_run else args.output, args.report])
        pm = load_midi(Path(args.input).read_bytes())
        config = _load_json(args.config)
        catalog = catalog_instruments(load_catalog(args.catalog)) if args.catalog else None
    except (OSError, MidiError, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2

    opts = DispatchOptions(
        instruments_cfg=config.get("instruments") or {},
        roles=config.get("roles") or {},
        reglages=config.get("reglages") or {},
        catalog=catalog,
        force_articulated=args.force,
    )
    result = dispatch_pm(pm, opts)
    for entry in result["log"]:
        if entry["action"] == "dispatchee":
            print(f"  {entry['instrument']:35s} -> {', '.join(entry['pistes_sortie'])}")
        else:
            print(f"  {entry['instrument']:35s} conservée : {entry['raison']}")
    print(f"\n{result['instruments_dispatches']} piste(s) dispatchée(s) : "
          f"{result['pistes_avant']} -> {result['pistes_apres']} pistes")
    try:
        if not args.dry_run:
            with atomic_output(Path(args.output)) as destination:
                destination.write_bytes(write_midi(pm))
            print(f"MIDI enregistré dans {args.output}")
        if args.report:
            with atomic_output(Path(args.report)) as target, target.open("w", encoding="utf-8") as fh:
                json.dump({**result["resume"], "log": result["log"], "details": result["report"]}, fh,
                          indent=2, ensure_ascii=False)
            print(f"Rapport enregistré dans {args.report} ({result['resume']['needs_review']} notes à vérifier)")
    except (OSError, MidiError, ValueError) as exc:
        print(f"Enregistrement impossible. {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
