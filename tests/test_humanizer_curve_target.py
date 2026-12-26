"""Tests pour le mécanisme curve_target (DeHumanizer-style)."""
import numpy as np
import pretty_midi


from suite.humanizer.humanize_midi import (
    humanize_file,
    build_curve_phrase_fn,
)
from suite.humanizer.param_spec import DEFAULTS


def _make_pm_with_notes(n_notes: int = 20, seed: int = 42) -> pretty_midi.PrettyMIDI:
    pm = pretty_midi.PrettyMIDI(initial_tempo=120)
    inst = pretty_midi.Instrument(program=0, name="Piano")
    rng = np.random.default_rng(seed)
    t = 0.0
    for _ in range(n_notes):
        pitch = int(rng.integers(60, 72))
        dur = float(rng.uniform(0.3, 0.8))
        vel = int(rng.integers(60, 100))
        inst.notes.append(pretty_midi.Note(vel, pitch, t, t + dur))
        t += dur + float(rng.uniform(0.05, 0.3))
    pm.instruments.append(inst)
    return pm


class TestCurveTargetNonRegression:
    """Vérifie que curve_target_strength=0 ne change rien au comportement V3."""

    def test_curve_strength_zero_no_effect(self):
        pm1 = _make_pm_with_notes(n_notes=30, seed=42)
        import copy
        pm2 = copy.deepcopy(pm1)

        cfg = dict(DEFAULTS)
        cfg["curve_target_strength"] = 0.0
        cfg["velocity_std"] = 8.0
        cfg["velocity_walk"] = 0.6
        humanize_file(pm1, cfg, None, 42)

        cfg2 = dict(DEFAULTS)
        cfg2["velocity_std"] = 8.0
        cfg2["velocity_walk"] = 0.6
        humanize_file(pm2, cfg2, None, 42)

        notes1 = sorted(pm1.instruments[0].notes, key=lambda n: (n.start, n.pitch))
        notes2 = sorted(pm2.instruments[0].notes, key=lambda n: (n.start, n.pitch))

        assert len(notes1) == len(notes2)
        for i, (n1, n2) in enumerate(zip(notes1, notes2)):
            assert abs(n1.start - n2.start) < 1e-9, f"Note {i} start diff"
            assert abs(n1.end - n2.end) < 1e-9, f"Note {i} end diff"
            assert n1.velocity == n2.velocity, f"Note {i} vel: {n1.velocity} vs {n2.velocity}"

    def test_curve_strength_zero_with_curve_data_no_effect(self):
        pm1 = _make_pm_with_notes(n_notes=30, seed=42)
        import copy
        pm2 = copy.deepcopy(pm1)

        curve = [[{"x": 0, "y": 20}, {"x": 1, "y": 120}]]

        cfg = dict(DEFAULTS)
        cfg["curve_target_strength"] = 0.0
        cfg["velocity_std"] = 8.0
        humanize_file(pm1, cfg, None, 42, curve_data=curve)

        cfg2 = dict(DEFAULTS)
        cfg2["velocity_std"] = 8.0
        humanize_file(pm2, cfg2, None, 42)

        notes1 = sorted(pm1.instruments[0].notes, key=lambda n: (n.start, n.pitch))
        notes2 = sorted(pm2.instruments[0].notes, key=lambda n: (n.start, n.pitch))

        for i, (n1, n2) in enumerate(zip(notes1, notes2)):
            assert n1.velocity == n2.velocity, f"Note {i} vel: {n1.velocity} vs {n2.velocity}"


