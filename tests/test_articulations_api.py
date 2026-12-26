"""Contrat HTTP de /api/articulations (TestClient, un routeur)."""

from __future__ import annotations

import threading
import time

import pytest

from conftest import real_file
from suite.articulations import api as api_mod
from suite.articulations.api import create_router
from suite.articulations.dispatch_by_articulation import Cancelled
from suite.core import llm
from suite.core.midi import load_midi

P = "/api/articulations"
QUATUOR = "quatuor_articulations.mid"
BIG_BAND = "big_band_mix.mid"


@pytest.fixture
def client(router_client, tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "status", lambda force=False: {"ok": False})
    return router_client(create_router, tmp_path / "articulations")


def upload(client, name, filename=None):
    data = real_file("Articulations", name).read_bytes()
    r = client.post(f"{P}/upload", files={"file": (filename or name, data, "audio/midi")})
    assert r.status_code == 200, r.text
    return r.json(), data


def wait_job(client, job_id, timeout=60):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"{P}/dispatch/status/{job_id}").json()
        if s["status"] not in ("queued", "running", "cancelling"):
            return s
        time.sleep(0.02)
    raise AssertionError("tâche jamais terminée")


def test_spec_contract(client):
    spec = client.get(f"{P}/spec").json()
    keys = {s["key"] for s in spec["reglages"]}
    assert {"legato_gap_threshold_ms", "staccato_threshold_ms", "confidence_threshold"} <= keys
    for s in spec["reglages"]:
        assert set(s) == {"key", "default", "min", "max", "step", "label", "description"}
        assert s["min"] <= s["default"] <= s["max"] and s["label"] and s["description"].endswith(".")
    assert [a["label"] for a in spec["articulations"]] == ["legato", "long", "staccato", "staccatissimo",
                                                           "marcato", "spiccato", "pizzicato", "tremolo"]
    assert all(a["definition"] for a in spec["articulations"])
    roles = {r["role"] for r in spec["roles"]}
    assert {"melody", "bass", "accompaniment", "pad", "fx"} <= roles


def test_errors_are_french_and_typed(client, monkeypatch):
    r = client.post(f"{P}/merge")
    assert r.status_code == 400 and "Aucun fichier MIDI" in r.json()["detail"]
    r = client.post(f"{P}/upload", files={"file": ("x.txt", b"abc", "text/plain")})
    assert r.status_code == 415
    r = client.post(f"{P}/upload", files={"file": ("x.mid", b"pas du midi", "audio/midi")})
    assert r.status_code == 400 and "illisible" in r.json()["detail"]
    monkeypatch.setattr(api_mod, "MAX_MIDI_BYTES", 100)
    data = real_file("Articulations", QUATUOR).read_bytes()
    r = client.post(f"{P}/upload", files={"file": ("b.mid", data, "audio/midi")})
    assert r.status_code == 413 and "taille maximale" in r.json()["detail"]


def test_upload_reports_articulated_tracks_and_mode(client):
    info, _ = upload(client, QUATUOR)
    assert info["mode_recommande"] == "dispatcher"
    assert [t["already_articulated"] for t in info["pistes"]] == [False] * 4
    assert info["pistes"][0]["sorties_prevues"][0] == "Violin I Legato"
    info, _ = upload(client, BIG_BAND)
    assert info["mode_recommande"] == "valider"
    by_name = {t["nom"]: t for t in info["pistes"]}
    assert by_name["Horns Tenuto"]["already_articulated"] is True
    assert by_name["Horns Tenuto"]["articulation"] == "Tenuto"
    assert by_name["Güiro"]["nom_brut"] == "GÃ¼iro" and by_name["Güiro"]["batterie"] is True


def test_new_upload_resets_state(client):
    upload(client, QUATUOR)
    assert client.post(f"{P}/roles", json={"roles": {"Violin I": "melody"}}).status_code == 200
    job = client.post(f"{P}/dispatch", json={"dry_run": True}).json()["job_id"]
    assert wait_job(client, job)["status"] == "done"
    assert client.get(f"{P}/rapport").json()["total_notes"] == 868
    upload(client, QUATUOR)
    assert client.get(f"{P}/roles").json()["assigned_roles"] == {}
    assert client.get(f"{P}/rapport").json()["total_notes"] == 0
    assert client.get(f"{P}/etat").json()["historique"] == []


