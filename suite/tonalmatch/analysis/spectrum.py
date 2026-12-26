"""Analyse spectrale de TonalMatch — FFT, bandes régulières, indépendance au niveau.

Méthode (phase 1) :

1. lecture du fichier par blocs (mémoire bornée, quel que soit sa longueur) ;
2. fenêtres d'une seconde, demi-chevauchement, fenêtre de Hann, zéro-padding
   à la puissance de 2 supérieure (résolution fine des bords de bandes) ;
3. **chaque fenêtre est normalisée par sa propre énergie** pour décrire la
   FORME du spectre (jamais le niveau — un fichier 40 dB plus faible donne
   la même forme) ; l'énergie brute de la fenêtre est conservée à côté,
   pour l'agrégation pondérée ;
4. le portail de niveau est **relatif** (le tri reste identique quel que
   soit le volume du fichier) avec plancher absolu à −100 dBFS ; son seuil
   dépend du mode d'agrégation (point 6) ;
5. agrégation par bandes régulières (tiers d'octave = 1000·2^(k/3),
   douzièmes d'octave = 1000·2^(k/12)) : somme de puissance dans chaque
   bande, exprimée en dB par rapport à l'énergie totale de la fenêtre ;
6. **agrégation temporelle selon le mode** (``mode=``, correction C1 du
   rapport d'amélioration) :
   - ``"energy"`` (**défaut**) : spectre moyen à long terme **énergétique**
     (``ltas_db``) — puissance moyenne pondérée par l'énergie des fenêtres,
     retenues si leur niveau court terme (pondéré K, 3 s glissantes) est à
     moins de 20 LU du pic ;
   - ``"loud"`` : idem, mais seules les fenêtres ≥ (P90 − 6 LU) sont
     retenues — le mode « tutti contre tutti » ;
   - ``"range"`` : idem, restreint à une plage de temps ``[t0, t1]`` ;
   - ``"median"`` : ancien comportement (médiane inter-fenêtres, portail à
     −50 dB sous le pic), conservé pour comparaison et pour les tests
     historiques — **non défaut**.

Le mode médiane ignore les transitoires et les notes isolées : une fenêtre
ne pèse qu'une sur des dizaines. Le mode énergétique, lui, ne laisse pas
une fenêtre pianissimo (0,06 % de l'énergie) ni un clac isolé dicter la
courbe : chaque fenêtre pèse proportionnellement à son énergie, et le
portail à −20 LU écarte les passages trop loin du niveau courant.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import soundfile as sf

try:
    from scipy.signal import get_window, lfilter, butter, sosfilt
except ImportError:  # pragma: no cover - repli sans scipy
    get_window = None
    lfilter = None
    butter = None
    sosfilt = None

# ------------------------------------------------------------------ paramètres
WINDOW_S = 1.0            # longueur de fenêtre (seconde)
HOP_S = 0.5               # saut entre fenêtres (50 % de chevauchement)
GATE_REL_DB = 50.0        # mode median : fenêtre écartée si > 50 dB sous la plus forte
GATE_ABS_DB = -100.0      # plancher : jamais de bruit numérique analysé
GATE_REL_LU = 20.0        # mode energy/loud : portail à −20 LU sous le pic du court terme
LOUD_BELOW_P90 = 6.0      # mode loud : fenêtres retenues ≥ (P90 − 6 LU)
ST_S = 3.0                # niveau court terme : moyenne de puissance sur 3 s glissantes
WEIGHT_CAP = 0.05         # une fenêtre unique ne pèse jamais plus de 5 % des quantiles

MODES = ("energy", "loud", "range", "median")
DEFAULT_MODE = "energy"   # mode d'agrégation par défaut (C1)
SILENCE_DB = -95.0        # sous ce niveau, le fichier est considéré comme muet
FLOOR_DB = -120.0         # plancher d'une bande sans aucun bin (aucun contenu)
MIN_FRAMES = 3            # moins de 3 fenêtres exploitables = analyse refusée
MIN_SAMPLES = 1024        # fenêtre minimale (résolution fréquentiellement tolérable)
MIN_DURATION_S = 0.25     # fichier plus court = refusé
MAX_NFFT = 1 << 17        # zéro-padding plafonné (résolution ~0,4 Hz à 44,1 kHz)
EPS = 1e-30

RATIO_LABELS = {3: "tiers d'octave", 12: "douzièmes d'octave"}
DEFAULT_RATIOS: Tuple[int, ...] = (3, 12)

# --- indicateurs de diagnostic (B2) — mesurés, jamais utilisés par le solveur
# Définitions documentées ici (la définition exacte de TBC3 n'est pas publiée) :
LOW_BAND_S = (20.0, 150.0)      # bande de la « crête des graves » (filtre passe-bande)
PSR_BLOCK_S = 3.0               # blocs du PSR : crête − loudness court terme
EXTRA_KEYS = ("crest_low_db", "psr_db", "lra_db", "corr_lr", "side_mid_db")


# ------------------------------------------------------------------ bandes
def band_edges(ratio: int, lo_hz: float = 16.0, hi_hz: float = 22000.0) -> Tuple[np.ndarray, np.ndarray]:
    """Bords ``[lo, hi]`` des bandes régulières ``f_c = 1000·2^(k/ratio)``.

    Les bandes sont contiguës (le haut d'une bande = le bas de la suivante),
    ce qui permet d'affecter chaque bin de FFT à exactement une bande.
    """
    if ratio not in RATIO_LABELS:
        raise ValueError(f"Rapport de bande inconnu : {ratio}")
    kmin = int(np.ceil(ratio * np.log2(lo_hz / 1000.0)))
    kmax = int(np.floor(ratio * np.log2(hi_hz / 1000.0)))
    if kmax < kmin:
        raise ValueError("Aucune bande dans la plage demandée.")
    k = np.arange(kmin, kmax + 1, dtype=np.float64)
    fc = 1000.0 * 2.0 ** (k / ratio)
    return fc * 2.0 ** (-1.0 / (2 * ratio)), fc * 2.0 ** (1.0 / (2 * ratio))


@dataclass
class BandSet:
    """Courbe d'une piste sur une grille de bandes (une analyse = plusieurs grilles)."""

    ratio: int
    centers: np.ndarray          # fréquences centrales (Hz)
    edges_lo: np.ndarray
    edges_hi: np.ndarray
    curve_db: np.ndarray         # courbe d'agrégation : médiane (mode "median"),
                                 # sinon spectre moyen à long terme énergétique
    mean_db: np.ndarray
    p10_db: np.ndarray
    p25_db: np.ndarray
    p75_db: np.ndarray
    p90_db: np.ndarray
    frames_db: np.ndarray        # (n_fenêtres, n_bandes) — statistiques de sections
    ltas_db: np.ndarray          # spectre moyen EN PUISSANCE (somme ≈ 0 dB), tous modes

    @property
    def label(self) -> str:
        return RATIO_LABELS.get(self.ratio, f"1/{self.ratio} d'octave")

    @property
    def spread_db(self) -> np.ndarray:
        """Écart inter-quartiles : combien les sections du morceau varient."""
        return self.p75_db - self.p25_db

    @property
    def range_db(self) -> np.ndarray:
        """Amplitude totale (P10 → P90) : la bande la plus instable du morceau."""
        return self.p90_db - self.p10_db

    def to_dict(self) -> dict:
        r = lambda a: [round(float(v), 2) for v in np.asarray(a)]
        return {
            "ratio": self.ratio,
            "label": self.label,
            "centers": r(self.centers),
            "edges_lo": r(self.edges_lo),
            "edges_hi": r(self.edges_hi),
            "curve": r(self.curve_db),
            "ltas": r(self.ltas_db),
            "mean": r(self.mean_db),
            "p10": r(self.p10_db),
            "p25": r(self.p25_db),
            "p75": r(self.p75_db),
            "p90": r(self.p90_db),
            "spread": r(self.spread_db),
        }


@dataclass
class Analysis:
    """Analyse complète d'un fichier : métadonnées + une grille de bandes par rapport."""

    path: str
    rate: int
    channels: int
    duration_s: float
    frames_total: int
    frames_used: int
    level_db: float                 # niveau médian des fenêtres retenues (dBFS)
    window_s: float
    hop_s: float
    nfft: int
    bands: Dict[int, BandSet] = field(default_factory=dict)
    # --- agrégation (C1, champs additifs) ---
    mode: str = DEFAULT_MODE                    # mode d'agrégation retenu
    range_s: Optional[Tuple[float, float]] = None  # plage [t0, t1] si mode == "range"
    frame_power: np.ndarray = field(default_factory=lambda: np.zeros(0))   # énergie de chaque fenêtre
    frame_level_db: np.ndarray = field(default_factory=lambda: np.zeros(0))  # niveau TOUTES fenêtres (avant portail)
    frame_time_s: np.ndarray = field(default_factory=lambda: np.zeros(0))  # début de chaque fenêtre (s)
    frame_st_db: np.ndarray = field(default_factory=lambda: np.zeros(0))   # niveau court terme pondéré K (3 s)
    # --- indicateurs de diagnostic (B2, champs additifs) ---
    # crest_low_db : crête (pic/RMS, dB) du signal filtré 20–150 Hz, médiane
    #                par fenêtres d'1 s ; psr_db : médiane par blocs de 3 s de
    #                (crête du bloc − loudness court terme) ; lra_db : P95 − P10
    #                du court terme ; corr_lr : corrélation de phase L/R (Pearson)
    #                médiane par fenêtres d'1 s ; side_mid_db : 10·log10(E_side/E_mid).
    # Mono → corr_lr et side_mid_db à None (« non applicable »).
    extras: Dict[str, Optional[float]] = field(default_factory=dict)
    # --- portion réellement mesurée (B4, champs additifs) ---
    # energy_share : part de l'énergie du fichier portée par les fenêtres
    #                retenues (0–1) — « quelle portion pèse dans la courbe ».
    energy_share: float = 1.0

    def to_dict(self, ratio: int = 3) -> dict:
        """Sérialisation JSON (une grille choisie + les métadonnées)."""
        if ratio not in self.bands:
            ratio = next(iter(self.bands))
        # courbe de loudness court terme (affichage de la portion, B4) ;
        # non fini → null (JSON strict, jamais Infinity/NaN)
        loud = [[round(float(t), 2), round(float(v), 2) if np.isfinite(v) else None]
                for t, v in zip(self.frame_time_s, self.frame_st_db)]
        return {
            "path": self.path,
            "rate": self.rate,
            "channels": self.channels,
            "duration_s": round(self.duration_s, 3),
            "frames_total": self.frames_total,
            "frames_used": self.frames_used,
            "level_db": round(self.level_db, 2),
            "window_s": self.window_s,
            "hop_s": self.hop_s,
            "nfft": self.nfft,
            "mode": self.mode,
            "range": list(self.range_s) if self.range_s else None,
            "energy_share": round(float(self.energy_share), 4),
            "loudness": loud,
            "ratio": self.bands[ratio].ratio,
            "bands": self.bands[ratio].to_dict(),
            "grids": sorted(self.bands),
            "extras": {k: (round(float(v), 2) if v is not None else None)
                       for k, v in self.extras.items()},
        }


# ------------------------------------------------------------------ lecteurs
class _ArrayReader:
    """Lecteur mémoire qui imite ``soundfile.SoundFile`` (tests synthétiques)."""

    def __init__(self, data: np.ndarray) -> None:
        data = np.asarray(data, dtype=np.float32)
        if data.ndim == 1:
            data = data[:, None]
        self._data = data
        self._pos = 0
        self.channels = data.shape[1]

    def __len__(self) -> int:
        return self._data.shape[0]

    def read(self, n: int, dtype: str = "float32", always_2d: bool = True) -> np.ndarray:
        out = self._data[self._pos:self._pos + n]
        self._pos += out.shape[0]
        return out.astype(dtype, copy=False)


def _plan(n_total: int, rate: int, window_s: float, hop_s: float) -> Tuple[int, int, int]:
    """(nperseg, noverlap, nfft) adaptés à la longueur du fichier.

    Un fichier court obtient une fenêtre plus courte afin de garder au moins
    ``MIN_FRAMES`` fenêtres exploitable — un staccato de 300 ms reste
    analysable. La boucle est bornée : elle ne peut pas tourner indéfiniment.
    """
    if n_total < int(rate * MIN_DURATION_S):
        raise ValueError(f"Fichier trop court ({n_total / rate:.3f} s, minimum {MIN_DURATION_S:g} s).")
    hop = max(1, int(round(rate * hop_s)))
    nperseg = min(int(round(rate * window_s)), n_total)
    for _ in range(8):
        eff_hop = min(hop, max(1, nperseg // 2))
        if 1 + (n_total - nperseg) // eff_hop >= MIN_FRAMES:
            break
        shorter = int(0.4 * n_total)
        if shorter >= nperseg:
            break
        nperseg = max(shorter, MIN_SAMPLES)
    noverlap = nperseg - min(hop, max(1, nperseg // 2))
    nfft = 1 << int(np.ceil(np.log2(max(nperseg, 1024))))
    nfft = min(nfft, MAX_NFFT)
    if nfft < nperseg:
        nfft = nperseg
    return nperseg, max(0, noverlap), nfft


def _windows(reader, nperseg: int, noverlap: int) -> Iterable[np.ndarray]:
    """Fenêtres ``(nperseg, nch)`` lues par blocs : mémoire bornée, un seul passage."""
    hop = max(1, nperseg - noverlap)
    buf = np.zeros((0, reader.channels), dtype=np.float32)
    while True:
        block = reader.read(hop, dtype="float32", always_2d=True)
        if block is None or len(block) == 0:
            break
        buf = np.concatenate([buf, block], axis=0)
        while buf.shape[0] >= nperseg:
            yield buf[:nperseg]
            buf = buf[hop:]
        if buf.shape[0] < nperseg and block.shape[0] < hop:
            break   # fin de fichier


# ------------------------------------------------------------------ analyse
def analyze_file(path, ratios: Sequence[int] = DEFAULT_RATIOS,
                 window_s: float = WINDOW_S, hop_s: float = HOP_S,
                 mode: str = DEFAULT_MODE,
                 t0: Optional[float] = None, t1: Optional[float] = None) -> Analysis:
    """Analyse d'un fichier audio (WAV, AIFF, FLAC, MP3, OGG…)."""
    path = str(path)
    with sf.SoundFile(path) as f:
        return _analyze(f, path, ratios=ratios, window_s=window_s, hop_s=hop_s,
                        mode=mode, t0=t0, t1=t1)


def analyze_audio(data: np.ndarray, rate: int, ratios: Sequence[int] = DEFAULT_RATIOS,
                  window_s: float = WINDOW_S, hop_s: float = HOP_S,
                  name: str = "mémoire", mode: str = DEFAULT_MODE,
                  t0: Optional[float] = None, t1: Optional[float] = None) -> Analysis:
    """Analyse d'un signal déjà en mémoire (tests, signaux synthétiques)."""
    return _analyze(_ArrayReader(np.asarray(data)), name, rate=rate,
                    ratios=ratios, window_s=window_s, hop_s=hop_s,
                    mode=mode, t0=t0, t1=t1)


def _k_coeffs(rate: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Coefficients de pondération K (via ``core.audio.k_weights``) pour le niveau court terme."""
    from ...core.audio import k_weights

    b1, a1, b2, a2 = k_weights(int(rate))
    return (np.asarray(b1, dtype=np.float64), np.asarray(a1, dtype=np.float64),
            np.asarray(b2, dtype=np.float64), np.asarray(a2, dtype=np.float64))


def _short_term_db(k_powers: np.ndarray, hop_s: float) -> np.ndarray:
    """Niveau court terme pondéré K : puissance moyenne sur ``ST_S`` glissantes, en dB."""
    k_powers = np.asarray(k_powers, dtype=np.float64)
    if k_powers.size == 0:
        return k_powers
    n = max(1, int(round(ST_S / max(hop_s, 1e-9))))
    c = np.cumsum(np.maximum(k_powers, 0.0))
    idx = np.arange(k_powers.size)
    start = np.maximum(0, idx - n + 1)
    sums = c[idx] - np.where(start > 0, c[start - 1], 0.0)
    avg = sums / (idx - start + 1)
    return 10.0 * np.log10(np.maximum(avg, EPS))


def _norm_weights(powers: np.ndarray) -> np.ndarray:
    """Énergies de fenêtres normalisées (somme = 1) — répartition uniforme si tout est nul."""
    p = np.maximum(np.asarray(powers, dtype=np.float64), 0.0)
    total = float(p.sum())
    if total <= 0.0:
        return np.full(p.size, 1.0 / max(p.size, 1))
    return p / total


def _weighted_quantiles(values: np.ndarray, weights: np.ndarray,
                        qs: Sequence[float]) -> np.ndarray:
    """Quantiles pondérés par bande (une colonne = une bande).

    Les poids (énergie relative des fenêtres) sont plafonnés à
    ``WEIGHT_CAP`` puis renormalisés : aucune fenêtre unique — un tutti
    isolé, un passage muet — ne peut dicter la statistique d'une bande.
    """
    v = np.asarray(values, dtype=np.float64)
    w = _norm_weights(weights)
    w = np.minimum(w, WEIGHT_CAP)
    w = w / max(float(w.sum()), EPS)
    order = np.argsort(v, axis=0, kind="stable")
    vs = np.take_along_axis(v, order, axis=0)
    ws = np.take_along_axis(np.broadcast_to(w[:, None], v.shape), order, axis=0)
    cw = np.cumsum(ws, axis=0)
    cols = np.arange(v.shape[1])
    out = np.empty((len(list(qs)), v.shape[1]), dtype=np.float64)
    for i, q in enumerate(qs):
        target = float(q)
        idx = np.argmax(cw >= target - 1e-12, axis=0)   # première valeur atteignant le quantile
        out[i] = vs[idx, cols]
    return out


def _gate(mode: str, levels: np.ndarray, st_db: np.ndarray, times: np.ndarray,
          t0: Optional[float], t1: Optional[float]) -> np.ndarray:
    """Fenêtres retenues selon le mode — portail toujours relatif (indépendant du volume)."""
    audible = np.isfinite(levels) & (levels >= GATE_ABS_DB)
    if mode == "range":
        return audible & (times >= float(t0)) & (times <= float(t1))
    if mode == "median":                       # ancien portail : −50 dB sous le pic
        peak = float(np.nanmax(levels)) if levels.size else -np.inf
        gate = max(peak - GATE_REL_DB, GATE_ABS_DB)
        return audible & (levels >= gate)
    valid = np.isfinite(st_db)
    if not valid.any():                        # pragma: no cover - signal muet (rejeté avant)
        return np.zeros(levels.shape, dtype=bool)
    if mode == "loud":
        ref = float(np.percentile(st_db[valid], 90)) - LOUD_BELOW_P90
    else:                                      # energy : −20 LU sous le pic du court terme
        ref = float(np.max(st_db[valid])) - GATE_REL_LU
    return audible & valid & (st_db >= ref)


def _analyze(reader, path: str, rate: Optional[int] = None,
             ratios: Sequence[int] = DEFAULT_RATIOS,
             window_s: float = WINDOW_S, hop_s: float = HOP_S,
             mode: str = DEFAULT_MODE,
             t0: Optional[float] = None, t1: Optional[float] = None) -> Analysis:
    if mode not in MODES:
        raise ValueError(f"Mode d'agrégation inconnu : {mode!r} (attendu : {', '.join(MODES)}).")
    if mode == "range" and (t0 is None or t1 is None):
        raise ValueError("Mode « range » : plage temporelle [t0, t1] requise (secondes).")
    if rate is None:
        rate = int(reader.samplerate)
    if not 4000 <= rate <= 768000:
        raise ValueError("Fréquence d’échantillonnage non prise en charge.")
    if getattr(reader, "channels", 1) > 5:
        raise ValueError("La mesure LUFS accepte au plus cinq canaux.")
    n_total = len(reader)
    nperseg, noverlap, nfft = _plan(n_total, rate, window_s, hop_s)

    grids = {int(r): band_edges(int(r)) for r in ratios}
    band_of_bin = {r: _band_index(nfft, rate, edges) for r, edges in grids.items()}

    if get_window is not None:
        w = np.asarray(get_window("hann", nperseg, fftbins=True), dtype=np.float64)
    else:  # pragma: no cover - repli sans scipy
        w = np.hanning(nperseg)
    w_col = w[:, None]

    k_b1, k_a1, k_b2, k_a2 = _k_coeffs(rate)     # pondération K (niveau court terme)

    # indicateurs de diagnostic (B2) : mesures par fenêtre, jamais pondérées
    # par le solveur. Filtre 20–150 Hz pour la crête des graves (si scipy).
    sos_low = None
    if butter is not None and sosfilt is not None:
        try:
            sos_low = butter(4, [LOW_BAND_S[0], LOW_BAND_S[1]], "bandpass",
                             fs=rate, output="sos")
        except ValueError:  # pragma: no cover - rate hors plage
            sos_low = None
    peaks_db: List[float] = []
    crest_db: List[float] = []
    corr_lr: List[float] = []
    mid_e: List[float] = []
    side_e: List[float] = []

    levels: List[float] = []
    powers: List[float] = []
    k_powers: List[float] = []
    times: List[float] = []
    per_ratio: Dict[int, List[np.ndarray]] = {r: [] for r in grids}
    frames_total = 0
    hop_eff = max(1, nperseg - noverlap)

    for frame in _windows(reader, nperseg, noverlap):
        times.append(frames_total * hop_eff / float(rate))
        frames_total += 1
        if not np.isfinite(frame).all():
            raise ValueError("Le fichier audio contient des échantillons non finis.")
        x = frame.astype(np.float64)
        x -= x.mean(axis=0, keepdims=True)              # pas de composante continue
        power_time = float(np.mean(x * x))
        levels.append(10.0 * np.log10(power_time + EPS) if power_time > 0 else -np.inf)
        powers.append(power_time)
        if lfilter is not None:
            y = lfilter(k_b1, k_a1, x, axis=0)
            y = lfilter(k_b2, k_a2, y, axis=0)
            k_powers.append(float(np.mean(y * y)))
        else:  # pragma: no cover - repli sans scipy
            k_powers.append(power_time)

        # --- indicateurs de diagnostic (B2), une mesure par fenêtre
        peak_lin = float(np.max(x * x)) if x.size else 0.0
        peaks_db.append(10.0 * np.log10(peak_lin + EPS))
        if sos_low is not None:
            yl = sosfilt(sos_low, x, axis=0)
            e_low = float(np.mean(yl * yl))
            crest_db.append(10.0 * np.log10((float(np.max(yl * yl)) + EPS) / (e_low + EPS))
                            if e_low > EPS else np.nan)
        else:  # pragma: no cover - repli sans scipy
            crest_db.append(np.nan)
        if x.shape[1] >= 2:
            lch, rch = x[:, 0], x[:, 1]
            sl, sr = float(lch.std()), float(rch.std())
            corr_lr.append(float(np.corrcoef(lch, rch)[0, 1]) if sl > 0.0 and sr > 0.0
                           else np.nan)
            mid = 0.5 * (lch + rch)
            side = 0.5 * (lch - rch)
            mid_e.append(float(np.sum(mid * mid)))
            side_e.append(float(np.sum(side * side)))
        else:
            corr_lr.append(np.nan)
            mid_e.append(0.0)
            side_e.append(0.0)

        spec = np.fft.rfft(x * w_col, nfft, axis=0)
        power = (spec.real ** 2 + spec.imag ** 2).mean(axis=1)   # moyenne des canaux
        total = float(power.sum())
        if total <= EPS:
            for r in grids:
                per_ratio[r].append(np.full(len(grids[r][0]), FLOOR_DB))
            continue
        shape = power / total                                   # énergie totale = 1
        for r, (bin_index, n_bands) in band_of_bin.items():
            lin = np.bincount(bin_index, weights=shape, minlength=n_bands)[:n_bands]
            per_ratio[r].append(10.0 * np.log10(np.maximum(lin, 10.0 ** (FLOOR_DB / 10.0))))

    if frames_total < MIN_FRAMES:
        raise ValueError(f"Analyse impossible : {frames_total} fenêtre(s) de {nperseg / rate:.2f} s seulement.")

    levels_arr = np.asarray(levels, dtype=np.float64)
    powers_arr = np.asarray(powers, dtype=np.float64)
    times_arr = np.asarray(times, dtype=np.float64)
    st_arr = _short_term_db(np.asarray(k_powers, dtype=np.float64), hop_eff / float(rate))

    peak = float(np.nanmax(levels_arr)) if levels_arr.size else -np.inf
    if not np.isfinite(peak) or peak < SILENCE_DB:
        raise ValueError("Signal muet ou trop faible pour être analysé.")

    # portail de niveau : relatif (indépendant du volume) + plancher absolu
    keep = _gate(mode, levels_arr, st_arr, times_arr, t0, t1)
    n_used = int(keep.sum())
    if n_used < MIN_FRAMES:
        raise ValueError(f"Analyse impossible : {n_used} fenêtre(s) audible(s) sur {frames_total}.")

    w_frame = _norm_weights(powers_arr[keep])     # énergie relative des fenêtres retenues

    # ------------------------------------------- indicateurs de diagnostic (B2)
    # Calculés sur les fenêtres retenues (le même matériel que la courbe).
    def _med(vals) -> Optional[float]:
        arr = np.asarray(vals, dtype=np.float64)
        arr = arr[np.isfinite(arr)]
        return round(float(np.median(arr)), 2) if arr.size else None

    extras: Dict[str, Optional[float]] = {k: None for k in EXTRA_KEYS}
    if keep.any():
        st_k = st_arr[keep]
        if st_k.size >= 2:
            extras["lra_db"] = round(float(np.percentile(st_k, 95)
                                           - np.percentile(st_k, 10)), 2)
            # PSR : crête − loudness court terme, par blocs de 3 s, médiane
            pk_k = np.asarray(peaks_db, dtype=np.float64)[keep]
            tt_k = times_arr[keep]
            blocks = np.floor(tt_k / PSR_BLOCK_S).astype(int)
            psrs = [float(pk_k[blocks == b].max() - st_k[blocks == b].mean())
                    for b in np.unique(blocks) if int((blocks == b).sum()) >= 2]
            extras["psr_db"] = _med(psrs)
        extras["crest_low_db"] = _med(np.asarray(crest_db, dtype=np.float64)[keep])
        if int(getattr(reader, "channels", 1)) >= 2:
            extras["corr_lr"] = _med(np.asarray(corr_lr, dtype=np.float64)[keep])
            m_e = float(np.sum(np.asarray(mid_e, dtype=np.float64)[keep]))
            s_e = float(np.sum(np.asarray(side_e, dtype=np.float64)[keep]))
            if m_e > 0.0:
                extras["side_mid_db"] = round(10.0 * np.log10((s_e + EPS) / (m_e + EPS)), 2)
        # mono → corr_lr et side_mid_db restent à None (« non applicable »)

    bands: Dict[int, BandSet] = {}
    for r, (lo, hi) in grids.items():
        frames = np.asarray(per_ratio[r], dtype=np.float64)[keep]
        # spectre moyen à long terme : puissance moyenne pondérée par l'énergie
        lin = 10.0 ** (frames / 10.0)
        ltas = 10.0 * np.log10(np.maximum(np.einsum("i,ij->j", w_frame, lin), 10.0 ** (FLOOR_DB / 10.0)))
        if mode == "median":
            q10, q25, q50, q75, q90 = np.percentile(frames, [10, 25, 50, 75, 90], axis=0)
            curve = q50                                # ancien comportement
        else:
            q10, q25, _q50, q75, q90 = _weighted_quantiles(
                frames, powers_arr[keep], (0.10, 0.25, 0.50, 0.75, 0.90))
            curve = ltas                               # courbe = spectre moyen énergétique
        bands[r] = BandSet(
            ratio=r,
            centers=np.sqrt(lo * hi),
            edges_lo=lo,
            edges_hi=hi,
            curve_db=curve,
            mean_db=frames.mean(axis=0),
            p10_db=q10,
            p25_db=q25,
            p75_db=q75,
            p90_db=q90,
            frames_db=frames,
            ltas_db=ltas,
        )

    return Analysis(
        path=path,
        rate=rate,
        channels=int(getattr(reader, "channels", 1)),
        duration_s=n_total / float(rate),
        frames_total=frames_total,
        frames_used=n_used,
        level_db=float(np.median(levels_arr[keep])),
        window_s=nperseg / float(rate),
        hop_s=hop_eff / float(rate),
        nfft=nfft,
        bands=bands,
        mode=mode,
        # part d'énergie des fenêtres retenues (B4) : combien pèse le matériel
        # réellement mesuré dans le fichier entier
        energy_share=float(np.sum(powers_arr[keep]) / max(float(np.sum(powers_arr)), EPS)),
        range_s=(float(t0), float(t1)) if mode == "range" and t0 is not None and t1 is not None else None,
        frame_power=powers_arr,
        frame_level_db=levels_arr,
        frame_time_s=times_arr,
        frame_st_db=st_arr,
        extras=extras,
    )


def _band_index(nfft: int, rate: int, edges: Tuple[np.ndarray, np.ndarray]) -> Tuple[np.ndarray, int]:
    """Affecte chaque bin de FFT à sa bande (les bandes sont contiguës).

    Les bins hors plage (sous la première bande, ou au-dessus de la dernière)
    reçoivent l'index ``n_bands`` : ``bincount`` les écarte du comptage.
    """
    lo, hi = edges
    n_bands = len(lo)
    freqs = np.fft.rfftfreq(nfft, 1.0 / float(rate))
    # bandes contiguës, ouvertes à droite : [lo_k, hi_k) → k = nombre de hi ≤ f
    index = np.searchsorted(hi, freqs, side="right")
    index[freqs < lo[0]] = n_bands
    return index.astype(np.int64), n_bands
