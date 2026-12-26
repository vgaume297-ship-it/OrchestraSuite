"""Rapports TonalMatch et fiche de réglage de Channel EQ.

Une instance reçoit au plus une étagère grave en bande 2, quatre cloches
en bandes 3 à 6 et une étagère aiguë en bande 7. Le nombre d'instances
dépend de la répartition des filtres, y compris ceux saisis à la main.
"""

from __future__ import annotations

import json
from typing import List, Sequence, Tuple

SLOTS = {"low_shelf": (2,), "bell": (3, 4, 5, 6), "high_shelf": (7,)}


def _hz(f: float) -> str:
    return f"{f:.2f} Hz".replace(".", ",")


def _db(g: float) -> str:
    return f"{g:+.2f} dB".replace(".", ",")


def _lines(eq: dict) -> List[dict]:
    return eq.get("filters", [])


def _channel_gain(eq: dict):
    """Gain à saisir après le dernier filtre sur la piste source."""
    measured = (eq.get("verify") or {}).get("channel_gain_db")
    return measured if measured is not None else eq.get("makeup_gain_db")


def _header(eq: dict) -> List[str]:
    st = eq.get("stats", {})
    a = eq.get("a", {}).get("name", "morceau A")
    b = eq.get("b", {}).get("name", "référence B")
    verify = eq.get("verify") or {}
    lines = [
        f"Source                  {a}",
        f"Référence               {b}",
        f"Grille                  {eq.get('label', '')} ({len(eq.get('centers', []))} bandes)",
        f"Profil et intensité     {eq.get('profile', 'standard')} · {round(100 * float(eq.get('strength', 1.0)))} %",
        f"Écart initial           {st.get('rms_initial', 0):.2f} dB RMS",
        f"Écart estimé après EQ   {st.get('rms_final', 0):.2f} dB RMS",
        f"Fin du calcul           {st.get('reason', '')}",
        f"Décalage de comparaison {_db(eq.get('offset_db', 0))} (non appliqué)",
    ]
    if st.get("conformity_after") is not None:
        lines.append(f"Bandes dans la zone     {st.get('conformity_before')} % → {st['conformity_after']} %")
    if verify:
        lines.extend([
            f"Écart mesuré après EQ   {verify.get('rms_residual', 0):.2f} dB RMS",
            f"Crête de la source      {verify.get('true_peak_before_db', 0):.2f} dBTP",
            f"Crête du WAV corrigé    {verify.get('true_peak_after_db', 0):.2f} dBTP",
            f"Sécurité dans le WAV    {_db(verify.get('safety_gain_db', 0))} (déjà appliquée)",
        ])
        if verify.get("conformity") is not None:
            lines.append(f"Bandes mesurées en zone {verify['conformity']} %")
    gain = _channel_gain(eq)
    if gain is not None:
        if verify:
            lines += [f"Gain après égalisation  {_db(gain)} sur la piste source",
                      "Appliquez ce gain une seule fois après le dernier égaliseur.",
                      "Le WAV exporté inclut déjà la correction et sa protection de crête."]
        else:
            lines += [f"Gain estimé après EQ    {_db(gain)}",
                      "Vérifiez le rendu pour tenir compte du plafond de crête."]
    return lines


def export_text(eq: dict) -> str:
    out = ["TONALMATCH — paramètres d'égalisation", "=" * 52, ""]
    out += _header(eq)
    out += ["", f"Filtres ({len(_lines(eq))} / {eq.get('stats', {}).get('max_filters', 16)})",
            "-" * 52,
            f"{'#':>3}  {'Type':14} {'Fréquence':>12} {'Gain':>10} {'Q':>7}"]
    for f in _lines(eq):
        out.append(f"{f['i']:>3}  {f['type_label']:14} {_hz(f['freq']):>12} "
                   f"{_db(f['gain']):>10} {f['q']:>7.2f}")
    if eq.get("warnings"):
        out += ["", "Points d'attention", "-" * 52]
        out += [f"• {w['message']}" for w in eq["warnings"]]
    out += ["", "Comparez le résultat à niveau d’écoute égal. Vérifiez séparément la dynamique et la réverbération."]
    return "\n".join(out) + "\n"


