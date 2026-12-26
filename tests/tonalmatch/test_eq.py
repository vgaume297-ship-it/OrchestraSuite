"""Tests du moteur d'égalisation (phases 2 à 5) : calcul, contrôle, rendu."""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy.signal import butter, sosfilt

from .conftest import RATE, pink_noise
from suite.tonalmatch.analysis import (
    analyze_audio,
    analyze_file,
    band_response_db,
    compute_eq,
    design_biquads,
    evaluate_filters,
    verification,
)
from suite.tonalmatch.analysis.eq import BOOST_CAP_DB, _from_x
from suite.tonalmatch.analysis.render import apply_eq, gain_for_preview, integrated_loudness, true_peak_db

# ------------------------------------------------------------------ utilitaires
def shaped(x, truth, rate: int = RATE) -> np.ndarray:
    """Filtre ``x`` avec une liste de filtres RBJ ``[(type, f, gain, Q), …]``."""
    kinds = [t[0] for t in truth]
    xx = np.array([[np.log2(t[1]), t[2], math.log(t[3])] for t in truth])
    f, g, q = _from_x(xx)
    b, a = design_biquads(f, g, q, kinds, rate)
    return sosfilt(np.hstack([b, a]), x, axis=0)


def pair(seconds: float = 10.0, seed: int = 4):
    """(analyse A, analyse B, signal A) — B = A filtré avec des filtres connus."""
    n = int(RATE * seconds)
    x = 0.4 * pink_noise(n, seed=seed)
    truth = [(1, 120.0, 5.0, 0.707), (0, 1500.0, -4.0, 1.5), (2, 8000.0, 3.0, 0.707)]
    y = shaped(x, truth)
    return analyze_audio(x, RATE), analyze_audio(y, RATE), x


def freqs_of(eq, kind):
    return [f for f in eq["filters"] if f["type"] == kind]


# ------------------------------------------------------------------ calcul
def test_filtres_connus_retrouves():
    """B = A + shelf grave + cloche + shelf aigu → l'EQ doit retrouver les trois."""
    A, B, _ = pair()
    eq = compute_eq(A, B)
    st = eq["stats"]
    assert 1 <= st["n_filters"] <= 16
    assert st["rms_final"] < st["rms_initial"] / 3
    assert st["target_met"] is True and st["rms_final"] <= st["target_rms"]

    lows, highs, bells = freqs_of(eq, "low_shelf"), freqs_of(eq, "high_shelf"), freqs_of(eq, "bell")
    assert lows and lows[0]["gain"] > 0            # le morceau manque de basses → on monte
    assert highs and highs[0]["gain"] > 0          # et d'aigus
    near = [b for b in bells if abs(np.log2(b["freq"] / 1500.0)) <= 0.5]
    assert near, "aucune cloche près de 1,5 kHz"
    assert near[0]["gain"] < 0                     # excès de médiums → on baisse
    assert 0.3 <= near[0]["q"] <= 18.0


