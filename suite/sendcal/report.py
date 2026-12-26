"""SendCal — cible, recommandations, applicabilité, alertes, exports.

Le programme ne calcule jamais un niveau de reverb « optimal » :
la cible ρ_cible est fixée par l'utilisateur, à l'oreille, sur des instruments
ancres (médiane de leur ρ), et l'incertitude vient de l'écart-type de ces ancres.
Aucun gain n'est jamais ajouté sur le bus ni ailleurs.

Trois informations distinctes, toujours toutes affichées :
  - send_reco       = ρ_cible − r  (+ incertitude)  — même hors bornes
  - applicabilité   = OK / PLAFONNÉ / NÉGLIGEABLE (avec la valeur applicable)
  - alerte          = |écart| > seuil (défaut 3 dB) — « réglage actuel à
                      corriger » : un marqueur en plus, qui ne remplace ni ne
                      cache la recommandation
"""

from __future__ import annotations

import csv
import io
import json
import math

from ..core.files import csv_cell

MIN_UNCERTAINTY_DB = 1.0   # plancher de l'incertitude affichée
ALERT_DEFAULT_DB = 3.0     # seuil d'alerte par défaut (dB), réglable
VERIFY_DELTA_DB = 3.0      # (ancien nom) équivalent : seuil d'alerte par défaut
SEND_MIN_DB = -30.0
SEND_MAX_DB = 0.0
BASE_ENERGY = "energy"
BASE_K = "k"
BASES = (BASE_ENERGY, BASE_K)


# ------------------------------------------------------------------- la cible

def anchor_stats(rho_values):
    """Médiane, écart-type (population) et effectif des ρ des ancres."""
    vals = [float(v) for v in rho_values if v is not None and math.isfinite(float(v))]
    if not vals:
        return {"n": 0, "median": None, "std": None}
    vals.sort()
    n = len(vals)
    median = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2.0
    mean = sum(vals) / n
    var = sum((v - mean) ** 2 for v in vals) / n
    return {"n": n, "median": round(median, 3), "std": round(math.sqrt(var), 3)}


def build_target(results, anchors, manual=None):
    """Cible = valeur manuelle, sinon médiane des ancres.

    results : résultats devant porter "name" et "rho_used" (ou "rho_k")
    anchors : ensemble/jeu de noms cochés « ancre »
    manual  : valeur écrasée à la main (ou None)
    → {"value", "source", "n", "median", "std", "uncertainty"}
    """
    rhos = []
    for r in results:
        rho = r.get("rho_used")
        if rho is None:
            rho = r.get("rho_k")
        if r.get("name") in anchors:
            rhos.append(rho)
    stats = anchor_stats(rhos)
    std = stats["std"]
    uncertainty = round(max(std if std is not None else 0.0, MIN_UNCERTAINTY_DB), 2)
    try:
        manual = float(manual) if manual is not None else None
    except (TypeError, ValueError):
        manual = None
    if manual is not None and math.isfinite(manual):
        return {"value": round(float(manual), 3), "source": "manuel",
                "n": stats["n"], "median": stats["median"], "std": std,
                "uncertainty": uncertainty}
    if stats["median"] is not None:
        return {"value": stats["median"], "source": "ancres",
                "n": stats["n"], "median": stats["median"], "std": std,
                "uncertainty": uncertainty}
    return {"value": None, "source": None, "n": 0, "median": None, "std": None,
            "uncertainty": uncertainty}


# ---------------------------------------------------------- base de calcul r

def apply_base(results, base=BASE_ENERGY):
    """Fixe r_used / rho_used selon la base retenue (énergie brute ou pondérée K).

    Les deux valeurs restent toujours calculées et affichées : seul le r
    pilôtant recommandation, ρ, écart et alerte change.
    """
    if base not in BASES:
        base = BASE_ENERGY
    for res in results:
        r = res.get("r_k") if base == BASE_K else res.get("r_energy")
        s1 = res.get("s1")
        res["base_r"] = base
        res["r_used"] = r
        if r is None or s1 is None or not math.isfinite(float(r)) or not math.isfinite(float(s1)):
            res["rho_used"] = None
        else:
            res["rho_used"] = round(float(r) + float(s1), 3)
    return results


# ----------------------------------------- recommandation / applicabilité / alerte

