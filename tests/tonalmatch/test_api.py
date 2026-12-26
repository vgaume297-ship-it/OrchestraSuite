"""Tests de l'API TonalMatch (phase 1 : dépôt et analyse)."""

from __future__ import annotations

import io

import numpy as np
import pytest
import soundfile as sf

from .conftest import RATE, pink_noise


def wav_bytes(data: np.ndarray, rate: int = RATE) -> bytes:
    buf = io.BytesIO()
    sf.write(buf, np.asarray(data, dtype=np.float32), rate, format="WAV", subtype="PCM_24")
    return buf.getvalue()


def test_spec_decrit_l_outil(client):
    spec = client.get("/api/tonalmatch/spec").json()
    assert "wav" in spec["formats"] and "flac" in spec["formats"]
    assert spec["max_file_mb"] > 0 and spec["max_files"] > 0
    assert {g["ratio"] for g in spec["grids"]} == {3, 12}


def test_version_et_interface(client):
    assert "version" in client.get("/api/version").json()
    page = client.get("/")
    assert page.status_code == 200
    assert "Orchestra Suite" in page.text
    assert client.get("/js/tools/tonalmatch.js").status_code == 200
    assert client.get("/js/app.js").status_code == 200


from .test_eq import shaped

# ------------------------------------------------------------------ égalisation (API)


def _pair_payloads(seconds: float = 8.0):
    """Deux WAV : A = morceau, B = A filtré (shelf grave + cloche + shelf aigu)."""
    n = int(RATE * seconds)
    x = 0.4 * pink_noise(n, seed=4)
    truth = [(1, 120.0, 5.0, 0.707), (0, 1500.0, -4.0, 1.5), (2, 8000.0, 3.0, 0.707)]
    y = shaped(x, truth)
    return wav_bytes(x), wav_bytes(y)


def _upload_pair(client):
    a, b = _pair_payloads()
    files = [("files", ("morceau.wav", a, "audio/wav")),
             ("files", ("reference.wav", b, "audio/wav"))]
    out = client.post("/api/tonalmatch/analyze", files=files).json()
    ids = [f["id"] for f in out["state"]["files"]]
    return ids[0], ids[1]


def test_api_calcul_et_verification(client):
    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})
    assert r.status_code == 200, r.text
    eq = r.json()["eq"]
    st = eq["stats"]
    assert 1 <= st["n_filters"] <= 16
    assert st["target_met"] and st["rms_final"] <= st["target_rms"]
    assert set(eq["filters"][0]) == {"i", "type", "type_label", "freq", "gain", "q"}
    assert len(eq["centers"]) == 125
    assert eq["verify"] is None
    # l'état porte bien l'égalisation
    assert client.get("/api/tonalmatch/state").json()["eq"]["stats"]["n_filters"] == st["n_filters"]

    r = client.post("/api/tonalmatch/eq/verify", json={})
    assert r.status_code == 200, r.text
    v = r.json()["eq"]["verify"]
    assert v["match"] >= 70
    assert abs(v["match"] - st["match"]) <= 15
    assert v["true_peak_after_db"] <= max(v["target_tp_db"], v["true_peak_before_db"]) + 1.0
    assert v["ab"]["preview_gain_db"] is not None
    assert len(v["residual"]) == 125


def test_verify_reanalyse_avec_le_mode_de_A(client, monkeypatch):
    """La vérification réanalyse le corrigé avec EXACTEMENT le mode et la plage de A.

    Les fichiers sont enregistrés ici en mode « median » (non défaut) : si la
    vérification réanalysait avec les défauts (« energy », toute la piste),
    ``verification`` leverait une incohérence et la réponse serait en erreur.
    """
    import suite.tonalmatch.session as session_mod

    orig = session_mod.analyze_file
    appels = []

    def spy(path, **kw):
        if "t0" in kw:                      # réanalyse du corrigé : kwargs capturés
            appels.append(kw)
            return orig(path, **kw)
        kw["mode"] = "median"               # enregistrement des fichiers (B4 : le
        return orig(path, **kw)             # mode vient de la session, on l'impose)

    monkeypatch.setattr(session_mod, "analyze_file", spy)
    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})
    assert r.status_code == 200, r.text
    assert r.json()["eq"]["mode"] == "median"
    r = client.post("/api/tonalmatch/eq/verify", json={})
    assert r.status_code == 200, r.text
    assert appels, "la vérification n'a pas réanalysé le fichier corrigé"
    dernier = appels[-1]
    assert dernier.get("mode") == "median", dernier       # le mode de A, pas « energy »
    assert dernier.get("t0") is None and dernier.get("t1") is None   # toute la piste