def export_csv(eq: dict) -> str:
    out = ["indice;type;type_fr;frequence_hz;gain_db;Q"]
    for f in _lines(eq):
        out.append(f"{f['i']};{f['type']};{f['type_label']};"
                   f"{f['freq']:.3f};{f['gain']:.3f};{f['q']:.3f}")
    st = eq.get("stats", {})
    out += ["",
            f"# initial_db_rms;{st.get('rms_initial', 0):.3f}",
            f"# residuel_db_rms;{st.get('rms_final', 0):.3f}",
            f"# gain_global_manuel_db;{eq.get('offset_db', 0):.3f}"]
    gain = _channel_gain(eq)
    if gain is not None:
        out.append(f"# gain_de_canal_conseille_db;{gain:.2f}")
    if st.get("conformity_after") is not None:
        out += [f"# bandes_dans_la_zone_avant;{st.get('conformity_before')}",
                f"# bandes_dans_la_zone_apres;{st.get('conformity_after')}",
                f"# hors_zone_db_rms_avant;{st.get('out_of_zone_rms_before')}",
                f"# hors_zone_db_rms_apres;{st.get('out_of_zone_rms_after')}"]
    v = eq.get("verify") or {}
    if v.get("channel_gain_db") is not None:
        out.append(f"# gain_de_canal_apres_verification_db;{v['channel_gain_db']:.2f}")
    out.append(f"# cible_atteinte;{'oui' if st.get('target_met') else 'non'}")
    return "\n".join(out) + "\n"


def export_json(eq: dict) -> str:
    payload = {
        "outil": "TonalMatch",
        "morceau": eq.get("a"), "reference": eq.get("b"),
        "grille": {"ratio": eq.get("ratio"), "label": eq.get("label")},
        "gain_global_manuel_db": eq.get("offset_db"),
        "gain_de_canal_conseille_db": _channel_gain(eq),
        "filtres": _lines(eq),
        "statistiques": eq.get("stats"),
        "segments": eq.get("segments"),
        "alertes": eq.get("warnings"),
        "verification": eq.get("verify"),
        "courbes_db": {"morceau": eq.get("a_curve"), "reference": eq.get("b_curve"),
                       "ecart": eq.get("gap"), "correction": eq.get("eq_curve"),
                       "corrige_theorique": eq.get("theo"), "residuel": eq.get("residual")},
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _instances(filters: Sequence[dict]) -> List[List[Tuple[int, dict]]]:
    """Affecter chaque filtre au premier emplacement libre du bon type."""
    groups = []
    counts = dict.fromkeys(SLOTS, 0)
    for item in filters:
        kind = item["type"]
        slots = SLOTS[kind]
        index, position = divmod(counts[kind], len(slots))
        if index == len(groups):
            groups.append([])
        groups[index].append((slots[position], item))
        counts[kind] += 1
    return [sorted(group, key=lambda pair: pair[0]) for group in groups]


def export_logic(eq: dict) -> str:
    instances = _instances(_lines(eq))
    out = ["TONALMATCH — fiche de réglage pour Logic Pro", "=" * 56, ""]
    out += _header(eq)
    if not instances:
        out += ["", "Aucun filtre à reporter dans Channel EQ."]
    else:
        out += ["", f"Nombre de Channel EQ à insérer en série sur la piste source   {len(instances)}",
                "Activez seulement les bandes indiquées. Vérifiez le facteur Q après le réglage du gain."]
    for number, group in enumerate(instances, start=1):
        out += ["", f"Channel EQ {number}", "-" * 56]
        for slot, item in group:
            q = f"{item['q']:.3f}".replace(".", ",")
            out.append(f"   Bande {slot}   {item['type_label']:<14}   {_hz(item['freq']):>13}   "
                       f"{_db(item['gain']):>10}   Q {q}")
    if eq.get("warnings"):
        out += ["", "Points à vérifier"] + [f"• {w['message']}" for w in eq["warnings"]]
    out += ["", "Contrôlez les crêtes et l’équilibre spectral après l’export depuis Logic Pro."]
    return "\n".join(out) + "\n"
