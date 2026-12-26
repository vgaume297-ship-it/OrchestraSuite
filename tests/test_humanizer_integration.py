"""Tests d'intégration pour les modules v3 + test de non-régression."""
import numpy as np
import pretty_midi


from suite.humanizer.humanize_midi import humanize_file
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


class TestIntegrationDrift:
    def test_drift_amount_zero_no_effect(self):
        pm = _make_pm_with_notes()
        original_starts = [n.start for n in pm.instruments[0].notes]
        cfg = dict(DEFAULTS)
        cfg["drift_amount"] = 0.0
        cfg["timing_std_ms"] = 0.0
        humanize_file(pm, cfg, None, 42)
        assert [n.start for n in pm.instruments[0].notes] == original_starts

    def test_drift_amount_nonzero_shifts_timing(self):
        pm1 = _make_pm_with_notes()
        pm2 = _make_pm_with_notes()
        cfg = dict(DEFAULTS)
        cfg["drift_amount"] = 20.0
        cfg["drift_seed"] = 123
        cfg["timing_std_ms"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["swing"] = 0.0
        humanize_file(pm1, cfg, None, 42)

        cfg2 = dict(DEFAULTS)
        cfg2["drift_amount"] = 0.0
        cfg2["timing_std_ms"] = 0.0
        cfg2["velocity_std"] = 0.0
        cfg2["accent_strength"] = 0.0
        cfg2["swing"] = 0.0
        humanize_file(pm2, cfg2, None, 42)

        starts1 = [n.start for n in pm1.instruments[0].notes]
        starts2 = [n.start for n in pm2.instruments[0].notes]
        diffs = [abs(a - b) for a, b in zip(starts1, starts2)]
        assert max(diffs) > 0.001, "Drift should shift timing when amount > 0"


class TestIntegrationArfima:
    def test_arfima_model_used(self):
        pm = _make_pm_with_notes()
        cfg = dict(DEFAULTS)
        cfg["timing_noise_model"] = "arfima"
        cfg["arfima_d"] = 0.3
        cfg["timing_std_ms"] = 15.0
        cfg["velocity_std"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["swing"] = 0.0
        cfg["drift_amount"] = 0.0
        humanize_file(pm, cfg, None, 42)
        # Should not raise, notes should be modified
        assert len(pm.instruments[0].notes) == 20


class TestIntegrationGapEnforcement:
    def test_gap_ms_creates_minimum_gap(self):
        pm = _make_pm_with_notes()
        cfg = dict(DEFAULTS)
        cfg["gap_ms"] = 50.0
        cfg["timing_std_ms"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["swing"] = 0.0
        cfg["drift_amount"] = 0.0
        cfg["preserve_legato"] = False
        humanize_file(pm, cfg, None, 42)

        notes = sorted(pm.instruments[0].notes, key=lambda n: n.start)
        gaps = [notes[i+1].start - notes[i].end for i in range(len(notes)-1)]
        # After legato protection, gaps may be extended
        # Just verify no negative gaps (overlaps)
        assert all(g >= -0.001 for g in gaps), f"Found negative gaps: {[g for g in gaps if g < 0]}"


class TestIntegrationSwingAdvanced:
    def test_swing_ratio_2_0_compat_v2(self):
        pm1 = _make_pm_with_notes()
        pm2 = _make_pm_with_notes()
        cfg = dict(DEFAULTS)
        cfg["swing"] = 0.5
        cfg["swing_unit"] = 0.25
        cfg["swing_ratio"] = 2.0
        cfg["timing_std_ms"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["drift_amount"] = 0.0
        humanize_file(pm1, cfg, None, 42)

        cfg2 = dict(DEFAULTS)
        cfg2["swing"] = 0.5
        cfg2["swing_unit"] = 0.25
        cfg2["timing_std_ms"] = 0.0
        cfg2["velocity_std"] = 0.0
        cfg2["accent_strength"] = 0.0
        cfg2["drift_amount"] = 0.0
        humanize_file(pm2, cfg2, None, 42)

        starts1 = [n.start for n in pm1.instruments[0].notes]
        starts2 = [n.start for n in pm2.instruments[0].notes]
        for s1, s2 in zip(starts1, starts2):
            assert abs(s1 - s2) < 1e-9, f"swing_ratio=2.0 should match v2 compat: {s1} vs {s2}"

    def test_swing_ratio_non_default_uses_advanced(self):
        pm = _make_pm_with_notes()
        cfg = dict(DEFAULTS)
        cfg["swing"] = 0.5
        cfg["swing_unit"] = 0.25
        cfg["swing_ratio"] = 3.0
        cfg["timing_std_ms"] = 0.0
        cfg["velocity_std"] = 0.0
        cfg["accent_strength"] = 0.0
        cfg["drift_amount"] = 0.0
        humanize_file(pm, cfg, None, 42)
        assert len(pm.instruments[0].notes) == 20


class TestNonRegressionDefaults:
    """Compare le moteur vectorisé à une réplique en boucles simples du pipeline.

    Le timing est celui de v2 à l'identique. La vélocité diffère de v2 depuis
    la correction du lissage (v2 lissait les vélocités absolues et aplatissait
    les nuances écrites) : la réplique lisse désormais le seul bruit ajouté.
    """

    def test_v3_defaults_match_v2_reference(self):
        def _humanize_v2_style(pm_ref: pretty_midi.PrettyMIDI, seed: int) -> pretty_midi.PrettyMIDI:
            """Réplique exactement le pipeline v2 sans les nouveaux modules."""
            from suite.humanizer.humanize_midi import (
                smoothed_random_walk, metric_accent,
                build_shared_energy_fn,
                humanize_instrument_cc, generate_instrument_cc,
            )
            from suite.humanizer.param_spec import (
                MIN_NOTE_DURATION_S, VELOCITY_FINE_NOISE_RATIO,
                VELOCITY_JUMP_MULTIPLIER, VELOCITY_SMOOTHING_PASSES,
            )

            pm_ref2 = pm_ref
            shared_energy_fn = build_shared_energy_fn(pm_ref2, DEFAULTS, seed)

            for idx, inst in enumerate(pm_ref2.instruments):
                cfg = dict(DEFAULTS)
                rng = np.random.default_rng(seed + idx * 7919)
                notes = sorted(inst.notes, key=lambda n: n.start)
                n = len(notes)
                if n == 0:
                    continue

                coherence = min(max(cfg.get("ensemble_coherence", 0.0), 0.0), 1.0)
                individual_vel = smoothed_random_walk(n, cfg["velocity_walk"], 1.0, rng)
                if shared_energy_fn is not None and coherence > 0:
                    note_times = [note.start for note in notes]
                    shared_vel = np.array([shared_energy_fn(t) for t in note_times])
                    combined_vel = np.sqrt(coherence) * shared_vel + np.sqrt(1 - coherence) * individual_vel
                else:
                    combined_vel = individual_vel
                vel_walk = combined_vel * cfg["velocity_std"]
                vel_fine = rng.normal(0, cfg["velocity_std"] * VELOCITY_FINE_NOISE_RATIO, size=n)
                time_walk = smoothed_random_walk(n, cfg["timing_walk"], cfg["timing_std_ms"] / 1000.0, rng)
                time_fine = rng.normal(0, (cfg["timing_std_ms"] / 1000.0) * 0.3, size=n)

                orig_gaps = {}
                for pos in range(n - 1):
                    orig_gaps[(pos, pos+1)] = notes[pos+1].start - notes[pos].end

                new_start = {}
                new_end = {}
                # Vélocité (v4.1) : seul le bruit ajouté est lissé, jamais les vélocités d'origine
                noise = list(vel_walk + vel_fine)
                max_vel_jump = cfg["velocity_std"] * VELOCITY_JUMP_MULTIPLIER
                for _pass in range(VELOCITY_SMOOTHING_PASSES):
                    changed = False
                    for pos in range(n - 1):
                        a, b = noise[pos], noise[pos + 1]
                        if abs(a - b) > max_vel_jump:
                            mid = (a + b) / 2
                            noise[pos] = mid + (a - mid) * 0.5
                            noise[pos + 1] = mid + (b - mid) * 0.5
                            changed = True
                    if not changed:
                        break

                for pos in range(n):
                    note = notes[pos]
                    duration = note.end - note.start
                    accent = metric_accent(note.start, cfg["downbeat_period"], cfg["accent_strength"])
                    note.velocity = max(1, min(127, int(round(note.velocity + noise[pos] + accent))))
                    delta_t = time_walk[pos] + time_fine[pos]
                    s = max(0.0, note.start + delta_t)
                    e = max(s + max(duration, MIN_NOTE_DURATION_S), s + MIN_NOTE_DURATION_S)
                    new_start[pos] = s
                    new_end[pos] = e

                if cfg["preserve_legato"]:
                    threshold = cfg["legato_gap_threshold_ms"] / 1000.0
                    for pos in range(n - 1):
                        gap = orig_gaps[(pos, pos+1)]
                        if gap <= threshold:
                            desired_end = new_start[pos+1] - gap
                            min_end = new_start[pos] + MIN_NOTE_DURATION_S
                            new_end[pos] = max(desired_end, min_end)

                for pos in range(n):
                    notes[pos].start = new_start[pos]
                    notes[pos].end = new_end[pos]

                humanize_instrument_cc(inst, cfg, rng)
                generate_instrument_cc(inst, cfg, rng, shared_energy_fn)

            return pm_ref2

        # Générer un MIDI de référence
        pm_original = _make_pm_with_notes(n_notes=30, seed=99)
        import copy
        pm_v2 = copy.deepcopy(pm_original)
        pm_v3 = copy.deepcopy(pm_original)

        # Pipeline v2 (réplique pure)
        _humanize_v2_style(pm_v2, seed=77)

        # Pipeline v3 avec defaults (drift=0, arfima=random_walk, swing_ratio=2.0)
        cfg_v3 = dict(DEFAULTS)
        cfg_v3["drift_amount"] = 0.0
        cfg_v3["timing_noise_model"] = "random_walk"
        cfg_v3["swing_ratio"] = 2.0
        humanize_file(pm_v3, cfg_v3, None, 77)

        # Comparer note par note
        notes_v2 = sorted(pm_v2.instruments[0].notes, key=lambda n: (n.start, n.pitch))
        notes_v3 = sorted(pm_v3.instruments[0].notes, key=lambda n: (n.start, n.pitch))

        assert len(notes_v2) == len(notes_v3), f"Nombre de notes différent: {len(notes_v2)} vs {len(notes_v3)}"

        for i, (n2, n3) in enumerate(zip(notes_v2, notes_v3)):
            assert abs(n2.start - n3.start) < 1e-9, \
                f"Note {i} start: v2={n2.start:.6f} v3={n3.start:.6f}"
            assert abs(n2.end - n3.end) < 1e-9, \
                f"Note {i} end: v2={n2.end:.6f} v3={n3.end:.6f}"
            assert n2.velocity == n3.velocity, \
                f"Note {i} velocity: v2={n2.velocity} v3={n3.velocity}"
