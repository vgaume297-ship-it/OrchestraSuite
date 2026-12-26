"""Contrôles croisés sur des signaux déterministes, sans média externe."""

import json

import numpy as np
import pyloudnorm as pyln
import pytest
import soundfile as sf
from scipy.signal import resample_poly

from suite.calibration.step1 import true_peak_db as array_peak
from suite.core.audio import browser_preview
from suite.core.files import atomic_output, safe_filename
from suite.tonalmatch.analysis.render import apply_eq, gain_for_preview, integrated_loudness, true_peak_db
from suite.tonalmatch.analysis.solo import bandpass_solo


@pytest.mark.parametrize("index", [0, 7, 63, 64, 65, 127, 128, 511])
def test_peak_matches_continuous_reference(tmp_path, index):
    y = np.zeros((512, 2))
    y[index, 1] = -0.85
    if index:
        y[index - 1, 1] = -0.83
    path = tmp_path / "pic.wav"
    sf.write(path, y, 48000, subtype="DOUBLE")
    ref = 20 * np.log10(np.max(np.abs(resample_poly(y, 4, 1, axis=0))))
    assert true_peak_db(path, block=64) == pytest.approx(ref, abs=1e-8)
    assert array_peak(y, block=64) == pytest.approx(ref, abs=1e-8)


def test_loudness_and_excerpt_match_meter(tmp_path):
    path = tmp_path / "paliers.wav"
    rate = 48000
    y = np.random.default_rng(42).standard_normal((rate * 8, 2))
    y *= np.repeat([0.1, 0.00001, 0.02, 0.09], rate * 2)[:, None]
    sf.write(path, y, rate, subtype="DOUBLE")
    meter = pyln.Meter(rate)
    assert integrated_loudness(path) == pytest.approx(meter.integrated_loudness(y), abs=1e-6)
    assert integrated_loudness(path, bounds=(2, 6)) == pytest.approx(
        meter.integrated_loudness(y[2 * rate:6 * rate]), abs=1e-6)
    short = tmp_path / "court.wav"
    sf.write(short, y[:4000], rate)
    json.dumps(gain_for_preview(short, short), allow_nan=False)


def test_intermediate_headroom_survives_round_trip(tmp_path):
    src, hot, out = (tmp_path / f"{n}.wav" for n in ("in", "hot", "out"))
    data = np.linspace(-0.96, 0.96, 70000)
    sf.write(src, data, 44100, subtype="FLOAT")
    report = apply_eq(src, hot, [], gain_db=9.0, subtype="FLOAT")
    assert report["peak_db"] > 8.5 and report["clipped_samples"] == 0
    apply_eq(hot, out, [], gain_db=-9.0)
    assert np.max(np.abs(sf.read(out)[0] - data)) < 3e-7
    with pytest.raises(ValueError):
        bandpass_solo(src, out, f=30000)
    with pytest.raises(ValueError):
        low_rate = tmp_path / "low.wav"
        sf.write(low_rate, data, 16000)
        bandpass_solo(low_rate, out, f=9000)


def test_atomic_replace_and_streamed_aiff(tmp_path):
    name = safe_filename("é" * 200 + ".aiff")
    assert name.endswith(".aiff") and len(name.encode()) <= 200
    assert "\n" not in safe_filename("a\nb.txt")
    source = tmp_path / name
    y = np.linspace(-0.5, 0.5, 150001)
    sf.write(source, y, 48000, subtype="PCM_24")
    wav = browser_preview(source, tmp_path / "listen")
    assert wav.suffix == ".wav" and sf.info(wav).subtype == "PCM_24"
    assert np.array_equal(sf.read(wav)[0], sf.read(source)[0])
    with pytest.raises(OSError):
        with atomic_output(wav) as part:
            part.write_bytes(b"partial")
            raise OSError("interruption")
    assert list(wav.parent.iterdir()) == [wav]
    assert len(sf.read(wav)[0]) == len(y)


@pytest.mark.parametrize("rate,duration,skip", [(48000, 4.977, 50), (44100, 6.43, 0), (96000, .249, 240)])
def test_mesure_fichier_et_memoire(tmp_path, rate, duration, skip):
    from suite.calibration.step1 import measure, measure_file

    data = np.random.default_rng(42).normal(0, .1, (int(rate * duration), 2))
    path = tmp_path / "cal.wav"
    sf.write(path, data, rate, subtype="DOUBLE")
    stats, lufs, fallback = measure_file(path, skip)
    result = measure(data, rate, skip)
    assert [lufs, stats["peak"], stats["duration"]] == pytest.approx(result[:3], abs=1e-8)
    assert fallback == result[3]
    if duration >= 0.4:
        reference = pyln.Meter(rate).integrated_loudness(data[int(rate * skip / 1000):])
        assert lufs == pytest.approx(reference, abs=1e-6)
    else:
        assert fallback and lufs == pytest.approx(measure(data, rate, 0)[0])


def test_mesure_silence_et_signal_non_fini(tmp_path):
    from suite.calibration.step1 import measure_file

    path = tmp_path / "cal.wav"
    sf.write(path, np.zeros(48000), 48000, subtype="FLOAT")
    stats, lufs, fallback = measure_file(path, 0)
    assert lufs == -120.0 and fallback
    sf.write(path, np.array([0.0, np.nan, 0.5]), 48000, subtype="FLOAT")
    with pytest.raises(ValueError):
        measure_file(path, 0, stats)


def test_tutti_sans_discontinuite_et_sans_ecretage(tmp_path, monkeypatch):
    from suite.calibration import mix

    monkeypatch.setattr(mix, "MIX_BLOCK", 4103)
    x = np.random.default_rng(1337).normal(0, 0.35, 78109)
    y = np.random.default_rng(21).normal(0, 0.25, (95000, 2))
    a, b, out = (tmp_path / f"{n}.wav" for n in ("A", "B", "tutti"))
    sf.write(a, x, 44100, subtype="DOUBLE")
    sf.write(b, y, 48000, subtype="DOUBLE")
    expected = y.copy()
    converted = resample_poly(x, 160, 147)
    expected[:len(converted)] += converted[:, None]
    actual, sr, _ = mix.mix_files([a, b])
    assert sr == 48000 and np.max(np.abs(actual - expected)) < 1e-10
    expected, attenuation = mix.normalize_true_peak(expected, -2.0)
    info = mix.write_mix([a, b], out, -2.0)
    assert info["attenuation_db"] == round(attenuation, 2) < 0
    assert np.max(np.abs(sf.read(out)[0] - expected)) < 1.3e-7
    assert true_peak_db(out) == pytest.approx(-2.0, abs=1e-4)
    with pytest.raises(mix.MixCancelled):
        mix.write_mix([a, b], tmp_path / "interrompu.wav", should_cancel=lambda: True)


def test_aifc_type_de_compression():
    from suite.calibration.aiff_chunks import _aifc_compression

    assert _aifc_compression([(b"COMM", bytes(18) + b"NONE")]) == b"NONE"
    assert _aifc_compression([(b"COMM", bytes(18))]) is None
