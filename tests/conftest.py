"""Fixtures communes : dossier des fichiers de test réels et clients HTTP."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Fichiers réels fournis avec le projet : « ../fichiers test/<Outil>/ »
TEST_FILES = Path(os.environ.get("SUITE_TEST_FILES", ROOT.parent / "fichiers test"))


def real_file(*parts: str) -> Path:
    """Chemin d'un fichier de test réel ; le test est ignoré s'il est absent."""
    path = TEST_FILES.joinpath(*parts)
    mapping = TEST_FILES / "corpus.local.json"
    if not path.exists() and mapping.is_file():
        aliases = json.loads(mapping.read_text(encoding="utf-8"))
        relative = aliases.get(Path(*parts).as_posix())
        if relative:
            path = (TEST_FILES / relative).resolve()
            if TEST_FILES.resolve() not in path.parents:
                raise ValueError("Le fichier de test doit rester dans le corpus local.")
    if not path.exists():
        pytest.skip(f"fichier de test absent : {path}")
    return path


@pytest.fixture(scope="session")
def test_files() -> Path:
    return TEST_FILES


@pytest.fixture
def router_client(tmp_path):
    """Client HTTP pour un seul routeur : ``router_client(create_router, *args)``."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    def make(factory, *args):
        app = FastAPI()
        app.include_router(factory(*args))
        return TestClient(app)

    return make


@pytest.fixture
def app_client(tmp_path):
    """Client HTTP de l'application complète, avec un dossier de données temporaire."""
    from fastapi.testclient import TestClient

    from suite.app import create_app

    return TestClient(create_app(tmp_path / "data"))


@pytest.fixture(autouse=True)
def _isolation_des_preferences(monkeypatch, tmp_path):
    """Chaque test repart sans magasin de préférences ni configuration IA modifiée."""
    from suite.core import llm, prefs

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(llm.openrouter, "KEY_FILE", tmp_path / "test.key")
    llm._status_cache.update(t=0, value=None)
    saved = (llm.MODEL, llm.OLLAMA_URL, llm.MAX_TIMEOUT_S, llm.TEMPERATURE, llm.NUM_PREDICT, llm.NO_THINK, dict(llm.FEATURES))
    yield
    prefs._STORE = None
    (llm.MODEL, llm.OLLAMA_URL, llm.MAX_TIMEOUT_S, llm.TEMPERATURE, llm.NUM_PREDICT, llm.NO_THINK) = saved[:6]
    llm.FEATURES.clear()
    llm.FEATURES.update(saved[6])
