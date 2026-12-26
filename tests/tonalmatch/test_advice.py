"""Tests B6 : lecture « en mots » déterministe (zones, écarts, variation)."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from suite.tonalmatch.analysis.advice import (GAP_LIMIT_DB, PLACEMENT,
                                        build_advice)

CENTERS = np.array([100.0, 200.0, 400.0, 800.0, 1600.0, 3200.0, 8000.0])


def _eq(gap=None, tol=None, zones=None, filters=None, ratio=12):
    gap = [0.0] * len(CENTERS) if gap is None else gap
    tol = [2.0] * len(CENTERS) if tol is None else tol
    return {
        "ratio": ratio,
        "centers": [float(c) for c in CENTERS],
        "gap": [float(g) for g in gap],
        "weights": [1.0] * len(CENTERS),
        "tolerance": [float(t) for t in tol],
        "filters": filters or [],
        "stats": {"zones_before": zones, "zone_labels":
                  ["graves", "bas-médiums", "haut-médiums", "aigus"]},
    }


def _a(range_db):
    """Analyse factice : une seule grille, ``range_db`` = P90 − P10 de A."""
    return SimpleNamespace(bands={12: SimpleNamespace(range_db=np.array(range_db, dtype=float))})


# ------------------------------------------------------------------ structure
def test_toujours_le_rappel_de_placement():
    out = build_advice(_eq())
    assert out[-1] == {"kind": "placement", "message": PLACEMENT}
    assert "avant le limiteur" in PLACEMENT


def test_types_connus_et_determinisme():
    eq = _eq(gap=[7.0, 7.0, 0.0, 0.0, 0.0, 0.0, 0.0],
             zones=[1.0, 2.0, 3.0, 0.1], filters=[])
    a = _a([6.0] * len(CENTERS))
    first = build_advice(eq, a)
    assert first == build_advice(eq, a)               # pur : deux appels identiques
    assert {it["kind"] for it in first} <= {"zone", "ecart", "variation", "placement"}
    assert all(it["message"] for it in first)


# ------------------------------------------------------------------ zones
def test_zone_dans_la_zone():
    out = build_advice(_eq(zones=[0.4, 0.2, -1.0, 0.0]))
    zones = [it["message"] for it in out if it["kind"] == "zone"]
    assert any("Graves (< 250 Hz) dans la tolérance." in m for m in zones)
    assert any("Aigus (> 4 kHz) dans la tolérance." in m for m in zones)


def test_zone_hors_zone_avec_correction_proposee():
    # écart de +5 dB sur les haut-médiums (1–4 kHz) + cloche corrective négative
    gap = [0.0, 0.0, 0.0, 0.0, 5.0, 5.0, 0.0]
    filters = [{"type": "bell", "type_label": "Cloche", "freq": 1600.0,
                "gain": -4.0, "q": 1.2}]
    out = build_advice(_eq(gap=gap, zones=[0.1, 0.1, 5.0, 0.1], filters=filters))
    zones = [it["message"] for it in out if it["kind"] == "zone"]
    hit = [m for m in zones if "Haut-médiums" in m]
    assert hit and "au-dessus de la zone" in hit[0]
    assert "Filtre proposé en cloche de −4,0 dB à 1,6 kHz." in hit[0]
    # une autre zone, dans la tolérance, reste « dans la zone »
    assert any("Graves (< 250 Hz) dans la tolérance." in m for m in zones)


def test_zone_sans_tolerance_nexiste_pas_legacy():
    eq = _eq()
    eq["tolerance"] = None
    eq["stats"]["zones_before"] = None
    assert [it for it in build_advice(eq) if it["kind"] == "zone"] == []


# ------------------------------------------------------------------ écarts (6 dB)
def test_ecart_supérieur_à_6_db_signale():
    gap = [0.0, 8.0, 8.0, 0.0, 0.0, 0.0, 0.0]           # 200–400 Hz hors ±6 dB
    out = build_advice(_eq(gap=gap))
    ecarts = [it["message"] for it in out if it["kind"] == "ecart"]
    assert len(ecarts) == 1
    assert f"Écart > {GAP_LIMIT_DB:g} dB entre 200 Hz et 400 Hz" in ecarts[0]
    assert "balance entre instruments" in ecarts[0]


def test_ecart_à_la_borne_6_db_naît_pas():
    """Seuil rapporté B6 : > 6 dB strictement (6,0 dB exact ne déclenche rien)."""
    out = build_advice(_eq(gap=[0.0, 6.0, 6.0, 0.0, 0.0, 0.0, 0.0]))
    assert not [it for it in out if it["kind"] == "ecart"]


# ------------------------------------------------------------------ variation (5 dB)
def test_variation_de_a_signalee():
    out = build_advice(_eq(), _a([1.0, 1.0, 5.0, 5.0, 1.0, 1.0, 1.0]))
    vars_ = [it["message"] for it in out if it["kind"] == "variation"]
    assert len(vars_) == 1
    assert "Les bandes 400 Hz à 800 Hz varient" in vars_[0]
    assert "écart inter-sections de 5 dB" in vars_[0]
    assert "bande dynamique" in vars_[0] and "non calculée ici" in vars_[0]


def test_variation_sous_le_seuil_naît_pas():
    """Seuil rapporté B6 : ≥ 5 dB (4,9 dB ne déclenche rien)."""
    out = build_advice(_eq(), _a([1.0, 1.0, 4.9, 4.9, 1.0, 1.0, 1.0]))
    assert not [it for it in out if it["kind"] == "variation"]


def test_variation_sans_analyse_de_a():
    assert not [it for it in build_advice(_eq(), None) if it["kind"] == "variation"]


# ------------------------------------------------------------------ API
def test_le_calcul_transporte_ses_phrases(client):
    from .test_api import _upload_pair

    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})
    assert r.status_code == 200, r.text
    adv = r.json()["eq"]["advice"]
    assert isinstance(adv, list) and adv
    assert adv[-1]["kind"] == "placement"
    assert {it["kind"] for it in adv} <= {"zone", "ecart", "variation", "placement"}
    # ancien champ inchangé
    assert "warnings" in r.json()["eq"] and "stats" in r.json()["eq"]
