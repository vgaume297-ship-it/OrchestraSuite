"""Lecture / écriture MIDI partagée, sans perte.

Pourquoi un module dédié plutôt que ``pretty_midi.PrettyMIDI.write`` :

* ``pretty_midi`` ne retient pas le canal MIDI d'une piste et réattribue les
  canaux à l'écriture ; il oublie aussi les méta-événements qu'il ne modélise
  pas (marqueurs, SMPTE offset, nom d'instrument, préfixe de canal…) et
  arrondit le tempo vers le bas (500000 µs peut devenir 499999).
* Reconstruire un fichier « from scratch » avec ``PrettyMIDI(resolution=…)``
  impose 120 BPM et étire le temps des fichiers à un autre tempo.

Ici :

* :func:`load_midi` renvoie un ``PrettyMIDI`` normal (les autres modules s'en
  servent comme d'habitude) mais construit ses instruments lui-même, en
  mémorisant pour chacun l'origine (canal, programme explicite, méta-
  événements de piste, fin de piste) dans l'attribut ``suite_track`` ; la
  piste de tempo/métrique d'origine est conservée telle quelle (en ticks) dans
  ``pm.suite_conductor``.
* :func:`write_midi` réécrit un SMF type 1 : piste 0 d'origine recopiée au
  tick près, une piste par instrument (aucune piste vide), canal et programme
  d'origine, note_off avant note_on au même tick, aucune mise à l'échelle du
  temps. Les noms de piste bruts (octets d'origine décodés en latin-1) sont
  réécrits octet pour octet.

Appariement des notes : premier entré, premier sorti par (canal, hauteur) ;
un note_off au même tick qu'un note_on ne ferme pas cette note (comme
pretty_midi). Deux notes de même hauteur *imbriquées* sur un même canal
(A longue, B courte commencée après A) ne sont pas représentables en MIDI :
leur nombre est conservé mais pas l'appariement exact.
"""

from __future__ import annotations

import io
import warnings
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import mido
import pretty_midi

CHARSET = "latin1"

# Méta-événements globaux : toujours regroupés dans la piste 0 (« conductor »).
GLOBAL_META = {"set_tempo", "time_signature", "key_signature", "smpte_offset"}
# Méta-événements propres à une piste instrument et gérés à part.
_TRACK_OWN = {"track_name", "end_of_track"}

_KEY_NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'F#', 'G', 'Ab', 'A', 'Bb', 'B',
              'Cm', 'C#m', 'Dm', 'D#m', 'Em', 'Fm', 'F#m', 'Gm', 'G#m', 'Am', 'Bbm', 'Bm']


class MidiError(ValueError):
    """Fichier MIDI illisible ou invalide (message en français)."""


@dataclass
class TrackInfo:
    """Origine d'un instrument dans le fichier source."""

    channel: int = 0
    program_explicit: bool = True
    meta: List[Tuple[int, Any]] = field(default_factory=list)    # méta de piste (hors nom/fin)
    extra: List[Tuple[int, Any]] = field(default_factory=list)   # aftertouch, sysex…
    end_tick: int = 0
    source_track: Optional[int] = None

    def copy(self) -> "TrackInfo":
        return TrackInfo(
            channel=self.channel,
            program_explicit=self.program_explicit,
            meta=[(t, m.copy()) for t, m in self.meta],
            extra=[(t, m.copy()) for t, m in self.extra],
            end_tick=self.end_tick,
            source_track=self.source_track,
        )


# ---------------------------------------------------------------------------
# Noms de piste
# ---------------------------------------------------------------------------

def display_name(raw: Optional[str]) -> str:
    """Nom lisible : répare le mojibake UTF-8 lu en latin-1 (« GÃ¼iro » → « Güiro »).

    Le nom brut n'est jamais modifié dans le fichier ; cette fonction ne sert
    qu'à l'affichage et à la comparaison avec un catalogue.
    """
    raw = raw or ""
    try:
        fixed = raw.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return raw
    return fixed


def raw_name(text: Optional[str]) -> str:
    """Forme « brute » d'un nom saisi en Unicode (catalogue, utilisateur).

    Les noms de piste sont stockés comme octets UTF-8 décodés en latin-1 (ce
    que fait Logic). Un nom purement ASCII est inchangé.
    """
    text = text or ""
    try:
        text.encode("ascii")
        return text
    except UnicodeEncodeError:
        return text.encode("utf-8").decode("latin-1")


