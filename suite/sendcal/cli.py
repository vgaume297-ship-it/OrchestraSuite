"""Interface en ligne de commande de SendCal."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from ..core.files import atomic_output, validate_outputs
from .core import AnalysisError, LinearityError, analyze_pair, parse_db
from .report import (
    ALERT_DEFAULT_DB,
    BASE_ENERGY,
    BASE_K,
    apply_base,
    build_target,
    enrich,
    to_csv,
    to_json,
)

HELP = """\
SendCal — mesurer les envois vers le bus de réverbération

  python -m suite.sendcal --pair NOM W0 W1 S1 [--anchor] [--linearity NOM W2 S2]
                          [--target dB] [--out resultats.csv] [--json resultats.json]

  --pair NOM W0 W1 S1   nom, export à 0 dB, export à S1 dB, valeur S1 (ex. −15).
                        Répéter pour chaque instrument.
  --anchor              prend la paire précédente comme référence. La cible
                        est la médiane des rapports des pistes de référence.
  --linearity NOM W2 S2 vérifie la cohérence du rapport avec un 3ᵉ export à S2 dB.
                        La tolérance est de 1 dB.
  --target dB           fixe la cible manuellement.
  --base k|energy       énergie brute (energy, par défaut) ou pondérée K (k).
  --alert-threshold dB  signale les écarts supérieurs au seuil (3 dB par défaut).
  --out FILE.csv        export CSV (point-virgule, UTF-8).
  --json FILE.json      export JSON détaillé.
  -h, --help            affiche cette aide.

