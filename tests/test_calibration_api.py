"""Contrat HTTP du module Calibration + un test par correctif d'audit."""

from __future__ import annotations

import csv
import io
import json
import struct
import threading
import time
import unicodedata
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
import soundfile as sf

from suite.calibration import step1
from suite.calibration.aiff_chunks import read_chunks
from suite.calibration.api import create_router

API = "/api/calibration"
SR = 44100


# ------------------------------------------------------------------ helpers

def tone(freq=440.0, dur=1.0, amp=0.3, sr=SR, stereo=True):
    x = np.sin(2 * np.pi * freq * np.arange(int(sr * dur)) / sr) * amp
    return np.stack([x, x], axis=1) if stereo else x


def wav_bytes(data, sr=SR, fmt="WAV", subtype="PCM_16"):
    buf = io.BytesIO()
    sf.write(buf, data, sr, format=fmt, subtype=subtype)
    return buf.getvalue()


@pytest.fixture
def client(router_client, tmp_path):
    router = create_router(tmp_path / "calibration")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(router)
    c = TestClient(app)
    c.session = router.session
    return c


def upload(client, items):
    """items = [(nom, octets)]"""
    files = [("files", (name, data, "application/octet-stream")) for name, data in items]
    r = client.post(f"{API}/upload", files=files)
    assert r.status_code == 200, r.text
    return r.json()


def wait_export(client, timeout=30):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = client.get(f"{API}/export/status").json()
        if st["ready"] or st["error"]:
            return st
        time.sleep(0.05)
    raise AssertionError("export jamais prêt")


def two_tracks(client):
    j = upload(client, [("Violins.wav", wav_bytes(tone(220, 1.0, 0.1))),
                        ("Trumpets.wav", wav_bytes(tone(440, 3.0, 0.3)))])
    return {f["label"]: f["id"] for f in j["accepted"]}


# ------------------------------------------------------------------ contrat de bout en bout

