"""Fixtures communes de TonalMatch."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from scipy.signal import butter, lfilter, sosfilt

from suite.tonalmatch.analysis import analyze_file

RATE = 44100


@pytest.fixture
def client(app_client):
    return app_client


@pytest.fixture
def make_wav(tmp_path):
    """Écrit un WAV (WAV stéréo 44,1 kHz) et renvoie son chemin."""

    def make(name: str, data: np.ndarray, rate: int = RATE) -> Path:
        path = tmp_path / name
        sf.write(str(path), np.asarray(data, dtype=np.float32), rate, format="WAV", subtype="PCM_24")
        return path

    return make


def pink_noise(n: int, seed: int = 7) -> np.ndarray:
    """Bruit rose (pente −3 dB/octave) : spectre plat en échelle logarithmique."""
    rng = np.random.default_rng(seed)
    white = rng.standard_normal(n)
    spec = np.fft.rfft(white)
    freqs = np.fft.rfftfreq(n, 1.0 / RATE)
    scale = np.ones_like(freqs)
    scale[1:] = 1.0 / np.sqrt(freqs[1:])
    scale[0] = 0.0
    out = np.fft.irfft(spec * scale, n)
    out /= np.max(np.abs(out)) + 1e-12
    return out


def _pink(rng, n):
    w = rng.standard_normal(n)
    p = lfilter([0.049922035, -0.095993537, 0.050612699, -0.004408786],
                [1, -2.494956002, 2.017265875, -0.522189400], w)
    return p / np.std(p)


def _am(rng, n):
    t = np.arange(n) / RATE
    return 0.35 + 0.65 * (0.5 + 0.5 * np.sin(2 * np.pi * t / 9 + rng.uniform(0, 6))) ** 1.5


def _shape(x, hp=None, lp=None, bass_db=0, hf_db=0):
    if hp: x = sosfilt(butter(2, hp, 'hp', fs=RATE, output='sos'), x)
    if lp: x = sosfilt(butter(4, lp, 'lp', fs=RATE, output='sos'), x)
    if bass_db: x = x + (10 ** (bass_db / 20) - 1) * sosfilt(butter(2, 100, 'lp', fs=RATE, output='sos'), x)
    if hf_db: x = x + (10 ** (hf_db / 20) - 1) * sosfilt(butter(2, 6000, 'hp', fs=RATE, output='sos'), x)
    return x


def _mk(tmp, name, x):
    sf.write(tmp / f"{name}.wav", x / np.max(np.abs(x)) * 0.9, RATE, subtype="PCM_24")
    return analyze_file(str(tmp / f"{name}.wav"))


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    d = tmp_path_factory.mktemp("c2")
    rng = np.random.default_rng(7)
    n = RATE * 60
    A = _shape(_pink(rng, n), hp=55, lp=14000) * _am(rng, n)          # peu de grave, coupe 14 kHz
    B = _shape(_pink(rng, n), hp=25, lp=16000, bass_db=7, hf_db=3) * _am(rng, n)
    return d, _mk(d, "a", A), _mk(d, "b", B)


@pytest.fixture(scope="module")
def two_timbres(tmp_path_factory):
    """Deux timbres très différents, tous deux pleins (aucune zone vide) : une correction doit être proposée."""
    d = tmp_path_factory.mktemp("c2t")
    rng = np.random.default_rng(11)
    n = RATE * 60
    A = _shape(_pink(rng, n), hp=30, lp=18000, bass_db=-6, hf_db=-5) * _am(rng, n)
    B = _shape(_pink(rng, n), hp=30, lp=18000, bass_db=3, hf_db=4) * _am(rng, n)
    return d, _mk(d, "a", A), _mk(d, "b", B)
