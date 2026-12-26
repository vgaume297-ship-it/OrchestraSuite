"""Panning d'un effectif : rééquilibrage heuristique par section de la disposition.

Principe : le groupe de placement est la **section** de la disposition (strings,
woodwinds, brass…) ; le repère vit en x (mètres) dans les fichiers de disposition
et est converti en pans avec la même règle que le rapport (``64·x/x_max``, le
chef au centre). L'échelle reste celle de la **variante entière** : retirer
l'instrument le plus excentré ne rétrécit ni ne déplace le reste de la scène.

**Cibles de l'effectif (sans état).** Pour chaque section, les cibles ne dépendent
que des instruments présents, jamais de l'historique :

1. section complète : chaque instrument est sur sa case 3D ;
2. section incomplète : on **referme les trous**. Entre deux présents voisins,
   l'écart natif est divisé par (k + 1) quand k instruments de la disposition
   manquent entre eux (leur place disparaît). Puis :
   - **pupitre** (rangée de voix numérotées : trompettes, trombones, saxophones) : on
     garde l'espacement naturel et la rangée reste **centrée** sur le milieu de
     l'empreinte complète — moins de joueurs, rangée plus serrée, même centre.
     Quatre trompettes à −2,4 / −1,2 / 0 / +1,2 m : la 1 retirée → −1,8 / −0,6 / +0,6 m ;
     les 1 et 3 retirées → −1,2 / 0 m ;
   - **autre section** (instruments distincts : cordes, bois…) : la rangée est étirée
     pour reprendre l'empreinte des présents (extrémités fixes) ; chacun garde son
     côté de la scène.
   Un instrument seul reste sur sa case.

`pans_effectif` renvoie ces cibles pour toutes les sections : c'est le « panning
proposé » du rapport. `redistribuer` compare ces cibles aux pans déclarés des seules
sections modifiées (ajout / suppression) et propose les écarts.

**Contraintes (résolution globale).** Les cibles sont ensuite ajustées par une
régression isotone sous contraintes (pool-adjacent-violators) :

    minimiser  Σ wᵢ · (pᵢ − cibleᵢ)²
    sous       pⱼ₊₁ − pⱼ ≥ écart(j, j+1)        (ordre gauche → droite conservé)
               −64 ≤ pᵢ ≤ +64                     (bords de la scène)
               pᵢ = pan déclaré                   (pistes verrouillées : intangibles)

- **écart minimal** entre deux voisins : recouvrement physique (demi-spreads + marge)
  plafonné à FACTEUR_NATIF × leur écart natif dans la disposition — une disposition
  de référence est donc toujours réalisable ;
- exact, déterministe, sans dépendance ; une poussée se **répartit** sur plusieurs
  voisins ;
- ne déplace JAMAIS une position verrouillée : si l'espace entre deux ancres
  (verrous ou bords) est insuffisant, les écarts sont réduits proportionnellement et
  un conflit chiffré est signalé ;
- aucun déplacement plus petit que SEUIL_PAN n'est proposé ; appliquer les
  propositions puis relancer ne propose plus rien (idempotence).

Elle ne modifie jamais les données du projet : elle renvoie des propositions
(avant → après, écart, raison), à valider côté UI.
"""

from __future__ import annotations

import re

from . import layouts

# espace libre minimal entre centres de voisins (mètres) : pas de recouvrement
MARGE_M = 0.05
# plus petit que ce seuil (pans) : pas de proposition (règle « changements minimaux »)
SEUIL_PAN = 1.0
# l'écart exigé entre deux voisins ne dépasse jamais cette part de leur écart natif
FACTEUR_NATIF = 0.75
# bords de la scène (unité Logic)
PAN_MAX = 64.0
# poids d'un instrument ajouté (ou sans pan) : il tient sa case, les voisins s'écartent
POIDS_AJOUT = 3.0
_EPS = 1e-9
# part d'ids numérotés (trumpet_1…) à partir de laquelle une section est un pupitre
SEUIL_PUPITRE = 0.6


def _demi_largeur(disposition):
    xs = [abs(float(i["x"])) for i in disposition["instruments"]]
    return max(xs) if xs else 1.0


def _pan_arondi(valeur):
    if valeur is None:
        return None
    try:
        return round(float(valeur), 1)
    except (TypeError, ValueError):
        return None


