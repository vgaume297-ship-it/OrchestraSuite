"""Mesure du retour de réverbération à partir de deux exports synchrones.

Pour W0 = A + R et W1 = A + g·R, on retrouve R = (W0 − W1) / (1 − g).
A inclut les traitements de la piste en amont du départ. Le rapport d’énergie
est mesuré en parallèle avec et sans pondération K, sans porte de bruit.
"""

from __future__ import annotations

import math
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, correlate, sosfilt

AUDIO_EXT = {".aif", ".aiff", ".wav", ".flac", ".m4a"}
CODED_EXT = {".m4a"}  # acceptés, mais avertissement « bruit de codage »

OCTAVE_CENTERS = (125, 250, 500, 1000, 2000, 4000, 8000)

DB_EPS = 1e-12
PEAK_CLIP_DB = -0.1        # pic ≥ ce seuil → écrêtage possible
TAIL_WINDOW_S = 0.5        # dernière demi-seconde
TAIL_LIMIT_DB = -80.0      # niveau max acceptable en fin de W0
S1_MIN_DB = 6.0            # |s1| plus petit → calcul peu précis
R_RANGE_DB = (-20.0, 10.0) # r attendu
LINEARITY_TOL_DB = 1.0     # tolérance validation de linéarité
CONTROL_LAG_S = 0.1        # fenêtre du décalage de contrôle (corrélation croisée)


class AnalysisError(Exception):
    """Erreur bloquante (exports incompatibles, fichier illisible, s1 nul...)."""


class LinearityError(AnalysisError):
    """Erreur liée au 3ᵉ export (linéarité) : l'analyse principale reste valide."""


def parse_db(value) -> float:
    """Lire les décimales françaises et les signes moins typographiques."""
    number = float(str(value).strip().replace("−", "-").replace("–", "-").replace(",", "."))
    if not math.isfinite(number) or abs(number) > 300:
        raise ValueError("Le niveau doit être compris entre −300 et +300 dB.")
    return number


@contextmanager
def _audio(path, warnings):
    """Ouvrir un flux audio et libérer aussi la conversion temporaire en cas d’erreur."""
    path = Path(path)
    if not path.is_file():
        raise AnalysisError(f"Fichier introuvable — {path.name}")
    source = path
    try:
        if path.suffix.lower() in CODED_EXT:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                source = Path(tmp.name)
            try:
                subprocess.run(["afconvert", "-f", "WAVE", "-d", "LEF32", str(path.resolve()), str(source)],
                               check=True, capture_output=True, timeout=600)
            except (OSError, subprocess.SubprocessError) as exc:
                raise AnalysisError(f"Conversion M4A impossible pour « {path.name} ». "
                                    "Utilisez afconvert sur macOS ou fournissez un WAV.") from exc
            warnings.append(f"{path.name} — fichier compressé (m4a). Pour éviter le bruit de codage, "
                            "utilisez un export AIFF ou WAV en 24 bits ou en virgule flottante.")
        with sf.SoundFile(str(source)) as stream:
            if not len(stream):
                raise AnalysisError(f"Fichier vide — {path.name}")
            if not 4000 <= stream.samplerate <= 768000 or not 1 <= stream.channels <= 8:
                raise AnalysisError(f"Format non pris en charge pour « {path.name} » "
                                    f"({stream.samplerate} Hz, {stream.channels} canaux).")
            yield stream
    except (RuntimeError, OSError) as exc:
        raise AnalysisError(f"Lecture audio impossible pour « {path.name} ».") from exc
    finally:
        if source != path:
            source.unlink(missing_ok=True)


def _read(stream, n):
    samples = stream.read(n, dtype="float64", always_2d=True)
    if len(samples) != n or not np.isfinite(samples).all() or np.max(np.abs(samples)) > 1e12:
        raise AnalysisError(f"Signal tronqué ou valeurs invalides dans « {Path(stream.name).name} ».")
    return samples


def read_audio(path):
    """Lire un export complet en mémoire pour les clients Python et les essais courts."""
    warnings = []
    with _audio(path, warnings) as stream:
        return _read(stream, len(stream)), stream.samplerate, warnings


def _k_filters(sr):
    """Coefficients BS.1770 (pré-accentuation K) re-bilinéarisés à la fréquence d'échantillonnage."""
    # étage 1 : high shelf (+4 dB)
    f0, gain_db, q = 1681.9744509555319, 3.99984385397, 0.7071752369554193
    k = math.tan(math.pi * f0 / sr)
    vh = 10.0 ** (gain_db / 20.0)
    vb = vh ** 0.499666774155
    a0 = 1.0 + k / q + k * k
    b1 = np.array([(vh + vb * k / q + k * k) / a0,
                   2.0 * (k * k - vh) / a0,
                   (vh - vb * k / q + k * k) / a0])
    a1 = np.array([1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0])
    # étage 2 : high pass ~38 Hz
    f0, q = 38.13547087613982, 0.5003270373253953
    k = math.tan(math.pi * f0 / sr)
    a0 = 1.0 + k / q + k * k
    b2 = np.array([1.0, -2.0, 1.0]) / a0
    a2 = np.array([1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0])
    return (b1, a1), (b2, a2)


