"""Cibles enregistrées (B3) : ``Spectrum``, cible composite et mélangeur.

Une **cible** est ce vers quoi l'on veut amener le morceau : la courbe d'une
référence déjà analysée — ou de plusieurs combinées — avec sa tolérance par
bande et ses indicateurs (B2). Elle se conserve dans ``data/targets/<id>.json``
et se réutilise d'un mix à l'autre.

``Spectrum`` est la classe commune attendue par ``compute_eq`` : elle offre au
moteur exactement ce qu'il lit côté référence (``bands``, ``mode``,
``range_s``, ``extras``), sans fenêtres temporelles — la tolérance vient de la
combinaison ``sigma_intra`` (variabilité temporelle moyenne) et
``sigma_inter`` (divergence entre les morceaux de la cible).

Deux opérations :

* ``composite(analyses, …)`` : N références → chaque spectre est normalisé à
  énergie totale 1, la courbe est la **moyenne en dB** entre morceaux ;
  ``sigma_inter`` est l'écart-type entre morceaux par bande (0 pour N = 1) et
  ``sigma_intra`` la moyenne des écarts-types temporels. Plus les références
  divergent, plus la zone de tolérance est large — c'est ce qui la justifie.
* ``blend(t1, t2, p)`` : courbe ``(1 − p)·c1 + p·c2``, variance
  ``(1 − p)σ1² + pσ2² + p(1 − p)(c1 − c2)²`` (la zone s'élargit là où les deux
  cibles divergent), extras mélangés linéairement.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .spectrum import DEFAULT_MODE, DEFAULT_RATIOS, MODES, Analysis, BandSet, band_edges

STORE_RATIO = 12            # grille de stockage : 1/12 d'octave (B3)
SCHEMA = 1                  # version du format ``data/targets/<id>.json``
Z_P25 = 0.675               # choix tel que (P75 − P25)/1,35 = σ exactement
Z_P10 = 1.2816              # P10 / P90 d'une loi normale
FLOOR_DB = -160.0           # même garde-fous que la mesure


def _empty() -> np.ndarray:
    return np.zeros(0, dtype=np.float64)


def _sigma_total(intra: np.ndarray, inter: np.ndarray) -> np.ndarray:
    """σ totale d'une cible : ``sqrt(σ_intra² + σ_inter²)`` par bande."""
    i = np.maximum(np.asarray(intra, dtype=np.float64), 0.0)
    e = np.maximum(np.asarray(inter, dtype=np.float64), 0.0)
    return np.sqrt(i * i + e * e)


def _bandset(ratio: int, lo: np.ndarray, hi: np.ndarray, curve: np.ndarray,
             ltas: np.ndarray, sigma: np.ndarray, tracks: np.ndarray) -> BandSet:
    """Construit la ``BandSet`` d'une cible : les quantiles portent la tolérance.

    Les percentiles sont posés de sorte que ``(P75 − P25)/1,35`` recouvre
    exactement ``sigma`` : le moteur retrouve la tolérance d'une analyse
    vivante sans autre conversion.
    """
    c = np.asarray(curve, dtype=np.float64)
    s = np.maximum(np.asarray(sigma, dtype=np.float64), 0.0)
    return BandSet(
        ratio=ratio,
        centers=np.sqrt(lo * hi),
        edges_lo=lo,
        edges_hi=hi,
        curve_db=c,
        mean_db=c.copy(),
        p10_db=c - Z_P10 * s,
        p25_db=c - Z_P25 * s,
        p75_db=c + Z_P25 * s,
        p90_db=c + Z_P10 * s,
        frames_db=np.asarray(tracks, dtype=np.float64),
        ltas_db=np.asarray(ltas, dtype=np.float64),
    )