def recommend(r, rho, s1, target, uncertainty, alert_threshold=ALERT_DEFAULT_DB):
    """Recommandation TOUJOURS calculée quand la cible existe, même hors bornes.

    send_reco = ρ_cible − r   (r = valeur de la base retenue, K par défaut dans
    les appels historiques ; la base est appliquée par apply_base)
    écart      = send_reco − send actuel   (négatif = baisser le send)
    applicable = valeur à régler réellement (bornée à [-30 ; 0])
    alerte     = |écart| > seuil → « réglage actuel à corriger » (marqueur en plus)
    """
    out = {
        "send_reco": None,
        "send_applicable": None,
        "ecart": None,
        "uncertainty": uncertainty,
        "verdict": "—",
        "applicabilite": "—",
        "alerte": False,
        "a_verifier": False,
        "seuil_alerte": alert_threshold,
        "message": "cible non définie (cocher des ancres ou saisir une cible)",
        "alert_message": None,
    }
    if r is None or not math.isfinite(float(r)):
        # r non calculable ≠ cible manquante : message explicite plutôt que « cible non définie »
        if target is not None:
            out["message"] = ("r non calculable (exports identiques ou signal nul) : "
                              "ré-exporter W1 avec un send différent")
        return out
    if target is None:
        return out

    send_reco = float(target) - float(r)
    out["send_reco"] = round(send_reco, 2)

    if send_reco > SEND_MAX_DB:
        verdict, applicable = "PLAFONNÉ", SEND_MAX_DB
        msg = "La cible dépasse le niveau maximal d’envoi de 0 dB."
    elif send_reco < SEND_MIN_DB:
        verdict, applicable = "NÉGLIGEABLE", SEND_MIN_DB
        msg = "L’envoi calculé est inférieur à −30 dB. Vérifiez à l’écoute si le retour reste utile."
    else:
        verdict, applicable = "OK", send_reco
        msg = ""
    out["verdict"] = verdict
    out["applicabilite"] = verdict
    out["send_applicable"] = round(applicable, 2)
    out["message"] = msg

    if s1 is not None and math.isfinite(float(s1)):
        ecart = send_reco - float(s1)
        out["ecart"] = round(ecart, 2)
        seuil = float(alert_threshold)
        if abs(ecart) > seuil:
            out["alerte"] = True
            out["alert_message"] = (
                f"Écart de {ecart:+.1f} dB par rapport au réglage actuel "
                f"(seuil de {seuil:g} dB)."
            )
    out["a_verifier"] = out["alerte"]  # compatibilité ancien nom du marqueur
    return out


def enrich(results, target, base=BASE_ENERGY, alert_threshold=ALERT_DEFAULT_DB):
    """Ajoute r_used, ρ, recommandation, applicabilité et alerte (en place)."""
    apply_base(results, base)
    unc = (target or {}).get("uncertainty") or MIN_UNCERTAINTY_DB
    tval = (target or {}).get("value")
    for res in results:
        res["seuil_alerte"] = alert_threshold
        res.update(recommend(res.get("r_used"), res.get("rho_used"), res.get("s1"),
                             tval, unc, alert_threshold))
    return results


# ---------------------------------------------------------------------- exports

CSV_FIELDS = [
    "instrument", "w0", "w1", "s1_db",
    "r_k_db", "r_brut_db", "r_utilise_db", "base_r",
    "rho_k_db", "rho_brut_db", "rho_utilise_db",
    "cible_db", "send_reco_db", "incertitude_db", "send_applicable_db",
    "ecart_db", "applicabilite", "alerte", "seuil_alerte_db",
    "verdict", "a_verifier",
    "ancre", "decalage_ech", "lineaire", "avertissements",
]


def _row(res, target, anchors):
    return {
        "instrument": res.get("name", ""),
        "w0": res.get("w0", ""),
        "w1": res.get("w1", ""),
        "s1_db": res.get("s1"),
        "r_k_db": res.get("r_k"),
        "r_brut_db": res.get("r_energy"),
        "r_utilise_db": res.get("r_used"),
        "base_r": res.get("base_r"),
        "rho_k_db": res.get("rho_k"),
        "rho_brut_db": res.get("rho_energy"),
        "rho_utilise_db": res.get("rho_used"),
        "cible_db": (target or {}).get("value"),
        "send_reco_db": res.get("send_reco"),
        "incertitude_db": res.get("uncertainty"),
        "send_applicable_db": res.get("send_applicable"),
        "ecart_db": res.get("ecart"),
        "applicabilite": res.get("applicabilite"),
        "alerte": "oui" if res.get("alerte") else "non",
        "seuil_alerte_db": res.get("seuil_alerte"),
        "verdict": res.get("verdict"),
        "a_verifier": "oui" if res.get("a_verifier") else "non",
        "ancre": "oui" if res.get("name") in anchors else "non",
        "decalage_ech": res.get("offset"),
        "lineaire": (res.get("linearity") or {}).get("ok"),
        "avertissements": " | ".join(res.get("warnings") or []),
    }


def to_csv(results, target=None, anchors=()):
    """CSV en point-virgule (Excel FR) et UTF-8 BOM pour les accents."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, delimiter=";")
    writer.writeheader()
    for res in results:
        writer.writerow({key: csv_cell(value) for key, value in _row(res, target, anchors).items()})
    return buf.getvalue().encode("utf-8-sig")


def json_safe(value):
    """Remplace NaN/±inf par None (JSON strict, lisible par le navigateur)."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if hasattr(value, "item") and callable(value.item):  # scalaires numpy
        return json_safe(value.item())
    return value


def to_json(results, target=None, anchors=()):
    payload = {
        "outil": "SendCal — calibrage du send vers Aurora",
        "cible": target,
        "ancres": sorted(anchors),
        "base_r": results[0].get("base_r") if results else None,
        "seuil_alerte_db": (results[0].get("seuil_alerte") if results else ALERT_DEFAULT_DB),
        "resultats": [],
    }
    for res in results:
        row = dict(res)
        row["ancre"] = res.get("name") in anchors
        payload["resultats"].append(row)
    return json.dumps(json_safe(payload), ensure_ascii=False, indent=2).encode("utf-8")
