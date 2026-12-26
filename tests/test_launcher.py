"""Contrôles du lanceur sans créer de serveur ni de fenêtre."""

import io
import json
import sys

import pytest
import uvicorn

import run
import suite.app
from suite import __version__


def test_reconnaissance_instance(tmp_path, monkeypatch):
    info = {"application": "orchestra-suite", "version": __version__, "data_dir": str(tmp_path)}
    class Connection:
        status = 200
        body = None

        def __init__(self, host, port, timeout):
            assert host == "127.0.0.1" and port == 8770 and timeout <= 1

        def request(self, method, path):
            assert (method, path) == ("GET", "/api/version")

        def getresponse(self):
            response = io.BytesIO(self.body or json.dumps(info).encode())
            response.status = self.status
            return response

        def close(self):
            pass

    monkeypatch.setattr(run, "HTTPConnection", Connection)
    assert run.is_suite(8770, tmp_path)
    assert not run.is_suite(8770, tmp_path / "autre")
    info["version"] = "1.0"
    assert not run.is_suite(8770, tmp_path)
    info["version"] = __version__
    Connection.status = 302
    assert not run.is_suite(8770, tmp_path)
    Connection.status = 200
    Connection.body = b"non-json"
    assert not run.is_suite(8770, tmp_path)


def test_demarrage_instance_existante(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SUITE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "argv", ["run.py", "--fresh", "--port", "8789"])
    opened = []
    monkeypatch.setattr(run.webbrowser, "open", opened.append)
    monkeypatch.setattr(run, "port_in_use", lambda port: True)
    monkeypatch.setattr(run, "is_suite", lambda port, data: data == tmp_path)
    assert run.main() == 0
    assert opened == ["http://127.0.0.1:8789"]
    assert "Aucun fichier" in capsys.readouterr().out
    monkeypatch.setattr(run, "is_suite", lambda port, data: False)
    assert run.main() == 1
    assert len(opened) == 1
    monkeypatch.setattr(sys, "argv", ["run.py", "--port", "1"])
    with pytest.raises(SystemExit):
        run.main()


def test_session_selon_lancement(tmp_path, monkeypatch):
    monkeypatch.setenv("SUITE_DATA_DIR", str(tmp_path))
    (tmp_path / "preferences.json").write_text(json.dumps({
        "general": {"fresh_session": True, "port": 8855, "open_browser": False}
    }))
    monkeypatch.setattr(run, "port_in_use", lambda port: False)
    monkeypatch.setattr(suite.app, "create_app", lambda fresh_session: fresh_session)
    seen = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.append((app, kw["port"], kw["host"])))
    for args in ([], ["--launcher"], ["--port", "8789", "--no-browser"]):
        monkeypatch.setattr(sys, "argv", ["run.py", *args])
        assert run.main() == 0
    assert seen == [(False, 8855, "127.0.0.1"), (True, 8855, "127.0.0.1"), (False, 8789, "127.0.0.1")]


def test_detection_port_et_ouverture(monkeypatch):
    import socket

    class Sock:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def settimeout(self, value):
            assert value < 1

        def connect_ex(self, endpoint):
            return 0 if endpoint == ("127.0.0.1", 8770) else 1

    monkeypatch.setattr(socket, "socket", lambda *a: Sock())
    assert not run.port_in_use(8800)
    opened = []
    monkeypatch.setattr(run.webbrowser, "open", opened.append)
    run.open_when_ready("http://127.0.0.1:8770", 8770)
    assert len(opened) == 1


def test_option_fresh_explicite_du_lanceur(tmp_path, monkeypatch):
    monkeypatch.setenv("SUITE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(run, "port_in_use", lambda port: False)
    monkeypatch.setattr(sys, "argv", ["run.py", "--launcher", "--fresh", "--no-browser"])
    monkeypatch.setattr(suite.app, "create_app", lambda fresh_session: fresh_session)
    seen = []
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.append(app))
    assert run.main() == 0
    assert seen == [True]


def test_un_autre_port_ne_permet_pas_de_vider_une_session_ouverte(tmp_path, monkeypatch, capsys):
    data = tmp_path / "session"
    monkeypatch.setenv("SUITE_DATA_DIR", str(data))
    monkeypatch.setattr(run, "port_in_use", lambda port: False)
    monkeypatch.setattr(sys, "argv", ["run.py", "--port", "8822", "--fresh", "--no-browser"])
    monkeypatch.setattr(suite.app, "create_app", lambda **kw: pytest.fail("Ouverture concurrente du dossier"))
    with run.reserve_workspace(data):
        with run.reserve_workspace(tmp_path / "autre"):
            assert run.main() == 1
            assert "Aucun fichier" in capsys.readouterr().out
    with run.reserve_workspace(data) as lock:
        assert not lock.closed


def test_erreur_acces_dossier_expliquee(tmp_path, monkeypatch, capsys):
    invalid = tmp_path / "fichier"
    invalid.write_bytes(b"test")
    monkeypatch.setenv("SUITE_DATA_DIR", str(invalid))
    monkeypatch.setattr(run, "port_in_use", lambda port: False)
    monkeypatch.setattr(sys, "argv", ["run.py", "--no-browser"])
    assert run.main() == 1
    assert "dossier de travail" in capsys.readouterr().out
    assert invalid.read_bytes() == b"test"
