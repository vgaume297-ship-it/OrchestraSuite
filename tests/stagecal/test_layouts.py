"""Chargeur des dispositions : validation, fusion de la source utilisateur, dérivation pans."""

from __future__ import annotations

import json

import pytest

from suite.stagecal import layouts


@pytest.fixture
def essais_personnels(tmp_path, monkeypatch):
    # Jeu minimal indépendant des dispositions et du projet de travail de l'utilisateur.
    def pupitre(nom, **options):
        return dict(id=nom, label=nom, section="woodwinds", x=1, y=2, z=0,
                    spread_m=1, players=1, **options)

    def ensemble(**variants):
        return dict(label="Essai", default_variant=next(iter(variants)),
                    variants={k: dict(label=k, instruments=v) for k, v in variants.items()})

    dossier = tmp_path / "ensembles.json"
    exemples = {
        "heroic_fantasy": ensemble(standard=[pupitre("trumpet")]),
        "orchestra_by_three": ensemble(
            francaise=[pupitre("saxhorn_bass"), pupitre("timpani"), pupitre("alto_flute", optional=True)],
            russe=[pupitre("trumpet", pitch="Sib", model="à palettes")]),
        "symphonic_jazz": ensemble(standard=[pupitre("piano"), pupitre("sax_alto", doubles=["clarinet"])]),
    }
    dossier.write_text(json.dumps({"schema_version": 1, "ensemble_types": exemples}), encoding="utf-8")
    monkeypatch.setenv("STAGECAL_ENSEMBLES_USER", str(dossier))


@pytest.fixture
def valide(essais_personnels):
    return layouts.load_layouts()


# ------------------------------------------------------------- fichier réel

def test_fichier_fourni_charge_et_valide(valide):
    types = types_dispositions(valide)
    ids = [t["id"] for t in types]
    assert "symphonic_orchestra" in ids and "big_band" in ids


def types_dispositions(data):
    # petit util local pour garder le test lisible
    return [{"id": tid,
             "default_variant": ens["default_variant"],
             "variants": list(ens["variants"])}
            for tid, ens in data["ensemble_types"].items()]


def test_variantes_par_defaut(valide):
    orchestre = valide["ensemble_types"]["symphonic_orchestra"]
    assert orchestre["default_variant"] == "standard_us"
    bigband = valide["ensemble_types"]["big_band"]
    assert bigband["default_variant"] == "standard"


def test_choisir_avec_variante_par_defaut(valide):
    dispos = layouts.choisir("symphonic_orchestra", None, valide)
    assert dispos["variante"] == "standard_us"
    noms = [ins["id"] for ins in dispos["instruments"]]
    assert "violin_1" in noms and "timpani" in noms
    for ins in dispos["instruments"]:
        for champ in ("x", "y", "z", "spread_m", "players"):
            assert champ in ins


def test_choisir_type_inconnu(valide):
    with pytest.raises(layouts.LayoutsError, match="type d'ensemble"):
        layouts.choisir("chamber_ensemble", None, valide)


def test_choisir_variante_inconnue(valide):
    with pytest.raises(layouts.LayoutsError, match="variante « nulle »"):
        layouts.choisir("big_band", "nulle", valide)


# ---------------------------------------------------------------- validation

@pytest.fixture
def brut(valide):
    return json.loads(json.dumps(valide))  # copie profonde


def ecrire(tmp_path, contenu):
    fichier = tmp_path / "mauvais.json"
    fichier.write_text(json.dumps(contenu, ensure_ascii=False), encoding="utf-8")
    return str(fichier)


