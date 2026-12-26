"""Conservation des chunks AIFF non audio lors de la réécriture calibrée.

libsndfile réécrit un AIFF avec seulement COMM + SSND (+ éventuellement
PEAK) : les marqueurs (MARK, utiles à Sampler pour les boucles), INST,
commentaires (COMT), disposition des canaux (CHAN), métadonnées Logic (ResU)…
étaient perdus. Ici, au mieux : on relit les chunks de la source et on
ajoute à la fin du fichier écrit ceux qui ne décrivent pas l'audio.

Non recopiés :
* COMM / SSND / FVER : décrivent l'audio, déjà écrits par libsndfile ;
* PEAK : pic du signal source, faux après gain ;
* LGWV : aperçu de forme d'onde de Logic, faux après gain (Logic le recalcule).

Source AIFC compressée (autre que PCM « NONE / sowt / twos / fl32 / fl64 »)
ou fichier écrit autre qu'AIFF/AIFC : rien n'est copié (pas d'erreur).
"""

from __future__ import annotations

import logging
import struct
from pathlib import Path
from typing import List, Optional, Tuple

log = logging.getLogger("suite.calibration")

SKIP_CHUNKS = {b"COMM", b"SSND", b"FVER", b"PEAK", b"LGWV"}
UNCOMPRESSED_AIFC = {b"NONE", b"sowt", b"twos", b"fl32", b"FL32", b"fl64", b"FL64", b"raw ", b"in24", b"in32"}


def read_chunks(path) -> Tuple[Optional[bytes], List[Tuple[bytes, bytes]]]:
    """(type de FORM, [(id, données)]) ; (None, []) si ce n'est pas un IFF AIFF/AIFC.

    Les données de SSND ne sont pas lues (seul l'id importe) : on saute.
    """
    out: List[Tuple[bytes, bytes]] = []
    with open(path, "rb") as fh:
        head = fh.read(12)
        if len(head) < 12 or head[:4] != b"FORM" or head[8:12] not in (b"AIFF", b"AIFC"):
            return None, []
        form_type = head[8:12]
        while True:
            hdr = fh.read(8)
            if len(hdr) < 8:
                break
            cid, size = hdr[:4], struct.unpack(">I", hdr[4:])[0]
            if cid == b"SSND":
                fh.seek(size + (size & 1), 1)
                out.append((cid, b""))
                continue
            data = fh.read(size)
            if len(data) < size:
                break   # fichier tronqué : on garde ce qui a été lu proprement
            if size & 1:
                fh.read(1)
            out.append((cid, data))
    return form_type, out


def _aifc_compression(chunks) -> Optional[bytes]:
    for cid, data in chunks:
        if cid == b"COMM" and len(data) >= 22:
            return data[18:22]
    return None


def copy_extra_chunks(src, dest) -> List[str]:
    """Ajoute à ``dest`` les chunks non audio de ``src``. Renvoie les ids copiés.

    Ne lève jamais : un échec laisse ``dest`` tel qu'écrit par libsndfile.
    """
    try:
        src_type, src_chunks = read_chunks(src)
        if src_type is None:
            return []
        if src_type == b"AIFC" and _aifc_compression(src_chunks) not in UNCOMPRESSED_AIFC:
            return []
        dest_type, dest_chunks = read_chunks(dest)
        if dest_type is None:
            return []
        present = {cid for cid, _ in dest_chunks}
        extra = [(cid, data) for cid, data in src_chunks
                 if cid not in SKIP_CHUNKS and cid not in present]
        if not extra:
            return []
        dest = Path(dest)
        with open(dest, "r+b") as fh:
            fh.seek(0, 2)
            end = fh.tell()
            if end & 1:   # le chunk précédent doit être aligné (octet de bourrage)
                fh.write(b"\x00")
            for cid, data in extra:
                fh.write(cid + struct.pack(">I", len(data)) + data)
                if len(data) & 1:
                    fh.write(b"\x00")
            total = fh.tell()
            fh.seek(4)
            fh.write(struct.pack(">I", total - 8))
        return [cid.decode("latin-1") for cid, _ in extra]
    except Exception as exc:  # pragma: no cover - au mieux
        log.warning("Chunks AIFF non recopiés (%s → %s) : %s", src, dest, exc)
        return []
