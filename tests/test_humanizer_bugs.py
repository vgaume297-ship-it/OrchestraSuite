"""Un test par défaut corrigé lors du portage du Humanizer v4 (audit)."""

from __future__ import annotations

import copy
import io
import json
import time

import mido
import numpy as np
import pretty_midi
import pytest

from suite.humanizer import humanize_midi as E
from suite.humanizer.drift import build_drift_curve
from suite.humanizer.llm_advisor import parse_ai_response
from suite.humanizer.midi_io import (
    capture_original,
    display_name,
    sanitize_for_daw,
    write_midi,
    write_mido,
    write_surgical,
)
from suite.humanizer.param_spec import DEFAULTS, sanitize_block
from test_humanizer_utils import build_midi, load, messages, note_counts

QUIET = {"velocity_std": 0.0, "accent_strength": 0.0, "timing_std_ms": 0.0,
         "ensemble_coherence": 0.0, "drift_amount": 0.0, "swing": 0.0}


def _pm(notes, tempo=120.0, name="Piano"):
    pm = pretty_midi.PrettyMIDI(initial_tempo=tempo)
    inst = pretty_midi.Instrument(program=0, name=name)
    for vel, pitch, s, e in notes:
        inst.notes.append(pretty_midi.Note(vel, pitch, s, e))
    pm.instruments.append(inst)
    return pm


def _two_tracks():
    pm = pretty_midi.PrettyMIDI(initial_tempo=120)
    for k in range(2):
        inst = pretty_midi.Instrument(program=0, name=f"T{k}")
        for i in range(24):
            inst.notes.append(pretty_midi.Note(80, 60 + i % 5, i * 0.5, i * 0.5 + 0.3))
        pm.instruments.append(inst)
    return pm


# --- P1 : modèle default + surcharges par piste ---------------------------------

def test_track_block_overrides_only_its_keys():
    pm = _two_tracks()
    before = [[n.velocity for n in i.notes] for i in pm.instruments]
    config = {"default": dict(QUIET), "tracks": {"1": {"velocity_std": 12.0}}}
    E.humanize_file(pm, DEFAULTS, config, 3)
    after = [[n.velocity for n in i.notes] for i in pm.instruments]
    assert after[0] == before[0]          # piste 0 : réglages globaux (aucune variation)
    assert after[1] != before[1]          # piste 1 : sa seule surcharge s'applique
    starts = [n.start for n in pm.instruments[1].notes]
    assert starts == [i * 0.5 for i in range(24)]  # timing global (0 ms) conservé sur la piste 1


def test_resolve_track_config_order():
    config = {"default": {"velocity_std": 3.0, "timing_std_ms": 4.0},
              "tracks": {"drums": {"timing_std_ms": 1.0}, "2": {"velocity_std": 9.0}}}
    cfg = E.resolve_track_config(DEFAULTS, config, 2, "Kick", True)
    assert cfg["velocity_std"] == 9.0 and cfg["timing_std_ms"] == 1.0
    cfg0 = E.resolve_track_config(DEFAULTS, config, 0, "Violin", False)
    assert cfg0["velocity_std"] == 3.0 and cfg0["timing_std_ms"] == 4.0


def test_global_only_keys_ignored_in_track_blocks():
    clean, fixes = sanitize_block({"tracks": {"0": {"drift_step_ms": 50, "velocity_std": 2}}})
    assert clean["tracks"]["0"] == {"velocity_std": 2.0}
    assert any("drift_step_ms" in f for f in fixes)


# --- P1 : dérive et souffle commun lus dans config["default"] -------------------

def test_drift_read_from_config_default():
    def run(amount):
        pm = _two_tracks()
        E.humanize_file(pm, DEFAULTS, {"default": {**QUIET, "drift_amount": amount, "drift_seed": 5}}, 1)
        return np.array([n.start for n in pm.instruments[0].notes])
    shift = np.abs(run(30.0) - run(0.0))
    assert shift.max() > 0.003
    assert shift.max() <= 0.030 + 1e-9


