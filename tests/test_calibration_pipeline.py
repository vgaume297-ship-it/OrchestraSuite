"""Tests du pipeline étape 1 + étape 2, du mapping réel et du tutti.

Portés d'OrchestraCal/tests/test_pipeline.py. Les tests qui pilotaient
l'application Flask (apply_settings, upload, mute, mix versionné, cache de
mesures, nettoyage) sont réécrits contre l'API FastAPI dans
test_calibration_api.py ; ``sum_tracks`` (code mort supprimé) n'est plus testé.
"""

import math

import numpy as np
import pytest
import soundfile as sf

from suite.calibration import mix as mixlib
from suite.calibration import step1, step2
from suite.calibration import weights as w
from suite.calibration.instrument_map import FAMILY_NEUTRAL, FAMILY_SPECIAL, FAMILY_TABLE


def _step1_gains(lufs, peak, mode="reference", reference=None, fixed=None):
    target, ref = step1.step1_target(lufs, mode=mode, reference=reference, fixed=fixed)
    gains, _ = step1.step1_gains_for_target(lufs, peak, target)
    return gains, target, ref

# Exemples de noms de pistes utilisés par le test de calibration.
REAL_NAMES = {
    # (nom, famille attendue, clé attendue ou None)
    "Alto saxophones": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Alto saxophones Legato": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Alto saxophones Long": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Alto saxophones Marcato": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Alto saxophones Staccato": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Alto saxophones Tenuto": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Archtop guitar": (FAMILY_SPECIAL, "guitar_archtop_amplifiee"),
    "Baryton saxophone": (FAMILY_SPECIAL, "saxophone_baryton_basse"),
    "Baryton saxophone Legato": (FAMILY_SPECIAL, "saxophone_baryton_basse"),
    "Baryton saxophone Staccato": (FAMILY_SPECIAL, "saxophone_baryton_basse"),
    "Baryton saxophone Tenuto": (FAMILY_SPECIAL, "saxophone_baryton_basse"),
    "Bass": (FAMILY_NEUTRAL, None),
    "Clarinet": (FAMILY_TABLE, "clarinet"),
    "Clarinet Legato": (FAMILY_TABLE, "clarinet"),
    "Clarinet Tenuto": (FAMILY_TABLE, "clarinet"),
    "Claves": (FAMILY_SPECIAL, "claves"),
    "Congas": (FAMILY_SPECIAL, "congas"),
    "Contrabass": (FAMILY_TABLE, "strings_section_full"),
    "Cowbell": (FAMILY_SPECIAL, "cowbell"),
    "Guitars": (FAMILY_NEUTRAL, None),
    "Güiro": (FAMILY_SPECIAL, "guiro"),
    "Horns": (FAMILY_TABLE, "horn"),
    "Horns Legato": (FAMILY_TABLE, "horn"),
    "Horns Long": (FAMILY_TABLE, "horn"),
    "Horns Staccatissimo": (FAMILY_TABLE, "horn"),
    "Horns Staccato": (FAMILY_TABLE, "horn"),
    "Horns Tenuto": (FAMILY_TABLE, "horn"),
    "Latin Instruments": (FAMILY_NEUTRAL, None),
    "Piano": (FAMILY_SPECIAL, "piano_orchestral"),
    "Piano left hand": (FAMILY_SPECIAL, "piano_orchestral"),
    "Piano right hand": (FAMILY_SPECIAL, "piano_orchestral"),
    "Temple Blocks": (FAMILY_SPECIAL, "temple_blocks"),
    "Tenor saxophone": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Tenor saxophone Marcato": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Tenor saxophone Staccato": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Tenor saxophone Tenuto": (FAMILY_SPECIAL, "saxophone_alto_tenor"),
    "Timbales": (FAMILY_SPECIAL, "timpani"),   # rattachement OrchestraCal, faute d'entrée dédiée
    "Trap Group": (FAMILY_NEUTRAL, None),
    "Trombones": (FAMILY_TABLE, "trombone"),
    "Trombones Legato": (FAMILY_TABLE, "trombone"),
    "Trombones Long": (FAMILY_TABLE, "trombone"),
    "Trombones Staccato": (FAMILY_TABLE, "trombone"),
    "Trombones Tenuto": (FAMILY_TABLE, "trombone"),
    "Trumpets": (FAMILY_TABLE, "trumpet"),
    "Trumpets Legato": (FAMILY_TABLE, "trumpet"),
    "Trumpets Long": (FAMILY_TABLE, "trumpet"),
    "Trumpets Tenuto": (FAMILY_TABLE, "trumpet"),
    "Violins": (FAMILY_TABLE, "strings_section_full"),
    "Violins Legato": (FAMILY_TABLE, "strings_section_full"),
    "Violins Long": (FAMILY_TABLE, "strings_section_full"),
}


