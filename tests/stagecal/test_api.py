"""Routes HTTP : projet, profils, analyse, exports du rapport."""

from __future__ import annotations

import json

import pytest


PROJET = {
    "nom": "Test",
    "pistes": [
        {"id": "p1", "nom": "Violins I", "instrument": "Violon", "famille": "cordes", "pan": "L44"},
        {"id": "p2", "nom": "Violins II", "instrument": "Violon", "famille": "cordes", "pan": "L20"},
        {"id": "p3", "nom": "Timpani", "famille": "percussions", "pan": 0},
    ],
}

PROFIL = {
    "id": "test",
    "nom": "Profil test",
    "cibles": [
        {"portee": {"nom": "Violins I"}, "position_cible": -44},
        {"portee": {"famille": "cordes"}, "position_cible": -30, "tolerance": 8},
    ],
    "groupes": [["Violins I", "Violins II"]],
}


@pytest.fixture
def c(tmp_path, monkeypatch):
    from .conftest import client
    return client(tmp_path, monkeypatch)


# ------------------------------------------------------------------ version

def test_version(c):
    r = c.get("/api/version")
    assert r.status_code == 200 and "version" in r.json()


# ------------------------------------------------------------------- projet

def test_projet_put_get_valide(c):
    r = c.put("/api/stagecal/projet", json={"projet": PROJET})
    assert r.status_code == 200
    assert r.json()["projet"]["pistes"][0]["pan"] == -44.0
    r = c.get("/api/stagecal/projet")
    assert r.json()["projet"]["nom"] == "Test"


def test_projet_invalide_422(c):
    r = c.put("/api/stagecal/projet", json={"projet": {"pistes": [{"nom": "X", "pan": "L99"}]}})
    assert r.status_code == 422
    assert "hors de l'unité" in r.json()["detail"]


def test_projet_ids_dupliques_422(c):
    r = c.put("/api/stagecal/projet", json={"projet": {"pistes": [
        {"id": "a", "nom": "X"}, {"id": "a", "nom": "Y"}]}})
    assert r.status_code == 422
    assert "déjà utilisé" in r.json()["detail"]


# ------------------------------------------------------------------ profils

def test_profils_exemples_semés_au_demarrage(c):
    r = c.get("/api/stagecal/profils")
    assert r.status_code == 200
    ids = [p["id"] for p in r.json()["profils"]]
    assert "classique_cordes" in ids and "cinema_elargi" in ids


def test_profil_put_get_delete(c):
    r = c.put("/api/stagecal/profils/test", json={"profil": PROFIL})
    assert r.status_code == 200 and r.json()["profil"]["id"] == "test"
    assert c.get("/api/stagecal/profils/test").status_code == 200
    r = c.delete("/api/stagecal/profils/absent")
    assert r.status_code == 404
    assert c.delete("/api/stagecal/profils/test").status_code == 200
    assert c.get("/api/stagecal/profils/test").status_code == 404


def test_profil_invalide_422(c):
    r = c.put("/api/stagecal/profils/mauvais", json={"profil": {"id": "mauvais", "nom": "", "cibles": "non"}})
    assert r.status_code == 422


# ------------------------------------------------------------------ analyse

def analyse_sauvegarde(c):
    c.put("/api/stagecal/projet", json={"projet": PROJET})
    c.put("/api/stagecal/profils/test", json={"profil": PROFIL})
    return c.post("/api/stagecal/analyse", json={"profil_id": "test"})


def test_analyse_avec_profil_sauvegarde(c):
    r = analyse_sauvegarde(c)
    assert r.status_code == 200
    rapport = r.json()
    assert rapport["resume"]["OK"] >= 1
    verdicts = {e["nom"]: e["verdict"] for e in rapport["resultats"]}
    # « Violins II » est plus loin de sa cible par famille (-30) que 8 : écart
    assert verdicts["Violins II"] == "ECART_PROFIL"
    assert rapport["groupes"][0]["verdict"] == "INCOHERENCE_GROUPE"  # L44 vs L25 = 19 > 15