def test_api_export_et_fichiers(client):
    a, b = _upload_pair(client)
    client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})
    client.post("/api/tonalmatch/eq/verify", json={})
    for fmt, needle in (("txt", "Filtres"), ("csv", "indice;type"), ("json", '"filtres"'),
                        ("logic", "Channel EQ")):
        r = client.get("/api/tonalmatch/eq/export", params={"fmt": fmt})
        assert r.status_code == 200, fmt
        assert needle in r.text, fmt
    assert client.get("/api/tonalmatch/eq/export", params={"fmt": "xml"}).status_code == 422

    wav = client.get("/api/tonalmatch/eq/wav")
    assert wav.status_code == 200 and wav.content[:4] == b"RIFF"
    assert client.get("/api/tonalmatch/eq/preview", params={"which": "a"}).status_code == 200
    assert client.get("/api/tonalmatch/eq/preview", params={"which": "b"}).status_code == 200


def test_api_eval_manuel(client):
    a, b = _upload_pair(client)
    r = client.post("/api/tonalmatch/eq/eval", json={"filters": [
        {"type": "low_shelf", "freq": 90.0, "gain": 4.0, "q": 0.7},
        {"type": "bell", "freq": 1400.0, "gain": -3.0, "q": 1.4}]})
    assert r.status_code == 422          # aucune comparaison en cours
    client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})
    r = client.post("/api/tonalmatch/eq/eval", json={"filters": [
        {"type": "low_shelf", "freq": 90.0, "gain": 4.0, "q": 0.7},
        {"type": "bell", "freq": 1400.0, "gain": -3.0, "q": 1.4}]})
    assert r.status_code == 200, r.text
    eq = r.json()["eq"]
    assert eq["stats"]["reason"].startswith("paramètres manuels")
    assert [f["type"] for f in eq["filters"]] == ["low_shelf", "bell"]
    assert client.post("/api/tonalmatch/eq/verify", json={}).status_code == 200  # vérifiable aussi


def test_api_egalisation_sans_verification_refusee(client):
    a, b = _upload_pair(client)
    client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})
    # les paramètres sont exportables dès le calcul, l'audio exige la vérification
    assert client.get("/api/tonalmatch/eq/wav").status_code == 422
    assert client.get("/api/tonalmatch/eq/preview").status_code == 422
    assert client.get("/api/tonalmatch/eq/export", params={"fmt": "csv"}).status_code == 200
    # et rien du tout sans calcul
    client.post("/api/tonalmatch/clear")
    assert client.post("/api/tonalmatch/eq/compute", json={"a": "zzz", "b": "zzz"}).status_code == 422
    assert client.get("/api/tonalmatch/eq/export", params={"fmt": "csv"}).status_code == 422


def test_api_refus_des_paires_invalides(client):
    a, b = _upload_pair(client)
    assert client.post("/api/tonalmatch/eq/compute", json={"a": "zzzzzzzz", "b": b}).status_code == 422
    assert client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": "zzzzzzzz"}).status_code == 422
    assert client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": a}).status_code == 422


