"""Fusionne les pistes MIDI qui portent EXACTEMENT le même nom.

Les exports de logiciels de notation (ou de Logic après import XML) créent
souvent une nouvelle piste à chaque changement de nuance/articulation : un
pupitre peut se retrouver éclaté en dizaines de fragments. On les recombine en
une piste par nom (notes, CC et pitch bends conservés), dans l'ordre de
première apparition. Les pistes sans nom sont regroupées seulement si elles
partagent programme, statut batterie et canal.

L'écriture passe par ``suite.core.midi.write_midi`` sur le fichier source :
tempo, métrique, tonalité, marqueurs, canal et programme sont conservés
(aucun étirement du temps, quel que soit le tempo).

Usage :
    python -m suite.articulations.merge_tracks_by_name entree.mid sortie.mid [--dry-run]
"""

from __future__ import annotations

import argparse
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..core.files import atomic_output, validate_outputs
from ..core.midi import MidiError, channel_of, derive_instrument, display_name, load_midi, track_info, write_midi


def _key(inst) -> tuple:
    if inst.name:
        return ("nom", inst.name)
    return ("sans_nom", int(inst.program), bool(inst.is_drum), channel_of(inst))


def merge_pm(pm) -> Dict[str, Any]:
    """Fusionne ``pm.instruments`` en place. Retourne les statistiques."""
    before = list(pm.instruments)
    groups: "OrderedDict[tuple, list]" = OrderedDict()
    for inst in before:
        groups.setdefault(_key(inst), []).append(inst)

    merged = []
    details: List[Dict[str, Any]] = []
    for fragments in groups.values():
        first = fragments[0]
        if len(fragments) == 1:
            merged.append(first)
        else:
            out = derive_instrument(first, first.name, copy_controls=False)
            info = track_info(out)
            for frag in fragments:
                out.notes.extend(frag.notes)
                out.control_changes.extend(frag.control_changes)
                out.pitch_bends.extend(frag.pitch_bends)
                frag_info = track_info(frag)
                if info is not None and frag_info is not None and frag is not first:
                    info.extra.extend((t, m.copy()) for t, m in frag_info.extra)
                    info.end_tick = max(info.end_tick, frag_info.end_tick)
            out.notes.sort(key=lambda n: (n.start, n.pitch))
            out.control_changes.sort(key=lambda c: c.time)
            out.pitch_bends.sort(key=lambda b: b.time)
            merged.append(out)
        details.append({
            "nom": display_name(first.name) or "(sans nom)",
            "fragments": len(fragments),
            "notes": sum(len(f.notes) for f in fragments),
            "cc": sum(len(f.control_changes) for f in fragments),
        })

    pm.instruments = merged
    return {
        "pistes_avant": len(before),
        "pistes_apres": len(merged),
        "notes_avant": sum(len(i.notes) for i in before),
        "notes_apres": sum(len(i.notes) for i in merged),
        "groupes": details,
        "fusions": [d for d in details if d["fragments"] > 1],
    }


def merge_bytes(data: bytes) -> tuple:
    """Octets MIDI -> (octets fusionnés, statistiques)."""
    pm = load_midi(data)
    stats = merge_pm(pm)
    return write_midi(pm), stats


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", help="Fichier MIDI fragmenté")
    p.add_argument("output", help="Fichier MIDI avec pistes fusionnées")
    p.add_argument("--dry-run", action="store_true", help="N'écrit rien, affiche la fusion prévue")
    args = p.parse_args(argv)

    try:
        pm = load_midi(Path(args.input).read_bytes())
    except (OSError, MidiError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    stats = merge_pm(pm)
    print(f"{stats['pistes_avant']} pistes d'origine -> {stats['pistes_apres']} pistes fusionnées :")
    for g in stats["groupes"]:
        print(f"  {g['nom']:35s} fragments={g['fragments']:3d}  notes={g['notes']:5d}  cc={g['cc']}")
    if args.dry_run:
        print("\n(--dry-run : rien n'a été écrit)")
        return 0
    try:
        validate_outputs([args.input], [args.output])
        with atomic_output(Path(args.output)) as destination:
            destination.write_bytes(write_midi(pm))
    except (OSError, MidiError, ValueError) as exc:
        print(f"Enregistrement impossible. {exc}", file=sys.stderr)
        return 2
    print(f"\nFichier fusionné écrit : {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
