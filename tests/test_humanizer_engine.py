"""Tests unitaires pour le moteur d'humanisation."""
import numpy as np
import pretty_midi


from suite.humanizer.humanize_midi import (
    smoothed_random_walk,
    metric_accent,
    resolve_track_config,
    humanize_instrument_notes,
    humanize_instrument_cc,
    humanize_file,
)
from suite.humanizer.param_spec import DEFAULTS, coerce_one, sanitize_block


class TestSmoothedRandomWalk:
    def test_empty(self):
        rng = np.random.default_rng(42)
        result = smoothed_random_walk(0, 0.5, 1.0, rng)
        assert len(result) == 0

    def test_length(self):
        rng = np.random.default_rng(42)
        result = smoothed_random_walk(100, 0.5, 5.0, rng)
        assert len(result) == 100

    def test_centered_near_zero(self):
        rng = np.random.default_rng(42)
        result = smoothed_random_walk(10000, 0.5, 5.0, rng)
        assert abs(result.mean()) < 0.5

    def test_std_approx(self):
        rng = np.random.default_rng(42)
        result = smoothed_random_walk(10000, 0.5, 5.0, rng)
        assert abs(result.std() - 5.0) < 0.5

    def test_smoothness_correlation(self):
        rng = np.random.default_rng(42)
        high_smooth = smoothed_random_walk(1000, 0.9, 1.0, rng)
        rng2 = np.random.default_rng(42)
        low_smooth = smoothed_random_walk(1000, 0.1, 1.0, rng2)
        # high smoothness = more correlation between neighbors
        corr_high = np.corrcoef(high_smooth[:-1], high_smooth[1:])[0, 1]
        corr_low = np.corrcoef(low_smooth[:-1], low_smooth[1:])[0, 1]
        assert corr_high > corr_low


class TestMetricAccent:
    def test_zero_period(self):
        assert metric_accent(1.0, 0, 10) == 0.0

    def test_zero_strength(self):
        assert metric_accent(1.0, 0.5, 0) == 0.0

    def test_peak_at_downbeat(self):
        result = metric_accent(0.0, 0.5, 10)
        assert result == 10.0

    def test_symmetry(self):
        a = metric_accent(0.1, 0.5, 10)
        b = metric_accent(0.4, 0.5, 10)
        assert abs(a - b) < 1e-10


class TestResolveTrackConfig:
    def test_no_config(self):
        cfg = resolve_track_config(DEFAULTS, None, 0, "Violin", False)
        assert cfg["velocity_std"] == DEFAULTS["velocity_std"]

    def test_default_override(self):
        config = {"default": {"velocity_std": 15.0}}
        cfg = resolve_track_config(DEFAULTS, config, 0, "Violin", False)
        assert cfg["velocity_std"] == 15.0

    def test_track_by_index(self):
        config = {"default": {}, "tracks": {"0": {"velocity_std": 20.0}}}
        cfg = resolve_track_config(DEFAULTS, config, 0, "Violin", False)
        assert cfg["velocity_std"] == 20.0

    def test_track_by_name(self):
        config = {"default": {}, "tracks": {"Cello": {"timing_std_ms": 5.0}}}
        cfg = resolve_track_config(DEFAULTS, config, 0, "Cello Solo", False)
        assert cfg["timing_std_ms"] == 5.0

    def test_drums_key(self):
        config = {"default": {}, "tracks": {"drums": {"velocity_std": 3.0}}}
        cfg = resolve_track_config(DEFAULTS, config, 0, "Kick", True)
        assert cfg["velocity_std"] == 3.0


class TestHumanizeNotes:
    def _make_inst(self, n_notes=10):
        inst = pretty_midi.Instrument(program=0, name="Test")
        for i in range(n_notes):
            inst.notes.append(pretty_midi.Note(velocity=80, pitch=60 + i % 12, start=i * 0.5, end=i * 0.5 + 0.4))
        return inst

    def test_notes_modified(self):
        inst = self._make_inst(20)
        original_vels = [n.velocity for n in inst.notes]
        rng = np.random.default_rng(42)
        cfg = dict(DEFAULTS)
        humanize_instrument_notes(inst, cfg, rng)
        new_vels = [n.velocity for n in inst.notes]
        assert new_vels != original_vels

    def test_velocity_range(self):
        inst = self._make_inst(50)
        rng = np.random.default_rng(42)
        cfg = dict(DEFAULTS)
        humanize_instrument_notes(inst, cfg, rng)
        for n in inst.notes:
            assert 1 <= n.velocity <= 127

    def test_excluded_notes_unchanged(self):
        inst = self._make_inst(20)
        original = {i: (n.velocity, n.start) for i, n in enumerate(inst.notes)}
        rng = np.random.default_rng(42)
        cfg = dict(DEFAULTS)
        cfg["exclude_below"] = 62
        humanize_instrument_notes(inst, cfg, rng)
        for i, n in enumerate(inst.notes):
            if n.pitch < 62:
                assert n.velocity == original[i][0]


