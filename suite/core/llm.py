"""Assistant partagé OpenRouter ou Ollama."""

from __future__ import annotations

import json
import logging
import os
import re
import time
import threading
import urllib.error
import urllib.request
from contextvars import ContextVar
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from . import openrouter

log = logging.getLogger("suite.llm")

MODEL = os.environ.get("SUITE_LLM_MODEL") or os.environ.get("HUMANIZER_MODEL") or openrouter.MODEL
OLLAMA_URL = (os.environ.get("SUITE_OLLAMA_URL") or os.environ.get("HUMANIZER_OLLAMA_URL")
              or openrouter.URL).rstrip("/")
NUM_PREDICT = 6144
DEFAULT_TIMEOUT_S = 600
MAX_TIMEOUT_S = 600          # plafond réglable (onglet Réglages)
TEMPERATURE: Optional[float] = None   # remplace la température des appels si réglée
NO_THINK = True              # réflexion du modèle coupée (paramètre « think » d'Ollama)
THINK_BUDGET_FACTOR = 3      # réflexion active : num_predict multiplié (elle compte dans la limite)
FEATURES: Dict[str, bool] = {"humanizer_suggestions": True, "humanizer_curves": True, "articulations": True}


def configure(cfg: Dict[str, Any]) -> None:
    """Applique la section « llm » des préférences (appelé au démarrage et à chaque modification)."""
    global MODEL, OLLAMA_URL, MAX_TIMEOUT_S, TEMPERATURE, NUM_PREDICT, NO_THINK
    if cfg.get("model"):
        MODEL = str(cfg["model"])
    if cfg.get("url"):
        OLLAMA_URL = openrouter.validate_endpoint(str(cfg["url"]))
    if cfg.get("timeout"):
        MAX_TIMEOUT_S = int(cfg["timeout"])
    if cfg.get("temperature") is not None:
        TEMPERATURE = float(cfg["temperature"])
    if cfg.get("num_predict"):
        NUM_PREDICT = int(cfg["num_predict"])
    if cfg.get("no_think") is not None:
        NO_THINK = bool(cfg["no_think"])
    FEATURES.update({k: bool(v) for k, v in (cfg.get("features") or {}).items()})
    _status_cache.update(t=0.0, value=None)


def feature_enabled(name: str) -> bool:
    return FEATURES.get(name, True)


HEALTH_TIMEOUT_S = 3
_STATUS_TTL_S = 10.0
_status_cache: dict[str, Any] = {"t": 0.0, "value": None}
_call = threading.local()  # statistiques propres au traitement en cours


class LlmError(RuntimeError):
    pass


def strip_think(text: str) -> str:
    """Retire les blocs de réflexion <think>…</think> de certains modèles."""
    return re.sub(r"<think>.*?(?:</think>|$)", "", text or "", flags=re.DOTALL | re.IGNORECASE).strip()


def extract_json(text: str) -> Optional[dict]:
    """Extrait le premier objet JSON d'une réponse (tolère ```json et texte autour)."""
    text = strip_think(text)
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.MULTILINE)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


language = ContextVar("language", default="fr")