def _ancien(valeur):
    """Un élément de pans_avant : dict {pan, instrument, nom} ou nombre brut."""
    if isinstance(valeur, dict):
        return (_pan_arondi(valeur.get("pan")), valeur.get("instrument"),
                valeur.get("nom"))
    return _pan_arondi(valeur), None, None


def redistribuer(pistes, disposition, pans_avant=None):
    """Propose les nouvelles positions de pans d'un effectif ayant changé.

    pistes : pistes du projet (instrument = id du layout ; pan déclaré ou None ;
    verrou booléen). disposition : résultat de layouts.choisir. pans_avant :
    {id de piste : {pan, instrument, nom} ou pan brut} tel qu'avant la
    modification — les id absents du dict sont les ajouts, les id du dict
    absents des pistes sont les suppressions.
    Renvoie : {"propositions": […], "conflits": […], "notes": [...],
    "modifie": bool} ; propositions ne contient jamais une piste verrouillée dont
    le pan est déclaré.
    """
    instruments_layout = {i["id"]: i for i in disposition["instruments"]}
    demi = _demi_largeur(disposition) or 1.0
    pans_layout = layouts.pans_disposition(disposition)
    pans_avant = dict(pans_avant or {})
    scale = PAN_MAX / demi  # pans par mètre de la variante

    actuels = {p["id"]: p for p in pistes}
    notes = []
    supprimes = {}
    for pid, valeur in pans_avant.items():
        if pid not in actuels:
            pan_av, ins_av, nom_av = _ancien(valeur)
            supprimes[pid] = {"pan": pan_av, "instrument": ins_av, "nom": nom_av or pid}
    if supprimes:
        noms = ", ".join(m["nom"] for m in supprimes.values())
        notes.append(f"suppression : {noms} — la section referme la place libérée, "
                     "sans déplacer les positions verrouillées")

    # sections à traiter (ordre du layout pour le déterminisme) : celles qui
    # accueillent un instrument ajouté ou ont perdu un membre.
    etat_sections = {}
    for ins in disposition["instruments"]:
        etat = etat_sections.setdefault(ins["section"],
                                        {"ajout": False, "suppr": False, "retires": []})
        if any(p.get("instrument") == ins["id"] and p["id"] not in pans_avant
               for p in pistes):
            etat["ajout"] = True
    for info in supprimes.values():
        ins = instruments_layout.get(info["instrument"])
        if ins is not None:
            etat = etat_sections.setdefault(ins["section"],
                                            {"ajout": False, "suppr": False, "retires": []})
            etat["suppr"] = True
            etat["retires"].append(info["nom"])

    propositions, conflits = [], []
    for section, etat in etat_sections.items():
        if etat["ajout"] or etat["suppr"]:
            _traiter_section(section, pistes, disposition, instruments_layout,
                             pans_layout, pans_avant, scale,
                             retour=etat["suppr"], retires=etat["retires"],
                             propositions=propositions, conflits=conflits,
                             notes=notes)

    return {
        "propositions": propositions,
        "conflits": conflits,
        "notes": notes,
        "modifie": bool(propositions),
    }


# ------------------------------------------------------------ cœur du calcul

def _ecart_requis(a, b, scale):
    """Écart minimal de pans entre voisins a et b (a à gauche de b).

    Recouvrement physique (demi-spreads + marge), plafonné à une part de l'écart
    natif de leurs cases 3D : la disposition de référence reste toujours réalisable.
    """
    physique = (a["demi_spread"] + b["demi_spread"] + MARGE_M) * scale
    natif = abs(b["x"] - a["x"]) * scale
    return max(0.0, min(physique, FACTEUR_NATIF * natif))


def _isotone(valeurs, poids):
    """Régression isotone (non décroissante) pondérée — pool adjacent violators."""
    blocs = []  # [somme(w·y), somme(w), effectif]
    for y, w in zip(valeurs, poids):
        blocs.append([w * y, w, 1])
        while len(blocs) > 1 and blocs[-2][0] * blocs[-1][1] > blocs[-1][0] * blocs[-2][1] + _EPS:
            s, w2, n = blocs.pop()
            blocs[-1][0] += s
            blocs[-1][1] += w2
            blocs[-1][2] += n
    resultat = []
    for s, w, n in blocs:
        resultat.extend([s / w] * n)
    return resultat