def _aggregate(src_c: np.ndarray, src_v: np.ndarray, lo: np.ndarray, hi: np.ndarray,
               kind: str, weights: Optional[np.ndarray] = None) -> np.ndarray:
    """Passe d'une grille fine (1/12) à une grille ``ratio`` : somme de puissance.

    ``kind="sum"`` : ``10·log10(Σ 10^(v/10))`` (une bande large contient la
    puissance de ses sous-bandes) ; ``kind="mean"`` : moyenne pondérée par
    ``weights`` (les écarts-types se combinent en moyenne pondérée, pas en
    somme de puissance). Une bande sans sous-bandes reprend la valeur la plus
    proche (garde-fou aux bords du spectre).
    """
    out = np.empty(len(lo), dtype=np.float64)
    for i in range(len(lo)):
        m = (src_c >= lo[i]) & (src_c < hi[i])
        if not m.any():
            j = int(np.argmin(np.abs(src_c - 0.5 * (lo[i] + hi[i]))))
            out[i] = src_v[j]
            continue
        if kind == "sum":
            out[i] = 10.0 * np.log10(max(float(np.sum(10.0 ** (src_v[m] / 10.0))),
                                         10.0 ** (FLOOR_DB / 10.0)))
        else:
            w = np.asarray(weights, dtype=np.float64)[m]
            tot = float(w.sum())
            out[i] = float(np.sum(w * src_v[m]) / tot) if tot > 0 else float(src_v[m][0])
    return out


def _resample(ratio: int, centers: np.ndarray, curve: np.ndarray, ltas: np.ndarray,
              sigma: np.ndarray, tracks: np.ndarray) -> BandSet:
    """Reconstruit une cible sur une autre grille (ex. 1/3 d'octave)."""
    lo, hi = band_edges(ratio)
    c = _aggregate(centers, curve, lo, hi, "sum")
    l = _aggregate(centers, ltas, lo, hi, "sum")
    w = 10.0 ** (curve / 10.0)          # poids sur la grille d'origine
    s = _aggregate(centers, sigma, lo, hi, "mean", weights=w)
    rows = np.stack([_aggregate(centers, row, lo, hi, "sum") for row in tracks]) \
        if len(tracks) else np.zeros((0, len(lo)))
    return _bandset(ratio, lo, hi, c, l, s, rows)


