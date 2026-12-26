"""Bout en bout sur les fichiers réels, fusion par nom et scripts en ligne de commande."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from conftest import ROOT, real_file
from suite.articulations.dispatch_by_articulation import DispatchOptions, dispatch_pm
from suite.articulations.merge_tracks_by_name import merge_bytes, merge_pm
from suite.core.midi import display_name, load_midi, track_info, write_midi
from test_articulations_midi import build_midi

QUATUOR = "quatuor_articulations.mid"
BIG_BAND = "big_band_mix.mid"


def all_notes(pm):
    """Notes de tout le fichier en ticks (indépendant de la répartition en pistes)."""
    return sorted((pm.time_to_tick(n.start), pm.time_to_tick(n.end), n.pitch, n.velocity)
                  for i in pm.instruments for n in i.notes)


def all_notes_s(pm):
    return sorted((n.start, n.end, n.pitch) for i in pm.instruments for n in i.notes)


def pipeline(name, **opts):
    data = real_file("Articulations", name).read_bytes()
    src = load_midi(data)
    pm = load_midi(data)
    merge_pm(pm)
    pm = load_midi(write_midi(pm))
    result = dispatch_pm(pm, DispatchOptions(**opts))
    out = load_midi(write_midi(pm))
    return src, out, result


@pytest.mark.parametrize("name,count", [(QUATUOR, 868), (BIG_BAND, 6520)])
def test_notes_and_durations_conserved(name, count):
    src, out, _ = pipeline(name)
    assert len(all_notes(out)) == count
    assert all_notes(src) == all_notes(out)
    tick_s = 60.0 / (max(src.get_tempo_changes()[1]) * src.resolution)
    for (s1, e1, p1), (s2, e2, p2) in zip(all_notes_s(src), all_notes_s(out)):
        assert p1 == p2 and abs(s1 - s2) <= tick_s and abs((e1 - s1) - (e2 - s2)) <= tick_s
    assert out.get_end_time() == pytest.approx(src.get_end_time(), abs=1e-6)
    assert list(out.get_tempo_changes()[1]) == list(src.get_tempo_changes()[1])


def test_big_band_articulated_tracks_untouched_by_default():
    src, out, result = pipeline(BIG_BAND)
    def sig(pm):
        return {i.name: ([(n.start, n.end, n.pitch, n.velocity) for n in i.notes], track_info(i).channel)
                for i in pm.instruments}
    before, after = sig(src), sig(out)
    articulated = [n for n in before if " " in n and display_name(n).split()[-1] in
                   {"Legato", "Long", "Staccato", "Tenuto", "Marcato", "Staccatissimo"}]
    assert len(articulated) == 27
    for n in articulated:
        assert after[n] == before[n], n
    for n in ("Piano right hand", "Piano left hand", "Jazz Guitar", "Congas", "GÃ¼iro"):
        assert after[n] == before[n], n
    dispatched = [e["instrument"] for e in result["log"] if e["action"] == "dispatchee"]
    assert dispatched == ["Contrabass"]


def test_big_band_with_catalog_keeps_every_track():
    from suite.articulations.validate_articulations import catalog_instruments, load_catalog
    cat = catalog_instruments(load_catalog(real_file("Articulations", "Big Band - Articulations.rtf")))
    src, out, result = pipeline(BIG_BAND, catalog=cat)
    assert [i.name for i in out.instruments] == [i.name for i in src.instruments]
    assert result["instruments_dispatches"] == 0


def test_quatuor_dispatched_into_named_tracks():
    src, out, result = pipeline(QUATUOR)
    names = [display_name(i.name) for i in out.instruments]
    bases = ("Violin I", "Violin II", "Viola", "Violoncello")
    labels = {"Legato", "Long", "Staccato", "Staccatissimo", "Marcato", "Spiccato", "Pizzicato", "Tremolo"}
    for name in names:
        base, art = name.rsplit(" ", 1)
        assert base in bases and art in labels, name
    assert len(names) == len(set(names)) and len(names) > 4
    # canal et programme hérités de la piste source
    for inst in out.instruments:
        base = inst.name.rsplit(" ", 1)[0]
        assert inst.program == 48
        assert track_info(inst).channel == bases.index(base)
    assert result["resume"]["total_notes"] == 868


def test_merge_groups_fragments():
    frag = lambda t0, p: [(t0, "on", p, 80), (t0 + 240, "off", p, 0)]
    data = build_midi([
        ("Alto saxophones", 0, 65, frag(0, 60) + [(0, "cc", 11, 90)]),
        ("Horns", 1, 60, frag(0, 50)),
        ("Alto saxophones", 0, 65, frag(480, 62)),
        ("Alto saxophones", 0, 65, frag(960, 64) + [(960, "pb", 300, 0)]),
        ("Horns", 1, 60, frag(480, 52)),
    ])
    out, stats = merge_bytes(data)
    assert (stats["pistes_avant"], stats["pistes_apres"]) == (5, 2)
    assert stats["notes_avant"] == stats["notes_apres"] == 5
    assert [(f["nom"], f["fragments"]) for f in stats["fusions"]] == [("Alto saxophones", 3), ("Horns", 2)]
    pm = load_midi(out)
    sax = pm.instruments[0]
    assert sax.name == "Alto saxophones" and len(sax.notes) == 3
    assert len(sax.control_changes) == 1 and len(sax.pitch_bends) == 1
    assert track_info(sax).channel == 0 and sax.program == 65


def run_cli(module, *args):
    return subprocess.run([sys.executable, "-m", f"suite.articulations.{module}", *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True, timeout=120)


def test_cli_merge_keeps_time(tmp_path):
    src = real_file("Articulations", BIG_BAND)
    out = tmp_path / "merged.mid"
    r = run_cli("merge_tracks_by_name", src, out)
    assert r.returncode == 0, r.stderr
    pm = load_midi(out.read_bytes())
    assert round(pm.get_end_time()) == 276  # B1 : plus d'étirement à 552 s
    assert sum(len(i.notes) for i in pm.instruments) == 6520


def test_cli_dispatch(tmp_path):
    out, rep = tmp_path / "d.mid", tmp_path / "r.json"
    r = run_cli("dispatch_by_articulation", real_file("Articulations", QUATUOR), out, "--report", rep)
    assert r.returncode == 0, r.stderr
    pm = load_midi(out.read_bytes())
    assert sum(len(i.notes) for i in pm.instruments) == 868
    assert json.loads(rep.read_text(encoding="utf-8"))["total_notes"] == 868


def test_cli_validate_exit_codes(tmp_path):
    big_band = real_file("Articulations", BIG_BAND)
    rtf = real_file("Articulations", "Big Band - Articulations.rtf")
    r = run_cli("validate_articulations", big_band, "--catalog", rtf)
    assert r.returncode == 1 and "Jazz Guitar" in r.stdout
    names = [display_name(i.name) for i in load_midi(big_band.read_bytes()).instruments]
    cat = tmp_path / "cat.json"
    cat.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
    assert run_cli("validate_articulations", big_band, "--catalog", cat).returncode == 0
    assert run_cli("validate_articulations", tmp_path / "absent.mid").returncode == 2
