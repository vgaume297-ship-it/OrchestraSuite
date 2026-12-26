"""Moteur de vérification : résolution des cibles, écarts, groupes, profil."""

from __future__ import annotations


from suite.stagecal import checker
from suite.stagecal.profile import cible_pour, normalize_profil


def profil(**sur):
    base = {
        "id": "test", "nom": "Test",
        "tolerance_defaut": 10, "ecart_groupe": 15,
        "cibles": [
            {"portee": {"nom": "Violins I"}, "position_cible": -44},
            {"portee": {"instrument": "Violon"}, "position_cible": -30, "tolerance": 8},
            {"portee": {"famille": "cordes"}, "position_cible": 0},
            {"portee": {"famille": "bois"}, "position_cible": -10},
            {"portee": {"famille": "percussions"}, "position_cible": 0},
        ],
        "groupes": [["Violins I", "Violins II"]],
    }
    base.update(sur)
    return base


def projet(*pistes):
    return {"pistes": list(pistes)}


# ---------------------------------------------------- résolution des cibles

def test_profil_normalisation_portee_unique():
    p = normalize_profil(profil())
    assert p["tolerance_defaut"] == 10.0
    assert p["cibles"][0]["tolerance"] == 10.0          # par défaut du profil
    assert p["cibles"][1]["tolerance"] == 8.0           # surchargée


def test_priorite_nom_instrument_famille():
    p = normalize_profil(profil())
    parchemins = [
        {"id": "1", "nom": "Violins I", "instrument": "Violon", "famille": "cordes", "pan": -44},
        {"id": "2", "nom": "Violins II", "instrument": "Violon", "famille": "cordes", "pan": -30},
        {"id": "3", "nom": "Timbales", "instrument": "Flûte", "famille": "bois", "pan": -10},
        {"id": "4", "nom": "Timpani", "famille": "percussions", "pan": 0},
    ]
    # projet en vue -> par nom
    assert cible_pour(parchemins[0], p)["portee"] == "nom"
    # nom sans cible -> par instrument
    assert cible_pour(parchemins[1], p)["portee"] == "instrument"
    # instrument sans cible -> par famille
    assert cible_pour(parchemins[2], p)["portee"] == "famille"
    assert cible_pour(parchemins[3], p)["portee"] == "famille"


def test_resolution_insoinscible_casse():
    p = normalize_profil({"id": "t", "nom": "T", "cibles": [{"portee": {"nom": "violins i"}, "position_cible": -44}]})
    assert cible_pour({"nom": "Violins I", "pan": -44}, p)["portee"] == "nom"


# --------------------------------------------------------------- verdicts

def verdict_piste(rapport, idx=0):
    return rapport["resultats"][idx]["verdict"]


def test_ok_dans_tolerance_bord():
    for pan in (-38, -22):  # écart 8 = tolérance → OK
        rapport = checker.analyze(projet({"id": "1", "nom": "X", "instrument": "Violon", "pan": pan}), profil())
        assert verdict_piste(rapport) == checker.OK
    rapport = checker.analyze(projet({"id": "1", "nom": "X", "instrument": "Violon", "pan": -17}), profil())
    assert verdict_piste(rapport) == checker.ECART_PROFIL
    assert rapport["resultats"][0]["ecart"] == 13
    assert rapport["resultats"][0]["correction_suggeree"] == -30


def test_ecart_message_lisible():
    rapport = checker.analyze(projet({"id": "1", "nom": "Violins I", "pan": -20}), profil())
    m = rapport["resultats"][0]["messages"][0]
    assert "écart" in m and "tolérance" in m and "attente" not in m


def test_fan_propose_present_partout_ou_cible():
    rapport = checker.analyze(projet(
        {"id": "1", "nom": "Violins I", "pan": -44},      # OK
        {"id": "2", "nom": "Flûte I", "instrument": "Flûte", "famille": "bois", "pan": None},  # NON_VERIFIABLE(cible oui)
    ), profil())
    e1 = rapport["resultats"][0]
    assert e1["verdict"] == checker.OK and e1["pan_propose"] == -44
    e2 = rapport["resultats"][1]
    assert e2["verdict"] == checker.NON_VERIFIABLE and e2["pan_propose"] == -10
    assert rapport["profil"]["couverture"]["pans_proposes"] == 2


def test_fan_propose_absent_hors_profil():
    rapport = checker.analyze(projet({"id": "1", "nom": "Timpani", "famille": "autres", "pan": 0}), profil())
    assert rapport["resultats"][0]["pan_propose"] is None


def test_non_verifiable_pan_manquant():
    rapport = checker.analyze(projet({"id": "1", "nom": "Violins I"}), profil())
    r = rapport["resultats"][0]
    assert r["verdict"] == checker.NON_VERIFIABLE
    assert r["correction_suggeree"] == -44  # suggestion facultative, jamais appliquée


def test_hors_profil_sans_cible_ni_defaut():
    # profil duquel aucune cible n'atteint la piste ; instrument famille inconnus des défauts
    p = profil()
    p["cibles"] = [{"portee": {"nom": "Percussion"}, "position_cible": 0}]
    rapport = checker.analyze(projet({"id": "1", "nom": "Vagues électroniques", "famille": "électronique", "pan": 0}), p)
    assert verdict_piste(rapport) == checker.HORS_PROFIL
    assert rapport["resultats"][0]["pan_propose"] is None


