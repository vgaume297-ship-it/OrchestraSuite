"""Contrôler les sources visibles par Git et préparer une archive sans données de session."""

from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ROOT_FILES = {
    ".gitignore", ".gitattributes", "README.md", "CONTRIBUTING.md", "SECURITY.md",
    "THIRD_PARTY_NOTICES.md", "CHANGELOG.md", "LICENSE", "LICENSE.md",
    "run.py", "Orchestra Suite.command", "pyproject.toml", "requirements.txt",
    "package.json", "package-lock.json", "eslint.config.js",
}
ASSETS = {
    "suite/articulations/catalogue_articulations_exemple.json",
    "suite/articulations/exemple_dispatch_articulation.json",
    "suite/calibration/data/weights.json",
    "suite/stagecal/data/stage_layouts.json",
    "suite/stagecal/exemples/profils.json",
    "suite/stagecal/exemples/projet_exemple.json",
}
EXTENSIONS = {"suite": {".py"}, "tests": {".py", ".js"}, "scripts": {".py", ".js"},
              "web": {".js", ".css", ".svg", ".html"}, "docs": {".md"}}
REQUIRED = ASSETS | (ROOT_FILES - {"LICENSE", "LICENSE.md"}) | {
    ".github/workflows/tests.yml", "docs/wiki/README.md", "docs/wiki/index-code.md",
    "web/index.html", "web/js/theme.js", "web/swagger.html", "web/js/swagger.js", "suite/__init__.py",
}
PRIVATE = re.compile(rb"sk-or-[A-Za-z0-9_-]{20,}|-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|"
                     rb"gh[pousr]_[A-Za-z0-9]{28,}|/(?:Users|home)/[^/\s]+/")


def allowed(name: str) -> bool:
    if name in ROOT_FILES or name in ASSETS or name == ".github/workflows/tests.yml":
        return True
    p = Path(name)
    return (len(p.parts) > 1 and not any(part.startswith(".") for part in p.parts)
            and p.suffix in EXTENSIONS.get(p.parts[0], set()))


def sources():
    base = subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=ROOT, text=True)
    if Path(base.strip()).resolve() != ROOT:
        sys.exit("Initialisez Git à la racine d’Orchestra Suite.")
    raw = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT)
    names = {os.fsdecode(name) for name in raw.split(b"\0") if name}
    missing = REQUIRED - names
    if missing:
        sys.exit("Fichiers absents ou ignorés par Git\n" + "\n".join(sorted(missing)))
    files = {}
    for name in sorted(names):
        path = ROOT / name
        if not allowed(name) or not path.is_file() or path.resolve() != path:
            sys.exit(f"Chemin à vérifier avant distribution — {name}")
        content = path.read_bytes()
        if b"\0" in content or PRIVATE.search(content):
            sys.exit(f"Contenu privé ou binaire à examiner dans {name}")
        files[name] = content
    return files


def package(files, version: str) -> Path:
    prefix = f"OrchestraSuite-{version}"
    path = ROOT / "dist" / (prefix + ".zip")
    path.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp) / path.name
        with ZipFile(target, "w") as archive:
            for name, content in files.items():
                entry = ZipInfo(f"{prefix}/{name}", date_time=(2020, 1, 1, 0, 0, 0))
                entry.create_system = 3
                entry.external_attr = (0o100755 if name.endswith(".command") else 0o100644) << 16
                archive.writestr(entry, content, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(target) as archive:
            if len(archive.namelist()) != len(files) or any(
                archive.read(f"{prefix}/{name}") != value for name, value in files.items()
            ):
                sys.exit("La copie des sources ne correspond pas à l’original.")
        target.replace(path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Contrôler le contenu sans produire le ZIP.")
    args = parser.parse_args()
    files = sources()
    print(f"{len(files)} fichiers contrôlés.")
    if not args.check:
        version = re.search(rb'__version__ = "([0-9.]+)"', files["suite/__init__.py"])[1].decode()
        path = package(files, version)
        print(path.relative_to(ROOT))
        print("SHA-256", hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
