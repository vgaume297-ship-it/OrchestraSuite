"""Le tri par articulation ne doit pas dépendre du tempo du fichier."""
import random

import pretty_midi

from suite.articulations.dispatch_by_articulation import DispatchOptions, dispatch_pm


def _build(bpm):
    rng = random.Random(7)
    pm = pretty_midi.PrettyMIDI(initial_tempo=bpm)
    sax = pretty_midi.Instrument(0, name="Alto saxophones")
    hrn = pretty_midi.Instrument(0, name="Horns")
    spq = 60.0 / bpm
    beat = 0.0
    for _ in range(60):
        dur = rng.choice([0.25, 0.5, 1.0, 2.0])
        gate = rng.choice([0.3, 0.6, 0.95, 1.02])
        for inst, off in ((sax, 0), (hrn, 5)):
            inst.notes.append(pretty_midi.Note(80, 60 + off + rng.randint(0, 6),
                                               beat * spq, (beat + dur * gate) * spq))
        beat += dur
    pm.instruments += [sax, hrn]
    return pm


def _labels(bpm):
    pm = _build(bpm)
    dispatch_pm(pm, DispatchOptions())
    return sorted((round(pm.time_to_tick(n.start)), n.pitch, i.name) for i in pm.instruments for n in i.notes)


def test_label_independent_of_tempo():
    ref = _labels(120)
    for bpm in (60, 90, 180):
        assert _labels(bpm) == ref, bpm


def test_techniques_absent_du_catalogue_non_detectees():
    pm = _build(120)
    # notes répétées très courtes : candidates au tremolo/pizzicato si rien ne les interdit
    inst = pretty_midi.Instrument(0, name="Clarinet")
    for k in range(40):
        inst.notes.append(pretty_midi.Note(80, 60 + (12 if k % 2 else 0), k * 0.5, k * 0.5 + 0.1))
    pm.instruments.append(inst)
    cat = {"Clarinet": ["Legato", "Long", "Staccato"], "Alto saxophones": ["Legato", "Long", "Staccato"],
           "Horns": ["Legato", "Long", "Staccato"]}
    res = dispatch_pm(pm, DispatchOptions(catalog=cat))
    used = {r["articulation"] for r in res["report"]}
    assert not used & {"tremolo", "pizzicato", "spiccato", "staccatissimo"}, used


def test_staccatissimo_never_above_staccato():
    from suite.articulations.dispatch_by_articulation import resolve_settings
    v, _ = resolve_settings(None, {"staccato_threshold_ms": 100, "staccatissimo_threshold_ms": 300})
    assert v["staccatissimo_threshold_ms"] <= v["staccato_threshold_ms"]


def test_removed_setting_ignored_by_api(tmp_path):
    from suite.articulations.dispatch_by_articulation import resolve_settings
    v, _ = resolve_settings({"tremolo_max_duration_ms": 120}, {})
    assert "tremolo_max_duration_ms" not in v
