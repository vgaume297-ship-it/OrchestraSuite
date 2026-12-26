"""Espacement des attaques répétées sans déplacer les débuts de note."""

from __future__ import annotations

from collections.abc import Iterator

import pretty_midi

MIN_DURATION_S = 0.010


def _pairs(notes: list[pretty_midi.Note], poly_mode: bool) -> Iterator[tuple[pretty_midi.Note, pretty_midi.Note]]:
    """Parcourir les voix en ordre chronologique avec une seule note en attente par hauteur."""
    pending = {}
    for note in sorted(notes, key=lambda n: n.start):
        voice = note.pitch if poly_mode else 0
        if voice in pending:
            yield pending[voice], note
        pending[voice] = note


def _find_next_notes(notes: list[pretty_midi.Note], poly_mode: bool) -> dict[int, pretty_midi.Note]:
    """Indexer les successeurs sans modifier le contenu ou l’ordre de la piste."""
    return {id(a): b for a, b in _pairs(notes, poly_mode)}


def enforce_gaps(notes: list[pretty_midi.Note], gap_s: float, poly_mode: bool = True) -> int:
    """Raccourcir les notes trop longues. Un écart impossible ne peut allonger une note."""
    if gap_s <= 0:
        return 0
    changed = 0
    for current, successor in _pairs(notes, poly_mode):
        limit = max(current.start + MIN_DURATION_S, successor.start - gap_s)
        if current.end > limit:
            current.end = limit
            changed += 1
    return changed


def enforce_gaps_on_instrument(inst: pretty_midi.Instrument, gap_s: float, poly_mode: bool = True) -> int:
    """Renvoie le nombre de durées modifiées dans le pupitre."""
    return enforce_gaps(inst.notes, gap_s, poly_mode)
