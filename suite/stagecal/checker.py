"""Moteur de vérification : compare les placements déclarés à un profil.

Fonction pure et déterministe : aucune lecture de fichier, aucun appel réseau.
Trois familles de verdicts, toujours distinguées :

  ERREUR_DONNEES       donnée invalide ou insuffisante pour un contrôle fiable ;
                       pas de contrôle de placement (aucune déduction).
  ECART_PROFIL / OK    l'écart mesuré par rapport à la cible du profil : un
                       simple écart, jamais automatiquement une erreur musicale.
  NON_VERIFIABLE       la cible existe mais l'information nécessaire manque
                       (pan non renseigné) — listé à part, pas une alerte.

HORS_PROFIL : la piste n'a aucune cible applicable dans le profil (percussions,
ambiances…) ; seule la validité des données la concerne.

Les contrôles de groupes (INCOHERENCE_GROUPE) sont relatifs : ils fonctionnent
même sans cible absolue, pour des pistes « censées partager un placement ».
"""

from __future__ import annotations

from . import model
from . import defaults
from .model import PAN_UNITE, ErreurDonnees, parse_projet
from .profile import TOLERANCE_DEFAUT, cible_pour, normalize_profil, pistes_du_groupe

OK = "OK"
ECART_PROFIL = "ECART_PROFIL"
ERREUR_DONNEES = "ERREUR_DONNEES"
NON_VERIFIABLE = "NON_VERIFIABLE"
HORS_PROFIL = "HORS_PROFIL"
INCOHERENCE_GROUPE = "INCOHERENCE_GROUPE"
PROFIL_INCOMPLET = "PROFIL_INCOMPLET"
PROFIL_ERREUR = "ERREUR_PROFIL"
PROFIL_OK = "PROFIL_OK"

VERDICTS_PISTES = (OK, ECART_PROFIL, ERREUR_DONNEES, NON_VERIFIABLE, HORS_PROFIL)

LIMITES = [
    "Les banques orchestrales possèdent souvent leur propre image stéréo. Écoutez le résultat après chaque déplacement.",
    "Le calcul utilise les valeurs saisies. Il ne lit ni l’audio ni le projet du séquenceur.",
    "La tolérance concerne uniquement le panoramique. La largeur proposée sert de repère et dépend du son utilisé.",
]


def _r1(x):
    """Arrondi à 0,1 (valeur affichable)."""
    return None if x is None else round(float(x), 1)


def analyze(projet_brut, profil_brut):
    """Rapport complet (dict sérialisable en JSON)."""
    erreurs_profil = []
    profil = None
    try:
        profil = normalize_profil(profil_brut)
    except ErreurDonnees as exc:
        erreurs_profil = str(exc).split("\n")
    toler_defaut = profil["tolerance_defaut"] if profil else TOLERANCE_DEFAUT

    try:
        projet = parse_projet(projet_brut)
    except ErreurDonnees as exc:
        # Données de projet invalides (C1) : une entrée d'erreur par ligne,
        # aucun contrôle de placement, aucune déduction.
        resultats = [{"type": "piste", "id": None, "nom": None, "instrument": None,
                      "famille": None, "banque": None, "pan": None, "pan_source": None,
                      "largeur": None, "cible": None, "tolerance": None, "portee_cible": None,
                      "source_cible": None, "pan_propose": None, "ecart": None,
                      "correction_suggeree": None,
                      "verdict": ERREUR_DONNEES,
                      "messages": [msg]} for msg in str(exc).split("\n")]
        return _rapport(resultats=resultats, groupes=[], profil=profil,
                        erreurs_profil=erreurs_profil, projet_nom=None)

    pistes = projet["pistes"]
    resultats = [_piste_resultat(p, profil, erreurs_profil, toler_defaut) for p in pistes]
    groupes = [] if erreurs_profil else _verifier_groupes(profil, pistes)
    return _rapport(resultats=resultats, groupes=groupes, profil=profil,
                    erreurs_profil=erreurs_profil, projet_nom=projet["nom"])


