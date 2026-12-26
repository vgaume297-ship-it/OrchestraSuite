"""Client OpenRouter. La clé reste hors des préférences synchronisées."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
import urllib.error
import urllib.request

from .files import atomic_output

URL = "https://openrouter.ai/api/v1"
MODEL = "mistralai/mistral-5-nano"
CONFIG = Path.home() / ("Library/Application Support" if sys.platform == "darwin" else ".config")
KEY_FILE = CONFIG / "OrchestraSuite/openrouter.key"


def validate_endpoint(value):
    """Limiter le choix au service OpenRouter et à Ollama sur la machine."""
    value = value.rstrip("/")
    if value == URL:
        return value
    if not re.fullmatch(r"https?://(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", value):
        raise ValueError("Utilisez OpenRouter ou une adresse locale, par exemple http://localhost:11434.")
    if urlsplit(value).port == 0:
        raise ValueError("Port local invalide.")
    return value


class RouterError(RuntimeError):
    pass


def key():
    if os.getenv("OPENROUTER_API_KEY"):
        return os.environ["OPENROUTER_API_KEY"].strip()
    try:
        return KEY_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        return ""


def save_key(value):
    if os.getenv("OPENROUTER_API_KEY"):
        raise ValueError("OPENROUTER_API_KEY est déjà définie dans l’environnement.")
    if not value:
        KEY_FILE.unlink(missing_ok=True)
        return
    if not value.startswith("sk-or-") or not value.isascii() or not value.isprintable() or " " in value:
        raise ValueError("Clé OpenRouter invalide.")
    request("/key", token=value)
    KEY_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with atomic_output(KEY_FILE) as tmp:
        tmp.write_text(value, encoding="utf-8")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request(path, payload=None, timeout=8, token=None):
    token = token or key()
    if not token:
        raise RouterError("Ajoutez une clé OpenRouter dans Réglages → Assistant IA.")
    if not token.isascii() or not token.isprintable() or " " in token:
        raise RouterError("La clé OpenRouter enregistrée est illisible.")
    req = urllib.request.Request(URL + path, data=json.dumps(payload).encode() if payload else None,
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
            result = json.load(response)
    except urllib.error.HTTPError as exc:
        reason = {401: "clé refusée", 402: "crédits insuffisants", 429: "limite atteinte"}.get(exc.code, "requête refusée")
        raise RouterError(f"OpenRouter · {reason} (HTTP {exc.code})") from exc
    except (OSError, ValueError) as exc:
        raise RouterError("OpenRouter est inaccessible ou sa réponse est illisible.") from exc
    if not isinstance(result, dict) or result.get("error"):
        raise RouterError("Erreur de réponse OpenRouter.")
    return result


def complete(messages, model, temperature, budget, json_format, timeout):
    payload = {"model": model, "messages": messages, "max_tokens": budget}
    if model == MODEL:
        # Mistral 5 Nano décompte aussi le raisonnement du budget de sortie.
        payload["reasoning"] = {"effort": "low", "exclude": True}
    else:
        payload["temperature"] = temperature
    if json_format:
        payload["response_format"] = {"type": "json_object"}
    data = request("/chat/completions", payload, timeout)
    try:
        choice = data["choices"][0]
        if choice.get("finish_reason") == "length":
            raise RouterError("Réponse tronquée. Augmentez la limite de jetons ou raccourcissez la demande.")
        content = choice["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError()
        return content, choice.get("finish_reason"), (data.get("usage") or {}).get("completion_tokens")
    except (KeyError, TypeError, IndexError, AttributeError, ValueError) as exc:
        raise RouterError("Réponse OpenRouter vide ou incomplète.") from exc
