"""Générer les liens du wiki vers les fonctions de chaque moteur et de l’interface."""

from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/wiki/index-code.md"
SECTIONS = {
    "core": "Application et services communs",
    "articulations": "Articulations",
    "humanizer": "Humanizer",
    "calibration": "Niveaux",
    "sendcal": "Réverbération",
    "stagecal": "Stage Calibrator",
    "tonalmatch": "TonalMatch",
    "ocr": "OCR de PDF",
    "web": "Interface web",
}


def signature(func, names):
    args = func.args
    positional = [*args.posonlyargs, *args.args]
    required = len(positional) - len(args.defaults)
    params = []
    for index, param in enumerate(positional):
        params.append(param.arg + ("=…" if index >= required else ""))
        if index + 1 == len(args.posonlyargs):
            params.append("/")
    if args.vararg:
        params.append("*" + args.vararg.arg)
    elif args.kwonlyargs:
        params.append("*")
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        params.append(arg.arg + ("=…" if default is not None else ""))
    if args.kwarg:
        params.append("**" + args.kwarg.arg)
    prefix = "async " if isinstance(func, ast.AsyncFunctionDef) else ""
    return prefix + ".".join(names) + "(" + ", ".join(params) + ")"


def http_route(func, prefix):
    for decorator in func.decorator_list:
        if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
            continue
        method = decorator.func.attr.upper()
        if method not in {"GET", "POST", "PUT", "DELETE", "PATCH"} or not decorator.args:
            continue
        if any(kw.arg == "include_in_schema" and not kw.value.value for kw in decorator.keywords):
            continue
        return f"{method} {prefix}{decorator.args[0].value}"
    return ""


def python_functions(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    prefix = next((kw.value.value for call in ast.walk(tree) if isinstance(call, ast.Call)
                   and isinstance(call.func, ast.Name) and call.func.id == "APIRouter"
                   for kw in call.keywords if kw.arg == "prefix"), "")

    def collect(node, scope=()):
        for child in ast.iter_child_nodes(node):
            names = scope
            if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names = scope + (child.name,)
                if not isinstance(child, ast.ClassDef):
                    yield signature(child, names), child.lineno, http_route(child, prefix)
            yield from collect(child, names)

    return list(collect(tree))


def collect_all():
    files = [ROOT / "run.py", *sorted((ROOT / "suite").rglob("*.py"))]
    items = {f.relative_to(ROOT).as_posix(): python_functions(f) for f in files}
    scripts = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "web/js").rglob("*.js"))
    js = subprocess.check_output(["node", "scripts/fonctions.js", *scripts], cwd=ROOT, text=True, encoding="utf-8")
    return {**items, **json.loads(js)}


def section(path: str) -> str:
    if path.startswith("web/"):
        return "web"
    name = path.split("/")[1] if "/" in path else "core"
    return name if name in SECTIONS else "core"


def render(items):
    counts = {suffix: sum(len(v) for f, v in items.items() if f.endswith(suffix)) for suffix in [".py", ".js"]}
    lines = [
        "# Index du code", "", "[Retour au wiki](README.md)", "",
        f"Cet index relie **{counts['.py']} fonctions Python** et **{counts['.js']} fonctions JavaScript** "
        "à leur définition. Ouvrez un fichier pour parcourir ses symboles dans l’ordre du code.", "",
        "Il couvre le lanceur, les moteurs et les modules de l’interface. Les tests, les scripts de maintenance, "
        "les lambdas et les rappels anonymes restent dans leurs fichiers respectifs.", "",
        "Dans les signatures, `=…` indique une valeur par défaut et `async` une fonction asynchrone. "
        "En Python, les arguments avant `/` sont positionnels et ceux après `*` doivent être nommés. "
        "Un lien HTTP mène au [contrat des requêtes](api.md).", "",
        "Pour actualiser les liens, exécutez `npm ci --ignore-scripts` puis `python3 scripts/inventaire.py`.", "",
    ]
    for key, title in SECTIONS.items():
        lines.extend([f"## {title}", ""])
        for path, functions in items.items():
            if section(path) != key or not functions:
                continue
            lines += ["<details>", f"<summary><code>{path}</code> · {len(functions)}</summary>", "",
                      f"[Ouvrir le fichier](../../{path})", ""]
            for name, lineno, route in functions:
                operation = f" · [`{route}`](api.md)" if route else ""
                lines.append(f"- [`{name}`](../../{path}#L{lineno}){operation}")
            lines += ["", "</details>", ""]
    print(f"Python {counts['.py']} · JavaScript {counts['.js']}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Signaler un index périmé sans le modifier.")
    args = parser.parse_args()
    content = render(collect_all())
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != content:
            sys.exit("Index périmé. Exécutez python3 scripts/inventaire.py.")
    else:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