def test_analyse_sans_projet_409(c):
    r = c.post("/api/stagecal/analyse", json={"profil": PROFIL})
    assert r.status_code == 409


def test_analyse_sans_profil_404(c):
    c.put("/api/stagecal/projet", json={"projet": PROJET})
    r = c.post("/api/stagecal/analyse", json={})
    assert r.status_code == 404


def test_analyse_profil_id_inconnu_404(c):
    c.put("/api/stagecal/projet", json={"projet": PROJET})
    r = c.post("/api/stagecal/analyse", json={"profil_id": "nulle part"})
    assert r.status_code == 404


# ------------------------------------------------------------------ rapport

def test_rapport_absent_404(c):
    for path in ("/api/stagecal/rapport", "/api/stagecal/rapport.csv", "/api/stagecal/rapport.json", "/api/stagecal/rapport.txt"):
        assert c.get(path).status_code == 404


def test_rapport_exports(c):
    analyse_sauvegarde(c)
    r = c.get("/api/stagecal/rapport.csv")
    assert r.status_code == 200
    assert "Violins I" in r.text and ";" in r.text  # point-virgule (Excel FR)
    assert "pan_propose" in r.text.split("\n")[0]   # colonne panning proposé
    r = c.get("/api/stagecal/rapport.txt")
    assert r.status_code == 200 and "LIMITES" in r.text
    r = c.get("/api/stagecal/rapport.json")
    assert r.status_code == 200
    data = json.loads(r.content)
    assert data["unite_pan"] == "L64_R64"
    assert data == c.get("/api/stagecal/rapport").json()


# ------------------------------------------------------------- dispositions

def test_layouts_liste(c):
    r = c.get("/api/stagecal/layouts")
    assert r.status_code == 200
    body = r.json()
    ids = [t["id"] for t in body["types"]]
    assert "symphonic_orchestra" in ids and "big_band" in ids
    assert body["schema_version"] == 1


def test_layouts_detail_variante_par_defaut(c):
    r = c.get("/api/stagecal/layouts/symphonic_orchestra")
    assert r.status_code == 200
    body = r.json()
    assert body["variante"] == "standard_us"
    ins = {i["id"]: i for i in body["instruments"]}
    assert len(ins) == 16
    assert ins["violin_1"]["x"] == -3.0 and ins["violin_1"]["y"] == 2.5
    assert ins["timpani"]["players"] == 1
    assert "ids_absents_weights" not in body  # avertissement retiré : ids libres


def test_layouts_detail_variante_explicite(c):
    r = c.get("/api/stagecal/layouts/big_band", params={"variante": "standard"})
    assert r.status_code == 200
    ids = [i["id"] for i in r.json()["instruments"]]
    assert "sax_alto_1" in ids and "drums" in ids


def test_layouts_type_inconnu_404(c):
    r = c.get("/api/stagecal/layouts/quatuor_a_cordes")
    assert r.status_code == 404


def test_analyse_transmet_la_disposition(c):
    c.put("/api/stagecal/projet", json={"projet": PROJET})
    c.put("/api/stagecal/profils/test", json={"profil": PROFIL})
    r = c.post("/api/stagecal/analyse", json={
        "profil_id": "test",
        "disposition": {"type": "symphonic_orchestra", "variante": "standard_us"}})
    assert r.status_code == 200
    rapport = r.json()
    assert rapport["disposition"]["variante"] == "standard_us"
    assert rapport["disposition"]["instruments"][0]["id"] == "violin_1"
    # le rapport enregistré sur disque garde la même chose
    assert c.get("/api/stagecal/rapport").json()["disposition"]["type"] == "symphonic_orchestra"


def test_analyse_disposition_inconnue_422(c):
    c.put("/api/stagecal/projet", json={"projet": PROJET})
    c.put("/api/stagecal/profils/test", json={"profil": PROFIL})
    r = c.post("/api/stagecal/analyse", json={"profil_id": "test",
                                     "disposition": {"type": "quatuor_a_cordes"}})
    assert r.status_code == 422