def test_contrat_complet(client):
    spec = client.get(f"{API}/spec").json()
    keys = [p["key"] for p in spec["parameters"]]
    assert keys == ["mode", "reference", "fixed_lufs", "skip_ms", "step2", "table", "lam", "lam_estimate",
                    "perc_offset", "perc_offset_db", "crest_comp", "crest_comp_amount",
                    "max_target_drop", "true_peak_limit"]
    for p in spec["parameters"]:
        assert p["label"] and p["help"] and "default" in p
        if p["type"] in ("number", "integer"):
            assert p["min"] < p["max"] and p["step"] > 0
    assert any(e["key"] == "trumpet" and e["weight"] == 1.0 for e in spec["weights"]["forte"])
    assert any(e["key"] == "glockenspiel" and e["estimate"] for e in spec["weights"]["special"])

    ids = two_tracks(client)
    st = client.get(f"{API}/state").json()
    assert [f["label"] for f in st["files"]] == ["Trumpets", "Violins"]
    assert st["calibration"] is None and st["stale"] is False
    assert all(f["calibrated"] is False and f["lufs"] is not None for f in st["files"])

    r = client.post(f"{API}/calibrate", json={"mode": "mean", "step2": True, "table": "forte"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["calibration"]["complete"] is True
    assert out["calibration"]["settings"]["mode"] == "mean"
    rows = {row["articulation"]: row for row in out["report"]}
    for row in rows.values():
        for k in ("lufs_before", "lufs_after", "gain_db", "gain1_db", "gain2_db", "gain_total_db", "weight_key"):
            assert row[k] is not None
        assert row["lufs_after"] == pytest.approx(row["lufs_before"] + row["gain_db"], abs=0.011)
    assert rows["Trumpets"]["weight_key"] == "trumpet"
    assert rows["Violins"]["gain2_db"] == pytest.approx(-3.01, abs=0.01)
    assert out["state"]["files"][0]["calibrated"] is True

    rep = client.get(f"{API}/report").json()
    assert rep["report"] == out["report"]

    # fichier calibré individuel
    d = client.get(f"{API}/download/{ids['Violins']}")
    assert d.status_code == 200
    assert d.headers["content-disposition"].startswith("attachment;")
    assert "filename*=UTF-8''Violins.wav" in d.headers["content-disposition"]
    data, sr = sf.read(io.BytesIO(d.content))
    assert sr == SR and len(data) == SR

    # écoute A/B avec Range
    a = client.get(f"{API}/audio/{ids['Trumpets']}?which=original", headers={"Range": "bytes=0-99"})
    assert a.status_code == 206 and len(a.content) == 100
    assert client.get(f"{API}/audio/{ids['Trumpets']}?which=calibrated").status_code == 200

    # ZIP
    st = wait_export(client)
    assert st["ready"], st
    z = client.get(f"{API}/export/download")
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(z.content))
    infos = {i.filename: i for i in zf.infolist()}
    assert set(infos) == {"Trumpets.wav", "Violins.wav", "tutti_calibre.wav", "calibration.json",
                          "DAW_LOGIC.txt", "rapport.csv"}
    assert infos["Violins.wav"].compress_type == zipfile.ZIP_STORED
    assert infos["tutti_calibre.wav"].compress_type == zipfile.ZIP_STORED
    rows_csv = list(csv.DictReader(io.StringIO(zf.read("rapport.csv").decode())))
    assert {"gain_db", "daw_utility_gain_db", "lufs_after", "gain_total_db"} <= set(rows_csv[0])
    meta = json.loads(zf.read("calibration.json"))
    assert set(meta["gains_db"]) == {"Trumpets", "Violins"}
    assert meta["tutti"]["files"] == 2

    # mute → mix sans la piste longue
    full, _ = sf.read(io.BytesIO(client.get(f"{API}/mix?which=original").content))
    assert abs(len(full) - 3 * SR) < SR // 4
    m = client.post(f"{API}/mute", json={"id": ids["Trumpets"], "muted": True})
    assert m.status_code == 200 and m.json()["muted"] == [ids["Trumpets"]]
    v = m.json()["mix_version"]
    mix = client.get(f"{API}/mix?which=calibrated&v={v}")
    assert mix.status_code == 200 and "X-Mix-Attenuation-dB" in mix.headers
    d, _ = sf.read(io.BytesIO(mix.content))
    assert abs(len(d) - SR) < SR // 4
    info = client.get(f"{API}/mix/info?which=calibrated&v={v}").json()
    assert info["ready"] and info["files"] == 1 and "attenuation_db" in info
    st = wait_export(client)
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
    meta = json.loads(zf.read("calibration.json"))
    assert meta["tutti"]["files"] == 1
    assert [t["muted"] for t in meta["tracks"] if t["id"] == ids["Trumpets"]] == [True]
    md = client.get(f"{API}/mix/download?which=calibrated&v={v}")
    assert md.headers["content-disposition"].startswith("attachment;")

    assert client.post(f"{API}/mute", json={"id": "zzzzzzzz", "muted": True}).status_code == 404

    cleared = client.post(f"{API}/clear").json()
    assert cleared["files"] == [] and cleared["calibration"] is None


def test_echec_import_conserve_la_calibration(client):
    two_tracks(client)
    result = client.post(f"{API}/calibrate", json={"mode": "mean"})
    assert result.status_code == 200
    before = client.get(f"{API}/report").json()
    refused = upload(client, [("Viola.wav", b"RIFF")])
    assert not refused["accepted"] and refused["rejected"]
    assert "audio illisible" in refused["rejected"][0]["error"]
    assert "uploads/" not in refused["rejected"][0]["error"]
    assert refused["state"]["calibration"]["complete"]
    assert client.get(f"{API}/report").json() == before


def test_calibrate_sans_fichier(client):
    r = client.post(f"{API}/calibrate", json={})
    assert r.status_code == 400 and "Aucun fichier" in r.json()["detail"]
    assert client.get(f"{API}/report").status_code == 400
    assert client.post(f"{API}/export/start").status_code == 400


def test_format_refuse_avec_raison(client):
    j = upload(client, [("Hns.m4a", b"ftypM4A "), ("Vln.wav", wav_bytes(tone()))])
    assert len(j["accepted"]) == 1
    assert j["rejected"][0]["name"] == "Hns.m4a" and "format non pris en charge" in j["rejected"][0]["error"]


def test_chemins_impossibles(client):
    two_tracks(client)
    for bad in ("..%2F..%2Fetc%2Fpasswd", "../files.json", "files.json"):
        assert client.get(f"{API}/audio/{bad}").status_code == 404


# ------------------------------------------------------------------ P1-1 : MP3

def test_mp3_calibre_en_wav_24_bits(client, tmp_path):
    p = tmp_path / "Trp Staccato.mp3"
    sf.write(str(p), tone(440, 1.0, 0.3), SR, format="MP3")
    j = upload(client, [(p.name, p.read_bytes()), ("Vln Legato.wav", wav_bytes(tone(220)))])
    assert len(j["accepted"]) == 2
    out = client.post(f"{API}/calibrate", json={"mode": "mean"}).json()
    assert out["calibration"]["complete"] and out["calibration"]["written"] == 2
    row = next(r for r in out["report"] if r["articulation"] == "Trp Staccato")
    assert row["file"] == "Trp Staccato.wav" and row["output_format"] == "WAV PCM_24" and row["ok"]
    d = client.get(f"{API}/download/{row['id']}")
    assert sf.info(io.BytesIO(d.content)).subtype == "PCM_24"


def test_echec_d_ecriture_signale_jamais_silencieux(client, monkeypatch):
    ids = two_tracks(client)
    real = step1.write_gain

    def flaky(src, dest, *a, **k):
        if ids["Violins"] in str(src):
            raise OSError("disque plein (simulé)")
        return real(src, dest, *a, **k)

    monkeypatch.setattr(step1, "write_gain", flaky)
    out = client.post(f"{API}/calibrate", json={"mode": "mean"}).json()
    cal = out["calibration"]
    assert cal["complete"] is False and cal["written"] == 1
    assert cal["failures"][0]["id"] == ids["Violins"] and "disque plein" in cal["failures"][0]["error"]
    row = next(r for r in out["report"] if r["id"] == ids["Violins"])
    assert row["ok"] is False and row["gain_db"] is not None   # le gain DAW reste utilisable
    assert wait_export(client)["ready"]
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
    assert "Violins.wav" not in zf.namelist()
    assert "échec d’écriture du fichier calibré" in zf.read("DAW_LOGIC.txt").decode()
    assert "échec" in zf.read("rapport.csv").decode()


# ------------------------------------------------------------------ P1-2 : NFD

def test_nom_nfd_guiro(client):
    nfd = unicodedata.normalize("NFD", "Güiro.aif")
    j = upload(client, [(nfd, wav_bytes(tone(), fmt="AIFF"))])
    f = j["accepted"][0]
    assert f["name"] == "Güiro.aif" and unicodedata.is_normalized("NFC", f["name"])
    assert f["label"] == "Güiro" and f["weight"]["key"] == "guiro"
    client.post(f"{API}/calibrate", json={})
    d = client.get(f"{API}/download/{f['id']}")
    assert "filename*=UTF-8''G%C3%BCiro.aif" in d.headers["content-disposition"]
    assert 'filename="Guiro.aif"' in d.headers["content-disposition"]


# ------------------------------------------------------------------ P1-3 : GET non mutant + snapshot

def test_get_ne_modifie_rien_et_les_exports_lisent_le_snapshot(client):
    two_tracks(client)
    before = client.get(f"{API}/state?skip_ms=500&table=piano&step2=0&lam=0.2").json()["settings"]
    assert before == client.get(f"{API}/state").json()["settings"]
    assert before["table"] == "forte" and before["skip_ms"] == 0

    out = client.post(f"{API}/calibrate", json={"table": "forte", "lam": 1.0, "true_peak_limit": -1.0}).json()
    assert out["state"]["settings"]["table"] == "forte"
    st = client.post(f"{API}/settings", json={"table": "piano", "lam": 0.5, "true_peak_limit": -3}).json()
    assert st["settings"]["table"] == "piano" and st["settings"]["lam"] == 0.5
    assert st["stale"] is True and set(st["stale_reasons"]) == {"table", "lam", "true_peak_limit"}
    assert st["calibration"]["settings"]["table"] == "forte"

    wait_export(client)
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
    meta = json.loads(zf.read("calibration.json"))
    assert meta["step2"]["table"] == "korsakov_forte" and meta["step2"]["lambda"] == 1.0
    assert meta["true_peak_limit_db"] == -1.0
    daw = zf.read("DAW_LOGIC.txt").decode()
    assert "ajoutez TOTAL à sa valeur actuelle" in daw
    assert "une seule fois" in daw
    assert "korsakov_forte" in daw and "-1.0 dBTP" in daw

    # revenir aux paramètres utilisés → plus « stale »
    st = client.post(f"{API}/settings", json={"table": "forte", "lam": 1.0, "true_peak_limit": -1}).json()
    assert st["stale"] is False


# ------------------------------------------------------------------ P1-4 : skip_ms

def test_skip_ms_rend_la_calibration_perimee_et_lufs_after_vient_du_snapshot(client):
    j = upload(client, [("Horns.wav", wav_bytes(np.concatenate([tone(440, 0.3, 0.9), tone(440, 2.0, 0.05)])))])
    fid = j["accepted"][0]["id"]
    out = client.post(f"{API}/calibrate", json={"mode": "fixed", "fixed_lufs": -30, "step2": False}).json()
    row = out["report"][0]
    st = client.post(f"{API}/settings", json={"skip_ms": 500}).json()
    f = st["files"][0]
    assert st["stale"] is True and st["stale_reasons"] == ["skip_ms"]
    assert f["lufs"] != row["lufs_before"]               # mesure courante (nouveau skip)
    assert f["lufs_after"] == row["lufs_after"]           # snapshot, jamais mélangé
    assert f["calibration"]["lufs_before"] == row["lufs_before"]
    assert f["lufs_after"] == pytest.approx(-30, abs=0.01)
    assert f["id"] == fid


def test_true_peak_en_cache_independant_du_skip(client, monkeypatch):
    two_tracks(client)

    def boom(*a, **k):
        raise AssertionError("True Peak recalculé alors qu'il est en cache")

    monkeypatch.setattr(step1, "stream_peak", boom)
    st = client.post(f"{API}/settings", json={"skip_ms": 200}).json()
    assert all(f["measured"] for f in st["files"])


def test_cache_de_mesures_persiste(tmp_path):
    d = tmp_path / "cal"
    r1 = create_router(d)
    p = r1.session.upload_dir / "abcdef12.wav"
    sf.write(str(p), tone(), SR)
    r1.session.add_files([("abcdef12", "Viola.wav", ".wav", p)])
    assert (d / "measure_cache.json").is_file() and (d / "files.json").is_file()
    r2 = create_router(d)       # « redémarrage » sans nouvelle session
    assert [e.label for e in r2.session.ordered()] == ["Viola"]
    assert r2.session.cache.get(p, 0) is not None


# ------------------------------------------------------------------ P2-5/7 : export concurrent

def test_exports_concurrents_un_seul_zip_valide(client):
    two_tracks(client)
    client.post(f"{API}/calibrate", json={})
    with ThreadPoolExecutor(8) as pool:
        sts = list(pool.map(lambda _: client.post(f"{API}/export/start").json(), range(8)))
    assert all(s["status"] in ("busy", "ready") for s in sts)
    st = wait_export(client)
    assert st["ready"] and not st["error"]
    zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content)).testzip()
    leftovers = list(client.session.export_dir.glob("*.part"))
    assert leftovers == []


