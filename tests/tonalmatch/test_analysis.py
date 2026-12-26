"""Tests du moteur d'analyse spectrale (phase 1)."""

from __future__ import annotations

import numpy as np
import pytest

from .conftest import RATE, pink_noise
from suite.tonalmatch.analysis import Analysis, analyze_audio, analyze_file, band_edges

# ------------------------------------------------------------------ grilles


def test_grille_tiers_doctave_contigue_et_bien_placee():
    lo, hi = band_edges(3)
    assert len(lo) == len(hi)
    assert np.all(hi > lo)                       # bandes non vides
    assert np.allclose(hi[:-1], lo[1:])          # contiguës : aucun trou ni chevauchement
    centers = np.sqrt(lo * hi)
    assert centers[0] < 25 and centers[-1] > 19000
    # pas constant et exact : 2^(1/3) (10 bandes par décennie, à une unité près)
    step = centers[1:] / centers[:-1]
    assert np.allclose(step, 2 ** (1 / 3), rtol=1e-9)
    decade = centers[(centers >= 100) & (centers <= 10000)]
    assert 19 <= len(decade) <= 21
    # la bande centrée sur 1 kHz existe bien (c'est la référence du calibre)
    assert np.min(np.abs(centers - 1000.0)) < 1.0


def test_grille_douziemes_plus_dense():
    lo3, hi3 = band_edges(3)
    lo12, hi12 = band_edges(12)
    assert len(lo12) > 4 * len(lo3)
    assert np.allclose(hi12[:-1], lo12[1:])
    # les deux grilles couvrent le même spectre (aux bords d'une bande près)
    assert abs(np.log2(lo12[0] / lo3[0])) < 1 / 3
    assert abs(np.log2(hi12[-1] / hi3[-1])) < 1 / 6


def test_rapport_de_bande_inconnu():
    with pytest.raises(ValueError):
        band_edges(7)


# ------------------------------------------------------------------ indépendance du niveau


def test_courbe_independante_du_volume():
    n = RATE * 6
    signal = 0.5 * pink_noise(n)
    fort = analyze_audio(signal, RATE)
    faible = analyze_audio(0.01 * signal, RATE)     # −40 dB
    a, b = fort.bands[3].curve_db, faible.bands[3].curve_db
    assert np.max(np.abs(a - b)) < 0.5
    assert fort.frames_used == faible.frames_used     # même portail de niveau


def test_courbe_independante_des_canaux():
    n = RATE * 4
    mono = pink_noise(n)
    st = analyze_audio(np.stack([mono, mono], axis=1), RATE)
    anti = analyze_audio(np.stack([mono, -mono], axis=1), RATE)   # stéréo en opposition de phase
    assert np.max(np.abs(st.bands[3].curve_db - anti.bands[3].curve_db)) < 0.5
    assert st.channels == 2


# ------------------------------------------------------------------ forme spectrale


def test_bruit_rose_quasi_plat():
    """Le bruit rose a la même énergie par octave : la courbe par bandes est plate."""
    curve = analyze_audio(pink_noise(RATE * 8), RATE).bands[3].curve_db
    centers = np.sqrt(band_edges(3)[0] * band_edges(3)[1])
    mid = (centers >= 50) & (centers <= 10000)
    assert np.std(curve[mid]) < 1.5


def test_sinus_localise_dans_sa_bande():
    t = np.arange(RATE * 4) / RATE
    signal = 0.4 * np.sin(2 * np.pi * 1000 * t) + 0.05 * pink_noise(len(t))
    bands = analyze_audio(signal, RATE).bands[3]
    lo, hi = band_edges(3)
    k = int(np.argmin(np.abs(np.sqrt(lo * hi) - 1000.0)))
    others = np.delete(bands.curve_db, k)
    assert bands.curve_db[k] > np.median(others) + 15