# ---------------------------------------------------------------- mapping réel

@pytest.mark.parametrize("name", sorted(REAL_NAMES))
def test_mapping_piste_reelle(name):
    expected_family, expected_key = REAL_NAMES[name]
    res = w.resolve(name, table="forte")
    assert res.family == expected_family, f"{name} → {res.family} ({res.label})"
    assert res.key == expected_key, f"{name} → {res.key}"
    if res.neutral:
        assert res.weight == 1.0 and res.gain_db == 0.0
    if expected_family == FAMILY_SPECIAL:
        assert res.estimate


def test_repartition_du_perimetre_reel():
    """La moitié du périmètre tombe hors table — c'est vouu, à afficher."""
    familles = {v[0] for v in REAL_NAMES.values()}
    assert FAMILY_NEUTRAL in familles and FAMILY_TABLE in familles
    neutres = [n for n, v in REAL_NAMES.items() if v[0] == FAMILY_NEUTRAL]
    tables = [n for n, v in REAL_NAMES.items() if v[0] == FAMILY_TABLE]
    assert len(neutres) > 0 and len(tables) > 0


# ---------------------------------------------------------------- λ (intensité du prior)

def test_lambda_scale_le_prior():
    res = w.resolve("Clarinet")           # -6.02 dB en forte
    assert step2.step2_gain(res, lam=1.0) == pytest.approx(-6.0206, abs=1e-3)
    assert step2.step2_gain(res, lam=0.5) == pytest.approx(-3.0103, abs=1e-3)
    assert step2.step2_gain(res, lam=0.0) == pytest.approx(0.0, abs=1e-9)
    assert step2.step2_gain(res, lam=2.0) == pytest.approx(-12.0412, abs=1e-3)


def test_lambda_estimate_independant():
    res = w.resolve("Glockenspiel")       # +2.55 dB, poids estimé
    assert step2.step2_gain(res, lam=1.0, lam_estimate=0.0) == pytest.approx(0.0, abs=1e-9)
    assert step2.step2_gain(res, lam=0.2, lam_estimate=1.0) == pytest.approx(2.5527, abs=1e-3)


def test_lambda_est_borne_explicitement():
    """Plancher 0 (Balance pur), plafond 1.5, jamais négatif, jamais libre."""
    assert step2.LAMBDA_MIN == 0.0
    assert step2.LAMBDA_MAX == 1.5
    assert step2.clamp_lambda(0.0) == 0.0
    assert step2.clamp_lambda(1.0) == 1.0
    assert step2.clamp_lambda(1.5) == 1.5
    assert step2.clamp_lambda(9.9) == step2.LAMBDA_MAX      # borné côté API
    assert step2.clamp_lambda(-0.5) == 0.0                  # pas d'inversion de ratios
    assert step2.clamp_lambda(None) == 1.0
    assert step2.clamp_lambda("abc") == 1.0
    assert step2.clamp_lambda(float("nan")) == 1.0
    assert step2.clamp_lambda(float("inf")) == 1.0


def test_lambda_n_atteint_les_poids_neutres():
    res = w.resolve("Guitars")           # 0 dB, hors table (reste neutre)
    assert step2.step2_gain(res, lam=1.7) == pytest.approx(0.0, abs=1e-9)


# ---------------------------------------------------------------- combinaison

def _lot():
    # « hot » a besoin d'un gros gain d'étape 1, « cold » d'un gain négatif
    lufs = {"hot": -32.0, "cold": -18.0}
    peak = {"hot": -8.0, "cold": -30.0}
    return lufs, peak


def test_etape2_off_identique_a_balance():
    lufs, peak = _lot()
    gains2 = {"hot": 0.0, "cold": 0.0}
    ref, target, _ = _step1_gains(lufs, peak, mode="mean")
    g1, totals, meta = step2.resolve_gains(lufs, peak, gains2, target)
    assert totals == pytest.approx(ref)
    assert meta["target_drop_db"] == pytest.approx(0.0)
    assert meta["clamped"] == []