def _encodable(text: str) -> str:
    try:
        text.encode("latin-1")
        return text
    except UnicodeEncodeError:
        return text.encode("utf-8").decode("latin-1")


# ---------------------------------------------------------------------------
# Accès aux métadonnées d'origine
# ---------------------------------------------------------------------------

def track_info(inst: pretty_midi.Instrument) -> Optional[TrackInfo]:
    return getattr(inst, "suite_track", None)


def channel_of(inst: pretty_midi.Instrument) -> Optional[int]:
    info = track_info(inst)
    if info is not None:
        return info.channel
    return 9 if inst.is_drum else None


def derive_instrument(src: pretty_midi.Instrument, name: str,
                      notes: Optional[list] = None, copy_controls: bool = True) -> pretty_midi.Instrument:
    """Nouvel instrument héritant du programme, du canal et des méta de ``src``.

    Les CC et pitch bends de la source sont recopiés (``copy_controls``) :
    chaque piste issue d'une même source garde ses courbes d'expression.
    """
    out = pretty_midi.Instrument(program=int(src.program), is_drum=bool(src.is_drum), name=name)
    if notes:
        out.notes = sorted(notes, key=lambda n: (n.start, n.pitch))
    if copy_controls:
        out.control_changes = [pretty_midi.ControlChange(c.number, c.value, c.time)
                               for c in src.control_changes]
        out.pitch_bends = [pretty_midi.PitchBend(b.pitch, b.time) for b in src.pitch_bends]
    info = track_info(src)
    if info is not None:
        out.suite_track = info.copy()
    return out


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------