def test_un_transitoire_isole_ne_deplace_pas_la_courbe():
    """Propriété de la **médiane** (mode ``median``) : le clac est ignoré.

    En mode énergétique (défaut), ce même clac porte à lui seul ~95 % de
    l'énergie du fichier : le spectre moyen à long terme le reflète — c'est
    sa définition, pas un défaut. Le portail à −20 LU, lui, écarte les
    passages **plus faibles** que le niveau courant, pas le transitoire le
    plus fort du fichier.
    """
    base = 0.4 * pink_noise(RATE * 10)
    avec_clac = base.copy()
    start = int(RATE * 2.0)
    avec_clac[start:start + RATE // 10] += 3.0 * np.random.default_rng(3).standard_normal(RATE // 10)
    a = analyze_audio(base, RATE, mode="median").bands[3].curve_db
    b = analyze_audio(avec_clac, RATE, mode="median").bands[3].curve_db
    assert np.max(np.abs(a - b)) < 2.0


def test_energie_totale_dans_les_bandes():
    """Un signal limité à 100 Hz–10 kHz doit tomber presque entièrement dans les bandes."""
    from scipy.signal import butter, sosfilt

    rng = np.random.default_rng(11)
    x = rng.standard_normal(RATE * 6)
    sos = butter(4, [100, 10000], btype="band", fs=RATE, output="sos")
    x = sosfilt(sos, x)
    bands = analyze_audio(x, RATE).bands[3]
    total = float(np.sum(10 ** (bands.curve_db / 10.0)))
    assert 0.9 < total <= 1.05


# ------------------------------------------------------------------ statistiques de sections


def test_variations_de_sections_mesurees():
    """Première moitié pleine, seconde moitié filtrée : les basses deviennent instables."""
    n = RATE * 8
    a = 0.4 * pink_noise(n)
    from scipy.signal import butter, sosfilt

    sos = butter(4, 1500, btype="high", fs=RATE, output="sos")
    b = sosfilt(sos, 0.4 * pink_noise(n))
    mix = np.concatenate([a, b])
    bands = analyze_audio(mix, RATE).bands[3]
    centers = np.sqrt(bands.edges_lo * bands.edges_hi)
    grave = bands.range_db[centers < 200].max()
    aigu = bands.range_db[(centers > 4000) & (centers < 10000)].max()
    assert grave > 12
    assert aigu < grave / 2
    assert np.all(bands.p10_db <= bands.p25_db + 1e-6)
    assert np.all(bands.p75_db <= bands.p90_db + 1e-6)


def test_mediane_resiste_au_bruit_de_fond():
    """Un fond permanent faible ne doit pas relever la courbe médiane."""
    propre = 0.4 * pink_noise(RATE * 8)
    bruite = propre + 0.001 * pink_noise(RATE * 8, seed=9)   # −60 dB
    a = analyze_audio(propre, RATE).bands[3].curve_db
    b = analyze_audio(bruite, RATE).bands[3].curve_db
    assert np.max(np.abs(a - b)) < 1.0


# ------------------------------------------------------------------ cas limites


def test_signal_muet_rejete():
    with pytest.raises(ValueError, match="muet"):
        analyze_audio(np.zeros(RATE * 2), RATE)


def test_fichier_trop_court_rejete():
    with pytest.raises(ValueError, match="trop court"):
        analyze_audio(pink_noise(RATE // 10), RATE)


def test_staccato_court_quand_meme_analyseable():
    """Un fichier de 300 ms reste analysable : la fenêtre se raccourcit."""
    signal = pink_noise(int(RATE * 0.3))
    analysis = analyze_audio(signal, RATE)
    assert analysis.frames_total >= 3
    assert analysis.window_s < 1.0
    assert analysis.frames_used >= 3


def test_fichier_fini_en_silence_ignore():
    signal = 0.4 * pink_noise(RATE * 6)
    signal[-RATE:] = 0.0                      # dernière seconde muette
    analysis = analyze_audio(signal, RATE)
    assert analysis.frames_used < analysis.frames_total
    assert analysis.frames_used >= 3


def test_deux_grilles_de_bandes():
    analysis = analyze_audio(pink_noise(RATE * 4), RATE)
    assert set(analysis.bands) == {3, 12}
    assert len(analysis.bands[12].curve_db) > len(analysis.bands[3].curve_db)


def test_serialisation_json():
    import json

    analysis = analyze_audio(pink_noise(RATE * 3), RATE)
    payload = json.loads(json.dumps(analysis.to_dict(3)))
    assert payload["rate"] == RATE and payload["ratio"] == 3
    assert len(payload["bands"]["curve"]) == len(payload["bands"]["centers"])
    assert payload["bands"]["label"] == "tiers d'octave"
    assert isinstance(payload["bands"]["curve"][0], float)


def test_analyse_depuis_fichier_wav(make_wav):
    path = make_wav("ref.wav", 0.4 * pink_noise(RATE * 5))
    analysis = analyze_file(path)
    assert isinstance(analysis, Analysis)
    assert analysis.duration_s == pytest.approx(5.0, abs=0.01)
    assert analysis.rate == RATE and analysis.channels == 1
    assert -80 < analysis.level_db < 0


def test_indicateurs_de_diagnostic_b2():
    """B2 : crête des graves, PSR, LRA, corrélation L/R et Side/Mid sont
    mesurés à l'analyse (champ additif `extras`), sans jamais servir au
    solveur ; mono → corrélation et Side/Mid « non applicable » (None)."""
    from suite.tonalmatch.analysis.spectrum import EXTRA_KEYS

    n = int(RATE * 8)
    x = 0.4 * pink_noise(n, seed=11)
    mono = analyze_audio(x, RATE)
    for key in EXTRA_KEYS:
        assert key in mono.extras, key
    assert mono.extras["crest_low_db"] is not None
    assert mono.extras["psr_db"] is not None and mono.extras["lra_db"] is not None
    assert mono.extras["lra_db"] >= 0.0
    # mono : la largeur stéréo n'existe pas
    assert mono.extras["corr_lr"] is None and mono.extras["side_mid_db"] is None

    # stéréo : corrélation bornée, Side/Mid mesuré
    st = np.stack([x, 0.7 * x + 0.05 * pink_noise(n, seed=12)], axis=1)
    stereo = analyze_audio(st, RATE)
    corr = stereo.extras["corr_lr"]
    assert corr is not None and -1.0 <= corr <= 1.0
    assert stereo.extras["side_mid_db"] is not None

    # sérialisation : les indicateurs sortent dans l'API
    payload = mono.to_dict()
    assert set(payload["extras"]) == set(EXTRA_KEYS)
