"""Chargement de weights.json et conversion poids → gain dB (étape 2).

Convention retenue : gain_db = 10 * log10(poids) — échelle de PUissance,
même convention que le solveur de TuttiMatch (calibrate.py : « x = facteur
de puissance ; gain amplitude dB = 10*log10(x) »). Un ratio de force comme
« 2 flûtes = 1 hautbois » correspond alors à +3 dB, pas +6 dB. C'est une
hypothèse validée à l'oreille, pas un fait tiré du texte source : elle est
isolée ici pour pouvoir être basculée en une ligne.
"""

from __future__ import annotations

import json
import math
import re
import os
from dataclasses import dataclass
from typing import Optional

from .instrument_map import FAMILY_NEUTRAL, FAMILY_SPECIAL, FAMILY_TABLE, match_instrument

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEIGHTS_PATH = os.path.join(BASE_DIR, "data", "weights.json")

TABLES = {"forte": "korsakov_forte", "piano": "korsakov_piano"}
DEFAULT_TABLE = "forte"
DEFAULT_WEIGHT = 1.0

_cache = {"path": None, "mtime": None, "data": None}


@dataclass(frozen=True)
class WeightResult:
    """Poids résolu pour une piste — tout ce dont l'UI et le rapport ont besoin."""

    key: Optional[str]
    source: str                 # korsakov_forte | korsakov_piano | korsakov_special_cases | missing_instruments
    weight: float
    gain_db: float
    estimate: bool              # poids estimé (korsakov_special_cases)
    neutral: bool               # hors table → 1.0
    family: str                 # table | special | neutral
    label: str
    reason: str
    basis: str = ""             # justification textuelle du poids (JSON), pour l'infobulle
    table: str = DEFAULT_TABLE


class WeightsError(RuntimeError):
    """weights.json absent ou illisible — message prêt à être affiché."""


def load_weights(path=None):
    """weights.json rechargé automatiquement si le fichier change sur disque.

    Toute erreur de lecture lève WeightsError (et non OSError/JSONDecodeError)
    : l'app doit pouvoir remonter « data/weights.json illisible » plutôt que
    de planter en 500 silencieux ou, pire, de retirer chaque fichier de la
    liste un par un sans message.
    """
    path = path or WEIGHTS_PATH
    try:
        mtime = os.path.getmtime(path)
        if _cache["data"] is not None and _cache["path"] == path and _cache["mtime"] == mtime:
            return _cache["data"]
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        raise WeightsError(f"data/weights.json illisible : {exc}") from exc
    except ValueError as exc:  # JSONDecodeError en est un
        raise WeightsError(f"data/weights.json mal formé : {exc}") from exc
    if not isinstance(data, dict):
        raise WeightsError("data/weights.json : structure inattendue (objet attendu)")
    _cache.update(path=path, mtime=mtime, data=data)
    return data


def weight_to_db(weight):
    """Poids relatif → gain dB (puissance). 1.0 → 0 dB, 0.5 → -3.01 dB."""
    return 10.0 * math.log10(max(float(weight), 1e-9))


def _mentions(note, key):
    """Vrai si la note cite la clé comme mot entier (« clarinet » ≠ « clarinette »)."""
    return bool(key) and re.search(rf"(?<![\w]){re.escape(key)}(?![\w])", note or "") is not None


def special_weight(entry):
    """Poids d'un cas spécial : ``weight_estimate`` (format actuel de weights.json),
    ou ``weight_forte`` (ancien format OrchestraCal). None si l'entrée n'est pas un poids."""
    if not isinstance(entry, dict):
        return None
    for field in ("weight_estimate", "weight_forte"):
        value = entry.get(field)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
    return None


