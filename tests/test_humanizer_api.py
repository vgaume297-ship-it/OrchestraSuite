"""Tests HTTP du Humanizer (routeur seul, TestClient)."""

from __future__ import annotations

import base64
import io
import json

import mido
import pytest

from suite.core import llm
from suite.humanizer import api as hapi
from suite.humanizer.api import create_router
from suite.humanizer.param_spec import DEFAULTS, PARAM_SPEC
from test_humanizer_utils import build_midi, load, note_counts


def _sample() -> bytes:
    notes = [(1, 0, 60 + k % 7, k * 240, k * 240 + 200, 70 + k % 30) for k in range(64)]
    notes += [(2, 1, 40 + k % 5, k * 480, k * 480 + 400, 90) for k in range(32)]
    notes += [(2, 1, 24, k * 1920, k * 1920 + 60, 100) for k in range(8)]  # « keyswitches »
    return build_midi(notes, n_tracks=2, tempo_bpm=90.0, track_names=["Violins", "GÃ¼iro"])


@pytest.fixture
def client(router_client):
    return router_client(create_router)


def _upload(client, data=None, name="morceau.mid"):
    return client.post("/api/humanizer/upload", files={"file": (name, data or _sample(), "audio/midi")})


def test_spec_lists_every_parameter(client):
    r = client.get("/api/humanizer/spec")
    assert r.status_code == 200
    body = r.json()
    keys = [p["key"] for p in body["params"]]
    assert keys == list(PARAM_SPEC)
    groups = {g["id"] for g in body["groups"]}
    for p in body["params"]:
        assert p["label"] and p["help"].endswith(".")
        assert p["group"] in groups
        assert p["default"] == DEFAULTS[p["key"]]
        assert p["scope"] in ("global", "piste")
        if p["type"] in ("float", "int") and not p["nullable"]:
            assert p["min"] is not None and p["max"] is not None and p["step"]
        if p["type"] == "enum":
            assert any(o["value"] == p["default"] for o in p["options"])
    swing_unit = next(p for p in body["params"] if p["key"] == "swing_unit")
    assert {o["label"] for o in swing_unit["options"]} >= {"Croche", "Double croche"}
    assert body["defaults"] == DEFAULTS


def test_upload_reports_tracks(client):
    r = _upload(client)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["nom"] == "morceau.mid"
    assert body["global"]["tempo_bpm"] == pytest.approx(90.0)
    assert [t["notes"] for t in body["pistes"]] == [64, 40]
    assert body["pistes"][1]["nom"] == "Güiro"  # nom corrigé pour l'affichage
    assert body["pistes"][1]["pitch_min"] == 24
    state = client.get("/api/humanizer/state").json()
    assert state["charge"] is True and state["nom"] == "morceau.mid"


def test_upload_errors(client):
    assert client.get("/api/humanizer/state").json() == {"charge": False}
    assert client.post("/api/humanizer/humanize", json={}).status_code == 400
    r = client.post("/api/humanizer/upload", files={"file": ("x.txt", b"abc", "text/plain")})
    assert r.status_code == 415
    r = client.post("/api/humanizer/upload", files={"file": ("x.mid", b"pas un midi", "audio/midi")})
    assert r.status_code == 400 and "invalide" in r.json()["detail"]
    r = client.post("/api/humanizer/upload", files={"file": ("vide.mid", b"", "audio/midi")})
    assert r.status_code == 400
    assert client.get("/api/humanizer/result").status_code == 404


@pytest.mark.parametrize(("tool", "key", "download"), [
    ("articulations", "revision", "download"),
    ("humanizer", "source_id", "original"),
])
def test_midi_tronque_conserve_la_source(app_client, tool, key, download):
    path = f"/api/{tool}"
    data = _sample()
    response = app_client.post(f"{path}/upload", files={"file": ("source.mid", data)})
    assert response.status_code == 200
    ident = response.json()[key]
    bad = app_client.post(f"{path}/upload", files={"file": ("incomplet.mid", data[:4])})
    assert bad.status_code == 400
    assert "exportez de nouveau" in bad.json()["detail"]
    assert app_client.get(f"{path}/{download}", params={key: ident}).content == data