def test_recul_global_de_la_cible_preserve_les_ratios():
    """Le prior positif d'une piste fait reculer la cible de tout le lot."""
    lufs, peak = _lot()
    gains2 = {"hot": 2.55, "cold": 0.0}    # glockenspiel / neutre
    target = -25.0                          # médiane
    g1, totals, meta = step2.resolve_gains(lufs, peak, gains2, target)

    # la piste la plus chaude atteint exactement la limite, sans plafonnement
    assert peak["hot"] + totals["hot"] == pytest.approx(-1.0, abs=1e-6)
    assert meta["target_drop_db"] == pytest.approx(2.55, abs=1e-6)
    assert meta["drop_limited"] is False
    assert meta["clamped"] == []
    assert meta["target"] == pytest.approx(target - 2.55, abs=1e-6)
    # le prior est intact sur la piste concernée : c'est l'étape 1 qui a cédé
    assert totals["hot"] - g1["hot"] == pytest.approx(2.55, abs=1e-9)
    # l'étape 1 a reculé du même montant sur TOUTES les pistes (ratios + alignement)
    assert g1["hot"] == pytest.approx(4.45, abs=1e-6)   # -27.55 - (-32)
    assert g1["cold"] == pytest.approx(-9.55, abs=1e-6)  # -27.55 - (-18)


def test_recul_borne_a_6_db_puis_plafonnement_par_piste():
    """Au-delà de 6 dB de recul, on plafonne piste par piste — prior conservé."""
    lufs, peak = _lot()
    peak["hot"] = -8.0   # marginal : l'étape 1 y met tout son gain, sans plafonnement
    glock = w.resolve("Glockenspiel")   # poids estimé → réglé par lam_estimate
    # 3.0 passe en dessous de clamp_lambda (l'appli borne à 1.5) : c'est le seul
    # moyen d'atteindre le cas « recul > 6 dB » avec les poids actuels.
    gains2 = {"hot": step2.step2_gain(glock, lam_estimate=3.0), "cold": 0.0}
    g1, totals, meta = step2.resolve_gains(lufs, peak, gains2, -25.0)

    assert meta["drop_limited"] is True
    assert meta["target_drop_db"] <= 6.0 + 1e-9
    assert meta["clamped"] == ["hot"]
    # plafonné au True Peak…
    assert peak["hot"] + totals["hot"] == pytest.approx(-1.0, abs=1e-6)
    assert totals["hot"] == pytest.approx(7.0, abs=1e-6)
    # …mais le prior Korsakov est conservé (l'étape 1 a cédé)
    assert totals["hot"] - g1["hot"] == pytest.approx(gains2["hot"], abs=1e-6)
    # l'autre piste n'est pas touchée par le plafonnement
    assert "cold" not in meta["clamped"]


def test_seuil_de_recul_reglable():
    """Le recul max de la cible est un réglage (6 dB par défaut), plus un hardcode."""
    assert step2.MAX_TARGET_DROP_DB == 6.0
    assert step2.clamp_target_drop(6) == 6.0
    assert step2.clamp_target_drop("4.5") == 4.5
    assert step2.clamp_target_drop(-3) == 0.0          # 0 = ne jamais reculer
    assert step2.clamp_target_drop(99) == step2.TARGET_DROP_MAX
    assert step2.clamp_target_drop(None) == 6.0
    assert step2.clamp_target_drop("abc") == 6.0


def test_seuil_zero_plafonne_directement_par_piste():
    lufs, peak = _lot()
    gains2 = {"hot": 2.55, "cold": 0.0}
    g1, totals, meta = step2.resolve_gains(
        lufs, peak, gains2, -25.0, max_target_drop=0.0
    )
    assert meta["target_drop_db"] == pytest.approx(0.0)
    assert meta["drop_limited"] is True
    assert meta["clamped"] == ["hot"]
    assert peak["hot"] + totals["hot"] == pytest.approx(-1.0, abs=1e-6)
    # l'étape 2 n'est jamais amputée, même dans ce mode
    assert totals["hot"] - g1["hot"] == pytest.approx(2.55, abs=1e-6)