def test_drift_is_common_to_all_tracks():
    pm = _two_tracks()
    E.humanize_file(pm, DEFAULTS, {"default": {**QUIET, "drift_amount": 20.0}}, 9)
    a = [n.start for n in pm.instruments[0].notes]
    b = [n.start for n in pm.instruments[1].notes]
    assert np.allclose(a, b)


def test_ensemble_phrase_read_from_config_default():
    def run(phrase):
        pm = _two_tracks()
        cfg = {**QUIET, "velocity_std": 10.0, "ensemble_coherence": 1.0, "ensemble_phrase_seconds": phrase}
        E.humanize_file(pm, DEFAULTS, {"default": cfg}, 4)
        return [n.velocity for n in pm.instruments[0].notes]
    assert run(2.0) != run(60.0)


# --- P1 : lissage de vélocité ----------------------------------------------------

def test_velocity_std_zero_preserves_written_dynamics():
    notes = [(30 if i % 2 else 110, 60, i * 0.25, i * 0.25 + 0.2) for i in range(64)]
    pm = _pm(notes)
    E.humanize_file(pm, DEFAULTS, {"default": QUIET}, 1)
    assert [n.velocity for n in pm.instruments[0].notes] == [v for v, *_ in notes]


def test_velocity_smoothing_keeps_accents():
    notes = [(30 if i % 2 else 110, 60, i * 0.25, i * 0.25 + 0.2) for i in range(64)]
    pm = _pm(notes)
    E.humanize_file(pm, DEFAULTS, {"default": {**QUIET, "velocity_std": 4.0}}, 1)
    vels = [n.velocity for n in pm.instruments[0].notes]
    loud = np.mean(vels[0::2])
    soft = np.mean(vels[1::2])
    assert loud - soft > 60  # l'écart écrit (80) reste ; v4 le réduisait à quelques unités


# --- P1 : boost legato du CC généré ----------------------------------------------

def _inst_with_ccs():
    inst = pretty_midi.Instrument(program=0, name="Strings")
    for i in range(10):
        inst.notes.append(pretty_midi.Note(80, 60, i * 1.0, i * 1.0 + 0.99))
    inst.control_changes += [pretty_midi.ControlChange(64, 0, 0.5), pretty_midi.ControlChange(64, 127, 2.0),
                             pretty_midi.ControlChange(64, 0, 4.0), pretty_midi.ControlChange(7, 20, 3.0)]
    return inst


def test_generate_cc_touches_only_generated_lanes():
    """Seuls les CC demandés sont régénérés : les autres CC de la piste sont intacts."""
    inst = _inst_with_ccs()
    cfg = {**DEFAULTS, "generate_cc": [1]}
    generated = E.generate_instrument_cc(inst, cfg, np.random.default_rng(1))
    assert generated == {1}
    others = [(c.number, c.value) for c in inst.control_changes if c.number != 1]
    assert others == [(64, 0), (64, 127), (7, 20), (64, 0)]


def test_generation_skipped_leaves_existing_cc_untouched():
    """« Seul s'il manque » + CC1 déjà écrit : aucune courbe n'est produite ni modifiée."""
    inst = _inst_with_ccs()
    inst.control_changes.append(pretty_midi.ControlChange(1, 10, 1.0))
    snapshot = [(c.number, c.value, c.time) for c in inst.control_changes]
    generated = E.generate_instrument_cc(inst, {**DEFAULTS, "generate_cc": [1]}, np.random.default_rng(1))
    assert generated == set()
    assert [(c.number, c.value, c.time) for c in inst.control_changes] == snapshot


