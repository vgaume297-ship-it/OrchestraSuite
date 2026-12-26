"""Bout en bout sur le fichier réel « big_band_mix.mid »
(37 instruments, 6520 notes, 60 BPM, 276 s)."""

from __future__ import annotations

import base64
import time

import pytest

from conftest import real_file
from suite.humanizer.api import create_router
from test_humanizer_utils import load, max_onset_shift_ms, note_counts

pytestmark = pytest.mark.slow

HEAVY = {
    "default": {
        "velocity_std": 25, "accent_strength": 12, "timing_std_ms": 40, "timing_noise_model": "arfima",
        "swing": 1.0, "swing_unit": 0.5, "swing_ratio": 3.0, "drift_amount": 30, "gap_ms": 20,
        "generate_cc": [1, 11], "generate_cc_mode": "always", "humanize_cc": [6],
        "curve_auto_generate": True, "curve_target_strength": 0.4,
    },
    # Jazz Guitar : 280 notes en hauteur 24 (keyswitches) à ne pas toucher
    "tracks": {"29": {"exclude_below": 25}},
}


@pytest.fixture(scope="module")
def source():
    return real_file("Articulations", "big_band_mix.mid").read_bytes()


def _run(router_client, source, config, seed=11):
    client = router_client(create_router)
    up = client.post("/api/humanizer/upload", files={"file": ("big_band.mid", source, "audio/midi")})
    assert up.status_code == 200, up.text
    t0 = time.perf_counter()
    r = client.post("/api/humanizer/humanize", json={"config": config, "seed": seed})
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200, r.text
    return up.json(), r.json(), elapsed


def test_file_facts(source):
    pm = load(source)
    assert len(pm.instruments) == 37
    assert sum(note_counts(pm)) == 6520
    assert pm.get_tempo_changes()[1][0] == pytest.approx(60.0)
    assert pm.get_end_time() == pytest.approx(276.0, abs=0.1)


@pytest.mark.parametrize("config,max_shift_ms", [({}, 60.0), (HEAVY, 600.0)], ids=["defauts", "lourd"])
def test_humanize_real_file(router_client, source, config, max_shift_ms):
    info, body, elapsed = _run(router_client, source, config)
    assert elapsed < 10.0
    assert body["writer"] == "surgical", body.get("writer_detail")
    assert info["pistes"][35]["nom"] == "Güiro"

    pm_in, pm_out = load(source), load(base64.b64decode(body["midi_b64"]))
    assert note_counts(pm_out) == note_counts(pm_in)
    for a, b in zip(pm_in.instruments, pm_out.instruments):
        assert sorted(n.pitch for n in a.notes) == sorted(n.pitch for n in b.notes)
        assert all(1 <= n.velocity <= 127 and n.end > n.start for n in b.notes)
    shift = max_onset_shift_ms(pm_in, pm_out)
    assert 0 < shift < max_shift_ms
    assert list(pm_out.get_tempo_changes()[0]) == list(pm_in.get_tempo_changes()[0])
    assert list(pm_out.get_tempo_changes()[1]) == pytest.approx(list(pm_in.get_tempo_changes()[1]))
    assert [(t.numerator, t.denominator) for t in pm_out.time_signature_changes] == [(4, 4)]
    assert [k.key_number for k in pm_out.key_signature_changes] == [k.key_number for k in pm_in.key_signature_changes]
    assert body["stats"]["notes_traitees"] == (6520 if not config else 6520 - 280)

    if config is HEAVY:
        ks_in = sorted((n.start, n.end, n.velocity) for n in pm_in.instruments[29].notes if n.pitch == 24)
        ks_out = sorted((n.start, n.end, n.velocity) for n in pm_out.instruments[29].notes if n.pitch == 24)
        assert len(ks_out) == 280 and ks_out == pytest.approx(ks_in, abs=1e-3)
        cc_numbers = {c.number for i in pm_out.instruments for c in i.control_changes}
        assert {1, 11} <= cc_numbers
        assert body["generated_curves"]
