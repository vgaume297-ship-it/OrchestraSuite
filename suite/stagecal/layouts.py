"""Chargement des dispositions 3D par ensemble, depuis deux sources fusionnées.

La donnée vit dans des JSON éditables à la main (``stagecal/data/``), rechargés
automatiquement quand ils changent sur disque, sans aucune position codée en
dur dans le code :

- ``stage_layouts.json`` — la référence (tous les ensembles communs) ;
- ``ensembles.json`` — ensembles personnels, optionnel (absent = on
  s'en passe sans erreur). Un même id d'ensemble présent dans les deux
  fichiers : la version du fichier personnel remplace entièrement celle de la
  référence.

Repère (voir ``coordinate_system`` du JSON) : l'origine est le chef ; x en
mètres (négatif = gauche du public), y vers le fond de la scène, z en hauteur.
Chaque type est étiqueté ``source`` (« reference » / « utilisateur ») pour que
l'UI puisse marquer les ensembles personnels.
"""

from __future__ import annotations

import json
import math
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LAYOUTS_PATH = os.path.join(BASE_DIR, "data", "stage_layouts.json")
LAYOUTS_USER_PATH = os.path.join(BASE_DIR, "..", "..", "data", "stagecal", "ensembles.json")

_CACHE = {}  # path -> (mtime, data validée)

# champs numériques obligatoires de chaque instrument
_CHAMPS_NOMBRE = ("x", "y", "z", "spread_m")

# champs facultatifs par instrument (fichier personnel) :
# transportés tels quels à travers l'API quand présents
_CHAMPS_FACULTATIFS = ("pitch", "model", "optional", "doubles")


class LayoutsError(RuntimeError):
    """stage_layouts.json ou ensembles.json absent, illisible ou invalide."""


def load_layouts(path=None, user_path=None):
    """Données de disposition validées et fusionnées, rechargées si l'un des fichiers a changé.

    path est fourni (usage des tests) → lecture simple du fichier donné, sans
    fusion. Sinon fusion de la référence + du fichier personnel (optionnel ;
    chemin personnalisable via la variable d'environnement
    STAGECAL_ENSEMBLES_USER).
    """
    if path is not None:
        return _lire_un(path)
    data = _lire_un(LAYOUTS_PATH)
    chemin_user = user_path or os.environ.get("STAGECAL_ENSEMBLES_USER") or LAYOUTS_USER_PATH
    user = None
    if os.path.exists(chemin_user):
        user = _lire_un(chemin_user)
    return _fusionner(data, user)


def _lire_un(path):
    """Un fichier de disposition validé, pris dans le cache si inchangé."""
    nom = os.path.basename(path)
    try:
        mtime = os.path.getmtime(path)
        cache = _CACHE.get(path)
        if cache and cache[0] == mtime:
            return cache[1]
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        raise LayoutsError(f"{nom} illisible : {exc}") from exc
    except ValueError as exc:
        raise LayoutsError(f"{nom} mal formé (JSON) : {exc}") from exc
    _verifier(data, nom)
    _CACHE[path] = (mtime, data)
    return data


def _fusionner(reference, utilisateur):
    """Référence + ensembles personnels : union des types, le personnel gagne.

    dict.copy() pour ne pas muter les données mises en cache ; chaque type est
    copié et étiqueté par sa source.
    """
    if utilisateur is None:
        ensemble_types = {
            type_id: _type_tagge(ens, "reference")
            for type_id, ens in reference["ensemble_types"].items()
        }
    else:
        ensemble_types = {}
        for source, donnees in (("reference", reference), ("utilisateur", utilisateur)):
            for type_id, ens in donnees["ensemble_types"].items():
                ensemble_types[type_id] = _type_tagge(ens, source)
    fusion = dict(reference)
    fusion["ensemble_types"] = ensemble_types
    return fusion


def _type_tagge(ensemble, source):
    """Copie d'un type avec son étiquette de source."""
    tagge = dict(ensemble)
    tagge["source"] = source
    return tagge


