"""Tests B5 : solo de bande (passe-bande nivelé contre A) et bypass."""

from __future__ import annotations

import io

import numpy as np
import soundfile as sf

from .conftest import RATE
from suite.tonalmatch.analysis.render import integrated_loudness
from suite.tonalmatch.analysis.solo import bandpass_solo, check_band

from .test_api import _upload_pair


def _wav(data: np.ndarray, rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, np.asarray(data, dtype=np.float32), rate, format="WAV", subtype="PCM_24")
    return buf.getvalue()


# ------------------------------------------------------------------ moteur
def test_passe_bande_isole_la_frequence(tmp_path):
    """Un solo à 1 kHz laisse passer 1 kHz et retient fortement 8 kHz."""
    n = int(RATE * 4)
    t = np.arange(n) / RATE
    x = 0.3 * np.sin(2 * np.pi * 1000 * t) + 0.3 * np.sin(2 * np.pi * 8000 * t)
    src = tmp_path / "in.wav"
    dst = tmp_path / "solo.wav"
    sf.write(str(src), x.astype(np.float32), RATE, format="WAV", subtype="PCM_24")
    bandpass_solo(src, dst, 1000.0, q=1.0)
    y, _ = sf.read(str(dst))
    e1 = float(np.sum(np.abs(np.fft.rfft(y * np.hanning(len(y)))) ** 2))
    # énergie autour de 1 kHz vs autour de 8 kHz
    spec = np.abs(np.fft.rfft(y)) ** 2
    freqs = np.fft.rfftfreq(len(y), 1.0 / RATE)
    near = float(spec[(freqs > 900) & (freqs < 1100)].sum())
    far = float(spec[(freqs > 7800) & (freqs < 8200)].sum())
    assert e1 > 0
    assert near > 50 * far, (near, far)


def test_check_band_refuse_hors_domaine():
    for f, q in ((0.0, 1.0), (30000.0, 1.0), (1000.0, 0.05), (1000.0, 50.0)):
        try:
            check_band(f, q)
        except ValueError:
            continue
        raise AssertionError(f"devait refuser f={f} q={q}")


# ------------------------------------------------------------------ API
def test_solo_api_passe_bande(client, tmp_path):
    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})
    assert r.status_code == 200, r.text
    r = client.get("/api/tonalmatch/eq/solo", params={"which": "a", "f": 1000, "q": 1})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("audio/wav")
    data, rate = sf.read(io.BytesIO(r.content), always_2d=True)
    assert rate == RATE and len(data) > RATE          # fichier entier, pas un extrait
    p = tmp_path / "solo_a.wav"
    p.write_bytes(r.content)
    assert np.isfinite(integrated_loudness(p))


def test_solo_niveau_egal_entre_a_et_b(client, tmp_path):
    """Les solos de A et de B s'écoutent au même loudness (gain_for_preview)."""
    a, b = _upload_pair(client)
    assert client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b}).status_code == 200
    ra = client.get("/api/tonalmatch/eq/solo", params={"which": "a", "f": 500, "q": 1})
    rb = client.get("/api/tonalmatch/eq/solo", params={"which": "b", "f": 500, "q": 1})
    assert ra.status_code == 200 and rb.status_code == 200, (ra.text, rb.text)
    pa, pb = tmp_path / "a.wav", tmp_path / "b.wav"
    pa.write_bytes(ra.content)
    pb.write_bytes(rb.content)
    la, lb = integrated_loudness(pa), integrated_loudness(pb)
    assert abs(la - lb) <= 1.0, (la, lb)             # nivellement d'écoute, pas de filtre dynamique


def test_solo_corrected_exige_la_verification(client):
    a, b = _upload_pair(client)
    assert client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b}).status_code == 200
    r = client.get("/api/tonalmatch/eq/solo", params={"which": "corrected", "f": 1000})
    assert r.status_code == 422 and "vérifi" in r.json()["detail"].lower()
    assert client.post("/api/tonalmatch/eq/verify", json={}).status_code == 200
    r = client.get("/api/tonalmatch/eq/solo", params={"which": "corrected", "f": 1000})
    assert r.status_code == 200, r.text


def test_solo_parametres_invalides(client):
    a, _b = _upload_pair(client)
    assert client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": _b}).status_code == 200
    for params in ({"which": "x", "f": 1000}, {"which": "a", "f": 0},
                   {"which": "a", "f": 30000}, {"which": "a", "f": 1000, "q": 99},
                   {"which": "a", "f": "abc"}):
        r = client.get("/api/tonalmatch/eq/solo", params=params)
        assert r.status_code == 422, (params, r.status_code, r.text)
    # sans comparaison en cours
    from fastapi.testclient import TestClient
    from suite.app import create_app
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        fresh = TestClient(create_app(tmp))
        r = fresh.get("/api/tonalmatch/eq/solo", params={"which": "a", "f": 1000})
        assert r.status_code == 422 and "comparaison" in r.json()["detail"]


def test_solo_b_refuse_une_cible(client):
    """B enregistrée comme cible : pas de fichier B à isoler, message clair."""
    a, b = _upload_pair(client)
    t = client.post("/api/tonalmatch/targets", json={"ids": [b], "name": "cible B"}).json()["target"]
    r = client.post("/api/tonalmatch/eq/compute", json={"a": a, "target": t["id"]})
    assert r.status_code == 200, r.text
    r = client.get("/api/tonalmatch/eq/solo", params={"which": "b", "f": 1000})
    assert r.status_code == 422 and "cible" in r.json()["detail"].lower()
    # le solo de A reste disponible
    assert client.get("/api/tonalmatch/eq/solo", params={"which": "a", "f": 1000}).status_code == 200