def _piste_resultat(p, profil, erreurs_profil, toler_defaut):
    """Contrôle d'une piste : ERREUR_DONNEES (C1), OK / ECART, NON_VERIFIABLE ou HORS_PROFIL."""
    entree = {
        "type": "piste",
        "id": p["id"],
        "nom": p["nom"],
        "instrument": p["instrument"],
        "famille": p["famille"],
        "banque": p["banque"],
        "pan": p["pan"],
        "pan_source": p["pan_source"],
        "largeur": p["largeur"],
        "cible": None,
        "tolerance": None,
        "portee_cible": None,
        "source_cible": None,
        "pan_propose": None,
        "ecart": None,
        "correction_suggeree": None,
        "verdict": None,
        "messages": [],
    }

    # profil invalide : aucun contrôle de placement possible
    if erreurs_profil:
        entree["verdict"] = NON_VERIFIABLE
        entree["messages"].append("Corrigez les erreurs du profil avant de vérifier le placement.")
        return entree

    # cible : priorité au profil (nom > instrument > famille), sinon défauts
    cible = None
    source = "profil"
    if profil and profil["cibles"]:
        cible = cible_pour(p, profil)
    if cible is None:
        d = defaults.chercher(p["instrument"], p["famille"])
        if d:
            cible = {**d, "tolerance": toler_defaut}
            source = "defaut"
    if cible is None:
        # C1 : sans pan, instrument ni famille, rien ne permet de rattacher la piste
        if p["pan"] is None and p["instrument"] is None and p["famille"] is None:
            entree["verdict"] = NON_VERIFIABLE
            entree["messages"].append(
                "Précisez l’instrument ou sa famille pour obtenir une position de référence.")
        else:
            entree["verdict"] = HORS_PROFIL
            entree["messages"].append(
                "Aucune cible ne correspond à cette piste. Choisissez son panoramique à l’écoute.")
        return entree

    entree["source_cible"] = source
    entree["cible"] = _r1(cible["position_cible"])
    entree["tolerance"] = _r1(cible["tolerance"])
    entree["portee_cible"] = cible["portee"]
    # le panning proposé est la cible du profil : la sortie principale du rapport
    entree["pan_propose"] = entree["cible"]

    if p["pan"] is None:  # cible applicable mais pan inconnu
        entree["verdict"] = NON_VERIFIABLE
        entree["correction_suggeree"] = entree["cible"]
        entree["messages"].append(
            f"Position proposée {_fmt_pan(entree['cible'])}{_mention_defaut(source)}. "
            "Saisissez le panoramique actuel pour le comparer.")
        return entree

    ecart = round(p["pan"] - cible["position_cible"], 1)
    entree["ecart"] = _r1(ecart)
    tol = cible["tolerance"]
    position = _fmt_pan(entree["cible"]) + _mention_defaut(source)
    seuil = f"{tol:g}".replace(".", ",")
    distance = f"{abs(ecart):g}".replace(".", ",")
    if abs(ecart) <= tol:
        entree["verdict"] = OK
        message = f"La position respecte la tolérance de {seuil} autour de {position}."
    else:
        entree["verdict"] = ECART_PROFIL
        entree["correction_suggeree"] = entree["cible"]
        sens = "droite" if ecart > 0 else "gauche"
        message = (f"Un écart de {distance} vers la {sens} dépasse la tolérance de {seuil}. "
                   f"Comparez à l’écoute avec la position {position}.")
    entree["messages"].append(message)
    return entree


def _fmt_pan(x):
    """Pan affiché comme dans le tableau : C, L40,0, R15 (virgule décimale FR)."""
    if x == 0:
        return "C"
    return ("L" if x < 0 else "R") + f"{abs(x):g}".replace(".", ",")


def _mention_defaut(source):
    """Marque [défaut] quand la position vient du filet de sécurité, pas du profil."""
    return " [défaut]" if source == "defaut" else ""