def test_start_export_pose_busy_avant_le_thread(client, monkeypatch):
    two_tracks(client)
    client.post(f"{API}/calibrate", json={})
    wait_export(client)
    started = []
    monkeypatch.setattr(threading.Thread, "start", lambda self: started.append(self))
    st = client.session.start_export()
    assert st["busy"] is True and len(started) == 1
    client.session.start_export()            # pas de second thread
    assert len(started) == 1


def test_vider_pendant_l_export_ne_casse_rien(client):
    two_tracks(client)
    client.post(f"{API}/calibrate", json={})
    client.post(f"{API}/clear")
    time.sleep(0.3)
    st = client.get(f"{API}/export/status").json()
    assert st["status"] == "idle" and st["error"] is None


def test_mutes_en_rafale_un_export_final_coherent(client):
    ids = two_tracks(client)
    client.post(f"{API}/calibrate", json={})
    for i in range(6):
        client.post(f"{API}/mute", json={"id": ids["Trumpets"], "muted": i % 2 == 0})
    st = wait_export(client)
    assert st["ready"] and not st["error"]
    meta = json.loads(zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
                      .read("calibration.json"))
    assert [t["muted"] for t in meta["tracks"] if t["id"] == ids["Trumpets"]] == [False]


# ------------------------------------------------------------------ P2-6 / P3-14 : mix versionné

