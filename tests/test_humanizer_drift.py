"""Tests unitaires pour drift.py (courbe de dérive cosinus)."""
import numpy as np


from suite.humanizer.drift import cosine_interpolate, build_drift_curve, build_drift_curve_array


class TestCosineInterpolate:
    def test_t_zero(self):
        """t=0 → a."""
        assert cosine_interpolate(10.0, 20.0, 0.0) == 10.0

    def test_t_one(self):
        """t=1 → b."""
        assert cosine_interpolate(10.0, 20.0, 1.0) == 20.0

    def test_t_half(self):
        """t=0.5 → milieu exact (courbe symétrique)."""
        result = cosine_interpolate(0.0, 100.0, 0.5)
        assert abs(result - 50.0) < 1e-10

    def test_symmetry(self):
        """f(0.25) + f(0.75) = a + b (symétrie de la courbe cosinus)."""
        a, b = 10.0, 50.0
        v1 = cosine_interpolate(a, b, 0.25)
        v2 = cosine_interpolate(a, b, 0.75)
        assert abs((v1 + v2) - (a + b)) < 1e-10

    def test_monotonic(self):
        """La courbe est monotone croissante si a < b."""
        vals = [cosine_interpolate(0.0, 100.0, t / 10.0) for t in range(11)]
        for i in range(len(vals) - 1):
            assert vals[i] <= vals[i + 1]

    def test_same_value(self):
        """Si a == b, le résultat est constant."""
        result = cosine_interpolate(5.0, 5.0, 0.5)
        assert result == 5.0


class TestBuildDriftCurve:
    def test_returns_callable(self):
        curve = build_drift_curve(60.0, 480, 0.02, seed=42)
        assert callable(curve)

    def test_amount_zero_returns_zero(self):
        curve = build_drift_curve(60.0, 480, 0.0, seed=42)
        assert curve(0.0) == 0.0
        assert curve(30.0) == 0.0
        assert curve(60.0) == 0.0

    def test_duration_zero_returns_zero(self):
        curve = build_drift_curve(0.0, 480, 0.02, seed=42)
        assert curve(0.0) == 0.0

    def test_bounded_by_amount(self):
        """La valeur de drift est bornée par ±amount."""
        amount = 0.02
        curve = build_drift_curve(120.0, 240, amount, seed=42)
        for t in np.linspace(0, 120, 1000):
            assert abs(curve(t)) <= amount + 1e-10, f"Hors bornes à t={t}"

    def test_deterministic(self):
        """Même seed → même courbe."""
        c1 = build_drift_curve(60.0, 480, 0.02, seed=42)
        c2 = build_drift_curve(60.0, 480, 0.02, seed=42)
        for t in np.linspace(0, 60, 100):
            assert abs(c1(t) - c2(t)) < 1e-12

    def test_different_seeds_differ(self):
        c1 = build_drift_curve(60.0, 480, 0.02, seed=42)
        c2 = build_drift_curve(60.0, 480, 0.02, seed=99)
        values1 = [c1(t) for t in np.linspace(0, 60, 50)]
        values2 = [c2(t) for t in np.linspace(0, 60, 50)]
        assert values1 != values2

    def test_boundary_values(self):
        """t=0 et t=duration retournent des valeurs finies."""
        curve = build_drift_curve(60.0, 480, 0.02, seed=42)
        assert np.isfinite(curve(0.0))
        assert np.isfinite(curve(60.0))
        assert np.isfinite(curve(30.0))

    def test_no_discontinuity(self):
        """Pas de saut brutal entre échantillons consécutifs."""
        curve = build_drift_curve(60.0, 480, 0.05, seed=42)
        v_prev = curve(0.0)
        for t in np.linspace(0.01, 60.0, 6000):
            v = curve(t)
            assert abs(v - v_prev) < 0.01, f"Discontinuité à t={t}"
            v_prev = v

    def test_step_affects_smoothness(self):
        """Un pas plus grand → courbe plus irrégulière."""
        c1 = build_drift_curve(60.0, 120, 0.02, seed=42)   # pas petit
        c2 = build_drift_curve(60.0, 1920, 0.02, seed=42)  # pas grand
        # La courbe avec pas grand a moins de variation locale
        vals1 = [c1(t) for t in np.linspace(0, 60, 200)]
        vals2 = [c2(t) for t in np.linspace(0, 60, 200)]
        diff1 = np.mean(np.abs(np.diff(vals1)))
        diff2 = np.mean(np.abs(np.diff(vals2)))
        # Moins de points aléatoires = interpolation plus lisse
        assert diff2 < diff1


class TestBuildDriftCurveArray:
    def test_returns_arrays(self):
        times, values = build_drift_curve_array(60.0, 480, 0.02, seed=42)
        assert isinstance(times, np.ndarray)
        assert isinstance(values, np.ndarray)
        assert len(times) == len(values)

    def test_amount_zero(self):
        times, values = build_drift_curve_array(60.0, 480, 0.0, seed=42)
        assert np.all(values == 0.0)

    def test_bounded(self):
        amount = 0.02
        times, values = build_drift_curve_array(60.0, 480, amount, seed=42)
        assert np.all(np.abs(values) <= amount + 1e-10)

    def test_interpolation_matches_function(self):
        """La version tableau et la version callable donnent les mêmes résultats."""
        curve = build_drift_curve(60.0, 480, 0.02, seed=42)
        times, values = build_drift_curve_array(60.0, 480, 0.02, seed=42)
        for t in np.linspace(0, 60, 100):
            v_interp = np.interp(t, times, values)
            v_func = curve(t)
            assert abs(v_interp - v_func) < 0.001, f"Écart à t={t}"


def test_drift_clamps_both_ends_even_for_partial_step():
    curve = build_drift_curve(1.7, 0, 0.02, seed=10, step_s=0.5)
    assert curve(-0.2) == curve(0.0)
    assert curve(18.9) == curve(1.7)
    t, y = build_drift_curve_array(1.7, 0, 0.02, seed=10, step_s=0.5, resolution_ms=7.0)
    assert t[-1] == 1.7
    assert y[-1] == curve(1.7)