def test_legato_phrase_low_cc1_not_raised():
    """Le plancher CC1 des phrases legato est supprimé : une phrase liée à CC1
    bas n'est plus relevée (elle l'était à max(45, 90 % du niveau central)).

    Notes qui se touchent (écart 10 ms < legato_gap_threshold_ms 60 ms) forment
    une phrase ; amplitude nulle → courbe strictement égale au niveau central
    (41, au-dessus du plancher bas GENERATED_CC_MIN = 40).
    """
    inst = _inst_with_ccs()
    cfg = {**DEFAULTS, "generate_cc": [1], "generate_cc_base": 41.0, "generate_cc_range": 0.0}
    generated = E.generate_instrument_cc(inst, cfg, np.random.default_rng(1))
    assert generated == {1}
    values = [c.value for c in inst.control_changes if c.number == 1]
    assert values, "la courbe CC1 doit être générée"
    # avant : np.maximum(values, max(45, int(41 * 0.9))) → tout à 45 dans la phrase
    assert set(values) == {41}


# --- P1 : nettoyage des CC (sanitize_for_daw) -------------------------------------

def test_sanitize_keeps_protected_and_final_values():
    pm = pretty_midi.PrettyMIDI()
    inst = pretty_midi.Instrument(0, name="A")
    inst.notes.append(pretty_midi.Note(80, 60, 0.0, 1.0))
    for k in range(40):  # CC11 jusqu'à 10 s, bien après la dernière note
        inst.control_changes.append(pretty_midi.ControlChange(11, 40 + k, k * 0.25))
    inst.control_changes += [pretty_midi.ControlChange(64, 127, 0.5), pretty_midi.ControlChange(64, 0, 9.0),
                             pretty_midi.ControlChange(121, 0, 9.5)]
    cc_only = pretty_midi.Instrument(0, name="CC seulement")
    cc_only.control_changes = [pretty_midi.ControlChange(1, v, t) for t, v in [(0, 10), (5, 20), (9, 30)]]
    pm.instruments += [inst, cc_only]
    sanitize_for_daw(pm)
    lane11 = sorted((c for c in inst.control_changes if c.number == 11), key=lambda c: c.time)
    assert lane11[-1].value == 79 and lane11[-1].time == pytest.approx(9.75)  # valeur finale conservée
    assert all(c.time <= 3.0 for c in lane11[:-1])
    assert [(c.number, c.value) for c in inst.control_changes if c.number in (64, 121)] == [(64, 127), (64, 0), (121, 0)]
    assert len(cc_only.control_changes) == 3  # piste sans note : intacte


def test_sanitize_skips_disabled_tracks_via_lanes():
    pm = pretty_midi.PrettyMIDI()
    insts = []
    for _ in range(2):
        inst = pretty_midi.Instrument(0)
        inst.notes.append(pretty_midi.Note(80, 60, 0.0, 10.0))
        inst.control_changes = [pretty_midi.ControlChange(1, 64, k * 0.1) for k in range(50)]
        insts.append(inst)
    pm.instruments += insts
    removed = sanitize_for_daw(pm, {1: {1}})
    assert len(insts[0].control_changes) == 50
    assert removed > 0 and len(insts[1].control_changes) < 50


# --- P2 : swing sur la vraie carte de tempo, unité en noires -----------------------

@pytest.mark.parametrize("tempo", [60.0, 150.0])
def test_swing_uses_real_tempo(tempo):
    beat = 60.0 / tempo
    notes = [(80, 60, i * beat / 2, i * beat / 2 + beat / 4) for i in range(16)]  # croches
    pm = _pm(notes, tempo=tempo)
    cfg = {**QUIET, "swing": 1.0, "swing_unit": 0.5, "swing_ratio": 2.0, "preserve_legato": False}
    E.humanize_file(pm, DEFAULTS, {"default": cfg}, 1)
    shifts = [n.start - s for n, (_, _, s, _) in zip(pm.instruments[0].notes, notes)]
    assert all(abs(x) < 1e-9 for x in shifts[0::2])                       # temps : inchangés
    assert all(abs(x - (beat / 2) / 3) < 1e-6 for x in shifts[1::2])       # contretemps : 1/3 de croche


def test_swing_zero_no_change():
    notes = [(80, 60, i * 0.25, i * 0.25 + 0.2) for i in range(16)]
    pm = _pm(notes)
    E.humanize_file(pm, DEFAULTS, {"default": {**QUIET, "swing": 0.0, "swing_ratio": 3.0}}, 1)
    assert [n.start for n in pm.instruments[0].notes] == [s for _, _, s, _ in notes]