def load_midi(data: bytes) -> pretty_midi.PrettyMIDI:
    """Charge un SMF (octets) en ``PrettyMIDI`` enrichi (voir le docstring du module)."""
    if not data:
        raise MidiError("Fichier MIDI vide.")
    try:
        mid = mido.MidiFile(file=io.BytesIO(data), charset=CHARSET)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            pm = pretty_midi.PrettyMIDI(io.BytesIO(data), charset=CHARSET)
    except Exception as exc:  # mido/pretty_midi lèvent des types variés
        raise MidiError("Fichier MIDI illisible. Vérifiez que le fichier est complet ou exportez de nouveau la partition au format MIDI.") from exc

    tick_to_time = pm.tick_to_time
    conductor: List[Tuple[int, Any]] = []
    conductor_end = 0
    instruments: List[pretty_midi.Instrument] = []

    def read_track(ti: int, track: mido.MidiTrack) -> None:
        # Chaque piste possède ses propres canaux, programmes et contrôleurs en attente.
        nonlocal conductor_end
        events: List[Tuple[int, Any]] = []
        abs_t = 0
        for msg in track:
            abs_t += msg.time
            events.append((abs_t, msg))
        end_tick = abs_t
        has_channel = any(not m.is_meta and m.type != "sysex" for _, m in events)
        if ti == 0:
            conductor_end = end_tick

        if not has_channel:
            for tick, msg in events:
                if msg.type == "end_of_track":
                    continue
                if msg.type == "track_name" and ti != 0:
                    continue
                conductor.append((tick, msg.copy(time=0)))
            return

        name = next((m.name for _, m in events if m.type == "track_name"), "")
        program = [0] * 16
        explicit = [False] * 16
        open_notes: Dict[Tuple[int, int], deque] = {}
        track_insts: "OrderedDict[Tuple[int, int], pretty_midi.Instrument]" = OrderedDict()
        last_inst: Dict[int, pretty_midi.Instrument] = {}
        stragglers: Dict[int, dict] = {}
        track_meta: List[Tuple[int, Any]] = []
        track_sysex: List[Tuple[int, Any]] = []

        def get_inst(ch: int) -> pretty_midi.Instrument:
            key = (ch, program[ch])
            inst = track_insts.get(key)
            if inst is None:
                inst = pretty_midi.Instrument(program=program[ch], is_drum=(ch == 9), name=name)
                inst.suite_track = TrackInfo(channel=ch, program_explicit=explicit[ch],
                                             end_tick=end_tick, source_track=ti)
                st = stragglers.pop(ch, None)
                if st:
                    inst.control_changes.extend(st["cc"])
                    inst.pitch_bends.extend(st["pb"])
                    inst.suite_track.extra.extend(st["extra"])
                track_insts[key] = inst
            last_inst[ch] = inst
            return inst

        def control_target(ch: int):
            return track_insts.get((ch, program[ch])) or last_inst.get(ch)

        for tick, msg in events:
            mtype = msg.type
            if msg.is_meta:
                if mtype in _TRACK_OWN:
                    continue
                if mtype in GLOBAL_META or ti == 0:
                    conductor.append((tick, msg.copy(time=0)))
                else:
                    track_meta.append((tick, msg.copy(time=0)))
                continue
            if mtype == "sysex":
                track_sysex.append((tick, msg.copy(time=0)))
                continue
            ch = msg.channel
            if mtype == "note_on" and msg.velocity > 0:
                open_notes.setdefault((ch, msg.note), deque()).append(
                    (tick, msg.velocity, get_inst(ch)))
            elif mtype == "note_off" or (mtype == "note_on" and msg.velocity == 0):
                queue = open_notes.get((ch, msg.note))
                if not queue:
                    continue
                for idx, (start, vel, inst) in enumerate(queue):
                    if start != tick:
                        del queue[idx]
                        inst.notes.append(pretty_midi.Note(
                            vel, msg.note, tick_to_time(start), tick_to_time(tick)))
                        break
            elif mtype == "program_change":
                program[ch] = msg.program
                explicit[ch] = True
            elif mtype in ("control_change", "pitchwheel", "aftertouch", "polytouch"):
                target = control_target(ch)
                if mtype == "control_change":
                    item = pretty_midi.ControlChange(msg.control, msg.value, tick_to_time(tick))
                    bucket = "cc"
                elif mtype == "pitchwheel":
                    item = pretty_midi.PitchBend(msg.pitch, tick_to_time(tick))
                    bucket = "pb"
                else:
                    item = (tick, msg.copy(time=0))
                    bucket = "extra"
                if target is None:
                    st = stragglers.setdefault(ch, {"cc": [], "pb": [], "extra": []})
                    st[bucket].append(item)
                elif bucket == "cc":
                    target.control_changes.append(item)
                elif bucket == "pb":
                    target.pitch_bends.append(item)
                else:
                    target.suite_track.extra.append(item)

        # notes jamais fermées : fermées en fin de piste plutôt que perdues
        for (ch, pitch), queue in open_notes.items():
            for start, vel, inst in queue:
                if end_tick > start:
                    inst.notes.append(pretty_midi.Note(vel, pitch, tick_to_time(start), tick_to_time(end_tick)))
        # canaux n'ayant que des contrôleurs : instrument sans note, conservé
        # get_inst transfère les événements et retire le canal de stragglers.
        for ch in tuple(stragglers):
            get_inst(ch)

        insts = list(track_insts.values())
        if not insts:
            conductor.extend(track_meta)
            conductor.extend(track_sysex)
            return
        for k, inst in enumerate(insts):
            inst.suite_track.meta = [(t, m.copy()) for t, m in track_meta]
            if k == 0:
                inst.suite_track.extra.extend(track_sysex)
            inst.notes.sort(key=lambda n: (n.start, n.pitch))
            inst.control_changes.sort(key=lambda c: c.time)
            inst.pitch_bends.sort(key=lambda b: b.time)
        instruments.extend(insts)

    for ti, track in enumerate(mid.tracks):
        read_track(ti, track)
    conductor.sort(key=lambda e: e[0])
    pm.instruments = instruments
    pm.suite_conductor = conductor
    pm.suite_conductor_end = conductor_end
    return pm


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------

def _conductor_from_pm(pm: pretty_midi.PrettyMIDI) -> List[Tuple[int, Any]]:
    """Piste 0 reconstruite depuis un PrettyMIDI qui n'a pas été chargé par load_midi."""
    events: List[Tuple[int, Any]] = []
    res = pm.resolution
    for tick, scale in pm._tick_scales:
        tempo = int(round(scale * res * 1e6))
        events.append((int(tick), mido.MetaMessage("set_tempo", tempo=max(1, tempo))))
    for ts in pm.time_signature_changes:
        events.append((int(pm.time_to_tick(ts.time)), mido.MetaMessage(
            "time_signature", numerator=int(ts.numerator), denominator=int(ts.denominator))))
    for ks in pm.key_signature_changes:
        events.append((int(pm.time_to_tick(ks.time)), mido.MetaMessage(
            "key_signature", key=_KEY_NAMES[int(ks.key_number) % 24])))
    for lyric in pm.lyrics:
        events.append((int(pm.time_to_tick(lyric.time)), mido.MetaMessage("lyrics", text=lyric.text)))
    for text in getattr(pm, "text_events", []):
        events.append((int(pm.time_to_tick(text.time)), mido.MetaMessage("text", text=text.text)))
    events.sort(key=lambda e: e[0])
    return events


