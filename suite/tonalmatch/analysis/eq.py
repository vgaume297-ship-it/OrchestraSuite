"""Moteur de calcul d'égalisation par correspondance à une référence (phases 2–4).

Entrées : deux analyses spectrales du même type (``A`` = morceau à corriger,
``B`` = référence). Sortie : la liste des filtres d'un égaliseur paramétrique
ainsi que toutes les courbes nécessaires à l'affichage et à la vérification.

Algorithme
----------

1. **Grille de travail** (C2) : les courbes ``ltas`` de A et B sont lissées
   en puissance (noyau cosinus surélevé, largeur selon le profil : 1, 1/2 ou
   1/3 d'octave) et échantillonnées sur une grille de 1/6 d'octave
   (39 Hz – 16,4 kHz). La grille de douzièmes d'octave reste calculée pour
   l'affichage. Le profil ``legacy`` reproduit l'ancien comportement exact
   (aucun lissage, grille d'origine, constantes d'origine).

2. **Écart** : ``gap = A_lissé − B_lissé``, offset retiré par l'énergie
   (rapport des puissances totales pondérées — pas la moyenne des dB).

3. **Zone de tolérance** (C2) : ``tol(b) = clip(sigma_B(b), tol_min, tol_max)``
   avec ``sigma_B ≈ (P75 − P25)/1,35`` de B lissé ; seul l'écart **hors
   zone** coûte : ``r = sign(e)·max(0, |e| − tol)``.

4. **Poids** ``w = w_percep·w_fiab·w_info`` (C2) : chaque octave pèse pareil
   (``w_percep``, décroissances en cos² sous 50 Hz et au-delà de 12 kHz),
   fiabilité inverse de l'instabilité inter-sections, et ``w_info``
   **symétrique** (0 si la bande est à plus de 60 dB sous le pic de A **ou**
   de B, décroissance linéaire entre 40 et 60 dB). Le profil ``legacy``
   conserve l'ancienne pondération (énergie max, cible définie par B seul).

5. **Modèle** : somme des réponses **exactes des biquads RBJ** (cloche,
   grave shelf, aigu shelf) évaluée en puissance moyenne sur chaque bande.

6. **Recherche de structure** (gloutonne, type « matching pursuit ») :
   - shelves d'abord (grave puis aigu), gain utile ≥ 0,3 dB requis ;
   - puis des cloches une par une, candidates classées par coût hors zone
     (Q bas privilégié à écart de coût égal), raffinement non linéaire avec
     coût de Huber résolu par **IRLS**, **bornes dures du profil** en bounds
     de ``least_squares`` (± gain max, Q du profil) et **régularisation**
     ``λ_g·Σ(gain/gain_max)²`` (C3) ;
   - là où A n'a pas d'information, la réponse du modèle au-delà de **+3 dB**
     est **pénalisée dans le coût** (jamais un clipping a posteriori, C3) ;
   - **validation par blocs** (C4) : le filtre n'est accepté que s'il
     améliore la moitié des blocs chronologiques de A (≥ 5 s, ≥ 1,5 s
     d'audio utile) comparés à la cible **globale** de B, sans aggraver
     aucun bloc au-delà de +0,3 dB ; le profil legacy conserve l'ancien
     appariement (6 segments, majorité 2/3) ;
   - arrêt quand toutes les bandes pondérées sont **dans la zone**, ou
     l'amélioration hors zone devient négligeable (< 0,15 dB), ou le budget
     de filtres du profil est atteint.

7. **Anti-dégénérescence** : fusion des filtres de même type et de même
   signe à moins d'un demi-octave d'écart, puis raffinement final.

**Profils** (``profile=`` de ``compute_eq``, défaut ``standard``) :
``legacy`` (ancien comportement : 16 filtres, ±40 dB, Q 0,3–18, sans
tolérance), ``doux``, ``standard``, ``précis`` — voir ``PROFILES``.

Aucune courbe cible imposée : tout provient des deux fichiers, qui doivent
avoir été analysés avec le **même mode** — et, s'il y a une plage explicite,
la **même durée de plage** (deux passages choisis) — sinon refus.
"""

from __future__ import annotations

import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
from scipy.optimize import least_squares

from .spectrum import Analysis, FLOOR_DB, _gate, _norm_weights, _weighted_quantiles
from .target import Spectrum
from .advice import build_advice

# ------------------------------------------------------------------ constantes
KIND_BELL, KIND_LOW_SHELF, KIND_HIGH_SHELF = 0, 1, 2
KIND_NAMES = {0: "bell", 1: "low_shelf", 2: "high_shelf"}
KIND_LABELS = {0: "Cloche", 1: "Grave (shelf)", 2: "Aigu (shelf)"}
NAME_TO_KIND = {v: k for k, v in KIND_NAMES.items()}

MAX_FILTERS = 16            # limite technique (deux Channel EQ de 8 en export)
TARGET_RMS_DB = 0.5         # objectif de correspondance
SEGMENTS = 6                # segments chronologiques (profil legacy, appariement ancien)
MIN_GLOBAL_IMPROVE = 0.10   # dB RMS : amélioration minimale globale
MIN_SEGMENT_IMPROVE = 0.05  # dB : amélioration minimale par segment
BLOCK_MIN_S = 5.0           # s : durée minimale d'un bloc de A (C4)
BLOCK_USEFUL_S = 1.5        # s : audio utile minimal d'un bloc après portail (C4)
BLOCK_MAX = 12              # C4 : 8 à 12 blocs chronologiques (au plus 12)
BLOCK_WORSEN_DB = 0.3       # dB : aggravation maximale tolérée sur un bloc (C4)
MIN_SHELF_IMPROVE = 0.30    # dB : un shelf ne se justifie que s'il apporte vraiment
IRLS_STEPS = 5              # itérations de ré-pondération
HUBER_SCALE = 4.0           # dB : résidus au-delà pondérés (sans jamais être ignorés)
SEED_STEPS = 2              # raffinement rapide pendant la recherche
TRIES_PER_STEP = 4          # candidats essayés par étape avant abandon

F_MIN, F_MAX = 20.0, 20000.0
GAIN_MIN, GAIN_MAX = -40.0, 40.0
Q_MIN, Q_MAX = 0.3, 18.0
SHELF_Q = 0.707
BELL_QS = (0.5, 1.0, 2.0, 2.5, 4.0, 8.0)
CODEC_MARGIN_OCT = 1.0 / 3.0   # aucun filtre plus près que 1/3 d'octave sous la coupure de A
CODEC_FMAX_FLOOR = 4000.0      # la coupure ne ramène jamais le plafond sous 4 kHz
SHELF_SPLIT_HZ = 500.0     # shelves : angles de plafond/coiffe bornés
NEARBY_OCT = 0.4           # fusion / exclusion de doublons
GAIN_WARN_DB = 12.0        # gain au-delà duquel on alerte
GAP_INFO_DB = 3.0          # écart exigeant un renforcement
INFO_FLOOR = 1e-3          # fraction d'énergie « présente » dans une bande
BAND_INFO_DB = 60.0        # bande > 60 dB sous le pic du fichier : sans information
INFO_TIGHT_DB = 40.0       # bande ≤ 40 dB sous le pic : information pleine (C2)
TAPS = 5                   # points d'intégration log par bande

# ------------------------------------------------------------------ profils (C2/C3)
ZONE_EPS = 0.05            # dB RMS hors zone : « toutes les bandes dans la zone »
MIN_IMPROVE_ZONE = 0.15    # dB : amélioration minimale hors zone et par geste (C3)
Q_BUCKET_DB = 0.15         # dB : à coût égal, le Q le plus bas passe en premier (C3)
BOOST_CAP_DB = 3.0         # plafond de renforcement là où A n'a pas d'information (C3)
CAP_WEIGHT = 100.0         # poids du plafond dans le coût (pénalité quadratique) :
                           # règle, pas préférence — dépassement mesuré +0,02 dB sur
                           # le scénario « A coupé à 16 kHz » (jamais un clipping)
FREQ_WINDOW_OCT = 0.5      # octaves : déplacement max d'un filtre pendant un raffinement

# Les seuils ci-dessous sont des **propositions de départ** (rapport §4) :
# ils sont faits pour être réglés sur de vrais morceaux, pas figés.
PROFILES: Dict[str, Dict[str, Any]] = {
    # ancien comportement, conservé tel quel pour comparaison (C2)
    "legacy": {
        "smoothing": None, "gain": (GAIN_MIN, GAIN_MAX), "q": (Q_MIN, Q_MAX),
        "max_filters": MAX_FILTERS, "tol": None, "lambda_g": 0.0,
        "percep": False, "info": "legacy", "offset": "mean",
        "min_improve": MIN_GLOBAL_IMPROVE, "cap": False,
        "bell_qs": BELL_QS, "q_pref": False, "target_rms": TARGET_RMS_DB,
        "budget_reason": "limite de {n} filtres atteinte",
        "stuck_reason": "aucun filtre candidat ne convient aux différents passages",
    },
    "doux": {
        "smoothing": 1.0, "gain": (-4.0, 4.0), "q": (0.5, 1.5),
        "max_filters": 4, "tol": (2.0, 4.0), "lambda_g": 0.1,
        "percep": True, "info": "sym", "offset": "energy",
        "min_improve": MIN_IMPROVE_ZONE, "cap": True,
        "bell_qs": (0.5, 1.0), "q_pref": True, "target_rms": TARGET_RMS_DB,
        "budget_reason": "limite de {n} filtres atteinte",
        "stuck_reason": "aucun filtre supplémentaire n’améliore assez le résultat",
    },
    "standard": {
        "smoothing": 0.5, "gain": (-6.0, 6.0), "q": (0.5, 2.5),
        "max_filters": 6, "tol": (1.5, 3.5), "lambda_g": 0.1,
        "percep": True, "info": "sym", "offset": "energy",
        "min_improve": MIN_IMPROVE_ZONE, "cap": True,
        "bell_qs": (0.5, 1.0, 2.0, 2.5), "q_pref": True, "target_rms": TARGET_RMS_DB,
        "budget_reason": "limite de {n} filtres atteinte",
        "stuck_reason": "aucun filtre supplémentaire n’améliore assez le résultat",
    },
    "precis": {
        "smoothing": 1.0 / 3.0, "gain": (-9.0, 9.0), "q": (0.5, 4.0),
        "max_filters": 10, "tol": (1.0, 3.0), "lambda_g": 0.1,
        "percep": True, "info": "sym", "offset": "energy",
        "min_improve": MIN_IMPROVE_ZONE, "cap": True,
        "bell_qs": (0.5, 1.0, 2.0, 2.5, 4.0), "q_pref": True, "target_rms": TARGET_RMS_DB,
        "budget_reason": "limite de {n} filtres atteinte",
        "stuck_reason": "aucun filtre supplémentaire n’améliore assez le résultat",
    },
}
DEFAULT_PROFILE = "standard"