def test_swing_follows_tempo_change():
    data = build_midi([(1, 0, 60, k * 240, k * 240 + 100, 80) for k in range(16)], tempo_bpm=60.0,
                      extra_meta=[mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(120), time=1920)])
    pm = load(data)
    before = [n.start for n in pm.instruments[0].notes]
    E.humanize_file(pm, DEFAULTS, {"default": {**QUIET, "swing": 1.0, "swing_unit": 0.5,
                                               "preserve_legato": False}}, 1)
    shifts = [n.start - b for n, b in zip(pm.instruments[0].notes, before)]
    assert shifts[1] == pytest.approx(0.5 / 3)    # 60 BPM : croche = 0.5 s
    assert shifts[9] == pytest.approx(0.25 / 3)   # 120 BPM après le tick 1920


# --- P2 : tempo issu de la carte, pas de estimate_tempo ----------------------------

def test_estimate_tempo_never_called(monkeypatch):
    def boom(self, *a, **k):
        raise AssertionError("estimate_tempo ne doit plus être utilisé")
    monkeypatch.setattr(pretty_midi.PrettyMIDI, "estimate_tempo", boom)
    pm = _two_tracks()
    E.humanize_file(pm, DEFAULTS, {"default": {"swing": 0.5, "drift_amount": 10.0}}, 1)


def test_drift_step_in_seconds_and_vectorized():
    curve = build_drift_curve(600.0, 0, 0.02, seed=3, step_s=0.5)
    t0 = time.perf_counter()
    values = curve(np.linspace(0, 600, 100_000))
    assert time.perf_counter() - t0 < 0.5
    assert np.abs(values).max() <= 0.02 + 1e-12
    assert isinstance(curve(1.0), float)


# --- P2 : phrases non dessinées ---------------------------------------------------

def test_undrawn_phrases_leave_notes_untouched():
    notes = [(100, 60, i * 1.0, i * 1.0 + 0.5) for i in range(12)]
    pm = _pm(notes)
    curve = [[{"x": 0, "y": 20}, {"x": 1, "y": 20}], []]
    E.humanize_file(pm, DEFAULTS, {"default": {**QUIET, "curve_target_strength": 1.0,
                                               "curve_residual_noise_std": 0.0,
                                               "ensemble_phrase_seconds": 6.0}}, 1, curve_data=curve)
    vels = [n.velocity for n in pm.instruments[0].notes]
    assert vels[:6] == [20] * 6 and vels[6:] == [100] * 6


def test_curve_points_validated():
    curves, fixes = E.sanitize_curve_data([[{"x": 2, "y": 500}, {"y": 3}, {"x": -1, "y": 0}, "bad"], None, 5])
    assert curves[0] == [{"x": 0.0, "y": 1.0}, {"x": 1.0, "y": 127.0}]
    assert curves[1] == [] and curves[2] == []
    assert fixes
    assert E.sanitize_curve_data([[{"z": 1}]])[0] is None


# --- P2 : suggestions du LLM ------------------------------------------------------

def test_llm_injected_cc_is_if_missing():
    raw = json.dumps({"analyse": "ok", "suggestions": [
        {"nom": "Sobre", "description": "d", "parametres": {"default": {"velocity_std": 5}}},
        {"nom": "Autre", "description": "d", "parametres": {"default": {"generate_cc": [11], "generate_cc_mode": "always"}}},
    ]})
    analyse, sugg, fixes = parse_ai_response(raw, 3)
    assert sugg[0]["parametres"]["default"]["generate_cc"] == [1]
    assert sugg[0]["parametres"]["default"]["generate_cc_mode"] == "if_missing"
    assert sugg[1]["parametres"]["default"]["generate_cc_mode"] == "always"  # choix explicite respecté


# --- P2 : écriture chirurgicale ----------------------------------------------------

