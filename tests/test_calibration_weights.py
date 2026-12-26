"""Tests de l'étape 2 — résolution des poids et combinaison des gains.

Portés d'OrchestraCal/tests/test_weights.py. ``step1_gains``, ``combine`` et
``resolve_tracks`` n'étaient utilisés que par les tests : ils vivent
désormais ici (helpers), plus dans le code de production.
"""

import pytest

from suite.calibration import weights as w
from suite.calibration.instrument_map import FAMILY_TABLE, match_instrument, normalize
from suite.calibration.step1 import (TARGET_TRUE_PEAK_DB, clean_label, step1_gains_for_target,
                                     step1_target)
from suite.calibration.step2 import step2_gain


def step1_gains(lufs_map, peak_map, mode="reference", reference=None, fixed=None,
                true_peak_limit=TARGET_TRUE_PEAK_DB, order=None):
    target, reference_id = step1_target(lufs_map, mode=mode, reference=reference, fixed=fixed, order=order)
    gains, _ = step1_gains_for_target(lufs_map, peak_map, target, true_peak_limit)
    return gains, target, reference_id


def combine(gain1, gain2, peak_db, true_peak_limit=-1.0):
    total = gain1 + gain2
    limited = False
    if peak_db + total > true_peak_limit:
        total = true_peak_limit - peak_db
        limited = True
    return total, limited


def resolve_tracks(names, table="forte"):
    return {name: w.resolve(name, table=table) for name in names}


# ------------------------------------------------------------------ noms

def test_clean_label_retire_hash():
    assert clean_label("Horns Legato__ab12cd34.aif") == "Horns Legato"


def test_normalize_sans_accent():
    assert normalize("Güiro Timbales") == "guiro timbales"


# ------------------------------------------------------------------ mapping

@pytest.mark.parametrize("name,key", [
    ("Trumpets", "trumpet"),
    ("Trumpets Legato", "trumpet"),
    ("Trombones Staccato", "trombone"),
    ("Tuba", "tuba"),
    ("Horns", "horn"),
    ("Horns Staccatissimo", "horn"),
    ("Clarinet", "clarinet"),
    ("Oboe", "oboe"),
    ("Flute", "flute"),
    ("Bassoon", "bassoon"),
    ("Violins", "strings_section_full"),
    ("Violins Legato", "strings_section_full"),
    ("Contrabass", "strings_section_full"),
    ("Violoncelles", "strings_section_full"),
    ("Celli", "strings_section_full"),
    ("Celli Spiccato", "strings_section_full"),
    ("Altos", "strings_section_full"),
    ("Cordes", "strings_section_full"),
])
def test_mapping_table(name, key):
    res = w.resolve(name, table="forte")
    assert res.key == key
    assert res.family == "table"
    assert res.source == "korsakov_forte"
    assert not res.estimate and not res.neutral


@pytest.mark.parametrize("name", [
    # 2026-10-10 (2e passage) : archtop, snare, toms et latines ont MIGRÉ
    # vers korsakov_special_cases — restent neutres ci-dessous uniquement ce
    # qui n'a AUCUNE clé dans weights.json (politique : rien n'est deviné).
    "Guitars", "Bass",
    "Latin Instruments", "Trap Group", "Some Unknown Patch",
    "Tenordrum", "Percussion",
    # lot FR — sections mixtes : libellé propre, poids 1.0
    "Bois", "Cuivres",
    "Kontakt", "Kontakt_1",
])
def test_mapping_neutre_hors_table(name):
    res = w.resolve(name, table="forte")
    assert res.neutral
    assert res.key is None
    assert res.weight == 1.0
    assert res.gain_db == 0.0
    assert res.source == "missing_instruments"


