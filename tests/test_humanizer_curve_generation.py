"""Tests pour la génération automatique de courbes (curve_generation.py)."""
import numpy as np
import pretty_midi


from suite.humanizer.curve_generation import (
    generate_curve_for_track,
    generate_curves_for_all_tracks,
    _extract_cc_curve,
    _heuristic_curve,
    _phrase_notes,
    _build_phrase_summary,
    _parse_curve_llm_response,
)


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


def _make_pm_with_cc(n_notes: int = 10, seed: int = 42) -> pretty_midi.PrettyMIDI:
    pm = pretty_midi.PrettyMIDI(initial_tempo=120)
    inst = pretty_midi.Instrument(program=0, name="Strings")
    rng = np.random.default_rng(seed)
    t = 0.0
    for _ in range(n_notes):
        pitch = int(rng.integers(60, 72))
        dur = float(rng.uniform(0.3, 0.8))
        vel = int(rng.integers(60, 100))
        inst.notes.append(pretty_midi.Note(vel, pitch, t, t + dur))
        t += dur + float(rng.uniform(0.05, 0.3))
    # Ajouter CC1 (expression) avec une courbe croissante
    total = t
    for i in range(10):
        ct = i * total / 9
        cv = int(30 + (i / 9) * 80)  # 30 -> 110
        inst.control_changes.append(pretty_midi.ControlChange(number=1, value=cv, time=ct))
    pm.instruments.append(inst)
    return pm


class TestExtractCcCurve:
    def test_returns_points_for_valid_cc(self):
        pm = _make_pm_with_cc()
        inst = pm.instruments[0]
        pts = _extract_cc_curve(inst, 0.0, pm.get_end_time(), [1])
        assert pts is not None
        assert len(pts) >= 2
        # Premier point bas, dernier point haut
        assert pts[0]["y"] < pts[-1]["y"]

    def test_returns_none_for_no_cc(self):
        pm = _make_pm_with_notes()
        inst = pm.instruments[0]
        pts = _extract_cc_curve(inst, 0.0, pm.get_end_time(), [1])
        assert pts is None

    def test_points_in_unit_range(self):
        pm = _make_pm_with_cc()
        inst = pm.instruments[0]
        pts = _extract_cc_curve(inst, 0.0, pm.get_end_time(), [1])
        assert pts is not None
        for p in pts:
            assert 0.0 <= p["x"] <= 1.0
            assert 1 <= p["y"] <= 127


class TestHeuristicCurve:
    def test_returns_points(self):
        pm = _make_pm_with_notes()
        inst = pm.instruments[0]
        notes = _phrase_notes(inst, 0.0, pm.get_end_time())
        pts = _heuristic_curve(notes, 0.0, pm.get_end_time())
        assert len(pts) >= 2
        for p in pts:
            assert 0.0 <= p["x"] <= 1.0
            assert 1 <= p["y"] <= 127

    def test_few_notes_returns_flat(self):
        notes = [
            pretty_midi.Note(80, 60, 0.0, 0.5),
            pretty_midi.Note(80, 62, 0.5, 1.0),
        ]
        pts = _heuristic_curve(notes, 0.0, 1.0)
        assert len(pts) >= 2
        # Avec 2 notes, la courbe doit être relativement plate
        ys = [p["y"] for p in pts]
        assert max(ys) - min(ys) < 20

    def test_empty_notes_returns_plate(self):
        pts = _heuristic_curve([], 0.0, 1.0)
        assert len(pts) >= 2
        ys = [p["y"] for p in pts]
        assert all(y == 64 for y in ys)


class TestGenerateCurveForTrack:
    def test_with_cc_uses_cc(self):
        pm = _make_pm_with_cc()
        inst = pm.instruments[0]
        curves, meta = generate_curve_for_track(pm, inst, 6.0)
        assert len(curves) >= 1
        # La première phrase doit avoir les points du CC1
        assert len(curves[0]) >= 2

    def test_without_cc_uses_heuristic(self):
        pm = _make_pm_with_notes()
        inst = pm.instruments[0]
        curves, meta = generate_curve_for_track(pm, inst, 6.0)
        assert len(curves) >= 1
        for phrase in curves:
            assert len(phrase) >= 2
            for p in phrase:
                assert 0.0 <= p["x"] <= 1.0
                assert 1 <= p["y"] <= 127


class TestGenerateCurvesForAllTracks:
    def test_returns_curves(self):
        pm = _make_pm_with_notes(n_notes=30)
        curves, meta = generate_curves_for_all_tracks(pm, 6.0)
        assert len(curves) >= 1
        for phrase in curves:
            assert len(phrase) >= 2

    def test_empty_midi_returns_plate(self):
        pm = pretty_midi.PrettyMIDI(initial_tempo=120)
        curves, meta = generate_curves_for_all_tracks(pm, 6.0)
        assert len(curves) >= 1
        assert curves[0][0]["y"] == 64

    def test_with_cc_uses_cc(self):
        pm = _make_pm_with_cc()
        curves, meta = generate_curves_for_all_tracks(pm, 6.0)
        assert len(curves) >= 1
        # Au moins une phrase doit avoir des données CC
        has_cc_data = any(len(c) > 2 for c in curves)
        assert has_cc_data