def test_api_attenuation_de_securite(client):
    """Morceau presque à 0 dBFS + boost d'aigus demandé → atténuation appliquée."""
    n = int(RATE * 8)
    x = 0.4 * pink_noise(n, seed=9)
    x = x / (np.max(np.abs(x)) * 1.02)               # crête ≈ −0,17 dBFS
    y = shaped(x, [(2, 5000.0, 9.0, 0.707)])          # la référence a beaucoup plus d'aigus
    files = [("files", ("chaud.wav", wav_bytes(x), "audio/wav")),
             ("files", ("ref.wav", wav_bytes(y), "audio/wav"))]
    out = client.post("/api/tonalmatch/analyze", files=files).json()
    ids = [f["id"] for f in out["state"]["files"]]
    client.post("/api/tonalmatch/eq/compute", json={"a": ids[0], "b": ids[1]})
    v = client.post("/api/tonalmatch/eq/verify", json={}).json()["eq"]["verify"]
    assert v["safety_gain_db"] < 0, v
    assert v["true_peak_after_db"] <= v["target_tp_db"] + 0.05
    assert v["clipped_samples"] == 0


def test_api_vide_la_session_avec_eq(client):
    a, b = _upload_pair(client)
    client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})
    client.post("/api/tonalmatch/eq/verify", json={})
    out = client.post("/api/tonalmatch/clear").json()
    assert out["state"]["eq"] is None
    assert client.post("/api/tonalmatch/eq/verify", json={}).status_code == 422


def test_analyse_dun_fichier_de_reference(client):
    files = {"files": ("reference.wav", wav_bytes(0.4 * pink_noise(RATE * 5)), "audio/wav")}
    out = client.post("/api/tonalmatch/analyze", files=files).json()
    assert out["rejected"] == []
    assert len(out["accepted"]) == 1
    record = out["accepted"][0]
    assert record["name"] == "reference.wav"
    bands = record["analysis"]["bands"]
    assert bands["label"] == "tiers d'octave"
    assert len(bands["curve"]) == len(bands["centers"]) > 20
    assert record["analysis"]["frames_used"] >= 3
    assert out["state"]["files"] and out["state"]["files"][0]["id"] == record["id"]

    # état et récupération de la courbe sur l'autre grille
    fid = record["id"]
    assert client.get("/api/tonalmatch/state").json()["files"][0]["id"] == fid
    twelfth = client.get(f"/api/tonalmatch/analysis/{fid}", params={"ratio": 12}).json()
    assert twelfth["analysis"]["bands"]["label"] == "douzièmes d'octave"
    assert len(twelfth["analysis"]["bands"]["curve"]) > 80


def test_format_non_supporte_rejete(client):
    files = {"files": ("notes.txt", b"pas du son", "text/plain")}
    out = client.post("/api/tonalmatch/analyze", files=files).json()
    assert out["accepted"] == []
    assert "format" in out["rejected"][0]["error"]


def test_fichier_son_rejete_sans_crasher(client):
    files = {"files": ("cassé.wav", b"\x00\x01\x02\x03" * 10, "audio/wav")}
    out = client.post("/api/tonalmatch/analyze", files=files).json()
    assert out["accepted"] == []
    assert out["rejected"][0]["name"] == "cassé.wav"
    assert client.get("/api/tonalmatch/state").json()["files"] == []


def test_analyse_inconnue_en_erreur(client):
    assert client.get("/api/tonalmatch/analysis/zzzzzzzzzzzz").status_code == 422
    assert client.get("/api/tonalmatch/audio/zzzzzzzzzzzz").status_code == 422


def test_preécoute_audio(client):
    files = {"files": ("piste.wav", wav_bytes(0.4 * pink_noise(RATE * 3)), "audio/wav")}
    fid = client.post("/api/tonalmatch/analyze", files=files).json()["accepted"][0]["id"]
    audio = client.get(f"/api/tonalmatch/audio/{fid}")
    assert audio.status_code == 200
    assert audio.headers["content-type"].startswith("audio/")
    assert audio.content[:4] == b"RIFF"


def test_vide_la_session(client):
    files = {"files": ("a.wav", wav_bytes(0.4 * pink_noise(RATE * 3)), "audio/wav")}
    client.post("/api/tonalmatch/analyze", files=files)
    out = client.post("/api/tonalmatch/clear").json()
    assert out["removed"] == 1
    assert out["state"]["files"] == []


def test_plusieurs_fichiers_dun_seul_envoi(client):
    files = [("files", ("a.wav", wav_bytes(0.4 * pink_noise(RATE * 3)), "audio/wav")),
             ("files", ("b.wav", wav_bytes(0.3 * pink_noise(RATE * 3)), "audio/wav"))]
    out = client.post("/api/tonalmatch/analyze", files=files).json()
    assert len(out["accepted"]) == 2, out
    names = [f["name"] for f in out["state"]["files"]]
    assert sorted(names) == ["a.wav", "b.wav"]


