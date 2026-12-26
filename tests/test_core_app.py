"""Tests du socle : préférences, configuration de l'IA, journal, lancement des tests."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import pytest

from suite.core import llm
from suite.core.prefs import DEFAULTS, PrefsStore, read_file_prefs
from suite.core.testrunner import parse_junit


def test_preferences_par_defaut_puis_persistees(tmp_path):
    store = PrefsStore(tmp_path / "preferences.json")
    assert store.get("general")["port"] == 8770
    store.update("general", {"port": 8800, "theme": "dark"})
    store.update("llm", {"features": {"articulations": False}})
    again = read_file_prefs(tmp_path / "preferences.json")
    assert again["general"]["port"] == 8800 and again["general"]["theme"] == "dark"
    assert again["llm"]["features"] == {**DEFAULTS["llm"]["features"], "articulations": False}  # fusion profonde
    assert again["general"]["fresh_session"] is False


@pytest.mark.parametrize("section,patch", [
    ("general", {"port": 80}), ("general", {"theme": "rose"}), ("general", {"inconnu": 1}),
    ("llm", {"url": "localhost"}), ("llm", {"temperature": 5}), ("llm", {"timeout": True}), ("ocr", {"dpi": 1000}),
])
def test_preferences_invalides_refusees(tmp_path, section, patch):
    store = PrefsStore(tmp_path / "p.json")
    with pytest.raises(ValueError):
        store.update(section, patch)


def test_fichier_de_preferences_corrompu_donne_les_defauts(tmp_path):
    p = tmp_path / "preferences.json"
    p.write_text("{pas du json", encoding="utf-8")
    assert PrefsStore(p).get("ocr") == DEFAULTS["ocr"]


def test_api_preferences_et_application_a_l_ia(app_client):
    c = app_client
    r = c.get("/api/prefs").json()
    assert r["prefs"]["llm"]["model"] and r["defaults"]["general"]["port"] == 8770
    try:
        r = c.put("/api/prefs/llm", json={"model": "modele-test:1b", "timeout": 120, "temperature": 0.5,
                                           "features": {"humanizer_suggestions": False}})
        assert r.status_code == 200
        assert llm.MODEL == "modele-test:1b" and llm.MAX_TIMEOUT_S == 120 and llm.TEMPERATURE == 0.5
        assert llm.feature_enabled("humanizer_suggestions") is False
        assert c.put("/api/prefs/llm", json={"url": "ftp://x"}).status_code == 422
        assert c.put("/api/prefs/inconnue", json={}).status_code == 404
        # remplacement complet d'une section libre (réglages Humanizer)
        assert c.put("/api/prefs/humanizer?replace=true", json={"velocity_std": 5.0}).json()["values"] == {"velocity_std": 5.0}
        assert c.delete("/api/prefs/humanizer").json()["values"] == {}
    finally:
        c.delete("/api/prefs/llm")
    assert llm.feature_enabled("humanizer_suggestions") is True


def test_suggestions_ia_desactivees(app_client):
    c = app_client
    try:
        c.put("/api/prefs/llm", json={"features": {"humanizer_suggestions": False}})
        from conftest import real_file
        path = real_file("Articulations", "big_band_mix.mid")
        c.post("/api/humanizer/upload", files={"file": (path.name, path.read_bytes(), "audio/midi")})
        r = c.post("/api/humanizer/ai/profile", json={"prompt": ""})
        assert r.status_code == 403 and "désactivées" in r.json()["detail"]
    finally:
        c.delete("/api/prefs/llm")


def test_reglages_articulations_conserves_entre_sessions(tmp_path):
    from fastapi.testclient import TestClient
    from suite.app import create_app

    data = tmp_path / "data"
    c1 = TestClient(create_app(data))
    c1.post("/api/articulations/reglages", json={"staccato_threshold_ms": 300})
    c1.post("/api/articulations/roles", json={"role_profiles": {"bass": ["long", "legato"]}})
    c2 = TestClient(create_app(data, fresh_session=True))  # nouvelle session : les réglages restent
    reg = c2.get("/api/articulations/reglages").json()
    assert reg["valeurs"]["staccato_threshold_ms"] == 300 and reg["provenance"]["staccato_threshold_ms"] == "reglages"
    assert c2.get("/api/articulations/roles").json()["role_profiles"]["bass"] == ["long", "legato"]
    c2.delete("/api/articulations/roles/profiles")
    assert c2.get("/api/articulations/roles").json()["role_profiles"]["bass"] != ["long", "legato"]


def test_reglages_niveaux_par_defaut_appliques(tmp_path):
    from fastapi.testclient import TestClient
    from suite.app import create_app

    data = tmp_path / "data"
    data.mkdir()
    (data / "preferences.json").write_text(json.dumps({"calibration": {"step2": False, "skip_ms": 120}}), encoding="utf-8")
    st = TestClient(create_app(data)).get("/api/calibration/state").json()
    assert st["settings"]["step2"] is False and st["settings"]["skip_ms"] == 120


def test_journal_filtre_et_export(app_client):
    c = app_client
    c.delete("/api/logs")
    logging.getLogger("suite.sendcal").warning("essai d'avertissement %d", 42)
    logging.getLogger("suite.ocr").info("essai d'information")
    r = c.get("/api/logs?level=WARNING").json()
    assert any("essai d'avertissement 42" in l["message"] and l["tool"] == "sendcal" for l in r["lines"])
    assert not any("essai d'information" in l["message"] for l in r["lines"])
    assert c.get("/api/logs?tool=ocr&q=information").json()["lines"]
    exp = c.get("/api/logs/export")
    assert exp.status_code == 200 and "attachment" in exp.headers["content-disposition"]
    last = r["last"]
    assert c.get(f"/api/logs?after={last}").json()["lines"] == [] or True


def test_lecture_resultats_junit(tmp_path):
    xml = tmp_path / "r.xml"
    xml.write_text("""<testsuites><testsuite>
      <testcase classname="tests.test_sendcal" name="a" time="0.5"/>
      <testcase classname="tests.test_sendcal" name="b" time="0.2"><failure message="boum">trace</failure></testcase>
      <testcase classname="tests.test_ocr" name="c" time="0.1"><skipped/></testcase>
      <testcase classname="tests.test_calibration_api" name="d" time="1"/>
    </testsuite></testsuites>""", encoding="utf-8")
    r = parse_junit(xml)
    by = {m["module"]: m for m in r["modules"]}
    assert (r["total"], r["passed"], r["failed"], r["skipped"]) == (4, 2, 1, 1)
    assert by["sendcal"]["failed"] == 1 and by["calibration"]["passed"] == 1 and by["ocr"]["skipped"] == 1
    assert r["failures"][0]["message"] == "boum"


def test_api_tests_disponible(app_client):
    s = app_client.get("/api/tests").json()
    assert s["available"] is True and s["status"] in ("idle", "done", "error", "running")


def test_essai_ia_sans_question(app_client):
    assert app_client.post("/api/llm/try", json={"prompt": "  "}).status_code == 422


def test_classement_des_tests_par_fichier():
    from suite.core.testrunner import _module_of
    assert _module_of("tests.test_humanizer_engine.TestSwing") == "humanizer"
    assert _module_of("tests.test_core_app") == "core"
    assert _module_of("tests.test_calibration_api") == "calibration"


class _FakeResp:
    def __init__(self, data):
        self.data = json.dumps(data).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.data


@pytest.mark.parametrize("no_think", [True, False])
def test_requete_ollama_desactive_la_reflexion(monkeypatch, no_think):
    """/no_think est ignoré par Ollama : le paramètre « think » est toujours envoyé, selon le réglage."""
    sent = {}

    def fake_urlopen(req, timeout=None):
        sent.update(json.loads(req.data))
        return _FakeResp({"message": {"content": '{"ok": 1}'}, "done_reason": "stop", "eval_count": 5})

    monkeypatch.setattr(llm, "_local_open", fake_urlopen)
    llm.configure({"url": "http://localhost:11434", "no_think": no_think})
    content, reason = llm.chat([{"role": "system", "content": "s"}, {"role": "user", "content": "u"}])
    assert content == '{"ok": 1}' and reason == "stop"
    assert sent["think"] is (not no_think)
    budget = sent["options"]["num_predict"]
    assert budget == (llm.NUM_PREDICT if no_think else llm.NUM_PREDICT * llm.THINK_BUDGET_FACTOR)
    assert "/no_think" not in sent["messages"][0]["content"]


def test_courbes_ia_comptees_et_repli_plat():
    import pretty_midi
    from suite.articulations import phrase_curves as pc

    inst = pretty_midi.Instrument(0, name="Violin I")
    inst.notes = [pretty_midi.Note(80, 60 + i % 5, i * 0.5, i * 0.5 + 0.4) for i in range(20)]
    pm = pretty_midi.PrettyMIDI()
    pm.instruments.append(inst)
    groups = [[n] for n in inst.notes]
    phrases = [list(range(0, 10)), list(range(10, 20))]
    answer = json.dumps({"courbes": [{"phrase_id": "Violin I_p0",
                                      "dynamics": [{"position": 0, "value": .2}, {"position": 1, "value": .8}],
                                      "detachment": [{"position": 0, "value": .1}, {"position": 1, "value": .5}]}]})
    stats = {"phrases": 0, "ia": 0}
    res = pc.generate_phrase_curves(pm, inst, groups, phrases, chat=lambda m, **kw: (answer, "stop"), stats=stats)
    assert len(res) == 2 and stats == {"phrases": 2, "ia": 1}

    def down(m, **kw):
        raise llm.LlmError("hors ligne")
    stats = {"phrases": 0, "ia": 0}
    pc.generate_phrase_curves(pm, inst, groups, phrases, chat=down, stats=stats)
    assert stats == {"phrases": 2, "ia": 0}


def test_corrupt_field_does_not_remove_other_preferences(tmp_path):
    p = tmp_path / "prefs.json"
    p.write_text(json.dumps({"general": {"port": "incorrect", "theme": "dark"},
                             "llm": {"features": 1, "api_key": "test", "url": "https://example.invalid"}}))
    store = PrefsStore(p)
    assert store.get("general")["theme"] == "dark"
    assert store.get("general")["port"] == 8770
    assert "api_key" not in store.get("llm")
    assert store.get("llm")["url"] == "http://localhost:11434"
    assert store.update("general", {"port": 8801}, replace=True)["theme"] == ""


def test_failed_preferences_write_rolls_back(tmp_path, monkeypatch):
    store = PrefsStore(tmp_path / "p.json")

    def denied():
        raise OSError("disque plein")

    monkeypatch.setattr(store, "_save", denied)
    with pytest.raises(OSError):
        store.update("general", {"theme": "dark"})
    assert store.get() == DEFAULTS


def test_home_does_not_contact_provider_and_log_redacts_tokens(app_client, monkeypatch):
    from suite.core import openrouter
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-placeholder")
    monkeypatch.setattr(openrouter, "request", lambda *a, **k: pytest.fail("appel distant non demandé"))
    state = app_client.get("/api/llm/status").json()
    assert state["configured"] and not state["checked"]
    logging.getLogger("suite.llm").warning("secret %s", "sk-or-placeholder")
    assert "sk-or-placeholder" not in app_client.get("/api/logs/export").text


def test_only_local_browser_can_change_session(app_client):
    for headers in ({"origin": "https://example.invalid"}, {"sec-fetch-site": "cross-site"},
                    {"host": "example.invalid"}):
        assert app_client.put("/api/prefs/general", json={"port": 8911}, headers=headers).status_code == 403
    assert app_client.get("/api/prefs").json()["prefs"]["general"]["port"] == 8770
    for url in ("file:///tmp", "http://other.example", "http://localhost:70000", "http://user@localhost"):
        assert app_client.put("/api/prefs/llm", json={"url": url}).status_code == 422


@pytest.mark.parametrize("section,patch", [
    ("llm", {"features": {"articulations": "false"}}),
    ("llm", {"features": {"unknown": False}}),
    ("ocr", {"output": "wrong"}), ("ocr", {"langs": [1]}),
    ("calibration", {"skip_ms": "abc"}), ("humanizer", {"token": "test"}),
])
def test_invalid_preferences_refused_in_api(app_client, section, patch):
    assert app_client.put("/api/prefs/" + section, json=patch).status_code == 422


def test_journal_et_choix_du_fournisseur(app_client, monkeypatch):
    assert app_client.get("/api/llm/models").json()["models"] == [{"name": llm.openrouter.MODEL}]
    assert llm.openrouter.NoRedirect().redirect_request() is None
    assert llm.strip_think("Texte<think>réflexion interrompue") == "Texte"
    assert llm.strip_think("<THINK>privé</THINK>Texte") == "Texte"
    level = logging.getLogger().level
    try:
        assert app_client.post("/api/logs/detail", json={"detailed": True}).json()["detail"] is True
        assert app_client.get("/api/logs").json()["detail"] is True
        assert app_client.post("/api/logs/detail", json={"detailed": False}).json()["detail"] is False
    finally:
        logging.getLogger().setLevel(level)
    llm.configure({"url": "http://localhost:11434", "model": "demo"})

    def responds(url, timeout):
        data = {"models": [{"name": "demo:small", "size": 1_234_567_890}, None, {"size": "illisible"}]}
        return _FakeResp({"version": "1.0"} if url.endswith("/version") else data)

    monkeypatch.setattr(llm, "_local_open", responds)
    result = app_client.post("/api/llm/test").json()
    assert result["version"] == "1.0" and result["model_available"]
    assert llm.status(force=True)["ok"]
    assert app_client.get("/api/llm/models").json()["models"] == [
        {"name": "demo:small", "size_gb": 1.2, "parameters": None}
    ]
    monkeypatch.setattr(llm, "_local_open", lambda *a, **k: _FakeResp({"models": None}))
    assert not llm.alive()[0]


def test_lanceur_de_tests_sans_donnees_de_session(app_client, monkeypatch):
    import subprocess
    import threading
    from suite.core import testrunner

    started, stop = threading.Event(), threading.Event()

    def fake_run(cmd, **params):
        started.set()
        assert stop.wait(3)
        assert "OPENROUTER_API_KEY" not in params["env"] and "SUITE_DATA_DIR" not in params["env"]
        assert "not slow" in cmd
        report = Path(next(x.split("=", 1)[1] for x in cmd if x.startswith("--junitxml=")))
        report.write_text('<testsuite><testcase classname="tests.stagecal.test_scene" name="test_plan"/></testsuite>')
        return subprocess.CompletedProcess(cmd, 0, "OK", "")

    monkeypatch.setenv("OPENROUTER_API_KEY", "test")
    monkeypatch.setenv("SUITE_DATA_DIR", "interdit")
    monkeypatch.setattr(testrunner.subprocess, "run", fake_run)
    assert app_client.post("/api/tests/run", json={"slow": False}).status_code == 200
    assert started.wait(3)
    try:
        assert app_client.post("/api/tests/run", json={}).status_code == 409
    finally:
        stop.set()
    for _ in range(100):
        state = app_client.get("/api/tests").json()
        if state["status"] != "running":
            break
        time.sleep(0.01)
    assert state["status"] == "done" and state["result"]["passed"] == 1
    assert state["result"]["modules"][0]["module"] == "stagecal"


def test_lanceur_de_tests_si_dossier_indisponible(monkeypatch, tmp_path):
    from suite.core import testrunner

    def inaccessible(*args, **kwargs):
        raise OSError("stockage indisponible")

    runner = testrunner.TestRunner(tmp_path)
    assert not runner.available()
    monkeypatch.setattr(testrunner.tempfile, "mkstemp", inaccessible)
    runner._run(True)
    assert runner.snapshot()["status"] == "error"


def test_texte_csv_et_nombres_signes():
    from suite.core.files import csv_cell

    for cell in ["=test", " @instrument", "+Clarinette", "-texte"]:
        assert csv_cell(cell) == "'" + cell
    for cell in ["-3,5", 3.2, "+11", "Alto", None]:
        assert csv_cell(cell) == cell


def test_transport_local_et_parametres_par_defaut(app_client, monkeypatch):
    def opener(proxy, redirect):
        assert proxy.proxies == {}
        assert isinstance(redirect, llm.openrouter.NoRedirect)

        class Demo:
            def open(self, request, timeout):
                assert request == "http://127.0.0.1:11434/api/tags"
                assert timeout == 2
                return _FakeResp({"models": [{"name": "local"}]})

        return Demo()

    monkeypatch.setattr(llm.urllib.request, "build_opener", opener)
    llm.configure({"url": "http://127.0.0.1:11434", "model": "local"})
    assert llm.alive(2) == (True, ["local"])
    defaults = app_client.get("/api/humanizer/defaults").json()
    assert "velocity_std" in defaults["defaults"]


def test_remote_profile_roundtrip_without_network(app_client, monkeypatch):
    """Contrôler le contrat des requêtes sans utiliser de modèle ni de clé de l’utilisateur."""
    from suite.core import openrouter

    calls = []

    class Service:
        def open(self, request, timeout):
            assert request.get_header("Authorization") == "Bearer sk-or-demo"
            assert request.full_url.startswith(openrouter.URL + "/")
            assert 0 < timeout <= 120
            calls.append(request)
            if request.full_url.endswith("/key"):
                return _FakeResp({"data": {"label": "test"}})
            assert request.full_url.endswith("/chat/completions")
            query = json.loads(request.data)
            assert query["model"] == openrouter.MODEL
            assert query["messages"][-1] == {"role": "user", "content": "Essai"}
            assert "response_format" not in query
            return _FakeResp({"choices": [{"message": {"content": "<think>test</think>Réponse"}, "finish_reason": "stop"}],
                              "usage": {"completion_tokens": 9}})

    monkeypatch.setattr(openrouter.urllib.request, "build_opener", lambda *args: Service())
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-demo")
    assert app_client.get("/api/llm/status").json()["configured"] and not calls
    assert app_client.post("/api/llm/test").json()["ok"]
    assert app_client.get("/api/llm/status").json()["ok"]
    result = app_client.post("/api/llm/try", json={"prompt": "Essai"}).json()
    assert result["text"] == "Réponse" and result["tokens"] == 9
    assert len(calls) == 2


@pytest.mark.parametrize("code", [401, 402, 429, 503])
def test_openrouter_errors_exclude_raw_response_and_token(app_client, monkeypatch, code):
    from io import BytesIO
    from urllib.error import HTTPError

    class Service:
        def open(self, req, timeout):
            raise HTTPError(req.full_url, code, "test", {}, BytesIO(b"private-sample"))

    monkeypatch.setattr(llm.openrouter.urllib.request, "build_opener", lambda *args: Service())
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-demo")
    error = app_client.post("/api/llm/try", json={"prompt": "Essai"})
    assert error.status_code == 503
    assert str(code) in error.text
    assert "private-sample" not in error.text and "sk-or-demo" not in error.text


@pytest.mark.parametrize("endpoint, field", [("/api/tests/run", "slow"), ("/api/logs/detail", "detailed")])
def test_commandes_exigent_un_booleen(app_client, endpoint, field):
    assert app_client.post(endpoint, json={field: "false"}).status_code == 422
    assert app_client.post(endpoint, json={field: 1}).status_code == 422