def _nombre(valeur, chemin):
    """Nombre fini (int ou float, booléens refusés) pour x/y/z/spread_m."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise LayoutsError(f"{chemin} : nombre attendu (reçu {type(valeur).__name__})")
    if not math.isfinite(float(valeur)):
        raise LayoutsError(f"{chemin} : nombre non fini (NaN ou infini)")
    return float(valeur)


def _entier(valeur, chemin):
    """Entier >= 1 (booléens refusés) pour players ; 3.0 est accepté, «3» non."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise LayoutsError(f"{chemin} : entier attendu (reçu {type(valeur).__name__})")
    if not math.isfinite(float(valeur)) or float(valeur) != int(valeur):
        raise LayoutsError(f"{chemin} : entier attendu (reçu {valeur!r})")
    if int(valeur) < 1:
        raise LayoutsError(f"{chemin} : au moins 1 musicien attendu (reçu {int(valeur)})")
    return int(valeur)


def _verifier(data, nom="stage_layouts.json"):
    """Validation complète ; chaque anomalie cite le fichier et son chemin JSON."""
    try:
        _verifier_contenu(data)
    except LayoutsError as exc:
        raise LayoutsError(f"{nom} : {exc}") from exc


def _verifier_contenu(data):
    """Corps de la validation, indépendant du fichier source."""
    if not isinstance(data, dict):
        raise LayoutsError("structure inattendue (objet attendu)")
    if "schema_version" not in data:
        raise LayoutsError("« schema_version » manquant")
    version = data["schema_version"]
    if isinstance(version, str):
        # « 1 », « 1.0 », « 1.2.3 » : version majeure 1 ; « 10 » ou « 2.0 » refusées
        morceaux = version.strip().split(".")
        if not all(m.isdigit() for m in morceaux) or int(morceaux[0]) != 1:
            raise LayoutsError(f"schema_version {version!r} non prise en charge (1 attendu)")
    elif isinstance(version, bool) or not isinstance(version, int) or version != 1:
        raise LayoutsError(f"schema_version {version!r} non prise en charge (1 attendu)")

    types = data.get("ensemble_types")
    if not isinstance(types, dict) or not types:
        raise LayoutsError("« ensemble_types » manquant ou vide")

    for type_id, ensemble in types.items():
        chemin_type = f"ensemble_types.{type_id}"
        if not isinstance(ensemble, dict):
            raise LayoutsError(f"{chemin_type} : objet attendu")
        variants = ensemble.get("variants")
        if not isinstance(variants, dict) or not variants:
            raise LayoutsError(f"{chemin_type}.variants : objet (dictionnaire de variantes) attendu non vide")
        defaut = ensemble.get("default_variant")
        if not isinstance(defaut, str) or defaut not in variants:
            raise LayoutsError(f"{chemin_type}.default_variant "
                               f"{defaut!r} doit être une clé de {chemin_type}.variants "
                               f"(clés disponibles : {', '.join(sorted(variants))})")
        for variante, contenu in variants.items():
            chemin_var = f"{chemin_type}.variants.{variante}"
            if not isinstance(contenu, dict):
                raise LayoutsError(f"{chemin_var} : objet attendu")
            instruments = contenu.get("instruments")
            if not isinstance(instruments, list):
                raise LayoutsError(f"{chemin_var}.instruments : liste attendue")
            ids_vus = {}
            for i, ins in enumerate(instruments):
                chemin_ins = f"{chemin_var}.instruments[{i}]"
                if not isinstance(ins, dict):
                    raise LayoutsError(f"{chemin_ins} : objet attendu")
                for champ in ("id", "label", "section"):
                    v = ins.get(champ)
                    if not isinstance(v, str) or not v.strip():
                        raise LayoutsError(f"{chemin_ins}.{champ} : texte attendu (obligatoire)")
                for champ in _CHAMPS_NOMBRE:
                    if champ not in ins:
                        raise LayoutsError(f"{chemin_ins}.{champ} : champ obligatoire manquant")
                    valeur = _nombre(ins[champ], f"{chemin_ins}.{champ}")
                    if champ == "spread_m" and valeur < 0:
                        raise LayoutsError(f"{chemin_ins}.spread_m : négatif ({valeur})")
                if "players" not in ins:
                    raise LayoutsError(f"{chemin_ins}.players : champ obligatoire manquant")
                _entier(ins["players"], f"{chemin_ins}.players")
                _verifier_champs_facultatifs(ins, chemin_ins)
                ident = ins["id"]
                if ident in ids_vus:
                    raise LayoutsError(f"{chemin_ins}.id : « {ident} » déjà vu dans cette variante "
                                       f"(instrument {ids_vus[ident]})")
                ids_vus[ident] = i