@pytest.mark.parametrize("ext,mime", [(".wav", "audio/wav"), (".flac", "audio/flac"), (".aiff", "audio/aiff")])
def test_formats_d_ecriture(client, ext, mime):
    """WAV, FLAC et AIFF sont bien acceptés (AIFF : pré-écoute convertie)."""
    buf = io.BytesIO()
    fmt = {"aiff": "AIFF", "flac": "FLAC", "wav": "WAV"}[ext.lstrip(".")]
    subtype = "PCM_24" if fmt in ("WAV", "AIFF") else "PCM_16"
    sf.write(buf, 0.4 * pink_noise(RATE * 3), RATE, format=fmt, subtype=subtype)
    files = {"files": (f"piste{ext}", buf.getvalue(), mime)}
    out = client.post("/api/tonalmatch/analyze", files=files).json()
    assert len(out["accepted"]) == 1, out
    fid = out["accepted"][0]["id"]
    audio = client.get(f"/api/tonalmatch/audio/{fid}")
    assert audio.status_code == 200


def test_api_alerte_ecart_non_corrigeable(client):
    """L'API renvoie l'alerte explicite quand l'EQ ne peut pas corriger l'écart.

    A = bruit rose filtré passe-bas (< 500 Hz), B = bruit rose filtré
    passe-haut (> 5 kHz) : les deux spectres ne se recouvrent presque pas, le
    plafond de renforcement empêche de suivre B, la recherche est épuisée avec
    un résiduel hors zone élevé → alerte « écart non corrigeable ».
    """
    from scipy.signal import butter, sosfilt

    n = int(RATE * 8)
    x = 0.4 * pink_noise(n, seed=21)
    a = sosfilt(butter(4, 500.0, "lowpass", fs=RATE, output="sos"), x)
    b = sosfilt(butter(4, 5000.0, "highpass", fs=RATE, output="sos"), x)
    files = [("files", ("morceau.wav", wav_bytes(a), "audio/wav")),
             ("files", ("reference.wav", wav_bytes(b), "audio/wav"))]
    ids = [f["id"] for f in client.post("/api/tonalmatch/analyze", files=files).json()["state"]["files"]]
    r = client.post("/api/tonalmatch/eq/compute", json={"a": ids[0], "b": ids[1]})
    assert r.status_code == 200, r.text
    warns = r.json()["eq"]["warnings"]
    alertes = [w for w in warns if w["kind"] == "ecart_non_corrigeable"]
    assert alertes, f"aucune alerte d'écart non corrigeable : {[w['kind'] for w in warns]}"
    assert "±6 dB" in alertes[0]["message"]
    assert "l’arrangement, la tessiture et le choix de la référence" in alertes[0]["message"]


def test_api_recalage_de_niveau_lufs_c6(client):
    """Le gain sur la source après EQ doit reproduire la préécoute du WAV protégé."""
    a, b = _upload_pair(client)
    eq = client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b}).json()["eq"]
    makeup = eq["makeup_gain_db"]
    assert isinstance(makeup, float) and np.isfinite(makeup), makeup

    v = client.post("/api/tonalmatch/eq/verify", json={}).json()["eq"]["verify"]
    ch = v["channel_gain_db"]
    assert isinstance(ch, float), v.keys()
    raw_peak = v["true_peak_after_db"] - v["safety_gain_db"]
    assert raw_peak + ch <= v["target_tp_db"] + 0.01
    assert ch == pytest.approx(v["safety_gain_db"] + v["ab"]["preview_gain_db"])
    # La correction d'écoute tient compte de l'atténuation déjà appliquée au WAV.
    assert abs((v["makeup_gain_db"] - v["safety_gain_db"]) - v["ab"]["match_db"]) <= 0.05


