"""Tests de la bibliothèque de cibles (B3) : cible composite, mélangeur, API."""

from __future__ import annotations

import json

import numpy as np
import pytest

from .conftest import RATE, pink_noise
from suite.tonalmatch.analysis import Spectrum, analyze_audio, blend, composite, compute_eq
from suite.tonalmatch.analysis.target import STORE_RATIO

from .test_api import _upload_pair
from .test_eq import pair, shaped


# ------------------------------------------------------------------ moteur
def test_cible_simple_sigma_inter_nul():
    """N = 1 : la cible reprend la courbe et la tolérance de la référence, σ_inter = 0."""
    _A, B, _x = pair()
    t = composite([B], name="référence", sources=[{"id": "b", "name": "B"}])
    assert t.n_tracks == 1
    # normalisation à énergie totale 1 (B3) : décalage **constant**, que le
    # solveur retire de toute façon (offset énergétique)
    shift = t.curve_db - B.bands[STORE_RATIO].curve_db
    assert np.allclose(shift, shift[0], atol=1e-9)
    assert abs(float(np.sum(10 ** (t.curve_db / 10))) - 1.0) < 1e-6
    assert np.allclose(t.sigma_inter, 0.0)
    # la tolérance d'une cible à une piste = l'écart inter-quartile temporel de B
    assert np.allclose(t.sigma_intra, B.bands[STORE_RATIO].spread_db / 1.35, atol=1e-9)
    assert np.allclose(t.bands[STORE_RATIO].centers, B.bands[STORE_RATIO].centers)
    assert np.allclose(t.bands[3].centers, B.bands[3].centers)


def test_composite_elargit_la_zone_ou_le_diverge():
    """N > 1 : moyenne en dB, σ_inter = écart-type entre morceaux (0 pour N = 1)."""
    _A, B, x = pair()
    B2 = analyze_audio(shaped(x, [(1, 200.0, 6.0, 0.707), (2, 6000.0, -5.0, 1.0)]), RATE)
    t = composite([B, B2], name="deux", sources=[{"id": "1", "name": "B"},
                                                 {"id": "2", "name": "B2"}])
    assert t.n_tracks == 2
    assert float(np.max(t.sigma_inter)) > 0.5, "deux références différentes doivent diverger"
    # zone toujours au moins aussi large que la plus étroite des deux
    intra1 = B.bands[STORE_RATIO].spread_db / 1.35
    intra2 = B2.bands[STORE_RATIO].spread_db / 1.35
    assert np.all(t.sigma_db >= np.minimum(intra1, intra2) - 1e-9)
    # la courbe composite est la moyenne en dB des spectres normalisés
    s1, s2 = B.bands[STORE_RATIO], B2.bands[STORE_RATIO]
    n1 = 10 * np.log10(np.sum(10 ** (s1.ltas_db / 10)))
    n2 = 10 * np.log10(np.sum(10 ** (s2.ltas_db / 10)))
    assert np.allclose(t.curve_db, ((s1.curve_db - n1) + (s2.curve_db - n2)) / 2, atol=1e-6)
    # les indicateurs B2 se moyennent
    assert t.extras["crest_low_db"] == _mean2(B.extras, B2.extras, "crest_low_db")


def _mean2(a, b, key):
    va, vb = a.get(key), b.get(key)
    if va is None or vb is None:
        return None
    return round((float(va) + float(vb)) / 2, 2)


def test_melange_formules():
    """blend(T1, T2, p) : courbe linéaire, variance de mélange, p = 0 et p = 1 extrêmes."""
    _A, B, x = pair()
    B2 = analyze_audio(shaped(x, [(1, 300.0, -6.0, 0.707), (2, 9000.0, 4.0, 1.2)]), RATE)
    t1 = composite([B], name="t1")
    t2 = composite([B2], name="t2")

    for p, ref in ((0.0, t1), (1.0, t2)):
        out = blend(t1, t2, p)
        assert np.allclose(out.curve_db, ref.curve_db, atol=1e-9)
        assert np.allclose(out.sigma_db, ref.sigma_db, atol=1e-9)

    p = 0.3
    out = blend(t1, t2, p)
    assert np.allclose(out.curve_db, (1 - p) * t1.curve_db + p * t2.curve_db, atol=1e-9)
    var = ((1 - p) * t1.sigma_db ** 2 + p * t2.sigma_db ** 2
           + p * (1 - p) * (t1.curve_db - t2.curve_db) ** 2)
    assert np.allclose(out.sigma_db ** 2, var, atol=1e-6)
    assert out.name.startswith("t1 (70 %)")
    # la zone s'élargit là où les deux cibles divergent
    k = int(np.argmax(np.abs(t1.curve_db - t2.curve_db)))
    assert out.sigma_db[k] > max(t1.sigma_db[k], t2.sigma_db[k])

    for bad in (-0.1, 1.1, float("nan")):
        with pytest.raises(ValueError):
            blend(t1, t2, bad)


