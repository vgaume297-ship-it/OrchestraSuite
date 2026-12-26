"""Lecture « en mots » du calcul (B6) — déterministe, aucun LLM.

Traduit ce que le moteur a mesuré en quelques phrases lisibles : les quatre
zones de fréquences, les écarts trop grands pour une EQ, l'instabilité d'une
bande entre les sections du morceau, puis le rappel de placement. Rien n'est
recalculé ici : on ne fait que **raconter** les grandeurs déjà produites par
``eq.compute_eq`` et par l'analyse de A.

Seuils (rapport B6, **inchangés**) :

* ``GAP_LIMIT_DB = 6`` — un écart de plus de 6 dB entre deux bandes va au-delà
  de ce qu'une EQ de ±6 dB peut corriger ;
* ``SPREAD_LIMIT_DB = 5`` — une bande qui varie de 5 dB ou plus entre les
  sections de A ne sera traitée qu'en moyenne par une EQ fixe.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np

# ZONE_BANDS vit dans ``eq`` — import tardif dans ``_zone_phrases`` pour ne
# pas créer de cycle (``eq`` importe ``build_advice``).

GAP_LIMIT_DB = 6.0           # rapport B6 : écart > 6 dB hors ±6 dB
SPREAD_LIMIT_DB = 5.0        # rapport B6 : variation inter-sections ≥ 5 dB
MAX_RUNS = 3                 # au plus 3 messages par type (pas de mur de texte)

PLACEMENT = ("Placez l’égaliseur avant le limiteur final. Mesurez à nouveau le fichier exporté.")


def build_advice(eq: Dict[str, Any], a: Any = None) -> List[Dict[str, str]]:
    """Phrases « en mots » à partir du résultat ``eq`` et de l'analyse de A.

    Retourne une liste de ``{"kind", "message"}`` — ``kind`` vaut ``zone``,
    ``ecart``, ``variation`` ou ``placement``. Fonction pure : deux appels sur
    le même calcul rendent exactement les mêmes phrases.
    """
    out: List[Dict[str, str]] = []
    centers = np.asarray(eq.get("centers") or [], dtype=float)
    gap = np.asarray(eq.get("gap") or [], dtype=float)
    w = np.asarray(eq.get("weights") or [], dtype=float)
    ok = centers.size and centers.size == gap.size == w.size

    out.extend(_zone_phrases(eq, centers, gap, w) if ok else [])
    out.extend(_gap_phrases(centers, gap, w) if ok else [])
    out.extend(_spread_phrases(eq, a, w) if ok else [])
    out.append({"kind": "placement", "message": PLACEMENT})
    return out


# ------------------------------------------------------------------ zones (C5)
def _zone_phrases(eq, centers, _gap, w) -> List[Dict[str, str]]:
    """Une phrase par zone : dans la zone, ou l'écart moyen + la correction."""
    from .eq import ZONE_BANDS

    stats = eq.get("stats") or {}
    zones = stats.get("zones_before")
    labels = stats.get("zone_labels") or [z[2] for z in ZONE_BANDS]
    tol = eq.get("tolerance")
    if not zones or tol is None:
        return []                                   # profil legacy : pas de zone
    tol_a = np.asarray(tol, dtype=float)
    filters = eq.get("filters") or []
    out: List[Dict[str, str]] = []
    for i, (lo_f, hi_f, _name) in enumerate(ZONE_BANDS):
        if i >= len(zones) or zones[i] is None:
            continue
        m = (centers >= lo_f) & (centers < hi_f) & (w > 0)
        if not m.any():
            continue                               # zone sans information
        gz = float(zones[i])
        head = f"{labels[i].capitalize()} ({_zone_span(lo_f, hi_f)})"
        # « dans la zone » : l'écart moyen reste dans la tolérance de B —
        # comparaison de deux grandeurs existantes, aucun nouveau seuil.
        tz = float(np.mean(tol_a[m]))
        if abs(gz) <= tz:
            out.append({"kind": "zone", "message": f"{head} dans la tolérance."})
            continue
        side = "au-dessus" if gz >= 0 else "en dessous"
        msg = (f"{head} à {_num(abs(gz))} dB {side} de la zone.")
        f_pick = _pick_filter(filters, lo_f, hi_f, gz)
        if f_pick is not None:
            kind = f_pick["type_label"].lower()
            if f_pick.get("type") == "bell" and float(f_pick.get("q", 1)) < 1.0:
                kind = "cloche large"          # Q < 1 : bande ouverte
            msg += (f" Filtre proposé en {kind} de {_signed(f_pick['gain'])} dB "
                    f"à {_hz(f_pick['freq'])}.")
        out.append({"kind": "zone", "message": msg})
    return out


