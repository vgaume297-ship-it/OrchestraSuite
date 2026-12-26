"""Rapports dérivés d'un *snapshot* de calibration (jamais de l'état courant).

Toutes les fonctions reçoivent le ``Calibration`` figé au moment de la
calibration : les paramètres affichés dans calibration.json / DAW_LOGIC.txt /
rapport.csv sont donc ceux qui ont réellement servi, même si l'utilisateur a
bougé un curseur depuis. Seul l'état « muet » est lu en direct (c'est une
action postérieure à la calibration, qui ne change aucun gain).
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Dict, Iterable, List, Optional

from ..core.files import csv_cell

from . import step2
from . import weights as wtable

TOOL_NAME = "Orchestra Suite — Niveaux et équilibre orchestral"


def r2(value: Optional[float]) -> Optional[float]:
    return None if value is None else round(float(value), 2)


def report_rows(cal, muted: Iterable[str] = ()) -> List[Dict[str, Any]]:
    """Une ligne par piste du snapshot (pistes en échec comprises, ``ok`` = False)."""
    muted = set(muted)
    rows = []
    for t in cal.tracks:
        w = t["weight"]
        total = t["gain_total_db"]
        rows.append({
            "id": t["id"],
            "articulation": t["label"],
            "name": t["name"],
            "file": t["download_name"],
            "ok": t["ok"],
            "error": t["error"],
            "lufs_before": r2(t["lufs"]),
            "lufs_after": r2(t["lufs_after"]),
            "peak_before": r2(t["peak"]),
            "peak_after": r2(t["peak_after"]),
            "fallback": t["fallback"],
            "gain_db": r2(total),
            "gain1_db": r2(t["gain1_db"]),
            "gain2_db": r2(t["gain2_db"]),
            "gain_total_db": r2(total),
            "daw_gain_db": r2(total),
            "peak_limited": t["peak_limited"],
            "crest_db": r2(t.get("crest_db")),
            "crest_ref_db": r2(t.get("crest_ref_db")),
            "crest_comp_db": r2(t.get("crest_comp_db")),
            "crest_comp_limited": t.get("crest_comp_limited"),
            "muted": t["id"] in muted,
            "weight_key": w["key"] or "—",
            "weight_source": w["source"],
            "weight": w["weight"],
            "weight_label": w["label"],
            "weight_reason": w["reason"],
            "estimate": w["estimate"],
            "neutral": w["neutral"],
            "weight_basis": w["basis"],
            "output_format": t["output_format"],
            "chunks_copied": list(t["chunks_copied"]),
        })
    return rows


def _action(g: float) -> str:
    if abs(g) < 0.05:
        return "ne rien faire (0 dB)"
    value = f"{abs(g):.2f}".replace(".", ",")
    return f"baisser de {value} dB" if g < 0 else f"monter de {value} dB"


def daw_rows(cal) -> List[Dict[str, Any]]:
    """Réglage DAW (Logic) : gain TOTAL par piste."""
    rows = []
    for t in cal.tracks:
        g = round(t["gain_total_db"], 2)
        w = t["weight"]
        rows.append({
            "id": t["id"],
            "file": t["label"],
            "name": t["name"],
            "gain_db": g,
            "gain1_db": round(t["gain1_db"], 2),
            "gain2_db": round(t["gain2_db"], 2),
            "weight_key": w["key"] or "—",
            "weight_label": w["label"],
            "estimate": bool(w["estimate"]),
            "action": _action(g),
            "logic_path": "Plug-in Gain (Utility → Gain) de la piste" if abs(g) >= 0.05 else "—",
            "logic_value": f"{g:+.2f}" if abs(g) >= 0.05 else "0.00",
            "crest_comp_db": (round(t["crest_comp_db"], 2)
                              if t.get("crest_comp_db") is not None else None),
            "crest_comp_limited": t.get("crest_comp_limited"),
            "file_written": t["ok"],
        })
    return rows


def calibration_summary(cal) -> Dict[str, Any]:
    s = cal.settings
    return {
        "version": cal.version,
        "created_at": cal.created_at,
        "settings": s.to_dict(),
        "target_step1": r2(cal.target_step1),
        "target": r2(cal.target),
        "target_drop_db": r2(cal.target_drop_db),
        "drop_limited": cal.drop_limited,
        "true_peak_limit_db": s.true_peak_limit,
        "reference": cal.reference_id,
        "reference_label": cal.reference_label,
        "clamped": list(cal.clamped),
        "counts": dict(cal.counts),
        "tracks": len(cal.tracks),
        "written": sum(1 for t in cal.tracks if t["ok"]),
        "failures": [dict(f) for f in cal.failures],
        "complete": not cal.failures,
    }


def daw_text(cal) -> str:
    s = cal.settings
    table_name = wtable.TABLES.get(s.table, s.table)
    mode_txt = {"reference": f"référence ({cal.reference_label or '—'})",
                "mean": "médiane du groupe", "fixed": f"valeur fixe ({s.fixed_lufs:g} LUFS)"}[s.mode]
    def pistes(n):
        return f"{n} piste" + ("s" if n > 1 else "")

    lines = [
        "Orchestra Suite — Corrections de niveau dans Logic Pro",
        "=" * 56,
        "",
        f"Cible initiale           {cal.target_step1:.2f} LUFS ({mode_txt})",
        f"Cible finale             {cal.target:.2f} LUFS",
        f"Début exclu du calcul    {s.skip_ms} ms (niveau intégré uniquement)",
        f"Limite de True Peak      {s.true_peak_limit:.1f} dBTP",
        "Équilibre orchestral     " + (table_name if s.step2 else "désactivé"),
    ]
    if s.step2:
        lines.append(
            f"Poids documentés × {s.lam:.2f}  ·  Poids estimés × {s.lam_estimate:.2f}"
            f"  ·  Recul maximal de la cible de {s.max_target_drop:.1f} dB"
        )
        if s.perc_offset:
            lines.append(
                f"Correction des percussions de {s.perc_offset_db:+g} dB incluse dans ET2 "
                "(hors célesta et vibraphone)."
            )
    if s.crest_comp:
        n_comp = sum(1 for t in cal.tracks if abs(t.get("crest_comp_db") or 0.0) > 1e-9)
        lines.append(f"Compensation des attaques appliquée sur {pistes(n_comp)}.")
        n_limited = sum(1 for t in cal.tracks if t.get("crest_comp_limited"))
        if n_limited:
            lines.append(f"Cumul percussions et attaques limité à {step2.PERC_OFFSET_MIN:g} dB sur {pistes(n_limited)}.")
    if cal.target_drop_db > 1e-9:
        lines.append(f"La cible commune a été abaissée de {cal.target_drop_db:.2f} dB pour respecter la limite de crête.")
    if cal.clamped:
        lines.append(f"Le gain ET1 a été réduit séparément sur {pistes(len(cal.clamped))} pour préserver la marge de crête.")
    if cal.failures:
        lines.append(f"Échecs d’écriture en fin de rapport ({len(cal.failures)}).")
    comp_col = bool(s.crest_comp)
    lines += [
        "",
        "Application aux pistes originales",
        "",
        "1. Insérez un module Gain à 0 dB sur la piste (Audio FX → Utility → Gain).",
        "2. Réglez ce module sur la valeur TOTAL de la ligne correspondante.",
        "3. Si vous modifiez un gain existant, ajoutez TOTAL à sa valeur actuelle.",
        "   Exemple avec un gain de −5 dB et une correction de +2 dB, le résultat est −3 dB.",
        "",
        "Les fichiers calibrés du ZIP intègrent déjà cette correction. Appliquez-la une seule fois.",
        "",
        (f"{'PISTE':<44} {'ET1':>7} {'ET2':>7} {'CRÊTE':>7} {'TOTAL':>9}  ACTION"
         if comp_col else f"{'PISTE':<44} {'ET1':>7} {'ET2':>7} {'TOTAL':>9}  ACTION"),
        "-" * (104 if comp_col else 96),
    ]
    for row in daw_rows(cal):
        note = "" if row["file_written"] else "  (échec d’écriture du fichier calibré)"
        if row.get("crest_comp_limited"):
            note += f"  (cumul limité à {step2.PERC_OFFSET_MIN:g} dB)"
        crest = f"{(row['crest_comp_db'] or 0.0):>+7.2f} " if comp_col else ""
        lines.append(
            f"{row['file']:<44} {row['gain1_db']:>+7.2f} {row['gain2_db']:>+7.2f} {crest}"
            f"{row['gain_db']:>+9.2f}  {row['action']}{note}"
        )
    lines += [
        "",
        "Lecture du tableau en dB",
        "  ET1     Alignement sur le niveau intégré en LUFS",
        "  ET2     Pondération par instrument et éventuelle correction des percussions",
    ]
    if comp_col:
        lines.append("  CRÊTE   Atténuation des attaques par rapport à la référence, limitée à 6 dB")
    lines += ["  TOTAL   Somme des corrections, calculée avant arrondi", ""]
    if cal.failures:
        lines += ["Fichiers en échec"]
        lines += [f"  - {f['name']} : {f['error']}" for f in cal.failures]
        lines.append("")
    return "\n".join(lines)


CSV_FIELDS = [
    "articulation", "file", "gain_db", "daw_utility_gain_db", "lufs_target",
    "lufs_target_step1", "lufs_before", "lufs_after", "peak_before", "peak_after",
    "weight_key", "weight_source", "weight", "weight_estimate",
    "gain_step1_db", "gain_step2_db", "gain_total_db", "peak_limited", "muted", "status",
    "crest_db", "crest_ref_db", "crest_comp_db", "crest_comp_limited",
]


def report_csv(cal, muted: Iterable[str] = ()) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
    writer.writeheader()
    for r in report_rows(cal, muted):
        writer.writerow({
            "articulation": csv_cell(r["articulation"]),
            "file": csv_cell(r["file"]),
            "gain_db": r["gain_db"],
            "daw_utility_gain_db": r["daw_gain_db"],
            "lufs_target": r2(cal.target),
            "lufs_target_step1": r2(cal.target_step1),
            "lufs_before": r["lufs_before"],
            "lufs_after": r["lufs_after"],
            "peak_before": r["peak_before"],
            "peak_after": r["peak_after"],
            "weight_key": r["weight_key"],
            "weight_source": r["weight_source"],
            "weight": r["weight"],
            "weight_estimate": "estimate" if r["estimate"] else "",
            "gain_step1_db": r["gain1_db"],
            "gain_step2_db": r["gain2_db"],
            "gain_total_db": r["gain_total_db"],
            "peak_limited": "true" if r["peak_limited"] else "",
            "muted": "true" if r["muted"] else "",
            "status": "ok" if r["ok"] else f"échec : {r['error']}",
            "crest_db": r["crest_db"],
            "crest_ref_db": r["crest_ref_db"],
            "crest_comp_db": r["crest_comp_db"],
            "crest_comp_limited": "true" if r.get("crest_comp_limited") else "",
        })
    return buf.getvalue()


def calibration_json(cal, muted: Iterable[str] = (), tutti: Optional[Dict[str, Any]] = None) -> str:
    s = cal.settings
    rows = report_rows(cal, muted)
    meta = {
        "tool": TOOL_NAME,
        "settings": s.to_dict(),
        "target_lufs": r2(cal.target),
        "target_step1_lufs": r2(cal.target_step1),
        "target_drop_db": r2(cal.target_drop_db),
        "max_target_drop_db": s.max_target_drop,
        "target_drop_note": (
            "cible étape 1 réduite d'un montant commun pour garder les ratios "
            "Korsakov sous la limite de True Peak" if cal.target_drop_db > 1e-9 else None
        ),
        "mode": s.mode,
        "reference": cal.reference_label,
        "skip_ms": s.skip_ms,
        "true_peak_limit_db": s.true_peak_limit,
        "step2": {
            "enabled": s.step2,
            "table": wtable.TABLES.get(s.table, s.table),
            "convention_db": "gain_db = lambda * 10 * log10(weight)  (échelle de puissance)",
            "lambda": s.lam,
            "lambda_estimate": s.lam_estimate,
            "perc_offset": s.perc_offset,
            "perc_offset_db": s.perc_offset_db,
        },
        "crest_comp": {
            "enabled": s.crest_comp,
            "amount": s.crest_comp_amount,
            "max_db": step2.CREST_COMP_MAX_DB,
            "crest_ref_db": next((r["crest_ref_db"] for r in rows
                                  if r["crest_ref_db"] is not None), None),
        },
        "tutti": tutti,
        "tracks": [
            {
                "id": r["id"],
                "articulation": csv_cell(r["articulation"]),
                "file": r["file"] if r["ok"] else None,
                "status": "ok" if r["ok"] else "échec",
                "error": r["error"],
                "weight_key": r["weight_key"],
                "weight_source": r["weight_source"],
                "weight": r["weight"],
                "weight_estimate": r["estimate"],
                "weight_reason": r["weight_reason"],
                "lufs_before": r["lufs_before"],
                "lufs_after": r["lufs_after"],
                "peak_before": r["peak_before"],
                "peak_after": r["peak_after"],
                "gain_step1_db": r["gain1_db"],
                "gain_step2_db": r["gain2_db"],
                "gain_total_db": r["gain_total_db"],
                "peak_limited": r["peak_limited"],
                "crest_db": r["crest_db"],
                "crest_ref_db": r["crest_ref_db"],
                "crest_comp_db": r["crest_comp_db"],
                "crest_comp_limited": r.get("crest_comp_limited"),
                "muted": r["muted"],
            }
            for r in rows
        ],
        # compat Balance : gain total par articulation (libellés rendus uniques)
        "gains_db": {r["articulation"]: r["gain_total_db"] for r in rows},
        "gains_db_by_id": {r["id"]: r["gain_total_db"] for r in rows},
        "failures": [dict(f) for f in cal.failures],
        "daw": daw_rows(cal),
    }
    return json.dumps(meta, indent=2, ensure_ascii=False)