def test_defauts_conventionnels():
    # profil sans aucune cible : les positions par défaut prennent le relais
    p = profil()
    p["cibles"] = []
    rapport = checker.analyze(projet(
        {"id": "1", "nom": "Violin I", "instrument": "Violon", "famille": "cordes aigu", "pan": None},
        {"id": "2", "nom": "Ondes Martenot", "famille": "ondes", "pan": 0},
    ), p)
    violon = rapport["resultats"][0]
    assert violon["pan_propose"] == -45 and violon["source_cible"] == "defaut"
    assert violon["verdict"] == checker.NON_VERIFIABLE  # pas de pan déclaré
    ondes = rapport["resultats"][1]
    assert ondes["verdict"] == checker.HORS_PROFIL and ondes["pan_propose"] is None
    # couverture du profil : tout vient des défauts
    assert rapport["profil"]["couverture"]["pans_proposes"] == 1


def test_profil_prioritaire_sur_defauts():
    # une cible du profil sur « cordes aigu » bat le défaut instrument (Violon -45)
    p = profil()
    p["cibles"] = [{"portee": {"famille": "cordes aigu"}, "position_cible": -30}]
    rapport = checker.analyze(projet({"id": "1", "nom": "Viola", "instrument": "Alto", "famille": "cordes aigu", "pan": None}), p)
    rapport_ = rapport["resultats"][0]
    assert rapport_["pan_propose"] == -30
    assert rapport_["source_cible"] == "profil"
    assert rapport_["tolerance"] == 10  # défaut du profil


def test_erreur_donnees_bloque_le_placement():
    rapport = checker.analyze(projet({"id": "1", "nom": "X", "pan": "L70"}, {"nom": "Y", "famille": "cordes"}), profil())
    assert rapport["resultats"][0]["verdict"] == checker.ERREUR_DONNEES
    assert all(e["verdict"] == checker.ERREUR_DONNEES for e in rapport["resultats"])
    assert rapport["profil"]["verdict"] != "ERREUR_PROFIL"  # le profil n'a rien à voir


def test_profil_invalide():
    rapport = checker.analyze(projet({"id": "1", "nom": "Violins I", "pan": -44}),
                              {"id": "x", "nom": "", "cibles": "non"})
    assert rapport["profil"]["verdict"] == checker.PROFIL_ERREUR
    assert rapport["resultats"][0]["verdict"] == checker.NON_VERIFIABLE
    assert rapport["groupes"] == []  # pas de contrôle de groupe sans profil valide


def test_defauts_renseignent_rapport_et_couverture():
    # profil dont la seule cible ne touche pas la piste : le défaut la couvre quand même
    rapport = checker.analyze(projet({"id": "1", "nom": "Timpani", "instrument": "Timpani", "famille": "percussions", "pan": 0}),
                              {"id": "x", "nom": "x", "cibles": [{"portee": {"famille": "flûtes"}, "position_cible": 0}]})
    # défaut Timpani 50, tolérance défaut profil 10, pan 0 → écart -50 → écart au profil
    assert rapport["resultats"][0]["pan_propose"] == 50
    assert rapport["resultats"][0]["source_cible"] == "defaut"
    assert rapport["profil"]["verdict"] != checker.PROFIL_INCOMPLET


def test_projet_vide():
    rapport = checker.analyze(projet(), profil())
    assert rapport["resume"]["NON_VERIFIABLE"] == 0
    assert rapport["profil"]["couverture"]["pistes"] == 0


# ---------------------------------------------------------------- groupes

def test_groupe_incoherence_relative():
    rapport = checker.analyze(
        projet({"id": "1", "nom": "Violins I", "pan": -44}, {"id": "2", "nom": "Violins II", "pan": -10}),
        profil())
    g = rapport["groupes"][0]
    assert g["verdict"] == checker.INCOHERENCE_GROUPE
    assert g["ecart_max"] == 34
    assert g["couples_hors_seuil"] == [{"p1": "Violins I", "p2": "Violins II", "ecart": 34}]


def test_groupe_ok_meme_sans_cible():
    p = profil()
    p["cibles"] = []
    rapport = checker.analyze(
        projet({"id": "1", "nom": "Violins I", "pan": -30}, {"id": "2", "nom": "Violins II", "pan": -25}),
        p)
    assert rapport["groupes"][0]["verdict"] == checker.OK
    assert rapport["groupes"][0]["ecart_max"] == 5


def test_groupe_nom_absent():
    rapport = checker.analyze(projet({"id": "1", "nom": "Flûte", "pan": -30}), profil())
    assert rapport["groupes"][0]["verdict"] == checker.NON_VERIFIABLE


def test_groupe_pan_manquant_sur_un_membre():
    rapport = checker.analyze(
        projet({"id": "1", "nom": "Violins I", "pan": -44}, {"id": "2", "nom": "Violins II"}),
        profil())
    g = rapport["groupes"][0]
    assert g["verdict"] == checker.NON_VERIFIABLE
    assert "Violins II" in g["messages"][0]


def test_groupe_nom_declare_ambigu_colle():
    # deux pistes du même nom appartiennent toutes deux au groupe
    rapport = checker.analyze(
        projet({"id": "1", "nom": "Violins II", "pan": -44}, {"id": "2", "nom": "Violins II", "pan": -40}),
        profil())
    g = rapport["groupes"][0]
    assert g["verdict"] == checker.OK
    assert len(g["pistes"]) == 2

def test_instrument_reconnu_sans_pan_conserve_la_cible_du_profil():
    rapport = checker.analyze({"pistes": [{"nom": "Violins I"}]}, profil())
    assert rapport["resultats"][0]["source_cible"] == "profil"
    assert not rapport["profil"]["messages"]


def test_sens_de_correction_dans_le_rapport():
    rapport = checker.analyze({"pistes": [{"nom": "Violins I", "pan": -28.5}]}, profil())
    message = rapport["resultats"][0]["messages"][0]
    assert "15,5 vers la droite" in message and "L44" in message
