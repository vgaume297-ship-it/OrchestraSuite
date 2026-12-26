"""Tests d'acceptation « comportement humain » (voir rapport d'amélioration).

Ces trois tests ÉCHOUENT sur la version actuelle (v0.x) : ils décrivent le
comportement attendu après correction des incohérences I1, I2 et I4.
Les seuils (6 dB, 4 filtres, 4 dB…) sont des valeurs de départ à ajuster sur
des morceaux réels ; le SCÉNARIO, lui, ne doit pas changer.
Adapter uniquement les noms d'API si la signature de compute_eq évolue.
"""
import numpy as np
from scipy.signal import lfilter

from suite.tonalmatch.analysis import analyze_audio, compute_eq

SR = 44100
MAJOR = [0, 2, 4, 5, 7, 9, 11]
OTHER = [0, 1, 3, 6, 8, 10]


def _note(rng, f0, dur, bright, nh=30):
    t = np.arange(int(dur * SR)) / SR
    y = np.zeros_like(t)
    for h in range(1, nh + 1):
        if f0 * h > 16000:
            break
        y += np.sin(2 * np.pi * f0 * h * t + rng.uniform(0, 6.28)) * h ** (-bright)
    return y * np.minimum(1, t / 0.03) * np.minimum(1, np.maximum(dur - t, 0) / 0.1)


def _pink(rng, n):
    b = [0.049922035, -0.095993537, 0.050612699, -0.004408786]
    a = [1, -2.494956002, 2.017265875, -0.522189400]
    p = lfilter(b, a, rng.standard_normal(n))
    return p / np.max(np.abs(p))


def _piece(seed, semis, root, dur, bright=1.0, gain=1.0, floor=0.01, voices=3):
    """Pièce polyphonique synthétique : timbre fixé par `bright`, notes tirées au hasard."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    out = np.zeros(n)
    for _ in range(voices):
        pos = 0
        while pos < n:
            d = rng.uniform(0.5, 2.0)
            f0 = root * 2 ** ((rng.choice(semis) + 12 * rng.integers(-1, 2)) / 12)
            y = _note(rng, f0, d, bright)
            e = min(pos + len(y), n)
            out[pos:e] += y[:e - pos]
            pos += len(y)
    out = out / np.max(np.abs(out)) + floor * _pink(rng, n)      # plancher de bruit −40 dB
    return out / np.max(np.abs(out)) * gain


def test_meme_timbre_notes_differentes_ne_demande_pas_une_eq_extreme():
    """Deux pièces au timbre identique, notes et tonalité différentes : l'idéal est ~aucune EQ."""
    a = analyze_audio(_piece(1, MAJOR, 110.0, 45), SR)
    b = analyze_audio(_piece(2, OTHER, 185.0, 45), SR)
    eq = compute_eq(a, b)
    gains = [abs(f["gain"]) for f in eq["filters"]] or [0.0]
    qs = [f["q"] for f in eq["filters"] if f["type"] == "bell"] or [0.0]
    assert max(gains) <= 6.0, f"gain max {max(gains):.1f} dB : le contenu musical est pris pour du timbre"
    assert max(qs) <= 2.5, f"Q max {max(qs):.1f} : filtres de type « chirurgical » sur du contenu musical"
    assert len(eq["filters"]) <= 4


def test_intro_pianissimo_ne_dicte_pas_la_courbe():
    """70 % du temps en pp sombre (0,06 % de l'énergie) puis un tutti brillant ;
    la référence est un tutti brillant : l'EQ attendue est faible."""
    dark = _piece(3, MAJOR, 110.0, 42, bright=2.0, gain=0.01)
    tutti = _piece(4, MAJOR, 110.0, 18, bright=0.8, gain=0.9)
    a = analyze_audio(np.concatenate([dark, tutti]), SR)
    b = analyze_audio(_piece(5, MAJOR, 110.0, 40, bright=0.8, gain=0.9), SR)
    eq = compute_eq(a, b)
    gains = [abs(f["gain"]) for f in eq["filters"]] or [0.0]
    assert max(gains) <= 4.0, f"gain max {max(gains):.1f} dB demandé alors que le tutti est conforme"


def test_ordre_des_sections_de_la_reference_sans_effet():
    """Deux versions de B contenant les mêmes sections dans un ordre différent :
    les écarts par segment de A (face à la cible globale) doivent être identiques."""
    a = analyze_audio(_piece(6, MAJOR, 110.0, 40, bright=1.0), SR)
    s1 = _piece(7, MAJOR, 110.0, 20, bright=2.0)
    s2 = _piece(8, MAJOR, 110.0, 20, bright=0.6)
    r1 = compute_eq(a, analyze_audio(np.concatenate([s1, s2]), SR))["segments"]["rms_before"]
    r2 = compute_eq(a, analyze_audio(np.concatenate([s2, s1]), SR))["segments"]["rms_before"]
    assert np.allclose(sorted(r1), sorted(r2), atol=0.3) and np.allclose(r1, r2, atol=0.3)


def test_blocs_de_a_face_a_la_cible_globale_c4():
    """C4 : A découpé en blocs chronologiques (5 s min, 12 max) face au B global,
    bilan conservé dans ``segments`` (clés API inchangées), moitié exigée."""
    import math

    a = analyze_audio(_piece(6, MAJOR, 110.0, 40, bright=1.0), SR)
    b = analyze_audio(_piece(9, MAJOR, 110.0, 40, bright=1.0), SR)
    seg = compute_eq(a, b)["segments"]
    # 40 s / 5 s = 8 blocs (aucun bloc ne tombe sous 1,5 s d'audio utile ici)
    assert 8 <= seg["count"] <= 12, seg
    assert seg["needed"] == math.ceil(seg["count"] / 2)
    assert len(seg["rms_before"]) == seg["count"] == len(seg["rms_after"])
    # le profil legacy garde l'ancien découpage (6 segments, majorité 2/3)
    leg = compute_eq(a, b, profile="legacy")["segments"]
    assert leg["count"] == 6 and leg["needed"] == 4