def test_dispatch_job_download_and_revert(client):
    _, original = upload(client, QUATUOR)
    # dry run : fichier de travail inchangé
    job = client.post(f"{P}/dispatch", json={"dry_run": True}).json()["job_id"]
    s = wait_job(client, job)
    assert s["status"] == "done" and s["result"]["dry_run"] is True
    assert s["result"]["pistes_apres"] > 4 and s["result"]["telechargement_modifie"] is False
    assert client.get(f"{P}/download").content == original
    assert client.get(f"{P}/etat").json()["modifie"] is False
    # vrai dispatch
    job = client.post(f"{P}/dispatch", json={}).json()["job_id"]
    s = wait_job(client, job)
    assert s["status"] == "done", s["error"]
    assert s["progress"]["done"] == s["progress"]["total"] == 4
    r = client.get(f"{P}/download")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/midi"
    assert 'filename="quatuor_articulations.mid"' in r.headers["content-disposition"]
    pm = load_midi(r.content)
    assert sum(len(i.notes) for i in pm.instruments) == 868
    assert all(" " in i.name and i.name.split()[-1][0].isupper() for i in pm.instruments)
    rap = client.get(f"{P}/rapport", params={"review_only": True, "limit": 5}).json()
    assert rap["total_notes"] == 868 and len(rap["details"]) <= 5
    # retour à l'original
    assert client.post(f"{P}/revert").status_code == 200
    assert client.get(f"{P}/download").content == original
    assert client.get(f"{P}/download", params={"original": True}).content == original


def test_job_cancel(client, monkeypatch):
    upload(client, QUATUOR)
    started = threading.Event()

    def slow_dispatch(pm, opts, progress=None, cancelled=None, chat=None):
        started.set()
        while not cancelled():
            time.sleep(0.01)
        raise Cancelled()

    monkeypatch.setattr(api_mod, "dispatch_pm", slow_dispatch)
    job = client.post(f"{P}/dispatch", json={}).json()["job_id"]
    assert started.wait(5)
    assert client.post(f"{P}/dispatch/cancel/{job}").json() == {"ok": True}
    assert wait_job(client, job)["status"] == "cancelled"
    assert client.post(f"{P}/dispatch/cancel/{job}").status_code == 409
    assert client.get(f"{P}/dispatch/status/inconnu").status_code == 404


def test_merge_endpoint_counts(client):
    _, original = upload(client, QUATUOR)
    r = client.post(f"{P}/merge").json()
    assert (r["pistes_avant"], r["pistes_apres"], r["notes_avant"], r["notes_apres"]) == (4, 4, 868, 868)
    assert client.get(f"{P}/download").content == original  # rien à fusionner : octets inchangés


def test_reglages_and_roles_validation(client):
    r = client.post(f"{P}/reglages", json={"staccato_threshold_ms": 9999, "legato_gap_threshold_ms": 60}).json()
    assert r["saisis"] == {"staccato_threshold_ms": 600, "legato_gap_threshold_ms": 60}
    assert r["provenance"]["legato_gap_threshold_ms"] == "reglages"
    assert client.post(f"{P}/reglages", json={"inconnu": 1}).status_code == 422
    r = client.post(f"{P}/reglages", json={"staccato_threshold_ms": None}).json()
    assert r["saisis"] == {"legato_gap_threshold_ms": 60}
    assert client.delete(f"{P}/reglages").json()["saisis"] == {}
    assert client.post(f"{P}/roles", json={"roles": {"A": "chef"}}).status_code == 422
    assert client.post(f"{P}/roles", json={"role_profiles": {"melody": ["tenuto"]}}).status_code == 422
    r = client.post(f"{P}/roles", json={"roles": {"A": "bass"}, "role_profiles": {"melody": ["legato"]}}).json()
    assert r["role_profiles"]["melody"] == ["legato"] and r["assigned_roles"] == {"A": "bass"}


def test_validation_sources(client):
    upload(client, BIG_BAND)
    r = client.post(f"{P}/validate", json={}).json()
    assert r["source_catalogue"] == "exemple" and r["nb_exact"] == 33 and r["nb_inconnu"] == 4
    rtf = real_file("Articulations", "Big Band - Articulations.rtf").read_bytes()
    up = client.post(f"{P}/upload-articulations", files={"file": ("cat.rtf", rtf, "application/rtf")}).json()
    assert up["nb_noms"] == 69 and up["instruments"]["Violins"][-1] == "Longharmonics"
    r = client.post(f"{P}/validate", json={}).json()
    assert r["source_catalogue"] == "fichier" and r["nb_exact"] == 33
    r = client.post(f"{P}/validate", json={"catalogue": ["Horns Tenuto"]}).json()
    assert r["source_catalogue"] == "corps" and r["nb_exact"] == 1
    assert client.get(f"{P}/articulations").json()["loaded"] is True
    assert client.delete(f"{P}/articulations").json() == {"ok": True}


