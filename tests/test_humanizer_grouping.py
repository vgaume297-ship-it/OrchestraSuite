"""Regroupement des pistes d'un même instrument (une piste par articulation)."""

from __future__ import annotations

import numpy as np
import pretty_midi
import pytest

from suite.humanizer.grouping import base_name, describe_groups, group_tracks
from suite.humanizer.humanize_midi import HumanizeReport, humanize_file
from suite.humanizer.param_spec import DEFAULTS


def track(name, notes, program=65, is_drum=False, cc=None):
    inst = pretty_midi.Instrument(program=program, is_drum=is_drum, name=name)
    inst.notes = [pretty_midi.Note(velocity=v, pitch=p, start=s, end=e) for s, e, p, v in notes]
    inst.control_changes = [pretty_midi.ControlChange(n, v, t) for n, v, t in (cc or [])]
    return inst


def pm_of(*instruments):
    pm = pretty_midi.PrettyMIDI()
    pm.instruments.extend(instruments)
    return pm


# --- noms --------------------------------------------------------------------

@pytest.mark.parametrize("a,b", [
    ("Saxophone alto Legato", "Saxophone alto Staccato"),
    ("Saxophone alto", "Saxophone alto Marcato"),
    ("Violons 1 Long", "violons 1 SPICCATO"),
    ("Violine I Legato", "Violine I Pizzicato"),
    ("Violons 1 Long harmonics", "Violons 1 Legato"),
    ("Cello Tremolo", "Cello Arco"),
    ("Hautbois détaché", "Hautbois Legato"),
])
def test_same_instrument(a, b):
    assert base_name(a) == base_name(b)


@pytest.mark.parametrize("a,b", [
    ("Saxophone alto Legato", "Saxophone ténor Legato"),
    ("Violons 1 Legato", "Violons 2 Legato"),
    ("Violine I", "Violine II"),
    ("Corno I in C", "Corno II in C"),
    ("Flute", "Piccolo Flute"),
])
def test_different_instruments(a, b):
    assert base_name(a) != base_name(b)


def test_articulation_only_name_is_kept():
    assert base_name("Legato") == "legato"


def test_group_tracks_rules():
    insts = [
        track("Sax alto Legato", [(0, 1, 60, 64)]),
        track("Sax ténor Legato", [(0, 1, 55, 64)]),
        track("Sax alto Staccato", [(1, 1.2, 62, 64)]),
        track("", [(0, 1, 60, 64)]),
        track("", [(0, 1, 61, 64)]),                       # sans nom : jamais regroupées
        track("Sax alto Long", []),                        # sans note : pas regroupée
        track("Sax alto", [(2, 3, 64, 64)], is_drum=True),  # percussion ≠ instrument
    ]
    assert group_tracks(insts) == [[0, 2], [1], [3], [4], [5], [6]]
    groups = describe_groups(insts)
    assert groups == [{"nom": "Sax alto", "pistes": [0, 2]}]


# --- humanisation ------------------------------------------------------------

def _sax_file(extra_track=False):
    legato = [(k * 1.0, k * 1.0 + 1.0, 60 + k % 5, 80) for k in range(0, 40, 2)]
    stacc = [(k * 1.0, k * 1.0 + 0.2, 65 + k % 3, 80) for k in range(1, 40, 2)]
    insts = [track("Sax alto Legato", legato), track("Sax alto Staccato", stacc)]
    if extra_track:
        insts.append(track("Sax ténor Legato", [(k * 1.0, k * 1.0 + 1.0, 50 + k % 4, 80) for k in range(0, 40)]))
    return pm_of(*insts)


def _run(pm, group, seed=7, **default):
    cfg = {"default": {"group_same_instrument": group, "generate_cc": [1], **default}, "tracks": {}}
    report = HumanizeReport()
    humanize_file(pm, DEFAULTS, cfg, seed, report=report)
    return report


def test_grouped_equals_single_merged_track():
    """Deux pistes groupées reçoivent exactement ce qu'une piste unique contenant toutes les notes."""
    pm = _sax_file()
    single = pm_of(track("Sax alto", [(n.start, n.end, n.pitch, n.velocity)
                                       for i in pm.instruments for n in i.notes]))
    _run(single, False)
    report = _run(pm, True)
    assert report.groups == [[0, 1]]
    merged = sorted(((n.pitch, n.velocity, round(n.start, 9)) for i in pm.instruments for n in i.notes),
                    key=lambda t: t[2])
    expected = sorted(((n.pitch, n.velocity, round(n.start, 9)) for n in single.instruments[0].notes),
                      key=lambda t: t[2])
    assert merged == expected


