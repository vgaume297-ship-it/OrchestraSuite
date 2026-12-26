"""Lecture/écriture MIDI partagée (suite.core.midi) : conservation exacte."""

from __future__ import annotations

import io

import mido
import pretty_midi
import pytest

from suite.core.midi import derive_instrument, display_name, load_midi, raw_name, track_info, write_midi
from conftest import real_file

REAL = ["big_band_mix.mid", "quatuor_articulations.mid"]


def build_midi(tracks, tpb=480, conductor=None, use_note_on_zero=False) -> bytes:
    """tracks: [(nom, canal, programme|None, [(tick, type, a, b)])] ; types on/off/cc/pb."""
    mid = mido.MidiFile(type=1, ticks_per_beat=tpb)
    t0 = mido.MidiTrack()
    conductor = conductor or [(0, mido.MetaMessage("set_tempo", tempo=500000)),
                              (0, mido.MetaMessage("time_signature", numerator=4, denominator=4))]
    prev = 0
    for tick, msg in conductor:
        t0.append(msg.copy(time=tick - prev))
        prev = tick
    mid.tracks.append(t0)
    for name, ch, prog, events in tracks:
        tr = mido.MidiTrack()
        tr.append(mido.MetaMessage("track_name", name=name))
        if prog is not None:
            tr.append(mido.Message("program_change", channel=ch, program=prog))
        prev = 0
        for tick, kind, a, b in sorted(events, key=lambda e: (e[0], 0 if e[1] == "off" else 1)):
            if kind == "on":
                msg = mido.Message("note_on", channel=ch, note=a, velocity=b)
            elif kind == "off":
                msg = (mido.Message("note_on", channel=ch, note=a, velocity=0) if use_note_on_zero
                       else mido.Message("note_off", channel=ch, note=a, velocity=0))
            elif kind == "cc":
                msg = mido.Message("control_change", channel=ch, control=a, value=b)
            else:
                msg = mido.Message("pitchwheel", channel=ch, pitch=a)
            tr.append(msg.copy(time=tick - prev))
            prev = tick
        mid.tracks.append(tr)
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


def signature(pm):
    return [
        (inst.name, int(inst.program), inst.is_drum, track_info(inst).channel,
         [(pm.time_to_tick(n.start), pm.time_to_tick(n.end), n.pitch, n.velocity) for n in inst.notes],
         [(pm.time_to_tick(c.time), c.number, c.value) for c in inst.control_changes],
         [(pm.time_to_tick(b.time), b.pitch) for b in inst.pitch_bends])
        for inst in pm.instruments
    ]


def roundtrip(data: bytes):
    pm1 = load_midi(data)
    pm2 = load_midi(write_midi(pm1))
    return pm1, pm2


@pytest.mark.parametrize("name", REAL)
def test_real_files_roundtrip_identical(name):
    data = real_file("Articulations", name).read_bytes()
    pm1, pm2 = roundtrip(data)
    assert signature(pm1) == signature(pm2)
    assert pm1.get_end_time() == pytest.approx(pm2.get_end_time(), abs=1e-9)
    assert list(pm1.get_tempo_changes()[1]) == list(pm2.get_tempo_changes()[1])
    # même nombre de notes que pretty_midi seul
    ref = pretty_midi.PrettyMIDI(io.BytesIO(data))
    assert sum(len(i.notes) for i in pm2.instruments) == sum(len(i.notes) for i in ref.instruments)


def test_big_band_counts_and_tempo():
    pm1, pm2 = roundtrip(real_file("Articulations", REAL[0]).read_bytes())
    assert sum(len(i.notes) for i in pm2.instruments) == 6520
    assert round(pm2.get_end_time()) == 276
    assert list(pm2.get_tempo_changes()[1]) == [60.0]
    assert pm2.key_signature_changes[0].key_number == 4
    assert any(m.type == "smpte_offset" for _, m in pm2.suite_conductor)


def test_raw_track_names_byte_identical():
    data = real_file("Articulations", REAL[0]).read_bytes()
    out = write_midi(load_midi(data))
    assert b"G\xc3\xbciro" in data and b"G\xc3\xbciro" in out
    names_in = [t.name for t in mido.MidiFile(file=io.BytesIO(data)).tracks[1:]]
    names_out = [t.name for t in mido.MidiFile(file=io.BytesIO(out)).tracks[1:]]
    assert names_in == names_out


def test_display_name_repairs_mojibake():
    assert display_name("GÃ¼iro") == "Güiro"
    assert display_name("Violins Legato") == "Violins Legato"
    assert display_name("Café") == "Café"  # latin-1 valide mais pas UTF-8 : inchangé
    assert raw_name("Güiro") == "GÃ¼iro"
    assert display_name(raw_name("Güiro")) == "Güiro"


def test_edge_cases_roundtrip():
    events = [
        # notes contiguës de même hauteur (off et on au même tick)
        (0, "on", 60, 80), (480, "off", 60, 0), (480, "on", 60, 90), (960, "off", 60, 0),
        (960, "on", 60, 70), (1440, "off", 60, 0),
        # notes de même hauteur qui se chevauchent (FIFO)
        (0, "on", 64, 50), (240, "on", 64, 60), (720, "off", 64, 0), (900, "off", 64, 0),
        # accord
        (1500, "on", 48, 100), (1500, "on", 52, 101), (1500, "on", 55, 102),
        (1980, "off", 48, 0), (1980, "off", 52, 0), (1980, "off", 55, 0),
        (10, "cc", 1, 64), (20, "cc", 11, 100), (30, "pb", 1000, 0),
    ]
    for zero in (False, True):
        data = build_midi([("Violin I", 3, 40, events)], use_note_on_zero=zero)
        pm1, pm2 = roundtrip(data)
        assert len(pm1.instruments[0].notes) == 8
        assert signature(pm1) == signature(pm2)
        assert track_info(pm2.instruments[0]).channel == 3
        assert pm2.instruments[0].program == 40
        notes60 = [(pm1.time_to_tick(n.start), pm1.time_to_tick(n.end))
                   for n in pm1.instruments[0].notes if n.pitch == 60]
        assert notes60 == [(0, 480), (480, 960), (960, 1440)]


