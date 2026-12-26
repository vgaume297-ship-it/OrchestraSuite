"""Tests SendCal.

1. test synthétique : r retrouvé à ±0,1 dB pour plusieurs g et r
2. test de décalage : W1 décalé de 1 échantillon → avertissement
3. test de queue tronquée → avertissement
4. test de non-régression sur les exports réels de l'utilisateur
+ contrôles de qualité, cible/verdicts, appariement, ligne de commande.
"""

import math
import shutil
import os
import subprocess

import numpy as np
import pytest
import soundfile as sf
from scipy.signal import fftconvolve

from conftest import TEST_FILES
from suite.sendcal import cli
from suite.sendcal.core import AnalysisError, LinearityError, analyze_pair, read_audio
from suite.sendcal.pairing import pair_files, parse_send
from suite.sendcal.report import (
    anchor_stats,
    apply_base,
    build_target,
    enrich,
    recommend,
    to_csv,
    to_json,
)

REAL_DIR = str(TEST_FILES / "SendCal")
HAVE_REAL = os.path.isdir(REAL_DIR)

SR = 44100
RT60 = 2.0  # s


# ------------------------------------------------------------------ helpers

def _write(path, data, sr=SR):
    data = np.asarray(data, dtype=np.float64)
    if data.ndim == 1:
        data = np.stack([data, data], axis=1)
    sf.write(str(path), data, sr, subtype="FLOAT")
    return str(path)


def synth_pair(tmpdir, r_db, s1, seed=7, dur=4.0, fade=True, w2_k=None,
               s2=-30.0, w2_dry_gain=1.0, w2_actual_db=None, peak=None, tag="X",
               sr=SR, tail_silence_s=0.0):
    """Construit W0/W1 (et W2) : A = bruit coloré, IR = bruit à décroissance
    exponentielle (RT60 2 s), R = A * IR avec gain imposé par r_db.

    W0 = A + R   ;   W1 = A + g·R   avec g = 10^(s1/20)
    w2_k : si défini, W2 = A + g2·(k·R) — k ≠ 1 simule un 3ᵉ export incohérent.
    w2_dry_gain : gain (linéaire) différent sur le séchant du 3ᵉ export (+3 dB, etc.).
    w2_send_actual_db : send réellement utilisé dans le DAW pour le 3ᵉ export,
        différent de s2 (déclaré) → export incohérent.
    tail_silence_s : place une vraie fin silencieuse (queue non tronquée).
    → (chemin_w0, chemin_w1, chemin_w2|None, r_imposé)
    """
    rng = np.random.default_rng(seed)
    n = int(sr * dur)

    # A : bruit coloré (filtrage passe-bas à 1 pôle)
    white = rng.standard_normal(n)
    a_num = math.exp(-2 * math.pi * 900.0 / sr)
    a_col = np.empty(n)
    acc = 0.0
    for i in range(n):  # simple récurrence, n limité dans les tests
        acc = (1 - a_num) * white[i] + a_num * acc
        a_col[i] = acc
    a_col /= np.max(np.abs(a_col)) + 1e-12

    if fade:  # fondu de fin sur A, avant la convolution
        n_fade = int(0.6 * sr)
        ramp = 0.5 * (1 + np.cos(np.linspace(0, np.pi, n_fade)))
        a_col = a_col.copy()
        a_col[-n_fade:] *= ramp

    # IR : bruit × décroissance exponentielle, RT60 = 2 s
    m = int(sr * 2.5)
    tir = np.arange(m) / sr
    ir = rng.standard_normal(m) * 10 ** (-3.0 * tir / RT60)
    ir /= np.sqrt(np.sum(ir ** 2))

    r_raw = fftconvolve(a_col, ir)[:n]
    target = 10 ** (r_db / 10.0)
    scale = math.sqrt(target * np.sum(a_col ** 2) / (np.sum(r_raw ** 2) + 1e-30))
    r_sig = r_raw * scale

    g = 10 ** (s1 / 20.0)
    w0 = a_col + r_sig
    w1 = a_col + g * r_sig

    if peak is not None:
        scale_pk = peak / (np.max(np.abs(w0)) + 1e-30)
        w0, w1 = w0 * scale_pk, w1 * scale_pk
    else:
        scale_pk = 1.0

    if tail_silence_s > 0:  # fin réellement silencieuse, appliquée aux deux exports
        n_sil = int(tail_silence_s * sr)
        win = np.ones(n)
        win[-n_sil:] = 0.0
        ramp_n = int(0.02 * sr)
        win[-n_sil - ramp_n:-n_sil] = 0.5 * (1 + np.cos(np.linspace(0, np.pi, ramp_n)))
        w0, w1 = w0 * win, w1 * win

    p0 = _write(os.path.join(tmpdir, f"{tag} Wet.wav"), w0, sr)
    p1 = _write(os.path.join(tmpdir, f"{tag} {s1:g} dB.wav"), w1, sr)

    p2 = None
    if w2_k is not None or w2_dry_gain != 1.0 or w2_actual_db is not None:
        # 3ᵉ export (linéarité) : send réel (w2_actual_db) vs déclaré (s2)
        g2 = 10 ** ((w2_actual_db if w2_actual_db is not None else s2) / 20.0)
        w2 = (a_col * w2_dry_gain + g2 * (r_sig * (w2_k if w2_k is not None else 1.0))) * scale_pk
        if tail_silence_s > 0:
            w2 = w2 * win
        p2 = _write(os.path.join(tmpdir, f"{tag} W2 {s2:g} dB.wav"), w2, sr)

    return p0, p1, p2, r_db