class TestCoerceOne:
    def test_bool_true(self):
        assert coerce_one(("bool",), "vrai") is True
        assert coerce_one(("bool",), True) is True
        assert coerce_one(("bool",), "1") is True

    def test_bool_false(self):
        assert coerce_one(("bool",), "faux") is False
        assert coerce_one(("bool",), False) is False

    def test_float_clamp(self):
        assert coerce_one(("float", 0, 40), 50) == 40
        assert coerce_one(("float", 0, 40), -5) == 0

    def test_enum_valid(self):
        assert coerce_one(("enum", {"add", "replace"}), "add") == "add"

    def test_enum_invalid(self):
        assert coerce_one(("enum", {"add", "replace"}), "invalid") is None

    def test_list_int(self):
        assert coerce_one(("list_int", 127), "1,11,64") == [1, 11, 64]

    def test_nullable_int_none(self):
        result = coerce_one(("nullable_int", 0, 127), None)
        from suite.humanizer.param_spec import _NULL
        assert result is _NULL


class TestSanitizeBlock:
    def test_unknown_keys_removed(self):
        block = {"default": {"unknown_key": 42, "velocity_std": 10}}
        clean, fixes = sanitize_block(block)
        assert "unknown_key" not in clean.get("default", {})
        assert "velocity_std" in clean.get("default", {})

    def test_invalid_track_index(self):
        block = {"tracks": {"99": {"velocity_std": 10}}}
        clean, fixes = sanitize_block(block, valid_track_indices={"0", "1"})
        assert "99" not in clean.get("tracks", {})


class TestHumanizeFile:
    def _make_pm(self):
        pm = pretty_midi.PrettyMIDI(resolution=480, initial_tempo=120)
        inst = pretty_midi.Instrument(program=0, name="Piano")
        for i in range(30):
            inst.notes.append(pretty_midi.Note(velocity=80, pitch=60 + i % 12, start=i * 0.5, end=i * 0.5 + 0.4))
        pm.instruments.append(inst)
        return pm

    def test_deterministic_with_seed(self):
        pm1 = self._make_pm()
        pm2 = self._make_pm()
        humanize_file(pm1, dict(DEFAULTS), None, 42)
        humanize_file(pm2, dict(DEFAULTS), None, 42)
        for n1, n2 in zip(pm1.instruments[0].notes, pm2.instruments[0].notes):
            assert abs(n1.velocity - n2.velocity) == 0
            assert abs(n1.start - n2.start) < 1e-10

    def test_different_seeds_differ(self):
        pm1 = self._make_pm()
        pm2 = self._make_pm()
        humanize_file(pm1, dict(DEFAULTS), None, 42)
        humanize_file(pm2, dict(DEFAULTS), None, 99)
        vels1 = [n.velocity for n in pm1.instruments[0].notes]
        vels2 = [n.velocity for n in pm2.instruments[0].notes]
        assert vels1 != vels2

def test_note_et_controleur_isoles_sans_variation():
    cfg = {**DEFAULTS, "timing_std_ms": 0, "drift_amount": 0, "swing": 0,
           "velocity_std": 0, "accent_strength": 0, "humanize_cc": [11], "cc_std": 0}
    for seed in range(12):
        instrument = pretty_midi.Instrument(40)
        note = pretty_midi.Note(80, 60, 2.0, 3.0)
        control = pretty_midi.ControlChange(11, 72, 1.0)
        instrument.notes.append(note)
        instrument.control_changes.append(control)
        rng = np.random.default_rng(seed)
        humanize_instrument_notes(instrument, cfg, rng)
        humanize_instrument_cc(instrument, cfg, rng)
        assert (note.start, note.end, note.velocity) == (2, 3, 80)
        assert (control.time, control.value) == (1, 72)