def test_legacy_reproduit_les_filtres_davant_a2():
    """Le profil ``legacy`` reproduit les valeurs enregistrées **avant A2**.

    Il n'existe aucune copie du code d'avant A2 sur le disque (pas de Git, pas
    de backup) : la référence est constituée des mesures enregistrées à l'époque
    A1, comparées ici en tolérance stricte :

    * paire connue (liste complète) : low_shelf 105 +3,28 / high_shelf 471
      +1,22 / bell 1527 −5,73, rms_final 0,357 ;
    * même timbre : 1 filtre de 3,4 dB ;
    * intro pp : 0 filtre ; ordre des sections : 0 filtre (les deux sens).
    """
    # ---- paire connue : liste complète, chiffre par chiffre
    A, B, _ = pair()
    eq = compute_eq(A, B, profile="legacy")
    filtres = [(f["type"], round(f["freq"]), round(f["gain"], 2)) for f in eq["filters"]]
    assert filtres == [("low_shelf", 105, 3.28),
                       ("high_shelf", 471, 1.22),
                       ("bell", 1527, -5.73)], filtres
    assert abs(eq["stats"]["rms_final"] - 0.357) <= 0.001

    # ---- les 3 scénarios d'acceptation (scénario identique au test d'acceptation)
    from .test_coherence_synthetique import MAJOR, OTHER, _piece

    SR = RATE
    a = analyze_audio(_piece(1, MAJOR, 110.0, 45), SR)
    b = analyze_audio(_piece(2, OTHER, 185.0, 45), SR)
    gains = [abs(f["gain"]) for f in compute_eq(a, b, profile="legacy")["filters"]]
    assert len(gains) == 1, f"meme_timbre legacy : {len(gains)} filtres au lieu de 1"
    assert abs(gains[0] - 3.4) <= 0.05, f"gain {gains[0]:.2f} dB au lieu de 3,4"

    a = analyze_audio(np.concatenate([_piece(3, MAJOR, 110.0, 42, bright=2.0, gain=0.01),
                                      _piece(4, MAJOR, 110.0, 18, bright=0.8, gain=0.9)]), SR)
    b = analyze_audio(_piece(5, MAJOR, 110.0, 40, bright=0.8, gain=0.9), SR)
    assert compute_eq(a, b, profile="legacy")["filters"] == [], "intro legacy : filtre posé"

    a = analyze_audio(_piece(6, MAJOR, 110.0, 40, bright=1.0), SR)
    s1 = _piece(7, MAJOR, 110.0, 20, bright=2.0)
    s2 = _piece(8, MAJOR, 110.0, 20, bright=0.6)
    r1 = compute_eq(a, analyze_audio(np.concatenate([s1, s2]), SR), profile="legacy")
    r2 = compute_eq(a, analyze_audio(np.concatenate([s2, s1]), SR), profile="legacy")
    assert r1["filters"] == [] and r2["filters"] == [], "ordre legacy : filtre posé"


def test_verification_reelle_confirme_le_calcul():
    """Le fichier réellement filtré doit confirmer le taux annoncé."""
    A, B, x = pair()
    eq = compute_eq(A, B)
    import pathlib
    import tempfile

    import soundfile as sf

    tmp = pathlib.Path(tempfile.mkdtemp())
    p_a, p_c = tmp / "a.wav", tmp / "c.wav"
    sf.write(str(p_a), x.astype(np.float32), RATE, format="WAV", subtype="PCM_24")
    apply_eq(p_a, p_c, eq["filters"])
    C = analyze_file(p_c)
    verif = verification(eq, C)
    assert abs(verif["match"] - eq["stats"]["match"]) <= 15, (verif, eq["stats"])
    assert verif["match"] >= 70
    assert verif["rms_residual"] < eq["stats"]["rms_initial"]
    # le résiduel réel doit être cohérent avec la courbe théorique annoncée
    theo = np.array(eq["theo"]) - np.array(eq["b_curve"])
    assert np.max(np.abs(np.array(verif["residual"]) - theo)) < 2.0


def test_refus_si_modes_ou_plages_différents():
    """A et B analysés différemment → refus explicite (C2), aucun calcul bidon."""
    n = int(RATE * 8)
    x = 0.4 * pink_noise(n, seed=9)
    a = analyze_audio(x, RATE, mode="range", t0=0.0, t1=8.0)   # mode + plage posés
    with pytest.raises(ValueError, match="même mode"):
        compute_eq(a, analyze_audio(x, RATE))                  # « range » vs « energy »
    with pytest.raises(ValueError, match="même plage"):
        compute_eq(a, analyze_audio(x, RATE, mode="range", t0=1.0, t1=6.0))
    # même mode et même plage → accepté
    assert compute_eq(a, analyze_audio(x, RATE, mode="range",
                                       t0=0.0, t1=8.0))["stats"]["n_filters"] >= 0


def test_verification_exige_mode_et_plage_identiques():
    """La réanalyse du corrigé doit être faite avec le mode et la plage de A (C2)."""
    n = int(RATE * 8)
    x = 0.4 * pink_noise(n, seed=9)
    A = analyze_audio(x, RATE, mode="range", t0=0.0, t1=8.0)
    B = analyze_audio(x, RATE, mode="range", t0=0.0, t1=8.0)
    eq = compute_eq(A, B)
    with pytest.raises(ValueError, match="mode"):
        verification(eq, analyze_audio(x, RATE))                # « range » vs « energy »
    with pytest.raises(ValueError, match="plage"):
        verification(eq, analyze_audio(x, RATE, mode="range", t0=0.0, t1=5.0))
    verif = verification(eq, analyze_audio(x, RATE, mode="range", t0=0.0, t1=8.0))
    assert isinstance(verif["match"], float)