def _english_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Localiser le texte sans modifier les clés du protocole ni le message utilisateur."""
    instruction = (
        "Write all analysis, explanations, suggestion names, descriptions and point justifications "
        "in English, even when examples are in French. Preserve JSON keys, enum values, instrument "
        "and track identifiers exactly. Follow the requested response format."
    )
    if messages and messages[0].get("role") == "system":
        system = {**messages[0], "content": messages[0]["content"] + "\n" + instruction}
        return [system, *messages[1:]]
    return [{"role": "system", "content": instruction}, *messages]


def chat(
    messages: list[dict[str, str]],
    timeout: int = DEFAULT_TIMEOUT_S,
    temperature: float = 0.25,
    json_format: bool = True,
    model: Optional[str] = None,
) -> tuple[str, Optional[str]]:
    """Appeler le fournisseur choisi et renvoyer le contenu et le motif d’arrêt."""
    _call.tokens = None
    if language.get() == "en":
        messages = _english_messages(messages)
    endpoint = openrouter.validate_endpoint(OLLAMA_URL)
    selected = model or MODEL
    timeout = min(timeout, MAX_TIMEOUT_S)
    if endpoint == openrouter.URL:
        try:
            content, reason, tokens = openrouter.complete(
                messages, selected, TEMPERATURE if TEMPERATURE is not None else temperature,
                NUM_PREDICT, json_format, timeout)
        except openrouter.RouterError as exc:
            raise LlmError(str(exc)) from exc
        _call.tokens = tokens
        return content, reason
    payload: Dict[str, Any] = {
        "model": selected,
        "messages": messages,
        "stream": False,
        "options": {"temperature": TEMPERATURE if TEMPERATURE is not None else temperature,
                    "num_predict": NUM_PREDICT if NO_THINK else NUM_PREDICT * THINK_BUDGET_FACTOR},
        # Toujours explicite : sans ce paramètre, les modèles « à réflexion » (Qwen 3,
        # Gemma 4…) réfléchissent par défaut, et le préfixe /no_think est ignoré.
        "think": not NO_THINK,
    }
    if json_format:
        payload["format"] = "json"
    req = urllib.request.Request(
        f"{endpoint}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.monotonic()
    try:
        with _local_open(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise LlmError(f"Ollama a refusé la requête ({exc.code}) : {detail}") from exc
    except urllib.error.URLError as exc:
        raise LlmError(f"Ollama injoignable ({OLLAMA_URL}) : {exc.reason}") from exc
    except (TimeoutError, OSError) as exc:
        raise LlmError(f"Ollama ne répond pas : {exc}") from exc
    except (ValueError, UnicodeError) as exc:
        raise LlmError("Ollama a envoyé une réponse illisible.") from exc
    message = data.get("message") if isinstance(data, dict) else None
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        raise LlmError("Réponse Ollama incomplète.")
    _call.tokens = data.get("eval_count")
    log.info("Appel %s · %.1f s · %s jetons · %s",
             payload["model"], time.monotonic() - t0, data.get("eval_count"),
             data.get("done_reason"))
    return message.get("content", ""), data.get("done_reason")


def _local_open(request, timeout):
    """Les demandes locales ne passent ni par un proxy ni par une redirection."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), openrouter.NoRedirect())
    return opener.open(request, timeout=timeout)


def alive(timeout: int = HEALTH_TIMEOUT_S) -> tuple[bool, list[str]]:
    try:
        with _local_open(f"{OLLAMA_URL}/api/tags", timeout=timeout) as resp:
            raw = json.loads(resp.read()).get("models")
            if not isinstance(raw, list):
                return False, []
            models = [m["name"] for m in raw if isinstance(m, dict) and isinstance(m.get("name"), str)]
        return True, models
    except Exception:
        return False, []


def status(force: bool = False) -> dict[str, Any]:
    """Vérification de la connexion, sans génération, en cache durant dix secondes."""
    now = time.monotonic()
    if not force and _status_cache["value"] is not None and now - _status_cache["t"] < _STATUS_TTL_S:
        return _status_cache["value"]
    if OLLAMA_URL == openrouter.URL:
        error = ""
        try:
            openrouter.request("/key")
        except openrouter.RouterError as exc:
            error = str(exc)
        value = {"ok": not error, "url": openrouter.URL, "model": MODEL, "error": error,
                 "model_available": not error and MODEL == openrouter.MODEL}
        _status_cache.update(t=now, value=value)
        return value
    ok, models = alive()
    value = {"ok": ok, "model": MODEL, "url": OLLAMA_URL,
             "model_available": ok and any(m == MODEL or m.startswith(MODEL + ":") for m in models)}
    _status_cache.update(t=now, value=value)
    return value


