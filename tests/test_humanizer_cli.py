"""Ligne de commande : python -m suite.humanizer.humanize_midi."""

from __future__ import annotations

import json
import subprocess
import sys

from conftest import ROOT
from suite.humanizer import humanize_midi as E
from test_humanizer_utils import build_midi, load, messages, note_counts


def _write_sample(path):
    notes = [(1, 0, 60 + k % 5, k * 240, k * 240 + 200, 80) for k in range(32)]
    notes += [(2, 1, 50, k * 480, k * 480 + 300, 70) for k in range(16)]
    path.write_bytes(build_midi(notes, n_tracks=2, track_names=["Flute", "Cello"]))
    return path


def test_module_entry_point_lists_tracks(tmp_path):
    src = _write_sample(tmp_path / "in.mid")
    proc = subprocess.run([sys.executable, "-m", "suite.humanizer.humanize_midi", str(src), "--list-tracks"],
                          cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    assert "Flute" in proc.stdout and "Cello" in proc.stdout
    assert not (tmp_path / "out.mid").exists()


def test_cli_humanizes_with_surgical_writer(tmp_path):
    src = _write_sample(tmp_path / "in.mid")
    out = tmp_path / "out.mid"
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"default": {"velocity_std": 500, "bidon": 1}, "tracks": {"Cello": {"enabled": False}}}))
    assert E.main([str(src), str(out), "--config", str(cfg), "--seed", "3", "--timing-std-ms", "15"]) == 0
    assert note_counts(load(out.read_bytes())) == note_counts(load(src.read_bytes()))
    before, after = messages(src.read_bytes()), messages(out.read_bytes())
    assert after[2] == before[2]          # piste désactivée par nom : événements identiques
    assert after[1] != before[1]


def test_cli_config_sanitized_and_cli_overrides(tmp_path):
    cfg = tmp_path / "cfg.json"
    cfg.write_text(json.dumps({"default": {"velocity_std": 500, "bidon": 1, "timing_std_ms": 5}}))
    args = E.parse_args(["in.mid", "out.mid", "--config", str(cfg), "--timing-std-ms", "15",
                         "--generate-cc", "1,11", "--swing-unit", "0.5"])
    config, fixes = E.build_cli_config(args)
    assert config["default"]["velocity_std"] == 40.0          # borné
    assert config["default"]["timing_std_ms"] == 15.0         # l'option l'emporte sur le fichier
    assert config["default"]["generate_cc"] == [1, 11]
    assert config["default"]["swing_unit"] == 0.5
    assert any("bidon" in f for f in fixes)


def test_cli_tracks_filter_does_not_mutate_config(tmp_path):
    src = _write_sample(tmp_path / "in.mid")
    config = {"default": {}, "tracks": {"0": {"velocity_std": 2.0}}}
    snapshot = json.loads(json.dumps(config))
    assert E.process_one_file(str(src), str(tmp_path / "o.mid"), config, 1, {0}, dry_run=False)
    assert config == snapshot
    before, after = messages(src.read_bytes()), messages((tmp_path / "o.mid").read_bytes())
    assert after[2] == before[2]  # piste 1 hors filtre : intacte


def test_cli_errors(tmp_path):
    assert E.main([str(tmp_path / "absent.mid"), str(tmp_path / "o.mid")]) == 1
    assert E.main([str(tmp_path / "absent.mid")]) == 1
