"""Tests sur les fichiers réels de « fichiers test/ » (ignorés s'ils sont absents)."""

from __future__ import annotations

import os
import unicodedata

import numpy as np
import pytest
import soundfile as sf
from fastapi import FastAPI
from fastapi.testclient import TestClient
from scipy.signal import resample_poly

from conftest import real_file
from suite.calibration import step1
from suite.calibration.api import create_router

API = "/api/calibration"


@pytest.fixture
def client(tmp_path):
    router = create_router(tmp_path / "calibration")
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _upload(client, paths, names=None):
    names = names or [p.name for p in paths]
    files = [("files", (n, p.read_bytes(), "application/octet-stream")) for n, p in zip(names, paths)]
    r = client.post(f"{API}/upload", files=files)
    assert r.status_code == 200, r.text
    j = r.json()
    assert not j["rejected"], j["rejected"]
    return {f["label"]: f for f in j["accepted"]}


def _download(client, fid, tmp_path, name):
    d = client.get(f"{API}/download/{fid}")
    assert d.status_code == 200
    p = tmp_path / name
    p.write_bytes(d.content)
    return p


def test_equivalence_balance_violons(client, tmp_path):
    """Étape 2 désactivée = Balance : gains de référence et re-mesure des sorties."""
    paths = [real_file("Balance", f"Violin_{a}.aiff") for a in ("Legato", "Long", "Marcato", "Staccato")]
    files = _upload(client, paths)
    assert files["Violin_Marcato"]["fallback"] and files["Violin_Staccato"]["fallback"]
    out = client.post(f"{API}/calibrate", json={"mode": "reference", "reference": files["Violin_Long"]["id"],
                                               "step2": False}).json()
    cal = out["calibration"]
    assert cal["reference_label"] == "Violin_Long" and cal["target_drop_db"] == 0
    gains = {r["articulation"]: r["gain_db"] for r in out["report"]}
    assert gains["Violin_Legato"] == pytest.approx(-1.46, abs=1e-9)
    assert gains["Violin_Long"] == pytest.approx(0.0, abs=1e-9)
    assert all(r["gain2_db"] == 0 for r in out["report"])
    for r in out["report"]:
        p = _download(client, r["id"], tmp_path, r["file"])
        assert sf.info(str(p)).subtype == "PCM_16" and p.suffix == ".aiff"
        lufs, peak, _, _ = step1.measure(*step1.load_file(p, dtype="float64"))
        assert lufs == pytest.approx(cal["target"], abs=0.05), r["articulation"]
        assert peak <= -1.0 + 0.01


def test_true_peak_par_blocs_identique_a_l_ancienne_methode():
    p = real_file("OrchestraCal", "Orchestre", "Celli Spiccato_1.aif")
    data64, _ = sf.read(str(p))
    up = resample_poly(data64, up=4, down=1, axis=0)
    old = float(20 * np.log10(np.max(np.abs(up)) + 1e-12))
    del up
    new = step1.true_peak_db(step1.load_file(p)[0])
    assert new == pytest.approx(old, abs=0.01)
    # petits blocs (frontières nombreuses) : toujours identique
    assert step1.true_peak_db(data64, block=4096) == pytest.approx(old, abs=1e-9)


ORCHESTRE = {
    "Double Bass Tenuto_1.aif": "strings_section_full",
    "Celli Spiccato_1.aif": "strings_section_full",
    "Trumpets Staccato_1.aif": "trumpet",
    "Tuba Tenuto_1.aif": "tuba",
    "Horns Legato_1.aif": "horn",
}


def test_etape2_orchestre(client, tmp_path):
    paths = [real_file("OrchestraCal", "Orchestre", n) for n in ORCHESTRE]
    files = _upload(client, paths)
    out = client.post(f"{API}/calibrate", json={"mode": "mean", "step2": True, "table": "forte"}).json()
    assert out["calibration"]["complete"]
    rows = {r["name"]: r for r in out["report"]}
    for name, key in ORCHESTRE.items():
        r = rows[name]
        assert r["weight_key"] == key, name
        assert "MARK" in r["chunks_copied"] and "LGWV" not in r["chunks_copied"]
        p = _download(client, r["id"], tmp_path, r["file"])
        assert step1.true_peak_db(step1.load_file(p)[0]) <= -1.0 + 1e-3, name
    assert files


@pytest.mark.slow
def test_etape2_big_band(client, tmp_path):
    names = ["Timbales.aif", "Piano.aif"]
    paths = [real_file("OrchestraCal", "Big Band", n) for n in names]
    guiro = next((p for p in real_file("OrchestraCal", "Big Band").iterdir()
                  if unicodedata.normalize("NFC", p.name) == "Güiro.aif"), None)
    if guiro is None:
        pytest.skip("Güiro.aif absent")
    paths.append(guiro)
    files = _upload(client, paths, [p.name for p in paths])   # nom NFD tel que sur disque
    assert set(files) == {"Timbales", "Piano", "Güiro"}
    out = client.post(f"{API}/calibrate", json={"mode": "mean", "step2": True}).json()
    keys = {r["articulation"]: r["weight_key"] for r in out["report"]}
    assert keys == {"Timbales": "timpani", "Piano": "piano_orchestral", "Güiro": "guiro"}
    for r in out["report"]:
        p = _download(client, r["id"], tmp_path, r["file"])
        assert step1.true_peak_db(step1.load_file(p)[0]) <= -1.0 + 1e-3, r["articulation"]
        os.unlink(p)