def test_mix_requetes_paralleles_et_versions(client):
    two_tracks(client)
    v = client.get(f"{API}/state").json()["mix_version"]
    with ThreadPoolExecutor(6) as pool:
        resps = list(pool.map(lambda i: client.get(f"{API}/mix?which=original&v={v}",
                                                   headers={"Range": f"bytes={i * 100}-{i * 100 + 99}"}),
                              range(6)))
    assert all(r.status_code == 206 for r in resps)
    full = client.get(f"{API}/mix?which=original&v={v}").content
    assert all(r.content == full[i * 100:i * 100 + 100] for i, r in enumerate(resps))
    assert list(client.session.mix_dir.glob("*.part")) == []

    assert client.get(f"{API}/mix?which=original&v={v + 50}").status_code == 404
    client.post(f"{API}/mute", json={"id": client.get(f"{API}/state").json()["files"][0]["id"], "muted": True})
    # l'ancienne version existe encore sur disque : servie à l'identique
    assert client.get(f"{API}/mix?which=original&v={v}").content == full
    # une version passée jamais générée n'est pas fabriquée avec l'état courant
    assert client.get(f"{API}/mix?which=calibrated&v={v}").status_code == 410
    assert client.get(f"{API}/mix?which=calibrated").status_code == 400   # pas calibré
    assert client.get(f"{API}/mix?which=bad").status_code == 422


# ------------------------------------------------------------------ P2-8 : chunks AIFF

def _aiff_with_mark(path):
    sf.write(str(path), tone(330, 1.0, 0.2), SR, format="AIFF", subtype="PCM_16")
    raw = bytearray(path.read_bytes())
    # MARK : 1 marqueur id=1 à la position 1000, nom « Loop » (pstring paire)
    name = b"\x04Loop\x00"
    mark = struct.pack(">H", 1) + struct.pack(">HI", 1, 1000) + name
    comt = struct.pack(">H", 0)
    for cid, data in ((b"MARK", mark), (b"COMT", comt), (b"LGWV", b"xx")):
        raw += cid + struct.pack(">I", len(data)) + data + (b"\x00" if len(data) & 1 else b"")
    raw[4:8] = struct.pack(">I", len(raw) - 8)
    path.write_bytes(bytes(raw))
    return mark


def test_chunks_aiff_conserves(client, tmp_path):
    src = tmp_path / "Harp.aif"
    mark = _aiff_with_mark(src)
    j = upload(client, [(src.name, src.read_bytes())])
    fid = j["accepted"][0]["id"]
    out = client.post(f"{API}/calibrate", json={"mode": "fixed", "fixed_lufs": -30}).json()
    assert set(out["report"][0]["chunks_copied"]) == {"MARK", "COMT"}
    d = client.get(f"{API}/download/{fid}").content
    dest = tmp_path / "out.aif"
    dest.write_bytes(d)
    form, chunks = read_chunks(dest)
    found = dict(chunks)
    assert form == b"AIFF" and found[b"MARK"] == mark and b"LGWV" not in found
    assert struct.unpack(">I", d[4:8])[0] == len(d) - 8
    data, sr = sf.read(str(dest))
    assert len(data) == SR and sr == SR


# ------------------------------------------------------------------ P3-11/12/13

def test_cible_etape1_et_lufs_after_avec_recul(client):
    j = upload(client, [("Glockenspiel.wav", wav_bytes(tone(880, 1.0, 0.25))),
                        ("Violins.wav", wav_bytes(tone(220, 1.0, 0.25)))])
    ids = {f["label"]: f["id"] for f in j["accepted"]}
    glock = next(f for f in j["accepted"] if f["label"] == "Glockenspiel")
    # étape 1 seule tiendrait (gain = marge − 1 dB), le prior +2.55 dB ferait dépasser
    fixed = round(glock["lufs"] + (-1.0 - glock["peak"]) - 1.0, 1)
    out = client.post(f"{API}/calibrate", json={"mode": "fixed", "fixed_lufs": fixed}).json()
    cal = out["calibration"]
    assert cal["target_step1"] == fixed
    assert cal["drop_limited"] is False and cal["clamped"] == []
    assert cal["target_drop_db"] > 1 and cal["target"] == pytest.approx(fixed - cal["target_drop_db"], abs=0.011)
    rows = {r["articulation"]: r for r in out["report"]}
    g = rows["Glockenspiel"]
    assert g["lufs_after"] == pytest.approx(cal["target"] + g["gain2_db"], abs=0.02)
    assert g["peak_after"] <= -1.0 + 1e-6
    assert ids


def test_libelles_dupliques_desambiguises(client):
    j = upload(client, [("Horns.wav", wav_bytes(tone(220))), ("Horns.aif", wav_bytes(tone(330), fmt="AIFF")),
                        ("Horns.wav", wav_bytes(tone(440)))])
    labels = sorted(f["label"] for f in j["accepted"])
    assert labels == ["Horns", "Horns (2)", "Horns (3)"]
    client.post(f"{API}/calibrate", json={})
    wait_export(client)
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
    meta = json.loads(zf.read("calibration.json"))
    assert len(meta["gains_db"]) == 3 and len(meta["gains_db_by_id"]) == 3
    assert len([n for n in zf.namelist() if n.startswith("Horns")]) == 3


@pytest.mark.parametrize("value", ["abc", "nan", -10, 0.5, None])
def test_true_peak_limit_valide(client, value):
    two_tracks(client)
    body = {"true_peak_limit": value}
    r = client.post(f"{API}/calibrate", json=body)
    if value is None:
        assert r.status_code == 200       # None = paramètre absent → valeur courante
    else:
        assert r.status_code == 422 and "Limite de True Peak" in r.json()["detail"]


def test_true_peak_limit_utilisee_partout(client):
    two_tracks(client)
    out = client.post(f"{API}/calibrate", json={"mode": "fixed", "fixed_lufs": 0, "true_peak_limit": -3}).json()
    assert all(r["peak_after"] <= -3 + 1e-6 for r in out["report"])
    wait_export(client)
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
    assert "Limite de True Peak      -3.0 dBTP" in zf.read("DAW_LOGIC.txt").decode()
    assert json.loads(zf.read("calibration.json"))["true_peak_limit_db"] == -3.0