def test_clear_epargne_la_bibliotheque_de_cibles(client, tmp_path):
    """C8 : ``clear()`` vide les dépôts mais ne touche plus ``targets/``."""
    files = {"files": ("a.wav", wav_bytes(0.4 * pink_noise(RATE * 3)), "audio/wav")}
    client.post("/api/tonalmatch/analyze", files=files)
    targets = tmp_path / "data" / "tonalmatch" / "targets"
    targets.mkdir(parents=True, exist_ok=True)
    cible = targets / "ma_cible.json"
    cible.write_text('{"nom": "référence gardée"}', encoding="utf-8")

    out = client.post("/api/tonalmatch/clear").json()
    assert out["removed"] == 1
    assert out["state"]["files"] == []
    assert cible.exists(), "la bibliothèque de cibles ne doit pas être vidée"


def test_api_eval_liste_vide_et_cle_absente(client):
    """A4-fix : ``filters: []`` = aucune EQ (pas de recherche) ; la clé
    absente déclenche la recherche complète, comme ``compute``."""
    a, b = _upload_pair(client)
    client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b})

    vide = client.post("/api/tonalmatch/eq/eval", json={"filters": []})
    assert vide.status_code == 200, vide.text
    eq = vide.json()["eq"]
    assert eq["stats"]["n_filters"] == 0 and eq["filters"] == []
    assert eq["makeup_gain_db"] == 0.0
    assert eq["stats"]["rms_final"] == eq["stats"]["rms_initial"]
    # la vérification refuse une EQ vide
    assert client.post("/api/tonalmatch/eq/verify", json={}).status_code == 422

    cherche = client.post("/api/tonalmatch/eq/eval", json={})
    assert cherche.status_code == 200, cherche.text
    assert cherche.json()["eq"]["stats"]["n_filters"] >= 1   # recherche complète

    mauvais = client.post("/api/tonalmatch/eq/eval", json={"filters": "low_shelf"})
    assert mauvais.status_code == 422


def test_api_force_et_profil(client):
    """/api/tonalmatch/eq/compute transmet profil et force ; force 0 = aucun filtre, export le mentionne."""
    from scipy.signal import butter, sosfilt

    n = int(RATE * 8)
    x = 0.4 * pink_noise(n, seed=5)
    a = sosfilt(butter(2, 300.0, "highpass", fs=RATE, output="sos"), x)
    b = 0.4 * pink_noise(n, seed=6)
    files = [("files", ("a.wav", wav_bytes(a), "audio/wav")),
             ("files", ("b.wav", wav_bytes(b), "audio/wav"))]
    ids = [f["id"] for f in client.post("/api/tonalmatch/analyze", files=files).json()["state"]["files"]]
    r0 = client.post("/api/tonalmatch/eq/compute", json={"a": ids[0], "b": ids[1], "profile": "doux", "strength": 0})
    assert r0.status_code == 200, r0.text
    eq0 = r0.json()["eq"]
    assert eq0["profile"] == "doux" and eq0["strength"] == 0.0 and eq0["filters"] == []
    r1 = client.post("/api/tonalmatch/eq/compute", json={"a": ids[0], "b": ids[1], "profile": "standard", "strength": 0.5})
    eq1 = r1.json()["eq"]
    assert eq1["strength"] == 0.5
    assert any(w["kind"] == "correction_partielle" for w in eq1["warnings"])


