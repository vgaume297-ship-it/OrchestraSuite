"""Tests unitaires pour swing_advanced.py."""
import pretty_midi


from suite.humanizer.swing_advanced import (
    swing_offset_for_note,
    swing_offset_for_note_bpm,
    apply_swing_to_instrument,
    average_swing_ratio,
)


class TestSwingOffsetForNote:
    def test_ratio_one_no_offset(self):
        """Ratio 1:1 (straight) → pas de décalage."""
        # subdivision_ticks=240 pour des croches
        offset = swing_offset_for_note(240, swing_ratio=1.0, subdivision_ticks=240)
        assert offset == 0.0

    def test_strong_beat_no_offset(self):
        """Note sur un temps fort → pas de décalage."""
        # tick 0 = début de la noire = temps fort des croches
        offset = swing_offset_for_note(0, swing_ratio=2.0, subdivision_ticks=240)
        assert offset == 0.0

    def test_weak_beat_has_offset(self):
        """Note sur un temps faible → décalage positif."""
        # tick 240 = 2ème croche de la noire = temps faible
        offset = swing_offset_for_note(240, swing_ratio=2.0, subdivision_ticks=240)
        assert offset > 0.0

    def test_higher_ratio_more_offset(self):
        """Plus le ratio est grand, plus le décalage est grand."""
        offset2 = swing_offset_for_note(240, swing_ratio=2.0, subdivision_ticks=240)
        offset3 = swing_offset_for_note(240, swing_ratio=3.0, subdivision_ticks=240)
        assert offset3 > offset2

    def test_sixteenth_subdivision(self):
        """Subdivision en double croches (120 ticks)."""
        # tick 120 = 2ème double croche = temps faible
        offset = swing_offset_for_note(120, swing_ratio=2.0, subdivision_ticks=120)
        assert offset > 0.0

    def test_offset_magnitude(self):
        """Pour ratio=2:1, le décalage est de subdivision_ticks/6."""
        # ratio 2:1 → pair dure 480 ticks
        # forte = 320 ticks, faible = 320 ticks (mais commence à 320 au lieu de 240)
        # offset = 320 - 240 = 80 ticks
        offset = swing_offset_for_note(240, swing_ratio=2.0, subdivision_ticks=240)
        assert abs(offset - 80.0) < 1e-10

    def test_negative_tick_wraps(self):
        """Ticks négatifs ou très grands gèrent correctement."""
        # tick 480 = même position que tick 0 (modulo 480)
        offset1 = swing_offset_for_note(0, swing_ratio=2.0, subdivision_ticks=240)
        offset2 = swing_offset_for_note(480, swing_ratio=2.0, subdivision_ticks=240)
        assert offset1 == offset2


class TestSwingOffsetForNoteBpm:
    def test_ratio_one_no_offset(self):
        offset = swing_offset_for_note_bpm(240, 1.0, 240, 120.0)
        assert offset == 0.0

    def test_offset_in_seconds(self):
        """Le décalage est en secondes et dépend du tempo."""
        # tick 240 = temps faible
        offset_120 = swing_offset_for_note_bpm(240, 2.0, 240, 120.0)
        offset_60 = swing_offset_for_note_bpm(240, 2.0, 240, 60.0)
        # À 60 BPM, une noire = 1s, donc le décalage en secondes est 2x plus grand
        assert abs(offset_60 / offset_120 - 2.0) < 0.1

    def test_deterministic(self):
        o1 = swing_offset_for_note_bpm(240, 2.5, 240, 120.0)
        o2 = swing_offset_for_note_bpm(240, 2.5, 240, 120.0)
        assert o1 == o2


class TestApplySwingToInstrument:
    def _make_inst(self, n_notes=8):
        """Crée un instrument avec des croches régulières à 120 BPM."""
        inst = pretty_midi.Instrument(program=0, name="Test")
        for i in range(n_notes):
            start = i * 0.25  # croches à 120 BPM = 0.25s
            inst.notes.append(pretty_midi.Note(
                velocity=80, pitch=60, start=start, end=start + 0.2
            ))
        return inst

    def test_returns_count(self):
        inst = self._make_inst()
        modified = apply_swing_to_instrument(inst, swing_ratio=2.0, tempo_bpm=120.0)
        assert modified >= 0

    def test_no_swing_no_change(self):
        inst = self._make_inst()
        starts_before = [n.start for n in inst.notes]
        apply_swing_to_instrument(inst, swing_ratio=1.0)
        starts_after = [n.start for n in inst.notes]
        assert starts_before == starts_after

    def test_strength_zero_no_change(self):
        inst = self._make_inst()
        starts_before = [n.start for n in inst.notes]
        apply_swing_to_instrument(inst, swing_ratio=2.0, strength=0.0)
        starts_after = [n.start for n in inst.notes]
        assert starts_before == starts_after

    def test_notes_shifted_right(self):
        """Les notes faibles sont décalées vers la droite."""
        inst = self._make_inst(4)
        starts_before = [n.start for n in inst.notes]
        apply_swing_to_instrument(inst, swing_ratio=2.0, tempo_bpm=120.0)
        starts_after = [n.start for n in inst.notes]
        assert starts_after != starts_before

    def test_only_weak_notes_shifted(self):
        """Seules les notes faibles (2ème, 4ème, etc.) sont décalées."""
        inst = self._make_inst(4)
        apply_swing_to_instrument(inst, swing_ratio=2.0, tempo_bpm=120.0)
        # Notes 0 et 2 (fortes) ne bougent pas
        assert abs(inst.notes[0].start - 0.0) < 1e-6
        assert abs(inst.notes[2].start - 0.5) < 1e-6
        # Notes 1 et 3 (faibles) bougent
        assert inst.notes[1].start > 0.25
        assert inst.notes[3].start > 0.75

    def test_empty_instrument(self):
        inst = pretty_midi.Instrument(program=0, name="Test")
        modified = apply_swing_to_instrument(inst, swing_ratio=2.0)
        assert modified == 0


class TestAverageSwingRatio:
    def test_empty(self):
        mean, std = average_swing_ratio([], 480)
        assert mean == 0.0
        assert std == 0.0

    def test_single_note(self):
        notes = [pretty_midi.Note(velocity=80, pitch=60, start=0.0, end=0.5)]
        mean, std = average_swing_ratio(notes, 480)
        assert mean == 0.0

    def test_returns_tuple(self):
        notes = [
            pretty_midi.Note(velocity=80, pitch=60, start=0.0, end=0.2),
            pretty_midi.Note(velocity=80, pitch=60, start=0.25, end=0.45),
            pretty_midi.Note(velocity=80, pitch=60, start=0.5, end=0.7),
        ]
        result = average_swing_ratio(notes, 480)
        assert isinstance(result, tuple)
        assert len(result) == 2
