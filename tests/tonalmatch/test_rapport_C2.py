"""Robustesse du calcul sur des timbres et des largeurs de bande différents."""
import numpy as np
from suite.tonalmatch.analysis import analyze_file, compute_eq, verification
from suite.tonalmatch.analysis.render import apply_eq
from suite.tonalmatch.analysis import eq as EQ

SR = 44100


def _kind_resp(eq):
    cen = np.array(eq["centers"])
    kinds = [EQ.NAME_TO_KIND[f['type']] for f in eq['filters']]
    x = EQ._to_x(np.array([f['freq'] for f in eq['filters']]),
                 np.array([f['gain'] for f in eq['filters']]),
                 np.array([f['q'] for f in eq['filters']]))
    return cen, EQ.band_response_db(x, kinds, cen, np.array(eq['lo']), np.array(eq['hi']), SR)


def test_never_zero_filter_on_rich_difference(two_timbres):
    """Deux morceaux pleins, timbres opposés : jamais « zéro filtre »."""
    _, a, b = two_timbres
    eq = compute_eq(a, b)
    assert len(eq["filters"]) >= 1


def test_no_filter_beyond_codec_cutoff(case):
    """A est coupé à 14 kHz : aucun filtre au-dessus de 14 kHz / 2^(1/3)."""
    for f in compute_eq(case[1], case[2])["filters"]:
        assert f["freq"] <= 14000 * 2 ** (-1 / 3) + 1


def test_no_big_boost_in_truly_void_bands(case):
    """Bandes réellement vides de A (> 50 dB sous le pic) : boost réel <= 3.3 dB."""
    eq = compute_eq(case[1], case[2])
    if not eq["filters"]:
        return
    cen, resp = _kind_resp(eq)
    ca = np.array(eq["a_curve"])
    void = (ca.max() - ca) > 50
    if void.any():
        assert resp[void].max() <= 3.3


def test_predicted_matches_measured(two_timbres):
    d, a, b = two_timbres
    eq = compute_eq(a, b)
    apply_eq(str(d / "a.wav"), str(d / "c.wav"), eq["filters"], gain_db=0.0)
    v = verification(eq, analyze_file(str(d / "c.wav")))
    assert abs(eq["stats"]["conformity_after"] - v["conformity"]) <= 1.5


def test_no_legacy_target_text_in_standard_profile(case):
    txt = " ".join(w["message"] for w in compute_eq(case[1], case[2])["warnings"])
    assert "0.5 dB" not in txt and "0,5 dB" not in txt


def test_alerts_grouped_per_range(case):
    w = [x for x in compute_eq(case[1], case[2])["warnings"] if x["kind"] == "info_absente"]
    assert len(w) <= 3          # une alerte par plage fusionnée, pas une par bande