@pytest.mark.parametrize("name,key", [
    ("Violins Pizzicato", "strings_pizzicato"),
    ("Violin Col legno", "strings_col_legno"),
    ("Glockenspiel", "glockenspiel"),
    ("Xylophone", "xylophone"),
    ("Celesta", "celesta"),
    ("Timpani", "timpani"),
    ("Bells", "bells"),
    # Koechlin Vol. 1 — poids estimés branchés depuis weights.json
    ("Alto saxophones Legato", "saxophone_alto_tenor"),
    ("Tenor saxophone Marcato", "saxophone_alto_tenor"),
    ("Baryton saxophone", "saxophone_baryton_basse"),
    ("Piano", "piano_orchestral"),
    ("Piano left hand", "piano_orchestral"),
    ("Harpe", "harp"),
    # 2026-10-09 — les 7 nouvelles estimations par analogie
    ("Pump Organ", "organ"),
    ("Orgue", "organ"),
    # système vocal (vocal_system_caveat) : solo < femmes < hommes < mixte
    ("Choir", "choir_mixed"),
    ("Choeurs", "choir_mixed"),
    ("Choir female", "choir_female"),
    ("Women's Choir", "choir_female"),
    ("Choeur de femmes", "choir_female"),
    ("Choir Male Bass", "choir_male"),
    ("Men's Choir", "choir_male"),
    ("Choeur d'hommes", "choir_male"),
    ("Voices", "voice_solo"),
    ("Voice Oohs", "voice_solo"),
    # percussion — groupe « vigoureux » (citation directe Korsakov)
    ("Cymbals", "cymbals"),
    ("Gong", "gong"),
    ("Tam-tam", "tam_tam"),
    ("Bass Drum", "bass_drum"),
    ("Bassdrum", "bass_drum"),
    ("Grosse caisse", "bass_drum"),
    # lot 2026-10-10 — percussion chiffrée + sax soprano (8 nouvelles)
    ("Triangle", "triangle"),
    ("Soprano Saxophone", "saxophone_soprano"),
    ("Sax Soprano", "saxophone_soprano"),
    ("Tambour", "tambour_militaire"),
    ("Tambourine", "tambourine"),
    ("Tambour de basque", "tambourine"),
    ("Castagnettes", "castagnettes"),
    ("Castanets", "castagnettes"),
    ("Crotales", "crotales_cymbales_antiques"),
    ("Cymbales antiques", "crotales_cymbales_antiques"),
    ("Marimba", "marimba"),
    ("Wood Block", "wood_block"),
    ("Fouet", "fouet"),
    ("Whip", "fouet"),
    ("Guitare classique", "guitar_classique_soliste"),
    ("Classical Guitar", "guitar_classique_soliste"),
    # lot 2026-10-10 (2e passage) — guitares amplifiées et percussions
    # correspondances couvertes par une estimation
    ("Archtop guitar", "guitar_archtop_amplifiee"),
    ("Guitare electrique", "guitar_archtop_amplifiee"),
    ("Electric Guitar", "guitar_archtop_amplifiee"),
    ("Mandoline", "mandoline"),
    ("Caisse claire", "caisse_claire"),
    ("Snare Drum", "caisse_claire"),
    ("Snaredrum", "caisse_claire"),
    ("Side Drum", "caisse_claire"),
    ("Toms", "toms"),
    ("Claves", "claves"),
    ("Congas", "congas"),
    ("Bongos", "bongos"),
    ("Cowbell", "cowbell"),
    ("Cow Bell", "cowbell"),
    ("Güiro", "guiro"),
    ("Maracas", "maracas"),
    ("Jawbone", "jawbone"),
    ("Temple Blocks", "temple_blocks"),
])
def test_mapping_cas_estimes(name, key):
    res = w.resolve(name, table="forte")
    assert res.key == key
    assert res.estimate
    assert res.source == "korsakov_special_cases"
    assert res.basis  # la justification du JSON est portée jusqu'au rapport


