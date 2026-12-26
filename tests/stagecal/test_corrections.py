"""Non-régression des corrections : schéma, verrou, 422 d'API, CSV Excel FR, messages."""

from __future__ import annotations

import pytest

from suite.stagecal import layouts, model, redistribution, report


@pytest.fixture
def c(tmp_path, monkeypatch):
    from .conftest import client
    return client(tmp_path, monkeypatch)


@pytest.mark.parametrize("version", ["10", "10.0", "2.0", "1.x", ""])
def test_schema_version_majeure_stricte(version):
    with pytest.raises(layouts.LayoutsError, match="non prise en charge"):
        layouts._verifier_contenu({"schema_version": version, "ensemble_types": {}})


@pytest.mark.parametrize("version", ["1", "1.0", "1.2.3", 1])
def test_schema_version_1_acceptee(version):
    # passe la version, échoue ensuite sur ensemble_types vide : preuve que la version est acceptée
    with pytest.raises(layouts.LayoutsError, match="ensemble_types"):
        layouts._verifier_contenu({"schema_version": version, "ensemble_types": {}})


def test_verrou_non_booleen_refuse():
    with pytest.raises(model.ErreurDonnees, match="verrou"):
        model.parse_projet({"pistes": [{"nom": "a", "verrou": "true"}]})
    assert model.parse_projet({"pistes": [{"nom": "a", "verrou": True}]})["pistes"][0]["verrou"] is True
    assert model.parse_projet({"pistes": [{"nom": "a"}]})["pistes"][0]["verrou"] is False


def test_conflit_message_parentheses_equilibrees():
    d = layouts.choisir("big_band")
    pistes = [{"id": "a", "nom": "A", "instrument": "sax_alto_1", "pan": -30, "verrou": True},
              {"id": "b", "nom": "B", "instrument": "sax_alto_2", "pan": -24, "verrou": True},
              {"id": "c", "nom": "C", "instrument": "sax_tenor_1", "pan": None}]
    msg = redistribution.redistribuer(pistes, d, {"a": -30, "b": -24})["conflits"][0]["message"]
    assert msg.count("(") == msg.count(")")


def test_analyse_disposition_inconnue_422(c):
    c.put("/api/stagecal/projet", json={"projet": {"pistes": [{"nom": "a"}]}})
    assert c.post("/api/stagecal/analyse", json={"disposition": {"type": "zzz"}}).status_code == 422


def test_profil_non_objet_422(c):
    c.put("/api/stagecal/projet", json={"projet": {"pistes": [{"nom": "a"}]}})
    assert c.post("/api/stagecal/analyse", json={"profil": [1]}).status_code == 422
    assert c.put("/api/stagecal/profils/x", json={"profil": [1]}).status_code == 422


def test_csv_virgule_decimale():
    rapport = {"resultats": [{
        "id": "p1", "nom": "V", "instrument": None, "famille": None, "banque": None,
        "pan": -12.5, "pan_source": "saisie", "largeur": 33.5, "pan_propose": -10.0, "cible": -10.0,
        "portee_cible": "instrument", "tolerance": 7.5, "ecart": -2.5, "verdict": "OK",
        "correction_suggeree": None, "messages": []}]}
    ligne = report.to_csv(rapport).decode("utf-8-sig").splitlines()[1].split(";")
    assert not any("." in cellule for cellule in ligne[:-1])
    assert "-12,5" in ligne[5] and "L10" in ligne


def test_texte_sans_doublon_non_verifiable():
    rapport = {
        "outil": "x", "projet": {"nom": None}, "unite_pan": "L64_R64",
        "profil": {"nom": "p", "verdict": "PROFIL_OK"}, "resume": {}, "groupes": [], "limites": [],
        "resultats": [{"type": "piste", "nom": "Z", "verdict": "NON_VERIFIABLE", "pan_propose": None,
                       "messages": ["données insuffisantes"], "pan": None, "famille": None,
                       "instrument": None}]}
    texte = report.to_text(rapport).decode("utf-8")
    assert texte.count("données insuffisantes") == 1