def test_volume_différent_ne_change_rien():
    """B = A à −40 dB : les courbes sont normalisées, quasi rien à corriger."""
    A, _, x = pair(seconds=8.0)
    B = analyze_audio(0.01 * x, RATE)
    eq = compute_eq(A, B)
    assert eq["stats"]["rms_initial"] < 0.6        # différence de timbre ≈ nulle
    assert eq["stats"]["n_filters"] <= 2


def test_gain_global_resté_manuel():
    """La correction est centrée par énergie : aucun gain global imposé.

    C2 du rapport : le niveau est retiré par le rapport des puissances totales,
    pas par la moyenne des dB (qui laisserait l'EQ imposer un gain moyen).
    Tolérance 0,1 dB : centrage mesuré −0,008 dB sur la grille de travail et
    −0,050 dB sur la grille d'affichage (125 bandes, poids différents).
    La définition elle-même est vérifiée à 1e-3 par
    ``test_offset_energetique_strict_c2``.
    """
    A, B, _ = pair()
    eq = compute_eq(A, B)
    w = np.array(eq["weights"])
    corr = np.array(eq["correction"])
    energie = float(10 * np.log10(np.sum(w * 10 ** (corr / 10)) / np.sum(w)))
    assert abs(energie) < 0.1, f"centrage énergétique {energie:+.4f} dB"
    assert isinstance(eq["offset_db"], float)      # l'offset est affiché, pas appliqué


def test_offset_energetique_strict_c2():
    """Invariant C2 à tolérance stricte : l'offset **est** le rapport de puissances.

    Recalcul indépendant de l'offset sur la grille de travail avec les mêmes
    helpers que ``compute_eq`` : égalité à 1e-3 (l'arrondi affiché vaut 1e-3).
    Et l'autre définition, en legacy, est exactement nulle en moyenne dB.
    """
    from suite.tonalmatch.analysis.eq import (
        PROFILES, _smooth_power, _spread_work, _work_grid, build_weights_v2,
    )

    A, B, _ = pair()
    eq = compute_eq(A, B)                              # standard : offset énergétique
    p = PROFILES["standard"]
    wc, _, _ = _work_grid()
    BA, BB = A.bands[12], B.bands[12]
    ca = _smooth_power(BA.centers, BA.ltas_db, wc, p["smoothing"])
    cb = _smooth_power(BB.centers, BB.ltas_db, wc, p["smoothing"])
    sa = _spread_work(A, BA, wc, p["smoothing"])
    sb = _spread_work(B, BB, wc, p["smoothing"])
    w, *_ = build_weights_v2(ca, cb, sa, sb, wc)
    offset = 10 * np.log10(np.sum(w * 10 ** (ca / 10)) / np.sum(w * 10 ** (cb / 10)))
    assert abs(offset - eq["offset_db"]) <= 1e-3, (offset, eq["offset_db"])

    eq2 = compute_eq(A, B, profile="legacy")           # legacy : moyenne dB nulle
    w2, c2 = np.array(eq2["weights"]), np.array(eq2["correction"])
    #1e-4 : les corrections affichées sont arrondies à 1e-3 (moyenne ≤ arrondi)
    assert abs(float(np.sum(w2 * c2) / np.sum(w2))) < 1e-4


def test_limite_de_16_filtres_et_signalement():
    """Cible volontairement difficile : jamais plus de 16 filtres, écart affiché."""
    n = int(RATE * 10)
    x = 0.4 * pink_noise(n, seed=5)
    truth = [(0, float(f), 7.0, 1.0) for f in np.geomspace(70, 5000, 14)]
    truth += [(0, float(f), -6.0, 6.0) for f in np.unique(np.geomspace(100, 12000, 10))]
    y = shaped(x, truth)
    # la limite de 16 filtres est celle du profil legacy (standard en plafonne à 6)
    eq = compute_eq(analyze_audio(x, RATE), analyze_audio(y, RATE), profile="legacy")
    assert eq["stats"]["n_filters"] <= 16
    if not eq["stats"]["target_met"]:
        kinds = [w_["kind"] for w_ in eq["warnings"]]
        assert "cible_non_atteinte" in kinds
        assert "16 filtres" in eq["stats"]["reason"] or "candidat" in eq["stats"]["reason"]