def test_gardes_des_nouvelles_entrees_2026_10_09():
    """Les nouvelles entrées ne doivent JAMAIS déborder sur ce qui reste
    neutre : le trap, la basse, les caisses non chiffrées, « Guitars » sans
    qualifiant — et le système vocal doit garder son ordre croissant."""
    # guitare : seul le classique ET l'archtop/amplifiée (2026-10-10, 0.55)
    # migrent — « Guitars »/« Guitare » sans qualifiant restent neutres
    for name in ("Guitars", "Guitare"):
        res = w.resolve(name)
        assert res.neutral and res.key is None and res.weight == 1.0, name
    assert w.resolve("Archtop guitar").weight == 0.55
    assert w.resolve("Guitare electrique").weight == 0.55
    # 2026-10-10 (2e passage) : caisse claire/toms/latines chiffrées — seuls
    # tenor drum, « Percussion » et le trap restent neutres (aucune clé)
    for name in ("Tenordrum", "Percussion", "Trap Group"):
        assert w.resolve(name).neutral, name
    assert w.resolve("Caisse claire").weight == 0.8
    assert w.resolve("Toms").weight == 0.9
    assert w.resolve("Claves").weight == 1.2
    assert w.resolve("Congas").weight == 0.8
    # la basse électrique reste une basse, jamais une caisse
    assert w.resolve("Bass").label.startswith("basse")
    # « Sax » sans taille (non précisé) reste neutre — seul le SOPRANO
    # explicite migre (saxophone_soprano=0.30), rien n'est deviné
    assert w.resolve("Sax").neutral and w.resolve("Sax").weight == 1.0
    assert w.resolve("Soprano Saxophone").weight == 0.30
    # 1.7 (Piston) et 1.5 (Adler) — révisions du lot 2026-10-10
    assert w.resolve("Grosse caisse").weight == 1.7
    assert w.resolve("Crotales").weight == 1.5


def test_systeme_vocal_ordre_2026_10_09():
    """Système vocal : ordre sourcé solo < femmes < hommes < mixte
    (vocal_system_caveat — espacement arbitraire documenté)."""
    poids = [w.resolve(n).weight
             for n in ("Voices", "Women's Choir", "Men's Choir", "Choir")]
    assert poids == [0.35, 0.40, 0.45, 0.50]
    # « Choir Voices » reste un chœur (mixte), pas une voix soliste
    assert w.resolve("Choir Voices").key == "choir_mixed"
    caveat = w.load_weights()["korsakov_special_cases"].get("vocal_system_caveat")
    assert caveat and "ARBITRAIRE" in caveat.upper()  # la limite méthodologique est portée


def test_alto_sax_nest_pas_un_alto_de_pupitre():
    """« Alto saxophones » reste hors table Korsakov — c'est un cas estimé
    Koechlin, jamais une corde (le regex cordes l'exclut par lookahead)."""
    m = match_instrument("Alto saxophones")
    assert m.key != "strings_section_full"
    assert m.family != FAMILY_TABLE


def test_celli_est_un_pupitre_de_cordes():
    """« Celli » (pluriel italien) doit tomber sur la table, pas sur le défaut."""
    m = match_instrument("Celli Marcato")
    assert m.family == "table"
    assert m.key == "strings_section_full"
    assert m.matched == "celli"


def test_choir_male_bass_est_un_choeur_pas_une_basse():
    m = match_instrument("Choir Male Bass")
    assert m.label.startswith("chœur")


def test_cowbell_nest_pas_des_cloches():
    """Cowbell = latine 0.8 (2026-10-10), jamais bells=1.8 — le motif
    cowbell passe avant cloches pour couvrir « Cow Bell » séparé."""
    res = w.resolve("Cowbell")
    assert res.key == "cowbell" and res.weight == 0.8
    assert w.resolve("Cow Bell").key == "cowbell"


def test_timbales_rattachees_aux_timpani():
    """« Timbales » suit le choix d'OrchestraCal (rattachement aux timpani) :
    Sans qualificatif, les timbales correspondent aux timbales d’orchestre."""
    for name in ("Timbales", "Timpani", "Pauken", "Timbales d'orchestre", "Timbale d’orchestre"):
        res = w.resolve(name)
        assert res.key == "timpani", name
        assert res.weight == 1.6 and res.estimate and res.basis


