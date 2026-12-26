"""Préférences persistantes de l'application (onglet Réglages).

Stockées dans ``data/preferences.json`` : ce fichier survit aux « nouvelles
sessions » (seuls les sous-dossiers de travail sont vidés au lancement).
Sections : general, llm, humanizer, articulations, calibration, ocr.
"""

from __future__ import annotations

import copy
import json
import logging
import re
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from fastapi import APIRouter, Body, HTTPException

from . import openrouter
from .files import atomic_output

log = logging.getLogger("suite.prefs")

DEFAULTS: Dict[str, Dict[str, Any]] = {
    "general": {
        "fresh_session": False,      # effacement au lancement uniquement sur demande
        "port": 8770,
        "open_browser": True,
        "theme": "",                 # "" = comme macOS, "light", "dark"
        "decimal": ",",              # séparateur décimal d'affichage
        "guides_open": False,        # guides dépliés à la première ouverture
    },
    "llm": {
        "url": openrouter.URL,
        "model": openrouter.MODEL,
        "timeout": 600,              # délai maximal d'une requête (s)
        "temperature": 0.25,
        "num_predict": 6144,
        "no_think": True,
        "features": {"humanizer_suggestions": True, "humanizer_curves": True, "articulations": True},
    },
    "humanizer": {},                 # {paramètre: valeur} remplaçant les défauts du moteur
    "articulations": {"reglages": {}, "role_profiles": {}},
    "calibration": {},               # Settings par défaut d'une nouvelle session
    "ocr": {"langs": ["fr-FR", "en-US"], "dpi": 300, "deskew": True, "clean": False, "bg": False,
            "force": False, "output": "single"},
}

# Validation minimale des sections à valeurs fixes (les autres sont validées par leur outil).
_GENERAL_TYPES = {"fresh_session": bool, "port": int, "open_browser": bool, "theme": str, "decimal": str, "guides_open": bool}
_LLM_TYPES = {"url": str, "model": str, "timeout": (int, float), "temperature": (int, float), "num_predict": int,
              "no_think": bool, "features": dict}
_OCR_TYPES = {"langs": list, "dpi": int, "deskew": bool, "clean": bool, "bg": bool, "force": bool, "output": str}


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("reglages", "role_profiles"):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


class PrefsStore:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.lock = threading.RLock()
        self.listeners: List[Callable[[str, dict], None]] = []
        self.data = self._load()

    def _load(self) -> Dict[str, Dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raw = {}
        except (OSError, ValueError):
            raw = {}
        data = copy.deepcopy(DEFAULTS)
        for section, values in raw.items():
            if section not in data or not isinstance(values, dict):
                continue
            for key, value in values.items():
                patch = {key: value}
                try:
                    _validate(section, patch)
                except (ValueError, TypeError, OverflowError):
                    log.warning("Préférence invalide ignorée dans la section %s.", section)
                    if section == "llm" and key == "url":
                        # Ne jamais envoyer une demande au fournisseur distant si
                        # l’utilisateur avait enregistré une autre adresse.
                        data["llm"]["url"] = "http://localhost:11434"
                    continue
                data[section] = _deep_merge(data[section], patch)
        return data

    def _save(self) -> None:
        with atomic_output(self.path) as tmp:
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2, allow_nan=False),
                           encoding="utf-8")

    def get(self, section: Optional[str] = None) -> Any:
        with self.lock:
            return copy.deepcopy(self.data if section is None else self.data[section])

    def update(self, section: str, patch: dict, replace: bool = False) -> dict:
        if section not in DEFAULTS:
            raise KeyError(section)
        _validate(section, patch)
        with self.lock:
            previous = self.data[section]
            self.data[section] = _deep_merge(DEFAULTS[section] if replace else previous, patch)
            try:
                self._save()
            except (OSError, ValueError, TypeError):
                self.data[section] = previous
                raise
            value = copy.deepcopy(self.data[section])
            for cb in self.listeners:
                try:
                    cb(section, value)
                except Exception:
                    log.exception("Application des préférences « %s » impossible", section)
            return value

    def reset(self, section: str) -> dict:
        return self.update(section, copy.deepcopy(DEFAULTS[section]), replace=True)

    def on_change(self, cb: Callable[[str, dict], None]) -> None:
        self.listeners.append(cb)