Les recommandations sont à appliquer dans votre logiciel de mixage.
"""


def _fnum(text):
    """-15, « −15 », -15,5 → float ; lève ArgumentTypeError sinon."""
    try:
        return parse_db(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"valeur numérique invalide : {text!r}") from exc


def parse(argv):
    """Analyse manuelle : --anchor porte sur le --pair qui précède, et les valeurs
    de send commencent souvent par « - », ce que argparse confondrait avec des options."""
    spec = {"pairs": [], "linearities": {}, "out": None, "json": None, "target": None,
            "base": BASE_ENERGY, "alert_threshold": ALERT_DEFAULT_DB}
    i, n = 0, len(argv)
    while i < n:
        tok = argv[i]
        if tok in ("-h", "--help"):
            return None
        if tok == "--pair":
            try:
                name, w0, w1, s1 = argv[i + 1:i + 5]
                s1_val = _fnum(s1)
                if not name or not w0 or not w1:
                    raise ValueError("valeurs vides")
            except (ValueError, argparse.ArgumentTypeError) as exc:
                print(f"✗ --pair attend 4 valeurs : NOM W0 W1 S1 ({exc})", file=sys.stderr)
                sys.exit(2)
            spec["pairs"].append({"name": name, "w0": w0, "w1": w1, "s1": s1_val,
                                  "anchor": False, "w2": None, "s2": None})
            i += 5
        elif tok == "--anchor":
            if not spec["pairs"]:
                print("✗ --anchor doit suivre un --pair", file=sys.stderr)
                sys.exit(2)
            spec["pairs"][-1]["anchor"] = True
            i += 1
        elif tok == "--linearity":
            try:
                name, w2, s2 = argv[i + 1:i + 4]
                s2_val = _fnum(s2)
            except (ValueError, argparse.ArgumentTypeError) as exc:
                print(f"✗ --linearity attend 3 valeurs : NOM W2 S2 ({exc})", file=sys.stderr)
                sys.exit(2)
            spec["linearities"][name] = (w2, s2_val)
            i += 4
        elif tok == "--out":
            if i + 1 >= n:
                print("✗ --out a besoin d'un fichier", file=sys.stderr)
                sys.exit(2)
            spec["out"] = argv[i + 1]
            i += 2
        elif tok == "--json":
            if i + 1 >= n:
                print("✗ --json a besoin d'un fichier", file=sys.stderr)
                sys.exit(2)
            spec["json"] = argv[i + 1]
            i += 2
        elif tok == "--target":
            if i + 1 >= n:
                print("✗ --target a besoin d'une valeur en dB", file=sys.stderr)
                sys.exit(2)
            try:
                spec["target"] = _fnum(argv[i + 1])
            except argparse.ArgumentTypeError as exc:
                print(f"✗ --target : {exc}", file=sys.stderr)
                sys.exit(2)
            i += 2
        elif tok == "--base":
            if i + 1 >= n:
                print("✗ --base attend 'k' ou 'energy'", file=sys.stderr)
                sys.exit(2)
            val = argv[i + 1].lower()
            if val in ("k", "bs.1770", "ponderee", "pondérée"):
                spec["base"] = BASE_K
            elif val in ("energy", "energie", "énergie", "brut", "brute"):
                spec["base"] = BASE_ENERGY
            else:
                print(f"✗ --base inconnue : {argv[i + 1]} (k ou energy)", file=sys.stderr)
                sys.exit(2)
            i += 2
        elif tok in ("--alert-threshold", "--seuil-alerte"):
            if i + 1 >= n:
                print(f"✗ {tok} a besoin d'une valeur en dB", file=sys.stderr)
                sys.exit(2)
            try:
                spec["alert_threshold"] = abs(_fnum(argv[i + 1]))
            except argparse.ArgumentTypeError as exc:
                print(f"✗ {tok} : {exc}", file=sys.stderr)
                sys.exit(2)
            i += 2
        else:
            print(f"✗ option inconnue : {tok}\n\n{HELP}", file=sys.stderr)
            sys.exit(2)
    if not spec["pairs"]:
        print(f"✗ aucun --pair donné\n\n{HELP}", file=sys.stderr)
        sys.exit(2)
    return spec


def _fmt(value, digits=2, signed=False):
    if value is None or (isinstance(value, float) and value != value):
        return "—"
    return f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"


def print_table(results, target, anchors):
    cols = [("INSTRUMENT", 22), ("r (K)", 8), ("r (brut)", 9), ("SEND", 7),
            ("ρ actuel", 9), ("RECO ± inc.", 19), ("ÉCART", 9),
            ("APPLICAB.", 13), ("ALERTE", 12)]
    line = "  ".join(h.ljust(w) for h, w in cols)
    print(line)
    print("-" * len(line))
    for res in results:
        reco = res.get("send_reco")
        appl = res.get("send_applicable")
        if reco is None:
            reco_txt = "—"
        else:
            unc = res.get("uncertainty", 1.0)
            if appl is not None and abs(appl - reco) > 1e-9:
                reco_txt = f"{reco:+.1f}→{appl:+.1f} ± {unc:.1f}"
            else:
                reco_txt = f"{reco:+.1f} ± {unc:.1f}"
        ecart = res.get("ecart")
        ecart_txt = "—" if ecart is None else f"{ecart:+.1f}"
        if res.get("alerte"):
            ecart_txt = "⚠ " + ecart_txt
        alerte = "⚠ à corriger" if res.get("alerte") else "—"
        ancre = " ★" if res.get("name") in anchors else ""
        print(f"{(res.get('name', '') + ancre)[:22].ljust(22)}  "
              f"{_fmt(res.get('r_k'), 2, True).rjust(8)}  "
              f"{_fmt(res.get('r_energy'), 2, True).rjust(9)}  "
              f"{_fmt(res.get('s1'), 1, True).rjust(7)}  "
              f"{_fmt(res.get('rho_used'), 1, True).rjust(9)}  "
              f"{reco_txt.rjust(19)}  {ecart_txt.rjust(9)}  "
              f"{str(res.get('applicabilite', '—'))[:13].ljust(13)}  {alerte}")
    print()

    base_label = {"energy": "énergie brute", "k": "pondérée K"}.get(
        results[0].get("base_r", "energy"), "?")
    seuil = results[0].get("seuil_alerte", ALERT_DEFAULT_DB)
    src = {"manuel": "cible saisie à la main", "ancres": "médiane des ancres"}.get(
        (target or {}).get("source"), "aucune cible")
    if target and target.get("value") is not None:
        std = target.get("std")
        print(f"Cible ρ = {_fmt(target['value'], 2, True)} dB  ({src}, "
              f"n = {target['n']}, σ = {_fmt(std, 2)} dB, "
              f"incertitude ± {target['uncertainty']:.1f} dB)")
    else:
        print("Cible ρ : aucune — cocher un instrument avec --anchor ou donner --target")
    print(f"Base du r : {base_label} · seuil d'alerte : {seuil:g} dB "
          f"(écart = send_reco − send actuel ; négatif = baisser le send)")
    print()

    for res in results:
        for w in res.get("warnings", []):
            print(f"  ⚠ {res.get('name')} : {w}")
        lin = res.get("linearity")
        if lin:
            etat = "OK" if lin["ok"] else "ÉCART"
            print(f"  ⌁ {res.get('name')} : linéarité {etat} — r(W0/W1) = "
                  f"{_fmt(res.get('r_k'), 2, True)} dB vs r(W0/W2 à {lin['s2']:+g} dB) = "
                  f"{_fmt(lin['r2_k'], 2, True)} dB (Δ = {lin['delta_k']:+.2f} dB)")
        for note in res.get("notes", []):
            print(f"  ℹ {res.get('name')} : {note}")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (len(argv) == 1 and argv[0] in ("-h", "--help")):
        print(HELP)
        return 0
    spec = parse(argv)
    if spec is None:
        print(HELP)
        return 0
    sources = [p[key] for p in spec["pairs"] for key in ("w0", "w1", "w2")]
    sources.extend(w2 for w2, _ in spec["linearities"].values())
    try:
        validate_outputs(sources, [spec["out"], spec["json"]])
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    names = {p["name"] for p in spec["pairs"]}
    for orphan in sorted(set(spec["linearities"]) - names):
        print(f"⚠ --linearity « {orphan} » : aucun --pair de ce nom, ignoré", file=sys.stderr)

    results, failures = [], 0
    for p in spec["pairs"]:
        w2, s2 = spec["linearities"].get(p["name"], (p["w2"], p["s2"]))
        try:
            res = analyze_pair(p["w0"], p["w1"], p["s1"], name=p["name"],
                               w2_path=w2, s2=s2)
        except LinearityError as exc:
            try:
                res = analyze_pair(p["w0"], p["w1"], p["s1"], name=p["name"])
                res["warnings"].append(
                    f"3ᵉ export ignoré ({os.path.basename(w2)}) : {exc}")
            except AnalysisError as inner:
                failures += 1
                print(f"✗ {p['name']} : {inner}", file=sys.stderr)
                continue
        except AnalysisError as exc:
            failures += 1
            print(f"✗ {p['name']} : {exc}", file=sys.stderr)
            continue
        res["anchor"] = p["anchor"]
        results.append(res)

    if not results:
        print("✗ aucun instrument analysé", file=sys.stderr)
        return 1

    anchors = {res["name"] for res in results if res.get("anchor")}
    apply_base(results, spec["base"])
    target = build_target(results, anchors, manual=spec["target"])
    enrich(results, target, base=spec["base"],
           alert_threshold=spec["alert_threshold"])

    print()
    print_table(results, target, anchors)

    for key, label, render in (("out", "CSV", to_csv), ("json", "JSON", to_json)):
        if not spec[key]:
            continue
        try:
            with atomic_output(Path(spec[key])) as destination:
                destination.write_bytes(render(results, target, anchors))
            print(f"{label} enregistré dans {spec[key]}")
        except OSError as exc:
            print(f"Enregistrement du {label} impossible. {exc}", file=sys.stderr)
            return 1
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
