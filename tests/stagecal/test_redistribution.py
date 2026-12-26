"""Recalcul heuristique du panoramique : redistribution locale par section.

Couverture des règles : minimiser les déplacements, retour vers les cases 3D après
une suppression (sans grille régulière), poussée répartie sur plusieurs voisins,
rien hors de la section modifiée, verrous intangibles, conflits chiffrés,
déterminisme, idempotence, propriétés sur toutes les dispositions ; plus l'API.
"""

from __future__ import annotations

import pytest

from suite.stagecal import layouts, model
from suite.stagecal.redistribution import pans_effectif, redistribuer


def pans_layout(instrument_id):
    return layouts.pans_disposition(layouts.choisir("big_band"))[instrument_id]


def piste(pid, instrument, pan=None, verrou=False, nom=None):
    return model.normalize_track({
        "id": pid, "nom": nom or instrument, "instrument": instrument,
        "pan": pan, "verrou": verrou}, 0)


def pans_avant(*pistes):
    return {p["id"]: {"pan": p["pan"], "instrument": p["instrument"], "nom": p["nom"]}
            for p in pistes}


def par_id(resultat):
    return {p["piste_id"]: p for p in resultat["propositions"]}


def test_ajout_dans_un_groupe_plusieurs_instruments():
    """Ajout du ténor 2 chez les saxophones : case 3D seule, voisins intacts."""
    dep = [piste("t1", "sax_alto_1"), piste("t2", "sax_alto_2"),
           piste("t3", "sax_tenor_1"), piste("t5", "sax_baritone")]
    r = redistribuer(dep + [piste("t4", "sax_tenor_2", nom="Sax ténor 2")],
                     layouts.choisir("big_band"), pans_avant(*dep))
    prop = par_id(r)
    assert prop["t4"]["apres"] == pans_layout("sax_tenor_2")
    assert prop["t4"]["avant"] is None and prop["t4"]["verrou"] is False
    layout = {"t1": "sax_alto_1", "t2": "sax_alto_2",
              "t3": "sax_tenor_1", "t5": "sax_baritone"}
    for pid, ins in layout.items():
        assert prop[pid]["apres"] == pans_layout(ins)


def test_suppression_recentre_le_pupitre_meme_avec_pans_deja_deranges():
    """Sax ténor 1 retiré : les quatre restants se resserrent autour du centre du pupitre."""
    dep = [piste("t1", "sax_alto_1", pan=-40), piste("t2", "sax_alto_2", pan=-28.4),
           piste("t3", "sax_tenor_1", pan=0), piste("t4", "sax_tenor_2"),
           piste("t5", "sax_baritone", pan=28.4)]
    pans = pans_avant(*dep)
    reste = [t for t in dep if t["id"] != "t3"]
    r = redistribuer(reste, layouts.choisir("big_band"), pans)
    prop = par_id(r)
    attendu = {"t2": -21.3, "t1": -7.1, "t4": 7.1, "t5": 21.3}
    assert {k: v["apres"] for k, v in prop.items()} == attendu
    assert "non renseigné" in prop["t4"]["raison"]
    assert "sax_tenor_1" in prop["t1"]["raison"]
    assert r == redistribuer(reste, layouts.choisir("big_band"), pans)


def test_trompette_1_retiree_toutes_les_autres_bougent():
    """Big band chargé, trompette 1 retirée : pupitre resserré et centré (−1,8 / −0,6 / +0,6 m)."""
    d = layouts.choisir("big_band", "standard")
    pl = layouts.pans_disposition(d)
    ids = ["trumpet_1", "trumpet_2", "trumpet_3", "trumpet_4"]
    for declares in (True, False):
        dep = [piste(i, i, pan=pl[i] if declares else None) for i in ids]
        r = redistribuer([t for t in dep if t["id"] != "trumpet_1"], d, pans_avant(*dep))
        prop = par_id(r)
        assert {k: v["apres"] for k, v in prop.items()} == {
            "trumpet_2": -21.3, "trumpet_3": -7.1, "trumpet_4": 7.1}
        assert declares is False or "trumpet_1" in prop["trumpet_3"]["raison"]