# ------------------------------------------------------------------ transformations
def _to_x(f: np.ndarray, g: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Paramètres internes : ``[log2(f), gain_dB, log(Q)]`` (borneables)."""
    return np.stack([np.log2(np.asarray(f, float)),
                     np.asarray(g, float),
                     np.log(np.asarray(q, float))], axis=-1)


def _from_x(x: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    x = np.atleast_2d(x)
    return 2.0 ** x[..., 0], x[..., 1], np.exp(x[..., 2])


BOUNDS_LO = np.array([np.log2(F_MIN), GAIN_MIN, np.log(Q_MIN)])
BOUNDS_HI = np.array([np.log2(F_MAX), GAIN_MAX, np.log(Q_MAX)])


# ------------------------------------------------------------------ biquads RBJ
def design_biquads(f, gain_db, q, kinds, rate: int) -> Tuple[np.ndarray, np.ndarray]:
    """Coefficients RBJ normalisés (cookbook) — ``b, a`` de forme ``(n, 3)``."""
    f = np.asarray(f, dtype=np.float64)
    g = np.asarray(gain_db, dtype=np.float64)
    q = np.asarray(q, dtype=np.float64)
    k = np.asarray(kinds, dtype=np.int64)

    w0 = 2.0 * np.pi * f / float(rate)
    cw, sw = np.cos(w0), np.sin(w0)
    A = 10.0 ** (g / 40.0)
    alpha = sw / (2.0 * q)
    sA = np.sqrt(A)

    # cloche
    nb = np.stack([1 + alpha * A, -2 * cw, 1 - alpha * A], axis=-1)
    db_ = np.stack([1 + alpha / A, -2 * cw, 1 - alpha / A], axis=-1)
    # shelf grave
    bl = np.stack([A * ((A + 1) - (A - 1) * cw + 2 * sA * alpha),
                   2 * A * ((A - 1) - (A + 1) * cw),
                   A * ((A + 1) - (A - 1) * cw - 2 * sA * alpha)], axis=-1)
    al = np.stack([(A + 1) + (A - 1) * cw + 2 * sA * alpha,
                   -2 * ((A - 1) + (A + 1) * cw),
                   (A + 1) + (A - 1) * cw - 2 * sA * alpha], axis=-1)
    # shelf aigu
    bh = np.stack([A * ((A + 1) + (A - 1) * cw + 2 * sA * alpha),
                   -2 * A * ((A - 1) + (A + 1) * cw),
                   A * ((A + 1) + (A - 1) * cw - 2 * sA * alpha)], axis=-1)
    ah = np.stack([(A + 1) - (A - 1) * cw + 2 * sA * alpha,
                   2 * ((A - 1) - (A + 1) * cw),
                   (A + 1) - (A - 1) * cw - 2 * sA * alpha], axis=-1)

    is_bell = (k == KIND_BELL)[:, None]
    is_low = (k == KIND_LOW_SHELF)[:, None]
    b = np.where(is_bell, nb, np.where(is_low, bl, bh))
    a = np.where(is_bell, db_, np.where(is_low, al, ah))
    b = b / a[:, :1]
    a = a / a[:, :1]
    return b, a


def _response_matrix_db(x: np.ndarray, kinds: Sequence[int], freqs: np.ndarray,
                        rate: int) -> np.ndarray:
    """Réponse de **chaque** filtre (lignes) aux fréquences ``freqs``."""
    freqs = np.asarray(freqs, dtype=np.float64)
    if len(kinds) == 0:
        return np.zeros((0, len(freqs)))
    f, g, q = _from_x(np.asarray(x, dtype=np.float64).reshape(-1, 3))
    b, a = design_biquads(f, g, q, np.asarray(kinds), rate)
    z1 = np.exp(-2j * np.pi * freqs / float(rate))
    z2 = z1 * z1
    num = b[:, 0:1] + b[:, 1:2] * z1 + b[:, 2:3] * z2
    den = a[:, 0:1] + a[:, 1:2] * z1 + a[:, 2:3] * z2
    mag2 = (num.real ** 2 + num.imag ** 2) / np.maximum(den.real ** 2 + den.imag ** 2, 1e-30)
    return 10.0 * np.log10(np.maximum(mag2, 1e-12))


def _response_db(x: np.ndarray, kinds: Sequence[int], freqs: np.ndarray, rate: int) -> np.ndarray:
    """Réponse totale (somme des gains en dB) aux fréquences ``freqs``."""
    freqs = np.asarray(freqs, dtype=np.float64)
    if len(kinds) == 0:
        return np.zeros_like(freqs)
    return _response_matrix_db(x, kinds, freqs, rate).sum(axis=0)


def _band_matrix_db(x, kinds, centers, lo, hi, rate, taps: int = TAPS) -> np.ndarray:
    """Réponses moyennées par bande, une ligne par filtre ``(n_filtres, n_bandes)``."""
    centers = np.asarray(centers, dtype=np.float64)
    lo = np.asarray(lo, dtype=np.float64)
    hi = np.asarray(hi, dtype=np.float64)
    if len(kinds) == 0:
        return np.zeros((0, len(centers)))
    ratio = np.log2(hi / lo)
    t = (np.arange(taps) / (taps - 1) - 0.5) * ratio[:, None]
    pts = (centers[:, None] * (2.0 ** t)).ravel()
    resp = _response_matrix_db(x, kinds, pts, rate).reshape(len(kinds), len(centers), taps)
    return 10.0 * np.log10(np.mean(10.0 ** (resp / 10.0), axis=2))


def band_response_db(x: np.ndarray, kinds: Sequence[int], centers: np.ndarray,
                     lo: np.ndarray, hi: np.ndarray, rate: int, taps: int = TAPS) -> np.ndarray:
    """Réponse du filtre **moyennée sur chaque bande** (en puissance).

    C'est la variation d'énergie réelle d'une bande après passage de l'EQ —
    la grandeur comparable aux courbes d'analyse.
    """
    centers = np.asarray(centers, dtype=np.float64)
    lo = np.asarray(lo, dtype=np.float64)
    hi = np.asarray(hi, dtype=np.float64)
    if len(kinds) == 0:
        return np.zeros_like(centers)
    ratio = np.log2(hi / lo)                                   # largeur de bande en octaves
    t = (np.arange(taps) / (taps - 1) - 0.5) * ratio[:, None]  # points log dans la bande
    pts = centers[:, None] * (2.0 ** t)
    resp = _response_db(x, kinds, pts.ravel(), rate).reshape(pts.shape)
    return 10.0 * np.log10(np.mean(10.0 ** (resp / 10.0), axis=1))


# ------------------------------------------------------------------ pondération
def _energy_fractions(curve_db: np.ndarray) -> np.ndarray:
    lin = 10.0 ** (np.asarray(curve_db, dtype=np.float64) / 10.0)
    total = float(lin.sum())
    return lin / total if total > 0 else lin


def _has_info(curve_db: np.ndarray) -> np.ndarray:
    """True si la bande porte encore de l'information pour ce fichier.

    Une bande plus de ``BAND_INFO_DB`` sous le pic du fichier ne contient ni
    signal ni bruit utile : coupure d'un codec (MP3/AAC), zone hors spectre,
    silence. La référence n'y définit aucune cible — corriger ce vide
    reviendrait à couper ou amplifier du rien.
    """
    c = np.asarray(curve_db, dtype=np.float64)
    return c > float(np.max(c)) - BAND_INFO_DB


def build_weights(curve_a, curve_b, spread_a, spread_b) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Pondérations : énergie présente dans A **ou** B, plancher, fiabilité.

    Une bande où la **référence B** est sans information (coupure de codec,
    silence) est exclue du problème : poids nul, aucun écart demandé. En
    revanche une énergie présente dans B mais absente de A conserve son poids
    **plein** — c'est précisément la correction recherchée.

    Retourne ``(poids_normalisés, fraction_A, fraction_B, cible_valide)``.
    """
    ea = _energy_fractions(curve_a)
    eb = _energy_fractions(curve_b)
    present = np.maximum(ea, eb)                    # présent dans l'un des deux suffit
    w_energy = 0.10 + 0.90 * present / max(present.max(), 1e-30)
    applicable = _has_info(curve_b)                 # la référence définit la cible
    w_energy = np.where(applicable, w_energy, 0.0)
    spread = 0.5 * (np.asarray(spread_a) + np.asarray(spread_b))
    w_reliable = 1.0 / (1.0 + spread / 12.0)       # mesure instable = poids moindre
    w = np.clip(w_energy * w_reliable, 0.0, None)
    if not np.any(w > 0):                           # garde-fou : référence vide
        w = np.ones_like(w)
    return w / max(float(w.max()), 1e-30), ea, eb, applicable


def _rms(residual: np.ndarray, w: np.ndarray) -> float:
    return float(np.sqrt(np.sum(w * residual ** 2) / max(np.sum(w), 1e-12)))


def _weighted_mean(values: np.ndarray, w: np.ndarray) -> float:
    return float(np.sum(w * values) / max(np.sum(w), 1e-12))


# ------------------------------------------------------------------ courbe de travail (C2)
def _deadzone(e, tol):
    """Résidu **hors zone** : ``sign(e)·max(0, |e| − tol)`` — identique si ``tol`` est nul."""
    if tol is None:
        return np.asarray(e, dtype=np.float64)
    return np.sign(e) * np.maximum(np.abs(e) - np.asarray(tol, dtype=np.float64), 0.0)


_WORK_CACHE: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]] = None


def _work_grid() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Grille de travail : 1/6 d'octave, 39 Hz – 16,4 kHz (≈ 53 bandes)."""
    global _WORK_CACHE
    if _WORK_CACHE is None:
        c = 1000.0 * 2.0 ** (np.arange(-28, 25) / 6.0)
        _WORK_CACHE = (c, c * 2.0 ** (-1.0 / 12.0), c * 2.0 ** (1.0 / 12.0))
    return _WORK_CACHE


def _kernel(src_c, dst_c, width_oct):
    """Noyau cosinus surélevé de largeur ``width_oct`` octaves autour de chaque centre."""
    src_c = np.asarray(src_c, dtype=np.float64)
    dst_c = np.asarray(dst_c, dtype=np.float64)
    d = np.abs(np.log2(src_c[None, :] / dst_c[:, None]))
    half = max(float(width_oct) / 2.0, 1e-9)
    k = np.where(d <= half, 0.5 * (1.0 + np.cos(np.pi * np.clip(d / half, 0.0, 1.0))), 0.0)
    den = k.sum(axis=1)
    empty = den <= 0.0
    if empty.any():                       # centre sans voisin : bande source la plus proche
        near = np.argmin(np.abs(np.log2(src_c[None, :] / dst_c[empty][:, None])), axis=1)
        k[empty] = 0.0
        k[empty, near] = 1.0
        den = k.sum(axis=1)
    return k, den


def _smooth_power(src_c, src_db, dst_c, width_oct) -> np.ndarray:
    """Lissage **en puissance** (moyenne pondérée du noyau sur 10^(dB/10))."""
    k, den = _kernel(src_c, dst_c, width_oct)
    lin = 10.0 ** (np.asarray(src_db, dtype=np.float64) / 10.0)
    return 10.0 * np.log10(np.maximum((np.einsum("ij,j->i", k, lin)) / den, 1e-12))


def _smooth_linear(src_c, src_vals, dst_c, width_oct) -> np.ndarray:
    """Lissage linéaire en dB (quantiles, écarts-types)."""
    k, den = _kernel(src_c, dst_c, width_oct)
    return (np.einsum("ij,j->i", k, np.asarray(src_vals, dtype=np.float64))) / den