def create_router() -> APIRouter:
    router = APIRouter(prefix="/api/llm", tags=["llm"])

    @router.get("/status")
    def llm_status(refresh: bool = False) -> dict:
        # Une simple visite de l’accueil ne contacte aucun service distant.
        if not refresh and OLLAMA_URL == openrouter.URL and _status_cache["value"] is None:
            return {"ok": False, "checked": False, "configured": bool(openrouter.key()),
                    "url": OLLAMA_URL, "model": MODEL, "model_available": False,
                    "features": dict(FEATURES)}
        current = status(force=True) if refresh else _status_cache["value"] or status()
        return {**current, "checked": True, "features": dict(FEATURES)}

    @router.put("/key")
    def update_key(body: dict, request: Request) -> dict:
        if request.headers.get("origin") != str(request.base_url).rstrip("/") or request.url.hostname not in ("127.0.0.1", "localhost"):
            raise HTTPException(403, "Utilisez l’interface locale.")
        if not isinstance(body.get("key"), str):
            raise HTTPException(422, "Clé requise.")
        try:
            openrouter.save_key(body["key"].strip())
        except (openrouter.RouterError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        except OSError:
            raise HTTPException(500, "Impossible d’enregistrer la clé sur cet ordinateur.") from None
        _status_cache.update(t=0, value=None)
        return {"ok": True}

    @router.get("/models")
    def models() -> dict:
        """Modèle OpenRouter configuré ou modèles installés dans Ollama."""
        if OLLAMA_URL == openrouter.URL:
            return {"ok": True, "models": [{"name": openrouter.MODEL}], "current": MODEL}
        try:
            with _local_open(f"{OLLAMA_URL}/api/tags", timeout=HEALTH_TIMEOUT_S) as resp:
                raw = json.loads(resp.read()).get("models", [])
        except Exception as exc:
            return {"ok": False, "models": [], "error": f"Ollama injoignable ({OLLAMA_URL}) : {exc}"}
        out = []
        for model in raw if isinstance(raw, list) else []:
            if not isinstance(model, dict) or not isinstance(model.get("name"), str):
                continue
            size, details = model.get("size"), model.get("details")
            out.append({"name": model["name"],
                        "size_gb": round(size / 1e9, 1) if isinstance(size, int) and 0 <= size < 1e18 else None,
                        "parameters": details.get("parameter_size") if isinstance(details, dict) else None})
        return {"ok": True, "models": out, "current": MODEL}

    @router.post("/test")
    def test() -> dict:
        """Tester la connexion au fournisseur sélectionné, sans lancer de génération."""
        t0 = time.monotonic()
        if OLLAMA_URL == openrouter.URL:
            st = status(force=True)
            return {**st, "latency_ms": round((time.monotonic() - t0) * 1000)}
        ok, names = alive()
        ms = round((time.monotonic() - t0) * 1000)
        version = None
        if ok:
            try:
                with _local_open(f"{OLLAMA_URL}/api/version", timeout=HEALTH_TIMEOUT_S) as resp:
                    version = json.loads(resp.read()).get("version")
            except Exception:
                version = None
        st = {"ok": ok, "model": MODEL, "url": OLLAMA_URL,
              "model_available": ok and any(m == MODEL or m.startswith(MODEL + ":") for m in names)}
        _status_cache.update(t=time.monotonic(), value=st)
        return {**st, "latency_ms": ms, "version": version, "installed": names}

    @router.post("/try")
    def try_prompt(body: dict) -> dict:
        """Envoie une question libre au modèle (essai depuis l'onglet Réglages)."""
        prompt = str(body.get("prompt") or "").strip()[:2000]
        if not prompt:
            raise HTTPException(422, "Écrivez une question à envoyer.")
        t0 = time.monotonic()
        system = ("You are an orchestration assistant. Reply briefly in English." if language.get() == "en"
                  else "Tu es un assistant d'orchestration. Réponds en français, brièvement.")
        try:
            content, reason = chat([{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                                   timeout=min(120, MAX_TIMEOUT_S), json_format=False)
        except LlmError as exc:
            raise HTTPException(503, str(exc)) from exc
        return {"text": strip_think(content), "seconds": round(time.monotonic() - t0, 1), "done_reason": reason,
                "model": MODEL, "tokens": getattr(_call, "tokens", None)}

    return router
