"""Gestion sûre des fichiers déposés : noms nettoyés, limites de taille, dossiers de travail."""

from __future__ import annotations

import os
import re
import shutil
import sys
import tempfile
import unicodedata
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, Iterator

from fastapi import HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

_UNSAFE = re.compile(r"[^\w .,()+\-−–'&#@]", re.UNICODE)
CHUNK = 1024 * 1024


def safe_filename(name: str | None, default: str = "fichier") -> str:
    """Retourne un nom de fichier sans composant de chemin ni caractère dangereux.

    Les accents et le signe moins typographique (« − », utilisé dans les noms
    d'export Logic « X − 15 dB ») sont conservés.
    """
    raw = unicodedata.normalize("NFC", (name or "").replace("\\", "/"))
    base = raw.rsplit("/", 1)[-1].strip()
    base = _UNSAFE.sub("_", base).strip(" .")
    if not base or base in {".", ".."}:
        return default
    if len(base.encode("utf-8")) <= 200:
        return base
    # Réserver de la place aux suffixes des exports sans couper l’extension.
    suffix = Path(base).suffix
    if len(suffix.encode("utf-8")) > 24:
        suffix = ""
    size = 200 - len(suffix.encode("utf-8"))
    return base.encode("utf-8")[:size].decode("utf-8", "ignore").rstrip(" .") + suffix


def validate_outputs(inputs: Iterable, outputs: Iterable) -> None:
    """Refuser avant l'écriture qu'une sortie désigne une source ou une autre sortie."""
    names, files = set(), set()

    def register(path: Path) -> bool:
        name = os.path.normcase(str(path.resolve()))
        if os.name == "posix" and sys.platform == "darwin":
            name = unicodedata.normalize("NFC", name).casefold()
        if name in names:
            return False
        names.add(name)
        if path.exists():
            st = path.stat()
            key = st.st_dev, st.st_ino
            if key in files:
                return False
            files.add(key)
        return True

    for source in inputs:
        if source is not None:
            register(Path(source))
    for target in outputs:
        if target is not None:
            dest = Path(target)
            if dest.is_symlink() or (dest.exists() and not dest.is_file()) or not register(dest):
                raise ValueError(f"Choisissez un fichier de sortie distinct pour « {dest} ».")


@contextmanager
def atomic_output(target: Path) -> Iterator[Path]:
    """Créer un fichier temporaire privé et ne remplacer la destination qu’en cas de succès."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".tmp-", suffix=target.suffix)
    os.close(fd)
    tmp = Path(name)
    try:
        yield tmp
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def csv_cell(value):
    """Conserver les nombres signés et traiter les noms de pistes comme du texte."""
    if isinstance(value, str):
        stripped = value.lstrip()
        if stripped.startswith(("=", "+", "-", "@")) and not re.fullmatch(r"[+-]?[0-9]+(?:[.,][0-9]+)?", stripped):
            return "'" + value
    return value


def check_extension(name: str, allowed: Iterable[str]) -> str:
    ext = Path(name).suffix.lower()
    allowed = tuple(allowed)
    if ext not in allowed:
        raise HTTPException(415, f"« {name} » : format non pris en charge (attendu : {', '.join(allowed)}).")
    return ext


async def read_upload(upload: UploadFile, max_bytes: int) -> bytes:
    """Lit un fichier déposé en mémoire en refusant au-delà de ``max_bytes``."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                413, f"« {upload.filename} » dépasse la taille maximale ({max_bytes // (1024 * 1024)} Mo)."
            )
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(400, f"« {upload.filename} » est vide.")
    return data


async def save_upload(upload: UploadFile, dest_dir: Path, max_bytes: int, name: str | None = None) -> Path:
    """Écrit un fichier déposé dans ``dest_dir`` (en flux, sans tout charger en mémoire)."""
    target = dest_dir / safe_filename(name or upload.filename)

    def copy_limited() -> Path:
        total = 0
        with atomic_output(target) as tmp, tmp.open("wb") as fh:
            for chunk in iter(lambda: upload.file.read(CHUNK), b""):
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(
                        413, f"« {upload.filename} » dépasse la taille maximale ({max_bytes // (1024 * 1024)} Mo)."
                    )
                fh.write(chunk)
            if total == 0:
                raise HTTPException(400, f"« {upload.filename} » est vide.")
        return target

    return await run_in_threadpool(copy_limited)


def resolve_inside(base: Path, name: str) -> Path:
    """Résout ``name`` dans ``base`` et refuse toute sortie du dossier (path traversal)."""
    base = base.resolve()
    candidate = (base / safe_filename(name)).resolve()
    if candidate.parent != base:
        raise HTTPException(400, "Nom de fichier invalide.")
    return candidate


def clear_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
