"""Rapport : export JSON (lisible, explicatif), CSV (Excel FR) et texte."""

from __future__ import annotations

import csv
import io
import json

from ..core.files import csv_cell

CSV_FIELDS = [
    "id", "nom", "instrument", "famille", "banque",
    "pan", "pan_source", "largeur",
    "pan_propose", "cible", "portee_cible", "tolerance", "ecart",
    "verdict", "correction_suggeree", "explications",
]


def _valeur(x, unite=False):
    """Valeur de cellule CSV : virgule décimale (Excel FR lit « -12,5 » comme un nombre, pas « -12.5 »)."""
    if x is None:
        return ""
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return (f"{x:+g}" if unite else f"{x:g}").replace(".", ",")
    return x


def _format_pan(x):
    """Notation Logic : L38, C, R20 (échelle : -64…+64, virgule décimale FR)."""
    if x is None:
        return ""
    x = round(float(x), 1)
    if x == 0:
        return "C"
    return (("R" if x > 0 else "L") + f"{abs(x):g}").replace(".", ",")


def rows(rapport):
    """Lignes de résultat pour les exports (pistes seulement)."""
    return [{
        "id": e["id"],
        "nom": e["nom"],
        "instrument": e["instrument"],
        "famille": e["famille"],
        "banque": e["banque"],
        "pan": _valeur(e["pan"], unite=True),
        "pan_source": e["pan_source"],
        "largeur": _valeur(e["largeur"]),
        "pan_propose": _format_pan(e["pan_propose"]).replace(".", ","),
        "cible": _valeur(e["cible"], unite=True),
        "portee_cible": e["portee_cible"],
        "tolerance": _valeur(e["tolerance"]),
        "ecart": _valeur(e["ecart"], unite=True),
        "verdict": e["verdict"],
        "correction_suggeree": _valeur(e["correction_suggeree"], unite=True),
        "explications": " | ".join(e["messages"]),
    } for e in rapport["resultats"]]


def to_csv(rapport):
    """CSV en point-virgule (Excel FR) et UTF-8 BOM pour les accents."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS, delimiter=";")
    writer.writeheader()
    for row in rows(rapport):
        writer.writerow({key: csv_cell(value) for key, value in row.items()})
    return buf.getvalue().encode("utf-8-sig")


def to_json(rapport):
    return json.dumps(rapport, ensure_ascii=False, indent=2).encode("utf-8")


def to_text(rapport):
    """Rapport lisible en texte (portable dans un mail ou une note)."""
    out = [f"{rapport['outil']}",
           f"projet : {rapport['projet']['nom'] or 'sans nom'}"
           f" ; unité de pan : {rapport['unite_pan']}",
           f"profil : {rapport['profil']['nom'] or '—'} ({rapport['profil']['verdict']})",
           ""]
    resume = rapport["resume"]
    out.append("résumé : " + ", ".join(f"{k} = {v}" for k, v in resume.items() if v))
    disposition = rapport.get("disposition")
    if disposition:
        out.append(f"disposition : {disposition.get('type_label') or disposition.get('type')}"
                   f" · {disposition.get('variante_label') or disposition.get('variante')}"
                   f" ({len(disposition.get('instruments') or [])} instruments, repère : chef à l'origine)")
    pistes = [e for e in rapport["resultats"] if e["type"] == "piste"]
    erreurs = [e for e in pistes if e["verdict"] == "ERREUR_DONNEES"]
    verdicts = [e for e in pistes if e["verdict"] != "ERREUR_DONNEES"]
    proposes = [e for e in verdicts if e["pan_propose"] is not None]
    # NON_VERIFIABLE sans cible est déjà listé plus bas (« information à compléter »)
    libres = [e for e in verdicts if e["pan_propose"] is None and e["verdict"] != "NON_VERIFIABLE"]
    non_verifiables = [e for e in verdicts if e["verdict"] == "NON_VERIFIABLE"]
    alertes = [e for e in verdicts if e["verdict"] == "ECART_PROFIL"]
    if proposes:
        out += ["", "PANNING PROPOSÉ (à reporter à la main dans Logic Pro)"]
        out += [f"  - « {e['nom']} »"
                + (f" ({e['famille']}" + (f" · {e['instrument']})" if e["instrument"] else ")")
                   if e["famille"] else "")
                + f" → {_format_pan(e['pan_propose'])}"
                + (" [défaut conventionnel]" if e.get("source_cible") == "defaut" else "")
                + (f" [pan déclaré : {_format_pan(e['pan'])} → {e['verdict']}]"
                   if e["pan"] is not None else " [pan non déclaré]")
                for e in proposes]
    if libres:
        out += ["", "SANS CIBLE (panning libre)"]
        out += [f"  - « {e['nom']} » : {e['messages'][0]}" for e in libres]
    if alertes:
        out += ["", "ÉCARTS AU PROFIL"]
        out += [f"  - « {e['nom']} » : pan {e['pan']:+g}, cible {_valeur(e['cible'], True)} "
                f"({e['portee_cible']}) → écart {e['ecart']:+g}, tolérance {e['tolerance']:g}"
                for e in alertes]
    if non_verifiables:
        out += ["", "INFORMATION À COMPLÉTER"]
        out += [f"  - « {e['nom']} » : {e['messages'][0]}" for e in non_verifiables]
    if rapport["groupes"]:
        out += ["", "GROUPES"]
        for g in rapport["groupes"]:
            out.append(f"  - groupe {g['indice']} ({', '.join(g['noms'])}) : {g['verdict']}")
            out += [f"      {m}" for m in g["messages"]]
    if erreurs:
        out += ["", "ERREURS DE DONNÉES"]
        out += [f"  - {e['messages'][0]}" for e in erreurs]
    out += ["", "LIMITES"] + [f"  - {m}" for m in rapport["limites"]]
    return "\n".join(out).encode("utf-8")