def _verifier_champs_facultatifs(ins, chemin_ins):
    """Champs personnels optionnels : pitch, model (texte), optional (booléen), doubles (liste de textes).

    Les ids de doubles ne sont pas vérifiés contre la variante : la doublure
    désigne un instrument joué par ailleurs, qui n'a pas de raison d'être
    présent sur scène.
    """
    for champ in ("pitch", "model"):
        if champ in ins and (not isinstance(ins[champ], str) or not ins[champ].strip()):
            raise LayoutsError(f"{chemin_ins}.{champ} : texte attendu (reçu {ins[champ]!r})")
    if "optional" in ins and not isinstance(ins["optional"], bool):
        raise LayoutsError(f"{chemin_ins}.optional : true ou false attendu (reçu {ins['optional']!r})")
    if "doubles" in ins:
        doubles = ins["doubles"]
        if not isinstance(doubles, list) or any(
            not isinstance(d, str) or not d.strip() for d in doubles
        ):
            raise LayoutsError(f"{chemin_ins}.doubles : liste de textes attendue (ids d'instruments)")


# ------------------------------------------------------ lecture façonnée

def types_disposition(data=None):
    """Types d'ensemble triés : id, label, source, default_variant, variantes disponibles."""
    data = data if data is not None else load_layouts()
    types = []
    for type_id, ensemble in data["ensemble_types"].items():
        labeles_var = [{"id": vid, "label": str(var.get("label") or vid)}
                       for vid, var in ensemble["variants"].items()]
        entree = {
            "id": type_id,
            "label": str(ensemble.get("label") or type_id),
            "source": str(ensemble.get("source") or "reference"),
            "default_variant": ensemble["default_variant"],
            "variants": labeles_var,
        }
        if ensemble.get("description"):
            entree["description"] = str(ensemble.get("description"))
        types.append(entree)
    types.sort(key=lambda t: t["id"])
    return types


def instruments(variante):
    """Instruments normalisés (id, label, section, x, y, z, spread_m, players) + champs facultatifs."""
    resultat = []
    for ins in variante:
        ligne = {
            "id": ins["id"],
            "label": ins["label"],
            "section": ins["section"],
            "x": _nombre(ins["x"], ""),
            "y": _nombre(ins["y"], ""),
            "z": _nombre(ins["z"], ""),
            "spread_m": _nombre(ins["spread_m"], ""),
            "players": _entier(ins["players"], ""),
        }
        for champ in _CHAMPS_FACULTATIFS:
            if champ in ins:
                ligne[champ] = ins[champ]
        resultat.append(ligne)
    return resultat


def choisir(type_id, variante_id=None, data=None):
    """Disposition choisie : {type, variante, instruments[…]} ou LayoutsError.

    variante_id absent → default_variant du type. C'est la forme attendue par
    l'étape suivante du programme ; les valeurs doivent rester inchangées.
    """
    data = data if data is not None else load_layouts()
    types = data["ensemble_types"]
    if type_id not in types:
        raise LayoutsError(f"type d'ensemble « {type_id} » inconnu (disponibles : {', '.join(sorted(types))})")
    ensemble = types[type_id]
    variante_id = variante_id or ensemble["default_variant"]
    if variante_id not in ensemble["variants"]:
        raise LayoutsError(f"variante « {variante_id} » inconnue pour « {type_id} » "
                           f"(disponibles : {', '.join(sorted(ensemble['variants']))})")
    return {
        "type": type_id,
        "type_label": str(ensemble.get("label") or type_id),
        "type_source": str(ensemble.get("source") or "reference"),
        "variante": variante_id,
        "variante_label": str(ensemble["variants"][variante_id].get("label") or variante_id),
        "coordinate_system": dict(data.get("coordinate_system") or {}),
        "instruments": instruments(ensemble["variants"][variante_id]["instruments"]),
    }


