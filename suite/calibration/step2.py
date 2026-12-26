"""Étape 2 — application directe du prior de poids instrumental.

Pas de solveur, pas d'optimisation : une table de correspondance, un λ, une
formule. Le gain d'étape 2 vient s'ajouter au gain d'étape 1 (mise à niveau
LUFS) ; l'ensemble est re-plafonné pour ne pas dépasser la limite de True
Peak — en privant la cible LUFS plutôt que les ratios Korsakov (voir
`resolve_gains`).

Une étape 2 désactivée rend exactement le comportement de Balance : gain
d'étape 2 nul, écriture identique. Attention : λ = 0 seul n'y suffit PAS —
les poids marqués « estimate » suivent ``lam_estimate`` ; il faut λ = 0 ET
λ estimés = 0 (ou l'étape 2 désactivée) pour retrouver Balance.
"""

from __future__ import annotations

from typing import Dict, Iterable

from .step1 import step1_gains_for_target
from .weights import WeightResult

TRUE_PEAK_LIMIT_DB = -1.0
TOL = 1e-9
MAX_TARGET_DROP_DB = 6.0   # valeur par défaut du recul autorisé de la cible
DEFAULT_LAMBDA = 1.0       # λ du prior (1.0 = ratios Korsakov intégraux)

# Bornes du réglage λ — volontairement explicites plutôt qu'un curseur libre :
# 0 = prior éteint pour les poids chiffrés (les poids estimés suivent leur
# propre λ), 1.5 = au-delà de ce que
# la source Korsakov/Lange ose elle-même. Pas de λ négatif : il inverserait
# le sens des ratios sans aucune justification d'orchestration.
LAMBDA_MIN = 0.0
LAMBDA_MAX = 1.5

# Bornes du réglage « recul de cible » (0 = on ne recule jamais la cible,
# on plafonne directement piste par piste).
TARGET_DROP_MIN = 0.0
TARGET_DROP_MAX = 12.0

# Bornes de la limite de True Peak réglable (dBTP).
TRUE_PEAK_LIMIT_MIN = -6.0
TRUE_PEAK_LIMIT_MAX = 0.0

# ------------------------------------------------------------------ offset percussions
# Option « Atténuer les percussions bruyantes » : offset dB NÉGATIF ajouté en
# plus du gain d'étape 2, sur les seuls instruments de percussion de la table.
# Il ne modifie PAS weights.json : il est appliqué au moment du calcul, une
# seule fois, après le gain λ·10·log10(poids).

PERC_OFFSET_MIN = -12.0
PERC_OFFSET_MAX = 0.0
DEFAULT_PERC_OFFSET_DB = -3.0

# Percussions de weights.json (existantes ou estimées). Les claviers-lames
# (célesta, vibraphone) portent bien le mot « percussion » dans Koechlin, mais
# on ne les atténue pas : ce sont déjà des instruments doux.
PERC_ALL = (
    "timpani", "bass_drum", "caisse_claire", "tambour_militaire", "toms",
    "cymbals", "tam_tam", "gong", "triangle", "crotales_cymbales_antiques",
    "glockenspiel", "xylophone", "bells", "marimba", "wood_block", "claves",
    "temple_blocks", "castagnettes", "tambourine", "fouet", "congas",
    "bongos", "timbales_latines", "cowbell", "guiro", "maracas", "jawbone",
    "celesta", "vibraphone",
)
PERC_OFFSET_EXCLUDE = frozenset({"celesta", "vibraphone"})
PERC_OFFSET_KEYS = frozenset(set(PERC_ALL) - PERC_OFFSET_EXCLUDE)


def clamp_perc_offset(value, default=DEFAULT_PERC_OFFSET_DB):
    """Offset percussions borné à [PERC_OFFSET_MIN, PERC_OFFSET_MAX]."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not (v == v) or v in (float("inf"), float("-inf")):
        return float(default)
    return float(min(PERC_OFFSET_MAX, max(PERC_OFFSET_MIN, v)))


def perc_offset_applies(result) -> bool:
    """True si la piste est une percussion concernée par l'offset."""
    return result.key in PERC_OFFSET_KEYS