class TestCurveTargetStrength:
    """Vérifie qu'à strength=1 une note atteint la cible de la courbe."""

    def test_strength_one_reaches_target(self):
        curve = [[{"x": 0, "y": 20}, {"x": 1, "y": 20}]]
        pm = _make_pm_with_notes(n_notes=5, seed=42)
        cfg = dict(DEFAULTS)
        cfg["curve_target_strength"] = 1.0
        cfg["curve_residual_noise_std"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["velocity_walk"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["timing_std_ms"] = 0.0
        cfg["swing"] = 0.0
        cfg["drift_amount"] = 0.0
        humanize_file(pm, cfg, None, 42, curve_data=curve)

        for note in pm.instruments[0].notes:
            assert note.velocity == 20, f"Expected 20, got {note.velocity}"

    def test_strength_one_high_target(self):
        curve = [[{"x": 0, "y": 120}, {"x": 1, "y": 120}]]
        pm = _make_pm_with_notes(n_notes=5, seed=42)
        cfg = dict(DEFAULTS)
        cfg["curve_target_strength"] = 1.0
        cfg["curve_residual_noise_std"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["velocity_walk"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["timing_std_ms"] = 0.0
        cfg["swing"] = 0.0
        cfg["drift_amount"] = 0.0
        humanize_file(pm, cfg, None, 42, curve_data=curve)

        for note in pm.instruments[0].notes:
            assert note.velocity == 120, f"Expected 120, got {note.velocity}"

    def test_strength_half_blends(self):
        curve = [[{"x": 0, "y": 50}, {"x": 1, "y": 50}]]
        pm = _make_pm_with_notes(n_notes=5, seed=42)

        cfg = dict(DEFAULTS)
        cfg["curve_target_strength"] = 0.5
        cfg["curve_residual_noise_std"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["velocity_walk"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["timing_std_ms"] = 0.0
        cfg["swing"] = 0.0
        cfg["drift_amount"] = 0.0
        cfg["ensemble_coherence"] = 0.0
        humanize_file(pm, cfg, None, 42, curve_data=curve)

        for note in pm.instruments[0].notes:
            # Avec strength=0.5 et target=50, les notes doivent se rapprocher de 50
            assert 45 <= note.velocity <= 95, f"Expected velocity near 50-90 range, got {note.velocity}"


class TestCurvePhraseFn:
    """Tests unitaires pour build_curve_phrase_fn."""

    def test_flat_curve(self):
        pts = [{"x": 0, "y": 64}, {"x": 1, "y": 64}]
        fn = build_curve_phrase_fn([pts], 6.0, 12.0)
        assert fn is not None
        assert fn(0.0) == 64.0
        assert fn(3.0) == 64.0
        assert fn(6.0) is None  # phrase 2 non dessinée

    def test_rising_curve(self):
        pts = [{"x": 0, "y": 20}, {"x": 1, "y": 120}]
        fn = build_curve_phrase_fn([pts], 6.0, 6.0)
        assert fn is not None
        assert fn(0.0) == 20.0
        # t=5.9 is at local_t = 5.9/6.0 ≈ 0.983, close to endpoint
        val_end = fn(5.9)
        assert abs(val_end - 120.0) < 3, f"Expected ~120, got {val_end}"
        mid = fn(3.0)
        assert 65 < mid < 75, f"Expected ~70, got {mid}"

    def test_empty_curve_returns_none(self):
        fn = build_curve_phrase_fn([], 6.0, 12.0)
        assert fn is None

    def test_multi_phrase(self):
        phrase1 = [{"x": 0, "y": 30}, {"x": 1, "y": 30}]
        phrase2 = [{"x": 0, "y": 100}, {"x": 1, "y": 100}]
        fn = build_curve_phrase_fn([phrase1, phrase2], 6.0, 12.0)
        assert fn is not None
        assert fn(0.0) == 30.0
        assert fn(5.0) == 30.0
        assert fn(6.0) == 100.0
        assert fn(11.0) == 100.0

    def test_unfilled_phrase_returns_none(self):
        """Phrase non dessinée : pas de cible (auparavant 64, qui tirait les vélocités vers 64)."""
        phrase1 = [{"x": 0, "y": 30}, {"x": 1, "y": 30}]
        fn = build_curve_phrase_fn([phrase1, []], 6.0, 12.0)
        assert fn is not None
        assert fn(0.0) == 30.0
        assert fn(9.0) is None


class TestClampBehavior:
    """Vérifie que le clampage ne pose plus problème avec curve_target."""

    def test_low_target_not_erosion(self):
        curve = [[{"x": 0, "y": 5}, {"x": 1, "y": 5}]]
        pm = _make_pm_with_notes(n_notes=5, seed=42)
        cfg = dict(DEFAULTS)
        cfg["curve_target_strength"] = 1.0
        cfg["curve_residual_noise_std"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["velocity_walk"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["timing_std_ms"] = 0.0
        cfg["swing"] = 0.0
        cfg["drift_amount"] = 0.0
        humanize_file(pm, cfg, None, 42, curve_data=curve)

        for note in pm.instruments[0].notes:
            assert note.velocity == 5, f"Expected 5, got {note.velocity}"

    def test_high_target_not_erosion(self):
        curve = [[{"x": 0, "y": 125}, {"x": 1, "y": 125}]]
        pm = _make_pm_with_notes(n_notes=5, seed=42)
        cfg = dict(DEFAULTS)
        cfg["curve_target_strength"] = 1.0
        cfg["curve_residual_noise_std"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["velocity_walk"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["timing_std_ms"] = 0.0
        cfg["swing"] = 0.0
        cfg["drift_amount"] = 0.0
        humanize_file(pm, cfg, None, 42, curve_data=curve)

        for note in pm.instruments[0].notes:
            assert note.velocity == 125, f"Expected 125, got {note.velocity}"