@pytest.mark.parametrize("body", [{"lam": 2}, {"lam": -0.1}, {"max_target_drop": 99}, {"mode": "nope"},
                                  {"skip_ms": -5}, {"table": "mezzo"}, {"step2": "peut-être"}, {"inconnu": 1},
                                  {"perc_offset": "peut-être"}, {"perc_offset_db": 2}, {"perc_offset_db": -20}])
def test_parametres_invalides_refuses_en_francais(client, body):
    r = client.post(f"{API}/settings", json=body)
    assert r.status_code == 422
    assert isinstance(r.json()["detail"], str)
    assert client.get(f"{API}/state").json()["settings"] == client.session.settings.to_dict()


def test_offset_perc_bout_en_bout(client):
    """Timpani : −3 dB de plus ; Célesta : épargnée ; étape 2 off : rien du tout."""
    upload(client, [("Timpani.wav", wav_bytes(tone(120, 1.0, 0.3))),
                    ("Celesta.wav", wav_bytes(tone(1320, 1.0, 0.05)))])
    g = lambda out: {r["articulation"]: r["gain2_db"] for r in out["report"]}  # noqa: E731
    base = g(client.post(f"{API}/calibrate", json={"mode": "mean"}).json())

    out = client.post(f"{API}/calibrate", json={"perc_offset": True, "perc_offset_db": -3}).json()
    gains = g(out)
    assert gains["Timpani"] == pytest.approx(base["Timpani"] - 3.0, abs=0.011)
    assert gains["Celesta"] == pytest.approx(base["Celesta"], abs=1e-9)

    wait_export(client)   # ZIP de CETTE calibration : offset activé
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
    daw = zf.read("DAW_LOGIC.txt").decode()
    assert "Correction des percussions de -3 dB" in daw
    meta = json.loads(zf.read("calibration.json"))
    assert meta["step2"]["perc_offset"] is True and meta["step2"]["perc_offset_db"] == -3.0

    # étape 2 désactivée : l'offset s'éteint avec elle
    assert set(g(client.post(f"{API}/calibrate", json={"perc_offset": True, "perc_offset_db": -3,
                                                      "step2": False}).json()).values()) == {0}

    # curseur bougé case cochée → stale ; puis case décochée → curseur ignoré
    st = client.post(f"{API}/calibrate", json={"step2": True, "perc_offset": True, "perc_offset_db": -3}).json()
    st = client.post(f"{API}/settings", json={"perc_offset_db": -5}).json()
    assert st["stale"] is True and set(st["stale_reasons"]) == {"perc_offset_db"}
    st = client.post(f"{API}/settings", json={"perc_offset": False}).json()
    assert "perc_offset_db" not in st["stale_reasons"]   # curseur ignoré, la case reste stale
    st = client.post(f"{API}/calibrate", json={"perc_offset": True, "perc_offset_db": -5}).json()
    assert g(out)["Timpani"] == pytest.approx(g(st)["Timpani"] + 2.0, abs=0.011)


def test_lambda_zero_seul_ne_vaut_pas_balance(client):
    """λ = 0 laisse les poids estimés actifs ; seule l'étape 2 off (ou λ = λ estimés = 0) = Balance."""
    upload(client, [("Glockenspiel.wav", wav_bytes(tone(880, 1.0, 0.05))),
                    ("Violins.wav", wav_bytes(tone(220, 1.0, 0.05)))])
    g = lambda out: {r["articulation"]: r["gain2_db"] for r in out["report"]}  # noqa: E731
    assert g(client.post(f"{API}/calibrate", json={"lam": 0}).json())["Glockenspiel"] != 0
    assert set(g(client.post(f"{API}/calibrate", json={"lam": 0, "lam_estimate": 0}).json()).values()) == {0}
    assert set(g(client.post(f"{API}/calibrate", json={"step2": False, "lam": 1}).json()).values()) == {0}


def test_pre_ecoute_aiff_servie_en_wav(router_client, tmp_path):
    """Chrome ne lit pas l'AIFF : /audio renvoie une conversion WAV pour l'écoute."""
    from conftest import real_file
    from suite.calibration.api import create_router

    src = real_file("Balance", "Violin_Long.aiff")
    c = router_client(create_router, tmp_path / "cal")
    r = c.post("/api/calibration/upload", files=[("files", (src.name, src.read_bytes(), "audio/aiff"))])
    fid = r.json()["accepted"][0]["id"]
    a = c.get(f"/api/calibration/audio/{fid}?which=original")
    assert a.status_code == 200
    assert a.headers["content-type"].startswith("audio/wav")
    assert a.content[:4] == b"RIFF" and a.content[8:12] == b"WAVE"
    assert ".wav" in a.headers["content-disposition"]
    # deuxième appel : servi depuis le cache, identique
    assert c.get(f"/api/calibration/audio/{fid}?which=original").content == a.content
    # le téléchargement du fichier calibré reste au format d'origine (AIFF)
    c.post("/api/calibration/calibrate", json={"step2": False})
    d = c.get(f"/api/calibration/download/{fid}")
    assert d.content[:4] == b"FORM"


# ------------------------------------------------- compensation des attaques (crête)

def bursts(dur=1.0, freq=440.0, amp=0.9, sr=SR):
    """Salves courtes séparées de silence : pic élevé, énergie faible → crête haute."""
    n, m = int(sr * dur), int(sr * 0.02)
    x = np.zeros(n)
    pulse = np.sin(2 * np.pi * freq * np.arange(m) / sr) * amp
    for start in range(0, n - m, int(sr * 0.25)):
        x[start:start + m] = pulse
    return np.stack([x, x], axis=1)