def test_cible_json_et_grilles():
    """aller-retour JSON : mêmes courbes, et le moteur accepte les deux grilles."""
    _A, B, _x = pair()
    t = composite([B], name="retour")
    d = t.to_dict()
    assert d["schema"] == 1 and d["n_tracks"] == 1 and d["mode"] == B.mode
    assert len(d["centers"]) == len(d["curve_db"]) == len(d["sigma_intra"])
    again = Spectrum.from_dict(json.loads(json.dumps(d)))
    assert np.allclose(again.centers, t.centers)
    assert np.allclose(again.curve_db, t.curve_db, atol=1e-3)
    assert np.allclose(again.sigma_db, t.sigma_db, atol=2e-3)
    assert sorted(again.bands) == sorted(B.bands)
    with pytest.raises(ValueError):
        Spectrum.from_dict({"schema": 1, "centers": [100.0]})
    with pytest.raises(ValueError):
        Spectrum.from_dict({**d, "mode": "inconnu"})


def test_compute_eq_accepte_une_cible():
    """compute_eq travaille avec une ``Spectrum`` comme avec une ``Analysis``."""
    A, B, _x = pair()
    t = Spectrum.from_dict(composite([B], name="cible").to_dict())
    eq = compute_eq(A, t)
    assert np.allclose(eq["b_curve"], np.round(t.curve_db, 3))
    assert eq["stats"]["rms_initial"] > 0
    assert eq["tolerance"] is not None and min(eq["tolerance"]) > 0
    # même comportement sur l'autre grille et en profil legacy
    assert compute_eq(A, t, ratio=3)["ratio"] == 3
    leg = compute_eq(A, t, profile="legacy")
    assert leg["segments"]["count"] >= 1 and leg["segments"]["needed"] >= 1
    # la cible reste compatible avec le calcul par fichier
    eq_file = compute_eq(A, B)
    assert abs(eq["stats"]["rms_initial"] - eq_file["stats"]["rms_initial"]) < 0.5


def test_cible_incompatible_avec_le_mode():
    """Une cible analyse dans un autre mode que A est refusée (A2 conservé)."""
    A, _B, _x = pair()
    other = analyze_audio(pink_noise(RATE * 6, seed=11), RATE, mode="median")
    t = composite([other], name="médiane")
    with pytest.raises(ValueError, match="mode"):
        compute_eq(A, t)


def test_cible_sans_morceau_ou_sans_nom():
    A, B, _x = pair()
    with pytest.raises(ValueError):
        composite([], name="vide")
    with pytest.raises(ValueError):
        composite([B], name="  ")


# ------------------------------------------------------------------ API
def test_api_cible_complete(client):
    """Créer, lister, détailler, calculer, réappliquer et vérifier avec une cible."""
    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/targets", json={"name": "Balance du projet", "ids": [b]})
    assert r.status_code == 200, r.text
    tid = r.json()["target"]["id"]
    assert tid and r.json()["target"]["n_tracks"] == 1

    listed = client.get("/api/tonalmatch/targets").json()["targets"]
    assert [t["id"] for t in listed] == [tid]

    detail = client.get(f"/api/tonalmatch/targets/{tid}").json()["target"]
    assert len(detail["centers"]) == len(detail["curve"]) == len(detail["sigma"])
    assert detail["sources"][0]["id"] == b

    out = client.post("/api/tonalmatch/eq/compute", json={"a": a, "target": tid})
    assert out.status_code == 200, out.text
    eq = out.json()["eq"]
    assert eq["b"]["kind"] == "target" and eq["b"]["id"] == tid
    assert eq["target"] == tid and eq["stats"]["n_filters"] <= 16
    assert eq["b_curve"] == detail["curve"]

    # vérification puis réapplication (liste vide = aucune EQ, A4-fix) :
    # les deux rejouent la même cible
    vf = client.post("/api/tonalmatch/eq/verify", json={})
    assert vf.status_code == 200, vf.text
    assert vf.json()["eq"]["verify"]["match"] >= 0
    ev = client.post("/api/tonalmatch/eq/eval", json={"filters": []})
    assert ev.status_code == 200 and ev.json()["eq"]["stats"]["n_filters"] == 0
    assert ev.json()["eq"]["b"]["kind"] == "target"