def _energy(signal):
    return float(np.einsum("ij,ij->", signal, signal))


def _ratio(num, den):
    if min(num, den) <= DB_EPS:
        return math.nan
    return 10 * math.log10(num / den)


class _Filter:
    """Intégrer les énergies de R et A en conservant l’état IIR entre blocs."""

    def __init__(self, sos, channels):
        self.sos = sos
        self.state = np.zeros((len(sos), 2, 2 * channels))
        self.reverb = self.direct = 0.0
        self.channels = channels

    def add(self, signals):
        filtered, self.state = sosfilt(self.sos, signals, axis=0, zi=self.state)
        self.reverb += _energy(filtered[:, :self.channels])
        self.direct += _energy(filtered[:, self.channels:])

    def ratio(self):
        return _ratio(self.reverb, self.direct)


def _octaves(sr, channels):
    for center in OCTAVE_CENTERS:
        lo = center / math.sqrt(2.0)
        hi = min(center * math.sqrt(2.0), sr * 0.49)
        if lo < hi:
            sos = butter(2, [lo, hi], btype="band", fs=sr, output="sos")
            yield {"band": center, "lo": round(lo, 1), "hi": round(hi, 1)}, _Filter(sos, channels)


def _control_offset(w0, w1, mean0, mean1):
    """Corrélation centrée sur ±100 ms, sans décaler les signaux mesurés.

    Chaque échantillon de W0 contribue une seule fois. La marge de W1 donne
    les mêmes produits aux jonctions que sur une corrélation intégrale.
    """
    n = len(w0)
    if n < 4:
        return 0
    limit = min(int(CONTROL_LAG_S * w0.samplerate), n - 1)
    scores = np.zeros(2 * limit + 1)
    block = 1 << 17
    w0.seek(0)
    for start in range(0, n, block):
        end = min(start + block, n)
        x = _read(w0, end - start).mean(axis=1) - mean0
        left, right = max(0, start - limit), min(n, end + limit)
        w1.seek(left)
        y = _read(w1, right - left).mean(axis=1) - mean1
        y = np.pad(y, (left - start + limit, end + limit - right))
        scores += correlate(y, x, mode="valid", method="fft")
    best = int(np.argmax(scores))
    if scores[best] <= max(0, scores[limit] * (1 + CONTROL_MARGIN)):
        return 0
    return best - limit


IDENTICAL_REL_DB = -80.0
CONTROL_MARGIN = 0.05


