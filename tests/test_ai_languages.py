"""Contrats des deux interfaces et des réponses IA, sans accès au réseau."""

import json

import pytest

from suite.articulations import llm_advisor as sorting, phrase_curves
from suite.core import llm, openrouter
from suite.humanizer import llm_advisor as humanizer, curve_generation


def test_language_scoped_to_request(app_client, monkeypatch):
    calls = []

    def request(path, payload, timeout):
        assert path == "/chat/completions"
        calls.append(payload)
        return {"choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}]}

    monkeypatch.setattr(openrouter, "request", request)
    for code in ("en", None, "fr", "EN-us"):
        response = app_client.post("/api/llm/try", json={"prompt": "Hautbois {0}"},
                                   headers={"X-Orchestra-Language": code} if code else {})
        assert response.status_code == 200 and response.json()["text"] == "OK"
        body = calls[-1]
        assert body["model"] == openrouter.MODEL
        assert body["reasoning"] == {"effort": "low", "exclude": True}
        assert "temperature" not in body
        assert body["messages"][-1] == {"role": "user", "content": "Hautbois {0}"}
        assert ("English" in body["messages"][0]["content"]) == (code == "en")
    assert llm.language.get() == "fr"


def test_manual_language_cache(app_client):
    en = app_client.get("/api/manuel", headers={"X-Orchestra-Language": "en"}).json()["pages"]
    fr = app_client.get("/api/manuel").json()["pages"]
    assert len(en) == len(fr) == 9
    assert [page["id"] for page in fr] == [page["id"] for page in en]
    assert en[2]["title"] == "Levels" and fr[2]["title"] != en[2]["title"]
    assert 'href="#/manuel?section=humanizer"' in en[0]["html"]
    assert 'href="/api/docs"' in en[-1]["html"]


def test_english_json_instructions_preserve_prompt():
    messages = [{"role": "user", "content": "Conserver les bois"}]
    result = llm._english_messages(messages)
    assert "Preserve JSON keys" in result[0]["content"]
    assert result[1:] == messages and len(messages) == 1


@pytest.mark.parametrize("content", ["", '{"suggestions":[{}]}'])
def test_reply_cut_short_never_applied(monkeypatch, content):
    def truncated(*args):
        return {"choices": [{"finish_reason": "length", "message": {"content": content}}]}

    monkeypatch.setattr(openrouter, "request", truncated)
    with pytest.raises(openrouter.RouterError, match="tronquée"):
        openrouter.complete([], openrouter.MODEL, 0.4, 1024, True, 5)


@pytest.mark.parametrize("params", [{}, {"tracks": {"9": {"velocity_std": 5}}}, {"default": {"bogus": 1}}])
def test_no_cc_invented_for_empty_profile(params):
    for obj in ({"parametres": params}, {"suggestions": [{"parametres": params}]}):
        _, suggestions, warnings = humanizer.parse_ai_response(json.dumps(obj), 1)
        assert not suggestions and warnings


def test_keep_valid_choices_only():
    data = {"suggestions": [{}, {"nom": "Oboe", "roles": {"Oboe": "melody"}}]}
    _, choices, fixes = sorting.normalize_llm_response(data)
    assert fixes and len(choices) == 1 and choices[0]["roles"] == {"Oboe": "melody"}
    data["suggestions"][1]["parametres"] = {"tracks": {"0": {"velocity_std": 5}}}
    _, choices, fixes = humanizer.parse_ai_response(json.dumps(data), 1)
    assert fixes and len(choices) == 1 and choices[0]["nom"] == "Oboe"


def test_single_phrase_and_named_batch():
    points = [{"position": 0, "value": 0.2}, {"position": 1, "value": 0.7}]
    phrase = {"phrase_id": "Oboe_p0", "dynamics": points, "detachment": points}
    for obj in (phrase, {"meta": [], "courbes": [phrase]}):
        assert phrase_curves.parse_curve_batch(json.dumps(obj))["Oboe_p0"]["dynamics"] == points


def test_curve_requires_two_distinct_positions():
    raw = {"points": [{"x": -2, "y": 50}, {"x": 0, "y": 80}]}
    points, error = curve_generation._parse_curve_llm_response(json.dumps(raw))
    assert not points and error
    assert phrase_curves.sanitize_points([{"position": -2, "value": 0.2}, {"position": 0, "value": 0.9},
                                         {"position": 1, "value": "inf"}]) is None