def test_api_cible_composite_et_fichier_inconnu(client):
    """Plusieurs fichiers déjà déposés → une cible composite (N références)."""
    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/targets", json={"name": "Deux refs", "ids": [b, a], "remarks": "bande-son"})
    assert r.status_code == 200, r.text
    t = r.json()["target"]
    assert t["n_tracks"] == 2 and t["remarks"] == "bande-son"
    assert len(t["sources"]) == 2

    assert client.post("/api/tonalmatch/targets", json={"name": "x", "ids": []}).status_code == 422
    assert client.post("/api/tonalmatch/targets", json={"name": "", "ids": [b]}).status_code == 422
    assert client.post("/api/tonalmatch/targets", json={"name": "x", "ids": ["zzz"]}).status_code == 422
    # une cible enregistrée depuis un mode différent du morceau est refusée au calcul
    bad = client.post("/api/tonalmatch/eq/compute", json={"a": a, "target": "inconnue"})
    assert bad.status_code == 422 and "Cible inconnue" in bad.json()["detail"]


def test_api_melange_de_cibles(client):
    """POST /api/targets/blend : extrêmes, mélange au milieu, enregistrement optionnel."""
    a, b = _upload_pair(client)
    ids = [t["id"] for t in client.get("/api/tonalmatch/targets").json()["targets"]]
    t1 = client.post("/api/tonalmatch/targets", json={"name": "mélange 1", "ids": [b]}).json()["target"]
    t2 = client.post("/api/tonalmatch/targets", json={"name": "mélange 2", "ids": [a]}).json()["target"]

    p0 = client.post("/api/tonalmatch/targets/blend", json={"a": t1["id"], "b": t2["id"], "p": 0}).json()["target"]
    assert p0["curve"] == t1["curve"] and p0["id"] == ""
    p1 = client.post("/api/tonalmatch/targets/blend", json={"a": t1["id"], "b": t2["id"], "p": 1}).json()["target"]
    assert p1["curve"] == t2["curve"]
    half = client.post("/api/tonalmatch/targets/blend", json={"a": t1["id"], "b": t2["id"], "p": 0.5}).json()["target"]
    assert half["curve"] != t1["curve"] and half["n_tracks"] == 2
    assert np.allclose(half["curve"], [(x + y) / 2 for x, y in zip(t1["curve"], t2["curve"])],
                       atol=0.02)

    assert client.post("/api/tonalmatch/targets/blend", json={"a": t1["id"], "b": t2["id"], "p": 2}).status_code == 422
    assert client.post("/api/tonalmatch/targets/blend", json={"a": "zzz", "b": t2["id"], "p": 0.5}).status_code == 422

    saved = client.post("/api/tonalmatch/targets/blend",
                        json={"a": t1["id"], "b": t2["id"], "p": 0.5,
                              "save": True, "name": "50/50"}).json()["target"]
    assert saved["id"] and saved["name"] == "50/50"
    assert len(client.get("/api/tonalmatch/targets").json()["targets"]) == len(ids) + 3

    # calcul avec un mélange à la volée
    out = client.post("/api/tonalmatch/eq/compute", json={"a": a, "target": {"blend": [t1["id"], t2["id"]], "p": 0.5}})
    assert out.status_code == 200, out.text
    eq = out.json()["eq"]
    assert eq["b"]["kind"] == "target" and eq["b"]["name"].startswith("mélange 1")
    assert eq["target"]["p"] == 0.5


def test_api_suppression_de_cible(client):
    """DELETE /api/targets/{id} : supprimée → 422 au chargement, bibliothèque à jour."""
    a, b = _upload_pair(client)
    tid = client.post("/api/tonalmatch/targets", json={"name": "à supprimer", "ids": [b]}).json()["target"]["id"]
    assert client.delete(f"/api/tonalmatch/targets/{tid}").status_code == 200
    assert client.get("/api/tonalmatch/targets").json()["targets"] == []
    assert client.get(f"/api/tonalmatch/targets/{tid}").status_code == 422
    assert client.delete(f"/api/tonalmatch/targets/{tid}").status_code == 422
    # la session continue de fonctionner avec le fichier B
    assert client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b}).status_code == 200


def test_api_cible_conservee_apres_clair(client):
    """clear() vide les fichiers mais la bibliothèque survit (C8 + B3)."""
    a, b = _upload_pair(client)
    tid = client.post("/api/tonalmatch/targets", json={"name": "persistante", "ids": [b]}).json()["target"]["id"]
    client.post("/api/tonalmatch/clear")
    assert client.get("/api/tonalmatch/state").json()["files"] == []
    assert [t["id"] for t in client.get("/api/tonalmatch/targets").json()["targets"]] == [tid]
