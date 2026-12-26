"""Validation des données (C1) : pistes, panorama L64/R64, projet."""

from __future__ import annotations

import pytest

from suite.stagecal.model import ErreurDonnees, parse_pan, parse_projet


def parse_ok(pistes):
    return parse_projet({"pistes": pistes})


# ------------------------------------------------------------------ panorama

def test_pan_numeric_bornes():
    assert parse_pan(0) == 0
    assert parse_pan(64) == 64
    assert parse_pan(-64) == -64
    assert parse_pan(42.5) == 42.5


def test_pan_logique_logic():
    assert parse_pan("L27") == -27
    assert parse_pan("R12") == 12
    assert parse_pan("C") == 0
    assert parse_pan(" c ") == 0
    assert parse_pan("L22,5") == -22.5


def test_pan_texte_avec_virgule():
    assert parse_pan("-42,5") == -42.5
    assert parse_pan("−27") == -27.0  # moins typographique
    assert parse_pan(" 10 ") == 10.0


def test_pan_hors_bornes():
    with pytest.raises(ErreurDonnees, match="hors de l'unité"):
        parse_pan(65)
    with pytest.raises(ErreurDonnees, match="hors de l'unité"):
        parse_pan(-64.1)


def test_pan_illisible():
    with pytest.raises(ErreurDonnees, match="illisible"):
        parse_pan("gauche")
    with pytest.raises(ErreurDonnees, match="manquant"):
        parse_pan(None)


# -------------------------------------------------------------------- pistes

def test_piste_minimale_et_auto_id():
    projet = parse_ok([{"nom": "Violins I"}])
    assert projet["pistes"][0]["id"] == "p1"
    assert projet["pistes"][0]["pan"] is None
    assert projet["pistes"][0]["instrument"] is None


def test_piste_complete():
    projet = parse_ok([{"id": "v1", "nom": "Violins I", "instrument": "Violon",
                        "famille": "cordes", "banque": "NBC", "pan": "L38", "largeur": 60}])
    p = projet["pistes"][0]
    assert (p["id"], p["famille"], p["pan"], p["pan_source"], p["largeur"]) == \
        ("v1", "cordes", -38.0, "saisie", 60.0)


def test_piste_pan_dict():
    projet = parse_ok([{"nom": "X", "pan": {"valeur": 12, "source": "import"}}])
    assert projet["pistes"][0]["pan"] == 12
    assert projet["pistes"][0]["pan_source"] == "import"


def test_piste_erreur_donnees():
    for piste in (
        {"id": "a"},                                  # nom manquant
        {"nom": "X", "pan": "L70"},                   # hors bornes
        {"nom": "X", "pan": "gauche"},                # illisible
        {"nom": "X", "largeur": 120},                 # largeur hors 0..100
        {"nom": "X", "pan": True},                    # booléen refusé
    ):
        with pytest.raises(ErreurDonnees):
            parse_ok([piste])


def test_projet_ids_dupliques():
    with pytest.raises(ErreurDonnees, match="déjà utilisé"):
        parse_ok([{"id": "a", "nom": "X"}, {"id": "a", "nom": "Y"}])


def test_projet_nom_optionnel():
    assert parse_ok([])["nom"] is None
    assert parse_ok([], )["nom"] is None
    projet = parse_ok([{"id": "a", "nom": "X"}])
    assert projet["nom"] is None
    assert parse_ok([],)["pistes"] == []