def _resoudre(membres, scale):
    """Positions optimales des membres (triés) ; renvoie la liste des conflits.

    Met à jour m["pos"]. Les membres figés (verrou + pan déclaré) servent d'ancres :
    entre deux ancres (ou un bord), on résout une régression isotone dans l'espace
    décalé q = p − S (S = écarts cumulés), bornée par les ancres.
    """
    n = len(membres)
    cumul = [0.0] * n
    for k in range(1, n):
        cumul[k] = cumul[k - 1] + _ecart_requis(membres[k - 1], membres[k], scale)

    conflits = []
    figes = [k for k, m in enumerate(membres) if m["fige"]]
    # deux ancres verrouillées ADJACENTES trop proches : aucun libre entre elles,
    # la boucle ci-dessous ne les voit jamais — dénoncé ici, rien n'est déplacé.
    for k in range(n - 1):
        if not (membres[k]["fige"] and membres[k + 1]["fige"]):
            continue
        besoin = cumul[k + 1] - cumul[k]
        dispo = membres[k + 1]["pos"] - membres[k]["pos"]
        if besoin > dispo + _EPS:
            conflits.append(_conflit_verrous_adjacents(
                membres, k, besoin, dispo))
    bornes = [None] + figes + [None]
    for gauche, droite in zip(bornes, bornes[1:]):
        debut = 0 if gauche is None else gauche + 1
        fin = n - 1 if droite is None else droite - 1
        if debut > fin:
            continue
        libres = list(range(debut, fin + 1))
        # ancres (positions et cumuls) ; bord de scène = ancre virtuelle sans écart
        pos_g = -PAN_MAX if gauche is None else membres[gauche]["pos"]
        cum_g = cumul[debut] if gauche is None else cumul[gauche]
        pos_d = PAN_MAX if droite is None else membres[droite]["pos"]
        cum_d = cumul[fin] if droite is None else cumul[droite]
        besoin, dispo = cum_d - cum_g, pos_d - pos_g
        if besoin > dispo + _EPS:
            # espace insuffisant : écarts réduits proportionnellement, ancres intactes
            ratio = max(dispo, 0.0) / besoin if besoin > 0 else 0.0
            for k in libres:
                membres[k]["pos"] = pos_g + (cumul[k] - cum_g) * ratio
            conflits.append(_conflit_texte(membres, gauche, droite, libres, besoin, dispo))
            continue
        z = _isotone([membres[k]["cible"] - cumul[k] for k in libres],
                     [membres[k]["poids"] for k in libres])
        bas, haut = pos_g - cum_g, pos_d - cum_d     # bornes en espace q
        for k, valeur in zip(libres, z):
            membres[k]["pos"] = min(max(valeur, bas), haut) + cumul[k]
    return conflits


def _conflit_verrous_adjacents(membres, k, besoin, dispo):
    """Deux verrous adjacents ne laissent pas l'écart requis : conflit chiffré,
    aucune proposition (les deux positions sont intangibles)."""
    a, b = membres[k], membres[k + 1]
    return {"piste_ids": [a["piste_id"], b["piste_id"]],
            "message": (f"positions verrouillées trop proches : « {a['nom']} » "
                        f"({a['pos']:+.1f} pans) et « {b['nom']} » ({b['pos']:+.1f} pans) "
                        f"ne laissent que {dispo:.1f} pans pour {besoin:.1f} requis — "
                        "déverrouillez l'une des deux ou réglez une position à la main")}


def _conflit_texte(membres, gauche, droite, libres, besoin, dispo):
    """Conflit chiffré : ancres verrouillées (ou bord) trop proches pour les écarts requis."""
    verrous = [membres[k]["nom"] for k in (gauche, droite) if k is not None]
    cote_g = membres[gauche]["nom"] if gauche is not None else "le bord gauche (L64)"
    cote_d = membres[droite]["nom"] if droite is not None else "le bord droit (R64)"
    if verrous:
        obstacle = (f"une position verrouillée ({verrous[0]})" if len(verrous) == 1
                    else f"des positions verrouillées ({', '.join(verrous)})")
    else:
        obstacle = "les bords de la scène"
    noms = ", ".join(membres[k]["nom"] for k in libres)
    texte = (f"redistribution contrainte par {obstacle} : {dispo:.1f} pans disponibles entre "
             f"{cote_g} et {cote_d} pour {besoin:.1f} requis ({noms}) ; écarts réduits "
             "proportionnellement, rien de verrouillé n'est déplacé — alternative : "
             "déverrouiller une piste ou régler à la main")
    ids = [membres[k]["piste_id"] for k in (gauche, *libres, droite) if k is not None]
    return {"piste_ids": ids, "message": texte}


