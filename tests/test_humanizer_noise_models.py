"""Tests unitaires pour noise_models.py (ARFIMA + random walk)."""
import numpy as np
import pytest

from suite.humanizer.noise_models import (
    fractional_diff_weights,
    arfima_noise,
    smoothed_random_walk,
    generate_noise,
)


class TestFractionalDiffWeights:
    def test_d_zero(self):
        """d=0 → w_0=1, le reste à 0 (identité)."""
        w = fractional_diff_weights(10, 0.0)
        assert w[0] == 1.0
        assert np.all(w[1:] == 0.0)

    def test_length(self):
        w = fractional_diff_weights(50, 0.25)
        assert len(w) == 50

    def test_first_weight_always_one(self):
        """w_0 = 1 pour tout d."""
        for d in [0.0, 0.1, 0.25, 0.4]:
            w = fractional_diff_weights(20, d)
            assert abs(w[0] - 1.0) < 1e-10

    def test_weights_positive_decreasing(self):
        """Pour 0 < d < 0.5, (1-L)^{-d} a des poids positifs décroissants : w_1 = d, w_2 = d(1+d)/2."""
        d = 0.25
        w = fractional_diff_weights(100, d)
        assert np.all(w > 0)
        assert abs(w[1] - d) < 1e-12
        assert abs(w[2] - d * (1 + d) / 2) < 1e-12
        assert np.all(np.diff(w) < 0)

    def test_lag1_autocorrelation_positive(self):
        """Bug v4 : poids (j-1-d)/j → bruit anti-persistant (≈ −0.21 à d=0.25).
        Théorie ARFIMA(0,d,0) : rho_1 = d / (1 - d) ≈ 0.33."""
        r = arfima_noise(20000, 0.25, rng=np.random.default_rng(7))
        corr = np.corrcoef(r[:-1], r[1:])[0, 1]
        assert 0.2 < corr < 0.45

    def test_weights_decay(self):
        """Les poids décroissent en valeur absolue (pas de divergence)."""
        w = fractional_diff_weights(500, 0.3)
        # Les 100 premières valeurs en abs ne doivent pas croître
        abs_w = np.abs(w)
        assert abs_w[10] > abs_w[50] > abs_w[100]

    def test_large_n_stable(self):
        """Pas d'overflow pour de grands n."""
        w = fractional_diff_weights(5000, 0.25)
        assert np.all(np.isfinite(w))
        assert len(w) == 5000


class TestArfimaNoise:
    def test_empty(self):
        result = arfima_noise(0, 0.25)
        assert len(result) == 0

    def test_length(self):
        result = arfima_noise(500, 0.25, rng=np.random.default_rng(42))
        assert len(result) == 500

    def test_centered_near_zero(self):
        """Le bruit ARFIMA est centré sur 0."""
        result = arfima_noise(10000, 0.25, rng=np.random.default_rng(42))
        assert abs(result.mean()) < 0.05

    def test_std_one(self):
        """Le bruit ARFIMA a un écart-type de 1 (normalisé)."""
        result = arfima_noise(10000, 0.25, rng=np.random.default_rng(42))
        assert abs(result.std() - 1.0) < 0.05

    def test_d_zero_is_white_noise(self):
        """d=0 → bruit blanc (pas de corrélation entre voisins)."""
        result = arfima_noise(5000, 0.0, rng=np.random.default_rng(42))
        corr = np.corrcoef(result[:-1], result[1:])[0, 1]
        assert abs(corr) < 0.1

    def test_d_nonzero_has_correlation(self):
        """d > 0 → corrélation entre voisins (bruit coloré)."""
        result = arfima_noise(5000, 0.4, rng=np.random.default_rng(42))
        corr = np.corrcoef(result[:-1], result[1:])[0, 1]
        # La corrélation lag-1 pour d=0.4 est théoriquement 0.4/0.6 ≈ 0.67
        assert corr > 0.4

    def test_higher_d_more_correlation(self):
        """Plus d est grand, plus la corrélation est forte."""
        r_low = arfima_noise(5000, 0.1, rng=np.random.default_rng(42))
        r_high = arfima_noise(5000, 0.4, rng=np.random.default_rng(42))
        corr_low = np.corrcoef(r_low[:-1], r_low[1:])[0, 1]
        corr_high = np.corrcoef(r_high[:-1], r_high[1:])[0, 1]
        assert corr_high > corr_low > 0

    def test_deterministic_with_seed(self):
        """Même seed → même résultat."""
        r1 = arfima_noise(100, 0.25, rng=np.random.default_rng(42))
        r2 = arfima_noise(100, 0.25, rng=np.random.default_rng(42))
        np.testing.assert_array_equal(r1, r2)

    def test_different_seeds_differ(self):
        """Seeds différents → résultats différents."""
        r1 = arfima_noise(500, 0.25, rng=np.random.default_rng(42))
        r2 = arfima_noise(500, 0.25, rng=np.random.default_rng(99))
        assert not np.array_equal(r1, r2)

    def test_all_finite(self):
        """Pas de NaN ou Inf quel que soit d."""
        for d in [0.0, 0.1, 0.25, 0.4, 0.49]:
            r = arfima_noise(1000, d, rng=np.random.default_rng(42))
            assert np.all(np.isfinite(r)), f"NaN/Inf pour d={d}"