def test_zone_sans_energie_signalee():
    """A n'a presque rien sous 300 Hz, la référence si → le renforcement est alerté."""
    n = int(RATE * 8)
    a = sosfilt(butter(4, 300, btype="high", fs=RATE, output="sos"),
                0.4 * pink_noise(n, seed=3))
    b = 0.4 * pink_noise(n, seed=8)
    eq = compute_eq(analyze_audio(a, RATE), analyze_audio(b, RATE))
    infos = [w_ for w_ in eq["warnings"] if w_["kind"] == "info_absente"]
    assert infos, "aucun signalement sur les basses absentes du morceau"
    assert any(w_["freq"] < 400 for w_ in infos)
    assert any(w_["message"].startswith("Non corrigé") for w_ in infos)


def test_plafond_de_renforcement_dans_la_zone_vide():
    """A coupé à 16 kHz (type MP3) vs référence large bande : plafond +3 dB (C3).

    La règle vit **dans le coût** du solveur (poids ``CAP_WEIGHT``, pénalité
    quadratique au-delà de ``BOOST_CAP_DB``) sur les bandes d'affichage où
    ``w_info`` de A est nul — jamais un clipping a posteriori. Tolérance
    0,05 dB : la pénalité est quadratique, le dépassement mesuré est de
    +0,02 dB (CAP_WEIGHT=100). La bande centrée à 16 kHz est exclue : elle
    chevauche la coupure, A y a encore du contenu de 15,5 à 16 kHz, ce n'est
    pas une zone vide.
    """
    n = int(RATE * 12)
    x = 0.4 * pink_noise(n, seed=11)
    spec = np.fft.rfft(x)
    fr = np.fft.rfftfreq(n, 1.0 / RATE)
    spec[fr > 16000.0] = 0.0                        # mur d'encodage à 16 kHz
    a = np.fft.irfft(spec, n)
    b = 0.4 * pink_noise(n, seed=12)                # référence large bande…
    sb = np.fft.rfft(b)
    sb[fr > 9000.0] *= 2.5                         # …avec du HF en plus
    b = np.fft.irfft(sb, n)
    eq = compute_eq(analyze_audio(a, RATE), analyze_audio(b, RATE))

    centers = np.array(eq["centers"])
    if eq["filters"]:
        kinds = [{"bell": 0, "low_shelf": 1, "high_shelf": 2}[f["type"]]
                 for f in eq["filters"]]
        xxf = np.array([[np.log2(f["freq"]), f["gain"], np.log(f["q"])]
                        for f in eq["filters"]])
        lo, hi = centers * 2 ** (-1 / 24), centers * 2 ** (1 / 24)
        model = band_response_db(xxf, kinds, centers, lo, hi, RATE)
    else:
        model = np.zeros_like(centers)
    vide = centers > 16000.0                       # bandes entièrement au-dessus du mur
    reponse = float(model[vide].max())
    assert reponse <= BOOST_CAP_DB + 0.05, \
        f"renforcement de {reponse:+.2f} dB dans la zone vide (plafond {BOOST_CAP_DB})"
    # la zone vide reste signalée à l'utilisateur
    assert any(w_["kind"] == "info_absente" for w_ in eq["warnings"])


def test_reference_sans_information_exclue():
    """B est lowpass à 12 kHz : au-dessus, aucune cible — pas de coupe absurde."""
    n = int(RATE * 10)
    x = 0.4 * pink_noise(n, seed=6)
    sos_lp = butter(6, 12000, btype="low", fs=RATE, output="sos")
    y = sosfilt(sos_lp, x)
    eq = compute_eq(analyze_audio(x, RATE), analyze_audio(y, RATE))
    c = np.array(eq["centers"])
    w = np.array(eq["weights"])

    au_dessus = c > 19000                     # zone où Butterworth 6 p > 60 dB sous le pic de B
    assert w[au_dessus].max() == 0.0, "les bandes muettes de la référence pèsent encore"
    assert np.allclose(np.array(eq["gap"])[au_dessus], 0.0)
    assert np.allclose(np.array(eq["residual"])[au_dessus], 0.0)
    assert not [f for f in eq["filters"] if f["freq"] > 19000], \
        "un filtre a été placé dans la zone muette de la référence"

    kinds = [w_["kind"] for w_ in eq["warnings"]]
    assert "reference_sans_info" in kinds
    msg = next(w_["message"] for w_ in eq["warnings"] if w_["kind"] == "reference_sans_info")
    assert "kHz" in msg and "coupure" in msg