# ----------------------------------------------- analyse par disposition (alphabet)

DISPO = {"type": "symphonic_orchestra", "variante": "standard_us"}
# standard_us : x max = 4.8 m (harpe) ; violin_1 x=-3.0 → pan -40 ; violin_2 -1.1 → -14.7


def test_analyse_derive_le_profil_de_la_disposition(c):
    c.put("/api/stagecal/projet", json={"projet": {"nom": "Démo", "pistes": [
        {"id": "p1", "nom": "Violins I", "instrument": "violin_1", "famille": "strings", "pan": "L38"},
        {"id": "p2", "nom": "Violins II", "instrument": "violin_2", "famille": "strings"},
    ]}})
    r = c.post("/api/stagecal/analyse", json={"disposition": DISPO})
    assert r.status_code == 200
    rapport = r.json()
    v1, v2 = rapport["resultats"]
    assert v1["pan_propose"] == -40.0             # 64 × 3,0 / 4,8
    assert v1["verdict"] == "OK"                  # |−38 − (−40)| = 2 ≤ 10
    assert v2["pan_propose"] == -14.7             # 64 × 1,1 / 4,8
    assert v2["verdict"] == "NON_VERIFIABLE"      # pas de pan déclaré
    assert rapport["profil"]["id"] == "disposition:symphonic_orchestra:standard_us"
    assert rapport["profil"]["tolerance_defaut"] == 10.0
    assert rapport["disposition"]["variante"] == "standard_us"
    aucun_groupe = rapport["groupes"] == []
    assert aucun_groupe


def test_analyse_disposition_tolerance_surchargee(c):
    c.put("/api/stagecal/projet", json={"projet": {"nom": "Démo", "pistes": [
        {"id": "p1", "nom": "V1", "instrument": "violin_1", "pan": "L38"},
    ]}})
    r = c.post("/api/stagecal/analyse", json={"disposition": {**DISPO, "tolerance": 1}})
    rapport = r.json()
    assert rapport["profil"]["tolerance_defaut"] == 1.0
    assert rapport["resultats"][0]["verdict"] == "ECART_PROFIL"  # écart 2 > tol 1


def test_analyse_tolerance_chaine_fr(c):
    """Tolérance venue en chaîne « 12,5 » : acceptée, jamais ignorée en silence."""
    c.put("/api/stagecal/projet", json={"projet": {"nom": "Démo", "pistes": [
        {"id": "p1", "nom": "V1", "instrument": "violin_1", "pan": "L38"},
    ]}})
    r = c.post("/api/stagecal/analyse", json={"disposition": {**DISPO, "tolerance": "12,5"}})
    assert r.status_code == 200
    assert r.json()["profil"]["tolerance_defaut"] == 12.5


def test_analyse_tolerance_chaine_invalide_422(c):
    """Chaîne illisible : 422 explicite, pas de repli silencieux sur le défaut."""
    c.put("/api/stagecal/projet", json={"projet": {"nom": "Démo", "pistes": [
        {"id": "p1", "nom": "V1", "instrument": "violin_1", "pan": "L38"},
    ]}})
    r = c.post("/api/stagecal/analyse", json={"disposition": {**DISPO, "tolerance": "beaucoup"}})
    assert r.status_code == 422
    assert "tolérance" in r.json()["detail"]


def test_analyse_tolerance_bool_int_422(c):
    c.put("/api/stagecal/projet", json={"projet": {"nom": "Démo", "pistes": [
        {"id": "p1", "nom": "V1", "instrument": "violin_1", "pan": "L38"},
    ]}})
    assert c.post("/api/stagecal/analyse", json={"disposition": {**DISPO, "tolerance": True}}).status_code == 422
    assert c.post("/api/stagecal/analyse", json={"disposition": {**DISPO, "tolerance": "1e400"}}).status_code == 422  # infini