class TestSmoothedRandomWalk:
    def test_empty(self):
        rng = np.random.default_rng(42)
        result = smoothed_random_walk(0, 0.5, 1.0, rng)
        assert len(result) == 0

    def test_length(self):
        rng = np.random.default_rng(42)
        result = smoothed_random_walk(100, 0.5, 5.0, rng)
        assert len(result) == 100

    def test_centered_near_zero(self):
        rng = np.random.default_rng(42)
        result = smoothed_random_walk(10000, 0.5, 5.0, rng)
        assert abs(result.mean()) < 0.5

    def test_std_approx(self):
        rng = np.random.default_rng(42)
        result = smoothed_random_walk(10000, 0.5, 5.0, rng)
        assert abs(result.std() - 5.0) < 0.5

    def test_smoothness_correlation(self):
        rng = np.random.default_rng(42)
        high_smooth = smoothed_random_walk(1000, 0.9, 1.0, rng)
        rng2 = np.random.default_rng(42)
        low_smooth = smoothed_random_walk(1000, 0.1, 1.0, rng2)
        corr_high = np.corrcoef(high_smooth[:-1], high_smooth[1:])[0, 1]
        corr_low = np.corrcoef(low_smooth[:-1], low_smooth[1:])[0, 1]
        assert corr_high > corr_low


class TestGenerateNoise:
    def test_random_walk_model(self):
        result = generate_noise(100, "random_walk", std=5.0, smoothness=0.5,
                                rng=np.random.default_rng(42))
        assert len(result) == 100
        assert abs(result.std() - 5.0) < 0.5

    def test_arfima_model(self):
        result = generate_noise(100, "arfima", std=3.0, arfima_d=0.25,
                                rng=np.random.default_rng(42))
        assert len(result) == 100
        assert abs(result.std() - 3.0) < 0.5

    def test_invalid_model_raises(self):
        try:
            generate_noise(100, "unknown_model", rng=np.random.default_rng(42))
            assert False, "aurait dû lever ValueError"
        except ValueError as e:
            assert "unknown_model" in str(e)

    def test_empty(self):
        result = generate_noise(0, "arfima")
        assert len(result) == 0

    def test_deterministic(self):
        r1 = generate_noise(200, "arfima", arfima_d=0.3, rng=np.random.default_rng(42))
        r2 = generate_noise(200, "arfima", arfima_d=0.3, rng=np.random.default_rng(42))
        np.testing.assert_array_equal(r1, r2)

    def test_std_preserved(self):
        """Le paramètre std est respecté quel que soit le modèle."""
        for model in ["random_walk", "arfima"]:
            r = generate_noise(5000, model, std=7.0, rng=np.random.default_rng(42))
            assert abs(r.std() - 7.0) < 0.8, f"Échec pour le modèle {model}"

@pytest.mark.parametrize("factor", [1, 2, 4, 7])
@pytest.mark.parametrize("n", [2, 37, 120])
def test_fin_de_convolution_egale_au_calcul_direct(factor, n):
    length = factor * n
    raw = np.random.default_rng(16).standard_normal(length)
    reference = np.convolve(raw, fractional_diff_weights(length, 0.3))[length - n:length]
    reference = (reference - reference.mean()) / reference.std()
    actual = arfima_noise(n, 0.3, factor, np.random.default_rng(16))
    np.testing.assert_allclose(actual, reference, atol=1e-12)


@pytest.mark.parametrize("model", ["random_walk", "arfima"])
def test_isolement_et_absence_de_variation(model):
    assert generate_noise(1, model, std=0.1, rng=np.random.default_rng(7))[0] == 0
    assert not generate_noise(24, model, std=0, rng=np.random.default_rng(7)).any()


def test_bornes_du_modele():
    with pytest.raises(ValueError):
        fractional_diff_weights(2, float("nan"))
    with pytest.raises(ValueError):
        arfima_noise(30, oversample=0)