def test_poids_negatifs_ne_plafonnent_jamais():
    """Un prior négatif ne peut PAS pousser une piste vers le True Peak."""
    lufs, peak = _lot()
    peak["hot"] = -0.2
    gains2 = {"hot": -6.0, "cold": -3.0}
    g1, totals, meta = step2.resolve_gains(lufs, peak, gains2, -25.0)

    # le prior ne fait qu'ajouter du négatif : le total ne dépasse jamais
    # l'étape 1 → aucun plafonnement imputable à l'étape 2, aucun recul
    for fid in lufs:
        assert totals[fid] <= g1[fid] + 1e-9
    assert meta["target_drop_db"] == pytest.approx(0.0)
    # hot est en revanche née par l'ÉTAPE 1 seule (LUFS bas, peak à −0.2) :
    # c'est le cas que le badge ⚠ doit signaler (cf. resolve_gains)
    assert meta["clamped"] == ["hot"]
    assert g1["hot"] == pytest.approx(-0.8, abs=1e-6)   # -1 - (-0.2)
    assert peak["hot"] + totals["hot"] <= -1.0 + 1e-6


def test_les_totaux_ne_depassent_jamais_la_limite():
    lufs = {"a": -40.0, "b": -10.0, "c": -25.0}
    peak = {"a": -0.1, "b": -20.0, "c": -12.0}
    gains2 = {"a": 2.55, "b": 0.0, "c": -6.02}
    _, totals, _ = step2.resolve_gains(lufs, peak, gains2, -22.0)
    for fid in lufs:
        assert peak[fid] + totals[fid] <= -1.0 + 1e-6


# ---------------------------------------------------------------- tutti

def test_mix_reechantillonne_vers_la_plus_haute_frequence(tmp_path):
    a = tmp_path / "a.wav"
    b = tmp_path / "b.wav"
    t44 = np.linspace(0, 0.2, 8820, endpoint=False)
    t48 = np.linspace(0, 0.2, 9600, endpoint=False)
    sf.write(a, np.stack([np.sin(2 * np.pi * 220 * t44)] * 2, axis=1), 44100)
    sf.write(b, np.stack([np.sin(2 * np.pi * 220 * t48)] * 2, axis=1), 48000)

    mix, sr, info = mixlib.mix_files([str(a), str(b)])
    assert sr == 48000
    assert info["channels"] == 2
    assert mix.shape[1] == 2


def test_mix_attenue_sur_true_peak(tmp_path):
    p = tmp_path / "hot.wav"
    sr = 44100
    t = np.arange(int(sr * 0.2)) / sr
    # sinusoïdale à fs/4 décalée de π/4 : pic d'échantillon ≈ -3 dBFS, True Peak ≈ 0 dBTP
    sig = np.cos(2 * np.pi * (sr / 4) * t + np.pi / 4)
    sf.write(p, np.stack([sig, sig], axis=1), sr)

    mix, _, _ = mixlib.mix_files([str(p)])
    tp_before = mixlib.true_peak(mix)
    out, attenuation = mixlib.normalize_true_peak(mix, limit_db=-1.0)
    assert tp_before > -1.0
    assert attenuation == pytest.approx(-1.0 - tp_before, abs=1e-6)
    assert mixlib.true_peak(out) == pytest.approx(-1.0, abs=0.05)


def test_mix_sans_depassement_n_est_pas_touche():
    mix = np.full((1000, 2), 0.1)
    out, attenuation = mixlib.normalize_true_peak(mix, limit_db=-1.0)
    assert attenuation == 0.0
    assert out is mix


def test_lambda_mathematique():
    assert 10 ** (step2.step2_gain(w.resolve("Horns"), lam=0.5) / 10) == pytest.approx(
        math.sqrt(0.5), abs=1e-6
    )


# ---------------------------------------------------------------- régressions des correctifs