def test_alertes_d_energie_absente_regroupees():
    """Une zone vide dans A → un seul message par zone, pas un par bande."""
    n = int(RATE * 8)
    a = sosfilt(butter(4, 300, btype="high", fs=RATE, output="sos"), 0.4 * pink_noise(n, seed=3))
    b = 0.4 * pink_noise(n, seed=8)
    eq = compute_eq(analyze_audio(a, RATE), analyze_audio(b, RATE))
    infos = [w_ for w_ in eq["warnings"] if w_["kind"] == "info_absente"]
    assert len(infos) <= 3, [w_["message"] for w_ in infos]
    assert any("de 40 Hz" in w_["message"] or "Hz" in w_["message"] for w_ in infos)


def test_validation_sur_segments():
    """Chaque segment du morceau doit s'améliorer (pas de sur-apprentissage)."""
    A, B, _ = pair()
    eq = compute_eq(A, B)
    seg = eq["segments"]
    assert seg["count"] >= 2 and len(seg["rms_before"]) == seg["count"]
    before, after = seg["rms_before"], seg["rms_after"]
    assert sum(1 for p, q in zip(before, after) if q < p) >= seg["needed"]
    assert np.mean(after) < np.mean(before)


def test_evaluation_manuelle():
    A, B, _ = pair()
    manuels = [{"type": "low_shelf", "freq": 100.0, "gain": 4.0, "q": 0.7},
               {"type": "bell", "freq": 1500.0, "gain": -4.0, "q": 1.2},
               {"type": "high_shelf", "freq": 9000.0, "gain": 3.0, "q": 0.7}]
    eq = evaluate_filters(A, B, manuels)
    assert [f["type"] for f in eq["filters"]] == ["low_shelf", "bell", "high_shelf"]
    assert eq["stats"]["reason"].startswith("paramètres manuels")
    assert np.max(np.abs(np.array(eq["theo"]) - np.array(eq["a_curve"]))) > 0.5
    assert len(eq["residual"]) == len(eq["centers"]) == 125


def test_grille_requise_12():
    A, B, _ = pair()
    eq = compute_eq(A, B, ratio=3)
    assert eq["ratio"] == 3 and len(eq["centers"]) == 31


# ------------------------------------------------------------------ rendu
def test_true_peak_et_sans_ecretage(make_wav):
    x = 0.4 * pink_noise(RATE * 4)
    p = make_wav("fort.wav", x / (np.max(np.abs(x)) * 12.6))     # crête ≈ −22 dBFS
    tp = true_peak_db(p)
    peak_db = 20 * math.log10(1 / 12.6)
    assert tp >= peak_db - 0.5                                   # True Peak ≥ crête échantillon
    out = p.parent / "out.wav"
    info = apply_eq(p, out, [{"type": "bell", "freq": 1000.0, "gain": 6.0, "q": 1.0}])
    assert info["clipped_samples"] == 0
    assert info["peak_db"] <= 0.0


def test_ecretage_protege_en_clippant_proprement(make_wav):
    """Au-delà de 0 dBFS les échantillons sont bornés (pas de débordement mémoire)."""
    x = 0.4 * pink_noise(RATE * 3)
    p = make_wav("plein.wav", x / (np.max(np.abs(x)) * 0.9))     # crête ≈ −0,9 dBFS
    out = p.parent / "trop.wav"
    info = apply_eq(p, out, [], gain_db=12.0)
    assert info["clipped_samples"] > 0
    assert info["peak_db"] <= 0.0
    assert info["peak_db"] > -0.1                                  # effectivement poussé au max


def test_protection_contre_lecretage(make_wav):
    x = 0.4 * pink_noise(RATE * 4)
    p = make_wav("plein.wav", x / (np.max(np.abs(x)) * 0.99))
    out, safe = p.parent / "e.wav", p.parent / "s.wav"
    apply_eq(p, out, [{"type": "high_shelf", "freq": 4000.0, "gain": 12.0, "q": 0.7}])
    tp = true_peak_db(out)
    if tp > -1.0:
        gain = round(-1.0 - tp, 2)
        apply_eq(out, safe, [], gain_db=gain)
        assert true_peak_db(safe) <= -1.0 + 0.05


