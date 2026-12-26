"""Données isolées pour les essais de placement stéréo."""
from fastapi.testclient import TestClient

from suite.app import create_app


def client(tmp_path, monkeypatch):
    monkeypatch.delenv("STAGECAL_ENSEMBLES_USER", raising=False)
    return TestClient(create_app(tmp_path / "data"))