# ---------------------------------------------------------- résumé pour l'UI

def resume(data=None):
    """Résumé pour l'UI : types d'ensemble + leurs variantes."""
    data = data if data is not None else load_layouts()
    types = []
    for _type in types_disposition(data):
        variantes = []
        for _var in _type["variants"]:
            dispos = choisir(_type["id"], _var["id"], data)
            variantes.append({**_var, "nb_instruments": len(dispos["instruments"])})
        types.append({**_type, "nb_variants": len(variantes), "variants": variantes})
    return {"schema_version": data.get("schema_version"), "types": types}


def disposition_demandee(brut, data=None):
    """Réception d'un choix d'UI {type, variante} et revalidation via le fichier.

    Lève LayoutsError si l'id est inconnu — jamais de position transmise en dur.
    """
    if not isinstance(brut, dict):
        raise LayoutsError("disposition : objet attendu")
    type_id = brut.get("type")
    if not isinstance(type_id, str) or not type_id.strip():
        raise LayoutsError("disposition : « type » manquant")
    variante_id = brut.get("variante")
    if variante_id is not None and not isinstance(variante_id, str):
        raise LayoutsError("disposition : « variante » doit être une chaîne")
    return choisir(type_id.strip(), (variante_id or "").strip() or None, data)


# --------------------------------------- dérivation du profil depuis la disposition

def pans_disposition(disposition, data=None):
    """id d'instrument → pan Logic (L64…C…R64) dérivé de x (mètres).

    Règle auto validée : la demi-largeur de la scène est le |x| maximal de la
    variante (±64 pans), le chef (x=0) est au centre C. Déterministe, rien à
    régler ; une disposition dont tout x vaut 0 donne des pans à C.
    """
    if data is not None:
        disposition = choisir(disposition["type"], disposition.get("variante"), data)
    xs = [abs(float(ins["x"])) for ins in disposition["instruments"]]
    demi_largeur = max(xs) if xs else 0.0
    pans = {}
    for ins in disposition["instruments"]:
        pans[ins["id"]] = 0.0 if demi_largeur <= 0 else round(64.0 * float(ins["x"]) / demi_largeur, 1)
    return pans


def profil_depuis_disposition(type_id, variante_id=None, tolerance=10.0, data=None, pans_effectif=None):
    """Profil (forme profile.py) entièrement dérivé de stage_layouts.json.

    Une cible par instrument (portée « instrument »), pose = pan dérivé de x.
    Aucun groupe : chaque instrument de la disposition a sa propre position.
    C'est ce profil qui remplace le profil sauvegardé de l'ancienne étape 2.
    """
    disposition = choisir(type_id, variante_id, data)
    pans = pans_disposition(disposition, data)
    if pans_effectif:   # panning rééquilibré selon l'effectif présent (redistribution.pans_effectif)
        pans = {**pans, **pans_effectif}
    try:
        if isinstance(tolerance, str):
            tolerance_val = float(tolerance.strip().replace("−", "-").replace("–", "-").replace(",", "."))
        else:
            tolerance_val = float(tolerance)
    except (TypeError, ValueError):
        tolerance_val = None
    if isinstance(tolerance, bool) or tolerance_val is None or not math.isfinite(tolerance_val):
        tolerance = 10.0
    else:
        tolerance = tolerance_val
    return {
        "id": f"disposition:{disposition['type']}:{disposition['variante']}",
        "nom": f"Disposition {disposition['type_label']} · {disposition['variante_label']}",
        "description": ("cibles dérivées du placement 3D de stage_layouts.json ; "
                        "R64 (ou L64) = bord le plus large de la variante, le chef est au centre"),
        "tolerance_defaut": max(0.0, min(128.0, float(tolerance) if tolerance is not None else 10.0)),
        "cibles": [{"portee": {"instrument": ins["id"]}, "position_cible": pans[ins["id"]]}
                   for ins in disposition["instruments"]],
        "groupes": [],
    }, disposition, pans