def test_crest_comp_desactive_identique_aujourd_hui(client):
    """Case décochée (défaut) : résultats strictement identiques, curseur ignoré."""
    upload(client, [("Violins.wav", wav_bytes(tone(220, 1.0, 0.1))),
                    ("Trumpets.wav", wav_bytes(bursts()))])
    base = client.post(f"{API}/calibrate", json={"mode": "mean"}).json()
    off = client.post(f"{API}/calibrate", json={"crest_comp": False, "crest_comp_amount": 95}).json()
    assert off["report"] == base["report"] and off["daw"] == base["daw"]
    for r in off["report"]:
        assert r["crest_comp_db"] is None
    # case cochée mais part à 0 % : « 0 % = comportement actuel » (gains identiques)
    zero = client.post(f"{API}/calibrate", json={"crest_comp": True, "crest_comp_amount": 0}).json()
    assert [r["gain_total_db"] for r in zero["report"]] == [r["gain_total_db"] for r in base["report"]]
    assert all(r["crest_comp_db"] == 0.0 for r in zero["report"])
    # curseur bougé case décochée → pas de « stale » (réglage sans objet)
    st = client.post(f"{API}/settings", json={"crest_comp": False, "crest_comp_amount": 95}).json()
    assert "crest_comp_amount" not in st["stale_reasons"]


def test_crest_comp_bout_en_bout(client):
    """Note tenue vs salves : −part de l'excès de crête ; DAW, CSV et JSON cohérents."""
    ids = upload(client, [("Long.wav", wav_bytes(tone(220, 1.0, 0.1))),
                          ("Staccato.wav", wav_bytes(bursts()))])
    ref = next(f["id"] for f in ids["accepted"] if f["label"] == "Long")
    base = client.post(f"{API}/calibrate", json={"mode": "reference", "reference": ref}).json()
    out = client.post(f"{API}/calibrate", json={"crest_comp": True, "crest_comp_amount": 50}).json()
    by = {r["articulation"]: r for r in out["report"]}
    bby = {r["articulation"]: r for r in base["report"]}
    st, lg = by["Staccato"], by["Long"]

    # la salve a une crête bien plus haute que la note tenue (référence)
    assert st["crest_db"] > lg["crest_db"] + 3.0
    assert st["crest_ref_db"] == pytest.approx(lg["crest_db"], abs=0.011)
    # formule : −min(6 dB, 50 % × excès) ; la note tenue n'a pas d'excès
    excess = max(0.0, st["crest_db"] - st["crest_ref_db"])
    assert st["crest_comp_db"] == pytest.approx(-min(6.0, 0.5 * excess), abs=0.011)
    assert lg["crest_comp_db"] == 0.0
    # le gain total intègre la correction, qui ne fait que BAISSER le gain
    assert st["gain_total_db"] == pytest.approx(
        bby["Staccato"]["gain_total_db"] + st["crest_comp_db"], abs=0.011)
    assert st["gain_total_db"] <= bby["Staccato"]["gain_total_db"] + 1e-9
    assert lg["gain_total_db"] == pytest.approx(bby["Long"]["gain_total_db"], abs=1e-9)

    # indépendant de l'étape 2 : corrigé même avec l'étape 2 désactivée
    off2 = client.post(f"{API}/calibrate", json={"crest_comp": True, "crest_comp_amount": 50,
                                                 "step2": False}).json()
    o = {r["articulation"]: r for r in off2["report"]}
    assert o["Staccato"]["gain2_db"] == 0
    assert o["Staccato"]["crest_comp_db"] == pytest.approx(st["crest_comp_db"], abs=0.011)
    assert o["Staccato"]["gain_total_db"] == pytest.approx(
        bby["Staccato"]["gain1_db"] + st["crest_comp_db"], abs=0.011)

    wait_export(client)   # ZIP de CETTE calibration
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
    daw = zf.read("DAW_LOGIC.txt").decode()
    assert "Compensation des attaques appliquée" in daw and "sur 1 piste" in daw
    row = next(l for l in daw.splitlines() if "Staccato" in l)
    assert f"{st['gain_total_db']:+.2f}" in row          # gain exporté = avec correction
    assert f"{st['crest_comp_db']:>+7.2f}" in row        # colonne CRÊTE

    rows = list(csv.DictReader(io.StringIO(zf.read("rapport.csv").decode())))
    assert {"crest_db", "crest_ref_db", "crest_comp_db"} <= set(rows[0])
    csv_st = next(r for r in rows if r["articulation"] == "Staccato")
    assert float(csv_st["crest_comp_db"]) == pytest.approx(st["crest_comp_db"], abs=0.011)
    assert float(csv_st["gain_total_db"]) == pytest.approx(st["gain_total_db"], abs=0.011)

    meta = json.loads(zf.read("calibration.json"))
    cc = meta["crest_comp"]
    assert cc["enabled"] is True and cc["amount"] == 50.0 and cc["max_db"] == 6.0
    assert cc["crest_ref_db"] == pytest.approx(lg["crest_db"], abs=0.011)
    tr = next(t for t in meta["tracks"] if t["articulation"] == "Staccato")
    assert tr["crest_comp_db"] == pytest.approx(st["crest_comp_db"], abs=0.011)
    assert tr["gain_total_db"] == pytest.approx(st["gain_total_db"], abs=0.011)