def test_surgical_multichannel_track_and_empty_track():
    notes = [(1, 0, 60, k * 480, k * 480 + 200, 80) for k in range(8)]
    notes += [(1, 1, 64, k * 480, k * 480 + 200, 70) for k in range(8)]   # 2e canal dans la même piste
    notes += [(3, 2, 67, k * 240, k * 240 + 100, 90) for k in range(8)]   # la piste 2 est vide
    data = build_midi(notes, n_tracks=3, ccs=[(1, 1, 7, 100, 0)])
    pm = load(data)
    assert len(pm.instruments) == 3
    orig = capture_original(pm)
    report = E.HumanizeReport()
    E.humanize_file(pm, DEFAULTS, {"default": {"generate_cc": [11]}}, 2, report=report)
    res = write_midi(data, pm, orig)
    assert res.writer == "surgical", res.detail
    out = mido.MidiFile(file=io.BytesIO(res.data))
    assert len(out.tracks) == 4
    chans = {(m.type, m.channel) for m in out.tracks[1] if hasattr(m, "channel")}
    assert ("note_on", 0) in chans and ("note_on", 1) in chans
    cc11 = {m.channel for t in out.tracks for m in t if m.type == "control_change" and m.control == 11}
    assert cc11 == {0, 1, 2}  # chaque CC généré sur le canal de son instrument
    cc7 = [m for m in out.tracks[1] if m.type == "control_change" and m.control == 7]
    assert len(cc7) == 1 and cc7[0].channel == 1
    re_pm = load(res.data)
    assert note_counts(re_pm) == note_counts(load(data))
    for a, b in zip(re_pm.instruments, pm.instruments):
        xa = sorted((n.start, n.velocity) for n in a.notes)
        xb = sorted((n.start, n.velocity) for n in b.notes)
        assert [v for _, v in xa] == [v for _, v in xb]
        assert np.allclose([t for t, _ in xa], [t for t, _ in xb], atol=0.002)  # quantification au tick


def test_surgical_shared_note_off():
    """Deux notes superposées de même hauteur fermées par un seul note_off (cas du fichier réel)."""
    mid = mido.MidiFile(type=1, ticks_per_beat=480)
    mid.tracks.append(mido.MidiTrack([mido.MetaMessage("set_tempo", tempo=500000)]))
    tr = mido.MidiTrack([
        mido.Message("note_on", note=60, velocity=80, time=0),
        mido.Message("note_on", note=60, velocity=90, time=240),
        mido.Message("note_off", note=60, velocity=0, time=240),
        mido.Message("note_on", note=62, velocity=70, time=0),
        mido.Message("note_off", note=62, velocity=0, time=480),
    ])
    mid.tracks.append(tr)
    buf = io.BytesIO()
    mid.save(file=buf)
    data = buf.getvalue()
    pm = load(data)
    assert note_counts(pm) == [3]
    orig = capture_original(pm)
    E.humanize_file(pm, DEFAULTS, None, 5)
    res = write_midi(data, pm, orig)
    assert res.writer == "surgical", res.detail
    assert note_counts(load(res.data)) == [3]


def test_unmodified_tracks_keep_their_events():
    data = build_midi([(1, 0, 60, k * 480, k * 480 + 200, 80) for k in range(8)]
                      + [(2, 1, 62, k * 480, k * 480 + 200, 80) for k in range(8)], n_tracks=2)
    pm = load(data)
    orig = capture_original(pm)
    E.humanize_file(pm, DEFAULTS, {"tracks": {"0": {"enabled": False}}}, 5)
    res = write_midi(data, pm, orig)
    assert res.writer == "surgical"
    before, after = messages(data), messages(res.data)
    assert after[0] == before[0] and after[1] == before[1]
    assert after[2] != before[2]


def test_fallback_when_pairing_unverifiable():
    data = build_midi([(1, 0, 60, k * 480, k * 480 + 200, 80) for k in range(8)])
    pm = load(data)
    orig = capture_original(pm)
    pm.instruments[0].notes.pop()  # incohérence volontaire
    with pytest.raises(Exception):
        write_surgical(data, pm, orig)
    res = write_midi(data, pm, orig)
    assert res.writer == "fallback" and res.detail
    assert note_counts(load(res.data)) == [7]