def _mean_extras(dicts: Sequence[Dict[str, Optional[float]]]) -> Dict[str, Optional[float]]:
    """Moyenne des indicateurs (B2) par clé — ``None`` si aucun morceau ne la mesure."""
    keys: List[str] = []
    for d in dicts:
        for k in (d or {}):
            if k not in keys:
                keys.append(k)
    out: Dict[str, Optional[float]] = {}
    for k in keys:
        nums = [float(d[k]) for d in dicts if d and d.get(k) is not None]
        out[k] = round(sum(nums) / len(nums), 2) if nums else None
    return out


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Spectrum:
    """Cible : courbe, tolérance et indicateurs — le côté « référence » de ``compute_eq``.

    Attributs lus par le moteur (les mêmes noms qu'une ``Analysis``) :
    ``bands``, ``mode``, ``range_s``, ``extras`` — et les tableaux de fenêtres,
    vides ici : sans fenêtres, le moteur retombe sur la tolérance stockée.
    """

    bands: Dict[int, BandSet]
    mode: str = DEFAULT_MODE
    range_s: Optional[Tuple[float, float]] = None
    extras: Dict[str, Optional[float]] = field(default_factory=dict)
    # --- bibliothèque (B3) ---
    id: str = ""
    name: str = ""
    date: str = ""
    sources: List[dict] = field(default_factory=list)
    remarks: str = ""
    n_tracks: int = 1
    sigma_intra: np.ndarray = field(default_factory=_empty)
    sigma_inter: np.ndarray = field(default_factory=_empty)
    tracks: np.ndarray = field(default_factory=lambda: np.zeros((0, 0)))
    # --- ce qu'une analyse possède et que le moteur peut toucher (jamais vide) ---
    frame_level_db: np.ndarray = field(default_factory=_empty)
    frame_st_db: np.ndarray = field(default_factory=_empty)
    frame_time_s: np.ndarray = field(default_factory=_empty)
    frame_power: np.ndarray = field(default_factory=_empty)

    # ------------------------------------------------------------- accès direct
    @property
    def primary(self) -> BandSet:
        return self.bands[STORE_RATIO]

    @property
    def centers(self) -> np.ndarray:
        return self.primary.centers

    @property
    def curve_db(self) -> np.ndarray:
        return self.primary.curve_db

    @property
    def sigma_db(self) -> np.ndarray:
        """σ totale (zone de tolérance) sur la grille de stockage."""
        return _sigma_total(self.sigma_intra, self.sigma_inter)

    # ------------------------------------------------------------- sérialisation
    def to_dict(self) -> dict:
        """JSON de ``data/targets/<id>.json`` (grille de stockage 1/12 d'octave)."""
        arr = lambda a, nd=3: [round(float(v), nd) for v in np.asarray(a, dtype=np.float64)]
        p = self.primary
        # les centres restent à pleine précision : ``compute_eq`` compare les
        # grilles des deux côtés avec ``np.allclose``
        centers = [float(v) for v in np.asarray(p.centers, dtype=np.float64)]
        return {
            "schema": SCHEMA,
            "id": self.id,
            "name": self.name,
            "date": self.date,
            "mode": self.mode,
            "range": list(self.range_s) if self.range_s else None,
            "n_tracks": int(self.n_tracks),
            "sources": [dict(s) for s in self.sources],
            "remarks": self.remarks,
            "centers": centers,
            "curve_db": arr(p.curve_db),
            "ltas_db": arr(p.ltas_db),
            "sigma_intra": arr(self.sigma_intra),
            "sigma_inter": arr(self.sigma_inter),
            "tracks": [arr(row) for row in np.atleast_2d(self.tracks)],
            "extras": {k: (round(float(v), 2) if v is not None else None)
                       for k, v in (self.extras or {}).items()},
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Spectrum":
        """Reconstruit la cible — lève ``ValueError`` si le fichier est illisible."""
        if not isinstance(d, dict):
            raise ValueError("format attendu : un objet JSON.")
        schema = int(d.get("schema", 1) or 1)
        if schema > SCHEMA:
            raise ValueError(f"format trop récent (schema {schema} > {SCHEMA}).")
        mode = str(d.get("mode", DEFAULT_MODE))
        if mode not in MODES:
            raise ValueError(f"mode d'agrégation inconnu : {mode!r}.")
        try:
            centers = np.asarray(d["centers"], dtype=np.float64)
            curve = np.asarray(d["curve_db"], dtype=np.float64)
            ltas = np.asarray(d["ltas_db"], dtype=np.float64)
            intra = np.asarray(d["sigma_intra"], dtype=np.float64)
            inter = np.asarray(d["sigma_inter"], dtype=np.float64)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"champs spectraux absents ou invalides ({exc}).") from exc
        for row in (centers, curve, ltas, intra, inter):
            if row.ndim != 1 or not np.isfinite(row).all():
                raise ValueError("Données spectrales non valides.")
        n = len(centers)
        if n < 2 or any(len(x) != n for x in (curve, ltas, intra, inter)):
            raise ValueError("tableaux spectraux de longueurs différentes.")
        rng = d.get("range")
        range_s = (float(rng[0]), float(rng[1])) if rng else None
        if mode == "range" and range_s is None:
            raise ValueError("mode « range » sans plage temporelle.")
        tracks_raw = d.get("tracks") or []
        tracks = (np.asarray([np.asarray(r, dtype=np.float64) for r in tracks_raw],
                             dtype=np.float64)
                  if tracks_raw else np.atleast_2d(curve.copy()))
        if tracks.ndim != 2 or tracks.shape[1] != n or not np.isfinite(tracks).all():
            raise ValueError("courbes de section incohérentes.")

        lo, hi = band_edges(STORE_RATIO)
        if len(lo) != n or not np.allclose(centers, np.sqrt(lo * hi), atol=0.01):
            raise ValueError("Grille de fréquences incompatible.")
        if range_s and not 0 <= range_s[0] < range_s[1] < float("inf"):
            raise ValueError("Plage temporelle incorrecte.")
        if any(v is not None and not np.isfinite(float(v)) for v in (d.get("extras") or {}).values()):
            raise ValueError("Indicateur hors limites.")
        sigma = _sigma_total(intra, inter)
        bands = {STORE_RATIO: _bandset(STORE_RATIO, lo, hi, curve, ltas, sigma, tracks)}
        for r in DEFAULT_RATIOS:
            if r != STORE_RATIO:
                bands[r] = _resample(r, centers, curve, ltas, sigma, tracks)
        return cls(
            bands=bands,
            mode=mode,
            range_s=range_s,
            extras=dict(d.get("extras") or {}),
            id=str(d.get("id") or ""),
            name=str(d.get("name") or ""),
            date=str(d.get("date") or ""),
            sources=[dict(s) for s in (d.get("sources") or [])],
            remarks=str(d.get("remarks") or ""),
            n_tracks=int(d.get("n_tracks") or len(tracks)),
            sigma_intra=intra,
            sigma_inter=inter,
            tracks=tracks,
        )