def test_wav_export_matches_unclipped_reference(client):
    """Le WAV doit correspondre au filtre linéaire et au seul gain de sécurité."""
    from scipy.signal import sosfilt
    from suite.tonalmatch.analysis.render import sos_matrix

    wave = 0.94 * np.sin(2 * np.pi * 1000 * np.arange(RATE * 2) / RATE)
    source = wav_bytes(wave)
    response = client.post("/api/tonalmatch/analyze", files=[
        ("files", ("source.wav", source, "audio/wav")),
        ("files", ("ref.wav", wav_bytes(0.5 * wave), "audio/wav")),
    ])
    a, b = [item["id"] for item in response.json()["accepted"]]
    seed = [{"type": "bell", "freq": 1000, "gain": 4, "q": 1.0}]
    result = client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b, "seed": seed, "optimize": False})
    assert result.is_success, result.text
    result = client.post("/api/tonalmatch/eq/verify", json={})
    assert result.is_success, result.text
    eq = result.json()["eq"]
    y = sosfilt(sos_matrix(eq["filters"], RATE), sf.read(io.BytesIO(source))[0])
    assert np.abs(y).max() > 1.1
    expected = y * 10 ** (eq["verify"]["safety_gain_db"] / 20)
    rendered = sf.read(io.BytesIO(client.get("/api/tonalmatch/eq/wav").content))[0]
    assert np.max(np.abs(rendered - expected)) < 3e-7
    assert eq["verify"]["true_peak_after_db"] <= -1.0
    assert eq["verify"]["safety_gain_db"] < -3
    preview = client.get("/api/tonalmatch/eq/preview", params={"which": "b"}).content
    expected_listening = y * 10 ** (eq["verify"]["channel_gain_db"] / 20)
    assert np.max(np.abs(sf.read(io.BytesIO(preview))[0] - expected_listening)) < 5e-7


def test_reopen_portions_and_invalidate_previous_eq(client, tmp_path):
    from suite.tonalmatch.session import TonalSession

    prefix = "/api/tonalmatch"
    a, b = _upload_pair(client)
    assert client.post(prefix + "/analyze/range", json={"id": a, "t0": 0.2, "t1": 1.5}).is_success
    folder = tmp_path / "data" / "tonalmatch"
    restored = TonalSession(folder)
    state = restored.state()
    assert len(state["files"]) == 3
    assert state["files"][2]["analysis"]["range"] == [0.2, 1.5]
    eq = restored.compute(a, b, seed=[], profile="doux", strength=0.5)
    assert restored.eval([], eq["id"])["strength"] == 0.5
    assert restored.state()["eq"]["profile"] == "doux"
    assert restored.reanalyze_mode("loud")["eq"] is None
    assert TonalSession(folder).state()["mode"] == "loud"
    assert restored.clear() == 2
    assert not TonalSession(folder).state()["files"]


def test_rejected_settings_leave_current_eq_unchanged(client):
    prefix = "/api/tonalmatch/eq"
    a, b = _upload_pair(client)
    src = {"a": a, "b": b, "seed": []}
    first = client.post(prefix + "/compute", json=src).json()["eq"]["id"]
    for field, value in (("strength", None), ("strength", "inf"), ("strength", -1),
                         ("seed", {}), ("seed", [None]), ("seed", [{"q": 0}]), ("profile", [])):
        assert client.post(prefix + "/compute", json={**src, field: value}).status_code == 422
    for target in ("nan", None, 1, -1000):
        assert client.post(prefix + "/verify", json={"target_tp_db": target}).status_code == 422
    assert client.post(prefix + "/eval", json={"eq_id": "expired", "filters": []}).status_code == 422
    assert client.get("/api/tonalmatch/state").json()["eq"]["id"] == first


def test_failed_reanalysis_is_atomic(client, tmp_path):
    from suite.tonalmatch.session import TonalError, TonalSession

    a, b = _upload_pair(client)
    session = TonalSession(tmp_path / "data" / "tonalmatch")
    session.compute(a, b, seed=[])
    before = session.state()
    session.audio_path(b)[0].unlink()
    with pytest.raises(TonalError):
        session.reanalyze_mode("loud")
    assert session.state() == before


def test_invalid_target_does_not_break_library(tmp_path):
    from suite.tonalmatch.session import TonalError, TonalSession

    session = TonalSession(tmp_path)
    (session.targets_dir / "broken.json").write_text('{"sources": [1], "n_tracks": "n/a"}')
    assert session.list_targets() == []
    outside = tmp_path / "keep.json"
    outside.write_text("{}")
    with pytest.raises(TonalError):
        session.delete_target("../keep")
    assert outside.is_file()

@pytest.mark.parametrize("route", ["export", "wav", "preview", "solo"])
def test_stale_download_guard(client, route):
    response = client.get("/api/tonalmatch/eq/" + route, params={"eq_id": "expired"})
    assert response.status_code == 422
    assert "autre onglet" in response.json()["detail"]