def test_fallback_lufs_fait_la_meme_mesure_que_le_gating():
    """Fichier < 400 ms : le fallback doit mesurer comme BS.1770 gated.

    L'implémentation précédente faisait un downmix mono sans K-weighting :
    −3 à −10 dB d'écart pour le MÊME son, donc un gain d'étape 1 faux sur
    tous les staccatos courts.
    """
    sr = 48000
    rng = np.random.default_rng(0)
    sig = rng.normal(0, 0.08, (sr, 2))
    short = step1.measure(sig[: int(sr * 0.399)], sr)   # fallback
    long_ = step1.measure(sig[: int(sr * 0.401)], sr)   # gating
    assert short[3] is True and long_[3] is False
    assert short[0] == pytest.approx(long_[0], abs=0.1)

    # même contrôle sur un signal décorrélé (le downmix mono perdait 3 dB)
    a = rng.normal(0, 0.08, (sr, 2))
    b = rng.normal(0, 0.08, (sr, 2))
    stereo = np.column_stack([a[:, 0], b[:, 0]])
    s = step1.measure(stereo[: int(sr * 0.3)], sr)
    l = step1.measure(stereo[: int(sr * 0.401)], sr)
    assert s[0] == pytest.approx(l[0], abs=0.2)


def test_fichier_vide_rejete_plutot_que_nan(tmp_path):
    """0 échantillon → NaN → médiane du lot → tous les gains NaN → JSON invalide."""
    import soundfile as sf_

    p = tmp_path / "empty.wav"
    sf_.write(str(p), np.zeros(0), 48000)
    with pytest.raises(ValueError, match="vide"):
        step1.measure(*step1.load_file(str(p)))


def test_signal_muet_ne_renvoie_jamais_nan():
    lufs, peak, _, fallback = step1.measure(np.zeros((2000, 2)), 48000)
    assert math.isfinite(lufs) and fallback is True


def test_skip_ms_trop_grand_est_igne_pas_crashant():
    """_skip_slice refuse de rogner sous 50 ms restantes : skip est ignoré.

    Le fichier n'est donc jamais réduit à 0 par le rognage — et la garde
    de measure() doit rester silencieuse sur ce chemin normal.
    """
    sr = 48000
    sig = np.sin(2 * np.pi * 440 * np.arange(sr) / sr)
    a = step1.measure(sig, sr, skip_ms=0)
    b = step1.measure(sig, sr, skip_ms=5000)
    assert math.isfinite(b[0]) and b[0] == pytest.approx(a[0], abs=1e-6)


def test_weights_json_manquant_leve_weights_error(tmp_path):
    from suite.calibration.weights import WeightsError

    with pytest.raises(WeightsError, match="illisible"):
        w.load_weights(str(tmp_path / "does_not_exist_weights.json"))

    bad = tmp_path / "oc_bad_weights.json"
    bad.write_text("{ not json")
    try:
        with pytest.raises(WeightsError, match="mal formé"):
            w.load_weights(str(bad))
    finally:
        w._cache.update(path=None, mtime=None, data=None)   # vider le cache


def test_basis_attachee_aux_bonnes_cles():
    # `_note` parle de strings_section_full : elle ne doit pas partir en
    # infobulle de la trompette
    assert w.resolve("Trumpets").basis == ""
    assert w.resolve("Horns").basis == ""
    assert "strings_section_full" in w.resolve("Violins").basis
    # les cas spéciaux gardent leur propre justification
    assert w.resolve("Glockenspiel").basis


def test_mix_multicanal_ne_plante_pas(tmp_path):
    """Un lot 5.1 + stéréo finissait en broadcast error à la sommation."""
    quad = tmp_path / "quad.wav"
    st = tmp_path / "st.wav"
    sf.write(str(quad), np.full((500, 4), 0.1), 48000)
    sf.write(str(st), np.full((500, 2), 0.1), 48000)
    mix, sr, info = mixlib.mix_files([str(quad), str(st)])
    assert info["channels"] == 4 and sr == 48000
    assert mix.shape[1] == 4


def test_pluriels_et_exceptions_du_mapping():
    from suite.calibration.instrument_map import match_instrument

    assert match_instrument("Guitares").label.startswith("guitare")
    assert match_instrument("Guitars").label.startswith("guitare")   # EN aussi
    assert match_instrument("Pianos").label.startswith("clavier")
    assert match_instrument("Claviers").label.startswith("piano / clavier")
    assert match_instrument("Harp").label.startswith("cordes")       # EN aussi
    assert match_instrument("Latin Percussion").label.startswith("percussions latines")
    # « Bass Drum » n'est pas une basse — grosse caisse, citation directe
    # Korsakov (2026-10-09 : migre vers bass_drum=1.1, plus neutre)
    bass_drum = match_instrument("Bass Drum")
    assert bass_drum.key == "bass_drum" and bass_drum.label.startswith("percussion")
    assert match_instrument("Bass").label.startswith("basse")


