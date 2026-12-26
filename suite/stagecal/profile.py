"""Profils de scène : cibles, tolérances, groupes de pistes.

Un profil décrit une disposition recherchée, jamais une disposition
« universellement correcte ». Il est toujours modifiable et incomplet par
nature : des pistes peuvent rester sans cible (percussions, ambiances…).

Résolution d'une cible, par priorité : nom précis > instrument > famille.
Première portée qui correspond gagne, indépendamment de l'ordre des cibles
dans le fichier.

Les groupes (« pistes censées partager un placement ») sont déclarés à la
main : un groupe est une liste de noms de pistes. Toutes les pistes dont le
nom correspond à une entrée du groupe y appartiennent.
"""

from __future__ import annotations

from .model import ErreurDonnees, parse_pan

PORTEES = ("nom", "instrument", "famille")
TOLERANCE_DEFAUT = 10.0
ECART_GROUPE_DEFAUT = 15.0


def cle(x):
    """Clé de comparaison de noms : sans espaces de bord, insensible à la casse."""
    return str(x).strip().casefold()


def normalize_profil(profil):
    """Profil validé et normalisé, prêt pour la résolution. Lève ErreurDonnees."""
    if not isinstance(profil, dict):
        raise ErreurDonnees("profil : objet attendu")

    ident = profil.get("id")
    if not (isinstance(ident, str) and ident.strip()):
        raise ErreurDonnees("profil : id manquant")
    ident = ident.strip()

    nom = profil.get("nom")
    if not (isinstance(nom, str) and nom.strip()):
        raise ErreurDonnees("profil : nom manquant")

    description = profil.get("description")
    if description is not None and not isinstance(description, str):
        raise ErreurDonnees("profil : description doit être une chaîne")

    erreurs = []

    def nombre(v, champ, mini=0.0, maxi=128.0):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not (mini <= float(v) <= maxi):
            erreurs.append(f"{champ} invalide : {v!r} (nombre attendu dans [{mini:g} ; {maxi:g}])")
            return None
        return float(v)

    tolerance_defaut = profil.get("tolerance_defaut")
    tolerance_defaut = TOLERANCE_DEFAUT if tolerance_defaut is None else nombre(tolerance_defaut, "tolerance_defaut")
    ecart_groupe = profil.get("ecart_groupe")
    ecart_groupe = ECART_GROUPE_DEFAUT if ecart_groupe is None else nombre(ecart_groupe, "ecart_groupe")

    cibles_brutes = profil.get("cibles", [])
    if not isinstance(cibles_brutes, list):
        erreurs.append("« cibles » doit être une liste")
        cibles_brutes = []

    cibles = []
    for i, c in enumerate(cibles_brutes):
        if not isinstance(c, dict):
            erreurs.append(f"cible {i + 1} : objet attendu")
            continue
        portee = c.get("portee")
        if isinstance(portee, str):  # forme déjà normalisée {portee, valeur}
            choix = [portee] if portee in PORTEES and isinstance(c.get("valeur"), str) and c["valeur"].strip() else []
        elif isinstance(portee, dict):  # forme de déclaration {portee: {nom: "…"}}
            choix = [p for p in PORTEES if isinstance(portee.get(p), str) and portee[p].strip()]
            if len(choix) > 1:
                erreurs.append(f"cible {i + 1} : portée ambiguë ({', '.join(choix)})")
                continue
        else:
            choix = []
        if not choix:
            erreurs.append(f"cible {i + 1} : « portee » doit définir exactement un de nom/instrument/famille")
            continue
        p = choix[0]
        valeur = portee[p].strip() if isinstance(portee, dict) else c["valeur"].strip()
        try:
            position = parse_pan(c.get("position_cible"))
        except ErreurDonnees as exc:
            erreurs.append(f"cible {i + 1} : position_cible invalide ({exc})")
            continue
        tol = c.get("tolerance")
        tol = tolerance_defaut if tol is None else nombre(tol, f"cible {i + 1} : tolerance")
        if tol is None:
            continue
        cibles.append({"portee": p, "valeur": valeur, "position_cible": position, "tolerance": tol})

    groupes_bruts = profil.get("groupes", [])
    if not isinstance(groupes_bruts, list):
        erreurs.append("« groupes » doit être une liste de listes")
        groupes_bruts = []
    groupes = []
    for i, g in enumerate(groupes_bruts):
        if not isinstance(g, list) or not g:
            erreurs.append(f"groupe {i + 1} : liste de noms de pistes attendue")
            continue
        membres = [str(m).strip() for m in g if isinstance(m, str) and m.strip()]
        if len(membres) != len(g):
            erreurs.append(f"groupe {i + 1} : noms de pistes vides ou non textuels")
        groupes.append(membres)

    if erreurs:
        raise ErreurDonnees("\n".join(erreurs))

    return {
        "id": ident,
        "nom": nom.strip(),
        "description": (description or "").strip() or None,
        "tolerance_defaut": tolerance_defaut,
        "ecart_groupe": ecart_groupe,
        "cibles": cibles,
        "groupes": groupes,
    }


def cible_pour(piste, profil):
    """Cible applicable par priorité nom > instrument > famille, ou None.

    Renvoie {portee, portee_valeur, position_cible, tolerance}.
    """
    for portee in PORTEES:
        valeur = piste.get(portee)
        if not valeur:
            continue
        for c in profil["cibles"]:
            if c["portee"] == portee and cle(c["valeur"]) == cle(valeur):
                return {"portee": portee, "portee_valeur": c["valeur"], "position_cible": c["position_cible"],
                        "tolerance": c["tolerance"]}
    return None


def pistes_du_groupe(groupe, pistes):
    """Pistes du projet dont le nom apparaît dans un groupe du profil."""
    noms_groupe = {cle(m) for m in groupe}
    return [p for p in pistes if cle(p["nom"]) in noms_groupe]
