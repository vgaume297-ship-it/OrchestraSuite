"""Validation des noms de piste contre un catalogue d'articulations (mode 2).

Pour un fichier où l'utilisateur a DÉJÀ nommé ses pistes par articulation dans
Logic : on ne reclassifie rien, on vérifie seulement que chaque nom de piste
existe dans le catalogue (export texte/RTF du menu Logic, CSV ou JSON).

Ne vérifie PAS la cohérence durée/articulation déclarée : dans ce flux, la
durée MIDI reflète la valeur rythmique notée, pas le son du patch ; cette
vérification produisait des centaines de faux positifs et a été abandonnée.

Usage :
    python -m suite.articulations.validate_articulations fichier.mid --catalog catalogue.rtf
Code de sortie : 0 si tous les noms sont exacts, 1 sinon, 2 si lecture impossible.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from ..core.midi import MidiError, display_name, load_midi
from .naming import ARTICULATION_WORDS, normalize, split_track_name

BUNDLED_CATALOG = Path(__file__).with_name("catalogue_articulations_exemple.json")

# Seuils du rapprochement approximatif (volontairement stricts : « Viola »
# ne doit pas être rapproché de « Violins »).
TOKEN_RATIO_MIN = 0.80
NAME_RATIO_MIN = 0.85


# ---------------------------------------------------------------------------
# Lecture de catalogue (RTF / TXT / CSV / JSON)
# ---------------------------------------------------------------------------

_RTF_SKIP_DEST = {
    "fonttbl", "colortbl", "expandedcolortbl", "stylesheet", "info", "pict",
    "header", "footer", "headerl", "headerr", "footerl", "footerr", "listtable",
    "listoverridetable", "generator", "themedata", "colorschememapping",
    "latentstyles", "datastore", "xmlnstbl", "rsidtbl", "filetbl", "revtbl",
    "operator", "author", "title", "company", "creatim", "revtim",
}
_RTF_WORD = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?")


def strip_rtf(text: str) -> str:
    """Texte brut d'un document RTF.

    Gère les mots de contrôle, les destinations ignorées (tables de polices,
    couleurs, ``{\\*…}``), les échappements ``\\'hh`` (cp1252), ``\\uN``,
    ``\\\\ \\{ \\}``, les fins de ligne ``\\`` + retour et ``\\par``.
    """
    out: List[str] = []
    stack: List[tuple] = []
    skip = False
    uc = 1
    pending = 0  # caractères de repli à sauter après \uN
    i, n = 0, len(text)

    def emit(s: str) -> None:
        nonlocal pending
        if pending > 0:
            pending -= 1
            return
        if not skip:
            out.append(s)

    while i < n:
        c = text[i]
        if c == "{":
            stack.append((skip, uc))
            i += 1
            continue
        if c == "}":
            skip, uc = stack.pop() if stack else (False, 1)
            i += 1
            continue
        if c == "\\":
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt in ("\\", "{", "}"):
                emit(nxt)
                i += 2
                continue
            if nxt == "'":
                try:
                    emit(bytes([int(text[i + 2:i + 4], 16)]).decode("cp1252"))
                except (ValueError, UnicodeDecodeError):
                    pass
                i += 4
                continue
            if nxt in ("\r", "\n"):
                if not skip:
                    out.append("\n")
                i += 2
                continue
            if nxt == "*":
                skip = True
                i += 2
                continue
            if nxt == "~":
                emit(" ")
                i += 2
                continue
            if nxt == "_":
                emit("-")
                i += 2
                continue
            m = _RTF_WORD.match(text, i)
            if m:
                word, arg = m.group(1), m.group(2)
                i = m.end()
                if word in _RTF_SKIP_DEST:
                    skip = True
                elif word in ("par", "line", "row", "sect", "page"):
                    if not skip:
                        out.append("\n")
                elif word in ("tab", "cell"):
                    if not skip:
                        out.append("\t")
                elif word == "uc" and arg is not None:
                    uc = int(arg)
                elif word == "u" and arg is not None:
                    code = int(arg)
                    if code < 0:
                        code += 65536
                    if not skip:
                        out.append(chr(code))
                    pending = uc
                continue
            i += 2  # symbole de contrôle inconnu (\-, \|, …)
            continue
        if c in ("\r", "\n"):
            i += 1
            continue
        emit(c)
        i += 1
    return "".join(out)


def _is_articulation_phrase(text: str) -> bool:
    words = text.split()
    return bool(words) and all("".join(ch for ch in w.lower() if ch.isalpha()) in ARTICULATION_WORDS
                               for w in words)


def _clean_cell(cell: str) -> str:
    cell = cell.strip().strip('"').strip("'").strip()
    while cell.endswith("\\"):
        cell = cell[:-1].rstrip()
    return " ".join(cell.split())


def names_from_lines(lines: List[str]) -> List[str]:
    """Liste plate de noms exacts depuis des lignes de texte.

    Formats acceptés par ligne : un nom complet ; « Instrument: Art1, Art2 » ;
    CSV « Instrument;Art1;Art2 » (si les cellules suivantes sont toutes des
    articulations) ou une liste de noms séparés par ; , ou tabulation.
    """
    names: List[str] = []
    for raw in lines:
        line = _clean_cell(raw)
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            base, _, rest = line.partition(":")
            base = _clean_cell(base)
            arts = [_clean_cell(a) for a in re.split(r"[,;\t]", rest)]
            arts = [a for a in arts if a]
            if base:
                names.extend(f"{base} {a}" for a in arts) if arts else names.append(base)
            continue
        if re.search(r"[;\t,]", line):
            cells = [_clean_cell(c) for c in re.split(r"[;\t,]", line)]
            cells = [c for c in cells if c]
            if len(cells) > 1 and not _is_articulation_phrase(cells[0]) and all(
                    _is_articulation_phrase(c) for c in cells[1:]):
                names.extend(f"{cells[0]} {a}" for a in cells[1:])
            else:
                names.extend(cells)
            continue
        names.append(line)
    return dedupe(names)


def dedupe(names: List[str]) -> List[str]:
    """Supprime les doublons sans tenir compte de la casse (première graphie gardée)."""
    seen, out = set(), []
    for name in names:
        name = " ".join(str(name).split())
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            out.append(name)
    return out


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse_catalog(content: Union[str, bytes], filename: str = "") -> List[str]:
    """Catalogue (RTF, TXT, CSV ou JSON) -> liste plate de noms de piste exacts."""
    text = decode_text(content) if isinstance(content, bytes) else content
    stripped = text.lstrip()
    if stripped.startswith("{\\rtf"):
        return names_from_lines(strip_rtf(text).splitlines())
    if filename.lower().endswith(".json") or stripped[:1] in ("[", "{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Catalogue JSON invalide : {exc}") from exc
        return names_from_json(data)
    return names_from_lines(text.splitlines())


def names_from_json(data: Any) -> List[str]:
    if isinstance(data, dict) and isinstance(data.get("catalogue"), list):
        data = data["catalogue"]
    if isinstance(data, list):
        return dedupe([str(x) for x in data if isinstance(x, str) and x.strip()])
    if isinstance(data, dict):  # {"Violins": ["Legato", "Long"], "Piano": []}
        names: List[str] = []
        for base, arts in data.items():
            arts = [a for a in (arts or []) if isinstance(a, str) and a.strip()]
            names.extend(f"{base} {a}" for a in arts) if arts else names.append(str(base))
        return dedupe(names)
    raise ValueError("Catalogue JSON : liste de noms ou objet {instrument: [articulations]} attendu.")


def catalog_instruments(names: List[str]) -> Dict[str, List[str]]:
    """{base: [articulations]} déduit des noms plats (composites conservés)."""
    instruments: Dict[str, List[str]] = {}
    for name in names:
        base, art = split_track_name(name)
        arts = instruments.setdefault(base, [])
        if art and art.casefold() not in {a.casefold() for a in arts}:
            arts.append(art)
    return instruments


def load_bundled_catalog() -> List[str]:
    with open(BUNDLED_CATALOG, "r", encoding="utf-8") as fh:
        return names_from_json(json.load(fh))


def load_catalog(path: Union[str, Path]) -> List[str]:
    path = Path(path)
    return parse_catalog(path.read_bytes(), path.name)


# ---------------------------------------------------------------------------
# Rapprochement nom de piste <-> catalogue
# ---------------------------------------------------------------------------

@dataclass
class CatalogIndex:
    names: List[str]
    exact: set = field(default_factory=set)
    by_norm: Dict[str, str] = field(default_factory=dict)
    tokens: List[tuple] = field(default_factory=list)
    bases: Dict[str, tuple] = field(default_factory=dict)

    @classmethod
    def build(cls, names: List[str]) -> "CatalogIndex":
        idx = cls(names=list(names))
        for name in names:
            idx.exact.add(name)
            norm = normalize(name)
            idx.by_norm.setdefault(norm, name)
            idx.tokens.append((name, norm, norm.split()))
        for base, arts in catalog_instruments(names).items():
            idx.bases.setdefault(normalize(base), (base, arts))
        return idx


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def match_name(name: str, index: CatalogIndex) -> Dict[str, Any]:
    """Classe un nom : ``exact``, ``proche`` (suggestion) ou ``inconnu``."""
    if name in index.exact:
        return {"statut": "exact", "suggestion": None, "motif": None}
    norm = normalize(name)
    if norm in index.by_norm:
        return {"statut": "proche", "suggestion": index.by_norm[norm],
                "motif": "Diffère seulement par la casse, les accents ou la ponctuation."}
    tokens = norm.split()
    best, best_score = None, 0.0
    for cand, cand_norm, cand_tokens in index.tokens:
        if len(cand_tokens) != len(tokens):
            continue
        if any(_ratio(a, b) < TOKEN_RATIO_MIN for a, b in zip(tokens, cand_tokens)):
            continue
        score = _ratio(norm, cand_norm)
        if score >= NAME_RATIO_MIN and score > best_score:
            best, best_score = cand, score
    if best is not None:
        return {"statut": "proche", "suggestion": best,
                "motif": "Faute de frappe probable (nom très proche d'une entrée du catalogue)."}
    base, art = split_track_name(name)
    known = index.bases.get(normalize(base))
    if art and known:
        arts = ", ".join(known[1]) or "aucune"
        return {"statut": "inconnu", "suggestion": None,
                "motif": f"Instrument « {known[0]} » connu, mais articulation « {art} » absente du "
                         f"catalogue (disponibles : {arts})."}
    return {"statut": "inconnu", "suggestion": None,
            "motif": "Absent du catalogue (faute de frappe, encodage ou instrument hors catalogue)."}


def validate_track_names(raw_names: List[str], catalog: List[str]) -> Dict[str, Any]:
    """Rapport de validation pour une liste de noms de piste bruts."""
    index = CatalogIndex.build(catalog)
    tracks = []
    for i, raw in enumerate(raw_names):
        shown = display_name(raw)
        result = match_name(shown, index)
        tracks.append({
            "indice": i,
            "nom": shown,
            "nom_brut": raw,
            "encodage_repare": shown != raw,
            **result,
        })
    counts = {s: sum(1 for t in tracks if t["statut"] == s) for s in ("exact", "proche", "inconnu")}
    return {
        "nb_pistes": len(tracks),
        "nb_exact": counts["exact"],
        "nb_proche": counts["proche"],
        "nb_inconnu": counts["inconnu"],
        "nb_issues": counts["proche"] + counts["inconnu"],
        "catalogue_utilise": len(index.names),
        "pistes": tracks,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", help="Fichier MIDI (une piste par articulation)")
    p.add_argument("--catalog", help="Catalogue : .json, .rtf, .txt ou .csv (défaut : catalogue fourni)")
    p.add_argument("--json", action="store_true", help="Affiche le rapport complet en JSON")
    args = p.parse_args(argv)

    try:
        pm = load_midi(Path(args.input).read_bytes())
        catalog = load_catalog(args.catalog) if args.catalog else load_bundled_catalog()
    except (OSError, MidiError, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2

    report = validate_track_names([inst.name for inst in pm.instruments], catalog)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for t in report["pistes"]:
            if t["statut"] == "exact":
                continue
            line = f"[{t['statut'].upper()}] {t['nom']}"
            if t["suggestion"]:
                line += f" -> {t['suggestion']}"
            print(f"{line} : {t['motif']}")
        print(f"\n=== {report['nb_exact']} exact(s), {report['nb_proche']} proche(s), "
              f"{report['nb_inconnu']} inconnu(s) sur {report['nb_pistes']} piste(s) ===")
    return 1 if report["nb_issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