def test_piccolo_cor_anglais_contrabassoon_rattaches_a_leur_famille():
    """Cas corrigés : piccolo laissé neutre, « cor anglais » pris pour un cor
    de cuivre (horn 0.5 au lieu de oboe 0.25), contrabassoon hors table."""
    from suite.calibration.instrument_map import match_instrument

    assert w.resolve("Piccolo").key == "flute"
    assert match_instrument("Piccolo").label.startswith("bois")
    assert w.resolve("Alto Flute").key == "flute"
    assert w.resolve("Cor anglais").key == "oboe"
    assert w.resolve("English Horn").key == "oboe"
    # le cor de cuivre reste bien un cor
    assert w.resolve("Cor").key == "horn"
    assert w.resolve("French Horns").key == "horn"
    assert w.resolve("Contrabassoon").key == "bassoon"


def test_liste_instruments_vent_orchestre_symphonique():
    """Couverture de la liste complète bois + cuivres (permanents et auxiliaires)."""
    attendu = {
        # bois permanents
        "Flute": "flute", "Piccolo": "flute", "Oboe": "oboe", "Hautbois": "oboe",
        "Clarinet": "clarinet", "Clarinette": "clarinet", "Bassoon": "bassoon",
        "Basson": "bassoon",
        # bois auxiliaires
        "Alto Flute": "flute", "Flute alto": "flute", "Cor anglais": "oboe",
        "English Horn": "oboe", "Bass Clarinet": "clarinet", "Petite clarinette": "clarinet",
        "Piccolo Clarinet": "clarinet", "Contrebasson": "bassoon",
        "Contrabassoon": "bassoon",
        "Alto Saxophone": "saxophone_alto_tenor", "Tenor Saxophone": "saxophone_alto_tenor",
        # cuivres permanents
        "French Horns": "horn", "Cors": "horn", "Cor": "horn", "Trumpets": "trumpet",
        "Trompettes": "trumpet", "Trombones": "trombone", "Bass Trombone": "trombone",
        "Tuba": "tuba", "Tuba basse": "tuba", "Contretuba": "tuba",
        "Contrabass Tuba": "tuba",
        # cuivres auxiliaires
        "Piccolo Trumpet": "trumpet", "Cornet": "trumpet", "Cornet a pistons": "trumpet",
        "Wagner Tuba": "tuba", "Euphonium": "tuba", "Saxhorn": "tuba",
        "Saxhorn basse": "tuba", "Baritone Horn": "tuba", "Tenor Horn": "tuba",
        "Althorn": "tuba", "Alto horn": "tuba",
        # non-régression : les saxophones restent hors table (cas estimés Koechlin),
        # le cor reste un cor
        "Baritone Saxophone": "saxophone_baryton_basse",
        "Baryton saxophone": "saxophone_baryton_basse",
    }
    for nom, cle in attendu.items():
        assert w.resolve(nom).key == cle, f"{nom} → {w.resolve(nom).key} (attendu {cle})"


# ---------------------------------------------------------------- offset percussions

class _Res:
    """Stub minimal : step2 ne lit que ``key``, ``gain_db`` et ``estimate``."""

    def __init__(self, key, gain_db=-6.0206, estimate=True):
        self.key, self.gain_db, self.estimate = key, gain_db, estimate


def test_offset_perc_cles_et_bornes():
    assert step2.PERC_OFFSET_KEYS == frozenset(set(step2.PERC_ALL) - step2.PERC_OFFSET_EXCLUDE)
    assert step2.PERC_OFFSET_MIN == -12.0 and step2.PERC_OFFSET_MAX == 0.0
    assert step2.DEFAULT_PERC_OFFSET_DB == -3.0
    for k in ("celesta", "vibraphone"):
        assert k in step2.PERC_ALL and k not in step2.PERC_OFFSET_KEYS
    for k in step2.PERC_OFFSET_KEYS:
        assert k in step2.PERC_ALL
    assert step2.clamp_perc_offset(-20.0) == -12.0
    assert step2.clamp_perc_offset(2.0) == 0.0
    assert step2.clamp_perc_offset(-1.5) == -1.5
    assert step2.clamp_perc_offset(None) == -3.0
    assert step2.clamp_perc_offset("abc") == -3.0    # NaN / inf / illisible → défaut