def test_trompettes_1_et_3_retirees_les_deux_restantes_se_rapprochent():
    """Cas signalé : les trompettes 2 et 4 ne doivent pas rester statiques."""
    d = layouts.choisir("big_band", "standard")
    pl = layouts.pans_disposition(d)
    ids = ["trumpet_1", "trumpet_2", "trumpet_3", "trumpet_4"]
    dep = [piste(i, i, pan=pl[i]) for i in ids]
    r = redistribuer([t for t in dep if t["id"] in ("trumpet_2", "trumpet_4")], d, pans_avant(*dep))
    prop = par_id(r)
    assert {k: v["apres"] for k, v in prop.items()} == {"trumpet_2": -14.2, "trumpet_4": 0.0}
    # centre du pupitre conservé : milieu de l'empreinte complète (trompette 2 … trompette 4)
    assert (prop["trumpet_2"]["apres"] + prop["trumpet_4"]["apres"]) / 2 == pytest.approx(
        (pl["trumpet_2"] + pl["trumpet_4"]) / 2, abs=0.1)


def test_pupitre_un_seul_restant_garde_sa_case():
    d = layouts.choisir("big_band", "standard")
    pl = layouts.pans_disposition(d)
    ids = ["trumpet_1", "trumpet_2", "trumpet_3", "trumpet_4"]
    dep = [piste(i, i, pan=pl[i]) for i in ids]
    r = redistribuer(dep[:1], d, pans_avant(*dep))
    assert r["propositions"] == []


def test_suppression_d_un_bord_de_pupitre_recentre():
    """Sax ténor 1 (bord) retiré : pas de trou, mais la rangée se recentre."""
    d = layouts.choisir("big_band", "standard")
    pl = layouts.pans_disposition(d)
    ids = ["sax_tenor_1", "sax_alto_2", "sax_alto_1", "sax_tenor_2", "sax_baritone"]
    dep = [piste(i, i, pan=pl[i]) for i in ids]
    prop = par_id(redistribuer(dep[1:], d, pans_avant(*dep)))
    assert {k: v["apres"] for k, v in prop.items()} == {
        "sax_alto_2": -21.3, "sax_alto_1": -7.1, "sax_tenor_2": 7.1, "sax_baritone": 21.3}


def test_suppression_bord_hors_pupitre_ne_deplace_rien():
    """Cordes : retirer la harpe (bord) ne déplace pas les violons vers sa place."""
    d = layouts.choisir("symphonic_orchestra", "standard_us")
    pl = layouts.pans_disposition(d)
    ids = ["harp", "violin_1", "violin_2", "viola", "cello", "double_bass"]
    dep = [piste(i, i, pan=pl[i]) for i in ids]
    r = redistribuer(dep[1:], d, pans_avant(*dep))
    assert r["propositions"] == []


def test_suppression_rangee_de_cinq_reequilibre():
    """Sax : l'alto 1 (centre) retiré → quatre restants resserrés, centrés."""
    d = layouts.choisir("big_band", "standard")
    pl = layouts.pans_disposition(d)
    ids = ["sax_tenor_1", "sax_alto_2", "sax_alto_1", "sax_tenor_2", "sax_baritone"]
    dep = [piste(i, i, pan=pl[i]) for i in ids]
    prop = par_id(redistribuer([t for t in dep if t["id"] != "sax_alto_1"], d, pans_avant(*dep)))
    assert {k: v["apres"] for k, v in prop.items()} == {
        "sax_tenor_1": -21.3, "sax_alto_2": -7.1, "sax_tenor_2": 7.1, "sax_baritone": 21.3}


def test_suppression_orchestre_reste_dans_les_bornes_de_la_section():
    """Section hétérogène : les extrémités ne bougent pas, l'intérieur reste entre elles."""
    d = layouts.choisir("symphonic_orchestra", "standard_us")
    pl = layouts.pans_disposition(d)
    dep = [piste("h", "horn", pan=pl["horn"]), piste("tr", "trumpet", pan=pl["trumpet"]),
           piste("tb", "trombone", pan=pl["trombone"]), piste("tu", "tuba", pan=pl["tuba"])]
    r = redistribuer([t for t in dep if t["id"] != "tr"], d, pans_avant(*dep))
    prop = par_id(r)
    assert set(prop) <= {"tb"}
    if prop:
        assert pl["horn"] < prop["tb"]["apres"] < pl["tuba"]


def test_pans_effectif_section_complete_sur_les_cases():
    d = layouts.choisir("big_band", "standard")
    pl = layouts.pans_disposition(d)
    pistes = [piste(i["id"], i["id"]) for i in d["instruments"]]
    assert pans_effectif(pistes, d) == {k: round(v, 1) for k, v in pl.items()}