def _raw_weight(data, match, table):
    """(poids, source, basis) pour un Match, selon la table choisie."""
    if match.family == FAMILY_SPECIAL:
        entry = data.get("korsakov_special_cases", {}).get(match.key)
        if not isinstance(entry, dict):   # `_note`, `vocal_system_caveat`…
            entry = {}
        if str(table) == "piano":
            # weight_piano n'est rempli QUE si une source piano existe —
            # à défaut, repli honnête sur le neutre (korsakov_piano = tout à
            # 1.0) plutôt que weight_forte, qui serait silencieusement faux.
            if entry.get("weight_piano") is not None:
                basis = entry.get("basis_piano") or entry.get("basis", "")
                return float(entry["weight_piano"]), "korsakov_special_cases", str(basis)
            default = data.get("missing_instruments", {}).get("default_weight", DEFAULT_WEIGHT)
            note = data.get("missing_instruments", {}).get("note", "")
            return float(default), "missing_instruments", str(note)
        weight = special_weight(entry)
        if weight is None:
            weight = DEFAULT_WEIGHT
        return float(weight), "korsakov_special_cases", str(entry.get("basis", ""))

    if match.family == FAMILY_TABLE:
        table_name = TABLES.get(table, TABLES[DEFAULT_TABLE])
        entry = data.get(table_name, {})
        weight = entry.get(match.key, DEFAULT_WEIGHT)
        # `_note` est une note GÉNÉRALE de la table (elle parle de
        # strings_section_full) : ne la coller comme « basis » que si elle
        # mentionne réellement la clé résolue, sinon l'infobulle affirme
        # n'importe quoi pour trompette/cor/clarinette.
        note = str(entry.get("_note", "")) if isinstance(entry, dict) else ""
        basis = note if _mentions(note, match.key) else ""
        return float(weight), table_name, basis

    default = data.get("missing_instruments", {}).get("default_weight", DEFAULT_WEIGHT)
    note = data.get("missing_instruments", {}).get("note", "")
    return float(default), "missing_instruments", str(note)


def resolve(label, table=DEFAULT_TABLE, path=None):
    """Nom de fichier → WeightResult (poids, gain dB, source, libellé)."""
    data = load_weights(path)
    match = match_instrument(label)
    weight, source, basis = _raw_weight(data, match, table)
    neutral = match.family == FAMILY_NEUTRAL
    return WeightResult(
        key=match.key,
        source=source,
        weight=weight,
        gain_db=weight_to_db(weight),
        estimate=match.family == FAMILY_SPECIAL,
        neutral=neutral,
        family=match.family,
        label=match.label,
        reason=match.reason,
        basis=basis,
        table=table,
    )


def to_dict(res):
    return {
        "key": res.key,
        "source": res.source,
        "weight": res.weight,
        "gain_db": res.gain_db,
        "estimate": res.estimate,
        "neutral": res.neutral,
        "family": res.family,
        "label": res.label,
        "reason": res.reason,
        "basis": res.basis,
        "table": res.table,
    }


def summary(path=None):
    """Résumé de weights.json pour l'UI : tables forte/piano + cas estimés.

    Chaque entrée : clé, poids, gain dB (λ = 1), drapeau « estimate »,
    justification (``basis``). Les notes (`_note`, `vocal_system_caveat`…) ne
    sont pas des poids et sont exclues.
    """
    data = load_weights(path)

    def entries_for(table_name):
        out = []
        for key, value in (data.get(table_name) or {}).items():
            if key.startswith("_") or not isinstance(value, (int, float)):
                continue
            note = str((data.get(table_name) or {}).get("_note", ""))
            out.append({"key": key, "weight": float(value), "gain_db": round(weight_to_db(value), 2),
                        "estimate": False, "basis": note if _mentions(note, key) else ""})
        return out

    special = []
    for key, entry in (data.get("korsakov_special_cases") or {}).items():
        w_forte = special_weight(entry)
        if w_forte is None:  # notes (`_note`, `vocal_system_caveat`…), pas des poids
            continue
        w_piano = entry.get("weight_piano")
        special.append({
            "key": key,
            "weight": w_forte,
            "gain_db": round(weight_to_db(w_forte), 2),
            "weight_piano": None if w_piano is None else float(w_piano),
            "gain_db_piano": round(weight_to_db(w_piano if w_piano is not None else DEFAULT_WEIGHT), 2),
            "estimate": True,
            "basis": str(entry.get("basis", "")),
        })
    missing = data.get("missing_instruments") or {}
    meta = data.get("meta") or {}
    return {
        "meta": {k: meta.get(k) for k in ("description", "reference_unit", "important", "regle_de_base", "caveats")
                 if meta.get(k)},
        "convention": "gain_db = λ · 10 · log10(poids) (échelle de puissance)",
        "forte": entries_for(TABLES["forte"]),
        "piano": entries_for(TABLES["piano"]),
        "special": special,
        "neutral": {"weight": float(missing.get("default_weight", DEFAULT_WEIGHT)), "gain_db": 0.0,
                    "policy": str(missing.get("policy", ""))},
    }