def test_analyse_tolerance_absente_defaut(c):
    c.put("/api/stagecal/projet", json={"projet": {"nom": "Démo", "pistes": [
        {"id": "p1", "nom": "V1", "instrument": "violin_1", "pan": "L38"},
    ]}})
    r = c.post("/api/stagecal/analyse", json={"disposition": {**DISPO}})
    assert r.json()["profil"]["tolerance_defaut"] == 10.0


def test_analyse_disposition_piste_hors_vocable(c):
    # instrument français tenACKET tombé d'un vieux projet : pas de cible de la
    # disposition, repli sur les défauts conventionnels (volontaire, non bloquant)
    c.put("/api/stagecal/projet", json={"projet": {"nom": "Démo", "pistes": [
        {"id": "p1", "nom": "Violon", "instrument": "Violon"},
    ]}})
    r = c.post("/api/stagecal/analyse", json={"disposition": DISPO})
    rapport = r.json()
    assert rapport["resultats"][0]["pan_propose"] == -45  # défaut conventionnel
    assert rapport["resultats"][0]["source_cible"] == "defaut"



def test_analyse_sans_disposition_rien_ajoute(c):
    analyse_sauvegarde(c)
    r = c.get("/api/stagecal/rapport")
    assert r.json().get("disposition") is None



def test_exemple_projet_charge(c):
    r = c.get("/api/stagecal/exemples/projet")
    assert r.status_code == 200
    assert r.json()["pistes"][0]["nom"] == "Violins I"


def test_apercu_sans_ecriture_et_reprise_apres_redemarrage(tmp_path):
    from fastapi.testclient import TestClient
    from suite.app import create_app

    data = tmp_path / "session"
    c = TestClient(create_app(data))
    url = "/api/stagecal"
    choix = {"type": "big_band", "variante": "standard", "tolerance": 3.5}
    body = {"projet": PROJET, "disposition": choix}
    assert c.post(url + "/analyse", json={**body, "apercu": True}).status_code == 200
    assert c.get(url + "/projet").json()["projet"] is None
    assert c.get(url + "/rapport").status_code == 404
    assert c.post(url + "/analyse", json=body).status_code == 200
    before = c.get(url + "/projet").json()
    assert before["disposition"] == choix
    assert c.post(url + "/analyse", json={**body, "projet": {"pistes": []}, "apercu": True}).is_success
    assert c.post(url + "/analyse", json={**body, "disposition": {"type": "inconnu"}}).status_code == 422
    again = TestClient(create_app(data, fresh_session=True))
    assert again.get(url + "/projet").json() == before
    assert len(again.get(url + "/rapport").json()["resultats"]) == len(PROJET["pistes"])


def test_modification_disposition_sans_renvoi_des_pistes(c):
    demo = c.get("/api/stagecal/exemples/projet").json()
    for tolerance in (4, 17):
        body = {"disposition": {**DISPO, "tolerance": tolerance}}
        if tolerance == 4:
            body["projet"] = demo
        assert c.post("/api/stagecal/analyse", json=body).status_code == 200
        saved = c.get("/api/stagecal/projet").json()
        assert saved["disposition"]["tolerance"] == tolerance
        assert len(saved["projet"]["pistes"]) == len(demo["pistes"])


@pytest.mark.parametrize("fmt", ["txt", "csv", "json"])
def test_export_direct_du_plan_sans_changer_le_rapport_enregistre(c, fmt):
    url = "/api/stagecal"
    saved = c.post(url + "/analyse", json={"projet": PROJET, "disposition": DISPO}).json()
    demo = c.get(url + "/exemples/projet").json()
    data = {"projet": demo, "disposition": demo["disposition"]}
    replay = c.post(url + "/analyse", params={"fmt": fmt}, json=data)
    assert replay.status_code == 200 and "Contrebasses" in replay.text
    assert replay.headers["content-disposition"].endswith(f'rapport-stage.{fmt}"')
    assert c.get(url + "/rapport").json() == saved
    assert c.get(url + "/projet").json()["projet"]["nom"] == PROJET["nom"]
    assert c.post(url + "/analyse", params={"fmt": "html"}, json=data).status_code == 422
