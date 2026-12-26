"""Outils partagés par les tests du Humanizer (aucun test ici)."""

from __future__ import annotations

import io
from collections import defaultdict
from typing import Dict, List, Sequence, Tuple

import mido
import pretty_midi

# (piste, canal, hauteur, début_tick, fin_tick, vélocité)
NoteSpec = Tuple[int, int, int, int, int, int]


def build_midi(notes: Sequence[NoteSpec], n_tracks: int = 1, tpb: int = 480, tempo_bpm: float = 120.0,
               ccs: Sequence[Tuple[int, int, int, int, int]] = (), track_names: Sequence[str] = (),
               extra_meta: Sequence[mido.MetaMessage] = ()) -> bytes:
    """Construit un MIDI type 1 : piste 0 = tempo, pistes 1..n = musique.

    ``ccs`` : (piste, canal, numéro, valeur, tick).
    """
    mid = mido.MidiFile(type=1, ticks_per_beat=tpb)
    conductor = mido.MidiTrack()
    conductor.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(tempo_bpm), time=0))
    conductor.append(mido.MetaMessage("time_signature", numerator=4, denominator=4, time=0))
    for m in extra_meta:
        conductor.append(m)
    conductor.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks.append(conductor)
    events: Dict[int, List[Tuple[int, int, mido.Message]]] = defaultdict(list)
    for tr, ch, pitch, on, off, vel in notes:
        events[tr].append((on, 2, mido.Message("note_on", channel=ch, note=pitch, velocity=vel)))
        events[tr].append((off, 0, mido.Message("note_off", channel=ch, note=pitch, velocity=0)))
    for tr, ch, num, val, tick in ccs:
        events[tr].append((tick, 1, mido.Message("control_change", channel=ch, control=num, value=val)))
    for tr in range(1, n_tracks + 1):
        track = mido.MidiTrack()
        if tr - 1 < len(track_names):
            track.append(mido.MetaMessage("track_name", name=track_names[tr - 1], time=0))
        last = 0
        for tick, _prio, msg in sorted(events[tr], key=lambda e: (e[0], e[1])):
            track.append(msg.copy(time=tick - last))
            last = tick
        track.append(mido.MetaMessage("end_of_track", time=0))
        mid.tracks.append(track)
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


def load(data: bytes) -> pretty_midi.PrettyMIDI:
    return pretty_midi.PrettyMIDI(io.BytesIO(data))


def note_counts(pm: pretty_midi.PrettyMIDI) -> List[int]:
    return [len(i.notes) for i in pm.instruments]


def notes_by_pitch(inst: pretty_midi.Instrument) -> Dict[int, List[pretty_midi.Note]]:
    out: Dict[int, List[pretty_midi.Note]] = defaultdict(list)
    for n in sorted(inst.notes, key=lambda n: n.start):
        out[n.pitch].append(n)
    return out


def max_onset_shift_ms(before: pretty_midi.PrettyMIDI, after: pretty_midi.PrettyMIDI) -> float:
    """Plus grand décalage d'attaque, notes appariées par hauteur et rang (par instrument)."""
    worst = 0.0
    for a, b in zip(before.instruments, after.instruments):
        pa, pb = notes_by_pitch(a), notes_by_pitch(b)
        for pitch, notes in pa.items():
            for x, y in zip(notes, pb.get(pitch, [])):
                worst = max(worst, abs(x.start - y.start) * 1000.0)
    return worst


def messages(data: bytes) -> List[List[mido.Message]]:
    """Messages en temps absolu, piste par piste (comparaison indépendante de l'encodage)."""
    mid = mido.MidiFile(file=io.BytesIO(data))
    out = []
    for track in mid.tracks:
        t, msgs = 0, []
        for m in track:
            t += m.time
            msgs.append((t, m.copy(time=0)))
        out.append(msgs)
    return out