def test_crest_comp_avec_offset_perc_cumul_et_borne_12db(client):
    """Offset actif + compensation active : cumul correct, somme bornée à −12 dB."""
    upload(client, [("Timpani.wav", wav_bytes(bursts(freq=120))),
                    ("Violins.wav", wav_bytes(tone(220, 1.0, 0.1)))])

    def run(offset):
        out = client.post(f"{API}/calibrate", json={"mode": "mean", "perc_offset": True,
                                                    "perc_offset_db": offset,
                                                    "crest_comp": True,
                                                    "crest_comp_amount": 100}).json()
        return {r["articulation"]: r for r in out["report"]}

    r0 = run(0)      # offset à 0 : la compensation seule
    t0 = r0["Timpani"]
    c0 = t0["crest_comp_db"]
    # excès = crête − crête_réf, plafonné à 6 dB
    assert c0 == pytest.approx(-min(6.0, t0["crest_db"] - t0["crest_ref_db"]), abs=0.02)
    assert c0 < -5.0                       # excès bien significatif pour le test
    assert t0["crest_comp_limited"] is False

    # offset −3 : cumul −3 + c0 ≥ −12 → pas de borne
    t3 = run(-3)["Timpani"]
    assert t3["gain2_db"] == pytest.approx(t0["gain2_db"] - 3.0, abs=0.011)
    assert t3["crest_comp_db"] == pytest.approx(c0, abs=0.011)
    assert t3["crest_comp_limited"] is False
    assert t3["gain_total_db"] == pytest.approx(
        t3["gain1_db"] + t3["gain2_db"] + t3["crest_comp_db"], abs=0.02)

    # offset −9 : −9 + c0 < −12 → correction réduite à −3, somme = −12
    t9 = run(-9)["Timpani"]
    offset9 = t9["gain2_db"] - t0["gain2_db"]
    assert offset9 == pytest.approx(-9.0, abs=0.011)
    assert t9["crest_comp_db"] == pytest.approx(-3.0, abs=0.011)
    assert t9["crest_comp_limited"] is True
    assert offset9 + t9["crest_comp_db"] == pytest.approx(-12.0, abs=0.011)
    assert t9["gain_total_db"] == pytest.approx(
        t9["gain1_db"] + t9["gain2_db"] + t9["crest_comp_db"], abs=0.02)

    # offset −12 : la correction tombe à 0 (la somme reste exactement −12)
    r12 = run(-12)
    t12 = r12["Timpani"]
    assert t12["gain2_db"] - t0["gain2_db"] == pytest.approx(-12.0, abs=0.011)
    assert t12["crest_comp_db"] == 0.0 and t12["crest_comp_limited"] is True

    # les violons (non percussion) ne sont pas touchés par l'offset
    v0, v3 = r0["Violins"], run(-3)["Violins"]
    assert v3["gain2_db"] == pytest.approx(v0["gain2_db"], abs=1e-9)
    assert v3["crest_comp_limited"] is False

    run(-9)   # calibration exportée : la borne −12 dB est atteinte
    wait_export(client)
    zf = zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content))
    daw = zf.read("DAW_LOGIC.txt").decode()
    assert "Compensation des attaques appliquée" in daw
    assert "Cumul percussions et attaques limité à -12 dB sur 1 piste." in daw
    rows = list(csv.DictReader(io.StringIO(zf.read("rapport.csv").decode())))
    assert "crest_comp_limited" in rows[0]
    assert next(r for r in rows if r["articulation"] == "Timpani")["crest_comp_limited"] == "true"
    meta = json.loads(zf.read("calibration.json"))
    tr = next(t for t in meta["tracks"] if t["articulation"] == "Timpani")
    assert tr["crest_comp_limited"] is True
    assert tr["gain_total_db"] == pytest.approx(t9["gain_total_db"], abs=0.011)


def test_crest_comp_perc_sans_offset(client):
    """Offset désactivé, compensation active : la percussion est corrigée seule."""
    upload(client, [("Timpani.wav", wav_bytes(bursts(freq=120))),
                    ("Violins.wav", wav_bytes(tone(220, 1.0, 0.1)))])
    base = client.post(f"{API}/calibrate", json={"mode": "mean"}).json()
    out = client.post(f"{API}/calibrate", json={"mode": "mean", "perc_offset": False,
                                                "crest_comp": True,
                                                "crest_comp_amount": 100}).json()
    by = {r["articulation"]: r for r in out["report"]}
    bby = {r["articulation"]: r for r in base["report"]}
    t, bt = by["Timpani"], bby["Timpani"]
    # la percussion est bien corrigée : −min(6 dB, excès) avec un excès net
    exc = max(0.0, t["crest_db"] - t["crest_ref_db"])
    assert exc > 3.0
    assert t["crest_comp_db"] == pytest.approx(-min(6.0, exc), abs=0.02)
    assert t["crest_comp_limited"] is False             # pas d'offset → pas de borne
    assert t["gain2_db"] == pytest.approx(bt["gain2_db"], abs=1e-9)   # aucun offset
    assert t["gain_total_db"] == pytest.approx(
        bt["gain_total_db"] + t["crest_comp_db"], abs=0.02)


def test_crest_comp_celesta_vibraphone_compensees(client):
    """Tous les instruments : célesta et vibraphone sont compensées, même si
    elles restent exemptées de l'offset percussions."""
    ids = upload(client, [("Celesta.wav", wav_bytes(bursts(freq=1320))),
                          ("Vibraphone.wav", wav_bytes(bursts(freq=660))),
                          ("Timpani.wav", wav_bytes(bursts(freq=120))),
                          ("Violins.wav", wav_bytes(tone(220, 1.0, 0.1)))])
    ref = next(f["id"] for f in ids["accepted"] if f["label"] == "Violins")
    body = {"mode": "reference", "reference": ref, "perc_offset": True,
            "perc_offset_db": -3, "crest_comp": True, "crest_comp_amount": 100}
    by = {r["articulation"]: r for r in client.post(f"{API}/calibrate", json=body).json()["report"]}
    sy = {r["articulation"]: r for r in client.post(
        f"{API}/calibrate", json={**body, "perc_offset": False}).json()["report"]}
    for name in ("Celesta", "Vibraphone"):
        r = by[name]
        # excès net sur la référence → corrigée jusqu'au plafond de 6 dB
        assert r["crest_db"] > r["crest_ref_db"] + 6.0, name
        assert r["crest_comp_db"] == pytest.approx(-6.0, abs=0.02), name
        assert r["crest_comp_limited"] is False, name   # pas d'offset → pas de borne −12
        # exemptées de l'offset (inchangé) mais bien compensées
        assert r["gain2_db"] == pytest.approx(sy[name]["gain2_db"], abs=1e-9), name
        assert r["gain_total_db"] == pytest.approx(
            r["gain1_db"] + r["gain2_db"] + r["crest_comp_db"], abs=0.02), name
    # la timpani du même lot : compensation cumulée avec son offset
    assert by["Timpani"]["crest_comp_db"] == pytest.approx(-6.0, abs=0.011)
    # la note tenue de référence n'a aucun excès
    assert by["Violins"]["crest_comp_db"] == 0.0