# --- P2 : écrivain de repli --------------------------------------------------------

def test_fallback_writer_keeps_tempo_bends_keysig_and_order():
    pm = pretty_midi.PrettyMIDI(initial_tempo=73.0)
    pm.key_signature_changes.append(pretty_midi.KeySignature(4, 0.0))
    inst = pretty_midi.Instrument(0, name="Lead")
    inst.notes += [pretty_midi.Note(80, 60, 0.0, 0.5), pretty_midi.Note(81, 60, 0.5, 1.0)]
    inst.pitch_bends += [pretty_midi.PitchBend(1000, 0.25), pretty_midi.PitchBend(0, 0.75)]
    pm.instruments.append(inst)
    data = write_mido(pm, ticks_per_beat=pm.resolution)
    re_pm = load(data)
    assert re_pm.get_tempo_changes()[1][0] == pytest.approx(73.0, abs=0.01)
    assert [b.pitch for b in re_pm.instruments[0].pitch_bends] == [1000, 0]
    assert [k.key_number for k in re_pm.key_signature_changes] == [4]
    assert len(re_pm.instruments[0].notes) == 2
    track = mido.MidiFile(file=io.BytesIO(data)).tracks[1]
    kinds = [m.type for m in track if m.type in ("note_on", "note_off")]
    assert kinds == ["note_on", "note_off", "note_on", "note_off"]


# --- P2 : statistiques ---------------------------------------------------------------

def test_stats_count_only_processed_notes():
    pm = _two_tracks()
    orig = capture_original(pm)
    report = E.HumanizeReport()
    config = {"default": {"exclude_below": 62}, "tracks": {"1": {"enabled": False}}}
    E.humanize_file(pm, DEFAULTS, config, 8, report=report)
    stats = E.summarize_changes(orig.values_by_id(), report)
    expected = sum(1 for n in pm.instruments[0].notes if n.pitch >= 62)
    assert stats["pistes_traitees"] == 1
    assert stats["notes_traitees"] == expected
    assert stats["notes_modifiees"] <= expected


# --- P3 : performance ----------------------------------------------------------------

def test_generate_cc_performance_8000_notes():
    inst = pretty_midi.Instrument(0, name="Dense")
    rng = np.random.default_rng(0)
    for i in range(8000):
        s = i * 0.05
        inst.notes.append(pretty_midi.Note(80, int(rng.integers(40, 80)), s, s + float(rng.uniform(0.03, 1.5))))
    cfg = {**DEFAULTS, "generate_cc": [1, 11]}
    t0 = time.perf_counter()
    E.generate_instrument_cc(inst, cfg, np.random.default_rng(1))
    elapsed = time.perf_counter() - t0
    assert elapsed < 1.5, f"{elapsed:.2f} s (objectif < 0.3 s)"
    assert len(inst.control_changes) > 0


def test_humanize_notes_performance_8000_notes():
    pm = _pm([(80, 60 + i % 12, i * 0.05, i * 0.05 + 0.04) for i in range(8000)])
    t0 = time.perf_counter()
    E.humanize_file(pm, DEFAULTS, {"default": {"generate_cc": [1]}}, 1)
    assert time.perf_counter() - t0 < 2.0


# --- Affichage des noms ------------------------------------------------------------

def test_display_name_fixes_mojibake_only():
    assert display_name("GÃ¼iro") == "Güiro"
    assert display_name("Güiro") == "Güiro"     # vrai latin-1 : inchangé
    assert display_name("Horns") == "Horns"
    assert display_name("") == ""


def test_config_sanitize_is_not_shared():
    config, _ = sanitize_block({"default": {"velocity_std": 3}, "tracks": {"0": {"enabled": True}}})
    snapshot = copy.deepcopy(config)
    pm = _two_tracks()
    E.humanize_file(pm, DEFAULTS, config, 1)
    assert config == snapshot