def test_note_off_written_before_note_on_at_same_tick():
    data = build_midi([("A", 0, None, [(0, "on", 60, 80), (480, "off", 60, 0), (480, "on", 60, 80),
                                       (960, "off", 60, 0)])])
    out = write_midi(load_midi(data))
    track = mido.MidiFile(file=io.BytesIO(out)).tracks[1]
    t, seq = 0, []
    for msg in track:
        t += msg.time
        if msg.type in ("note_on", "note_off"):
            seq.append((t, msg.type))
    assert seq == [(0, "note_on"), (480, "note_off"), (480, "note_on"), (960, "note_off")]
    # pas de program_change inventé quand la source n'en avait pas
    assert not any(m.type == "program_change" for m in track)


def test_tempo_change_and_odd_meter_preserved():
    conductor = [
        (0, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(90))),
        (0, mido.MetaMessage("time_signature", numerator=7, denominator=8)),
        (1680, mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(140))),
        (1680, mido.MetaMessage("marker", text="B")),
    ]
    events = [(i * 240, "on", 60 + i % 5, 80) for i in range(20)] + \
             [(i * 240 + 200, "off", 60 + i % 5, 0) for i in range(20)]
    data = build_midi([("Flute", 0, 73, events)], conductor=conductor)
    pm1, pm2 = roundtrip(data)
    assert signature(pm1) == signature(pm2)
    times, bpms = pm2.get_tempo_changes()
    assert [round(b, 3) for b in bpms] == [90.0, 140.0]
    ts = pm2.time_signature_changes[0]
    assert (ts.numerator, ts.denominator) == (7, 8)
    assert any(m.type == "marker" and m.text == "B" for _, m in pm2.suite_conductor)
    # temps absolus inchangés (pas d'étirement à 120 BPM)
    for a, b in zip(pm1.instruments[0].notes, pm2.instruments[0].notes):
        assert a.start == pytest.approx(b.start, abs=1e-9) and a.end == pytest.approx(b.end, abs=1e-9)
    # tempo exact en microsecondes
    out = write_midi(pm1)
    tempos = [m.tempo for m in mido.MidiFile(file=io.BytesIO(out)).tracks[0] if m.type == "set_tempo"]
    assert tempos == [mido.bpm2tempo(90), mido.bpm2tempo(140)]


def test_no_ghost_tracks_and_derived_instrument_keeps_channel():
    events = [(0, "on", 60, 80), (480, "off", 60, 0), (5, "cc", 1, 30)]
    pm = load_midi(build_midi([("Horns", 5, 60, events)]))
    src = pm.instruments[0]
    a = derive_instrument(src, "Horns Legato", src.notes)
    empty = pretty_midi.Instrument(program=0, name="vide")
    pm.instruments = [a, empty]
    out = mido.MidiFile(file=io.BytesIO(write_midi(pm)))
    assert len(out.tracks) == 2  # piste 0 + une seule piste instrument
    pm2 = load_midi(write_midi(pm))
    assert [i.name for i in pm2.instruments] == ["Horns Legato"]
    assert track_info(pm2.instruments[0]).channel == 5
    assert pm2.instruments[0].program == 60
    assert len(pm2.instruments[0].control_changes) == 1


def test_plain_prettymidi_is_written_with_its_tempo():
    pm = pretty_midi.PrettyMIDI(initial_tempo=75)
    inst = pretty_midi.Instrument(program=0, name="X")
    inst.notes.append(pretty_midi.Note(80, 60, 1.0, 2.0))
    pm.instruments.append(inst)
    pm2 = load_midi(write_midi(pm))
    assert pm2.get_tempo_changes()[1][0] == pytest.approx(75, abs=1e-6)
    assert pm2.instruments[0].notes[0].start == pytest.approx(1.0, abs=1e-3)


def test_track_with_only_channel_events_survives_without_duplicates():
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    midi.add_track()
    track = midi.add_track("Automation")
    for kind, attrs in [
        ("control_change", dict(channel=3, control=11, value=80)),
        ("pitchwheel", dict(channel=7, pitch=90)),
        ("aftertouch", dict(channel=4, value=32)),
        ("polytouch", dict(channel=6, note=55, value=21)),
    ]:
        track.append(mido.Message(kind, time=24, **attrs))
    buffer = io.BytesIO()
    midi.save(file=buffer)
    data = buffer.getvalue()

    def channel_messages(contents):
        result = []
        for source in mido.MidiFile(file=io.BytesIO(contents)).tracks:
            tick = 0
            for event in source:
                tick += event.time
                if not event.is_meta:
                    result.append((tick, event.copy(time=0)))
        return sorted(result, key=lambda pair: pair[0])

    # Contrôler deux cycles pour déceler une éventuelle multiplication des événements.
    expected = channel_messages(data)
    for _ in range(2):
        data = write_midi(load_midi(data))
        assert channel_messages(data) == expected