class TestBuildPhraseSummary:
    def test_returns_json_string(self):
        notes = [
            pretty_midi.Note(80, 60, 0.0, 0.5),
            pretty_midi.Note(90, 64, 0.5, 1.0),
            pretty_midi.Note(70, 67, 1.0, 1.5),
        ]
        summary = _build_phrase_summary(notes, 0.0, 2.0, 0, 5)
        import json
        parsed = json.loads(summary)
        assert "phrase" in parsed
        assert "position_dans_forme" in parsed
        assert parsed["position_dans_forme"] == "début"

    def test_middle_phrase(self):
        notes = [pretty_midi.Note(80, 60, 0.0, 0.5)]
        summary = _build_phrase_summary(notes, 0.0, 2.0, 2, 5)
        import json
        parsed = json.loads(summary)
        assert parsed["position_dans_forme"] == "milieu"

    def test_includes_neighbors(self):
        notes = [pretty_midi.Note(80, 60, 0.0, 0.5)]
        prev = [pretty_midi.Note(70, 55, 0.0, 0.3)]
        next_ = [pretty_midi.Note(90, 70, 0.0, 0.4)]
        summary = _build_phrase_summary(notes, 0.0, 2.0, 1, 3, prev, next_)
        import json
        parsed = json.loads(summary)
        assert "phrase_precedente" in parsed
        assert "phrase_suivante" in parsed


class TestParseCurveLlmResponse:
    def test_valid_response(self):
        raw = '{"points": [{"x": 0.0, "y": 70, "justification": "début"}, {"x": 0.5, "y": 95, "justification": "climax"}, {"x": 1.0, "y": 60, "justification": "fin"}]}'
        points, err = _parse_curve_llm_response(raw)
        assert err is None
        assert len(points) == 3
        assert points[0]["x"] == 0.0
        assert points[0]["y"] == 70
        assert points[0]["justification"] == "début"

    def test_response_with_think_tags(self):
        raw = '<think>some reasoning</think>{"points": [{"x": 0.0, "y": 50, "justification": "a"}, {"x": 1.0, "y": 80, "justification": "b"}]}'
        points, err = _parse_curve_llm_response(raw)
        assert err is None
        assert len(points) == 2

    def test_invalid_json(self):
        raw = "not json at all"
        points, err = _parse_curve_llm_response(raw)
        assert err is not None
        assert len(points) == 0

    def test_too_few_points(self):
        raw = '{"points": [{"x": 0.0, "y": 50, "justification": "a"}]}'
        points, err = _parse_curve_llm_response(raw)
        assert err is not None

    def test_points_sorted_by_x(self):
        raw = '{"points": [{"x": 1.0, "y": 80, "justification": "fin"}, {"x": 0.0, "y": 50, "justification": "début"}]}'
        points, err = _parse_curve_llm_response(raw)
        assert err is None
        assert points[0]["x"] == 0.0
        assert points[1]["x"] == 1.0

    def test_values_clamped(self):
        raw = '{"points": [{"x": 0.0, "y": -10, "justification": "a"}, {"x": 1.0, "y": 200, "justification": "b"}]}'
        points, err = _parse_curve_llm_response(raw)
        assert err is None
        assert points[0]["y"] == 1
        assert points[1]["y"] == 127


def test_appel_modele_simule_et_repli(monkeypatch):
    from suite.core import llm
    from suite.humanizer.curve_generation import generate_curve_for_track
    from suite.humanizer.tempo import TempoMap

    pm = _make_pm_with_notes()
    clock = TempoMap(pm)
    assert clock.first_bpm > 0
    assert abs(clock.tick_to_time(clock.time_to_tick(0.7)) - 0.7) < 1e-10
    assert abs(clock.time_to_beats(0.5) - 0.5 * clock.first_bpm / 60) < 1e-10
    monkeypatch.setattr(llm, "status", lambda: {"ok": True})
    for content, reason, method in [
        ('{"points":[{"x":0,"y":53},{"x":0.5,"y":67},{"x":1,"y":62}]}', "stop", "llm"),
        ('{"points":[{"x":"NaN","y":85},{"x":1,"y":"inf"}]}', "stop", "heuristic_fallback"),
        ("{}", "length", "heuristic_fallback"),
    ]:
        monkeypatch.setattr(llm, "chat", lambda *a, reply=(content, reason), **kw: reply)
        curves, meta = generate_curve_for_track(pm, pm.instruments[0], 300, method="llm")
        assert curves[0] and meta[0]["method"] == method
