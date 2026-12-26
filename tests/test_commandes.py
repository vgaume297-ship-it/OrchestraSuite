"""Les commandes n'écrasent ni les sources ni une autre sortie du même lot."""

import os
import runpy
import sys

import pytest

from suite.articulations import dispatch_by_articulation, merge_tracks_by_name
from suite.core.files import atomic_output, validate_outputs
from suite.humanizer import humanize_midi
from suite.sendcal import cli
from test_humanizer_utils import build_midi


def test_midi_refuse_le_chemin_source_et_les_rapports_ambigus(tmp_path):
    source = tmp_path / "source.mid"
    alias = tmp_path / "alias.mid"
    target = tmp_path / "sortie.mid"
    data = build_midi([(1, 0, 60, 0, 240, 80)], n_tracks=1, track_names=["Flute"])
    source.write_bytes(data)
    os.link(source, alias)
    assert merge_tracks_by_name.main([str(source), str(alias)]) != 0
    assert dispatch_by_articulation.main([str(source), str(source)]) != 0
    assert dispatch_by_articulation.main([str(source), str(target), "--report", str(source)]) != 0
    assert dispatch_by_articulation.main([str(source), str(target), "--report", str(target)]) != 0
    assert humanize_midi.main([str(source), str(source)]) != 0
    assert source.read_bytes() == alias.read_bytes() == data and not target.exists()
    assert merge_tracks_by_name.main([str(source), str(source), "--dry-run"]) == 0
    assert humanize_midi.main([str(source), str(source), "--dry-run"]) == 0


def test_collision_lot_avant_toute_ecriture(tmp_path):
    for sub in ("a", "b"):
        folder = tmp_path / sub
        folder.mkdir()
        (folder / "meme.mid").write_bytes(b"donnees preservees")
    dest = tmp_path / "sortie"
    assert humanize_midi.main([str(tmp_path / "*" / "*.mid"), str(dest), "--batch"]) == 1
    assert not dest.exists()


def test_refus_remplacement_export_audio_et_double_destination(tmp_path):
    first, second, check = [tmp_path / (name + ".wav") for name in ("source", "mesure", "controle")]
    for item in (first, second, check):
        item.write_bytes(b"original")
    args = ["--pair", "Violon", str(first), str(second), "-15", "--linearity", "Violon", str(check), "-24"]
    for item in (first, second, check):
        assert cli.main([*args, "--out", str(item)]) == 2
        assert item.read_bytes() == b"original"
    dest = str(tmp_path / "rapport")
    assert cli.main([*args, "--out", dest, "--json", dest]) == 2


def test_rapport_precedent_conserve_apres_echec(tmp_path):
    previous = tmp_path / "ancien.json"
    previous.write_bytes(b"{}")
    with pytest.raises(OSError):
        with atomic_output(previous) as temp:
            temp.write_bytes(b"incomplet")
            raise OSError("Disque plein")
    assert previous.read_bytes() == b"{}"
    assert not temp.exists()
    with pytest.raises(ValueError):
        validate_outputs([], [tmp_path])
    link = tmp_path / "lien.json"
    link.symlink_to(previous)
    with pytest.raises(ValueError):
        validate_outputs([], [link])


def test_point_entree_reverberation(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["suite.sendcal", "--help"])
    with pytest.raises(SystemExit) as exc:
        runpy.run_module("suite.sendcal", run_name="__main__")
    assert exc.value.code == 0
    assert "--pair" in capsys.readouterr().out
