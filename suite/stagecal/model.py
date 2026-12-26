"""Données du projet : pistes, validation (contrôles de données C1), unité de pan.

Unité de panorama : l'unité Logic Pro, de L64 (gauche extrême) à C (centre)
puis R64 (droite extrême). Aucune autre unité n'est admise, aucune conversion
n'est effectuée : comparer ce qui n'est pas dans cette unité est une erreur
de données, pas un écart.

La largeur stéréo est collectée et affichée mais n'est pas jugée dans cette
version : une banque orchestrale intègre sa propre largeur, son placement et
sa réverbération ; le panorama d'une piste ne décrit pas la position
acoustique réelle de l'instrument.
"""

from __future__ import annotations

import math
import re

SCHEMA_VERSION = "1.0"
PAN_UNITE = "L64_R64"
PAN_MIN = -64.0
PAN_MAX = 64.0
LARGEUR_MIN = 0.0
LARGEUR_MAX = 100.0

# « L27 », « R22 », « C », « r12 »… (affichage Logic Pro)
_LOGIC_PAN = re.compile(r"(?i)^(L|R)\s*(\d{1,3}(?:[.,]\d+)?)$")


class ErreurDonnees(ValueError):
    """Données de projet ou de profil invalides (détail en première ligne)."""


# ------------------------------------------------------------------ panorama

def parse_pan(valeur):
    """Nombre dans L64/R64. Accepte 42, -42.5, « −27 », « L27 », « R27 », « C ».

    Renvoie un float ; lève ErreurDonnees sinon. Booléens refusés.
    """
    if valeur is None:
        raise ErreurDonnees("pan manquant")
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float, str)):
        raise ErreurDonnees(f"pan de type inattendu : {type(valeur).__name__}")
    if isinstance(valeur, str):
        s = valeur.strip()
        if s.lower() == "c":  # centre
            return 0.0
        m = _LOGIC_PAN.fullmatch(s)
        if m:
            n = float(m.group(2).replace(",", ".")) * (-1.0 if m.group(1).lower() == "l" else 1.0)
        else:
            s = s.replace("−", "-").replace("–", "-").replace(",", ".")
            try:
                n = float(s)
            except ValueError:
                raise ErreurDonnees(f"pan illisible : {valeur!r}") from None
    else:
        n = float(valeur)
    if not math.isfinite(n):
        raise ErreurDonnees("pan non fini (NaN ou infini)")
    if n < PAN_MIN or n > PAN_MAX:
        raise ErreurDonnees(f"pan {n:+g} hors de l'unité {PAN_UNITE} (bornes L64/R64)")
    return round(n, 3)


def parse_nombre(valeur, nom_champ, min_val, max_val):
    """Nombre fini dans [min ; max] (booléens refusés), pour un champ numérique."""
    if valeur is None:
        raise ErreurDonnees(f"{nom_champ} manquant")
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float, str)):
        raise ErreurDonnees(f"{nom_champ} de type inattendu : {type(valeur).__name__}")
    if isinstance(valeur, str):
        s = valeur.strip().replace("−", "-").replace("–", "-").replace(",", ".")
        try:
            n = float(s)
        except ValueError:
            raise ErreurDonnees(f"{nom_champ} illisible : {valeur!r}") from None
    else:
        n = float(valeur)
    if not math.isfinite(n):
        raise ErreurDonnees(f"{nom_champ} non fini (NaN ou infini)")
    if n < min_val or n > max_val:
        raise ErreurDonnees(f"{nom_champ} {n:+g} hors de [{min_val:g} ; {max_val:g}]")
    return round(n, 3)


# ------------------------------------------------------------- pistes (C1)

def _texte(t, cle):
    """Chaîne obligatoire non vide pour `nom`, facultative pour le reste."""
    v = t.get(cle)
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if not isinstance(v, str):
        raise ErreurDonnees(f"{cle} de type inattendu : {type(v).__name__}")
    s = v.strip()
    return s or None


