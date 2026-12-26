"""Curseur de force : cible effective A + force·(B − A), appliquée avant la résolution."""
from suite.tonalmatch.analysis import compute_eq


def _fil(eq):
    return [(f["type"], round(f["freq"], 1), round(f["gain"], 2)) for f in eq["filters"]]


def test_strength_one_is_default(two_timbres):
    _, a, b = two_timbres
    assert _fil(compute_eq(a, b, strength=1.0)) == _fil(compute_eq(a, b))


def test_strength_zero_no_filter(two_timbres):
    _, a, b = two_timbres
    eq = compute_eq(a, b, strength=0.0)
    assert eq["filters"] == []
    assert eq["strength"] == 0.0


def test_strength_scales_gains_monotonically(two_timbres):
    _, a, b = two_timbres
    full = compute_eq(a, b, strength=1.0)
    part = compute_eq(a, b, strength=0.4)
    gmax = lambda e: max([abs(f["gain"]) for f in e["filters"]] or [0.0])
    assert gmax(part) <= gmax(full) + 1e-6
    assert gmax(part) <= 0.4 * 6.0 * 1.25 + 0.5       # jamais une correction pleine
    assert any(w["kind"] == "correction_partielle" for w in part["warnings"])


def test_api_accepts_strength_and_profile():
    from suite.tonalmatch.analysis import eq as EQ
    assert "doux" in EQ.PROFILES and "precis" in EQ.PROFILES