def test_session_inchangee_apres_echec_de_sauvegarde(client, tmp_path, monkeypatch):
    from pathlib import Path

    rep = tmp_path / "data/tonalmatch"
    source = {"files": ("source.wav", wav_bytes(pink_noise(4 * RATE)))}
    base = "/api/tonalmatch"
    item = client.post(f"{base}/analyze", files=source).json()["accepted"][0]
    saved = (rep / "session.json").read_bytes()
    state = client.get(f"{base}/state").json()
    replace = Path.replace

    def refuse_index(self, dest):
        if dest == rep / "session.json":
            raise OSError("Disque plein")
        return replace(self, dest)

    with monkeypatch.context() as m:
        m.setattr(Path, "replace", refuse_index)
        out = client.post(f"{base}/analyze", files=source).json()
        assert not out["accepted"] and "session" in out["rejected"][0]["error"]
        assert client.post(f"{base}/analyze/mode", json={"mode": "loud"}).status_code == 507
        span = {"id": item["id"], "t0": 0.0, "t1": 3.0}
        assert client.post(f"{base}/analyze/range", json=span).status_code == 507
        assert client.get(f"{base}/state").json() == state
        assert (rep / "session.json").read_bytes() == saved
        assert len(list((rep / "uploads").iterdir())) == 1
        assert not list(rep.glob(".tmp-*"))
    assert client.post(f"{base}/analyze/mode", json={"mode": "loud"}).status_code == 200


def test_gains_identiques_dans_les_quatre_exports(client):
    a, b = _upload_pair(client)
    filters = [{"type": "low_shelf", "freq": freq, "gain": 4.0, "q": 0.7} for freq in (100, 300)]
    eq_path = "/api/tonalmatch/eq"
    assert client.post(eq_path + "/compute", json={"a": a, "b": b, "seed": filters, "optimize": False}).is_success
    eq = client.post(eq_path + "/verify", json={"target_tp_db": -24}).json()["eq"]
    v = eq["verify"]
    assert v["safety_gain_db"] < -10 and v["ab"]["limited_by_peak"]
    gain = v["channel_gain_db"]
    assert gain == pytest.approx(v["safety_gain_db"] + v["ab"]["preview_gain_db"])
    assert abs(gain - eq["makeup_gain_db"]) > 5
    results = {fmt: client.get(eq_path + "/export", params={"fmt": fmt}) for fmt in ("json", "csv", "logic", "txt")}
    assert results["json"].json()["gain_de_canal_conseille_db"] == gain
    assert f"# gain_de_canal_conseille_db;{gain:.2f}" in results["csv"].text
    for fmt in ("txt", "logic"):
        assert f"{gain:+.2f} dB sur la piste source".replace(".", ",") in results[fmt].text
    assert results["logic"].text.count("Bande 2 ") == 2


@pytest.mark.parametrize("low,bells,high", [(0, 0, 0), (1, 4, 1), (0, 5, 0), (2, 9, 3), (0, 16, 0)])
def test_fiche_logic_conserve_tous_les_filtres(low, bells, high):
    from suite.tonalmatch.exports import _instances

    types = ["low_shelf"] * low + ["bell"] * bells + ["high_shelf"] * high
    filters = [{"type": kind, "i": i} for i, kind in enumerate(types)]
    groups = _instances(filters)
    assert len(groups) == max(low, (bells + 3) // 4, high)
    assert sorted(f["i"] for group in groups for _, f in group) == list(range(len(filters)))
    for group in groups:
        assert len({band for band, _ in group}) == len(group)
        for band, item in group:
            assert band in {"low_shelf": [2], "bell": [3, 4, 5, 6], "high_shelf": [7]}[item["type"]]


def test_filtres_numeriques_refusent_les_booleens(client):
    a, b = _upload_pair(client)
    seed = {"type": "bell", "freq": 400, "gain": 6, "q": 1}
    for key in ("freq", "gain", "q"):
        response = client.post("/api/tonalmatch/eq/compute", json={"a": a, "b": b, "seed": [{**seed, key: True}]})
        assert response.status_code == 422
    assert client.post("/api/tonalmatch/eq/verify", json={"target_tp_db": False}).status_code == 422