# ------------------------------------------------- compensation des attaques
# Option « Compenser les attaques (articulations courtes) » : à LUFS égal, une
# note courte (staccato, marcato…) a un pic bien plus haut qu'une note tenue
# et ressort à l'écoute. On baisse la piste d'une PART de son excès de crête
# par rapport à la crête du fichier de référence (true peak − LUFS, mesurés
# AVANT tout gain : la mesure est donc indépendante du gain appliqué).
# Elle s'applique à TOUS les instruments, percussions comprises (et donc
# cumulée avec leur offset ; la somme offset + correction ne dépasse jamais
# PERC_OFFSET_MIN, −12 dB), y compris les clés exemptées de l'offset
# (célesta, vibraphone). Elle ne modifie ni weights.json ni la table
# Korsakov/Lange, et ne peut QUE baisser le gain : la limite de True Peak
# reste donc respectée.

CREST_COMP_MAX_DB = 6.0            # plafond interne : jamais plus de 6 dB
CREST_COMP_AMOUNT_MIN = 0.0        # 0 % = comportement actuel
CREST_COMP_AMOUNT_MAX = 100.0
DEFAULT_CREST_COMP_AMOUNT = 50.0   # part de l'excès de crête à compenser


def clamp_crest_comp_amount(value, default=DEFAULT_CREST_COMP_AMOUNT):
    """Part de crête bornée à [0 ; 100] % ; valeur illisible → défaut."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not (v == v) or v in (float("inf"), float("-inf")):   # NaN / inf
        return float(default)
    return float(min(CREST_COMP_AMOUNT_MAX, max(CREST_COMP_AMOUNT_MIN, v)))


def crest_comp_correction(crest_db, crest_ref, amount):
    """Corrigé de crête (toujours ≤ 0) d'une piste, borné à −CREST_COMP_MAX_DB.

    S'applique à tous les instruments : percussions comprises (cumul avec leur
    offset, somme bornée à PERC_OFFSET_MIN), célesta et vibraphone compris.

    excès    = max(0, crête − crête_réf)         (crête = true peak − LUFS)
    part     = amount / 100
    correction = −min(CREST_COMP_MAX_DB, part × excès)
    """
    if crest_ref is None or crest_db is None:
        return 0.0
    try:
        c = float(crest_db)
        r = float(crest_ref)
    except (TypeError, ValueError):
        return 0.0
    if not (c == c and r == r) or c in (float("inf"), float("-inf")) or r in (float("inf"), float("-inf")):
        return 0.0
    excess = max(0.0, c - r)
    if excess <= 0.0:
        return 0.0
    part = clamp_crest_comp_amount(amount) / 100.0
    # « + 0.0 » normalise −0.0 en 0.0 : à 0 % le rapport est strictement
    # identique à celui d'une calibration sans compensation.
    return float(-min(CREST_COMP_MAX_DB, part * excess)) + 0.0


def clamp_lambda(value, default=DEFAULT_LAMBDA):
    """λ borné à [LAMBDA_MIN, LAMBDA_MAX] ; valeur illisible → défaut."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not (v == v) or v in (float("inf"), float("-inf")):   # NaN / inf
        return float(default)
    return float(min(LAMBDA_MAX, max(LAMBDA_MIN, v)))