def test_pans_effectif_verrou_fige_et_voisins_s_adaptent():
    d = layouts.choisir("big_band", "standard")
    pistes = [piste("trumpet_2", "trumpet_2"), piste("trumpet_3", "trumpet_3", pan=-14, verrou=True),
              piste("trumpet_4", "trumpet_4")]
    pans = pans_effectif(pistes, d)
    assert pans["trumpet_3"] == -14.0
    assert pans["trumpet_2"] < -14.0 < pans["trumpet_4"]


def test_ajout_pousse_plusieurs_voisins_pas_un_seul():
    """Ajout d'un alto entre deux cordes tassées : la poussée est partagée, écarts respectés."""
    d = layouts.choisir("symphonic_orchestra", "standard_us")
    dep = [piste("v1", "violin_1", pan=-40), piste("v2", "violin_2", pan=0),
           piste("c", "cello", pan=20), piste("cb", "double_bass", pan=45)]
    r = redistribuer(dep + [piste("va", "viola", nom="Altos")], d, pans_avant(*dep))
    prop = par_id(r)
    assert not r["conflits"]
    assert {"v2", "c", "cb"} <= set(prop), "les voisins absorbent ensemble la poussée"
    assert "v1" not in prop                              # trop loin pour être concerné
    pos = {p["id"]: p["pan"] for p in dep}
    pos.update({k: v["apres"] for k, v in prop.items()})
    assert pos["v2"] < pos["va"] < pos["c"] < pos["cb"]
    assert all(v["delta"] is None or abs(v["delta"]) >= 1 for v in prop.values())


def test_ajout_dans_un_groupe_qui_n_en_contient_qu_un():
    """Section rythmique réduite à un piano ; le retour de la batterie garde sa case.

    Le piano (pan non renseigné) reçoit la proposition de sa case 3D, sans mouvement.
    """
    dep = [piste("t10", "piano")]
    r = redistribuer(dep + [piste("t15", "drums", nom="Batterie")],
                     layouts.choisir("big_band"), pans_avant(*dep))
    prop = par_id(r)
    assert prop["t15"]["apres"] == pans_layout("drums")
    # les cases du layout respectent l'écart minimal : le piano reste sur sa case
    assert prop["t10"]["apres"] == pans_layout("piano")
    assert "décalé" not in prop["t10"]["raison"]


def test_suppression_du_dernier_instrument_du_groupe():
    """La section rythmique réduite à une batterie qui s'en va : rien à redistribuer."""
    dep = [piste("t15", "drums", nom="Batterie")]
    r = redistribuer([], layouts.choisir("big_band"), pans_avant(*dep))
    assert r["propositions"] == [] and not r["modifie"]
    assert any("Batterie" in n or "t15" in n for n in r["notes"])


def test_verrous_intangibles_et_conflit_explicite():
    """Ajout coincé entre deux verrous trop proches : conflit chiffré, verrous jamais touchés."""
    autres = [piste("t5", "sax_tenor_2", pan=pans_layout("sax_tenor_2")),
              piste("t6", "sax_baritone", pan=pans_layout("sax_baritone"))]
    dep = [piste("t1", "sax_alto_1", pan=-30, verrou=True),
           piste("t2", "sax_alto_2", pan=-24, verrou=True),
           piste("t9", "sax_tenor_1", nom="Ténor")] + autres  # section complète ; sa case (-28,4) tombe entre les deux
    r = redistribuer(dep, layouts.choisir("big_band"), pans_avant(dep[0], dep[1], *autres))
    prop = par_id(r)
    for pid in ("t1", "t2"):
        assert pid not in prop                       # jamais proposé
    assert r["conflits"], "le conflit verrou doit être signalé"
    texte = " ".join(c["message"] for c in r["conflits"])
    assert "verrouillées" in texte and "pans disponibles" in texte
    assert texte.count("(") == texte.count(")")
    assert -30 < prop["t9"]["apres"] < -24           # reste entre les verrous (écarts réduits)


