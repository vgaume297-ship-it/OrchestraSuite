"""Écriture des résultats OCR commune à la commande et au serveur."""

from __future__ import annotations

from itertools import count
from pathlib import Path
from tempfile import NamedTemporaryFile
import os


def write_text(directory: Path, stem: str, text: str) -> Path:
    """Publier un texte UTF-8 sans écraser un fichier d'une autre tâche ou d'un autre processus."""
    stem = Path(stem).name.encode("utf-8")[:175].decode("utf-8", "ignore").strip(" .") or "document"
    with NamedTemporaryFile(dir=directory, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        temp.write_text(text + "\n", encoding="utf-8")
        for number in count(1):
            suffix = "" if number == 1 else f" ({number})"
            target = directory / f"{stem}{suffix}.txt"
            try:
                os.link(temp, target)
            except FileExistsError:
                continue
            except OSError:
                # Volumes sans liens physiques. L'ouverture exclusive réserve le nom.
                try:
                    output = target.open("x", encoding="utf-8")
                except FileExistsError:
                    continue
                try:
                    with output:
                        output.write(text + "\n")
                except OSError:
                    target.unlink(missing_ok=True)
                    raise
            return target
    finally:
        temp.unlink(missing_ok=True)