def test_ungrouped_tracks_get_different_variations():
    pm = _sax_file()
    _run(pm, False)
    a, b = pm.instruments
    # sans groupement : tirages indépendants (graines dérivées de l'indice de piste)
    da = [n.start - round(n.start) for n in a.notes]
    db = [n.start - round(n.start) for n in b.notes]
    assert not np.allclose(da[:5], db[:5])


def test_grouped_cc_are_identical_on_every_track():
    pm = _sax_file()
    _run(pm, True)
    a, b = pm.instruments
    cc_a = [(c.number, c.value, round(c.time, 9)) for c in a.control_changes if c.number == 1]
    cc_b = [(c.number, c.value, round(c.time, 9)) for c in b.control_changes if c.number == 1]
    assert cc_a and cc_a == cc_b


def test_other_instruments_stay_independent():
    pm = _sax_file(extra_track=True)
    report = _run(pm, True)
    assert report.groups == [[0, 1]]
    assert 2 in report.enabled_tracks
    ten = [c for c in pm.instruments[2].control_changes if c.number == 1]
    alto = [c for c in pm.instruments[0].control_changes if c.number == 1]
    assert [c.value for c in ten][:20] != [c.value for c in alto][:20]


def test_keyswitches_of_one_member_stay_untouched():
    pm = _sax_file()
    keys = [(k * 4.0, k * 4.0 + 0.05, 24, 100) for k in range(5)]
    pm.instruments[1].notes.extend(pretty_midi.Note(velocity=v, pitch=p, start=s, end=e) for s, e, p, v in keys)
    cfg = {"default": {"group_same_instrument": True}, "tracks": {"1": {"exclude_below": 36}}}
    humanize_file(pm, DEFAULTS, cfg, 3)
    ks = [n for n in pm.instruments[1].notes if n.pitch == 24]
    assert [(n.start, n.end, n.velocity) for n in sorted(ks, key=lambda n: n.start)] == \
        [(s, e, v) for s, e, p, v in keys]


def test_disabled_member_is_left_out_and_warning_on_diverging_settings():
    pm = _sax_file()
    cfg = {"default": {"group_same_instrument": True}, "tracks": {"1": {"timing_std_ms": 30}}}
    report = HumanizeReport()
    humanize_file(pm, DEFAULTS, cfg, 3, report=report)
    assert any("piste 1" in w for w in report.group_warnings)
    # piste 1 désactivée : seule la piste 0 est humanisée, sans groupe
    pm2 = _sax_file()
    report2 = HumanizeReport()
    humanize_file(pm2, DEFAULTS, {"default": {"group_same_instrument": True},
                                  "tracks": {"1": {"enabled": False}}}, 3, report=report2)
    assert report2.groups == [] and report2.enabled_tracks == [0]
    assert [(n.start, n.velocity) for n in pm2.instruments[1].notes] == \
        [(n.start, n.velocity) for n in _sax_file().instruments[1].notes]


def test_option_off_changes_nothing():
    """Case décochée : résultat identique au comportement d'avant (non-régression)."""
    a, b = _sax_file(), _sax_file()
    humanize_file(a, DEFAULTS, {"default": {}, "tracks": {}}, 11)
    humanize_file(b, DEFAULTS, {"default": {"group_same_instrument": False}, "tracks": {}}, 11)
    for ia, ib in zip(a.instruments, b.instruments):
        assert [(n.start, n.end, n.velocity) for n in ia.notes] == [(n.start, n.end, n.velocity) for n in ib.notes]


def test_deterministic_with_seed():
    a, b = _sax_file(), _sax_file()
    _run(a, True, seed=5)
    _run(b, True, seed=5)
    assert [n.velocity for n in a.instruments[0].notes] == [n.velocity for n in b.instruments[0].notes]


# --- API -----------------------------------------------------------------------

def test_api_reports_groups_and_applies_them(router_client):
    import io
    from suite.humanizer.api import create_router

    client = router_client(create_router)
    buf = io.BytesIO()
    _sax_file(extra_track=True).write(buf)
    up = client.post("/api/humanizer/upload", files={"file": ("sax.mid", buf.getvalue(), "audio/midi")})
    assert up.status_code == 200, up.text
    assert up.json()["groupes"] == [{"nom": "Sax alto", "pistes": [0, 1]}]

    off = client.post("/api/humanizer/humanize", json={"config": {}, "seed": 4}).json()
    assert off["groupes_appliques"] == []
    on = client.post("/api/humanizer/humanize", json={
        "config": {"default": {"group_same_instrument": True}}, "seed": 4}).json()
    assert on["groupes_appliques"] == [{"nom": "Sax alto", "pistes": [0, 1]}]