def clamp_target_drop(value, default=MAX_TARGET_DROP_DB):
    """Seuil de recul borné à [TARGET_DROP_MIN, TARGET_DROP_MAX]."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not (v == v) or v in (float("inf"), float("-inf")):
        return float(default)
    return float(min(TARGET_DROP_MAX, max(TARGET_DROP_MIN, v)))


def step2_gain(result, enabled=True, lam=DEFAULT_LAMBDA, lam_estimate=DEFAULT_LAMBDA,
               perc_offset=False, perc_offset_db=DEFAULT_PERC_OFFSET_DB):
    """Gain appliqué d'étape 2 : λ · (10·log10(poids)) — 0 dB si désactivée.

    `lam` règle l'intensité globale du prior ; `lam_estimate` règle
    indépendamment les poids marqués « estimate » (les moins fiables).

    `perc_offset` ajoute — une seule fois, APRÈS le gain de poids — un offset
    négatif (`perc_offset_db`) aux percussions bruyantes ; il ne s'applique
    qu'avec l'étape 2 activée et jamais positif.
    """
    if not enabled:
        return 0.0
    k = lam_estimate if result.estimate else lam
    gain = float(result.gain_db) * float(k)
    if perc_offset and perc_offset_applies(result):
        gain += min(0.0, clamp_perc_offset(perc_offset_db))
    return float(gain)


def resolve_gains(
    lufs_map,
    peak_map,
    gains2,
    target,
    true_peak_limit=TRUE_PEAK_LIMIT_DB,
    max_target_drop=MAX_TARGET_DROP_DB,
):
    """Combinaison étapes 1 + 2 sous contrainte de True Peak.

    Ordre de préférence (décision de curation) :

      1. **Recul global de la cible** : on réduit d'un même montant la cible
         LUFS de l'étape 1 jusqu'à ce que la pire piste passe sous la limite.
         Tous les ratios Korsakov entre pistes sont préservés, et l'alignement
         LUFS du groupe aussi. Le recul se recalcule à chaque calibration, en
         fonction des poids réellement en jeu.
      2. **Si le recul dépasserait `max_target_drop`** (6 dB) — cas rare — on
         laisse la cible telle quelle et on plafonne piste par piste : le gain
         total est borné au True Peak **en puisant dans l'étape 1**, jamais
         dans l'étape 2 (ratio Korsakov conservé ; c'est l'alignement LUFS de
         cette piste qui est sacrifié). Le dossier concerné est listé dans
         `meta["clamped"]` pour afficher le badge d'alerte.

    Retourne (gains1, totals, meta).
    """
    gains1, capped, totals = _compute(lufs_map, peak_map, gains2, target, true_peak_limit)

    drop = 0.0
    drop_limited = False
    for _ in range(8):
        violating = [
            fid for fid in lufs_map
            if peak_map[fid] + totals[fid] > true_peak_limit + TOL
        ]
        if not violating:
            break
        # une piste déjà plafonnée au niveau de son propre True Peak ne sera
        # jamais débloquée en baissant la cible : elle relève de l'étape 2
        fixable = [fid for fid in violating if fid not in capped]
        if not fixable:
            break
        need = max(peak_map[fid] + totals[fid] - true_peak_limit for fid in fixable)
        if drop + need > max_target_drop + TOL:
            drop_limited = True
            break
        drop += need
        gains1, capped, totals = _compute(
            lufs_map, peak_map, gains2, target - drop, true_peak_limit
        )

    # Le badge ⚠ doit couvrir DEUX cas distincts :
    #   * l'étape 1 seule a dû être bornée (gain d'étape 1 réduit au True
    #     Peak) — cas le plus fréquent, sur les attaques ;
    #   * le total (ét. 1 + prior) dépasse encore → plafonnement ici.
    # Sans `capped`, le premier cas ne remonte jamais : sa piste se termine
    # exactement à la limite, donc n'est jamais « violatrice ».
    clamped = [fid for fid in lufs_map if fid in capped]
    for fid in lufs_map:
        if peak_map[fid] + totals[fid] > true_peak_limit + TOL:
            total = true_peak_limit - peak_map[fid]
            gains1[fid] = total - gains2[fid]  # on cède sur l'ét. 1, pas sur le prior
            totals[fid] = total
            if fid not in clamped:
                clamped.append(fid)

    meta = {
        "target": target - drop,
        "target_drop_db": drop,
        "drop_limited": drop_limited,
        "clamped": clamped,
        "true_peak_limit_db": true_peak_limit,
    }
    return gains1, totals, meta


def _compute(lufs_map, peak_map, gains2, target, true_peak_limit):
    """Gains d'étape 1 bornés par piste pour une cible donnée, + totaux."""
    gains1, capped = step1_gains_for_target(
        lufs_map, peak_map, target, true_peak_limit=true_peak_limit
    )
    totals = {fid: gains1[fid] + gains2[fid] for fid in lufs_map}
    return gains1, capped, totals


def summarize(results: Iterable[WeightResult]) -> Dict[str, int]:
    """Compteurs pour l'en-tête du rapport : combien de pistes par source."""
    counts = {"table": 0, "special": 0, "neutral": 0, "estimate": 0}
    for res in results:
        counts[res.family] = counts.get(res.family, 0) + 1
        if res.estimate:
            counts["estimate"] += 1
    return counts
