"""Tests unitaires pour gap_enforcement.py."""
import pretty_midi


from suite.humanizer.gap_enforcement import enforce_gaps, enforce_gaps_on_instrument, _find_next_notes


def _make_notes(pitches_starts_ends):
    """Helper : crée une liste de notes à partir de (pitch, start, end)."""
    notes = []
    for pitch, start, end in pitches_starts_ends:
        n = pretty_midi.Note(velocity=80, pitch=pitch, start=start, end=end)
        notes.append(n)
    return notes


class TestEnforceGaps:
    def test_no_overlap_no_change(self):
        """Notes sans chevauchement et avec gap suffisant → pas de changement."""
        notes = _make_notes([(60, 0.0, 0.5), (60, 1.0, 1.5)])
        enforce_gaps(notes, gap_s=0.1, poly_mode=True)
        assert abs(notes[0].end - 0.5) < 1e-6
        assert abs(notes[1].end - 1.5) < 1e-6

    def test_overlap_fixed(self):
        """Notes qui se chevauchent → corrigées pour avoir le gap."""
        notes = _make_notes([(60, 0.0, 0.8), (60, 0.5, 1.0)])
        enforce_gaps(notes, gap_s=0.1, poly_mode=True)
        # La première note devrait finir avant 0.5 - 0.1 = 0.4
        assert notes[0].end <= 0.4 + 1e-6

    def test_gap_zero_no_change(self):
        """Gap de 0 → aucun changement."""
        notes = _make_notes([(60, 0.0, 0.8), (60, 0.5, 1.0)])
        enforce_gaps(notes, gap_s=0.0, poly_mode=True)
        assert abs(notes[0].end - 0.8) < 1e-6

    def test_single_note_unchanged(self):
        """Une seule note → pas de changement."""
        notes = _make_notes([(60, 0.0, 0.5)])
        enforce_gaps(notes, gap_s=0.1, poly_mode=True)
        assert abs(notes[0].end - 0.5) < 1e-6

    def test_poly_mode_same_pitch(self):
        """Mode poly : ne considère que les notes du même pitch."""
        notes = _make_notes([
            (60, 0.0, 0.8),   # Do4, long
            (62, 0.5, 1.0),   # Ré4, ne devrait pas affecter le Do4
            (60, 0.9, 1.5),   # Do4 suivant
        ])
        enforce_gaps(notes, gap_s=0.1, poly_mode=True)
        # Le premier Do4 devrait finir avant 0.9 - 0.1 = 0.8
        # (il finissait déjà à 0.8, donc inchangé ou presque)
        assert notes[0].end <= 0.8 + 1e-6

    def test_mono_mode_chronological(self):
        """Mode mono : considère la prochaine note chronologiquement."""
        notes = _make_notes([
            (60, 0.0, 0.8),   # Do4
            (62, 0.5, 1.0),   # Ré4, suit chronologiquement
        ])
        enforce_gaps(notes, gap_s=0.1, poly_mode=False)
        # Le Do4 devrait finir avant 0.5 - 0.1 = 0.4
        assert notes[0].end <= 0.4 + 1e-6

    def test_minimum_duration_respected(self):
        """La note ne peut pas être raccourcie en dessous de 10ms."""
        notes = _make_notes([(60, 0.5, 0.6), (60, 0.51, 1.0)])
        enforce_gaps(notes, gap_s=0.5, poly_mode=True)
        # La première note devrait finir à au moins 0.5 + 0.01 = 0.51
        assert notes[0].end >= notes[0].start + 0.01 - 1e-6

    def test_no_effect_on_last_note(self):
        """La dernière note n'a pas de successeur → pas modifiée."""
        notes = _make_notes([(60, 0.0, 0.5), (60, 0.5, 1.0)])
        enforce_gaps(notes, gap_s=0.1, poly_mode=True)
        # La dernière note ne change pas
        assert abs(notes[1].end - 1.0) < 1e-6


class TestFindNextNotes:
    def test_poly_mode(self):
        notes = _make_notes([(60, 0.0, 0.5), (62, 0.5, 1.0), (60, 1.0, 1.5)])
        next_map = _find_next_notes(notes, poly_mode=True)
        assert id(notes[0]) in next_map
        assert next_map[id(notes[0])] is notes[2]  # même pitch
        assert id(notes[2]) not in next_map  # dernière note de ce pitch

    def test_mono_mode(self):
        notes = _make_notes([(60, 0.0, 0.5), (62, 0.5, 1.0), (60, 1.0, 1.5)])
        next_map = _find_next_notes(notes, poly_mode=False)
        assert next_map[id(notes[0])] is notes[1]
        assert next_map[id(notes[1])] is notes[2]
        assert id(notes[2]) not in next_map


class TestEnforceGapsOnInstrument:
    def test_returns_count(self):
        inst = pretty_midi.Instrument(program=0, name="Test")
        inst.notes.append(pretty_midi.Note(velocity=80, pitch=60, start=0.0, end=0.8))
        inst.notes.append(pretty_midi.Note(velocity=80, pitch=60, start=0.5, end=1.0))
        modified = enforce_gaps_on_instrument(inst, gap_s=0.1)
        assert modified >= 1

    def test_empty_instrument(self):
        inst = pretty_midi.Instrument(program=0, name="Test")
        modified = enforce_gaps_on_instrument(inst, gap_s=0.1)
        assert modified == 0


def test_short_notes_are_never_lengthened_or_reordered():
    a = pretty_midi.Note(80, 60, 0.0, 0.004)
    b = pretty_midi.Note(80, 60, 0.005, 0.9)
    notes = [b, a]
    enforce_gaps(notes, gap_s=0.025)
    assert notes == [b, a]
    assert a.end == 0.004