_SUFFIXE_PUPITRE = re.compile(r"_\d+$")


def _est_pupitre(layout_section):
    """Section en rangée de voix (trumpet_1…4, trombone_1…, sax_alto_1…) : majorité d'ids numérotés."""
    ids = [i["id"] for i in layout_section]
    return bool(ids) and sum(1 for i in ids if _SUFFIXE_PUPITRE.search(i)) >= SEUIL_PUPITRE * len(ids)


def _cibles_section(presents, layout_section, pans_layout):
    """Cibles (pans) des instruments présents d'une section incomplète.

    presents : membres (clés x, pan_layout, instrument) ; layout_section : instruments
    de la disposition dans cette section. Renvoie {id d'instrument : pan}.

    Les trous sont refermés : l'écart natif entre deux présents voisins est divisé par
    (k + 1) quand k instruments manquent entre eux.
    - **pupitre** (rangée de voix) : l'espacement naturel est conservé et la rangée reste
      **centrée** sur le milieu de l'empreinte complète de la section — moins de joueurs,
      rangée plus serrée, même centre ;
    - **autre section** (instruments distincts, ex. cordes, bois) : la rangée est étirée
      pour reprendre l'empreinte des présents (extrémités fixes), les instruments
      gardent leur côté de la scène.
    Section complète ou instrument seul : cases 3D.
    """
    par_x = sorted({(float(m["x"]), m["instrument"]): m["pan_layout"] for m in presents}.items())
    cases = {ins: pan for (_x, ins), pan in par_x}
    if len(par_x) <= 1:
        return cases
    presents_ids = set(cases)
    absents_x = [float(i["x"]) for i in layout_section if i["id"] not in presents_ids]
    xs = [x for (x, _ins), _p in par_x]
    pans = [p for _k, p in par_x]
    ecarts, manquants = [], 0
    for (xa, xb), (pa, pb) in zip(zip(xs, xs[1:]), zip(pans, pans[1:])):
        k = sum(1 for x in absents_x if xa < x < xb)
        manquants += k
        ecarts.append((pb - pa) / (k + 1))
    if manquants == 0 and not (absents_x and _est_pupitre(layout_section)):
        return cases                                          # section complète
    positions = [0.0]
    for e in ecarts:
        positions.append(positions[-1] + e)
    if _est_pupitre(layout_section):
        tous = [pans_layout[i["id"]] for i in layout_section]
        decalage = (min(tous) + max(tous)) / 2 - (positions[0] + positions[-1]) / 2
        return {ins: round(pos + decalage, 4)
                for ((_x, ins), _p), pos in zip(par_x, positions)}
    total = positions[-1]
    if total <= _EPS:
        return cases
    bas, haut = pans[0], pans[-1]
    return {ins: round(bas + (haut - bas) * pos / total, 4)
            for ((_x, ins), _p), pos in zip(par_x, positions)}


def _membres_section(section, pistes, instruments_layout, pans_layout, pans_avant, layout_section):
    """Membres présents d'une section, triés, avec cible (rééquilibrée ou figée par verrou)."""
    membres = []
    for p in pistes:
        ins = instruments_layout.get(p.get("instrument"))
        if ins is None or ins["section"] != section:
            continue
        pan_declare = _pan_arondi(p.get("pan"))
        lock = p.get("verrou") is True
        membres.append({
            "piste_id": p["id"],
            "nom": (p.get("nom") or p["id"]),
            "instrument": p["instrument"],
            "label": ins["label"],
            "x": float(ins["x"]),
            "demi_spread": float(ins["spread_m"]) / 2.0,
            "pan_layout": pans_layout[p["instrument"]],
            "avant": pan_declare,
            "lock": lock,
            "fige": lock and pan_declare is not None,
            "nouveau": p["id"] not in pans_avant,
            "cible": None, "pos": None,
            "poids": 1.0,
        })
    if not membres:
        return membres
    cibles = _cibles_section(membres, layout_section, pans_layout)
    for m in membres:
        m["cible"] = m["avant"] if m["fige"] else cibles[m["instrument"]]
        m["pos"] = m["cible"]
        if m["nouveau"] or m["avant"] is None:
            m["poids"] = POIDS_AJOUT
    membres.sort(key=lambda m: (m["cible"], m["x"], m["piste_id"]))
    return membres