# ------------------------------------------------------------------ composite
def composite(analyses: Sequence[Analysis], *, name: str,
              sources: Optional[Sequence[dict]] = None, remarks: str = "") -> Spectrum:
    """Cible composite de N références déjà analysées (B3).

    Chaque spectre est normalisé à énergie totale 1 (retrait du même décalage
    sur la courbe et le ``ltas``), puis les courbes sont moyonnées **en dB** ;
    ``sigma_inter`` = écart-type entre morceaux par bande (0 pour N = 1),
    ``sigma_intra`` = moyenne des écarts-types temporels. Les indicateurs B2
    sont moyennés clé par clé (``None`` si aucun morceau ne les mesure).
    """
    analyses = list(analyses)
    if not analyses:
        raise ValueError("Une cible a besoin d'au moins un morceau analysé.")
    modes = {a.mode for a in analyses}
    ranges = {tuple(a.range_s or ()) for a in analyses}
    if len(modes) > 1 or len(ranges) > 1:
        raise ValueError("Les morceaux d'une même cible doivent être analysés avec le "
                         "même mode et la même plage temporelle.")
    for a in analyses:
        if STORE_RATIO not in a.bands:
            raise ValueError("Grille 1/12 d'octave absente d'une des analyses.")
    if not name or not str(name).strip():
        raise ValueError("Une cible a besoin d'un nom.")

    curves, lases, intras = [], [], []
    for a in analyses:
        bs = a.bands[STORE_RATIO]
        shift = 10.0 * np.log10(max(float(np.sum(10.0 ** (bs.ltas_db / 10.0))),
                                    10.0 ** (FLOOR_DB / 10.0)))
        curves.append(np.asarray(bs.curve_db, dtype=np.float64) - shift)
        lases.append(np.asarray(bs.ltas_db, dtype=np.float64) - shift)
        intras.append(np.maximum(np.asarray(bs.spread_db, dtype=np.float64), 0.0) / 1.35)

    stack = np.stack(curves)
    curve = stack.mean(axis=0)
    ltas = np.stack(lases).mean(axis=0)
    intra = np.stack(intras).mean(axis=0)
    inter = stack.std(axis=0) if len(curves) > 1 else np.zeros_like(curve)
    tracks = stack
    sigma = _sigma_total(intra, inter)

    primary = analyses[0].bands[STORE_RATIO]
    lo, hi = np.asarray(primary.edges_lo), np.asarray(primary.edges_hi)
    bands = {STORE_RATIO: _bandset(STORE_RATIO, lo, hi, curve, ltas, sigma, tracks)}
    for r in DEFAULT_RATIOS:
        if r != STORE_RATIO:
            bands[r] = _resample(r, primary.centers, curve, ltas, sigma, tracks)

    return Spectrum(
        bands=bands,
        mode=analyses[0].mode,
        range_s=analyses[0].range_s,
        extras=_mean_extras([a.extras for a in analyses]),
        id="",
        name=str(name).strip(),
        date=_now(),
        sources=[dict(s) for s in (sources or [])],
        remarks=str(remarks or ""),
        n_tracks=len(analyses),
        sigma_intra=intra,
        sigma_inter=inter,
        tracks=tracks,
    )


