"""Contrat public du dépôt, de la documentation et du paquet de sources."""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import re
from zipfile import ZipFile

from scripts import distribution
from suite import __version__

ROOT = Path(__file__).resolve().parents[1]
WIKI = ROOT / "docs/wiki"
OPERATIONS = re.compile(r"`((?:GET|DELETE|PUT|POST|PATCH) /api/[a-z0-9._{}/-]+)`")
LINKS = re.compile(r"\]\(([^)]+)\)")
JSON_BLOCK = re.compile(r"```json\n(.*?)\n```", re.S)


def test_reference_http_identique_au_schema(app_client):
    schema = app_client.get("/openapi.json").json()
    methods = {"get", "put", "post", "delete", "patch"}
    actual = [f"{method.upper()} {path}" for path, operations in schema["paths"].items()
              for method in operations if method in methods]
    documented = OPERATIONS.findall((WIKI / "api.md").read_text(encoding="utf-8"))
    indexed = OPERATIONS.findall((WIKI / "index-code.md").read_text(encoding="utf-8"))
    english = OPERATIONS.findall((WIKI / "en/api.md").read_text(encoding="utf-8"))
    assert actual and Counter(actual) == Counter(documented) == Counter(indexed) == Counter(english)
    assert f"{len(actual)} opérations" in (WIKI / "README.md").read_text(encoding="utf-8")
    assert schema["info"]["version"] == __version__


def test_liens_du_depot_et_exemples_json():
    pages = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]
    counts = {}
    for page in pages:
        content = page.read_text(encoding="utf-8")
        for target in LINKS.findall(content):
            if target.startswith(("https://", "http://", "#")):
                continue
            name, _, anchor = target.partition("#")
            file = (page.parent / name).resolve()
            assert file.is_relative_to(ROOT) and file.is_file(), (page, target)
            if re.fullmatch(r"L\d+", anchor):
                if file not in counts:
                    counts[file] = len(file.read_text(encoding="utf-8").splitlines())
                assert 1 <= int(anchor[1:]) <= counts[file], target
        for example in JSON_BLOCK.findall(content):
            assert isinstance(json.loads(example), dict), page
    assert len(counts) > 30


def test_exemple_de_scene_en_lecture_seule(app_client):
    sample, = JSON_BLOCK.findall((WIKI / "scene.md").read_text(encoding="utf-8"))
    payload = json.loads(sample)
    assert payload["apercu"] is True
    before = app_client.get("/api/stagecal/projet").json()
    r = app_client.post("/api/stagecal/analyse", json=payload)
    assert r.status_code == 200 and len(r.json()["resultats"]) == 2
    assert app_client.get("/api/stagecal/projet").json() == before


def test_version_et_ressources_livrees():
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{__version__}"' in project
    assert f"Version {__version__}" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"## {__version__}" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    for name in distribution.REQUIRED:
        assert (ROOT / name).is_file() and distribution.allowed(name), name
    for name in distribution.ASSETS:
        assert json.loads((ROOT / name).read_text(encoding="utf-8"))
    for name in ("data/preferences.json", ".env", "openrouter.key", "web/archive.zip",
                 "tests/morceau.mid", "suite/stagecal/data/ensembles.json", "web/.secret.js"):
        assert not distribution.allowed(name)
    assert distribution.PRIVATE.search(b"sk-or-" + b"0" * 24)
    assert distribution.PRIVATE.search(b"/Users/" + b"exemple/projet")


def test_archive_reproductible_et_lanceur_executable(tmp_path, monkeypatch):
    monkeypatch.setattr(distribution, "ROOT", tmp_path)
    files = {"Orchestra Suite.command": b"#!/bin/bash\n", "README.md": b"# Test"}
    archive = distribution.package(files, __version__)
    assert archive.read_bytes() == distribution.package(files, __version__).read_bytes()
    with ZipFile(archive) as contents:
        assert contents.testzip() is None
        entry = contents.getinfo(f"OrchestraSuite-{__version__}/Orchestra Suite.command")
        assert entry.external_attr >> 16 & 0o777 == 0o755


def test_manuel_hors_ligne_lie_aux_ecrans(app_client):
    from suite.core.manual import CHAPTERS
    pages = app_client.get("/api/manuel").json()["pages"]
    assert [page["id"] for page in pages] == list(CHAPTERS.values())
    assert len(pages) == 9
    for name, page in zip(CHAPTERS, pages):
        assert (WIKI / name).read_text(encoding="utf-8").startswith("# " + page["title"] + "\n")
        if page["id"] != "api":
            assert (ROOT / "web/js/tools" / (page["id"] + ".js")).is_file()
        html = page["html"]
        assert "<h2>" in html and "<h1>" not in html and "<img" not in html and "<script" not in html
        for href in re.findall(r'href="([^"]+)"', html):
            assert href in ("/api/docs", "/openapi.json") or href in {
                "#/manuel?section=" + tool for tool in CHAPTERS.values()
            }
    assert '<a href="#/manuel?section=stagecal">' in pages[-1]["html"]
    assert '<a href="/openapi.json"' in pages[-1]["html"] and "<table>" in pages[-1]["html"]


def test_manuel_ignore_html_et_ressources_externes():
    from markdown_it import MarkdownIt
    from suite.core.manual import _chapter

    source = ("# Test\n\n<script>inactif()</script>\n\n[fiche](https://example.org/ref) "
              "![image](https://example.org/photo) et [API](api.md).")
    _, html = _chapter(MarkdownIt("commonmark", {"html": False}), source)
    assert "fiche" in html and "https://" not in html and "<script>" not in html
    assert "<img" not in html and '<a href="#/manuel?section=api">API</a>' in html


def test_application_et_documentation_sans_scripts_distants(app_client):
    for path in ("/", "/api/docs"):
        response = app_client.get(path)
        assert response.status_code == 200
        assert "default-src 'self'" in response.headers["Content-Security-Policy"]
        assert "<script>" not in response.text
        resources = re.findall(r'<(?:link|script) [^>]*(?:src|href)="([^"]+)"', response.text)
        assert len(resources) >= 3
        for address in resources:
            assert address.startswith("/") and not address.startswith("//")
            asset = app_client.get(address)
            assert asset.status_code == 200 and len(asset.content) > 40
            if address.endswith(".js"):
                assert "javascript" in asset.headers["content-type"]
    assert "validatorUrl: null" in app_client.get("/js/swagger.js").text