def _contexte(disposition):
    instruments_layout = {i["id"]: i for i in disposition["instruments"]}
    demi = _demi_largeur(disposition) or 1.0
    return instruments_layout, layouts.pans_disposition(disposition), PAN_MAX / demi


def pans_effectif(pistes, disposition):
    """Panning proposé de l'effectif : {id d'instrument : pan}, toutes sections.

    Sans état : ne dépend que des instruments présents (et des verrous, fixes).
    Section complète → cases 3D ; incomplète → trous refermés (voir l'en-tête).
    """
    instruments_layout, pans_layout, scale = _contexte(disposition)
    resultat = {}
    for section in dict.fromkeys(i["section"] for i in disposition["instruments"]):
        layout_section = [i for i in disposition["instruments"] if i["section"] == section]
        membres = _membres_section(section, pistes, instruments_layout, pans_layout, {}, layout_section)
        if not membres:
            continue
        _resoudre(membres, scale)
        for m in membres:
            resultat.setdefault(m["instrument"], round(m["pos"], 1))
    return resultat


def _traiter_section(section, pistes, disposition, instruments_layout,
                     pans_layout, pans_avant, scale, retour, retires,
                     propositions, conflits, notes):
    """Propositions d'une section modifiée : cibles rééquilibrées vs pans déclarés."""
    layout_section = [i for i in disposition["instruments"] if i["section"] == section]
    membres = _membres_section(section, pistes, instruments_layout, pans_layout,
                               pans_avant, layout_section)
    if not membres:
        return
    ajouts = [m for m in membres if m["nouveau"]]
    debut = len(propositions)

    conflits.extend(_resoudre(membres, scale))

    qui = ", ".join(f"« {m['label']} »" for m in ajouts)
    retire = ", ".join(f"« {n} »" for n in retires)
    for m in membres:
        apres = round(m["pos"], 1)
        if m["fige"]:
            continue   # position verrouillée : conservée telle quelle, jamais proposée
        ecart_case = apres - m["pan_layout"]
        if m["avant"] is None or m["nouveau"]:
            raisons = []
            if m["nouveau"]:
                raisons.append(f"ajout : « {m['label']} » placé dans la section ({m['x']:+.1f} m)")
            else:
                raisons.append(f"pan non renseigné : position proposée pour « {m['label']} »")
            if abs(ecart_case) >= 0.05:
                raisons.append(f"{ecart_case:+.1f} pan(s) par rapport à sa case 3D : "
                               "section rééquilibrée selon les instruments présents")
            propositions.append({
                "piste_id": m["piste_id"], "nom": m["nom"],
                "instrument": m["instrument"], "section": section,
                "avant": None, "apres": apres, "delta": None,
                "verrou": m["lock"], "raison": " ; ".join(raisons),
            })
        elif abs(apres - m["avant"]) >= SEUIL_PAN:
            if retire and abs(ecart_case) >= 0.05:
                raison = f"rééquilibré : la section referme la place de {retire}"
            elif retire:
                raison = f"replacé sur sa case 3D après la suppression de {retire}"
            elif abs(ecart_case) >= 0.05:
                raison = f"rééquilibré pour faire place à {qui}" if ajouts else "rééquilibré"
            else:
                raison = (f"replacé sur sa case 3D (section complète avec {qui})" if ajouts
                          else "replacé sur sa case 3D")
            propositions.append({
                "piste_id": m["piste_id"], "nom": m["nom"],
                "instrument": m["instrument"], "section": section,
                "avant": m["avant"], "apres": apres,
                "delta": round(apres - m["avant"], 1),
                "verrou": m["lock"], "raison": raison,
            })
    if retour and len(propositions) == debut:
        if any(m["lock"] for m in membres):
            notes.append(f"{section} : positions verrouillées conservées ; "
                         "le reste est déjà en place — aucun déplacement proposé")
        else:
            notes.append(f"{section} : le reste est déjà en place — aucun déplacement "
                         "proposé")