def _pick_filter(filters, lo_f, hi_f, gz) -> Optional[dict]:
    """Filtre de la zone qui va **contre** l'écart, le plus fort d'abord."""
    want = -1.0 if gz >= 0 else 1.0
    cand = [f for f in filters
            if lo_f <= float(f.get("freq", 0.0)) < hi_f
            and np.sign(float(f.get("gain", 0.0))) == want]
    return max(cand, key=lambda f: abs(float(f["gain"]))) if cand else None


# ------------------------------------------------------------------ écarts (B6)
def _gap_phrases(centers, gap, w) -> List[Dict[str, str]]:
    """Runs où |écart| > 6 dB : au-delà de ce qu'une EQ de ±6 dB corrige."""
    mask = (np.abs(gap) > GAP_LIMIT_DB) & (w > 0)
    out: List[Dict[str, str]] = []
    for lo_f, hi_f in _runs(mask, centers)[:MAX_RUNS]:
        out.append({"kind": "ecart", "message": (
            f"Écart > {GAP_LIMIT_DB:g} dB entre {_hz(lo_f)} et {_hz(hi_f)}. "
            "Vérifiez la balance entre instruments et la prise de son.")})
    return out


# ---------------------------------------------------- instabilité de A (B6)
def _spread_phrases(eq, a, w) -> List[Dict[str, str]]:
    """Bandes de A qui varient de ≥ 5 dB entre les passages (P90 − P10)."""
    if a is None:
        return []
    band = (getattr(a, "bands", None) or {}).get(int(eq.get("ratio") or 0))
    if band is None:
        return []
    rng = np.asarray(band.range_db, dtype=float)
    centers = np.asarray(eq.get("centers") or [], dtype=float)
    if rng.size != centers.size:
        return []
    mask = (rng >= SPREAD_LIMIT_DB) & (w > 0)
    out: List[Dict[str, str]] = []
    for lo_f, hi_f, i0, i1 in _runs_idx(mask, centers)[:MAX_RUNS]:
        peak = float(rng[i0:i1 + 1].max())
        if i0 == i1:
            msg = (f"La bande {_hz(centers[i0])} varie beaucoup selon les passages "
                   f"de A (écart inter-sections de {_num(peak)} dB)")
        else:
            msg = (f"Les bandes {_hz(centers[i0])} à {_hz(centers[i1])} varient "
                   f"beaucoup selon les passages de A (écart inter-sections de "
                   f"{_num(peak)} dB)")
        out.append({"kind": "variation", "message": (
            f"{msg}. Une égalisation statique agit sur tous les passages. "
            "Si nécessaire, réglez une bande dynamique dans votre égaliseur (non calculée ici).")})
    return out


# ------------------------------------------------------------------ formatage
def _zone_span(lo_f: float, hi_f: float) -> str:
    if not np.isfinite(hi_f):
        return f"> {_hz(lo_f)}"
    if lo_f <= 0:
        return f"< {_hz(hi_f)}"
    return f"{_hz(lo_f)}–{_hz(hi_f)}"


def _hz(f: float) -> str:
    """« 420 Hz », « 1,5 kHz », « 8 kHz » — arrondi lisible, pas de float brut."""
    f = float(f)
    if f >= 1000:
        v = f / 1000.0
        s = f"{v:.1f}" if v < 10 else f"{v:.0f}"
        if s.endswith(".0"):
            s = s[:-2]
        return f"{s} kHz".replace(".", ",")
    s = f"{f:.0f}" if f >= 10 else f"{f:.1f}"
    return f"{s} Hz".replace(".", ",")


def _signed(v: float) -> str:
    return f"{float(v):+.1f}".replace(".", ",").replace("-", "−")


def _num(v: float) -> str:
    """5.0 → « 5 » ; 5.4 → « 5,4 » (jamais « 5,0 »)."""
    s = f"{float(v):.1f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


def _runs(mask, centers) -> List[tuple]:
    return [(lo, hi) for lo, hi, _i0, _i1 in _runs_idx(mask, centers)]


def _runs_idx(mask, centers):
    """Bandes contiguës vraies : ``(f_début, f_fin, i_début, i_fin)``."""
    idx = np.flatnonzero(np.asarray(mask, dtype=bool))
    out = []
    if idx.size == 0:
        return out
    start = prev = int(idx[0])
    for raw in idx[1:]:
        i = int(raw)
        if i == prev + 1:
            prev = i
            continue
        out.append((float(centers[start]), float(centers[prev]), start, prev))
        start = prev = i
    out.append((float(centers[start]), float(centers[prev]), start, prev))
    return out