def test_crest_comp_et_offset_desactives_identique(client):
    """Les deux options désactivées : résultats strictement identiques à aujourd'hui."""
    upload(client, [("Timpani.wav", wav_bytes(bursts(freq=120))),
                    ("Celesta.wav", wav_bytes(bursts(freq=1320))),
                    ("Violins.wav", wav_bytes(tone(220, 1.0, 0.1)))])
    base = client.post(f"{API}/calibrate", json={"mode": "mean"}).json()
    off = client.post(f"{API}/calibrate", json={"mode": "mean", "perc_offset": False,
                                                "perc_offset_db": -9,
                                                "crest_comp": False,
                                                "crest_comp_amount": 100}).json()
    assert off["report"] == base["report"] and off["daw"] == base["daw"]
    for r in off["report"]:
        assert r["crest_comp_db"] is None and r["crest_comp_limited"] is None


def test_zip_disque_plein_puis_nouvel_essai(client, monkeypatch):
    from suite.calibration import session as engine

    two_tracks(client)
    real_create = engine.tempfile.mkstemp

    def disk_full(*args, **kwargs):
        if kwargs.get("suffix") == ".zip.part":
            raise OSError("Disque plein")
        return real_create(*args, **kwargs)

    with monkeypatch.context() as local:
        local.setattr(engine.tempfile, "mkstemp", disk_full)
        assert client.post(f"{API}/calibrate", json={}).status_code == 200
        status = wait_export(client, timeout=4)
        assert "Disque plein" in status["error"] and not status["busy"]
        assert not client.session._export["worker"]
    client.session.start_export()
    assert wait_export(client)["ready"]


def test_reprise_apres_cache_deteriore(tmp_path):
    d = tmp_path / "essai"
    first = create_router(d).session
    path = first.upload_dir / "abcd1234.wav"
    sf.write(path, tone(), SR)
    first.add_files([("abcd1234", "Alto.wav", ".wav", path)])
    cache = d / "measure_cache.json"
    manifest = json.loads(first.manifest_path.read_text(encoding="utf-8"))
    manifest.append(dict(manifest[0], id="../abcde"))
    sf.write(d / "abcde.wav", tone(), SR)
    first.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    for entries in ([], {"abcd1234.wav": {"tp": 7, "lufs": [1]}}, None):
        cache.write_text(json.dumps({"version": 3, "entries": entries}), encoding="utf-8")
        restored = create_router(d).session.state()["files"]
        assert len(restored) == 1 and restored[0]["measured"]
        assert restored[0]["label"] == "Alto"


def test_retrait_du_lot_pendant_depot(client):
    session = client.session
    generation = session.reset_count
    session.clear()
    path = session.upload_dir / "00aaaaaa.wav"
    sf.write(path, tone(), SR)
    result = session.add_files([("00aaaaaa", "Cor.wav", ".wav", path)], generation)
    assert not result["accepted"] and result["rejected"] and not path.exists()
    assert not session.state()["files"]


def test_tutti_sans_conflit_de_nom(client):
    entry = upload(client, [("tutti_calibre.wav", wav_bytes(tone()))])["accepted"][0]
    assert client.post(f"{API}/mute", json={"id": entry["id"], "muted": "false"}).status_code == 422
    assert client.post(f"{API}/calibrate", json={}).status_code == 200
    with zipfile.ZipFile(io.BytesIO(client.get(f"{API}/export/download").content)) as zf:
        assert sorted(n for n in zf.namelist() if n.endswith(".wav")) == ["tutti_calibre (2).wav", "tutti_calibre.wav"]


def test_previous_export_survives_restart_and_failed_rebuild(client, monkeypatch):
    two_tracks(client)
    client.session.calibrate()
    current = wait_export(client)
    data = client.get(f"{API}/export/download").content
    assert data.startswith(b"PK") and current["revision"]
    session = create_router(client.session.data_dir).session
    state = session.state()
    assert state["calibration"] is None
    assert not state["export"]["ready"]
    previous = state["export"]["previous"]
    assert previous["revision"] == current["revision"]
    assert session.mix_version > client.session.mix_version - 1
    url = f"{API}/export/download"
    assert client.get(url, params={"revision": "unknown"}).status_code == 409
    assert client.get(url, params={"revision": previous["revision"]}).content == data

    def fail(*args):
        raise OSError("disque plein")

    monkeypatch.setattr(session, "_build_zip", fail)
    session.calibrate()
    with session._export_cond:
        assert session._export_cond.wait_for(lambda: not session._export["worker"], timeout=10)
    assert session.export_status()["error"]
    assert session.export_path.read_bytes() == data
    session.clear()
    assert session.export_status()["previous"] is None


def test_relance_apres_echec_du_demarrage_zip(client, monkeypatch):
    two_tracks(client)
    start = threading.Thread.start

    def refuse_export(self):
        if self.name == "calibration-export":
            raise RuntimeError("Indisponible")
        return start(self)

    with monkeypatch.context() as m:
        m.setattr(threading.Thread, "start", refuse_export)
        result = client.post(f"{API}/calibrate", json={})
        assert result.status_code == 200
        assert "démarrer" in wait_export(client)["error"]
        assert not client.session._export["worker"]
    assert client.post(f"{API}/export/start").status_code == 200
    assert wait_export(client)["ready"]