def _spread_work(an: Analysis, bandset, dst_c, width_oct) -> np.ndarray:
    """Écart-type temporel (P75 − P25)/1,35 de la bande de travail **lissée** (C2).

    Le lissage se fait d'abord sur les fenêtres (une ligne par fenêtre), puis
    les quantiles temporels sont repris : c'est la variabilité de la bande de
    travail elle-même, pas la moyenne des variabilités des bandes sources —
    aux graves, où une bande de 1/12 d'octave ne contient que quelques
    périodes par fenêtre, les deux valeurs diffèrent de plusieurs dB.
    """
    keep = _gate(an.mode, an.frame_level_db, an.frame_st_db, an.frame_time_s,
                 *((an.range_s or (None, None))))
    frames = np.asarray(bandset.frames_db, dtype=np.float64)
    if frames.shape[0] == 0 or frames.shape[0] != np.count_nonzero(keep):
        # pas de fenêtres à lisser (cible enregistrée B3, ou aucun relevé) :
        # la tolérance stockée fait foi
        return _smooth_linear(bandset.centers, bandset.spread_db / 1.35, dst_c, width_oct)
    k, den = _kernel(bandset.centers, dst_c, width_oct)
    lin = 10.0 ** (frames / 10.0)                       # (n_fenêtres, n_bandes_sources)
    smoothed = 10.0 * np.log10(np.maximum((np.einsum("ij,kj->ik", lin, k)) / den, 1e-12))
    powers = np.maximum(np.asarray(an.frame_power, dtype=np.float64)[keep], 0.0)
    q25, q75 = _weighted_quantiles(smoothed, powers, (0.25, 0.75))
    return (q75 - q25) / 1.35


def _percep(centers) -> np.ndarray:
    """Poids perceptuels : chaque octave pèse pareil, décroissances en cos² (C2).

    1 de 50 Hz à 12 kHz ; cos² de 50 → 30 Hz et de 12 → 18 kHz.
    """
    f = np.asarray(centers, dtype=np.float64)
    low = np.cos(0.5 * np.pi * np.clip((50.0 - f) / 20.0, 0.0, 1.0)) ** 2
    high = np.cos(0.5 * np.pi * np.clip((f - 12000.0) / 6000.0, 0.0, 1.0)) ** 2
    return low * high


def _info_weight(curve_db) -> np.ndarray:
    """``w_info`` d'un fichier : 1 jusqu'à 40 dB sous le pic, 0 au-delà de 60 dB."""
    c = np.asarray(curve_db, dtype=np.float64)
    below = float(np.max(c)) - c
    return np.clip((BAND_INFO_DB - below) / (BAND_INFO_DB - INFO_TIGHT_DB), 0.0, 1.0)


def build_weights_v2(ca, cb, sigma_a, sigma_b, centers):
    """Poids C2 : ``w = w_percep·w_fiab·w_info`` avec ``w_info`` **symétrique** A/B.

    Retourne ``(w, w_sans_info, info_a, info_b)`` :

    * ``w`` : poids final du problème (normalisé, max = 1) ;
    * ``w_sans_info`` : même poids **sans** ``w_info`` — sert de poids à la
      pénalité de plafond de renforcement (les bandes vides de A doivent
      peser dans le coût, même si l'écart y est ignoré) ;
    * ``info_a`` / ``info_b`` : ``w_info`` de chaque fichier.
    """
    percep = _percep(centers)
    sigma = 0.5 * (np.asarray(sigma_a, dtype=np.float64) + np.asarray(sigma_b, dtype=np.float64))
    fiab = 1.0 / (1.0 + sigma / 12.0)
    info_a, info_b = _info_weight(ca), _info_weight(cb)
    w_base = percep * fiab
    w = w_base * info_a * info_b
    if not np.any(w > 0):                 # garde-fou : rien n'est « dans l'information »
        w = w_base
    return (w / max(float(w.max()), 1e-30),
            w_base / max(float(w_base.max()), 1e-30),
            info_a, info_b)