def test_schema_version_manquant(tmp_path, brut):
    brut.pop("schema_version")
    with pytest.raises(layouts.LayoutsError, match="schema_version"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_schema_version_inconnue(tmp_path, brut):
    brut["schema_version"] = 2
    with pytest.raises(layouts.LayoutsError, match="non prise en charge"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_ensemble_types_manquant(tmp_path, brut):
    brut.pop("ensemble_types")
    with pytest.raises(layouts.LayoutsError, match="ensemble_types"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_default_variant_inexistant(tmp_path, brut):
    brut["ensemble_types"]["big_band"]["default_variant"] = "disparu"
    with pytest.raises(layouts.LayoutsError, match=r"default_variant.+doit être une clé"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_coordonnee_non_numerique(tmp_path, brut):
    brut["ensemble_types"]["symphonic_orchestra"]["variants"]["standard_us"]["instruments"][0]["x"] = "gauche"
    with pytest.raises(layouts.LayoutsError, match=r"instruments\[0\].x : nombre attendu"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_coordonnee_manquante(tmp_path, brut):
    brut["ensemble_types"]["symphonic_orchestra"]["variants"]["standard_us"]["instruments"][1].pop("z")
    with pytest.raises(layouts.LayoutsError, match=r"instruments\[1\].z : champ obligatoire manquant"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_players_non_entier(tmp_path, brut):
    brut["ensemble_types"]["symphonic_orchestra"]["variants"]["standard_us"]["instruments"][2]["players"] = "et demie"
    with pytest.raises(layouts.LayoutsError, match=r"instruments\[2\].players : entier attendu"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_players_zero(tmp_path, brut):
    brut["ensemble_types"]["symphonic_orchestra"]["variants"]["standard_us"]["instruments"][3]["players"] = 0
    with pytest.raises(layouts.LayoutsError, match=r"instruments\[3\].players : au moins 1"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_spread_negatif(tmp_path, brut):
    brut["ensemble_types"]["symphonic_orchestra"]["variants"]["standard_us"]["instruments"][4]["spread_m"] = -2.0
    with pytest.raises(layouts.LayoutsError, match=r"instruments\[4\].spread_m : négatif"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_ids_dupliques(tmp_path, brut):
    brut["ensemble_types"]["big_band"]["variants"]["standard"]["instruments"][3]["id"] = "piano"
    with pytest.raises(layouts.LayoutsError, match=r"« piano » déjà vu"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_instruments_pas_une_liste(tmp_path, brut):
    brut["ensemble_types"]["big_band"]["variants"]["standard"]["instruments"] = {"id": "piano"}
    with pytest.raises(layouts.LayoutsError, match=r"instruments : liste attendue"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_json_malforme(tmp_path):
    fichier = tmp_path / "casse.json"
    fichier.write_text("{pas du json", encoding="utf-8")
    with pytest.raises(layouts.LayoutsError, match="mal formé"):
        layouts.load_layouts(str(fichier))


def test_fichier_absent(tmp_path):
    with pytest.raises(layouts.LayoutsError, match="illisible"):
        layouts.load_layouts(str(tmp_path / "absent.json"))


# ------------------------------------------------- correspondance (abandonnée)

# Aucune vérification de vocabulaire externe : les ids restent libres
# (faute de fichier de poids de référence réel). Les tests d'avertissement
# ids_absents / weights_key ont été retirés avec la fonctionnalité.


def test_resume_expose_types(valide):
    tout = layouts.resume()
    ids = [t["id"] for t in tout["types"]]
    assert "symphonic_orchestra" in ids and "big_band" in ids
    orchestre = next(t for t in tout["types"] if t["id"] == "symphonic_orchestra")
    assert orchestre["default_variant"] == "standard_us"


def test_disposition_reception(valide):
    chose = layouts.disposition_demandee({"type": "big_band", "variante": "standard"})
    assert chose["variante"] == "standard"
    avec_defaut = layouts.disposition_demandee({"type": "big_band"})
    assert avec_defaut["variante"] == "standard"
    with pytest.raises(layouts.LayoutsError, match="« type » manquant"):
        layouts.disposition_demandee({"variante": "standard"})


# --------------------------------------------------- fichier utilisateur fusionné

def test_ensembles_personnels_fusionnes(nom_fusionne):
    """Fusion des ensembles personnels (source « utilisateur ») avec la référence."""
    tout = types_dispositions_data(nom_fusionne)
    ids = [t["id"] for t in tout]
    assert "symphonic_orchestra" in ids          # référence
    assert "heroic_fantasy" in ids               # personnel
    par_id = {t["id"]: t for t in tout}
    assert par_id["symphonic_orchestra"]["source"] == "reference"
    assert par_id["heroic_fantasy"]["source"] == "utilisateur"


def types_dispositions_data(data):
    return [{"id": tid, "source": ens.get("source")}
            for tid, ens in data["ensemble_types"].items()]


@pytest.fixture
def nom_fusionne(essais_personnels):
    return layouts.load_layouts()


def test_choisir_ensemble_personnel(nom_fusionne):
    chose = layouts.choisir("orchestra_by_three", None, nom_fusionne)
    assert chose["variante"] == "francaise"       # default_variant du fichier personnel
    assert chose["type_source"] == "utilisateur"
    ids = [ins["id"] for ins in chose["instruments"]]
    assert "saxhorn_bass" in ids and "timpani" in ids
    flute_alto = next(i for i in chose["instruments"] if i["id"] == "alto_flute")
    assert flute_alto["optional"] is True


def test_extras_transportes_via_instruments(nom_fusionne):
    """pitch/model/doubles traversent instruments() quand présents dans le JSON."""
    grosse = layouts.choisir("orchestra_by_three", "russe", nom_fusionne)
    trompettes = next(i for i in grosse["instruments"] if i["id"] == "trumpet")
    assert trompettes["pitch"] == "Sib"
    assert trompettes["model"] == "à palettes"
    jazz = layouts.choisir("symphonic_jazz", None, nom_fusionne)
    sax = next(i for i in jazz["instruments"] if i["id"] == "sax_alto")
    assert sax["doubles"] == ["clarinet"]
    # champs facultatifs absents → clés absentes
    referer = jazz["instruments"][0]
    assert "pitch" not in referer and "doubles" not in referer


def test_fusion_type_homonyme_utilisateur_gagne():
    """Un même id présent dans les deux fichiers : la version personnelle remplace la référence."""
    ref = {"schema_version": 1,
           "ensemble_types": {"a": {"label": "référence", "default_variant": "v",
                                    "variants": {"v": {"instruments": []}}}}}
    user = json.loads(json.dumps(ref))
    user["ensemble_types"]["a"]["label"] = "personnel"
    user["ensemble_types"]["b"] = json.loads(json.dumps(user["ensemble_types"]["a"]))
    fusion = layouts._fusionner(ref, user)
    assert fusion["ensemble_types"]["a"]["label"] == "personnel"
    assert fusion["ensemble_types"]["a"]["source"] == "utilisateur"
    assert fusion["ensemble_types"]["b"]["source"] == "utilisateur"
    # la référence seule n'est pas mutée par la fusion
    assert ref["ensemble_types"]["a"].get("source") is None


def test_fusion_sans_utilisateur():
    ref = {"schema_version": 1,
           "ensemble_types": {"a": {"default_variant": "v",
                                    "variants": {"v": {"instruments": []}}}}}
    fusion = layouts._fusionner(ref, None)
    assert fusion["ensemble_types"]["a"]["source"] == "reference"


def test_fichier_personnel_absent_ignoré(tmp_path):
    tout = layouts.load_layouts(user_path=str(tmp_path / "absent.json"))
    ids = list(tout["ensemble_types"])
    assert "heroic_fantasy" not in ids
    assert "symphonic_orchestra" in ids


def test_fichier_personnel_invalide_bloque(tmp_path, brut):
    """Le fichier personnel est optionnel mais, présent et cassé, il doit être signalé."""
    brut["ensemble_types"]["heroic_fantasy"]["variants"]["standard"]["instruments"][0]["x"] = "a gauche"
    chemin = tmp_path / "perso.json"
    chemin.write_text(json.dumps(brut, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(layouts.LayoutsError, match="perso.json.*nombre attendu") as err:
        layouts.load_layouts(user_path=str(chemin))
    assert "perso.json" in str(err.value)


# --------------------------------------------------- champs facultatifs

def test_pitch_non_texte(tmp_path, brut):
    ins = brut["ensemble_types"]["heroic_fantasy"]["variants"]["standard"]["instruments"]
    next(i for i in ins if i["id"] == "trumpet")["pitch"] = 31
    with pytest.raises(layouts.LayoutsError, match=r"\.pitch : texte attendu"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_optional_non_booleen(tmp_path, brut):
    ins = brut["ensemble_types"]["orchestra_by_three"]["variants"]["francaise"]["instruments"]
    next(i for i in ins if i["id"] == "alto_flute")["optional"] = "oui"
    with pytest.raises(layouts.LayoutsError, match=r"\.optional : true ou false"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_doubles_pas_une_liste(tmp_path, brut):
    ins = brut["ensemble_types"]["symphonic_jazz"]["variants"]["standard"]["instruments"]
    next(i for i in ins if i["id"] == "sax_alto")["doubles"] = "clarinet"
    with pytest.raises(layouts.LayoutsError, match=r"\.doubles : liste de textes"):
        layouts.load_layouts(ecrire(tmp_path, brut))


def test_doubles_id_libre(nom_fusionne):
    """Un double peut désigner un instrument absent du plateau (symphonic_jazz sans clarinette)."""
    jazz = layouts.choisir("symphonic_jazz", None, nom_fusionne)
    assert "clarinet" not in [i["id"] for i in jazz["instruments"]]
    sax = next(i for i in jazz["instruments"] if i["id"] == "sax_alto")
    assert sax["doubles"] == ["clarinet"]  # et la validation passe quand même