def test_weights_json_de_reference_lu_avec_weight_estimate():
    """Le fichier de référence nomme le poids des cas spéciaux « weight_estimate »
    (anciennement « weight_forte ») : aucun cas spécial ne doit retomber au neutre."""
    data = w.load_weights()
    special = {k: v for k, v in data["korsakov_special_cases"].items() if w.special_weight(v) is not None}
    assert len(special) >= 40
    for key, entry in special.items():
        assert "weight_estimate" in entry, key
        assert entry.get("basis"), f"{key} : poids sans justification"
    assert w.resolve("Glockenspiel").weight == 1.8
    assert w.resolve("Maracas").weight == 0.8
    assert w.resolve("Archtop guitar").weight == 0.55


def test_ancien_format_weight_forte_toujours_accepte():
    assert w.special_weight({"weight_forte": 0.4, "basis": "x"}) == 0.4
    assert w.special_weight({"weight_estimate": 0.3}) == 0.3
    assert w.special_weight({"note": "pas un poids"}) is None
    assert w.special_weight("texte") is None


def test_toutes_les_cles_de_la_correspondance_existent_dans_weights_json():
    """Chaque clé produite par instrument_map doit exister dans weights.json :
    sinon le poids retomberait silencieusement au neutre."""
    from suite.calibration.instrument_map import ALL_RULE_GROUPS as RULE_GROUPS

    data = w.load_weights()
    tables = set(data["korsakov_forte"]) | set(data["korsakov_piano"])
    special = {k for k, v in data["korsakov_special_cases"].items() if w.special_weight(v) is not None}
    for family, rules in RULE_GROUPS:
        for rule in rules:
            key = getattr(rule, "key", None)
            if not key or family in ("exclude", "neutral"):
                continue
            pool = special if family == "special" else tables
            assert key in pool, f"{family} : clé « {key} » absente de weights.json"


def test_resume_pour_l_interface_contient_les_regles_de_la_source():
    s = w.summary()
    assert s["meta"]["regle_de_base"] and s["meta"]["important"]
    keys = {e["key"] for e in s["special"]}
    assert {"guiro", "maracas", "jawbone", "organ", "bass_drum"} <= keys
    assert "timbales_latines" in keys


# ------------------------------------------------------------------ poids → dB

def test_convention_puissance():
    assert w.weight_to_db(1.0) == pytest.approx(0.0)
    assert w.weight_to_db(0.5) == pytest.approx(-3.0103, abs=1e-3)
    assert w.weight_to_db(0.25) == pytest.approx(-6.0206, abs=1e-3)
    assert w.weight_to_db(1.8) == pytest.approx(2.5527, abs=1e-3)


def test_tables_forte_et_piano_distinctes():
    forte = w.resolve("Horns", table="forte")
    piano = w.resolve("Horns", table="piano")
    assert forte.weight == 0.5
    assert piano.weight == 1.0
    assert forte.source == "korsakov_forte"
    assert piano.source == "korsakov_piano"


def test_cas_estimes_en_piano_retombent_sur_le_neutre():
    """Sans weight_piano sourcé, la table piano donne 1.0 (honnête) — jamais
    weight_forte, qui serait silencieusement faux."""
    forte = w.resolve("Glockenspiel", table="forte")
    piano = w.resolve("Glockenspiel", table="piano")
    assert forte.weight == 1.8
    assert forte.source == "korsakov_special_cases"
    assert piano.weight == 1.0
    assert piano.source == "missing_instruments"


