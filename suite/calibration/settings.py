"""Paramètres de calibration : valeurs par défaut, bornes, validation, description UI.

Une seule source de vérité pour l'API (validation), l'UI (``GET /spec``) et
les rapports (le *snapshot* des paramètres utilisés est un ``Settings``).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from typing import Any, Dict, List, Optional

from . import step2 as s2
from .step1 import TARGET_TRUE_PEAK_DB

MODES = ("reference", "mean", "fixed")
TABLE_CHOICES = ("forte", "piano")


@dataclass(frozen=True)
class Settings:
    mode: str = "reference"
    reference: Optional[str] = None       # id de fichier (mode « reference »)
    fixed_lufs: float = -22.0
    skip_ms: int = 0
    step2: bool = True
    table: str = "forte"
    lam: float = s2.DEFAULT_LAMBDA
    lam_estimate: float = s2.DEFAULT_LAMBDA
    perc_offset: bool = False
    perc_offset_db: float = s2.DEFAULT_PERC_OFFSET_DB
    crest_comp: bool = False
    crest_comp_amount: float = s2.DEFAULT_CREST_COMP_AMOUNT
    max_target_drop: float = s2.MAX_TARGET_DROP_DB
    true_peak_limit: float = TARGET_TRUE_PEAK_DB

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# (clé, type, min, max, pas, libellé, explication)
SPEC: List[Dict[str, Any]] = [
    {"key": "mode", "type": "enum", "choices": [
        {"value": "reference", "label": "Aligner sur la référence"},
        {"value": "mean", "label": "Médiane du groupe"},
        {"value": "fixed", "label": "Valeur fixe (LUFS)"}],
     "label": "Cible LUFS de l'étape 1",
     "help": "Alignez le niveau intégré sur une référence, sur la médiane des pistes ou sur une valeur fixe."},
    {"key": "reference", "type": "file_id", "nullable": True,
     "label": "Fichier de référence",
     "help": "Sans sélection, la première piste par ordre alphabétique sert de référence."},
    {"key": "fixed_lufs", "type": "number", "min": -70.0, "max": 0.0, "step": 0.1, "unit": "LUFS",
     "label": "LUFS fixe",
     "help": "Niveau intégré commun en mode « Valeur fixe »."},
    {"key": "skip_ms", "type": "integer", "min": 0, "max": 5000, "step": 10, "unit": "ms",
     "label": "Ignorer le transitoire",
     "help": "Ignore ce début de piste pour la mesure LUFS si au moins 50 ms de signal restent disponibles. La "
             "mesure de crête couvre tout le fichier."},
    {"key": "step2", "type": "boolean",
     "label": "Étape 2 — équilibre orchestral",
     "help": "Ajoute une correction par instrument au gain d’alignement. Décochez cette option pour ignorer "
             "les poids et la correction des percussions."},
    {"key": "table", "type": "enum", "choices": [
        {"value": "forte", "label": "Forte — ratios Korsakov en tutti"},
        {"value": "piano", "label": "Piano — vents à égalité"}],
     "label": "Table de poids",
     "help": "Utilisez « Forte » pour pondérer les instruments en tutti ou « Piano » pour donner le même poids "
             "aux vents."},
    {"key": "lam", "type": "number", "min": s2.LAMBDA_MIN, "max": s2.LAMBDA_MAX, "step": 0.05,
     "label": "Intensité des poids documentés (λ)",
     "help": "À 1, le gain calculé à partir du poids s’applique intégralement. À 0, seuls les poids estimés et "
             "les corrections supplémentaires peuvent agir."},
    {"key": "lam_estimate", "type": "number", "min": s2.LAMBDA_MIN, "max": s2.LAMBDA_MAX,
     "step": 0.05,
     "label": "Intensité des poids estimés (λ)",
     "help": "Règle séparément l’influence des poids estimés. À 0, les instruments concernés gardent leur "
             "niveau d’alignement avant les corrections supplémentaires."},
    {"key": "perc_offset", "type": "boolean",
     "label": "Atténuer les percussions",
     "help": "Réduit le niveau des percussions concernées, dont les timbales, les cymbales et la grosse "
             "caisse. Le célesta et le vibraphone gardent leur réglage."},
    {"key": "perc_offset_db", "type": "number", "min": s2.PERC_OFFSET_MIN, "max": s2.PERC_OFFSET_MAX,
     "step": 0.5, "unit": "dB",
     "label": "Correction des percussions",
     "help": "Réduction ajoutée une seule fois à chaque percussion concernée lorsque l’option est active."},
    {"key": "crest_comp", "type": "boolean",
     "label": "Compenser les attaques (articulations courtes)",
     "help": "Réduit le gain des pistes dont les attaques dépassent celles de la référence à niveau intégré "
             "égal."},
    {"key": "crest_comp_amount", "type": "number", "min": s2.CREST_COMP_AMOUNT_MIN,
     "max": s2.CREST_COMP_AMOUNT_MAX, "step": 5, "unit": "%",
     "label": "Part de la crête compensée",
     "help": "À 50 %, la correction retire la moitié de l’excès de crête par rapport à la référence, avec un "
             "maximum de 6 dB."},
    {"key": "max_target_drop", "type": "number", "min": s2.TARGET_DROP_MIN, "max": s2.TARGET_DROP_MAX,
     "step": 0.5, "unit": "dB",
     "label": "Recul max de la cible",
     "help": "Limite la baisse commune du niveau cible. Au-delà, seules les pistes qui dépassent le plafond de "
             "crête sont atténuées."},
    {"key": "true_peak_limit", "type": "number", "min": s2.TRUE_PEAK_LIMIT_MIN,
     "max": s2.TRUE_PEAK_LIMIT_MAX, "step": 0.1, "unit": "dBTP",
     "label": "Limite de True Peak",
     "help": "Plafond de crête interéchantillon par fichier. Le gain est réduit si nécessaire."},
]

DEFAULTS = Settings()
for _item in SPEC:
    _item["default"] = getattr(DEFAULTS, _item["key"])
_BY_KEY = {item["key"]: item for item in SPEC}


class SettingsError(ValueError):
    """Valeur de paramètre refusée — message en français, prêt à afficher."""


def _number(key: str, raw: Any) -> float:
    if isinstance(raw, bool):
        raise SettingsError(f"« {_BY_KEY[key]['label']} » : nombre attendu.")
    label = _BY_KEY[key]["label"]
    try:
        value = float(str(raw).strip().replace("−", "-").replace(",", ".")) if isinstance(raw, str) \
            else float(raw)
    except (TypeError, ValueError):
        raise SettingsError(f"« {label} » : nombre attendu (reçu {raw!r}).") from None
    if not math.isfinite(value):
        raise SettingsError(f"« {label} » : valeur non finie refusée.")
    item = _BY_KEY[key]
    lo, hi = item["min"], item["max"]
    if value < lo - 1e-9 or value > hi + 1e-9:
        unit = f" {item['unit']}" if item.get("unit") else ""
        raise SettingsError(f"« {item['label']} » doit être compris entre {lo:g} et {hi:g}{unit} (reçu {value:g}).")
    return value


def _boolean(key: str, raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)) and raw in (0, 1):
        return bool(raw)
    s = str(raw).strip().lower()
    if s in {"1", "true", "yes", "on", "oui"}:
        return True
    if s in {"0", "false", "no", "off", "non"}:
        return False
    raise SettingsError(f"« {_BY_KEY[key]['label']} » : oui/non attendu (reçu {raw!r}).")


def merge(base: Settings, raw: Optional[Dict[str, Any]]) -> Settings:
    """Applique les champs présents (non None) de ``raw`` sur ``base``.

    Lève SettingsError (message français) sur toute valeur invalide : rien
    n'est appliqué partiellement. Les clés inconnues sont refusées.
    """
    if not raw:
        return base
    changes: Dict[str, Any] = {}
    for key, value in raw.items():
        if key not in _BY_KEY:
            raise SettingsError(f"Paramètre inconnu : « {key} ».")
        if value is None and key != "reference":
            continue
        item = _BY_KEY[key]
        if item["type"] == "enum":
            allowed = [c["value"] for c in item["choices"]]
            if value not in allowed:
                raise SettingsError(f"« {item['label']} » : valeur {value!r} inconnue (attendu : {', '.join(allowed)}).")
            changes[key] = value
        elif item["type"] == "boolean":
            changes[key] = _boolean(key, value)
        elif item["type"] == "integer":
            v = _number(key, value)
            if abs(v - round(v)) > 1e-9:
                raise SettingsError(f"« {item['label']} » : nombre entier attendu (reçu {v:g}).")
            changes[key] = int(round(v))
        elif item["type"] == "number":
            changes[key] = _number(key, value)
        elif item["type"] == "file_id":
            changes[key] = None if value in (None, "") else str(value)
    return replace(base, **changes)


def spec() -> List[Dict[str, Any]]:
    return [dict(item) for item in SPEC]
