"""Assistant IA : nettoyage des réponses, formats, repli heuristique. Aucun vrai LLM appelé."""

from __future__ import annotations

import json

import pretty_midi
import pytest

from suite.articulations import llm_advisor, phrase_curves
from suite.core import llm


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    def forbidden(*_a, **_k):
        raise AssertionError("appel LLM réel interdit dans les tests")
    monkeypatch.setattr(llm, "chat", forbidden)
    monkeypatch.setattr(llm, "status", lambda force=False: {"ok": True})


def small_pm():
    pm = pretty_midi.PrettyMIDI()
    for name, prog, base in (("Violin I", 40, 72), ("Violoncello", 42, 40), ("Congas", 0, 60)):
        inst = pretty_midi.Instrument(program=prog, name=name)
        inst.notes = [pretty_midi.Note(80, base + k % 5, k * 0.5, k * 0.5 + 0.4) for k in range(20)]
        pm.instruments.append(inst)
    return pm


def test_sanitize_clamps_and_filters():
    clean, fixes = llm_advisor.sanitize_dispatch_config({
        "Violin I": {"legato_gap_threshold_ms": 900, "staccato_threshold_ms": "abc", "tremolo_min_repeats": 3.6,
                     "articulation_names": {"Legato": "Violin I Legato", "bogus": "X", "long": ""}},
        "Piano": "pas_de_dispatch",
        "Bad": 12,
    })
    assert clean["Violin I"]["legato_gap_threshold_ms"] == 200
    assert "staccato_threshold_ms" not in clean["Violin I"]
    assert clean["Violin I"]["tremolo_min_repeats"] == 4
    assert clean["Violin I"]["articulation_names"] == {"legato": "Violin I Legato"}
    assert clean["Piano"] == "pas_de_dispatch"
    assert "Bad" not in clean and len(fixes) >= 4


def test_normalize_both_formats():
    flat = {"analyse": "ok", "roles": {"Violin I": "melody", "X": "chef"},
            "instruments": {"Violin I": {"staccato_threshold_ms": 300}}}
    analyse, sugg, _ = llm_advisor.normalize_llm_response(flat)
    assert analyse == "ok" and len(sugg) == 1
    assert sugg[0]["roles"] == {"Violin I": "melody"}
    three = {"analyse": "a", "roles": {"Violin I": "bass"},
             "suggestions": [{"nom": f"S{k}", "instruments": {"Violin I": {"staccato_threshold_ms": 300 + k}}}
                             for k in range(3)]}
    _, sugg, _ = llm_advisor.normalize_llm_response(three)
    assert [s["nom"] for s in sugg] == ["S0", "S1", "S2"]
    assert all(s["roles"] == {"Violin I": "bass"} for s in sugg)  # rôles racine propagés


def test_ai_profile_with_mocked_chat():
    calls = []

    def fake_chat(messages, timeout=0, temperature=0.0, json_format=True):
        calls.append(messages)
        return "<think>…</think>```json\n" + json.dumps({
            "analyse": "Quatuor.", "roles": {"Violin I": "melody"},
            "instruments": {"Violin I": {"legato_gap_threshold_ms": 60}}}) + "\n```", "stop"

    res = llm_advisor.suggest_profile(small_pm(), intention="doux", chat=fake_chat)
    assert res["source"] == "ia"
    assert res["suggestions"][0]["instruments"] == {"Violin I": {"legato_gap_threshold_ms": 60}}
    system = calls[0][0]["content"]
    assert "/no_think" not in system and "INTENTION : doux" in calls[0][1]["content"]


def test_heuristic_when_ollama_down(monkeypatch):
    monkeypatch.setattr(llm, "status", lambda force=False: {"ok": False})
    res = llm_advisor.suggest_profile(small_pm())
    assert res["source"] == "heuristique" and "avertissement" in res
    s = res["suggestions"][0]
    assert "Congas" not in s["instruments"]  # pistes conservées : non listées (l'option « Forcer » reste effective)
    assert s["instruments"]["Violin I"]["articulation_names"]["legato"] == "Violin I Legato"
    assert s["roles"]["Violin I"] == "melody" and s["roles"]["Violoncello"] in {"bass", "accompaniment", "melody", "pad"}


def test_heuristic_on_llm_error_and_unusable_answer():
    def failing(*_a, **_k):
        raise llm.LlmError("Ollama injoignable")
    assert llm_advisor.suggest_profile(small_pm(), chat=failing)["source"] == "heuristique"
    res = llm_advisor.suggest_profile(small_pm(), chat=lambda *a, **k: ("pas de json", "length"))
    assert res["source"] == "heuristique" and "tronquée" in res["avertissement"] and res["brut"] == "pas de json"


def test_curve_points_sorted_and_clamped():
    raw = json.dumps({"courbes": [{"phrase_id": "V_p0",
                                   "dynamics": [{"position": 1.2, "value": 2}, {"position": 0, "value": -1},
                                                {"position": 0.5, "value": "x"}],
                                   "detachment": [{"position": 0.9, "value": 0.5}, {"position": 0.1, "value": 0.1}]},
                                  {"phrase_id": "V_p1", "dynamics": [{"position": 0, "value": 0.5}],
                                   "detachment": []}]})
    curves = phrase_curves.parse_curve_batch(raw)
    assert list(curves) == ["V_p0"]
    assert curves["V_p0"]["dynamics"] == [{"position": 0.0, "value": 0.0}, {"position": 1.0, "value": 1.0}]
    interp = phrase_curves.make_interpolator(curves["V_p0"]["detachment"])
    assert interp(0.5) == pytest.approx(0.3)
    assert phrase_curves.make_interpolator([{"position": 1, "value": 0.2}, {"position": 0, "value": 0.8}])(0.25) == \
        pytest.approx(0.65)


def test_generate_curves_falls_back_to_flat_without_llm():
    inst = pretty_midi.Instrument(program=40, name="V")
    notes = [pretty_midi.Note(80, 60, 0, 0.5), pretty_midi.Note(80, 62, 3, 3.5)]
    groups = [[notes[0]], [notes[1]]]

    def failing(*_a, **_k):
        raise llm.LlmError("down")
    res = phrase_curves.generate_phrase_curves(pretty_midi.PrettyMIDI(), inst, groups, [[0], [1]], chat=failing)
    assert len(res) == 2 and res[0]["dynamics_points"][0]["value"] == 0.5
