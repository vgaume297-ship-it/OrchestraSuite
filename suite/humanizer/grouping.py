"""Regroupement des pistes d'un même instrument (une piste par articulation).

Le dispatch d'articulations produit plusieurs pistes pour un instrument
(« Saxophone alto Legato », « Saxophone alto Staccato »…). Humanisées séparément,
elles recevraient des variations différentes ; regroupées, elles sont traitées comme
UNE piste (voir ``humanize_midi.humanize_file``) : même dynamique, même placement,
mêmes CC.

Deux pistes sont du même instrument quand leur nom ne diffère que par un suffixe
d'articulation final. Tout le reste du nom compte : « Saxophone alto » et
« Saxophone ténor », « Violons 1 » et « Violons 2 » restent deux instruments.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence

from ..articulations.naming import ARTICULATION_WORDS, normalize

# Suffixes supplémentaires (modes de jeu usuels qui ne changent pas l'instrument)
EXTRA_SUFFIXES = {
    "pizz", "arco", "trill", "trills", "sordino", "muted", "mute", "detache",
    "stacc", "leg", "marc", "flutter", "flautando", "ponticello",
}
SUFFIXES = {normalize(w) for w in ARTICULATION_WORDS} | EXTRA_SUFFIXES


def base_name(name: Optional[str]) -> str:
    """Nom sans suffixe d'articulation final, sous forme de comparaison.

    'Saxophone alto Legato' -> 'saxophone alto' ; 'Violons 1 Long harmonics' -> 'violons 1' ;
    'Legato' (nom réduit à une articulation) est conservé tel quel.
    """
    tokens = (name or "").split()
    cut = len(tokens)
    while cut > 1 and normalize(tokens[cut - 1]) in SUFFIXES:
        cut -= 1
    return normalize(" ".join(tokens[:cut]))


def group_key(inst: Any) -> Optional[tuple]:
    """Clé de regroupement d'une piste, ou None (piste sans nom : jamais regroupée)."""
    base = base_name(getattr(inst, "name", "") or "")
    if not base:
        return None
    return (base, bool(getattr(inst, "is_drum", False)))


def group_tracks(instruments: Sequence[Any]) -> List[List[int]]:
    """Groupes d'indices de pistes (ordre du fichier), chaque piste dans exactement un groupe.

    Les pistes sans note ne sont pas regroupées (rien à humaniser) ; les groupes à une seule
    piste sont renvoyés tels quels.
    """
    groups: List[List[int]] = []
    by_key: Dict[tuple, List[int]] = {}
    for i, inst in enumerate(instruments):
        key = group_key(inst) if getattr(inst, "notes", None) else None
        if key is None:
            groups.append([i])
        elif key in by_key:
            by_key[key].append(i)
        else:
            by_key[key] = [i]
            groups.append(by_key[key])
    return groups


def describe_groups(instruments: Sequence[Any], namer: Optional[Callable[[Any], str]] = None) -> List[Dict[str, Any]]:
    """Groupes de deux pistes ou plus, pour l'interface : [{"nom", "pistes": [indices]}].

    ``namer`` : nom affichable d'une piste (par défaut son nom brut)."""
    namer = namer or (lambda inst: inst.name or "")
    out = []
    for idxs in group_tracks(instruments):
        if len(idxs) > 1:
            out.append({"nom": group_label(namer(instruments[idxs[0]])), "pistes": idxs})
    return out


def group_label(name: str) -> str:
    """Nom lisible du groupe : le nom d'une piste sans son suffixe d'articulation, casse d'origine."""
    tokens = (name or "").split()
    cut = len(tokens)
    while cut > 1 and normalize(tokens[cut - 1]) in SUFFIXES:
        cut -= 1
    return " ".join(tokens[:cut])