def test_stereo_comme_mono_et_true_peak_stereo(make_wav):
    """Fichier stéréo : rendu identique au filtrage par canal, TP sans crash."""
    import soundfile as sf

    rng = np.random.default_rng(7)
    left = 0.3 * rng.standard_normal(RATE * 4)
    left /= np.abs(left).max() / 0.5
    right = 0.2 * rng.standard_normal(RATE * 4)
    right /= np.abs(right).max() / 0.5
    stereo = np.stack([left, right], axis=1)
    p = make_wav("stereo.wav", stereo)
    filtres = [{"type": "bell", "freq": 1000.0, "gain": -4.0, "q": 1.2},
               {"type": "low_shelf", "freq": 120.0, "gain": 5.0, "q": 0.7}]

    out = p.parent / "stereo-eq.wav"
    info = apply_eq(p, out, filtres)
    assert info["channels"] == 2 and info["clipped_samples"] == 0

    data, _ = sf.read(str(p))
    y, _ = sf.read(str(out))
    from suite.tonalmatch.analysis.render import sos_matrix

    sos = sos_matrix(filtres, RATE)
    ref = np.stack([sosfilt(sos, data[:, c], axis=0) for c in range(2)], axis=1)
    assert np.max(np.abs(y - ref)) < 1e-5        # seule la quantification 24 bits diffère

    tp = true_peak_db(p)                          # ne doit plus lever ValueError
    assert tp >= 20 * math.log10(np.abs(data).max()) - 0.5
    assert math.isfinite(integrated_loudness(p))


def test_loudness_et_compensation_ab(make_wav):
    a = make_wav("a.wav", 0.4 * pink_noise(RATE * 6))
    louder = make_wav("b.wav", 0.4 * pink_noise(RATE * 6) + 0.1 * np.sin(
        2 * np.pi * 50 * np.arange(RATE * 6) / RATE))
    la, lb = integrated_loudness(a), integrated_loudness(louder)
    assert la != lb
    info = gain_for_preview(a, louder, tp_limit_db=-1.0)
    assert abs(info["match_db"] - (la - lb)) < 0.2
    assert info["preview_gain_db"] <= info["match_db"] + 1e-6   # jamais au-delà de la marge


def test_reponse_cloche_exacte_au_centre():
    """Le gain au centre exact d'une cloche est le gain demandé (RBJ)."""
    from suite.tonalmatch.analysis.eq import _response_db

    x = np.array([[np.log2(1000.0), 6.0, math.log(2.0)]])
    resp = _response_db(x, [0], np.array([1000.0]), RATE)
    assert abs(resp[0] - 6.0) < 1e-6
    # hors centre la réponse chute bien (couverture par le filtre)
    off = _response_db(x, [0], np.array([1000.0 * 2 ** 1.0]), RATE)
    assert off[0] < 2.0


def test_elagage_arriere_aucun_filtre_sous_le_seuil():
    """Élagage arrière (C3) : tout filtre restant a un gain marginal ≥ seuil.

    Paire à budget saturé (31/32) : le gain marginal de chaque filtre est
    mesuré par ablation sur le coût complet (régime actif de la paire) — aucun
    ne doit être sous ``min_improve`` du profil (0,15 dB) en fin de recherche.
    Et le budget épuisé avec plus de3 filtres à la borne déclenche l'alerte
    explicite « écart non corrigeable ».
    """
    from .test_coherence_synthetique import MAJOR, OTHER, _piece
    from suite.tonalmatch.analysis.eq import (
        PROFILES, _smooth_power, _spread_work, _work_grid, build_weights_v2,
        band_response_db,
    )

    p = PROFILES["standard"]
    A = analyze_audio(_piece(31, MAJOR, 87.31, 45), RATE)
    B = analyze_audio(_piece(32, OTHER, 261.63, 45), RATE)
    eq = compute_eq(A, B)
    assert eq["filters"], "paire saturée sans aucun filtre"

    wc, wlo, whi = _work_grid()
    BA, BB = A.bands[12], B.bands[12]
    ca = _smooth_power(BA.centers, BA.ltas_db, wc, p["smoothing"])
    cb = _smooth_power(BB.centers, BB.ltas_db, wc, p["smoothing"])
    sa = _spread_work(A, BA, wc, p["smoothing"])
    sb = _spread_work(B, BB, wc, p["smoothing"])
    w, *_ = build_weights_v2(ca, cb, sa, sb, wc)
    off = 10 * np.log10(np.sum(w * 10 ** (ca / 10)) / np.sum(w * 10 ** (cb / 10)))
    corr = -((ca - cb) - off)
    tol = np.clip(sb, p["tol"][0], p["tol"][1])

    def cout(kinds, x):
        m = band_response_db(x, kinds, wc, wlo, whi, RATE) if kinds else np.zeros_like(wc)
        e = np.sign(corr - m) * np.maximum(np.abs(corr - m) - tol, 0.0)
        return float(np.sqrt(np.sum(w * e ** 2) / np.sum(w)))

    kinds = [{"bell": 0, "low_shelf": 1, "high_shelf": 2}[f["type"]]
             for f in eq["filters"]]
    x = np.array([[np.log2(f["freq"]), f["gain"], np.log(f["q"])] for f in eq["filters"]])
    base = cout(kinds, x)
    for i in range(len(kinds)):
        sans = np.vstack([x[:i], x[i + 1:]])
        marge = cout(kinds[:i] + kinds[i + 1:], sans) - base
        assert marge >= p["min_improve"], (
            f"filtre {i} ({eq['filters'][i]['type']} "
            f"{eq['filters'][i]['freq']:.0f} Hz) laissé avec la marge "
            f"{marge:.3f} < {p['min_improve']}")

    # 5 filtres à la borne de ±6 dB → alerte explicite
    alertes = [w_ for w_ in eq["warnings"]
               if w_["kind"] == "ecart_non_corrigeable"]
    assert alertes, "aucune alerte d'écart non corrigeable sur paire saturée"
    assert "±6 dB" in alertes[0]["message"]
    assert "l’arrangement" in alertes[0]["message"]