def _relative(abs_events: List[Tuple[int, Any]], end_tick: int) -> mido.MidiTrack:
    track = mido.MidiTrack()
    prev = 0
    for tick, msg in abs_events:
        track.append(msg.copy(time=max(0, tick - prev)))
        prev = max(prev, tick)
    track.append(mido.MetaMessage("end_of_track", time=max(0, end_tick - prev)))
    return track


def _clamp7(v: int) -> int:
    return max(0, min(127, int(v)))


def write_midi(pm: pretty_midi.PrettyMIDI) -> bytes:
    """Sérialise ``pm`` en SMF type 1 (octets) sans perte de la carte de tempo.

    Les pistes vides sont ignorées. Les contrôleurs et pressions sans note sont conservés.
    """
    time_to_tick = pm.time_to_tick

    def tick(t: float) -> int:
        return max(0, int(time_to_tick(float(t))))

    mid = mido.MidiFile(type=1, ticks_per_beat=pm.resolution, charset=CHARSET)

    conductor = getattr(pm, "suite_conductor", None)
    if conductor is None:
        conductor = _conductor_from_pm(pm)
    cond_events = [(int(t), m) for t, m in conductor]
    cond_end = max([getattr(pm, "suite_conductor_end", 0) or 0] + [t for t, _ in cond_events])
    mid.tracks.append(_relative(cond_events, cond_end))

    free_channels = [c for c in range(16) if c != 9]
    auto_idx = 0

    def write_track(inst: pretty_midi.Instrument) -> None:
        nonlocal auto_idx
        info = track_info(inst)
        if not (inst.notes or inst.control_changes or inst.pitch_bends or (info and info.extra)):
            return
        if info is not None:
            channel = info.channel
            emit_program = info.program_explicit or int(inst.program) != 0
        else:
            if inst.is_drum:
                channel = 9
            else:
                channel = free_channels[auto_idx % len(free_channels)]
                auto_idx += 1
            emit_program = True
        if inst.is_drum:
            channel = 9 if info is None else channel

        # (tick, ordre, clé secondaire, n° séquence, message)
        events: List[Tuple[int, int, int, int, Any]] = []

        def add(t: int, order: int, msg, key: int = 0) -> None:
            events.append((t, order, key, len(events), msg))

        if inst.name:
            add(0, 0, mido.MetaMessage("track_name", name=_encodable(inst.name)))
        if info is not None:
            for t, m in info.meta:
                add(int(t), 1, m.copy())
        if emit_program:
            add(0, 2, mido.Message("program_change", channel=channel, program=_clamp7(inst.program)))
        if info is not None:
            for t, m in info.extra:
                order = 3 if m.type == "sysex" else 8
                msg = m.copy() if m.type == "sysex" else m.copy(channel=channel)
                add(int(t), order, msg)
        for cc in inst.control_changes:
            add(tick(cc.time), 4, mido.Message("control_change", channel=channel,
                                                control=_clamp7(cc.number), value=_clamp7(cc.value)))
        for pb in inst.pitch_bends:
            add(tick(pb.time), 5, mido.Message("pitchwheel", channel=channel,
                                                pitch=max(-8192, min(8191, int(pb.pitch)))))
        for note in inst.notes:
            start = tick(note.start)
            end = tick(note.end)
            if end <= start:
                end = start + 1
            pitch = _clamp7(note.pitch)
            add(start, 7, mido.Message("note_on", channel=channel, note=pitch,
                                       velocity=max(1, _clamp7(note.velocity))), key=end)
            add(end, 6, mido.Message("note_off", channel=channel, note=pitch, velocity=0))

        events.sort(key=lambda e: (e[0], e[1], e[2], e[3]))
        abs_events = [(e[0], e[4]) for e in events]
        last = abs_events[-1][0] if abs_events else 0
        end_tick = max(last, info.end_tick if info is not None else 0)
        mid.tracks.append(_relative(abs_events, end_tick))

    for inst in pm.instruments:
        write_track(inst)
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()