def test_ai_profile_falls_back_to_heuristic(client):
    upload(client, QUATUOR)
    r = client.post(f"{P}/ia/profil", json={"intention": "doux"}).json()
    assert r["source"] == "heuristique" and r["suggestions"][0]["roles"]
    feats = client.get(f"{P}/ia/profil-technique").json()
    assert feats["fichier"]["nb_notes_total"] == 868


def test_pistes_lecture_seule_ne_revient_pas_a_l_original(router_client, tmp_path):
    """GET /pistes relit le fichier de travail sans annuler une fusion."""
    from conftest import real_file
    from suite.articulations.api import create_router

    path = real_file("Articulations", "quatuor_articulations.mid")
    c = router_client(create_router, tmp_path / "arti")
    assert c.get("/api/articulations/pistes").status_code == 400
    c.post("/api/articulations/upload", files={"file": (path.name, path.read_bytes(), "audio/midi")})
    job = c.post("/api/articulations/dispatch", json={}).json()["job_id"]
    import time
    for _ in range(100):
        s = c.get(f"/api/articulations/dispatch/status/{job}").json()
        if s["status"] == "done":
            break
        time.sleep(0.1)
    after = len(s["result"]["pistes"])
    r = c.get("/api/articulations/pistes").json()
    assert len(r["pistes"]) == after
    assert c.get("/api/articulations/etat").json()["modifie"] is True


def test_roles_et_profils_fusionnes_sans_effacer_les_autres(router_client, tmp_path):
    """Modifier un rôle ou un profil ne doit pas effacer les autres (audit QA)."""
    from suite.articulations.api import create_router

    c = router_client(create_router, tmp_path / "arti")
    c.post("/api/articulations/roles", json={"roles": {"Trumpet": "melody"}})
    c.post("/api/articulations/roles", json={"roles": {"Trombone": "bass"}})
    r = c.get("/api/articulations/roles").json()
    assert r["assigned_roles"] == {"Trumpet": "melody", "Trombone": "bass"}
    c.post("/api/articulations/roles", json={"role_profiles": {"melody": ["legato", "long"]}})
    c.post("/api/articulations/roles", json={"role_profiles": {"bass": ["long"]}})
    r = c.get("/api/articulations/roles").json()
    assert r["role_profiles"]["melody"] == ["legato", "long"] and r["role_profiles"]["bass"] == ["long"]
    assert r["assigned_roles"] == {"Trumpet": "melody", "Trombone": "bass"}
    # « auto » retire le rôle ; « replace » remplace l'ensemble
    c.post("/api/articulations/roles", json={"roles": {"Trumpet": "auto"}})
    assert c.get("/api/articulations/roles").json()["assigned_roles"] == {"Trombone": "bass"}
    c.post("/api/articulations/roles", json={"roles": {"Horns": "pad"}, "replace": True})
    assert c.get("/api/articulations/roles").json()["assigned_roles"] == {"Horns": "pad"}


def test_profil_de_role_vide_refuse(router_client, tmp_path):
    from suite.articulations.api import create_router

    c = router_client(create_router, tmp_path / "arti")
    r = c.post("/api/articulations/roles", json={"role_profiles": {"melody": []}})
    assert r.status_code == 422 and "au moins une articulation" in r.json()["detail"]


def test_suggestion_heuristique_ne_bloque_pas_forcer(router_client, tmp_path, monkeypatch):
    """La suggestion sans IA ne doit ni exclure les pistes conservées (« pas_de_dispatch »)
    ni figer les seuils globaux au niveau instrument."""
    from conftest import real_file
    from suite.articulations import llm_advisor

    path = real_file("Articulations", "quatuor_articulations.mid")
    import pretty_midi, io
    pm = pretty_midi.PrettyMIDI(io.BytesIO(path.read_bytes()))
    prof = llm_advisor.heuristic_profile(pm)
    for inst in prof["suggestions"][0]["instruments"].values():
        assert inst != "pas_de_dispatch"
        assert set(inst) == {"articulation_names"}


