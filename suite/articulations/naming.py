"""Vocabulaire d'articulations et analyse des noms de piste.

Un nom de piste « déjà articulé » se termine par un ou plusieurs mots du
vocabulaire (« Horns Staccato », « Violins Long harmonics »,
« Violins Longharmonics »). Les composites restent UNE articulation.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple

# Mots reconnus en fin de nom de piste (minuscules, lettres seules).
ARTICULATION_WORDS = {
    "legato", "long", "staccato", "staccatissimo", "tenuto", "marcato",
    "spiccato", "pizzicato", "tremolo", "harmonics", "longharmonics",
    "sustain", "short",
}

# Labels produits par le classifieur, dans l'ordre d'affichage / de sortie.
LABELS = ["legato", "long", "staccato", "staccatissimo", "marcato",
          "spiccato", "pizzicato", "tremolo"]

# Pour chaque label, articulations de catalogue acceptées (par ordre de préférence).
LABEL_SYNONYMS: Dict[str, List[str]] = {
    "legato": ["legato"],
    "long": ["long", "sustain"],
    "staccato": ["staccato", "short"],
    "staccatissimo": ["staccatissimo"],
    "marcato": ["marcato"],
    "spiccato": ["spiccato"],
    "pizzicato": ["pizzicato"],
    "tremolo": ["tremolo"],
}


def label_title(label: str) -> str:
    """'legato' -> 'Legato' (style du catalogue Logic)."""
    return label[:1].upper() + label[1:].lower()


def _alpha(token: str) -> str:
    return "".join(ch for ch in token.lower() if ch.isalpha())


def split_track_name(name: Optional[str]) -> Tuple[str, str]:
    """Sépare la base et l'articulation finale.

    'Horns Tenuto' -> ('Horns', 'Tenuto') ; 'Violins Long harmonics' ->
    ('Violins', 'Long harmonics') ; 'Piano right hand' -> ('Piano right hand', '').
    Un nom réduit à un mot d'articulation n'est pas considéré comme articulé.
    """
    name = (name or "").strip()
    tokens = name.split()
    cut = len(tokens)
    while cut > 1 and _alpha(tokens[cut - 1]) in ARTICULATION_WORDS and _alpha(tokens[cut - 1]) == tokens[cut - 1].lower():
        cut -= 1
    if cut == len(tokens):
        return name, ""
    return " ".join(tokens[:cut]), " ".join(tokens[cut:])


def is_articulated(name: Optional[str]) -> bool:
    return bool(split_track_name(name)[1])


def articulation_to_label(articulation: str) -> Optional[str]:
    """'Short' -> 'staccato', 'Long harmonics' -> None (non détectable)."""
    key = _alpha(articulation)
    for label, synonyms in LABEL_SYNONYMS.items():
        if key in synonyms:
            return label
    return None


def normalize(text: Optional[str]) -> str:
    """Forme de comparaison : sans casse, sans accents, séparateurs unifiés."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("_", " ").replace("-", " ")
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())


def default_output_name(base: str, label: str) -> str:
    return f"{base} {label_title(label)}"


# ---------------------------------------------------------------------------
# Familles d'instruments (décisions de dispatch)
# ---------------------------------------------------------------------------

_PERCUSSION = re.compile(
    r"\b(drums?|kick|snare\w*|toms?|tom-toms?|hi-?hat|hit-?hat|cymbals?|ride|crash|congas?|bongos?|"
    r"claves?|maracas|g[uü]iro|cabasa|timbales?|cowbell|temple ?blocks?|wood ?blocks?|shakers?|"
    r"tambourine|triangle|gong|percussions?|timpani|latin instruments)\b",
    re.IGNORECASE,
)
_POLYPHONIC = re.compile(
    r"\b(piano|keys|keyboards?|organ|rhodes|wurlitzer|clavinet|harpsichord|celesta|"
    r"guitars?|harp|vibraphone|marimba|xylophone)\b",
    re.IGNORECASE,
)
_WIND_BRASS_VOICE = re.compile(
    r"\b(flute|piccolo|oboe|english horn|cor anglais|clarinet|bassoon|contrabassoon|"
    r"saxophone|sax|horn|trumpet|cornet|flugelhorn|trombone|tuba|euphonium|"
    r"soprano|mezzo|contralto|tenor voice|baritone voice|voice|vocal|singer)\b",
    re.IGNORECASE,
)
_SECTION = re.compile(
    r"\b(horns|trumpets|trombones|saxophones|saxes|flutes|oboes|clarinets|bassoons|tubas|"
    r"winds|brass|section|ensemble|choir|tutti|a2|a 2|1-2|1\+2)\b",
    re.IGNORECASE,
)


def is_percussion(name: str, is_drum: bool = False) -> bool:
    return bool(is_drum or _PERCUSSION.search(name or ""))


def is_polyphonic_instrument(name: str, program: int = -1) -> bool:
    """Piano, orgue, guitare, harpe… : instruments d'accords (pas de dispatch)."""
    if _POLYPHONIC.search(name or ""):
        return True
    if not (name or "").strip() and program >= 0:
        return program <= 7 or 16 <= program <= 31 or program == 46
    return False


def is_monophonic_instrument(name: str, program: int = -1) -> bool:
    """Instrument monophonique par nature (bois, cuivre ou voix solistes).

    Un pupitre (« Horns », « Trumpets », « section »…) peut jouer en divisi :
    il n'est pas considéré comme monophonique ; cordes, piano, guitare, harpe
    et percussions non plus.
    """
    name = name or ""
    if _SECTION.search(name) or is_percussion(name) or is_polyphonic_instrument(name):
        return False
    if _WIND_BRASS_VOICE.search(name):
        return True
    if not name.strip() and program >= 0:
        return 56 <= program <= 60 or 64 <= program <= 79
    return False