def _measure(w0, w1, send, *, diagnostics):
    sr, channels, n = w0.samplerate, w0.channels, len(w0)
    if w1.samplerate != sr:
        raise AnalysisError(f"fréquences d'échantillonnage différentes ({sr} et {w1.samplerate} Hz)")
    if len(w1) != n:
        raise AnalysisError(f"durées différentes ({n} et {len(w1)} échantillons). "
                            "Vérifiez les limites de la zone exportée.")
    if w1.channels != channels:
        raise AnalysisError(f"nombre de canaux différent ({channels} et {w1.channels})")
    g = 10.0 ** (send / 20.0)
    if abs(1 - g) < 1e-6:
        raise AnalysisError("L’envoi du second export est trop proche de 0 dB.")
    k = _Filter(np.array([np.concatenate(stage) for stage in _k_filters(sr)]), channels)
    bands = list(_octaves(sr, channels)) if diagnostics else []
    win = int(round(TAIL_WINDOW_S * sr))
    block = win * max(1, (1 << 17) // win)
    direct = reverb = peak0 = peak1 = sum0 = sum1 = e0 = tail_energy = 0.0
    tail = []
    w0.seek(0)
    for start in range(0, n, block):
        count = min(block, n - start)
        x, y = _read(w0, count), _read(w1, count)
        r = (x - y) / (1 - g)
        a = x - r
        reverb += _energy(r)
        direct += _energy(a)
        signals = np.concatenate((r, a), axis=1)
        k.add(signals)
        if not diagnostics:
            continue
        peak0 = max(peak0, float(np.max(np.abs(x))))
        peak1 = max(peak1, float(np.max(np.abs(y))))
        sum0 += float(x.sum())
        sum1 += float(y.sum())
        e0 += _energy(x)
        if start + count > n - win:
            tail_energy += _energy(x[max(0, n - win - start):])
        for _, filt in bands:
            filt.add(signals)
        for pos in range(0, count, win):
            segment = r[pos:pos + win]
            if len(segment) < int(sr * 0.1) and tail:
                break
            db = 10 * math.log10(_energy(segment) / len(segment) + DB_EPS)
            tail.append({"t": round((start + pos) / sr, 2), "db": round(db, 1)})
    result = {"r_energy": _ratio(reverb, direct), "r_k": k.ratio(), "g": g}
    if not diagnostics:
        return result
    if e0 <= DB_EPS:
        raise AnalysisError("W0 est silencieux. Vérifiez l’export à 0 dB.")
    diff = reverb * (1 - g) ** 2
    if diff < e0 * 10 ** (IDENTICAL_REL_DB / 10):
        raise AnalysisError("W0 et W1 sont identiques ou presque. Vérifiez l’envoi du second export.")
    return {
        **result,
        "peak_w0_db": 20 * math.log10(peak0 + DB_EPS),
        "peak_w1_db": 20 * math.log10(peak1 + DB_EPS),
        "tail_level_db": 10 * math.log10(tail_energy / min(n, win) + DB_EPS),
        "offset": _control_offset(w0, w1, sum0 / (n * channels), sum1 / (n * channels)),
        "tail": tail,
        "octaves": [{**spec, "r_db": round(filt.ratio(), 2)} for spec, filt in bands],
    }


def _control(w0, w2_path, s2, s1, main, warns):
    try:
        s2 = parse_db(s2)
        with _audio(w2_path, warns) as w2:
            check = _measure(w0, w2, s2, diagnostics=False)
    except (AnalysisError, ValueError) as exc:
        raise LinearityError(str(exc)) from exc
    delta = check["r_k"] - main["r_k"]
    ok = s2 != s1 and math.isfinite(delta) and abs(delta) < LINEARITY_TOL_DB
    if s2 == s1:
        warns.append("linéarité non vérifiable. Choisissez un autre niveau d’envoi pour le troisième export.")
    elif not ok:
        reason = f"écart de {delta:+.1f} dB" if math.isfinite(delta) else "énergie insuffisante"
        warns.append(f"linéarité non confirmée ({reason}). Vérifiez les trois exports.")
    return {"s2": s2, "r2_energy": round(check["r_energy"], 2), "r2_k": round(check["r_k"], 2),
            "delta_k": round(delta, 2), "delta_energy": round(check["r_energy"] - main["r_energy"], 2),
            "ok": ok}


def analyze_pair(w0_path, w1_path, s1, name="", w2_path=None, s2=None):
    """Analyser deux exports et, si fourni, contrôler un troisième niveau d’envoi."""
    try:
        s1 = parse_db(s1)
    except ValueError as exc:
        raise AnalysisError("Niveau d’envoi invalide pour W1.") from exc
    warns = []
    with _audio(w0_path, warns) as w0, _audio(w1_path, warns) as w1:
        sr, n = w0.samplerate, len(w0)
        measured = _measure(w0, w1, s1, diagnostics=True)
        linearity = _control(w0, w2_path, s2, s1, measured, warns) if w2_path else None
    if abs(s1) < S1_MIN_DB:
        warns.append(f"|s1| = {abs(s1):.1f} dB. Le calcul devient peu précis. "
                     "Augmentez l’écart entre les deux niveaux d’envoi.")
    for label in ("W0", "W1"):
        pk = measured[f"peak_{label.lower()}_db"]
        if pk >= PEAK_CLIP_DB:
            warns.append(f"pic de {label} à {pk:+.1f} dBFS, écrêtage possible. Réduisez le niveau avant export.")
    if measured["tail_level_db"] > TAIL_LIMIT_DB:
        warns.append(f"fin de W0 à {measured['tail_level_db']:.1f} dBFS, queue possiblement tronquée. "
                     "Prolongez la fin de la zone exportée.")
    if measured["offset"]:
        warns.append(f"décalage de contrôle de {measured['offset']:+d} échantillons. "
                     "Vérifiez le point de départ. Le calcul conserve l’alignement d’origine.")
    for label, key in (("pondéré K", "r_k"), ("brut", "r_energy")):
        val = measured[key]
        if math.isfinite(val) and not R_RANGE_DB[0] <= val <= R_RANGE_DB[1]:
            warns.append(f"r {label} = {val:+.1f} dB hors de la plage habituelle, résultat inhabituel. "
                         "Vérifiez les réglages des deux exports.")
            break
    return {
        **measured,
        "name": name or Path(w0_path).stem,
        "w0": os.fspath(w0_path), "w1": os.fspath(w1_path),
        "w2": os.fspath(w2_path) if w2_path else None,
        "s1": s1, "sr": sr, "duration": round(n / sr, 3), "n_samples": n,
        **{k: round(measured[k], 3) for k in ("r_energy", "r_k")},
        **{k: round(measured[k], 2) for k in ("peak_w0_db", "peak_w1_db")},
        "rho_energy": round(measured["r_energy"] + s1, 3),
        "rho_k": round(measured["r_k"] + s1, 3),
        "tail_level_db": round(measured["tail_level_db"], 1),
        "s2": (linearity or {}).get("s2"),
        "linearity": linearity,
        "warnings": warns,
    }