def test_alerte_ecart_non_corrigeable_conditions():
    """L'alerte se déclenche à ≥3 filtres à la borne, ou recherche épuisée hors zone."""
    from suite.tonalmatch.analysis.eq import _warnings

    def alertes(gains, target_met=False, zone_final=5.0, max_filters=6):
        filtres = [{"type": "bell", "freq": 1000.0 * (i + 1), "gain": g, "q": 1.0}
                   for i, g in enumerate(gains)]
        out = _warnings(filtres, np.zeros(5), np.linspace(100.0, 10000.0, 5),
                        np.ones(5), target_met, 3.0, "budget", max_filters,
                        profile="standard", zone_final=zone_final)
        return [w_ for w_ in out if w_["kind"] == "ecart_non_corrigeable"]

    # ≥3 filtres à la borne → alerte avec le message demandé
    msgs = alertes([6.0, -6.0, 6.0, 1.0])
    assert msgs and "±6 dB" in msgs[0]["message"]
    assert "l’arrangement, la tessiture et le choix de la référence" in msgs[0]["message"]
    # 2 seulement à la borne, mais cible atteinte → pas d'alerte
    assert not alertes([6.0, -6.0, 1.0, 0.5], target_met=True)
    # recherche épuisée + résiduel hors zone → alerte même sans3 filtres à la borne
    assert alertes([1.0, 1.0, 1.0], target_met=False, zone_final=4.0)
    # recherche épuisée mais zone respectée (≤ ZONE_EPS =0,05) → pas d'alerte
    assert not alertes([1.0, 1.0, 1.0], target_met=False, zone_final=0.03)
    # cible atteinte, zone résiduelle faible → pas d'alerte
    assert not alertes([1.0, 1.0, 1.0], target_met=True, zone_final=0.03)