def test_verrous_adjacents_trop_proches_conflit_sans_libre():
    """Deux verrous adjacents trop proches, aucun libre entre eux : conflit quand
    la section est traitée (l'ajout est ailleurs) — ils ne bougent jamais."""
    dep = [piste("t1", "sax_alto_1", pan=-21.5, verrou=True),
           piste("t2", "sax_alto_2", pan=-20, verrou=True),
           piste("t3", "sax_tenor_1", pan=-31.6),
           piste("t6", "sax_baritone", pan=pans_layout("sax_baritone")),
           piste("t5", "sax_tenor_2", nom="Sax ténor 2")]   # ajout à droite (+14,2) : section complète
    r = redistribuer(dep, layouts.choisir("big_band"), pans_avant(dep[0], dep[1], dep[2], dep[3]))
    for c in r["conflits"]:
        assert set(c["piste_ids"]) == {"t1", "t2"}
        assert "verrouillées" in c["message"] and "déverrouillez" in c["message"]
        assert c["message"].count("(") == c["message"].count(")")
    prop = par_id(r)
    assert "t1" not in prop and "t2" not in prop       # intangibles
    assert "t3" not in prop                            # libre ailleurs : intact
    assert prop["t5"]["apres"] == pans_layout("sax_tenor_2")
    # sans la section touchée, pas de bruit : l'état courant ne crie pas tout seul
    r2 = redistribuer(dep, layouts.choisir("big_band"), pans_avant(*dep))
    assert r2["conflits"] == [] and r2["propositions"] == []


def test_familles_differentes_invisible_les_unes_aux_autres():
    """Saxophones modifiés : la rythmique (piano, batterie) reste hors des propositions."""
    dep = [piste("t1", "sax_alto_1"), piste("t10", "piano"), piste("t15", "drums")]
    r = redistribuer(dep + [piste("t2", "sax_alto_2", nom="Sax alto 2")],
                     layouts.choisir("big_band"), pans_avant(*dep))
    prop = par_id(r)
    assert "t10" not in prop and "t15" not in prop


def test_recalcul_repete_sans_changement_est_stable():
    """Même effectif, mêmes pans avant → même réponse à l'octet près."""
    dep = [piste("t1", "sax_alto_1", pan=-40), piste("t5", "sax_baritone")]
    entree = dep + [piste("t2", "sax_alto_2", nom="Sax alto 2")]
    avant = pans_avant(*dep)
    r1 = redistribuer(entree, layouts.choisir("big_band"), avant)
    r2 = redistribuer(entree, layouts.choisir("big_band"), avant)
    assert r1 == r2


def test_aucune_redistribution_necessaire():
    """Effectif identique à la référence : zéro proposition, zéro conflit."""
    dep = [piste("t1", "sax_alto_1", pan="L28.4"), piste("t5", "sax_baritone", pan="R28.4")]
    r = redistribuer(dep, layouts.choisir("big_band"), pans_avant(*dep))
    assert r["propositions"] == [] and r["conflits"] == [] and not r["modifie"]


# ------------------------------------------------------ propriétés globales

def _scenarios():
    import random
    data = layouts.load_layouts()
    for tid, t in data["ensemble_types"].items():
        for vid in t["variants"]:
            d = layouts.choisir(tid, vid)
            pans = layouts.pans_disposition(d)
            ids = [i["id"] for i in d["instruments"]]
            for seed in range(15):
                rnd = random.Random(f"{tid}{vid}{seed}")
                pres = [i for i in ids if rnd.random() < 0.8] or ids[:1]
                avant = {i: max(-64, min(64, round(pans[i] + rnd.uniform(-8, 8), 1))) for i in pres}
                verrous = {i: rnd.random() < 0.2 for i in pres}
                retire = [i for i in pres if rnd.random() < 0.2]
                ajoute = [i for i in ids if i not in pres and rnd.random() < 0.4]
                yield d, pres, avant, verrous, retire, ajoute


def test_proprietes_sur_toutes_les_dispositions():
    """Verrous intacts, bornes ±64, seuil minimal, déterminisme, écarts respectés hors conflit."""
    for d, pres, avant, verrous, retire, ajoute in _scenarios():
        ins = {i["id"]: i for i in d["instruments"]}
        scale = 64 / max(abs(i["x"]) for i in d["instruments"])
        cur = [i for i in pres if i not in retire] + ajoute
        pistes = [{"id": i, "nom": i, "instrument": i, "pan": avant.get(i),
                   "verrou": verrous.get(i, False)} for i in cur]
        snap = {i: {"pan": avant[i], "instrument": i, "nom": i} for i in pres}
        r = redistribuer(pistes, d, snap)
        assert r == redistribuer(pistes, d, snap)
        prop = par_id(r)
        pos = {p["id"]: p["pan"] for p in pistes}
        for pid, v in prop.items():
            assert -64 <= v["apres"] <= 64
            assert v["delta"] is None or abs(v["delta"]) >= 1
            assert not (verrous.get(pid) and avant.get(pid) is not None)
            pos[pid] = v["apres"]
        if r["conflits"]:
            continue
        touches = {ins[i]["section"] for i in ajoute + retire if i in ins}
        for sec in touches:
            ordre = sorted((i for i in cur if ins[i]["section"] == sec and pos[i] is not None),
                           key=lambda i: pos[i])
            for a, b in zip(ordre, ordre[1:]):
                if a not in prop and b not in prop:
                    continue   # paire inchangée : l'état d'origine n'est pas jugé
                req = _ecart_requis({"demi_spread": ins[a]["spread_m"] / 2, "x": ins[a]["x"]},
                                    {"demi_spread": ins[b]["spread_m"] / 2, "x": ins[b]["x"]}, scale)
                assert pos[b] - pos[a] >= req - 1.05, (d["type"], a, b)