# ------------------------------------------------------------------ mélangeur
def blend(t1: Spectrum, t2: Spectrum, p: float, *, name: str = "") -> Spectrum:
    """Mélange de deux cibles : ``p = 0`` → ``t1``, ``p = 1`` → ``t2`` (B3).

    * courbe : ``(1 − p)·c1 + p·c2`` ;
    * variance : ``(1 − p)σ1² + pσ2² + p(1 − p)(c1 − c2)²`` — la zone de
      tolérance s'élargit là où les deux cibles divergent ;
    * ``sigma_intra`` mélangée linéairement, ``sigma_inter`` telle que la
      variance totale recouvre la formule ci-dessus ;
    * extras : moyenne linéaire (``None`` dès qu'une des deux vaut ``None``).
    """
    try:
        p = float(p)
    except (TypeError, ValueError) as exc:
        raise ValueError("le mélange p doit être un nombre entre 0 et 1.") from exc
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"le mélange p doit être entre 0 et 1 (reçu {p:g}).")
    if t1.mode != t2.mode or tuple(t1.range_s or ()) != tuple(t2.range_s or ()):
        raise ValueError("Deux cibles de mélange incompatibles : même mode et même plage "
                         "temporelle attendus.")
    c1, c2 = t1.curve_db, t2.curve_db
    if len(c1) != len(c2) or not np.allclose(t1.centers, t2.centers):
        raise ValueError("Deux cibles de mélange incompatibles : grilles de bandes différentes.")

    c = (1.0 - p) * c1 + p * c2
    s1, s2 = t1.sigma_db, t2.sigma_db
    var = (1.0 - p) * s1 ** 2 + p * s2 ** 2 + p * (1.0 - p) * (c1 - c2) ** 2
    intra = (1.0 - p) * np.maximum(t1.sigma_intra, 0.0) + p * np.maximum(t2.sigma_intra, 0.0)
    inter = np.sqrt(np.maximum(var - intra ** 2, 0.0))
    ltas = (1.0 - p) * t1.primary.ltas_db + p * t2.primary.ltas_db
    sigma = _sigma_total(intra, inter)

    # le mélange n'est pas un composite : une seule courbe de section, la sienne
    tracks = np.atleast_2d(c.copy())
    lo, hi = t1.primary.edges_lo, t1.primary.edges_hi
    bands = {STORE_RATIO: _bandset(STORE_RATIO, lo, hi, c, ltas, sigma, tracks)}
    for r in DEFAULT_RATIOS:
        if r != STORE_RATIO:
            bands[r] = _resample(r, t1.centers, c, ltas, sigma, tracks)

    extras: Dict[str, Optional[float]] = {}
    for k in set(t1.extras or {}) | set(t2.extras or {}):
        a, b = (t1.extras or {}).get(k), (t2.extras or {}).get(k)
        extras[k] = round((1.0 - p) * float(a) + p * float(b), 2) if a is not None and b is not None else None

    label = name.strip() or (f"{t1.name} ({round((1 - p) * 100)} %) + "
                             f"{t2.name} ({round(p * 100)} %)")
    return Spectrum(
        bands=bands,
        mode=t1.mode,
        range_s=t1.range_s,
        extras=extras,
        id="",
        name=label,
        date=_now(),
        sources=[dict(s) for s in list(t1.sources) + list(t2.sources)],
        remarks=t1.remarks if t1.remarks == t2.remarks else
                " ; ".join(x for x in (t1.remarks, t2.remarks) if x),
        n_tracks=int(t1.n_tracks) + int(t2.n_tracks),
        sigma_intra=intra,
        sigma_inter=inter,
        tracks=tracks,
    )