def test_repli_ou_valeur_piano_des_cas_speciaux(tmp_path):
    """Règle de repli : piano sans weight_piano → 1.0 ; piano avec
    weight_piano → cette valeur (basis_piano sinon basis général)."""
    import json as _json

    src = _json.load(open(w.WEIGHTS_PATH, encoding="utf-8"))

    # (a) aucun weight_piano n'est rempli dans le fichier réel : repli neutre
    path_a = tmp_path / "a.json"
    path_a.write_text(_json.dumps(src), encoding="utf-8")
    forte = w.resolve("Alto saxophones", table="forte", path=str(path_a))
    piano = w.resolve("Alto saxophones", table="piano", path=str(path_a))
    assert forte.weight == 0.35 and forte.source == "korsakov_special_cases"
    assert piano.weight == 1.0 and piano.source == "missing_instruments"

    # (b) une source piano venue d'ailleurs : la valeur est utilisée telle quelle
    entry = src["korsakov_special_cases"]["saxophone_alto_tenor"]
    entry["weight_piano"] = 0.8
    entry["basis_piano"] = "source piano fictive (test)"
    path_b = tmp_path / "b.json"
    path_b.write_text(_json.dumps(src), encoding="utf-8")
    piano = w.resolve("Alto saxophones", table="piano", path=str(path_b))
    forte = w.resolve("Alto saxophones", table="forte", path=str(path_b))
    assert piano.weight == 0.8
    assert piano.source == "korsakov_special_cases"
    assert piano.basis == "source piano fictive (test)"
    assert forte.weight == 0.35          # forte n'a pas bougé


def test_resolve_tracks():
    res = resolve_tracks(["Trumpets", "Clarinet"], table="forte")
    assert res["Trumpets"].weight == 1.0
    assert res["Clarinet"].weight == 0.25


# ------------------------------------------------------------------ combinaison

def test_etape2_desactivee_est_neutre():
    res = w.resolve("Clarinet")
    assert step2_gain(res, enabled=True) == pytest.approx(-6.0206, abs=1e-3)
    assert step2_gain(res, enabled=False) == 0.0


def test_combine_somme_les_deux_etapes():
    total, limited = combine(gain1=-4.0, gain2=-6.0, peak_db=-30.0)
    assert total == pytest.approx(-10.0)
    assert not limited


def test_combine_replafonne_sur_true_peak():
    total, limited = combine(gain1=6.0, gain2=3.0, peak_db=-6.0, true_peak_limit=-1.0)
    assert total == pytest.approx(5.0)   # -1 - (-6)
    assert limited


def test_combine_ne_touche_pas_une_piste_basse():
    total, limited = combine(gain1=3.0, gain2=3.0, peak_db=-30.0)
    assert total == pytest.approx(6.0)
    assert not limited


# ------------------------------------------------------------------ étape 1 (inchangée)

def test_step1_gains_reference_et_anti_clipping():
    lufs = {"a": -20.0, "b": -30.0}
    peak = {"a": -2.0, "b": -20.0}
    gains, target, ref = step1_gains(lufs, peak, mode="reference", reference="a")
    assert target == -20.0
    assert ref == "a"
    assert gains["a"] == pytest.approx(0.0)
    assert gains["b"] == pytest.approx(10.0)


def test_step1_gains_moyenne_est_la_mediane():
    lufs = {"a": -20.0, "b": -30.0, "c": -40.0}
    peak = {k: -60.0 for k in lufs}
    gains, target, _ = step1_gains(lufs, peak, mode="mean")
    assert target == -30.0
    assert gains["b"] == pytest.approx(0.0)


def test_step1_anti_clipping_borne_le_gain():
    lufs = {"a": -40.0}
    peak = {"a": -0.2}
    gains, _, _ = step1_gains(lufs, peak, mode="fixed", fixed=-20.0)
    # 20 dB de gain demandé, mais True Peak plafonné à -1 dBTP → -0.8 dB
    assert gains["a"] == pytest.approx(-0.8)


def test_step1_mode_inconnu():
    with pytest.raises(ValueError):
        step1_gains({"a": -20.0}, {"a": -10.0}, mode="nope")


def test_note_de_table_attribuee_au_bon_instrument():
    """La note sur le pupitre de cordes cite « clarinette » : elle ne doit pas
    servir de justification à la clarinette (comparaison par mot entier)."""
    s = w.summary()
    by_key = {e["key"]: e for e in s["forte"]}
    assert by_key["strings_section_full"]["basis"]
    assert by_key["clarinet"]["basis"] == ""
    assert w.resolve("Clarinet Legato").basis == ""