def test_application_puis_recalcul_est_stable():
    """Après application des propositions, relancer avec le nouvel état ne propose plus rien."""
    for d, pres, avant, verrous, retire, ajoute in _scenarios():
        cur = [i for i in pres if i not in retire] + ajoute
        pistes = [{"id": i, "nom": i, "instrument": i, "pan": avant.get(i),
                   "verrou": verrous.get(i, False)} for i in cur]
        r = redistribuer(pistes, d, {i: {"pan": avant[i], "instrument": i, "nom": i} for i in pres})
        prop = par_id(r)
        for p in pistes:
            if p["id"] in prop:
                p["pan"] = prop[p["id"]]["apres"]
        nouvel_etat = {p["id"]: {"pan": p["pan"], "instrument": p["instrument"], "nom": p["nom"]}
                       for p in pistes}
        assert redistribuer(pistes, d, nouvel_etat)["propositions"] == []


from suite.stagecal.redistribution import _ecart_requis  # noqa: E402  (utilisé par les propriétés)


# ----------------------------------------------------------------- API

@pytest.fixture
def client(tmp_path, monkeypatch):
    from .conftest import client as fabriquer
    return fabriquer(tmp_path, monkeypatch)


def test_route_redistribuer(client):
    """La route revalide la disposition, liste les propositions, ne touche pas au projet."""
    client.put("/api/stagecal/projet", json={"projet": {"nom": "redistrib", "pistes": [
        {"id": "t1", "nom": "Alto 1", "instrument": "sax_alto_1", "pan": "L28.4"},
        {"id": "t9", "nom": "Ténor", "instrument": "sax_tenor_1"}]}})
    # t9 n'est pas dans pans_avant : c'est lui l'ajout ; t1 existait déjà
    pans = {"t1": {"pan": "L28.4", "instrument": "sax_alto_1", "nom": "Alto 1"}}
    r = client.post("/api/stagecal/redistribuer", json={
        "disposition": {"type": "big_band", "variante": "standard"},
        "pans_avant": pans})
    assert r.status_code == 200
    body = r.json()
    assert body["modifie"] is True   # le nouveau ténor reçoit sa case
    assert any(p["piste_id"] == "t9" for p in body["propositions"])
    # le projet déclaré n'a pas bougé
    projet = client.get("/api/stagecal/projet").json()["projet"]
    assert projet["pistes"][0]["pan"] == -28.4


def test_route_redistribuer_deplace_ni_le_projet_ni_sans_disposition(client):
    client.put("/api/stagecal/projet", json={"projet": {"nom": "x", "pistes": [
        {"id": "a", "nom": "A", "instrument": "piano"}]}})
    assert client.post("/api/stagecal/redistribuer", json={}).status_code == 422
    assert client.post("/api/stagecal/redistribuer", json={
        "disposition": {"type": "inconnu"}}).status_code == 422


def test_analyse_pan_propose_suit_l_effectif(client):
    """Le « pan proposé » du rapport est celui de l'effectif présent (trou refermé)."""
    pistes = [{"id": i, "nom": i, "instrument": i, "famille": "trumpets"}
              for i in ("trumpet_2", "trumpet_3", "trumpet_4")]
    client.put("/api/stagecal/projet", json={"projet": {"nom": "x", "pistes": pistes}})
    rap = client.post("/api/stagecal/analyse", json={"disposition": {"type": "big_band", "variante": "standard"}}).json()
    par = {e["id"]: e["pan_propose"] for e in rap["resultats"]}
    assert (par["trumpet_2"], par["trumpet_3"], par["trumpet_4"]) == (-21.3, -7.1, 7.1)


def test_route_redistribuer_sans_projet(client):
    r = client.post("/api/stagecal/redistribuer", json={"disposition": {"type": "big_band"}})
    assert r.status_code == 409
    assert "aucun projet" in r.json()["detail"]