def normalize_track(t, index):
    """Piste validée et normalisée. Lève ErreurDonnees avec le détail."""
    if not isinstance(t, dict):
        raise ErreurDonnees(f"piste {index + 1} : objet attendu")
    nom_brut = t.get("nom")
    suffixe = f" ({nom_brut})" if isinstance(nom_brut, str) and nom_brut.strip() else ""
    origine = f"piste {index + 1}{suffixe}"

    ident = t.get("id")
    if ident is None or (isinstance(ident, str) and not ident.strip()):
        ident = f"p{index + 1}"
    elif not isinstance(ident, str):
        raise ErreurDonnees(f"{origine} : id de type inattendu {type(ident).__name__}")
    ident = ident.strip()

    nom = _texte(t, "nom")
    if nom is None:
        raise ErreurDonnees(f"{origine} : nom de la piste manquant (obligatoire)")

    try:
        if t.get("pan") in (None, ""):
            pan = None
            pan_source = None
        elif isinstance(t["pan"], dict):
            pan = parse_pan(t["pan"].get("valeur"))
            pan_source = _texte(t["pan"], "source") or "saisie"
        else:
            pan = parse_pan(t["pan"])
            pan_source = "saisie"
        largeur_raw = t.get("largeur")
        if largeur_raw in (None, ""):
            largeur = None
        elif isinstance(largeur_raw, dict):
            largeur = parse_nombre(largeur_raw.get("valeur") if largeur_raw.get("valeur") is not None else largeur_raw.get("v"),
                                   f"largeur de « {nom} »", LARGEUR_MIN, LARGEUR_MAX)
        else:
            largeur = parse_nombre(largeur_raw, f"largeur de « {nom} »", LARGEUR_MIN, LARGEUR_MAX)
    except ErreurDonnees as exc:
        raise ErreurDonnees(f"{origine} : {exc}") from None

    verrou = t.get("verrou")
    if verrou is not None and not isinstance(verrou, bool):
        # un verrou ignoré en silence laisserait la redistribution déplacer la piste
        raise ErreurDonnees(f"{origine} : verrou doit être true ou false (reçu {verrou!r})")

    return {
        "id": ident,
        "nom": nom,
        "instrument": _texte(t, "instrument"),
        "famille": _texte(t, "famille"),
        "banque": _texte(t, "banque"),
        "pan": pan,
        "pan_source": pan_source,
        "largeur": largeur,
        # verrou : position figée, jamais déplacée par la redistribution heuristique
        "verrou": verrou is True,
    }


def parse_projet(projet):
    """Projet complet validé : {schema_version, nom, pistes:[…]}.

    Lève ErreurDonnees (détails cumulés) ; les ids dupliqués sont signalés.
    """
    if not isinstance(projet, dict):
        raise ErreurDonnees("projet : objet attendu")
    pistes_brutes = projet.get("pistes")
    if pistes_brutes is None:
        raise ErreurDonnees("projet sans champ « pistes »")
    if not isinstance(pistes_brutes, list):
        raise ErreurDonnees("projet : « pistes » doit être une liste")

    erreurs = []
    ids_vus = {}
    pistes = []
    for i, t in enumerate(pistes_brutes):
        try:
            p = normalize_track(t, i)
        except ErreurDonnees as exc:
            erreurs.append(str(exc))
            continue
        if p["id"] in ids_vus:
            erreurs.append(f"piste « {p['nom']} » : id « {p['id']} » déjà utilisé (piste « {ids_vus[p['id']]} »)")
        ids_vus[p["id"]] = p["nom"]
        pistes.append(p)
    if erreurs:  # pistes invalides ou ids dupliqués : aucune analyse de placement
        raise ErreurDonnees("\n".join(erreurs))

    nom_projet = projet.get("nom")
    if nom_projet is not None and not isinstance(nom_projet, str):
        raise ErreurDonnees("nom du projet : chaîne attendue")
    return {
        "schema_version": SCHEMA_VERSION,
        "nom": (nom_projet or "").strip() or None,
        "pistes": pistes,
    }