# ------------------------------------------------------- 1. test synthétique

def test_exports_identiques_rejetes(tmp_path):
    """W0 ≡ W1 (send non changé entre les exports) → AnalysisError explicite.

    Régression : les fichiers identiques produisaient r = NaN, affiché dans
    l'UI comme « cible à définir » alors que la cible existait bien."""
    p0, _, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Idem")
    w0, sr, _ = read_audio(p0)
    p1 = _write(os.path.join(str(tmp_path), "Idem -15 dB.wav"), w0, sr)
    with pytest.raises(AnalysisError, match="identiques"):
        analyze_pair(p0, p1, -15.0, name="Idem")


def test_reco_r_non_calculable_ne_mentionne_pas_la_cible():
    """r non fini + cible définie → message « r non calculable », pas « cible non définie »."""
    out = recommend(r=None, rho=None, s1=-15.0, target=-20.0, uncertainty=1.0)
    assert out["send_reco"] is None and out["verdict"] == "—"
    assert "r non calculable" in out["message"]
    # sans cible, le message d'origine est conservé
    none = recommend(r=None, rho=None, s1=-15.0, target=None, uncertainty=1.0)
    assert "cible non définie" in none["message"]

@pytest.mark.parametrize("r_db", [-10, -5, 0, 5])
@pytest.mark.parametrize("s1", [-15, -20, -9])
def test_synthetique(tmp_path, r_db, s1):
    """r retrouvé à ±0,1 dB de la valeur imposée, pour plusieurs g et r."""
    p0, p1, _, _ = synth_pair(str(tmp_path), r_db, s1, tag=f"T{r_db}_{s1}")
    res = analyze_pair(p0, p1, s1, name="Synth")
    assert abs(res["r_energy"] - r_db) <= 0.1, res["r_energy"]
    assert math.isfinite(res["r_k"])
    assert abs(res["rho_energy"] - (r_db + s1)) <= 0.1


# --------------------------------------------------------- 2. test décalage