def test_metrique_honneur_c5():
    """C5 : conformité à la zone, RMS hors zone et 4 zones, avant/après ;
    la vérification recalcule ces grandeurs sur le fichier réellement filtré ;
    le profil legacy (pas de zone) renvoie null plutôt qu'un seuil fabriqué."""
    A, B, x = pair()
    eq = compute_eq(A, B)
    st = eq["stats"]
    # conformité et hors zone, avant / après
    assert st["conformity_before"] is not None and st["conformity_after"] is not None
    assert 0.0 <= st["conformity_before"] <= 100.0
    assert st["conformity_after"] >= st["conformity_before"], st
    assert st["out_of_zone_rms_after"] <= st["out_of_zone_rms_before"] + 1e-6, st
    # 4 zones : graves < 250, bas-médiums 250–1000, haut-médiums 1–4 k, aigus > 4 k
    assert st["zone_labels"] == ["graves", "bas-médiums", "haut-médiums", "aigus"]
    assert len(st["zones_before"]) == 4 and len(st["zones_after"]) == 4
    # l'ancien champ est conservé mais marqué obsolète
    assert "match" in st and "obsolète" in st["match_note"]
    # la tolérance utilisée est exposée (additive) pour la vérification
    assert eq["tolerance"] is not None and len(eq["tolerance"]) == len(eq["centers"])

    # vérification sur le fichier réellement filtré : mêmes grandeurs recalculées
    import pathlib
    import tempfile

    import soundfile as sf

    tmp = pathlib.Path(tempfile.mkdtemp())
    p_a, p_c = tmp / "a.wav", tmp / "c.wav"
    sf.write(str(p_a), x.astype(np.float32), RATE, format="WAV", subtype="PCM_24")
    apply_eq(p_a, p_c, eq["filters"])
    v = verification(eq, analyze_file(p_c))
    assert v["conformity"] is not None
    assert v["conformity"] >= v["conformity_before"]
    assert len(v["zones"]) == 4
    assert "obsolète" in v["match_note"]

    # legacy : pas de zone de tolérance → métrique absente (aucun seuil inventé)
    leg = compute_eq(A, B, profile="legacy")
    stl = leg["stats"]
    assert stl["conformity_before"] is None and stl["conformity_after"] is None
    assert stl["zones_before"] is None and leg["tolerance"] is None


def test_liste_de_filtres_vide_aucune_recherche_a4fix():
    """``seed=[]`` = aucune EQ : courbe plate, métriques de l'original,
    aucune recherche (seul ``seed=None`` lance la recherche complète)."""
    A, B, _ = pair()
    eq = compute_eq(A, B, seed=[], optimize=False)
    assert eq["filters"] == []
    assert eq["stats"]["n_filters"] == 0
    # métriques de l'original : le résiduel est l'écart initial
    assert eq["stats"]["rms_final"] == eq["stats"]["rms_initial"]
    assert eq["stats"]["conformity_after"] == eq["stats"]["conformity_before"]
    assert eq["stats"]["out_of_zone_rms_after"] == eq["stats"]["out_of_zone_rms_before"]
    # courbe plate : réponse nulle, corrigé théorique = A décalé
    assert all(c == 0.0 for c in eq["eq_curve"])
    assert np.allclose(np.asarray(eq["theo"]) - np.asarray(eq["a_curve"]),
                       -eq["offset_db"], atol=2e-3)
    assert "aucune EQ" in eq["stats"]["reason"]
    # la recherche complète (seed=None) produit bien des filtres, elle, sur cette paire
    plein = compute_eq(A, B, seed=None, profile="legacy")
    assert plein["stats"]["n_filters"] >= 1


def test_alertes_dindicateurs_b2():
    """B2 : un écart d'indicateur (PSR, crête, LRA, stéréo) n'est signalé que
    si le timbre est dans la zone — l'EQ ne le corrige pas."""
    from suite.tonalmatch.analysis.eq import _indicator_warnings, EXTRA_MIN_DELTA

    n = int(RATE * 8)
    x = 0.4 * pink_noise(n, seed=13)
    # une pointe d'un échantillon : même timbre, crête et PSR très différents
    y = x.copy()
    y[int(RATE * 3.0)] = 1.0
    a, b = analyze_audio(x, RATE), analyze_audio(y, RATE)

    # hors zone → aucun message d'indicateur (l'écart d'EQ reste le principal)
    assert _indicator_warnings(a, b, in_zone=False) == []
    # dans la zone → le message honnête
    msgs = _indicator_warnings(a, b, in_zone=True)
    assert any(m["kind"] == "indicateur" and "PSR" in m["message"]
               and "dynamique des attaques" in m["message"] for m in msgs), msgs

    # intégration : la paire est spectre quasi identique → dans la zone → alerte
    eq = compute_eq(a, b)
    assert eq["stats"]["target_met"] or eq["stats"]["conformity_after"] >= 90.0, eq["stats"]
    assert any(w["kind"] == "indicateur" for w in eq["warnings"]), eq["warnings"]
    # les indicateurs des deux fichiers sont exposés (jamais par le solveur)
    assert eq["extras"]["a"]["psr_db"] is not None
    assert eq["extras"]["b"]["psr_db"] is not None
    # seuils de départ documentés
    assert EXTRA_MIN_DELTA["psr_db"] == 2.0
