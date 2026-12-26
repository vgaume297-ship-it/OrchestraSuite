"""Catalogue d'articulations : lecture RTF/TXT/CSV/JSON, noms, rapprochement, validation."""

from __future__ import annotations

import pytest

from conftest import real_file
from suite.articulations import naming
from suite.articulations.validate_articulations import (
    CatalogIndex, catalog_instruments, load_bundled_catalog, load_catalog, match_name, parse_catalog,
    strip_rtf, validate_track_names,
)

RTF = r"""{\rtf1\ansi\ansicpg1252\cocoartf2870
\cocoatextscaling0\cocoaplatform0{\fonttbl\f0\fswiss\fcharset0 Helvetica;}
{\colortbl;\red255\green255\blue255;}
{\*\expandedcolortbl;;}
\pard\tx720\pardirnatural\partightenfactor0

\f0\fs24 \cf0 Alto saxophones\
Alto saxophones Legato\
alto saxophones legato\
\
Violins Longharmonics\
Violins Long harmonics\
Caf\'e9 \{test\}\
G\'fciro\
Cabasa}"""


def test_strip_rtf_first_line_escapes_braces():
    text = strip_rtf(RTF)
    lines = [l for l in text.splitlines() if l.strip()]
    assert lines[0] == "Alto saxophones"          # première ligne conservée
    assert "Güiro" in lines                        # \'fc décodé en cp1252
    assert "Café {test}" in lines                  # \'e9 et accolades échappées
    assert lines[-1] == "Cabasa"                   # accolade finale retirée
    assert not any("Helvetica" in l or "red255" in l for l in lines)


def test_parse_rtf_dedupe_and_composites():
    names = parse_catalog(RTF.encode("cp1252"), "cat.rtf")
    assert names[:2] == ["Alto saxophones", "Alto saxophones Legato"]  # doublon de casse supprimé
    inst = catalog_instruments(names)
    assert inst["Violins"] == ["Longharmonics", "Long harmonics"]      # composites = UNE articulation
    assert inst["Güiro"] == [] and inst["Alto saxophones"] == ["Legato"]


def test_real_rtf_equals_bundled_catalog():
    names = load_catalog(real_file("Articulations", "Big Band - Articulations.rtf"))
    assert names == load_bundled_catalog()
    assert len(names) == 69 and names[0] == "Alto saxophones" and "Güiro" in names


def test_txt_and_csv_formats():
    txt = "Horns: Legato, Long, Staccato\nPiano right hand\n\n# commentaire\nViolins;Legato;Pizzicato\n" \
          "\"Trumpets Long\"\nKick Drum, Snaredrum\nHorns Legato\n"
    names = parse_catalog(txt, "cat.txt")
    assert names == ["Horns Legato", "Horns Long", "Horns Staccato", "Piano right hand",
                     "Violins Legato", "Violins Pizzicato", "Trumpets Long", "Kick Drum", "Snaredrum"]
    assert parse_catalog(b'["A", "a", "B"]', "c.json") == ["A", "B"]
    assert parse_catalog('{"Violins": ["Legato"], "Piano": []}', "c.json") == ["Violins Legato", "Piano"]
    with pytest.raises(ValueError):
        parse_catalog("[1, ", "c.json")


@pytest.mark.parametrize("name,base,art", [
    ("Horns Tenuto", "Horns", "Tenuto"),
    ("Violins Long harmonics", "Violins", "Long harmonics"),
    ("Violins Longharmonics", "Violins", "Longharmonics"),
    ("Piano right hand", "Piano right hand", ""),
    ("Long", "Long", ""),
    ("Shortbread Long", "Shortbread", "Long"),
    ("Strings Sustain", "Strings", "Sustain"),
])
def test_split_track_name(name, base, art):
    assert naming.split_track_name(name) == (base, art)


def test_fuzzy_matching_is_strict():
    index = CatalogIndex.build(load_bundled_catalog())
    assert match_name("Violins Legato", index)["statut"] == "exact"
    assert match_name("violins legato", index) == {
        "statut": "proche", "suggestion": "Violins Legato",
        "motif": "Diffère seulement par la casse, les accents ou la ponctuation."}
    assert match_name("Guiro", index)["suggestion"] == "Güiro"
    assert match_name("Trumpts Legato", index)["suggestion"] == "Trumpets Legato"
    for wrong in ("Viola", "Violoncello", "Viola Legato", "Piano left"):
        assert match_name(wrong, index)["statut"] == "inconnu", wrong
    assert match_name("Violin", index)["suggestion"] == "Violins"  # pluriel : suggestion légitime
    res = match_name("Horns Spiccato", index)
    assert res["statut"] == "inconnu" and "Horns" in res["motif"]


def test_validation_repairs_mojibake():
    report = validate_track_names(["GÃ¼iro", "Violins Legato", "Jazz Guitar"], load_bundled_catalog())
    assert [t["statut"] for t in report["pistes"]] == ["exact", "exact", "inconnu"]
    assert report["pistes"][0]["nom"] == "Güiro" and report["pistes"][0]["encodage_repare"]
    assert report["nb_issues"] == 1