def test_decalage_1_echantillon(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Dec")
    w1, sr, _ = read_audio(p1)
    w1 = np.vstack([np.zeros((1, w1.shape[1])), w1[:-1]])  # +1 échantillon
    p1s = _write(str(tmp_path / "Dec -15 dB dec.wav"), w1, sr)
    res = analyze_pair(p0, p1s, -15, name="Dec")
    assert res["offset"] != 0, res["offset"]
    assert any("décalage de contrôle" in w for w in res["warnings"])


def test_alignement_zero_par_defaut(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Ok")
    res = analyze_pair(p0, p1, -15, name="Ok")
    assert res["offset"] == 0


# -------------------------------------------------- 3. test queue tronquée

def test_queue_tronquee(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, fade=False, tag="Q")
    w0, sr, _ = read_audio(p0)
    w1, _, _ = read_audio(p1)
    cut = int(1.2 * sr)  # coupe en plein déclin, fin de fichier encore forte
    p0c = _write(str(tmp_path / "Q Wet coupe.wav"), w0[:-cut], sr)
    p1c = _write(str(tmp_path / "Q -15 dB coupe.wav"), w1[:-cut], sr)
    res = analyze_pair(p0c, p1c, -15, name="Q")
    assert any("queue possiblement tronquée" in w for w in res["warnings"]), res["warnings"]
    assert res["tail_level_db"] > -80


def test_queue_silencieuse_pas_d_avertissement(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, fade=True, tag="S",
                              tail_silence_s=1.5)
    res = analyze_pair(p0, p1, -15, name="S")
    assert not any("queue possiblement tronquée" in w for w in res["warnings"]), res["warnings"]


# ------------------------------------------- 4. non-régression (exports réel)

REGRESSION = [
    # (instrument, W0, W1, s1, r attendu, tolérance)
    ("Clarinette", "Clarinet Wet.aif", "Clarinet − 15 dB.aif", -15, -6.4, 0.1),
    ("Violons", "Violins Wet.aif", "Violins − 15 dB.aif", -15, -8.7, 0.1),
    ("Guitare", "Guitar Wet.aif", "Guitar − 20 dB.aif", -20, 1.7, 0.1),
    ("Trompette", "Trumpet Wet.aif", "Trrumpet − 15 dB.aif", -15, -5.8, 0.1),
    ("Flûte", "Flute Wet.aif", "Flute − 15 dB.aif", -15, -4.6, 0.1),
    # Orgue : « Pump Organ Wet.aif » ré-exporté le 16/10 (référence +3,29 dB)
    ("Orgue positif", "Pump Organ Wet.aif", "Pump Organ − 15 dB.aif", -15, 3.3, 0.2),
]


@pytest.mark.skipif(not HAVE_REAL, reason="exports réels absents")
@pytest.mark.parametrize("name,w0,w1,s1,expected,tol", REGRESSION)
def test_non_regression(name, w0, w1, s1, expected, tol):
    res = analyze_pair(os.path.join(REAL_DIR, w0), os.path.join(REAL_DIR, w1),
                       s1, name=name)
    assert abs(res["r_energy"] - expected) <= tol, (res["r_energy"], expected)


# ------------------------------------------------- contrôles de qualité

def test_durees_differentes_erreur(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Dur")
    w1, sr, _ = read_audio(p1)
    p1s = _write(str(tmp_path / "Dur -15 dB court.wav"), w1[:-500], sr)
    with pytest.raises(AnalysisError, match="durées différentes"):
        analyze_pair(p0, p1s, -15, name="Dur")


def test_frequences_differentes_erreur(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Fs")
    w1, sr, _ = read_audio(p1)
    p1s = _write(str(tmp_path / "Fs -15 dB 48k.wav"), w1, 48000)
    with pytest.raises(AnalysisError, match="fréquences d'échantillonnage"):
        analyze_pair(p0, p1s, -15, name="Fs")


def test_s1_trop_petit_avertit(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -3, tag="S1")
    res = analyze_pair(p0, p1, -3, name="S1")
    assert any("peu précis" in w for w in res["warnings"])


def test_s1_nul_erreur(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Nul")
    with pytest.raises(AnalysisError):
        analyze_pair(p0, p1, 0, name="Nul")


def test_ecretage_avertit(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, peak=1.0, tag="Clip")
    res = analyze_pair(p0, p1, -15, name="Clip")
    assert any("écrêtage possible" in w for w in res["warnings"])
    assert any("pic de W0" in w for w in res["warnings"])


def test_r_horsBornes_avertit(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -25, -15, tag="Hors")
    res = analyze_pair(p0, p1, -15, name="Hors")
    assert any("résultat inhabituel" in w for w in res["warnings"])


@pytest.mark.skipif(not shutil.which("afconvert"), reason="Conversion M4A réservée à macOS")
def test_m4a_avertissement(tmp_path):
    aif = str(tmp_path / "m.aif")
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="M")
    subprocess.run(["afconvert", "-f", "AIFF", "-d", "BEI16", p0, aif], check=True)
    m4a = str(tmp_path / "m.m4a")
    r = subprocess.run(["afconvert", "-f", "m4af", "-d", "aac", aif, m4a],
                       capture_output=True)
    if r.returncode != 0:
        pytest.skip("encodage m4a indisponible")
    res = analyze_pair(m4a, p1, -15, name="M4A")
    assert any("bruit de codage" in w for w in res["warnings"])


# ------------------------------------------------ validation de linéarité

def test_linearite_ok(tmp_path):
    p0, p1, p2, r = synth_pair(str(tmp_path), -6, -15, w2_k=1.0, s2=-30, tag="Lin")
    res = analyze_pair(p0, p1, -15, name="Lin", w2_path=p2, s2=-30)
    assert res["linearity"]["ok"]
    assert abs(res["linearity"]["delta_k"]) < 1.0


def test_linearite_ecart(tmp_path):
    # 3ᵉ export fait avec un send réel de -30 dB alors que le nom annonce -15 dB
    p0, p1, p2, r = synth_pair(str(tmp_path), -6, -15, s2=-15, w2_actual_db=-30, tag="Lin2")
    res = analyze_pair(p0, p1, -15, name="Lin2", w2_path=p2, s2=-15)
    assert not res["linearity"]["ok"]
    assert abs(res["linearity"]["delta_k"]) > 1.0
    assert any("linéarité" in w for w in res["warnings"])


def test_linearite_export_incompatible(tmp_path):
    """3ᵉ export de durée différente → LinearityError, analyse principale possible."""
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Lin3")
    w2, sr, _ = read_audio(p1)
    p2 = _write(str(tmp_path / "Lin3 -30 dB.wav"), w2[:-1000], sr)
    with pytest.raises(LinearityError):
        analyze_pair(p0, p1, -15, name="Lin3", w2_path=p2, s2=-30)
    res = analyze_pair(p0, p1, -15, name="Lin3")  # sans le 3ᵉ export : OK
    assert res["linearity"] is None and res["r_k"] is not None


# --------------------------------------------------- cible, verdicts, exports

def test_anchor_stats():
    stats = anchor_stats([-21.0, -23.0, -22.0])
    assert stats == {"n": 3, "median": -22.0, "std": round(math.sqrt(2 / 3), 3)}
    assert anchor_stats([]) == {"n": 0, "median": None, "std": None}


def test_target_mediane_et_manuelle():
    results = [{"name": "A", "rho_k": -21.0}, {"name": "B", "rho_k": -25.0}]
    t = build_target(results, {"A", "B"})
    assert t["value"] == -23.0 and t["source"] == "ancres" and t["n"] == 2
    assert t["uncertainty"] >= 1.0
    t2 = build_target(results, {"A"}, manual=-20.0)
    assert t2["value"] == -20.0 and t2["source"] == "manuel"


def test_incertitude_plancher_1db():
    results = [{"name": "A", "rho_k": -21.0}, {"name": "B", "rho_k": -21.0}]
    t = build_target(results, {"A", "B"})  # σ = 0 → plancher 1,0 dB
    assert t["uncertainty"] == 1.0


def test_applicabilite_et_valeurs_hors_bornes():
    """Le send recommandé est TOUJOURS calculé ; applicabilité et valeur
    applicable sont séparées du reste."""
    ok = recommend(r=-20.0, rho=-35.0, s1=-15.0, target=-33.0, uncertainty=1.0)
    assert ok["verdict"] == "OK" and ok["send_reco"] == -13.0
    assert ok["send_applicable"] == -13.0 and ok["ecart"] == 2.0
    assert not ok["alerte"] and not ok["a_verifier"]

    plaf = recommend(r=-30.0, rho=-45.0, s1=-15.0, target=-22.0, uncertainty=1.0)
    assert plaf["verdict"] == plaf["applicabilite"] == "PLAFONNÉ"
    assert plaf["send_reco"] == 8.0            # valeur brute affichée
    assert plaf["send_applicable"] == 0.0      # valeur applicable (plafond)
    assert "niveau maximal d’envoi de 0 dB" in plaf["message"]

    neg = recommend(r=0.0, rho=-15.0, s1=-15.0, target=-35.0, uncertainty=1.0)
    assert neg["verdict"] == neg["applicabilite"] == "NÉGLIGEABLE"
    assert neg["send_reco"] == -35.0 and neg["send_applicable"] == -30.0
    assert "inférieur à −30 dB" in neg["message"]

    none = recommend(r=-20.0, rho=-35.0, s1=-15.0, target=None, uncertainty=1.0)
    assert none["send_reco"] is None and none["verdict"] == "—"


def test_alerte_ne_masque_jamais_la_recommandation():
    """|écart| > seuil → « par rapport au réglage actuel », mais la recommandation
    reste affichée, avec écart et applicabilité en colonnes distinctes."""
    # écart = send_reco − s1 = −10 − (−1) = −9 dB > 3 dB
    check = recommend(r=-20.0, rho=-21.0, s1=-1.0, target=-30.0, uncertainty=1.0)
    assert check["alerte"] and check["a_verifier"]
    assert check["send_reco"] is not None and check["send_reco"] == -10.0
    assert check["ecart"] == -9.0 and check["verdict"] == "OK"
    assert "par rapport au réglage actuel" in check["alert_message"]
    assert check["message"] == ""  # aucun problème d'applicabilité

    # même instrument, seuil plus souple : plus d'alerte, reco identique
    quiet = recommend(r=-20.0, rho=-21.0, s1=-1.0, target=-30.0, uncertainty=1.0,
                      alert_threshold=12.0)
    assert not quiet["alerte"] and quiet["send_reco"] == check["send_reco"]


def test_alerte_etait_equivalente_au_ancien_a_verifier():
    """L'alerte reprend l'ancien test |ρ − cible| > 3 : même résultat."""
    for r, s1, target in [(-20, -15, -30), (3.5, -15, -20.2), (-8.6, -15, -20.2)]:
        rec = recommend(r=r, rho=r + s1, s1=s1, target=target, uncertainty=1.0)
        assert rec["alerte"] == (abs((r + s1) - target) > 3.0)


def test_exports_csv_json(tmp_path):
    results = [{
        "name": "Clarinette", "w0": "a", "w1": "b", "s1": -15.0,
        "r_k": -6.33, "r_energy": -6.38, "r_used": -6.38, "base_r": "energy",
        "rho_k": -21.33, "rho_energy": -21.38, "rho_used": -21.38,
        "offset": 0, "linearity": {"ok": True}, "warnings": ["w1"],
        "send_reco": -15.9, "send_applicable": -15.9, "ecart": -0.9,
        "uncertainty": 1.0, "verdict": "OK", "applicabilite": "OK",
        "seuil_alerte": 3.0,
        "alerte": False, "a_verifier": False, "message": "",
    }]
    target = {"value": -22.0, "source": "ancres", "n": 1, "median": -22.0,
              "std": 0.0, "uncertainty": 1.0}
    csv_bytes = to_csv(results, target, {"Clarinette"})
    text = csv_bytes.decode("utf-8-sig")
    assert "instrument;w0;w1" in text
    assert "Clarinette" in text and "-15.9" in text and "OK" in text
    # nouvelles colonnes : applicable, écart, applicabilité, alerte, seuil, base
    for col in ("send_applicable_db", "ecart_db", "applicabilite", "alerte",
                "seuil_alerte_db", "r_utilise_db", "base_r"):
        assert col in text.splitlines()[0], col
    assert "-0.9" in text and ";non;3.0;OK;" in text  # ecart, alerte, seuil, verdict
    js = to_json(results, target, {"Clarinette"}).decode("utf-8")
    assert '"ancre": true' in js and "Clarinette" in js
    assert '"applicabilite": "OK"' in js and '"ecart": -0.9' in js
    assert '"base_r": "energy"' in js and '"seuil_alerte_db": 3' in js


def test_apply_base_k_vs_energie():
    """La base pilote r_used/rho_used (donc écart et alerte) ; les deux r restent."""
    results = [{"name": "A", "r_k": -6.3, "r_energy": -6.4, "s1": -15.0}]
    apply_base(results, "energy")
    assert results[0]["r_used"] == -6.4 and results[0]["rho_used"] == -21.4
    apply_base(results, "k")
    assert results[0]["r_used"] == -6.3 and results[0]["rho_used"] == -21.3
    assert results[0]["r_k"] == -6.3 and results[0]["r_energy"] == -6.4


# ------------------------------------- test d'acceptation (exports réels)

ACCEPT_ANCHORS = {"Clarinette", "Trompette", "Flûte", "Guitare"}


def _real_results():
    results = []
    for name, w0, w1, s1, _, _ in REGRESSION:
        results.append(analyze_pair(os.path.join(REAL_DIR, w0),
                                    os.path.join(REAL_DIR, w1), s1, name=name))
    return results


@pytest.mark.skipif(not HAVE_REAL, reason="exports réels absents")
def test_acceptation_reco_toujours_affichee():
    """Ancres : clarinette, trompette, flûte, guitare · r en énergie · ±0,5 dB."""
    results = _real_results()
    apply_base(results, "energy")
    target = build_target(results, ACCEPT_ANCHORS)
    assert abs(target["value"] - (-20.2)) <= 0.5, target["value"]  # médiane
    enrich(results, target, base="energy", alert_threshold=3.0)
    by = {r["name"]: r for r in results}

    orgue = by["Orgue positif"]
    assert orgue["send_reco"] is not None                  # visible même en alerte
    assert abs(orgue["send_reco"] - (-23.7)) <= 0.5
    assert abs(orgue["ecart"] - (-8.7)) <= 0.5
    assert orgue["alerte"] and orgue["applicabilite"] == "OK"
    assert orgue["send_applicable"] == orgue["send_reco"]  # OK → pas de borne

    viol = by["Violons"]
    assert abs(viol["send_reco"] - (-11.6)) <= 0.5
    assert abs(viol["ecart"] - 3.4) <= 0.5
    assert viol["alerte"] and viol["send_reco"] is not None
    assert viol["applicabilite"] == "OK"

    for name in ("Clarinette", "Trompette", "Flûte"):
        r = by[name]
        assert not r["alerte"] and abs(r["ecart"]) < 3.0, (name, r["ecart"])
        assert r["send_reco"] is not None

    guit = by["Guitare"]
    assert abs(guit["ecart"] - (-2.0)) <= 0.5
    assert not guit["alerte"] and guit["send_reco"] is not None


@pytest.mark.skipif(not HAVE_REAL, reason="exports réels absents")
def test_acceptation_cible_decale_tous_les_reco():
    """Bouger la cible de X dB décale tous les sends recommandés de X dB."""
    results = _real_results()
    apply_base(results, "energy")
    t0 = build_target(results, ACCEPT_ANCHORS)
    enrich(results, t0, base="energy")
    recos0 = {r["name"]: r["send_reco"] for r in results}

    t1 = build_target(results, ACCEPT_ANCHORS, manual=t0["value"] - 2.0)
    enrich(results, t1, base="energy")
    for r in results:
        assert abs(r["send_reco"] - (recos0[r["name"]] - 2.0)) < 1e-6, r["name"]
        # l'alerte suit l'écart, pas la recommandation elle-même
        assert r["alerte"] == (abs(r["ecart"]) > 3.0)


# --------------------------------------------------------------- appariement

def test_parse_send():
    assert parse_send("Clarinet − 15 dB.aif") == -15.0
    assert parse_send("Clarinet -15dB") == -15.0
    assert parse_send("Guitare +1,7 dB.wav") == 1.7
    assert parse_send("Pump Organ − 15 dB.aif") == -15.0
    assert parse_send("Violins Wet.aif") is None


def test_pairing_auto(tmp_path):
    files = [
        str(tmp_path / "Clarinet Wet.aif"),
        str(tmp_path / "Clarinet Dry.aif"),
        str(tmp_path / "Clarinet − 15 dB.aif"),
        str(tmp_path / "Clarinet − 30 dB.aif"),
        str(tmp_path / "Trumpet Wet.aif"),
        str(tmp_path / "Trrumpet − 15 dB.aif"),
    ]
    pairs, unpaired = pair_files(files)
    by_name = {p["instrument"]: p for p in pairs}
    assert "Clarinet" in by_name
    cl = by_name["Clarinet"]
    # le send le plus éloigné (meilleur conditionnement) sert de base,
    # l'autre devient le 3ᵉ export de validation de linéarité
    assert cl["s1"] == -30.0 and cl["s1_source"] == "nom"
    assert cl["w2"].endswith("− 15 dB.aif") and cl["s2"] == -15.0
    # faute de frappe : appariement approché signalé
    tr = [p for p in pairs if p["instrument"] == "Trumpet"][0]
    assert tr["s1"] == -15.0 and tr["notes"]
    assert any("Dry" in u for u in unpaired)


# ---------------------------------------------------------- ligne de commande

def test_cli(tmp_path):
    p0a, p1a, _, _ = synth_pair(str(tmp_path), -6.4, -15, tag="Cla")
    p0b, p1b, _, _ = synth_pair(str(tmp_path), -4.6, -15, seed=11, tag="Flu")
    out_csv = str(tmp_path / "res.csv")
    out_json = str(tmp_path / "res.json")
    code = cli.main([
        "--pair", "Clarinette", p0a, p1a, "-15", "--anchor",
        "--pair", "Flûte", p0b, p1b, "-15",
        "--out", out_csv, "--json", out_json,
    ])
    assert code == 0
    csv_text = open(out_csv, encoding="utf-8-sig").read()
    assert "Clarinette" in csv_text and "Flûte" in csv_text
    assert "send_reco_db" in csv_text
    js = open(out_json, encoding="utf-8").read()
    assert '"ancres"' in js and '"tail"' in js  # JSON détaillé (courbe de queue incluse)
    assert os.path.getsize(out_json) > 100


def test_cli_help():
    assert cli.main(["--help"]) == 0


# ------------------------------------------------- corrections de l'audit

def test_pas_de_decalage_sur_exports_alignes():
    """Signe de la corrélation pris en compte : pas d'alerte sur des exports alignés
    (vents et cordes), alerte sur un décalage réel."""
    if not HAVE_REAL:
        pytest.skip("exports réels absents")
    for w0, w1 in (("Clarinet Wet.aif", "Clarinet − 15 dB.aif"), ("Violins Wet.aif", "Violins − 15 dB.aif"),
                   ("Flute Wet.aif", "Flute − 15 dB.aif")):
        res = analyze_pair(os.path.join(REAL_DIR, w0), os.path.join(REAL_DIR, w1), -15)
        assert res["offset"] == 0
        assert not any("décalage" in w for w in res["warnings"])


def test_canaux_differents_erreur(tmp_path):
    p0, p1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Ch")
    w1, sr, _ = read_audio(p1)
    mono = str(tmp_path / "Ch mono -15 dB.wav")
    sf.write(mono, w1[:, 0], sr, subtype="FLOAT")
    with pytest.raises(AnalysisError, match="canaux"):
        analyze_pair(p0, mono, -15)


def test_appariement_approche_ne_reutilise_pas_un_w0(tmp_path):
    files = [str(tmp_path / n) for n in ("Trumpet Wet.aif", "Trumpet − 15 dB.aif", "Trrumpet − 20 dB.aif")]
    pairs, unpaired = pair_files(files)
    w0s = [p["w0"] for p in pairs]
    assert len(w0s) == len(set(w0s))


def test_quatrieme_export_signale_non_apparie(tmp_path):
    files = [str(tmp_path / n) for n in ("Horn Wet.aif", "Horn − 15 dB.aif", "Horn − 20 dB.aif", "Horn − 30 dB.aif")]
    pairs, unpaired = pair_files(files)
    assert len(pairs) == 1
    assert pairs[0]["s1"] == -30.0 and pairs[0]["s2"] == -20.0
    assert any("15 dB" in u for u in unpaired)
    assert any("ignoré" in n for n in pairs[0]["notes"])


def test_json_sans_nan():
    from suite.sendcal.report import json_safe
    data = json_safe({"a": float("nan"), "b": [float("inf"), 1.5], "c": np.float64(2.0)})
    assert data == {"a": None, "b": [None, 1.5], "c": 2.0}


def test_cible_manuelle_illisible_ne_plante_pas():
    t = build_target([{"name": "A", "rho_used": -20.0}], {"A"}, manual="abc")
    assert t["value"] == -20.0 and t["source"] == "ancres"


# ------------------------------------------------------------- API HTTP

def _client(router_client, tmp_path):
    from suite.sendcal.api import create_router
    return router_client(create_router, tmp_path / "sendcal")


def _upload(client, *paths):
    files = [("files", (os.path.basename(p), open(p, "rb"), "audio/wav")) for p in paths]
    try:
        return client.post("/api/sendcal/upload", files=files)
    finally:
        for _, (_, fh, _) in files:
            fh.close()


def test_api_flux_complet(router_client, tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    a0, a1, _, _ = synth_pair(str(src), -6.0, -15, tag="Cla")
    b0, b1, _, _ = synth_pair(str(src), -2.0, -15, seed=3, tag="Vio")
    c = _client(router_client, tmp_path)
    r = _upload(c, a0, a1, b0, b1)
    assert r.status_code == 200 and len(r.json()["accepted"]) == 4

    st = c.get("/api/sendcal/state").json()
    assert {p["name"] for p in st["pairs"]} == {"Cla", "Vio"}
    assert st["target"]["value"] is None
    assert all(not os.path.isabs(p["w0"]) for p in st["pairs"])  # pas de chemin serveur exposé

    assert c.post("/api/sendcal/anchor", json={"instrument": "Cla", "on": True}).status_code == 200
    st = c.get("/api/sendcal/state").json()
    cla = next(p for p in st["pairs"] if p["name"] == "Cla")
    vio = next(p for p in st["pairs"] if p["name"] == "Vio")
    assert st["target"]["source"] == "ancres"
    assert cla["send_reco"] == pytest.approx(-15.0, abs=0.2)
    assert vio["send_reco"] == pytest.approx(-19.0, abs=0.3)  # r plus grand de 4 dB → send 4 dB plus bas

    # cible manuelle : tous les sends bougent du même nombre de dB
    c.post("/api/sendcal/config", json={"target": st["target"]["value"] - 2})
    st2 = c.get("/api/sendcal/state").json()
    vio2 = next(p for p in st2["pairs"] if p["name"] == "Vio")
    assert vio2["send_reco"] == pytest.approx(vio["send_reco"] - 2, abs=0.01)
    # retour au suivi des ancres
    c.post("/api/sendcal/config", json={"target": None, "base": "k", "alert_threshold": "−2,5"})
    st3 = c.get("/api/sendcal/state").json()
    assert st3["target"]["source"] == "ancres" and st3["base"] == "k" and st3["alert_threshold"] == 2.5

    csv_r = c.get("/api/sendcal/export.csv")
    assert csv_r.status_code == 200 and "attachment" in csv_r.headers["content-disposition"]
    assert "Cla" in csv_r.content.decode("utf-8-sig")
    js = c.get("/api/sendcal/export.json").json()
    assert js["ancres"] == ["Cla"]

    assert c.post("/api/sendcal/clear").json()["removed"] == 4
    assert c.get("/api/sendcal/state").json()["pairs"] == []
    # la configuration (ancres) survit au vidage
    assert c.get("/api/sendcal/state").json()["anchors_absent"] == ["Cla"]


def test_api_s1_nul_refuse_et_correction(router_client, tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    a0, a1, _, _ = synth_pair(str(src), -6.0, -15, tag="Cla")
    c = _client(router_client, tmp_path)
    _upload(c, a0, a1)
    assert c.post("/api/sendcal/s1", json={"instrument": "Cla", "s1": "0"}).status_code == 422
    assert c.post("/api/sendcal/s1", json={"instrument": "Cla", "s1": "−20"}).status_code == 200
    p = c.get("/api/sendcal/state").json()["pairs"][0]
    assert p["s1"] == -20.0 and p["s1_source"] == "manuel"
    c.post("/api/sendcal/s1", json={"instrument": "Cla", "s1": None})
    p = c.get("/api/sendcal/state").json()["pairs"][0]
    assert p["s1"] == -15.0 and p["s1_source"] == "nom"


def test_api_rejette_formats_et_noms_dangereux(router_client, tmp_path):
    c = _client(router_client, tmp_path)
    r = c.post("/api/sendcal/upload", files=[("files", ("../../evil.aif", b"FORM0000", "audio/aiff")),
                                              ("files", ("notes.txt", b"x", "text/plain"))])
    assert r.status_code == 200
    assert r.json()["accepted"] == ["evil.aif"] and r.json()["rejected"] == ["notes.txt"]
    assert (tmp_path / "sendcal" / "uploads" / "evil.aif").exists()


def test_api_exports_reels_bout_en_bout(router_client, tmp_path):
    if not HAVE_REAL:
        pytest.skip("exports réels absents")
    c = _client(router_client, tmp_path)
    paths = sorted(os.path.join(REAL_DIR, f) for f in os.listdir(REAL_DIR) if f.endswith(".aif"))
    assert _upload(c, *paths).status_code == 200
    for name in ("Clarinet", "Flute", "Guitar", "Trumpet"):
        c.post("/api/sendcal/anchor", json={"instrument": name, "on": True})
    st = c.get("/api/sendcal/state").json()
    by = {p["name"]: p for p in st["pairs"]}
    assert set(by) == {"Clarinet", "Flute", "Guitar", "Pump Organ", "Trumpet", "Violins"}
    assert st["unpaired"] == [] and st["errors"] == []
    assert st["target"]["value"] == pytest.approx(-20.2, abs=0.1)
    assert by["Pump Organ"]["alerte"] and by["Violins"]["alerte"]
    assert not by["Clarinet"]["alerte"]


def test_api_valeurs_non_finies_refusees(router_client, tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    a0, a1, _, _ = synth_pair(str(src), -6.0, -15, tag="Cla")
    c = _client(router_client, tmp_path)
    _upload(c, a0, a1)
    for bad in ("nan", "inf", "-inf"):
        assert c.post("/api/sendcal/s1", json={"instrument": "Cla", "s1": bad}).status_code == 422
        assert c.post("/api/sendcal/config", json={"target": bad}).status_code == 422
        assert c.post("/api/sendcal/config", json={"alert_threshold": bad}).status_code == 422


def test_niveaux_decimaux_et_doublons():
    assert parse_send("Alto +1.25 dB") == 1.25
    pairs, unused = pair_files(["Alto Wet.wav", "Alto -15.5 dB.wav", "Alto −15,5 dB.wav", "Alto -7 dB.wav"])
    assert len(pairs) == 1 and len(unused) == 1
    assert (pairs[0]["s1"], pairs[0]["s2"]) == (-15.5, -7.0)
    assert "déjà utilisé" in pairs[0]["notes"][0]


def test_niveau_malforme_et_config_atomique(router_client, tmp_path):
    (tmp_path / "sendcal_config.json").write_text(
        '{"target_manual": NaN, "anchors": 42, "alert_threshold":"inf","base": []}', encoding="utf-8"
    )
    c = _client(router_client, tmp_path)
    assert c.get("/api/sendcal/state").json()["target_manual"] is None
    assert c.post("/api/sendcal/config", json={"target": -12, "base": "inconnue"}).status_code == 422
    assert c.get("/api/sendcal/state").json()["target_manual"] is None
    assert c.post("/api/sendcal/s1", json={"instrument": "Cor", "s1": 1e20}).status_code == 422


def test_reprise_et_remplacement(router_client, tmp_path):
    a0, a1, _, _ = synth_pair(str(tmp_path), -6, -15, tag="Cor", dur=1)
    c = _client(router_client, tmp_path)
    assert _upload(c, a0, a1).status_code == 200
    assert _upload(c, a1).status_code == 409
    assert c.post("/api/sendcal/s1", json={"instrument": "Cor", "s1": "-20"}).status_code == 200
    resumed = _client(router_client, tmp_path)
    assert resumed.get("/api/sendcal/state").json()["pairs"][0]["s1"] == -20
    with open(a0, "rb") as fh:
        response = resumed.post("/api/sendcal/upload?replace=true", files={"files": (os.path.basename(a1), fh)})
    assert response.status_code == 200
    assert "identiques" in resumed.get("/api/sendcal/state").json()["errors"][0]["error"]
    assert resumed.post("/api/sendcal/clear").status_code == 200
    assert not (tmp_path / "sendcal" / "overrides.json").exists()


@pytest.mark.parametrize("shift", [-317, 501])
def test_mesure_aux_jonctions(tmp_path, shift):
    from scipy.signal import lfilter
    from suite.sendcal.core import _k_filters

    sr = 48000
    rng = np.random.default_rng(42)
    x = rng.normal(0.1, 0.1, (265339, 2)).astype(np.float32).astype(np.float64)
    y = np.roll(x, shift, axis=0)
    p0 = _write(tmp_path / "Cordes Wet.wav", x, sr)
    p1 = _write(tmp_path / "Cordes -15 dB.wav", y, sr)
    result = analyze_pair(p0, p1, -15)
    assert result["offset"] == shift
    r = (x - y) / (1 - 10 ** (-15 / 20))
    a = x - r
    for b, den in _k_filters(sr):
        r, a = lfilter(b, den, r, axis=0), lfilter(b, den, a, axis=0)
    assert result["r_k"] == pytest.approx(10 * np.log10(np.sum(r**2) / np.sum(a**2)), abs=0.00051)
    assert result["tail_level_db"] == round(10 * math.log10(np.sum(x[-24000:] ** 2) / 24000 + 1e-12), 1)


def test_audio_invalide(tmp_path):
    src = _write(tmp_path / "A Wet.wav", np.array([0.1, np.nan, 0.3]))
    with pytest.raises(AnalysisError, match="invalides"):
        analyze_pair(src, src, -15)
    with pytest.raises(AnalysisError, match="invalide"):
        analyze_pair(src, src, -1e20)


@pytest.mark.parametrize("args", [
    ["--pair"], ["--anchor"], ["--linearity", "Cor"], ["--base"], ["--base", "autre"],
    ["--target"], ["--target", "NaN"], ["--alert-threshold"], ["--alert-threshold", "x"],
    ["--json"], ["--out"], ["--inconnu"],
])
def test_cli_arguments_invalides(args):
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2


def test_cli_controle(tmp_path, capsys):
    p0, p1, p2, _ = synth_pair(str(tmp_path), -6, -15, tag="Cor", dur=1, w2_k=1.0)
    args = ["--pair", "Cor", p0, p1, "-15", "--base", "k", "--target", "−20,5", "--alert-threshold", "4"]
    assert cli.main(args + ["--linearity", "Cor", p2, "-30"]) == 0
    assert "linéarité OK" in capsys.readouterr().out
    assert cli.main(args + ["--linearity", "Cor", "absent.wav", "-30"]) == 0
    assert "ignoré" in capsys.readouterr().out
    assert cli.main(["--pair", "Alto", "introuvable.wav", p1, "-15"]) == 1
    assert cli.main(args + ["--help"]) == 0