def _verifier_groupes(profil, pistes):
    """Contrôles de groupes (C5) : pistes censées partager un placement."""
    groupes = []
    for i, groupe in enumerate(profil["groupes"], 1):
        membres = pistes_du_groupe(groupe, pistes)
        entree = {
            "type": "groupe",
            "indice": i,
            "noms": groupe,
            "pistes": [{"id": p["id"], "nom": p["nom"], "pan": p["pan"]} for p in membres],
            "seuil": _r1(profil["ecart_groupe"]),
            "verdict": None,
            "ecart_max": None,
            "couples_hors_seuil": [],
            "messages": [],
        }
        pannes = [p["nom"] for p in membres if p["pan"] is None]
        if not membres:
            entree["verdict"] = NON_VERIFIABLE
            entree["messages"].append(
                "aucune piste du projet ne correspond à ce groupe : vérifier "
                "l'orthographe des noms déclarés dans le profil")
        elif pannes:
            entree["verdict"] = NON_VERIFIABLE
            entree["messages"].append(
                "pan non renseigné pour : " + ", ".join(pannes) +
                " — la cohérence du groupe ne peut pas être mesurée")
        elif len(membres) == 1:
            entree["verdict"] = NON_VERIFIABLE
            entree["messages"].append(
                "une seule piste correspond à ce groupe : cohérence non mesurable")
        else:
            seuil = profil["ecart_groupe"]
            paires = []
            ecarts = []
            for a in range(len(membres)):
                for b in range(a + 1, len(membres)):
                    ecart = abs(membres[a]["pan"] - membres[b]["pan"])
                    ecarts.append(ecart)
                    if ecart > seuil:
                        paires.append({"p1": membres[a]["nom"], "p2": membres[b]["nom"],
                                       "ecart": _r1(ecart)})
            entree["ecart_max"] = _r1(max(ecarts))
            entree["couples_hors_seuil"] = paires
            if paires:
                entree["verdict"] = INCOHERENCE_GROUPE
                detail = "; ".join(f"« {pa['p1']} » ↔ « {pa['p2']} » : {pa['ecart']:+g}"
                                   for pa in paires)
                entree["messages"].append(
                    f"écarts mutuels au-delà du seuil {seuil:g} : {detail} — pistes "
                    "censées partager un placement")
            else:
                entree["verdict"] = OK
                entree["messages"].append(
                    f"écarts mutuels ≤ seuil {seuil:g} : cohérence de groupe respectée")
        groupes.append(entree)
    return groupes


def _rapport(resultats, groupes, profil, erreurs_profil, projet_nom):
    """Assemblage du rapport : couverture du profil, compteurs, limites."""
    compteurs = {v: 0 for v in VERDICTS_PISTES}
    pistes_avec_cible = 0
    hors_profil = 0
    pans_proposes = 0
    for e in resultats:
        compteurs[e["verdict"]] = compteurs.get(e["verdict"], 0) + 1
        if e["type"] == "piste" and e["pan_propose"] is not None:
            pans_proposes += 1
            if e["verdict"] in (OK, ECART_PROFIL, NON_VERIFIABLE):
                pistes_avec_cible += 1
        if e["verdict"] == HORS_PROFIL:
            hors_profil += 1

    profil_verdict = PROFIL_OK
    profil_messages = []
    if erreurs_profil:
        profil_verdict = PROFIL_ERREUR
        profil_messages = ["Profil invalide. " + " · ".join(erreurs_profil)]
    elif resultats and pans_proposes == 0:
        profil_verdict = PROFIL_INCOMPLET
        profil_messages.append("Aucune position disponible. Vérifiez le nom, l’instrument et la famille des pistes.")
    elif profil["cibles"] and pans_proposes and not any(e.get("source_cible") == "profil" for e in resultats):
        profil_messages.append("Les positions proposées proviennent toutes des valeurs par défaut.")


    return {
        "outil": "Orchestral Stage Calibrator — cohérence du placement stéréo",
        "schema_version": model.SCHEMA_VERSION,
        "unite_pan": PAN_UNITE,
        "projet": {"nom": projet_nom},
        "profil": {
            "id": profil["id"] if profil else None,
            "nom": profil["nom"] if profil else None,
            "nb_cibles": len(profil["cibles"]) if profil else 0,
            "tolerance_defaut": _r1(profil["tolerance_defaut"]) if profil else None,
            "nb_groupes": len(profil["groupes"]) if profil else 0,
            "ecart_groupe": _r1(profil["ecart_groupe"]) if profil else None,
            "verdict": profil_verdict,
            "couverture": {
                "pistes": len(resultats),
                "avec_cible": pistes_avec_cible,
                "pans_proposes": pans_proposes,
                "hors_profil": hors_profil,
                "sans_pan": compteurs[NON_VERIFIABLE],
            },
            "messages": profil_messages,
        },
        "resultats": resultats,
        "groupes": groupes,
        "resume": compteurs,
        "limites": LIMITES,
    }