def test_upload_size_limit(client, monkeypatch):
    monkeypatch.setattr(hapi, "MAX_UPLOAD_BYTES", 100)
    r = _upload(client)
    assert r.status_code == 413


def test_humanize_roundtrip(client):
    src = _sample()
    _upload(client, src)
    r = client.post("/api/humanizer/humanize", json={
        "config": {"default": {"velocity_std": 10, "timing_std_ms": 12},
                   "tracks": {"1": {"exclude_below": 30}}},
        "seed": 42,
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["graine"] == 42
    assert body["writer"] == "surgical"
    assert body["nom_sortie"] == "morceau_humanise.mid"
    out = base64.b64decode(body["midi_b64"])
    pm_in, pm_out = load(src), load(out)
    assert note_counts(pm_out) == note_counts(pm_in)
    assert list(pm_out.get_tempo_changes()[1]) == pytest.approx(list(pm_in.get_tempo_changes()[1]))
    ks_in = sorted((n.start, n.end, n.velocity) for n in pm_in.instruments[1].notes if n.pitch == 24)
    ks_out = sorted((n.start, n.end, n.velocity) for n in pm_out.instruments[1].notes if n.pitch == 24)
    assert ks_in and len(ks_in) == len(ks_out)
    for before, after in zip(ks_in, ks_out):
        assert before == pytest.approx(after)  # notes exclues intactes
    assert body["stats"]["notes_traitees"] == 64 + 32
    assert body["config_appliquee"]["tracks"] == {"1": {"exclude_below": 30}}
    # nom de piste réécrit à l'identique (octets d'origine)
    names = [m.name for t in mido.MidiFile(file=io.BytesIO(out)).tracks for m in t if m.type == "track_name"]
    assert "GÃ¼iro" in names
    dl = client.get("/api/humanizer/result")
    assert dl.status_code == 200 and dl.content == out
    assert "morceau_humanise.mid" in dl.headers["content-disposition"]


def test_humanize_is_deterministic_with_seed(client):
    _upload(client)
    a = client.post("/api/humanizer/humanize", json={"seed": "7"}).json()["midi_b64"]
    b = client.post("/api/humanizer/humanize", json={"seed": 7}).json()["midi_b64"]
    assert a == b


def test_humanize_reports_corrections(client):
    _upload(client)
    r = client.post("/api/humanizer/humanize", json={
        "config": {"default": {"velocity_std": 999, "inconnu": 1}, "tracks": {"9": {"swing": 1}}},
        "curve_data": [[{"x": 0.5}, {"x": 0, "y": 80}, {"x": 1, "y": 300}]],
        "seed": "abc",
    })
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["config_appliquee"]["default"] == {"velocity_std": 40.0}
    text = " ".join(body["corrections"])
    assert "inconnu" in text and "tracks.9" in text and "curve_data[0]" in text and "graine" in text


def test_disabled_tracks_unchanged(client):
    src = _sample()
    _upload(client, src)
    r = client.post("/api/humanizer/humanize", json={"config": {"default": {"enabled": False}}, "seed": 1})
    body = r.json()
    assert body["stats"]["notes_modifiees"] == 0 and body["stats"]["pistes_traitees"] == 0
    out = load(base64.b64decode(body["midi_b64"]))
    for a, b in zip(load(src).instruments, out.instruments):
        assert [(n.start, n.end, n.velocity) for n in a.notes] == [(n.start, n.end, n.velocity) for n in b.notes]


def test_auto_generated_curves(client):
    _upload(client)
    r = client.post("/api/humanizer/humanize", json={"config": {"default": {
        "curve_auto_generate": True, "curve_target_strength": 0.5, "ensemble_phrase_seconds": 4}}, "seed": 3})
    body = r.json()
    assert r.status_code == 200
    assert body["generated_curves"] and len(body["curve_meta"]) == len(body["generated_curves"])


def test_curves_endpoint_params(client):
    _upload(client)
    r = client.post("/api/humanizer/curves", json={"phrase_seconds": 3.0})
    assert r.status_code == 200
    body = r.json()
    assert body["phrase_seconds"] == 3.0 and body["piste_reference"] == 0
    duration = load(_sample()).get_end_time()
    assert len(body["curves"]) == int(duration / 3.0) + 1
    r = client.post("/api/humanizer/curves", json={"phrase_seconds": 500})
    assert r.json()["phrase_seconds"] == 90.0
    assert client.post("/api/humanizer/curves", json={"method": "magie"}).status_code == 422


def test_curves_llm_without_ollama_falls_back(client, monkeypatch):
    monkeypatch.setattr(llm, "status", lambda force=False: {"ok": False, "model_available": False})
    _upload(client)
    body = client.post("/api/humanizer/curves", json={"method": "llm"}).json()
    assert all(m["method"] in ("heuristic", "vide", "cc") for m in body["meta"])


def test_technical_profile(client):
    _upload(client)
    body = client.get("/api/humanizer/technical-profile").json()
    assert body["fichier"]["tempo_bpm"] == 90.0
    assert body["fichier"]["duree_noire_s"] == pytest.approx(60 / 90, abs=1e-3)


@pytest.mark.parametrize("endpoint, service", [(llm.openrouter.URL, "OpenRouter"), ("http://localhost:11434", "Ollama")])
def test_ai_profile_unavailable(client, monkeypatch, endpoint, service):
    monkeypatch.setattr(llm, "OLLAMA_URL", endpoint)
    monkeypatch.setattr(llm, "status", lambda force=False: {"ok": False, "model_available": False})
    _upload(client)
    r = client.post("/api/humanizer/ai/profile", json={"prompt": "sobre"})
    assert r.status_code == 503
    assert service in r.json()["detail"]


def test_ai_profile_unusable_answer(client, monkeypatch):
    monkeypatch.setattr(llm, "status", lambda force=False: {"ok": True, "model_available": True})
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ("pas de json ici", "stop"))
    _upload(client)
    r = client.post("/api/humanizer/ai/profile", json={"prompt": ""})
    assert r.status_code == 422
    body = r.json()
    assert set(body) >= {"detail", "analyse", "brut"} and body["brut"] == "pas de json ici"


def test_ai_profile_ok(client, monkeypatch):
    answer = {"analyse": "Pièce calme.", "suggestions": [
        {"nom": "Sobre", "description": "discret",
         "parametres": {"default": {"velocity_std": 5, "downbeat_period": 0.6667},
                        "tracks": {"1": {"exclude_below": 30}, "99": {"swing": 1}}}}]}
    captured = {}

    def fake_chat(messages, **kwargs):
        captured["prompt"] = messages[-1]["content"]
        return json.dumps(answer), "stop"

    monkeypatch.setattr(llm, "status", lambda force=False: {"ok": True, "model_available": True})
    monkeypatch.setattr(llm, "chat", fake_chat)
    _upload(client)
    r = client.post("/api/humanizer/ai/profile", json={"prompt": "cinématique"})
    assert r.status_code == 200, r.text
    body = r.json()
    params = body["suggestions"][0]["parametres"]
    assert params["tracks"] == {"1": {"exclude_below": 30}}
    assert params["default"]["generate_cc_mode"] == "if_missing"
    assert "cinématique" in captured["prompt"] and "downbeat_period = 0.6667" in captured["prompt"]
    assert "recommandé 0.4-0.7" in captured["prompt"] and "Marcato" in captured["prompt"]


def test_original_and_stale_tabs(client):
    prefix = "/api/humanizer"
    assert client.get(prefix + "/original").status_code == 400
    first = _upload(client).json()["source_id"]
    r = client.get(prefix + "/original", params={"source_id": first})
    assert r.content == _sample()
    assert r.headers["cache-control"] == "no-store"
    second = _upload(client).json()["source_id"]
    assert first != second
    assert client.get(prefix + "/original", params={"source_id": first}).status_code == 409
    for route in ("/humanize", "/curves", "/ai/profile"):
        assert client.post(prefix + route, json={"source_id": first}).status_code == 409
    assert client.post(prefix + "/humanize", json={"source_id": second, "seed": 2}).is_success


def test_discard_finished_job_after_file_change():
    state = hapi.HumanizerState()
    first = state.load(_sample(), "premier.mid")
    state.load(_sample(), "second.mid")
    with pytest.raises(hapi.HTTPException) as exc:
        state.set_result("premier.mid", first.data, first)
    assert exc.value.status_code == 409