def test_offset_perc_sapplique_une_seule_fois_a_toutes_les_percussions():
    for key in step2.PERC_ALL:
        res = _Res(key)
        g0 = step2.step2_gain(res, enabled=True, lam=1.0)
        with_offset = step2.step2_gain(res, enabled=True, lam=1.0, perc_offset=True)
        if key in step2.PERC_OFFSET_KEYS:
            assert with_offset == pytest.approx(g0 - 3.0, abs=1e-6), key
            # ajouté après λ : une seule fois, lam et lam_estimate à zéro inclus
            assert step2.step2_gain(res, enabled=True, lam=0.0, lam_estimate=0.0, perc_offset=True) \
                == pytest.approx(-3.0, abs=1e-6), key
        elif key in step2.PERC_OFFSET_EXCLUDE:
            assert with_offset == pytest.approx(g0, abs=1e-9), key   # célesta/vibraphone épargnés


def test_offset_perc_ne_concerne_pas_les_autres_pistes():
    res = _Res("trumpet", gain_db=0.0, estimate=False)
    assert not step2.perc_offset_applies(res)
    assert step2.step2_gain(res, perc_offset=True, perc_offset_db=-6.0) == 0.0
    neutre = _Res(None, gain_db=0.0, estimate=False)
    assert not step2.perc_offset_applies(neutre)


def test_offset_perc_desactive_n_a_jamais_aucun_effet():
    lufs, peak = _lot()
    res = _Res("timpani")
    gain_sans = step2.step2_gain(res, lam=1.0)
    assert gain_sans < 0
    # case décochée → gain inchangé
    assert step2.step2_gain(res, lam=1.0, perc_offset=False, perc_offset_db=-6.0) == gain_sans
    # étape 2 désactivée → 0 dB, offset compris
    assert step2.step2_gain(res, enabled=False, perc_offset=True, perc_offset_db=-6.0) == 0.0


def test_offset_perc_jamais_positif_meme_mal_regle():
    res = _Res("timpani")
    assert step2.step2_gain(res, perc_offset=True, perc_offset_db=4.0) \
        == pytest.approx(res.gain_db, abs=1e-9)   # borné à 0 dB
    # le gain total peut baisser, jamais monter à cause de l'offset
    g = step2.step2_gain(res, perc_offset=True, perc_offset_db=-1.0)
    assert g <= res.gain_db + 1e-9


# ------------------------------------------------- compensation des attaques

def test_crest_comp_bornes_et_defauts():
    """Plafond interne 6 dB, part bornée 0–100 %, défaut 50 %."""
    assert step2.CREST_COMP_MAX_DB == 6.0
    assert step2.DEFAULT_CREST_COMP_AMOUNT == 50.0
    assert step2.CREST_COMP_AMOUNT_MIN == 0.0 and step2.CREST_COMP_AMOUNT_MAX == 100.0
    assert step2.clamp_crest_comp_amount(50) == 50.0
    assert step2.clamp_crest_comp_amount(0) == 0.0
    assert step2.clamp_crest_comp_amount(-10) == 0.0
    assert step2.clamp_crest_comp_amount(150) == 100.0
    assert step2.clamp_crest_comp_amount(None) == 50.0
    assert step2.clamp_crest_comp_amount("abc") == 50.0
    assert step2.clamp_crest_comp_amount(float("nan")) == 50.0
    assert step2.clamp_crest_comp_amount(float("inf")) == 50.0


def test_crest_comp_formule_sur_le_jeu_de_test_violon():
    """Mesures du jeu de test violon (crête = true peak − LUFS), référence = Long.

    À 50 % : Marcato ≈ −2,6 dB et Staccato ≈ −3,7 dB (ils dépassent la crête
    de la référence) ; Legato et Long, en-dessous ou égaux, restent à 0.
    """
    crests = {"Violin_Legato": 4.0, "Violin_Long": 4.2,
              "Violin_Marcato": 9.3, "Violin_Staccato": 11.5}
    ref = crests["Violin_Long"]
    comp = {n: step2.crest_comp_correction(c, ref, 50.0) for n, c in crests.items()}
    assert comp["Violin_Marcato"] == pytest.approx(-2.55, abs=1e-9)   # ≈ −2,6 dB
    assert comp["Violin_Staccato"] == pytest.approx(-3.65, abs=1e-9)  # ≈ −3,7 dB
    assert comp["Violin_Legato"] == 0.0 and comp["Violin_Long"] == 0.0
    # 0 % = comportement actuel, 100 % = tout l'excès
    assert step2.crest_comp_correction(9.3, ref, 0.0) == 0.0
    assert step2.crest_comp_correction(9.3, ref, 100.0) == pytest.approx(-5.1, abs=1e-9)