def test_roles_detectes_affiches_et_journal_sans_ensemble(router_client, tmp_path):
    """Après analyse, le rôle dominant est renvoyé (jamais « ensemble ») avec sa répartition,
    et la détection est consultable sans lancer de dispatch."""
    import time

    from conftest import real_file
    from suite.articulations.api import create_router

    path = real_file("Articulations", "quatuor_articulations.mid")
    c = router_client(create_router, tmp_path / "arti")
    assert c.get("/api/articulations/roles/detection").status_code == 400
    c.post("/api/articulations/upload", files={"file": (path.name, path.read_bytes(), "audio/midi")})
    det = c.get("/api/articulations/roles/detection").json()
    assert det["mode"] == "ensemble"
    assert det["pistes"]["0"]["role"] == "melody" and det["pistes"]["0"]["source"] == "ensemble"
    assert sum(det["pistes"]["0"]["repartition"].values()) in range(98, 103)
    valid = {"melody", "accompaniment", "bass", "fx", "pad", "auto"}
    assert all(p["role"] in valid for p in det["pistes"].values())

    # rôle fixé à la main : provenance « manuel », les autres passent en détection par piste
    c.post("/api/articulations/roles", json={"roles": {"Viola": "accompaniment"}})
    det = c.get("/api/articulations/roles/detection").json()
    assert det["pistes"]["2"] == {"role": "accompaniment", "source": "manuel", "repartition": {}}
    assert det["mode"] == "ensemble"  # les autres pistes restent analysées ensemble, sous contrainte
    assert det["pistes"]["0"]["source"] == "ensemble"
    c.post("/api/articulations/roles", json={"roles": {"Viola": "auto"}})

    job = c.post("/api/articulations/dispatch", json={"dry_run": True}).json()["job_id"]
    for _ in range(100):
        s = c.get(f"/api/articulations/dispatch/status/{job}").json()
        if s["status"] == "done":
            break
        time.sleep(0.1)
    roles = {l["instrument"]: l for l in s["result"]["log"] if l["action"] == "dispatchee"}
    assert all(l["role"] != "ensemble" for l in roles.values())
    assert roles["Violin I"]["role"] == "melody" and roles["Violin I"]["role_source"] == "ensemble"
    assert roles["Violin I"]["role_repartition"]



def test_role_impose_sert_de_contrainte_a_l_analyse_d_ensemble(router_client, tmp_path):
    """Imposer Violoncello = basse : l'alto ne doit plus être majoritairement « basse »
    (une seule basse à la fois), au lieu d'une analyse piste par piste."""
    from conftest import real_file
    from suite.articulations.api import create_router

    path = real_file("Articulations", "quatuor_articulations.mid")
    c = router_client(create_router, tmp_path / "arti")
    c.post("/api/articulations/upload", files={"file": (path.name, path.read_bytes(), "audio/midi")})
    c.post("/api/articulations/roles", json={"roles": {"Violoncello": "bass"}})
    det = c.get("/api/articulations/roles/detection").json()["pistes"]
    assert det["3"]["source"] == "manuel" and det["3"]["role"] == "bass"
    assert det["2"]["source"] == "ensemble" and det["2"]["role"] != "bass"
    assert det["2"]["repartition"].get("bass", 0) < 20
    assert det["0"]["role"] == "melody"


def _local_sample(client, name="test.mid"):
    from test_humanizer_utils import build_midi

    midi = build_midi([(1, 0, 60 + i, 480 * i, 480 * i + 210, 80) for i in range(6)],
                      n_tracks=1, track_names=["Viola"])
    response = client.post(f"{P}/upload", files={"file": (name, midi, "audio/midi")})
    assert response.status_code == 200
    return response.json()["revision"], midi


def test_revisions_tri_transfert_et_retour(client):
    revision, midi = _local_sample(client)
    url = f"{P}/dispatch?revision={revision}"
    preview = wait_job(client, client.post(url, json={"dry_run": True}).json()["job_id"])
    assert preview["result"]["revision"] == revision
    assert client.get(f"{P}/download?revision={revision}").content == midi
    applied = wait_job(client, client.post(url, json={}).json()["job_id"])
    new = applied["result"]["revision"]
    assert new != revision
    assert client.get(f"{P}/download?revision={revision}").status_code == 409
    assert client.post(f"{P}/merge?revision={revision}").status_code == 409
    assert client.post(url, json={}).status_code == 409
    assert client.get(f"{P}/download?revision={new}").status_code == 200
    back = client.post(f"{P}/revert?revision={new}").json()
    assert back["revision"] not in (new, revision)
    assert client.get(f"{P}/download").content == midi