# --- CC identiques jusqu'au fichier final ------------------------------------------

def test_sanitize_keeps_group_cc_identical_when_tracks_end_at_different_times():
    """Le nettoyage des CC coupe la queue des courbes après la dernière note : pour un groupe,
    cette limite est celle du groupe, sinon les courbes redeviennent différentes."""
    from suite.humanizer.midi_io import sanitize_for_daw

    short = track("Sax alto Legato", [(k * 1.0, k * 1.0 + 1.0, 60 + k % 5, 80) for k in range(0, 10)])
    long_ = track("Sax alto Staccato", [(k * 1.0, k * 1.0 + 0.2, 62, 80) for k in range(0, 60)])
    curve = [(1, 40 + (k * 7) % 50, k * 0.5) for k in range(0, 100)]
    for t in (short, long_):
        t.control_changes = [pretty_midi.ControlChange(n, v, tm) for n, v, tm in curve]
    pm = pm_of(short, long_)
    sanitize_for_daw(pm, {0: {1}, 1: {1}}, [[0, 1]])
    a, b = ([(c.time, c.value) for c in t.control_changes] for t in pm.instruments)
    assert a == b
    # sans groupe : limites propres à chaque piste, donc courbes differentes
    pm2 = pm_of(track("A", [(k * 1.0, k * 1.0 + 1.0, 60, 80) for k in range(10)], cc=curve),
                track("B", [(k * 1.0, k * 1.0 + 0.2, 62, 80) for k in range(60)], cc=curve))
    sanitize_for_daw(pm2, {0: {1}, 1: {1}})
    assert len(pm2.instruments[0].control_changes) != len(pm2.instruments[1].control_changes)


def test_group_cc_identical_in_final_file_through_api(router_client):
    import base64, io
    from suite.humanizer.api import create_router

    client = router_client(create_router)
    buf = io.BytesIO()
    _sax_file().write(buf)
    client.post("/api/humanizer/upload", files={"file": ("sax.mid", buf.getvalue(), "audio/midi")})
    r = client.post("/api/humanizer/humanize", json={"config": {"default": {"group_same_instrument": True}}, "seed": 2}).json()
    pm = pretty_midi.PrettyMIDI(io.BytesIO(base64.b64decode(r["midi_b64"])))
    a, b = ([(round(c.time, 4), c.value) for c in t.control_changes if c.number == 1] for t in pm.instruments)
    assert a and a == b


def test_warning_when_existing_group_cc_differ():
    pm = _sax_file()
    pm.instruments[0].control_changes = [pretty_midi.ControlChange(1, 60, 0.0), pretty_midi.ControlChange(1, 90, 5.0)]
    pm.instruments[1].control_changes = [pretty_midi.ControlChange(1, 70, 0.0)]
    report = _run(pm, True)
    assert any("CC1" in w and "Toujours" in w for w in report.group_warnings)
    # mode « toujours » : régénérés à l'identique, plus d'avertissement
    pm2 = _sax_file()
    pm2.instruments[0].control_changes = [pretty_midi.ControlChange(1, 60, 0.0)]
    report2 = _run(pm2, True, generate_cc_mode="always")
    assert not any("CC1" in w for w in report2.group_warnings)
    a, b = ([(c.time, c.value) for c in t.control_changes if c.number == 1] for t in pm2.instruments)
    assert a and a == b


def test_existing_group_controllers_share_the_same_delta():
    from suite.humanizer.humanize_midi import humanize_group_cc

    a, b = _sax_file().instruments
    for member, base in [(a, 50), (b, 70)]:
        member.control_changes = [pretty_midi.ControlChange(11, base, i * 0.3) for i in range(10)]
        member.control_changes.append(pretty_midi.ControlChange(7, 127, 0))

    params = {**DEFAULTS, "humanize_cc": [11, 64], "cc_std": 5}
    assert humanize_group_cc([a, b], params, np.random.default_rng(42)) == {11}
    assert a.control_changes[-1].value == b.control_changes[-1].value == 127
    assert len({c.value for c in a.control_changes[:-1]}) > 1
    assert all(y.value - x.value == 20 for x, y in zip(a.control_changes[:-1], b.control_changes[:-1]))