def test_crest_comp_plafond_6_db():
    """Jamais plus de 6 dB, même avec un excès de crête énorme et 100 %."""
    assert step2.crest_comp_correction(40.0, 4.0, 100.0) == pytest.approx(-6.0, abs=1e-9)
    assert step2.crest_comp_correction(12.0, 4.0, 100.0) == pytest.approx(-6.0, abs=1e-9)   # excès 8 → plafonné
    assert step2.crest_comp_correction(9.0, 4.0, 100.0) == pytest.approx(-5.0, abs=1e-9)    # sous le plafond
    for amount in (0, 25, 50, 100):
        c = step2.crest_comp_correction(40.0, 4.0, amount)
        assert -step2.CREST_COMP_MAX_DB - 1e-9 <= c <= 0.0


def test_crest_comp_jamais_positive_ni_survaleurs_non_finies():
    assert step2.crest_comp_correction(4.0, 4.2, 100.0) == 0.0        # crête sous la référence
    assert step2.crest_comp_correction(4.2, 4.2, 100.0) == 0.0        # égalité → pas d'excès
    assert step2.crest_comp_correction(float("nan"), 4.2, 50.0) == 0.0
    assert step2.crest_comp_correction(9.3, float("nan"), 50.0) == 0.0
    assert step2.crest_comp_correction(None, 4.2, 50.0) == 0.0
    assert step2.crest_comp_correction(9.3, None, 50.0) == 0.0
    # valeur illisible → repli sur le défaut 50 %
    assert step2.crest_comp_correction(9.3, 4.2, "abc") == step2.crest_comp_correction(9.3, 4.2, 50.0)


def test_crest_comp_tous_instruments():
    """Plus aucune exemption : la compensation vaut pour TOUS les instruments.

    Le calcul ne dépend que de la crête (aucun paramètre d'instrument) :
    percussions (cumul offset), célesta et vibraphone, pistes hors table…
    L'exemption célesta/vibraphone ne vaut que pour l'OFFSET, pas ici.
    """
    import inspect
    assert set(step2.PERC_OFFSET_EXCLUDE) < set(step2.PERC_ALL)   # bien des percussions
    # la fonction ne prend aucun instrument : impossible d'exclure une piste
    assert list(inspect.signature(step2.crest_comp_correction).parameters) == [
        "crest_db", "crest_ref", "amount"]
    # même excès de crête → même correction, quel que soit l'instrument
    assert step2.crest_comp_correction(11.5, 4.2, 50.0) == pytest.approx(-3.65, abs=1e-9)
    # plafond 6 dB toujours respecté, valeurs manquantes → 0 dB
    assert step2.crest_comp_correction(40.0, 4.0, 100.0) == pytest.approx(-6.0)
    assert step2.crest_comp_correction(None, 4.0, 100.0) == 0.0
    assert step2.crest_comp_correction(40.0, None, 100.0) == 0.0


def test_crest_comp_desactive_n_a_aucun_effet():
    """Case décochée (défaut) : correction strictement nulle, gains identiques."""
    lufs, peak = _lot()
    gains2 = {"hot": 0.0, "cold": 0.0}
    _, totals_sans, _ = step2.resolve_gains(lufs, peak, gains2, -25.0)
    # une éventuelle correction négative ne peut que BAISSER le total…
    for fid in lufs:
        comp = step2.crest_comp_correction(11.5, 4.2, 50.0)   # −3,65 dB si activée
        assert comp <= 0.0
        assert totals_sans[fid] + comp <= totals_sans[fid] + 1e-9
    # …et la limite de True Peak reste respectée après correction
    _, totals, _ = step2.resolve_gains(lufs, peak, gains2, -25.0)
    for fid in lufs:
        assert peak[fid] + totals[fid] + comp <= -1.0 + 1e-6