@pytest.mark.parametrize("action", ["cancel", "upload", "revert"])
def test_concurrence_et_annulation_tardive(client, monkeypatch, action):
    start, end = threading.Event(), threading.Event()
    real_write = api_mod.write_midi

    def suspend(pm):
        data = real_write(pm)
        start.set()
        assert end.wait(3)
        return data

    monkeypatch.setattr(api_mod, "write_midi", suspend)
    revision, original = _local_sample(client)
    job = client.post(f"{P}/dispatch", json={}).json()["job_id"]
    assert start.wait(3)
    try:
        assert client.post(f"{P}/dispatch", json={}).status_code == 409
        if action == "cancel":
            assert client.post(f"{P}/dispatch/cancel/{job}").status_code == 200
        elif action == "upload":
            revision, original = _local_sample(client, "autre.mid")
        else:
            revision = client.post(f"{P}/revert").json()["revision"]
    finally:
        end.set()
    status = wait_job(client, job)
    assert status["status"] == ("error" if action == "revert" else "cancelled")
    assert client.get(f"{P}/download?revision={revision}").content == original


def test_options_incorrectes_et_ia_indisponible(client):
    _local_sample(client)
    for payload in ({"dry_run": "false"}, {"pistes": ["piste"]}, {"use_curves": 1}):
        assert client.post(f"{P}/dispatch", json=payload).status_code == 422
    assert client.post(f"{P}/roles", json={"roles": {"Cor": []}}).status_code == 422
    job = client.post(f"{P}/dispatch", json={"use_curves": True}).json()["job_id"]
    result = wait_job(client, job)
    assert result["status"] == "done" and result["result"]["avertissement_courbes"]


def test_commandes_et_catalogue(client, tmp_path, capsys):
    import json
    from suite.articulations import dispatch_by_articulation as dispatch
    from suite.articulations import merge_tracks_by_name, validate_articulations

    _, raw = _local_sample(client)
    assert client.get(f"{P}/catalogue").json()["exemple"]
    assert "instruments" in client.get(f"{P}/dispatch-config").json()
    src, merged, sorted_midi, report = (tmp_path / name for name in ("in.mid", "merge.mid", "sort.mid", "report.json"))
    src.write_bytes(raw)
    args = [str(src), str(merged)]
    assert merge_tracks_by_name.main(args + ["--dry-run"]) == 0 and not merged.exists()
    assert merge_tracks_by_name.main(args) == 0
    args = [str(merged), str(sorted_midi)]
    assert dispatch.main(args + ["--dry-run", "--report", str(report)]) == 0 and not sorted_midi.exists()
    assert "details" in json.loads(report.read_text(encoding="utf-8"))
    cfg = tmp_path / "cfg.json"
    cfg.write_text("[]")
    assert dispatch.main(args + ["--config", str(cfg)]) == 2
    cfg.write_text("{}")
    assert dispatch.main(args + ["--config", str(cfg)]) == 0
    capsys.readouterr()
    code = validate_articulations.main([str(sorted_midi), "--json"])
    data = json.loads(capsys.readouterr().out)
    assert code == int(bool(data["nb_issues"])) and data["nb_pistes"]
    assert validate_articulations.main([str(sorted_midi)]) == code
    assert validate_articulations.main([str(tmp_path / "missing.mid")]) == 2


def test_courbes_par_phrase_sans_service_externe(client):
    import random
    from suite.articulations import naming, phrase_curves as pc
    from suite.articulations.dispatch_by_articulation import DispatchOptions, dispatch_pm

    _, raw = _local_sample(client)
    pm = load_midi(raw)
    assert naming.articulation_to_label("Short") == "staccato"
    assert naming.articulation_to_label("inconnue") is None
    assert pc.sample_short_group(0.5, random.Random(1), False) in ("spiccato", "staccato", "staccatissimo")
    result = dispatch_pm(pm, DispatchOptions(use_curves=True), chat=lambda *a, **kw: (
        pc.CURVE_EXAMPLE.replace("inst_p0", "Viola_p0"), "stop"))
    assert result["courbes"]["ia"] == 1