def _validate(section: str, patch: dict) -> None:
    if not isinstance(patch, dict):
        raise ValueError("Objet attendu.")
    encoded = json.dumps(patch, ensure_ascii=False, allow_nan=False)
    if "sk-or-" in encoded or re.search(r'"(?:api_key|key|token|password|secret)"\s*:', encoded, re.I):
        raise ValueError("Les identifiants doivent être enregistrés dans la section Assistant IA.")
    if section == "articulations" and any(k not in DEFAULTS[section] or not isinstance(v, dict)
                                           for k, v in patch.items()):
        raise ValueError("Profils de pistes ou réglages d’articulations invalides.")
    if section == "calibration":
        from ..calibration.settings import Settings, merge
        merge(Settings(), patch)
    if section == "humanizer":
        from ..humanizer.param_spec import PARAM_SPEC
        if any(k not in PARAM_SPEC for k in patch):
            raise ValueError("Réglage Humanizer inconnu.")
    types = {"general": _GENERAL_TYPES, "llm": _LLM_TYPES, "ocr": _OCR_TYPES}.get(section)
    if not types:
        return
    for k, v in patch.items():
        if k not in types:
            raise ValueError(f"Réglage inconnu : {section}.{k}")
        if isinstance(v, bool) and types[k] is not bool:
            raise ValueError(f"{section}.{k} : nombre attendu.")
        if not isinstance(v, types[k]):
            raise ValueError(f"{section}.{k} : valeur invalide.")
    if section == "general":
        if "port" in patch and not 1024 <= patch["port"] <= 65535:
            raise ValueError("Port entre 1024 et 65535.")
        if patch.get("theme") not in (None, "", "light", "dark"):
            raise ValueError("Thème : automatique, clair ou sombre.")
        if patch.get("decimal") not in (None, ",", "."):
            raise ValueError("Séparateur décimal : virgule ou point.")
    if section == "llm":
        if "url" in patch:
            openrouter.validate_endpoint(patch["url"])
        if "model" in patch and (not patch["model"].strip() or len(patch["model"]) > 180
                                 or not patch["model"].isprintable()):
            raise ValueError("Le nom du modèle est invalide.")
        if any(k not in DEFAULTS["llm"]["features"] or type(v) is not bool
               for k, v in patch.get("features", {}).items()):
            raise ValueError("Option de l’assistant invalide.")
        if "timeout" in patch and not 10 <= patch["timeout"] <= 3600:
            raise ValueError("Délai entre 10 et 3600 s.")
        if "temperature" in patch and not 0 <= patch["temperature"] <= 2:
            raise ValueError("Température entre 0 et 2.")
        if "num_predict" in patch and not 256 <= patch["num_predict"] <= 32768:
            raise ValueError("Longueur de réponse entre 256 et 32768 jetons.")
    if section == "ocr":
        if "dpi" in patch and not 72 <= patch["dpi"] <= 600:
            raise ValueError("Résolution entre 72 et 600 DPI.")
        if "output" in patch and patch["output"] not in ("merge", "single"):
            raise ValueError("Format de sortie OCR inconnu.")
        if any(not isinstance(lang, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{2,36}", lang)
               for lang in patch.get("langs", [])):
            raise ValueError("Langue OCR invalide.")


_STORE: Optional[PrefsStore] = None


def init_store(path: Path) -> PrefsStore:
    global _STORE
    _STORE = PrefsStore(path)
    return _STORE


def get_store() -> Optional[PrefsStore]:
    """Magasin de l'application en cours (None dans les tests d'un seul routeur)."""
    return _STORE


def read_file_prefs(path: Path) -> Dict[str, Dict[str, Any]]:
    """Lecture seule, sans serveur (utilisé par run.py avant le démarrage)."""
    return PrefsStore(path).get()


def create_router(store: PrefsStore) -> APIRouter:
    router = APIRouter(prefix="/api/prefs", tags=["preferences"])

    @router.get("")
    def all_prefs() -> dict:
        return {"prefs": store.get(), "defaults": copy.deepcopy(DEFAULTS)}

    @router.put("/{section}")
    def put_section(section: str, body: dict = Body(default={}), replace: bool = False) -> dict:
        if section not in DEFAULTS:
            raise HTTPException(404, f"Section inconnue : {section}")
        try:
            return {"section": section, "values": store.update(section, body, replace=replace)}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(507, "Impossible d’enregistrer les préférences sur le disque.") from exc

    @router.delete("/{section}")
    def reset_section(section: str) -> dict:
        if section not in DEFAULTS:
            raise HTTPException(404, f"Section inconnue : {section}")
        return {"section": section, "values": store.reset(section)}

    return router
