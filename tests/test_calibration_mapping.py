"""Correspondance nom → clé : motifs atteignables, alias ajoutés (audit P1-9)."""

import re
import unicodedata

import pytest

from suite.calibration import weights as w
from suite.calibration.instrument_map import (ALL_RULE_GROUPS, FAMILY_NEUTRAL, first_rule, match_instrument,
                                              normalize, split_alternatives)


def _all_rules():
    for group, rules in ALL_RULE_GROUPS:
        for rule in rules:
            yield group, rule


@pytest.mark.parametrize("group,rule", list(_all_rules()), ids=lambda x: getattr(x, "label", x))
def test_chaque_alternative_de_chaque_motif_est_atteignable(group, rule):
    """Aucun motif « mort » : chaque alternative de premier niveau est celle qui
    déclenche la résolution pour au moins un exemple, et chaque exemple est
    bien résolu par SA règle (pas masqué par une règle précédente)."""
    hits = set()
    alts = split_alternatives(rule.pattern)
    assert rule.examples, rule.label
    for ex in rule.examples:
        m = match_instrument(ex)
        assert m.rule is rule, f"{ex!r} → {m.label} (attendu {rule.label})"
        text = normalize(ex)
        span = re.search(rule.pattern, text).span()
        for i, alt in enumerate(alts):
            am = re.search(alt, text)
            if am and am.span() == span:
                hits.add(i)
                break   # l'alternative la plus à gauche dans le motif est celle qui gagne
    unreached = [alts[i] for i in range(len(alts)) if i not in hits]
    assert not unreached, f"{rule.label} : alternatives jamais atteintes {unreached}"


def test_les_cles_des_regles_existent_dans_weights_json():
    data = w.load_weights()
    for group, rule in _all_rules():
        if group == "special":
            assert rule.key in data["korsakov_special_cases"], rule.key
        elif group == "table":
            assert rule.key in data["korsakov_forte"], rule.key
        else:
            assert rule.key is None


@pytest.mark.parametrize("name,key", [
    ("Violoncello", "strings_section_full"), ("Violoncelli", "strings_section_full"),
    ("Vln 1", "strings_section_full"), ("Vla", "strings_section_full"), ("Vc", "strings_section_full"),
    ("Cb", "strings_section_full"), ("Trp", "trumpet"), ("Tpt 2", "trumpet"), ("Tbn", "trombone"),
    ("Hn", "horn"), ("Fl", "flute"), ("Ob", "oboe"), ("Cl", "clarinet"), ("Bsn", "bassoon"),
    ("Flugelhorn", "trumpet"), ("Flügelhorn", "trumpet"),
    ("Fagott", "bassoon"), ("Posaune", "trombone"), ("Bratsche", "strings_section_full"),
    ("Kontrabass", "strings_section_full"), ("Geige", "strings_section_full"),
    ("Cimbasso", "tuba"), ("Sousaphone", "tuba"),
    ("Glock", "glockenspiel"), ("Glockenspiel", "glockenspiel"),
    ("Timbales", "timpani"), ("Timpani", "timpani"), ("Pauken", "timpani"),
    ("Timbales d'orchestre", "timpani"),
    ("Timbales Latin", "timbales_latines"), ("Timbales Latines", "timbales_latines"),
    ("Latin Timbales", "timbales_latines"), ("Timbales (Latin)", "timbales_latines"),
])
def test_alias_ajoutes(name, key):
    assert w.resolve(name).key == key


@pytest.mark.parametrize("name", ["Electric Piano", "E-Piano", "Rhodes", "Wurlitzer", "Piano électrique"])
def test_piano_electrique_n_est_pas_un_piano_d_orchestre(name):
    res = w.resolve(name)
    assert res.key is None and res.neutral and res.family == FAMILY_NEUTRAL
    assert res.label.startswith("piano électrique")
    assert w.resolve("Piano").key == "piano_orchestral"


def test_guiro_nfd_et_nfc():
    nfd = unicodedata.normalize("NFD", "Güiro")
    assert nfd != "Güiro"
    assert normalize(nfd) == normalize("Güiro") == "guiro"
    assert w.resolve(nfd).key == "guiro"


def test_basse_avant_guitare():
    assert match_instrument("Bass Guitar").label.startswith("basse")


def test_premiere_regle_seulement():
    rule, m = first_rule([], "violins")
    assert rule is None and m is None