# ------------------------------------------------------------------ raffinement robuste
class _Fit:
    """Raffinement non linéaire des paramètres sur les réponses RBJ exactes.

    Coût robuste de Huber (``HUBER_SCALE`` dB) résolu par IRLS : à chaque
    itération les résidus au-delà du seuil sont ré-pondérés par
    ``f_scale/|r|``. Un pic étroit atypique pèse donc moins, mais un écart de
    10 dB réel reste largement corrigé.

    Corrections C2/C3 portées par ce coût (voir ``PROFILES``) :

    * **zone de tolérance** : le résidu est mis à l'intérieur de la zone,
      ``r = sign(e)·max(0, |e| − tol)`` — un écart plus petit que ``tol``
      ne coûte rien, seul compte ce qui **sort** de la zone ;
    * **régularisation** : ``λ_g·Σ(gain_i/gain_max)²`` ajouté au coût sous
      forme de résidus supplémentaires — préfère deux gestes de 2 dB à un
      de 6 dB quand l'écart de qualité est faible ;
    * **plafond de renforcement** : là où ``cap_mask`` (A sans information),
      la réponse du modèle au-delà de ``cap_db`` est **pénalisée dans le
      coût** — jamais un clipping a posteriori ;
    * **bornes dures** (gain, Q) du profil passées aux moindres carrés.
    """

    def __init__(self, model_freqs, target, weights, kinds, rate, span, *,
                 tol: Optional[np.ndarray] = None,
                 gain_bounds: Tuple[float, float] = (GAIN_MIN, GAIN_MAX),
                 q_bounds: Tuple[float, float] = (Q_MIN, Q_MAX),
                 lambda_g: float = 0.0,
                 cap_mask: Optional[np.ndarray] = None,
                 cap_db: float = BOOST_CAP_DB,
                 cap_w: Optional[np.ndarray] = None,
                 cap_pts: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]] = None,
                 cap_pts_w: Optional[np.ndarray] = None,
                 fmax: float = F_MAX) -> None:
        self.fmax = float(fmax)
        self.freqs = np.asarray(model_freqs, float)
        self.model_pts = span          # (n_bandes, n_taps, 2) -> centres/bords pour moyenne
        self.target = np.asarray(target, float)
        self.w = np.asarray(weights, float)
        self.kinds = list(kinds)
        self.rate = int(rate)
        self.tol = None if tol is None else np.asarray(tol, dtype=np.float64)
        self.gain_bounds = (float(gain_bounds[0]), float(gain_bounds[1]))
        self.q_bounds = (float(q_bounds[0]), float(q_bounds[1]))
        self.lambda_g = float(lambda_g)
        self.cap_mask = None if cap_mask is None else np.asarray(cap_mask, dtype=bool)
        self.cap_db = float(cap_db)
        self.cap_w = None if cap_w is None else np.asarray(cap_w, dtype=np.float64)
        # plafond au-delà de la grille de travail : bandes d'affichage vides dans
        # A (ex. morceau coupé à 16 kHz) — la réponse y est pénalisée au-delà de
        # ``cap_db`` avec le poids ``cap_pts_w`` (fiabilité, sans décroissance
        # perceptuelle : la règle C3 s'applique aussi au-dessus de 18 kHz).
        self.cap_pts = None if cap_pts is None else tuple(
            np.asarray(p, dtype=np.float64) for p in cap_pts)
        self.cap_pts_w = None if cap_pts_w is None else np.asarray(cap_pts_w,
                                                                   dtype=np.float64)

    def model(self, x: np.ndarray) -> np.ndarray:
        centers, lo, hi = self.model_pts
        return band_response_db(x, self.kinds, centers, lo, hi, self.rate)

    def _bounds(self, x0: Optional[np.ndarray] = None,
                window: Optional[float] = None) -> Tuple[np.ndarray, np.ndarray]:
        g_lo, g_hi = self.gain_bounds
        q_lo, q_hi = self.q_bounds
        n = max(len(self.kinds), 1)
        lo = np.tile(np.array([np.log2(F_MIN), g_lo, np.log(q_lo)]), n)
        hi = np.tile(np.array([np.log2(self.fmax), g_hi, np.log(q_hi)]), n)
        if window and x0 is not None and len(x0):          # fenêtre de confiance
            f0 = np.asarray(x0, dtype=np.float64).reshape(-1, 3)[:, 0]
            lo[0::3] = np.maximum(np.log2(F_MIN), f0 - float(window))
            hi[0::3] = np.minimum(np.log2(self.fmax), f0 + float(window))
        return lo, hi

    def solve(self, x0: np.ndarray, steps: int = IRLS_STEPS, nfev: int = 400,
              window: Optional[float] = None,
              anchor: Optional[np.ndarray] = None) -> np.ndarray:
        """Raffine les paramètres ; ``window`` (octaves) borne le déplacement
        de chaque filtre autour d'``anchor`` (sa position d'acceptation, ou
        ``x0`` si absente) — un geste posé à 500 Hz n'a pas le droit de
        dériver jusqu'à 1,7 kHz au fil des raffinages successifs."""
        x0 = np.asarray(x0, dtype=np.float64).reshape(-1, 3)
        if x0.size == 0:
            return x0
        base = x0 if anchor is None else np.asarray(anchor, dtype=np.float64).reshape(-1, 3)
        if base.shape != x0.shape:                      # garde-fou
            base = x0
        lo, hi = self._bounds(base, window)
        x = np.clip(x0.reshape(-1), lo, hi)
        use_cap = (self.cap_mask is not None and self.cap_w is not None
                   and bool(np.any(self.cap_mask)))
        use_cap_pts = (self.cap_pts is not None and self.cap_pts_w is not None
                       and bool(np.any(self.cap_pts_w > 0.0)))
        h = np.ones_like(self.w)
        for step in range(max(1, steps)):
            def fun(xx, _h=h, _t=self.target):
                m = self.model(xx.reshape(-1, 3))
                r = _deadzone(m - _t, self.tol)
                parts = [np.sqrt(np.maximum(self.w * _h, 1e-12)) * r]
                if self.lambda_g > 0.0:                       # régularisation (C3)
                    gains = xx.reshape(-1, 3)[:, 1]
                    parts.append(np.sqrt(self.lambda_g)
                                 * gains / max(abs(self.gain_bounds[1]), 1e-9))
                if use_cap:                                   # plafond +3 dB (C3)
                    over = np.maximum(m[self.cap_mask] - self.cap_db, 0.0)
                    parts.append(np.sqrt(np.maximum(self.cap_w[self.cap_mask], 0.0)) * over)
                if use_cap_pts:              # plafond sur les bandes vides hors grille
                    m2 = band_response_db(xx.reshape(-1, 3), self.kinds,
                                          *self.cap_pts, self.rate)
                    over2 = np.maximum(m2 - self.cap_db, 0.0)
                    parts.append(np.sqrt(np.maximum(self.cap_pts_w, 0.0)) * over2)
                return parts[0] if len(parts) == 1 else np.concatenate(parts)

            sol = least_squares(fun, x, bounds=(lo, hi), method="trf",
                                x_scale="jac", max_nfev=nfev if step == 0 else max(60, nfev // 2),
                                ftol=1e-8, xtol=1e-8, verbose=0)
            x = np.clip(sol.x.reshape(-1, 3), lo.reshape(-1, 3), hi.reshape(-1, 3)).reshape(-1)
            e = _deadzone(self.model(x.reshape(-1, 3)) - self.target, self.tol)
            r = np.abs(e) * np.sqrt(np.maximum(self.w, 1e-12))
            h = np.where(r <= HUBER_SCALE, 1.0, HUBER_SCALE / np.maximum(r, 1e-9))
        return x.reshape(-1, 3)


# ------------------------------------------------------------------ dictionnaire
def _dictionary(centers: np.ndarray, lo: np.ndarray, hi: np.ndarray, rate: int,
                bell_qs: Sequence[float] = BELL_QS,
                gain_bounds: Tuple[float, float] = (GAIN_MIN, GAIN_MAX),
                fmax: float = F_MAX):
    """Candidats de structure : (type, fréquence, Q) + leur réponse à +6 dB."""
    kinds: List[int] = []
    freqs: List[float] = []
    qs: List[float] = []
    for f in centers:
        if F_MIN <= f <= fmax:
            for q in bell_qs:
                kinds.append(KIND_BELL); freqs.append(float(f)); qs.append(q)
    for f in centers:
        if F_MIN <= f <= SHELF_SPLIT_HZ:
            kinds.append(KIND_LOW_SHELF); freqs.append(float(f)); qs.append(SHELF_Q)
    for f in centers:
        if SHELF_SPLIT_HZ <= f <= fmax:
            kinds.append(KIND_HIGH_SHELF); freqs.append(float(f)); qs.append(SHELF_Q)
    x = _to_x(np.array(freqs), np.full(len(freqs), 6.0), np.array(qs))
    templates = _band_matrix_db(x, kinds, centers, lo, hi, rate)
    return np.array(kinds), np.array(freqs), np.array(qs), templates


def _rank_candidates(correction: np.ndarray, w: np.ndarray, templates: np.ndarray,
                     kinds, freqs, qs, existing,
                     gain_bounds: Tuple[float, float] = (GAIN_MIN, GAIN_MAX),
                     q_pref: bool = False,
                     tol: Optional[np.ndarray] = None) -> List[int]:
    """Classe les candidats par RMS résiduel attendu (moindres carrés en 1 D).

    Avec ``tol`` (profils non legacy, C3), le classement ne porte que sur les
    bandes **hors zone** : un candidat qui n'améliore qu'un écart déjà dans la
    tolérance ne doit pas passer devant celui qui réduit ce qui sort de la zone.

    ``q_pref`` (profils non legacy, C3) : pénalité douce de ``Q_BUCKET_DB``
    par octave de Q au-dessus du minimum — le **Q le plus bas** passe à coût
    voisin, mais un candidat nettement meilleur en coût reste premier.
    """
    if tol is not None:
        out_zone = np.abs(correction) > np.asarray(tol, dtype=np.float64)
        w_eff = w * out_zone
        if float(w_eff.sum()) <= 1e-9:        # tout est dans la zone : coût brut
            w_eff = w
    else:
        w_eff = w
    num = np.einsum("ij,j->i", templates, w_eff * correction)
    den = np.einsum("ij,ij,j->i", templates, templates, w_eff)
    alpha = num / np.maximum(den, 1e-12)
    gain = np.clip(alpha * 6.0, gain_bounds[0], gain_bounds[1])
    # coût **exact** du candidat (hors zone si ``tol``) : modèle = gain/6 × template
    resid = correction[None, :] - (gain / 6.0)[:, None] * templates
    if tol is not None:
        resid = np.sign(resid) * np.maximum(np.abs(resid) - tol[None, :], 0.0)
    rms = np.sqrt(np.maximum(np.sum(w[None, :] * resid ** 2, axis=1), 0.0)
                  / max(np.sum(w), 1e-12))

    allow = np.ones(len(rms), dtype=bool)
    # pas de doublon : même type et même fréquence proche qu'un filtre déjà posé
    for k, fk in existing:
        near = np.abs(np.log2(freqs / fk)) < NEARBY_OCT
        allow &= ~((kinds == k) & near)
    # gain utile quasi nul : sans intérêt
    allow &= np.abs(gain) >= 0.2
    allowed = np.where(allow & np.isfinite(rms))[0]
    if allowed.size == 0:
        return []
    if q_pref:
        # pénalité douce de Q (C3) : 0,15 dB par octave au-dessus du Q le plus
        # bas du dictionnaire — le Q bas passe à coût voisin, mais un candidat
        # nettement meilleur en coût reste premier.
        qs_arr = np.maximum(np.asarray(qs, dtype=np.float64), 1e-9)
        pen = Q_BUCKET_DB * np.log2(qs_arr / max(float(qs_arr.min()), 1e-9))
        return list(allowed[np.argsort((rms + pen)[allowed])])
    return list(allowed[np.argsort(rms[allowed])])


def _has_duplicate(x, kinds) -> bool:
    """Deux filtres de même type trop proches en fréquence (après raffinement)."""
    rows = np.asarray(x, dtype=np.float64).reshape(-1, 3)
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if kinds[i] != kinds[j]:
                continue
            fi = 2.0 ** rows[i][0]
            fj = 2.0 ** rows[j][0]
            if abs(math.log2(fi / fj)) < NEARBY_OCT:
                return True
    return False


# ------------------------------------------------------------------ segments
def _block_curves(frames: np.ndarray, times: np.ndarray, powers: np.ndarray,
                  duration: float, hop_s: float, mode: str) -> List[np.ndarray]:
    """Courbes par bloc chronologique de A (C4) — face à la cible **globale** B.

    A est découpé en 8 à 12 blocs d'au moins 5 s (``BLOCK_MIN_S``, ``BLOCK_MAX``) ;
    seuls les blocs ayant au moins 1,5 s d'audio utile après le portail de niveau
    (``BLOCK_USEFUL_S``) sont conservés. Le réducteur reprend la définition de la
    courbe du mode d'analyse : médiane pour ``median``, sinon moyenne pondérée
    par l'énergie des fenêtres (comme ``ltas_db``). Garde-fou : si aucun bloc ne
    passe le seuil, tout A forme un seul bloc.
    """
    if not len(frames):
        return []
    n_blocks = int(np.clip(duration // BLOCK_MIN_S, 1, BLOCK_MAX))
    n_blocks = max(1, min(n_blocks, len(frames)))
    edges = np.linspace(0.0, max(float(duration), BLOCK_MIN_S), n_blocks + 1)

    def _reduce(f: np.ndarray, p: np.ndarray) -> np.ndarray:
        if mode == "median":
            return np.median(f, axis=0)
        w = _norm_weights(p)
        return 10.0 * np.log10(np.maximum(np.einsum("i,ij->j", w, 10.0 ** (f / 10.0)),
                                          10.0 ** (FLOOR_DB / 10.0)))

    out: List[np.ndarray] = []
    for i in range(n_blocks):
        m = (times >= edges[i]) & (times < edges[i + 1])
        if int(m.sum()) * hop_s < BLOCK_USEFUL_S:
            continue                                # moins de 1,5 s d'audio utile
        out.append(_reduce(frames[m], powers[m]))
    if not out:                                     # garde-fou : tout A, un bloc
        out.append(_reduce(frames, powers))
    return out


def _segment_rms(gaps: Sequence[np.ndarray], x, kinds, centers, lo, hi, rate, w,
                 tol: Optional[np.ndarray] = None) -> List[float]:
    """RMS résiduel de chaque bloc (C4).

    ``tol=None`` : RMS brut (profil legacy, valeur affichée d'origine).
    Sinon : RMS **hors zone** — la partie du résiduel qui dépasse la
    tolérance de la référence est seule comptée, comme le coût global.
    """
    if len(kinds) == 0:
        res = list(gaps)
    else:
        model = band_response_db(x, kinds, centers, lo, hi, rate)
        res = [g + model for g in gaps]          # g = A−B ; résiduel = g + réponse
    if tol is None:
        return [_rms(g, w) for g in res]
    return [_rms(_deadzone(g, tol), w) for g in res]


# ------------------------------------------------------------------ calcul principal
# ------------------------------------------------------------------ métrique honnête (C5)
ZONE_BANDS = ((0.0, 250.0, "graves"), (250.0, 1000.0, "bas-médiums"),
              (1000.0, 4000.0, "haut-médiums"), (4000.0, float("inf"), "aigus"))


def _zone_metrics(e: np.ndarray, tol: Optional[np.ndarray], w: np.ndarray,
                  centers: np.ndarray) -> Optional[Dict[str, Any]]:
    """Métrique honnête de conformité (C5) sur ``e`` (écart signé, dB).

    * ``conformity`` : part des bandes pondérées **dans la zone** (|e| ≤ tol) ;
    * ``out_of_zone_rms`` : RMS de l'écart **hors zone** seulement ;
    * ``zones`` : écart moyen signé sur 4 zones (graves < 250 Hz,
      bas-médiums 250–1 000 Hz, haut-médiums 1–4 kHz, aigus > 4 kHz) ;
      ``None`` si la zone ne contient aucune bande pondérée.

    ``tol is None`` (profil legacy : pas de zone de tolérance) → ``None`` :
    la métrique n'existe pas, on ne fabrique pas de seuil.
    """
    if tol is None:
        return None
    w = np.asarray(w, dtype=np.float64)
    total = float(w.sum())
    if total <= 0.0:
        return None
    inside = (np.abs(e) <= tol) & (w > 0)
    conformity = 100.0 * float(w[inside].sum()) / total
    out_rms = _rms(_deadzone(e, tol), w)
    zones = []
    for lo_z, hi_z, _label in ZONE_BANDS:
        m = (centers >= lo_z) & (centers < hi_z) & (w > 0)
        zones.append(round(float(_weighted_mean(e[m], w[m])), 2) if m.any()
                     and w[m].sum() > 0 else None)
    return {"conformity": round(conformity, 1),
            "out_of_zone_rms": round(out_rms, 3),
            "zones": zones}


def _same_range(a: Union[Analysis, Spectrum], b: Union[Analysis, Spectrum]) -> bool:
    """Plages d'analyse compatibles (C2 conservé, assoupli par B4).

    Deux analyses **sans plage** (modes ``energy`` / ``loud`` / ``median``) sont
    comparables. Deux **plages explicites** le sont si elles couvrent la même
    durée : l'utilisateur a choisi les deux passages, et l'interface affiche en
    permanence la portion réellement mesurée. Une plage contre l'absence de
    plage reste refusée — même règle qu'avant, aucune fenêtre d'analyse
    n'est comparée à un fichier entier.
    """
    ra, rb = tuple(a.range_s or ()), tuple(b.range_s or ())
    if ra == rb:
        return True
    if not ra or not rb:
        return False
    # comparaison à 0,1 s : c'est le pas de saisie des portions (B4)
    return round((ra[1] - ra[0]), 1) == round((rb[1] - rb[0]), 1)


def compute_eq(a: Analysis, b: Union[Analysis, Spectrum], *, ratio: int = 12,
               max_filters: Optional[int] = None, target_rms: Optional[float] = None,
               seed: Optional[Sequence[dict]] = None,
               optimize: bool = True,
               profile: str = DEFAULT_PROFILE,
               strength: float = 1.0) -> dict:
    """Calcule l'égalisation reliant le morceau ``A`` à la référence ``B``.

    * ``seed`` fourni + ``optimize=False`` : simple évaluation des filtres donnés ;
    * ``seed`` fourni + ``optimize=True`` : raffinement des paramètres (structure fixe) ;
    * sinon : recherche complète de structure ;
    * ``profile`` : ``legacy`` / ``doux`` / ``standard`` / ``précis`` (voir
      ``PROFILES``) ; A et B doivent avoir le **même mode** d'analyse et, pour
      une plage explicite, la **même durée de plage**, sinon refus explicite.
    * ``strength`` ∈ [0, 1] : part de l'écart réellement corrigée. La cible
      effective est ``A + force·(B − A)`` (après alignement de niveau) ; elle est
      appliquée **avant** la résolution, jamais en multipliant les gains finaux.
    * ``B`` : une ``Analysis`` (référence déposée) **ou** une ``Spectrum``
      (cible enregistrée de la bibliothèque, B3) — mêmes attributs lus par le
      moteur, la tolérance vient alors de ``sigma_intra`` + ``sigma_inter``.

    Logique de recherche — « coût actif aligné sur le régime » (C2/C3)
    ------------------------------------------------------------------
    Ce qui la fait fonctionner, pourquoi, et les constantes qui la pilotent :

    1. **Deux régimes de coût.** ``zone_cost`` = RMS du résidu **au-delà** de
       la tolérance (zone morte : un écart dans la tolérance ne coûte rien,
       seul compte ce qui en sort) ; ``raw_cost`` = RMS brut, celui que
       ``target_rms`` mesure. La recherche cherche à baisser le **régime
       actif** : la zone tant qu'il en reste, le brut ensuite. Constantes :
       ``ZONE_EPS`` (0,05 dB = « toutes les bandes dans la zone ») et
       ``p["min_improve"]`` (``MIN_IMPROVE_ZONE`` = 0,15 dB hors legacy,
       ``MIN_GLOBAL_IMPROVE`` = 0,10 dB en legacy).

    2. **Bascule à ``max(ZONE_EPS, min_improve)``.** Sous ce seuil, aucun
       geste ne peut plus réduire la zone de ``min_improve`` : on optimise
       alors le brut. Sans cette règle, la zone en dessous de ``min_improve``
       est une « zone morte » où rien n'est acceptable ni par l'un ni par
       l'autre — la recherche s'y figerait. La bascule rejoue ``shelf_pass()``
       (les pentes redeviennent pertinentes dans le coût brut).

    3. **Coût figé avant le geste.** L'amélioration ``before − after`` d'un
       candidat est mesurée sur le régime qui était actif **avant** le geste
       (continuité : un geste accepté en régime zone reste jugé en régime zone
       même si le régime bascule pendant son raffinement).

    4. **Repli sur le geste simple.** Chaque candidat est essayé en deux
       variantes : raffiné par le solveur (fenêtre ``FREQ_WINDOW_OCT`` =
       0,5 octave autour de la position d'acceptation — un geste posé à
       500 Hz n'a pas le droit de dériver jusqu'à 1,7 kHz), puis structure
       complète au gain des moindres carrés. Si le raffinement échoue aux
       critères (amélioration minimale ``p["min_improve"]``, moitié des
       **blocs de A face au B global** — ``needed_segments``, ``C4`` — avec
       ``MIN_SEGMENT_IMPROVE`` et plafond d'aggravation ``BLOCK_WORSEN_DB``
       = 0,3 dB sur aucun bloc), le geste simple est évalué : le raffinement
       ne doit jamais dégrader la généralisation d'un geste qui marchait.

    5. **Garde-fous.** Anti-doublon ``NEARBY_OCT`` (0,4 octave) au classement,
       à l'acceptation, à la fusion et au raffinement final (annulé si dérive) ;
       plafond de renforcement ``BOOST_CAP_DB`` (+3 dB) pénalisé **dans le
       coût** (poids ``CAP_WEIGHT``) là où ``w_info`` de A est nul, sur la
       grille de travail **et** sur les bandes d'affichage vides au-delà ;
       classement des candidats pénalisé en ``Q_BUCKET_DB`` (0,15 dB par
       octave de Q) pour que le Q le plus bas passe à coût voisin.

    6. **Élagage arrière.** En fin de recherche, après la fusion : le gain
       marginal de chaque filtre est mesuré par ablation (coût complet avec,
       coût complet sans) sur le régime actif figé ; le filtre au gain
       marginal le plus faible est retiré s'il est sous
       ``p["min_improve"]`` (0,15 dB en standard — le seuil d'ajout, aucun
       nouveau seuil), et on recommence jusqu'à ce qu'aucun filtre ne soit
       sous le seuil. Les filtres restants sont réajustés, puis l'opération
       est répétée jusqu'à stabilité (le raffinement peut faire dériver les
       marges). Si au moins 3 filtres sont à la borne de gain, ou si la
       recherche est épuisée sans cible avec un résiduel hors zone (au-delà
       de ``ZONE_EPS``), l'alerte ``ecart_non_corrigeable`` signale que
       l'écart n'est pas d'EQ.
    """
    if profile not in PROFILES:
        raise ValueError(f"Profil inconnu : {profile!r} (attendu : {', '.join(PROFILES)}).")
    p = PROFILES[profile]
    legacy = profile == "legacy"
    win = None if legacy else FREQ_WINDOW_OCT     # fenêtre de confiance des raffinages
    if ratio not in a.bands or ratio not in b.bands:
        raise ValueError(f"Grille {ratio} absente d'une des analyses.")
    if a.mode != b.mode or not _same_range(a, b):
        def _desc(an: Union[Analysis, Spectrum]) -> str:
            extra = f", plage {an.range_s[0]:g}–{an.range_s[1]:g} s" if an.range_s else ""
            return f"mode « {an.mode}»{extra}"
        raise ValueError("Analyses incompatibles : le morceau et la référence doivent être "
                         f"analysés avec le même mode et la même plage (deux plages "
                         f"explicites doivent couvrir la même durée) — A : {_desc(a)}, "
                         f"B : {_desc(b)}.")
    BA, BB = a.bands[ratio], b.bands[ratio]
    if not np.allclose(BA.centers, BB.centers):
        raise ValueError("Grilles de bandes incompatibles entre les deux fichiers.")

    n_max = int(p["max_filters"] if max_filters is None else max_filters)
    t_rms = float(p["target_rms"] if target_rms is None else target_rms)

    centers, lo, hi = BA.centers, BA.edges_lo, BA.edges_hi   # grille d'affichage
    ca, cb = BA.curve_db, BB.curve_db
    rate = int(a.rate)

    # ---------------------------------------------------- grille de travail (C2)
    if p["smoothing"]:
        w_centers, w_lo, w_hi = _work_grid()                # 1/6 d'octave, 39 Hz – 16,4 kHz
        ca_w = _smooth_power(BA.centers, BA.ltas_db, w_centers, p["smoothing"])
        cb_w = _smooth_power(BB.centers, BB.ltas_db, w_centers, p["smoothing"])
        sig_a = _spread_work(a, BA, w_centers, p["smoothing"])
        sig_b = _spread_work(b, BB, w_centers, p["smoothing"])
    else:                                                    # legacy : l'ancienne grille
        w_centers, w_lo, w_hi = centers, lo, hi
        ca_w, cb_w, sig_a, sig_b = ca, cb, BA.spread_db, BB.spread_db

    # ---------------------------------------------------- poids (C2)
    fmax_eff, codec_cut = F_MAX, None          # legacy : pas de plafond de coupure
    if legacy:
        w_work, frac_a, _, applicable_w = build_weights(ca_w, cb_w, sig_a, sig_b)
        w_base_w, info_a_w = None, None
        w, applicable = w_work, applicable_w
    else:
        w_work, w_base_w, info_a_w, info_b_w = build_weights_v2(
            ca_w, cb_w, sig_a, sig_b, w_centers)
        applicable_w = info_b_w > 0.0
        w, _w_base_d, _info_a_d, info_b_d = build_weights_v2(
            ca, cb, BA.spread_db / 1.35, BB.spread_db / 1.35, centers)
        frac_a = _energy_fractions(ca)
        applicable = info_b_d > 0.0
        fmax_eff, codec_cut = _codec_ceiling(centers, frac_a)

    # ---------------------------------------------------- offset : par l'énergie (C2)
    if p["offset"] == "energy":
        pa = w_work * 10.0 ** (ca_w / 10.0)
        pb = w_work * 10.0 ** (cb_w / 10.0)
        sa_, sb_ = float(pa.sum()), float(pb.sum())
        offset = 10.0 * np.log10(sa_ / sb_) if sa_ > 0.0 and sb_ > 0.0 else 0.0
    else:                                                     # legacy : moyenne pondérée
        offset = _weighted_mean(ca_w - cb_w, w_work)

    gap_w = np.where(applicable_w, (ca_w - cb_w) - offset, 0.0)   # grille de travail
    strength = float(min(1.0, max(0.0, strength)))
    corr_w = -gap_w * strength
    gap = np.where(applicable, (ca - cb) - offset, 0.0)           # grille d'affichage
    correction = -gap * strength

    # tolérance de la référence (C2) : sigma_B = (P75 − P25)/1,35 lissé
    tol = np.clip(sig_b, p["tol"][0], p["tol"][1]) if p["tol"] else None
    # Seuil de bascule des régimes : sous ``max(ZONE_EPS, min_improve)`` plus
    # aucun geste ne peut réduire la zone de ``min_improve`` — on optimise alors
    # le RMS brut (sinon zone morte où rien n'est acceptable, ni l'un ni l'autre).
    zone_switch = max(ZONE_EPS, float(p["min_improve"]))

    # ------------------------------- blocs de A face à la cible globale B (C4)
    # Le segment i de A n'a aucune correspondance temporelle avec un segment
    # de B (I4) : chaque bloc de A est comparé à la courbe **globale** de B,
    # ce qui rend le bilan insensible à l'ordre des sections de la référence.
    if legacy:
        # profil legacy : l'ancien appariement (bloc i de A vs bloc i de B)
        # et l'ancien critère (2/3 des blocs), conservés tels quels pour
        # comparaison — voir la docstring de ``PROFILES["legacy"]``.
        n_seg = max(2, min(SEGMENTS, BA.frames_db.shape[0] // 2,
                           BB.frames_db.shape[0] // 2))
        segs_a = [np.median(BA.frames_db[p], axis=0) for p in
                  np.array_split(np.arange(BA.frames_db.shape[0]), n_seg) if len(p)]
        segs_b = [np.median(BB.frames_db[p], axis=0) for p in
                  np.array_split(np.arange(BB.frames_db.shape[0]), n_seg) if len(p)]
        if p["smoothing"]:
            segs_a = [_smooth_power(BA.centers, s, w_centers, p["smoothing"])
                      for s in segs_a]
            segs_b = [_smooth_power(BB.centers, s, w_centers, p["smoothing"])
                      for s in segs_b]
        seg_gaps = []
        for sa, sb in zip(segs_a, segs_b):
            g = sa - sb
            seg_gaps.append(g - _weighted_mean(g, w_work))
        needed_segments = max(1, int(math.ceil(len(seg_gaps) * 2 / 3)))
    else:
        keep_a = _gate(a.mode, a.frame_level_db, a.frame_st_db, a.frame_time_s,
                       *((a.range_s or (None, None))))
        segs_a = _block_curves(BA.frames_db, a.frame_time_s[keep_a],
                               a.frame_power[keep_a], a.duration_s,
                               a.hop_s, a.mode)
        if p["smoothing"]:
            segs_a = [_smooth_power(BA.centers, s, w_centers, p["smoothing"])
                      for s in segs_a]
        seg_gaps = []
        for sa in segs_a:
            g = sa - cb_w                      # cible globale B, jamais un segment de B
            if strength < 1.0:                 # cible effective A + force·(B − A)
                g = (sa - ca_w) + strength * (ca_w - cb_w)
            seg_gaps.append(g - _weighted_mean(g, w_work))
        # C4 : au moins la moitié des blocs concernés doit être améliorée
        needed_segments = max(1, int(math.ceil(len(seg_gaps) / 2)))
    # coût par bloc : hors zone pour C4 (profil standard+), brut en legacy
    seg_tol = None if legacy else tol

    rms_initial = _rms(gap, w)
    span = (w_centers, w_lo, w_hi)
    cap_mask = info_a_w if (p["cap"] and info_a_w is not None) else None
    # plafond au-delà de la grille de travail (C3) : les bandes d'affichage où A
    # n'a pas d'information (ex. mur d'encodage à 16 kHz) doivent être pénalisées
    # dans le coût même si elles sortent des 39 Hz – 16,4 kHz de la grille.
    cap_pts, cap_pts_w = None, None
    if p["cap"] and not legacy:
        sig_d = 0.5 * (np.asarray(BA.spread_db) + np.asarray(BB.spread_db)) / 1.35
        fiab_d = 1.0 / (1.0 + sig_d / 12.0)                 # fiabilité seule : la
        vide_d = _info_a_d < 1.0                            # règle C3 ne décroît
        if np.any(vide_d):                                  # pas avec la perception
            cap_pts = (centers[vide_d], lo[vide_d], hi[vide_d])
            cap_pts_w = (CAP_WEIGHT
                         * fiab_d[vide_d] / max(float(fiab_d.max()), 1e-30))
    fit = _Fit(w_centers, corr_w, w_work, [], rate, span,
               tol=tol, gain_bounds=p["gain"], q_bounds=p["q"],
               lambda_g=p["lambda_g"],
               cap_mask=(cap_mask < 1.0) if cap_mask is not None else None,
               cap_w=w_base_w,
               cap_pts=cap_pts, cap_pts_w=cap_pts_w, fmax=fmax_eff)

    kinds: List[int] = []
    x = np.zeros((0, 3))
    anchor = np.zeros((0, 3))          # position d'acceptation de chaque filtre
    model = np.zeros_like(w_centers)      # réponse du modèle sur la grille de travail
    stopped = False                       # recherche terminée (satisfait ou abandon)
    search_reason: Optional[str] = None

    def zone_cost(model_w: np.ndarray) -> float:
        """RMS hors zone du modèle ``model_w`` (coût réel du problème)."""
        return _rms(_deadzone(model_w - corr_w, tol), w_work)

    def raw_cost(model_w: np.ndarray) -> float:
        """RMS brut (celui que ``target_rms`` mesure)."""
        return _rms(corr_w - model_w, w_work)

    # Règle des deux régimes (C2.5 + cible) : tant qu'il reste des bandes hors
    # zone, on optimise le hors zone ; une fois la zone respectée, on optimise
    # le RMS brut — la cible ``target_rms`` reste l'objectif tant qu'elle
    # n'est pas atteinte. ``fit_tol`` applique la même règle au solveur.

    def satisfied(x_now: np.ndarray) -> bool:
        """Cible RMS brute atteinte (la zone seule n'arrête pas la recherche)."""
        return raw_cost(fit.model(x_now)) <= t_rms

    def fit_tol(model_w: np.ndarray):
        """Tolérance confiée au solveur : la zone tant qu'il en reste, sinon le brut."""
        return tol if zone_cost(model_w) > zone_switch else None

    # ------------------------------------------------------------ structure
    if seed is not None and len(seed) == 0:
        # liste vide = aucune EQ demandée (A4-fix) : courbe plate, métriques
        # de l'original, aucune recherche. Seule l'absence de ``seed`` (ou
        # ``compute``) lance la recherche complète.
        stopped = True
        search_reason = "aucune EQ (liste de filtres vide)"
    elif seed:
        for f in seed:
            kinds.append(NAME_TO_KIND.get(str(f.get("type", "bell")), KIND_BELL))
        x = np.array([_to_x([float(f.get("freq", 1000))],
                            [float(np.clip(float(f.get("gain", 0)), p["gain"][0], p["gain"][1]))],
                            [float(np.clip(float(f.get("q", 1.0)), p["q"][0], p["q"][1]))])[0]
                      for f in seed], dtype=np.float64).reshape(-1, 3)
        fit.kinds = kinds
        if optimize and len(kinds):
            fit.tol = fit_tol(np.zeros_like(w_centers))
            x = fit.solve(x, steps=IRLS_STEPS, nfev=400, window=win)
            fit.tol = tol
        model = fit.model(x) if len(kinds) else model
        stopped = True
    else:
        d_kinds, d_freqs, d_qs, templates = _dictionary(
            w_centers, w_lo, w_hi, rate, bell_qs=p["bell_qs"], gain_bounds=p["gain"],
            fmax=fmax_eff)
        fit.kinds = kinds

        def try_candidates(order: List[int], min_improve: float, use_segments: bool) -> bool:
            """Essaie les meilleurs candidats ; accepte le premier qui généralise.

            Deux variantes sont évaluées par candidat, dans l'ordre : le geste
            **raffiné** par le solveur, puis le geste **simple** (gain des
            moindres carrés, Q du dictionnaire). Le raffinement ne doit jamais
            dégrader la généralisation du geste : sinon on garde le simple.
            """
            nonlocal x, model, kinds, anchor
            seg_before = (_segment_rms(seg_gaps, x, kinds, w_centers, w_lo, w_hi,
                                       rate, w_work, seg_tol) if use_segments else None)
            cost = zone_cost if zone_cost(model) > zone_switch else raw_cost   # coût figé
            before = cost(model)
            if os.environ.get("TM_DEBUG"):
                print(f"  try: kinds={kinds} coût={'zone' if cost is zone_cost else 'brut'} "
                      f"before={before:.3f} n_cand={len(order[:TRIES_PER_STEP])}")

            def rejected(cand: np.ndarray, why: str, idx: int) -> None:
                if os.environ.get("TM_DEBUG"):
                    print(f"    rejette ({why}) kind={int(d_kinds[idx])} "
                          f"f={d_freqs[idx]:.0f} imp={before - cost(fit.model(cand)):.3f}")

            for idx in order[:TRIES_PER_STEP]:
                kind = int(d_kinds[idx])
                gain0 = _ls_gain(corr_w, model, templates[idx], w_work, gain_bounds=p["gain"])
                x_new = _to_x([d_freqs[idx]], [gain0], [d_qs[idx]])
                cand_kinds = kinds + [kind]
                cand_x = np.vstack([x, x_new]) if len(kinds) else x_new
                cand_anchor = (np.vstack([anchor, x_new]) if len(anchor) == len(x)
                               else None)
                fit.kinds = cand_kinds
                # le solveur optimise le coût qui pilote la recherche : hors zone
                # tant qu'il en reste, RMS brut ensuite (sinon paysage plat → errance)
                fit.tol = fit_tol(model)
                refined = fit.solve(cand_x, steps=SEED_STEPS, nfev=160, window=win,
                                    anchor=cand_anchor)
                fit.tol = tol
                variants = [cand_x]                    # geste simple (structure complète)
                if not _has_duplicate(refined, cand_kinds):    # garde-fou anti-doublon
                    variants.insert(0, refined)
                chosen = None
                for cand in variants:
                    if before - cost(fit.model(cand)) < min_improve:
                        rejected(cand, f"imp < {min_improve}", idx)
                        continue
                    if use_segments:
                        seg_after = _segment_rms(seg_gaps, cand, cand_kinds, w_centers,
                                                 w_lo, w_hi, rate, w_work, seg_tol)
                        # C4 : aucun bloc ne doit être aggravé au-delà de +0,3 dB
                        if seg_tol is not None and any(
                                ra - rb > BLOCK_WORSEN_DB
                                for rb, ra in zip(seg_before, seg_after)):
                            rejected(cand, f"bloc aggravé > {BLOCK_WORSEN_DB} dB", idx)
                            continue
                        better = sum(1 for rb, ra in zip(seg_before, seg_after)
                                     if rb - ra >= MIN_SEGMENT_IMPROVE)
                        if better < needed_segments:
                            rejected(cand, f"segments {better}/{needed_segments}", idx)
                            continue
                    chosen = cand
                    break
                if chosen is None:
                    fit.kinds = kinds
                    continue
                kinds, x = cand_kinds, chosen
                fit.kinds = kinds
                model = fit.model(x)
                anchor = (np.vstack([anchor, chosen[-1:]]) if len(anchor) == len(chosen) - 1
                          else np.array(chosen, dtype=np.float64).reshape(-1, 3))
                if os.environ.get("TM_DEBUG"):
                    print(f"    ACCEPTE kind={kind} f={2.0 ** chosen[-1][0]:.0f} "
                          f"g={chosen[-1][1]:+.2f} q={math.exp(chosen[-1][2]):.2f} "
                          f"-> coût {before:.3f} -> {cost(model):.3f}")
                return True
            fit.kinds = kinds
            return False

        def ranked(model_now: np.ndarray) -> List[int]:
            # hors zone : classement sur le hors zone ; zone respectée : sur le brut
            rank_tol = tol if zone_cost(model_now) > zone_switch else None
            return _rank_candidates(corr_w - model_now, w_work, templates,
                                    d_kinds, d_freqs, d_qs,
                                    existing=list(zip(kinds, _freqs(x))),
                                    gain_bounds=p["gain"], q_pref=p["q_pref"],
                                    tol=rank_tol)

        def shelf_pass() -> bool:
            """Pente d'abord (C3.3.a) : un shelf grave puis un shelf aigu, s'ils servent."""
            placed = False
            for kind in (KIND_LOW_SHELF, KIND_HIGH_SHELF):
                order = [i for i in ranked(model) if d_kinds[i] == kind]
                if order and try_candidates(order, MIN_SHELF_IMPROVE, use_segments=True):
                    placed = True
            return placed

        def regime_of(model_w: np.ndarray) -> str:
            """« zone » tant qu'il reste du hors-zone, « brut » ensuite (cible RMS)."""
            return "zone" if zone_cost(model_w) > zone_switch else "raw"

        # déjà conforme (hors legacy) : inutile de chercher un geste
        if not legacy and satisfied(np.zeros((0, 3))):
            stopped = True

        regime = regime_of(model)
        if not stopped:
            shelf_pass()                               # shelves : grave puis aigu

        # cloches, jusqu'à la cible, au budget ou à l'épuisement des gestes
        while not stopped and len(kinds) < n_max:
            if regime_of(model) != regime:             # bascule zone → brut :
                regime = regime_of(model)              # les pentes redeviennent
                if shelf_pass() and satisfied(x):      # pertinentes dans le coût brut
                    stopped = True
                    break
            order = [i for i in ranked(model) if d_kinds[i] == KIND_BELL]
            if not order or not try_candidates(order, p["min_improve"], use_segments=True):
                search_reason = p["stuck_reason"]
                stopped = True
                break
            if satisfied(x):
                stopped = True

    # ------------------------------------------------------------ fusion + élagage + raffinement
    if len(kinds) and (not seed or optimize):
        fit.kinds = kinds
        if not seed and len(kinds) >= 2:
            cost_m = zone_cost if zone_cost(model) > zone_switch else raw_cost
            rms_before_merge = cost_m(model)
            merged_kinds, x_merged = _merge(kinds, x, gain_bounds=p["gain"], q_bounds=p["q"])
            if len(merged_kinds) < len(kinds):
                fit.kinds = merged_kinds
                fit.tol = fit_tol(model)
                x_try = fit.solve(x_merged, steps=IRLS_STEPS, nfev=400, window=win,
                                  anchor=(anchor if len(anchor) == len(x_merged) else None))
                fit.tol = tol
                # le raffinement ne doit pas faire converger deux filtres l'un
                # vers l'autre : sinon on garde la structure d'avant fusion
                if (not _has_duplicate(x_try, merged_kinds)
                        and cost_m(fit.model(x_try)) <= rms_before_merge + 0.02):
                    kinds, x = merged_kinds, x_try
                    model = fit.model(x)
                    anchor = np.array(x, dtype=np.float64).reshape(-1, 3)   # ré-ancrage
                fit.kinds = kinds

        # ---------------------------------------------------- élagage arrière (C3)
        # Fin de recherche : le gain marginal de chaque filtre est mesuré par
        # ablation (coût complet avec, coût complet sans) sur le régime actif
        # figé ; le plus faible est retiré s'il est sous ``p["min_improve"]``
        # (0,15 dB en standard — le seuil d'ajout, aucun nouveau seuil), et on
        # recommence jusqu'à ce qu'aucun filtre ne soit sous le seuil. Les
        # filtres restants sont réajustés, puis l'opération est répétée jusqu'à
        # stabilité : le raffinement peut faire dériver les marges.
        def _elagage() -> int:
            """Retire les filtres sous le seuil d'ablation ; nombre de retraits."""
            nonlocal x, model, kinds, anchor
            n_retires = 0
            if not len(kinds):
                return 0
            cost_p = zone_cost if zone_cost(model) > zone_switch else raw_cost
            while len(kinds) >= 1:
                base = cost_p(model)
                i_min, g_min = -1, float("inf")
                for i in range(len(kinds)):
                    fit.kinds = kinds[:i] + kinds[i + 1:]
                    x_sub = (np.vstack([x[:i], x[i + 1:]]) if len(x) > 1
                             else np.zeros((0, 3)))
                    g = cost_p(fit.model(x_sub)) - base
                    if g < g_min:
                        i_min, g_min = i, g
                fit.kinds = kinds
                if g_min >= p["min_improve"]:
                    break
                if os.environ.get("TM_DEBUG"):
                    print(f"  ÉLAGE kind={kinds[i_min]} f={2.0 ** x[i_min][0]:.0f} "
                          f"g={x[i_min][1]:+.2f} marginal={g_min:.3f} "
                          f"< {p['min_improve']}")
                kinds = kinds[:i_min] + kinds[i_min + 1:]
                x = (np.vstack([x[:i_min], x[i_min + 1:]]) if len(x) > 1
                     else np.zeros((0, 3)))
                fit.kinds = kinds
                model = fit.model(x)
                anchor = np.array(x, dtype=np.float64).reshape(-1, 3)       # ré-ancrage
                n_retires += 1
            return n_retires

        def _raffiner() -> None:
            """Réajuste les filtres restants (fenêtre autour de la position d'acceptation)."""
            nonlocal x, model, anchor
            fit.tol = fit_tol(model)
            x_prev = x
            x = fit.solve(x, steps=IRLS_STEPS, nfev=600, window=win,
                          anchor=(anchor if len(anchor) == len(x) else None))
            fit.tol = tol
            if _has_duplicate(x, kinds):        # dérive du raffinement : on annule
                x = x_prev
            model = fit.model(x)
            anchor = np.array(x, dtype=np.float64).reshape(-1, 3)           # ré-ancrage

        if not seed:
            _elagage()                          # élagage en fin de recherche
            if len(kinds):
                _raffiner()                     # réajustement des filtres restants
                while _elagage() and len(kinds):     # stabilité : le raffinement
                    _raffiner()                       # peut faire dériver les marges
        else:                                   # structure fournie : raffinement seul
            fit.tol = fit_tol(model)
            x_prev = x
            x = fit.solve(x, steps=IRLS_STEPS, nfev=600, window=win,
                          anchor=(anchor if len(anchor) == len(x) else None))
            fit.tol = tol
            if _has_duplicate(x, kinds):        # dérive du raffinement : on annule
                x = x_prev
            model = fit.model(x)

    # ------------------------------------------------------------ modèle d'affichage
    model_d = (band_response_db(x, kinds, centers, lo, hi, rate) if len(kinds)
               else np.zeros_like(centers))
    zone_final = zone_cost(model)
    residual = correction - model_d           # écart restant après correction (affichage)
    rms_final = _rms(residual, w)

    # ------------------------------------------------------------ raison + objectif
    if seed and not optimize:
        # évaluation de filtres fournis à la main : on dit ce qu'on a fait
        target_met, reason = rms_final <= t_rms, "paramètres manuels"
    elif rms_final <= t_rms:
        target_met, reason = True, "cible atteinte"
    elif zone_final <= ZONE_EPS:
        target_met, reason = True, "dans la zone de tolérance"
    elif seed:
        target_met, reason = False, "raffinement des paramètres : écart résiduel"
    elif len(kinds) >= n_max:
        target_met, reason = False, p["budget_reason"].format(n=n_max)
    elif search_reason:
        target_met, reason = False, search_reason
    else:
        target_met, reason = False, p["stuck_reason"]

    # ------------------------------------------------------------ segments (bilan)
    seg_before = _segment_rms(seg_gaps, np.zeros((0, 3)), [], w_centers, w_lo, w_hi,
                              rate, w_work, seg_tol)
    seg_after = _segment_rms(seg_gaps, x, kinds, w_centers, w_lo, w_hi, rate, w_work,
                             seg_tol)

    # ------------------------------------------------------------ courbes d'affichage
    eq_curve = model_d                      # réponse de l'EQ sur les bandes
    theo = ca - offset + model_d            # A corrigé (théorique)
    resid_out = np.where(applicable, theo - cb, 0.0)
    match = 100.0 * (1.0 - rms_final / rms_initial) if rms_initial > 1e-6 else 100.0

    f_list, g_list, q_list = (_from_x(x) if len(kinds) else
                              (np.array([]), np.array([]), np.array([])))
    filters = [{"i": i + 1, "type": KIND_NAMES[k], "type_label": KIND_LABELS[k],
                "freq": float(f), "gain": float(g), "q": float(qv)}
               for i, (k, f, g, qv) in enumerate(zip(kinds, f_list, g_list, q_list))]

    warnings = _warnings(filters, correction, centers, frac_a, target_met,
                         rms_final, reason, n_max, applicable,
                         target_rms=t_rms, profile=profile,
                         zone_final=zone_final, codec_cut=codec_cut,
                         strength=strength)
    # indicateurs (B2) : seulement si le timbre est dans la zone — sinon
    # l'écart d'EQ reste le message principal
    in_zone = bool(target_met) or (zone_final is not None and zone_final <= ZONE_EPS)
    warnings = warnings + _indicator_warnings(a, b, in_zone)

    # -------------------------------------------- métrique honnête (C5)
    # Conformité à la zone, RMS hors zone et écart par zone, avant/après.
    # ``match`` est conservé pour l'API mais marqué obsolète.
    tol_d = (np.clip(np.asarray(BB.spread_db, dtype=np.float64) / 1.35,
                     p["tol"][0], p["tol"][1]) if p["tol"] else None)
    before_m = _zone_metrics(gap, tol_d, w, centers)
    after_m = _zone_metrics(resid_out, tol_d, w, centers)

    result = {
        "ratio": ratio,
        "label": BA.label,
        "rate": rate,
        "profile": profile,
        "strength": round(strength, 3),
        "mode": a.mode,
        "range": list(a.range_s) if a.range_s else None,
        "centers": _round(centers), "lo": _round(lo), "hi": _round(hi),
        "offset_db": round(offset, 3),
        "a_curve": _round(ca), "b_curve": _round(cb),
        "gap": _round(gap), "correction": _round(correction), "weights": _round(w, 4),
        "tolerance": _round(tol_d) if tol_d is not None else None,
        "eq_curve": _round(eq_curve), "theo": _round(theo), "residual": _round(resid_out),
        "filters": filters,
        # indicateurs de diagnostic (B2) des deux fichiers, jamais utilisés
        # par le solveur — affichés pour expliquer ce qu'une EQ ne corrige pas
        "extras": {"a": dict(a.extras or {}), "b": dict(b.extras or {})},
        "segments": {"count": len(seg_gaps), "needed": needed_segments,
                     "rms_before": [round(v, 3) for v in seg_before],
                     "rms_after": [round(v, 3) for v in seg_after]},
        "stats": {"rms_initial": round(rms_initial, 3), "rms_final": round(rms_final, 3),
                  "match": round(match, 1),
                  "match_note": "Champ obsolète. Utiliser conformity_after / "
                                "out_of_zone_rms_after",
                  "conformity_before": before_m["conformity"] if before_m else None,
                  "conformity_after": after_m["conformity"] if after_m else None,
                  "out_of_zone_rms_before": before_m["out_of_zone_rms"] if before_m else None,
                  "out_of_zone_rms_after": after_m["out_of_zone_rms"] if after_m else None,
                  "zones_before": before_m["zones"] if before_m else None,
                  "zones_after": after_m["zones"] if after_m else None,
                  "zone_labels": [z[2] for z in ZONE_BANDS],
                  "n_filters": len(filters),
                  "target_met": bool(target_met), "target_rms": t_rms,
                  "max_filters": n_max, "reason": reason},
        "warnings": warnings,
        "verify": None,
    }
    # lecture « en mots » (B6) : déterministe, à partir du résultat lui-même
    result["advice"] = build_advice(result, a)
    return result


def _ls_gain(correction, model, template, w,
             gain_bounds: Tuple[float, float] = (GAIN_MIN, GAIN_MAX)) -> float:
    """Gain optimal (en dB) d'un candidat modèle ~ gain/6 × template."""
    e = correction - model
    den = float(np.sum(w * template ** 2))
    if den <= 1e-12:
        return 0.0
    return float(np.clip(6.0 * np.sum(w * e * template) / den,
                         gain_bounds[0], gain_bounds[1]))


def _freqs(x: np.ndarray) -> np.ndarray:
    if len(x) == 0:
        return np.array([])
    return 2.0 ** np.asarray(x)[:, 0]


def _merge(kinds: List[int], x: np.ndarray,
           gain_bounds: Tuple[float, float] = (GAIN_MIN, GAIN_MAX),
           q_bounds: Tuple[float, float] = (Q_MIN, Q_MAX)) -> Tuple[List[int], np.ndarray]:
    """Fusionne deux filtres de même type, de même signe, à moins d'un demi-octave."""
    k_out = list(kinds)
    x_out = [row for row in np.asarray(x, dtype=np.float64).reshape(-1, 3)]
    changed = True
    while changed:
        changed = False
        for i in range(len(x_out)):
            for j in range(i + 1, len(x_out)):
                fi, gi, qi = _from_x(x_out[i][None, :])
                fj, gj, qj = _from_x(x_out[j][None, :])
                if k_out[i] != k_out[j]:
                    continue
                if np.sign(gi[0]) != np.sign(gj[0]) or abs(gi[0]) < 1e-6:
                    continue
                if abs(np.log2(fi[0] / fj[0])) >= NEARBY_OCT:
                    continue
                f = float(np.sqrt(fi[0] * fj[0]))
                g = float(gi[0] + gj[0])
                q = float(min(qi[0], qj[0]))
                x_out[i] = _to_x([f], [np.clip(g, gain_bounds[0], gain_bounds[1])],
                                 [np.clip(q, q_bounds[0], q_bounds[1])])[0]
                del x_out[j], k_out[j]
                changed = True
                break
            if changed:
                break
    return k_out, np.array(x_out, dtype=np.float64).reshape(-1, 3)


# ---------------------------------------------------- indicateurs de diagnostic (B2)
# Seuils de départ (propositions, à régler sur de vrais morceaux) : écart
# minimal A–B pour signaler un indicateur qui n'est pas d'EQ. Ces valeurs ne
# servent jamais au solveur — diagnostic seulement.
EXTRA_MIN_DELTA = {"psr_db": 2.0, "lra_db": 3.0, "crest_low_db": 2.0,
                   "corr_lr": 0.15, "side_mid_db": 3.0}
# Libellé, unité, décimales et contrôle à effectuer lorsque l'écart est significatif.
EXTRA_TEXT = {
    "psr_db": ("PSR", " dB", 1, "Comparez la dynamique des attaques."),
    "lra_db": ("LRA", " dB", 1, "Comparez les niveaux des passages forts et faibles."),
    "crest_low_db": ("Facteur de crête des graves", " dB", 1, "Contrôlez les transitoires du grave."),
    "corr_lr": ("Corrélation gauche/droite", "", 2, "Vérifiez la compatibilité mono."),
    "side_mid_db": ("Rapport Side/Mid", " dB", 1, "Comparez la largeur stéréo."),
}


def _indicator_warnings(a: "Analysis", b: "Analysis", in_zone: bool) -> List[dict]:
    """Écarts d'indicateurs entre A et B, seulement s'ils sont **hors EQ** (B2).

    Les indicateurs (crête des graves, PSR, LRA, corrélation L/R, Side/Mid)
    ne sont jamais corrigés par l'égalisation : on ne les signale que si le
    timbre est « dans la zone » — sinon l'alerte noierait l'écart principal.
    """
    if not in_zone:
        return []
    ea = getattr(a, "extras", None) or {}
    eb = getattr(b, "extras", None) or {}
    out: List[dict] = []
    for key, min_delta in EXTRA_MIN_DELTA.items():
        va, vb = ea.get(key), eb.get(key)
        if va is None or vb is None:
            continue                                   # mono ou mesure indisponible
        delta = float(va) - float(vb)
        if abs(delta) < min_delta:
            continue
        label, unit, dec, check = EXTRA_TEXT[key]
        value = f"{delta:+.{dec}f}".replace(".", ",") + unit
        out.append({"kind": "indicateur", "indicator": key,
                    "delta": round(delta, 2),
                    "message": f"{label} de A par rapport à B ({value}). {check}"})
    return out


def _warnings(filters, correction, centers, frac_a, target_met, rms_final,
              reason, max_filters, applicable=None,
              target_rms: float = TARGET_RMS_DB,
              profile: str = DEFAULT_PROFILE,
              zone_final: Optional[float] = None,
              codec_cut: Optional[float] = None,
              strength: float = 1.0) -> List[dict]:
    out: List[dict] = []
    if strength < 0.999:
        out.append({"kind": "correction_partielle",
                    "message": (f"La force est réglée à {strength * 100:.0f} %. "
                                "Une partie de l’écart avec la référence est conservée.")})
    if codec_cut is not None:
        out.append({"kind": "coupure_codec", "freq": round(float(codec_cut), 1),
                    "message": (f"Le signal de A chute au-dessus de {_hz(codec_cut)}. "
                                "Le calcul exclut les fréquences proches de cette coupure et au-delà.")})
    for i, f in enumerate(filters):
        if abs(f["gain"]) >= GAIN_WARN_DB:
            out.append({"kind": "gain_eleve", "freq": round(f["freq"], 1),
                        "message": (f"Le filtre {i + 1} applique {f['gain']:+.1f} dB à "
                                    f"{_hz(f['freq'])}. Vérifiez cette bande en écoute isolée.")})
    for lo_f, hi_f, need in _info_gaps(correction, centers, frac_a):
        if profile != "legacy":
            msg = (f"Non corrigé de {_hz(float(lo_f))} à {_hz(float(hi_f))}. "
                   f"Le signal est trop faible pour ajouter {need:+.1f} dB sans accentuer le bruit.")
        else:
            msg = (f"De {_hz(float(lo_f))} à {_hz(float(hi_f))}, le renforcement demandé "
                   f"({need:+.1f} dB) risque d’accentuer le bruit de fond.")
        out.append({"kind": "info_absente", "freq": round(float(hi_f), 1), "message": msg})
    if applicable is not None and not bool(np.all(applicable)):
        for lo_f, hi_f in _runs(~np.asarray(applicable), centers)[:4]:
            out.append({"kind": "reference_sans_info", "freq": round(float(hi_f), 1),
                        "message": (f"De {_hz(float(lo_f))} à {_hz(float(hi_f))}, le signal de B "
                                    "est absent ou sous le seuil de détection. Vérifiez la coupure de la référence.")})
    if not target_met:
        goal = f" pour une cible de {target_rms:g} dB" if profile == "legacy" else ""
        out.append({"kind": "cible_non_atteinte",
                    "message": f"Écart résiduel estimé à {rms_final:.2f} dB RMS{goal} ({reason})."})
    if len(filters) >= max_filters:
        out.append({"kind": "limite_filtres",
                    "message": f"Les {max_filters} filtres du profil sont utilisés."})
    # écart non corrigeable (C3) : au moins 3 filtres à la borne du gain, ou
    # recherche épuisée sans cible avec un résidu hors zone encore élevé — dans
    # les deux cas l'écart n'est pas un problème d'EQ mais d'arrangement, de
    # tessiture ou de source. Seuils existants : ZONE_EPS, gain du profil.
    gain_hi = PROFILES.get(profile, PROFILES[DEFAULT_PROFILE])["gain"][1]
    a_borne = sum(1 for f in filters if abs(f["gain"]) >= gain_hi - 1e-6)
    hors_zone = (zone_final is not None and zone_final > ZONE_EPS)
    if a_borne >= 3 or (not target_met and hors_zone):
        detail = (f"{a_borne} filtres sur {len(filters)} au gain maximal"
                  if a_borne >= 3 else
                  f"écart hors tolérance de {zone_final:.2f} dB")
        out.append({"kind": "ecart_non_corrigeable",
                    "message": (f"Le profil autorise ±{gain_hi:g} dB par filtre ({detail}). "
                                "Vérifiez l’arrangement, la tessiture et le choix de la référence.")})
    return out


def _codec_ceiling(centers, frac_a) -> Tuple[float, Optional[float]]:
    """Plafond de fréquence des filtres : la coupure de A (codec, passe-bas).

    La coupure est la plus haute bande où A a de l'énergie (``INFO_FLOOR``) ;
    elle n'existe que si elle tombe sous 18 kHz. Aucun filtre ne se place à
    moins de ``CODEC_MARGIN_OCT`` sous cette coupure, ni sous 4 kHz.
    Retourne ``(fréquence max d'un filtre, coupure détectée ou None)``.
    """
    c = np.asarray(centers, dtype=np.float64)
    ok = np.flatnonzero(np.asarray(frac_a, dtype=np.float64) >= INFO_FLOOR)
    if ok.size == 0:
        return F_MAX, None
    cut = float(c[int(ok[-1])])
    if cut >= 18000.0:
        return F_MAX, None
    return max(cut / 2.0 ** CODEC_MARGIN_OCT, CODEC_FMAX_FLOOR), cut


def _hz(f: float) -> str:
    return f"{f / 1000:.1f} kHz".replace(".", ",") if f >= 1000 else f"{f:.0f} Hz"


def _runs(mask, centers) -> List[Tuple[float, float]]:
    """Zones contiguës d'un masque de bandes : (fréquence basse, fréquence haute)."""
    c = np.asarray(centers, dtype=np.float64)
    idx = np.flatnonzero(np.asarray(mask, dtype=bool))
    out: List[Tuple[float, float]] = []
    if idx.size == 0:
        return out
    start = prev = int(idx[0])
    for i in idx[1:]:
        i = int(i)
        if i == prev + 1:
            prev = i
            continue
        out.append((float(c[start]), float(c[prev])))
        start = prev = i
    out.append((float(c[start]), float(c[prev])))
    return out


def _info_gaps(correction, centers, frac_a) -> List[Tuple[float, float, float]]:
    """Zones continues où un renforcement demandé tombe sur une bande vide du morceau.

    Retourne ``(fréq_basse, fréq_haute, renforcement_max)`` — un seul message
    par zone plutôt qu'un message par bande.
    """
    c = np.asarray(centers, dtype=np.float64)
    corr = np.asarray(correction, dtype=np.float64)
    mask = (corr >= GAP_INFO_DB) & (np.asarray(frac_a, dtype=np.float64) < INFO_FLOOR)
    idx = np.flatnonzero(mask)
    out: List[Tuple[float, float, float]] = []
    if idx.size == 0:
        return out
    start = prev = int(idx[0])
    for i in idx[1:]:
        i = int(i)
        if i == prev + 1:
            prev = i
            continue
        out.append((float(c[start]), float(c[prev]), float(corr[start:prev + 1].max())))
        start = prev = i
    out.append((float(c[start]), float(c[prev]), float(corr[start:prev + 1].max())))
    return out


def _round(arr, digits: int = 3):
    return [round(float(v), digits) for v in np.asarray(arr)]


# ------------------------------------------------------------------ vérification
def verification(eq: dict, corrected: Analysis) -> dict:
    """Écart **réel** entre le morceau effectivement filtré et la référence.

    C'est le contrôle qui ne se contente pas des mathématiques : la courbe
    provient d'une nouvelle analyse du fichier réellement corrigé.
    """
    ratio = int(eq["ratio"])
    if ratio not in corrected.bands:
        raise ValueError(f"Grille {ratio} absente de l'analyse corrigée.")
    if eq.get("mode") and corrected.mode != eq["mode"]:
        raise ValueError("Analyse du fichier corrigé incohérente : le mode d'agrégation "
                         f"({corrected.mode!r}) diffère de celui de l'analyse d'origine "
                         f"({eq['mode']!r}) — la vérification doit réanalyser avec le même mode.")
    if tuple(eq.get("range") or ()) != tuple(corrected.range_s or ()):
        raise ValueError("Analyse du fichier corrigé incohérente : la plage temporelle "
                         "diffère de celle de l'analyse d'origine — la vérification doit "
                         "réanalyser avec la même plage.")
    cb = np.asarray(eq["b_curve"], dtype=np.float64)
    w = np.asarray(eq["weights"], dtype=np.float64)
    cc = corrected.bands[ratio].curve_db
    if len(cc) != len(cb):
        raise ValueError("Grilles incompatibles entre la référence et le corrigé.")
    raw = cc - cb
    res = raw - _weighted_mean(raw, w)          # indépendant du niveau
    res = np.where(w > 0, res, 0.0)             # zone sans cible : non mesurée
    rms_res = _rms(res, w)
    rms0 = float(eq["stats"]["rms_initial"])
    match = 100.0 * (1.0 - rms_res / rms0) if rms0 > 1e-6 else 100.0
    # métrique honnête (C5) : recalculée sur le fichier réellement filtré,
    # avec la même tolérance et les mêmes bandes que le calcul théorique
    tol = (np.asarray(eq["tolerance"], dtype=np.float64)
           if eq.get("tolerance") is not None else None)
    met = _zone_metrics(res, tol, w, np.asarray(eq["centers"], dtype=np.float64))
    st = eq.get("stats", {})
    return {"residual": _round(res), "rms_initial": round(rms0, 3),
            "rms_residual": round(rms_res, 3), "match": round(match, 1),
            "match_note": "obsolète (C5) : voir conformity / out_of_zone_rms",
            "conformity": met["conformity"] if met else None,
            "out_of_zone_rms": met["out_of_zone_rms"] if met else None,
            "zones": met["zones"] if met else None,
            "conformity_before": st.get("conformity_before"),
            "out_of_zone_rms_before": st.get("out_of_zone_rms_before"),
            "zones_before": st.get("zones_before"),
            "ratio": ratio}


# ------------------------------------------------------------------ évaluation manuelle
def evaluate_filters(a: Analysis, b: Union[Analysis, Spectrum], filters: Sequence[dict],
                     ratio: int = 12, profile: str = DEFAULT_PROFILE) -> dict:
    """Reconstruit courbes et statistiques pour des filtres fournis à la main."""
    base = compute_eq(a, b, ratio=ratio, seed=filters, optimize=False, profile=profile)
    return base
