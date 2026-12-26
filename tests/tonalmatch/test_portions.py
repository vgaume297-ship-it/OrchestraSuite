"""Tests B4 : sélection du matériel comparable — mode « Tutti », portions, affichage."""

from __future__ import annotations

import numpy as np

from .conftest import RATE, pink_noise
from suite.tonalmatch.analysis import analyze_audio

from .test_api import _upload_pair


# ------------------------------------------------------------------ moteur
def test_dict_affiche_la_portion_mesuree():
    """Champs additifs B4 : part d'énergie retenue + courbe de loudness."""
    n = int(RATE * 8)
    x = 0.4 * pink_noise(n, seed=11)
    full = analyze_audio(x, RATE).to_dict()
    assert 0.0 < full["energy_share"] <= 1.0
    assert len(full["loudness"]) == full["frames_total"]
    times = [p[0] for p in full["loudness"]]
    assert times == sorted(times) and times[0] >= 0.0
    assert all(p[1] is None or isinstance(p[1], float) for p in full["loudness"])

    part = analyze_audio(x, RATE, mode="range", t0=1.0, t1=5.0).to_dict()
    assert part["range"] == [1.0, 5.0] and part["mode"] == "range"
    # une portion sur 8 s ne porte pas toute l'énergie du fichier
    assert 0.2 < part["energy_share"] < 0.9


def test_mode_tutti_retient_les_sections_fortes():
    """« loud » : portail à P90 − 6 LU — il garde le haut de la plage, pas tout."""
    n = int(RATE * 16)
    x = 0.02 * pink_noise(n, seed=12)                      # 8 s de niveau bas
    ramp = np.linspace(0.06, 1.0, n // 2)                  # puis 8 s qui montent
    x[n // 2:] = ramp * pink_noise(n // 2, seed=13)
    x /= np.max(np.abs(x)) + 1e-12
    default = analyze_audio(x, RATE, mode="energy")
    tutti = analyze_audio(x, RATE, mode="loud")
    assert tutti.mode == "loud" and default.mode == "energy"
    # le portail « tutti » est plus sélectif : moins de fenêtres, plus fortes
    assert tutti.frames_used < default.frames_used
    assert tutti.level_db > default.level_db
    assert tutti.energy_share <= default.energy_share


# ------------------------------------------------------------------ API
def test_analyze_range_cree_une_entree_derivee(client):
    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/analyze/range", json={"id": a, "t0": 2.0, "t1": 6.0})
    assert r.status_code == 200, r.text
    f = r.json()["file"]
    assert f["id"] != a and f["source"] == a
    assert "2,0–6,0" in f["name"]
    an = f["analysis"]
    assert an["mode"] == "range" and an["range"] == [2.0, 6.0]
    assert 0.0 < an["energy_share"] <= 1.0 and an["loudness"]
    # le fichier d'origine est intact et la portion apparaît dans l'état
    state = r.json()["state"]
    assert [x["id"] for x in state["files"]][:2] == [a, b]
    assert f["id"] in [x["id"] for x in state["files"]]
    assert state["mode"] == "energy"


def test_plages_invalides_refusees(client):
    a, _b = _upload_pair(client)
    for body in ({"id": a, "t0": 6.0, "t1": 2.0},        # fin avant le début
                 {"id": a, "t0": 0.0, "t1": 99.0},       # au-delà du fichier
                 {"id": a, "t0": 0.0, "t1": 0.2},        # trop court : < 3 fenêtres
                 {"id": "inconnu", "t0": 1.0, "t1": 5.0},
                 {"id": a, "t0": "x", "t1": 5.0}):
        r = client.post("/api/tonalmatch/analyze/range", json=body)
        assert r.status_code == 422, (body, r.status_code, r.text)
        assert "detail" in r.json()


def test_portions_de_meme_duree_se_comparent(client):
    """B4 : deux passages choisis, de part et d'autre, de durée identique."""
    a, b = _upload_pair(client)
    pa = client.post("/api/tonalmatch/analyze/range", json={"id": a, "t0": 1.0, "t1": 5.0}).json()["file"]
    pb = client.post("/api/tonalmatch/analyze/range", json={"id": b, "t0": 3.0, "t1": 7.0}).json()["file"]
    r = client.post("/api/tonalmatch/eq/compute", json={"a": pa["id"], "b": pb["id"]})
    assert r.status_code == 200, r.text
    eq = r.json()["eq"]
    assert eq["mode"] == "range" and eq["range"] == [1.0, 5.0]
    assert eq["stats"]["n_filters"] >= 0
    # la vérification réanalyse le corrigé avec la plage de A
    v = client.post("/api/tonalmatch/eq/verify", json={})
    assert v.status_code == 200, v.text
    assert v.json()["eq"]["verify"]["match"] >= 0
    # durées différentes → refus explicite (règle C2/A2 conservée)
    pc = client.post("/api/tonalmatch/analyze/range", json={"id": b, "t0": 3.0, "t1": 8.0}).json()["file"]
    bad = client.post("/api/tonalmatch/eq/compute", json={"a": pa["id"], "b": pc["id"]})
    assert bad.status_code == 422 and "même plage" in bad.json()["detail"]


def test_mode_tutti_via_api(client):
    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/analyze/mode", json={"mode": "loud"})
    assert r.status_code == 200, r.text
    state = r.json()["state"]
    assert state["mode"] == "loud"
    assert [f["id"] for f in state["files"]] == [a, b]          # identifiants stables
    assert all(f["analysis"]["mode"] == "loud" for f in state["files"])
    # un nouveau dépôt reprend le mode courant
    assert client.get("/api/tonalmatch/state").json()["mode"] == "loud"
    # modes refusés : « range » exige une plage, l'inconnu n'existe pas
    for mode in ("range", "nimportequoi"):
        assert client.post("/api/tonalmatch/analyze/mode", json={"mode": mode}).status_code == 422
    # la session vide repart du mode par défaut
    client.post("/api/tonalmatch/clear")
    assert client.get("/api/tonalmatch/state").json()["mode"] == "energy"


def test_les_portions_survivent_au_changement_de_mode(client):
    a, _b = _upload_pair(client)
    p = client.post("/api/tonalmatch/analyze/range", json={"id": a, "t0": 1.0, "t1": 5.0}).json()["file"]
    state = client.post("/api/tonalmatch/analyze/mode", json={"mode": "median"}).json()["state"]
    files = {f["id"]: f for f in state["files"]}
    assert files[a]["analysis"]["mode"] == "median"
    assert files[p["id"]]["analysis"]["mode"] == "range"        # plage conservée
    assert files[p["id"]]["source"] == a
    assert "1,0–5,0" in files[p["id"]]["name"]
