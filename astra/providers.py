"""Clients JSON Chat Completions et Messages. Une seule destination par requête."""

import json
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

KEYS = {
    "openrouter": "OPENROUTER_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "lmstudio": "LM_API_TOKEN",
    "openai_compatible": "ASTRA_API_KEY",
}
REMOTE = {
    "openrouter": "https://openrouter.ai/api/v1",
    "anthropic": "https://api.anthropic.com/v1",
}
MAX_ANSWER = 512000


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    provider: Literal["openai_compatible", "lmstudio", "openrouter", "anthropic"] = (
        "openai_compatible"
    )
    base_url: str
    model: str
    api_key: SecretStr = SecretStr("")
    caveman: bool = True
    attempts: int = Field(default=3, ge=1, le=5)
    max_tokens: int | None = Field(default=None, ge=256, le=128000)
    timeout_seconds: int = Field(default=600, ge=10, le=3600)
    max_batches: int = Field(default=1, ge=1, le=40)

    @classmethod
    def load(cls, path: Path):
        try:
            cfg = cls.model_validate_json(path.read_text(encoding="utf-8-sig"))
            cfg.base_url = cfg.base_url.rstrip("/")
            u = urlsplit(cfg.base_url)
            local = u.hostname in ("localhost", "127.0.0.1", "::1")
            if (
                not u.hostname
                or u.username
                or u.password
                or u.fragment
                or u.query
                or not (u.scheme == "https" or local and u.scheme == "http")
            ):
                raise ValueError
            if cfg.provider == "lmstudio" and not local:
                raise ValueError
            if cfg.provider in REMOTE and cfg.base_url != REMOTE[cfg.provider]:
                raise ValueError
        except (ValueError, OSError) as exc:
            raise ValueError(
                "Vérifiez config.json et l’adresse du fournisseur. LM Studio utilise une adresse locale."
            ) from exc
        if not cfg.model:
            raise ValueError(
                "Indiquez le modèle dans config.json ou sélectionnez Exemple local."
            )
        var = KEYS[cfg.provider]
        if not cfg.api_key.get_secret_value() and (
            not local or cfg.provider == "lmstudio"
        ):
            cfg.api_key = SecretStr(os.getenv(var, ""))
        if not local and not cfg.api_key.get_secret_value():
            raise ValueError(
                f"Clé API absente. Renseignez api_key dans config.json ou {var}."
            )
        return cfg


class ProviderError(ValueError):
    """Erreurs de transport et de protocole sans divulgation du contenu ni de la clé."""


def check_finish(reason):
    if reason in ("length", "max_tokens", "model_context_window_exceeded"):
        raise ProviderError(
            "Réponse coupée. Augmentez max_tokens ou demandez un plan en plusieurs lots plus courts."
        )
    if reason not in (None, "stop", "end_turn", "stop_sequence"):
        raise ProviderError("Le fournisseur a interrompu ou refusé la génération.")


def claude_stream(response):
    """Assembler uniquement les blocs texte publics et exiger la fin explicite du flux."""
    pieces = []
    size = 0
    for line in response.iter_lines():
        if not line.startswith("data:"):
            continue
        event = json.loads(line[5:])
        kind = event["type"]
        if kind == "error":
            raise ProviderError("Erreur signalée pendant la réponse de Claude.")
        if kind == "message_stop":
            return "".join(pieces)
        if kind == "message_delta":
            check_finish(event["delta"].get("stop_reason"))
        if kind == "content_block_delta" and event["delta"]["type"] == "text_delta":
            text = event["delta"]["text"]
            size += len(text)
            if size > MAX_ANSWER:
                raise ProviderError("Réponse trop longue. Réduisez la taille des lots.")
            pieces.append(text)
    raise ProviderError("Flux Claude interrompu, aucun plan publié.")


def complete(cfg: Config, messages: list[dict]) -> str:
    headers = {}
    if token := cfg.api_key.get_secret_value():
        headers["Authorization"] = "Bearer " + token
    payload = {"model": cfg.model, "messages": messages, "stream": False}
    if cfg.max_tokens:
        payload["max_tokens"] = cfg.max_tokens
    native = cfg.provider == "anthropic"
    if native:
        headers["anthropic-version"] = "2026-10-21"
        payload.update(
            system="\n".join(m["content"] for m in messages if m["role"] == "system"),
            messages=[m for m in messages if m["role"] != "system"],
            stream=True,
            max_tokens=cfg.max_tokens or 64000,
        )
    try:
        with httpx.Client(
            timeout=cfg.timeout_seconds, trust_env=False, follow_redirects=False
        ) as client:
            if cfg.provider == "lmstudio" and cfg.model == "auto":
                info = client.get(cfg.base_url + "/models", headers=headers)
                info.raise_for_status()
                ids = [item["id"] for item in info.json()["data"]]
                if len(ids) != 1:
                    raise ProviderError(
                        "LM Studio doit présenter un seul modèle pour le mode auto. Sinon, précisez model dans config.json."
                    )
                payload["model"] = ids[0]
            if native:
                with client.stream(
                    "POST", cfg.base_url + "/messages", headers=headers, json=payload
                ) as response:
                    response.raise_for_status()
                    text = claude_stream(response)
            else:
                response = client.post(
                    cfg.base_url + "/chat/completions", headers=headers, json=payload
                )
                response.raise_for_status()
                choice = response.json()["choices"][0]
                check_finish(choice.get("finish_reason"))
                text = choice["message"]["content"]
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_ANSWER:
                raise ValueError
            return text
    except ProviderError:
        raise
    except httpx.HTTPStatusError as exc:
        raise ProviderError(
            f"HTTP {exc.response.status_code} · Vérifiez le fournisseur, le modèle, la clé et le quota."
        ) from None
    except httpx.TimeoutException:
        raise ProviderError(
            "Délai dépassé. Vérifiez le serveur ou augmentez timeout_seconds."
        ) from None
    except (
        httpx.HTTPError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
    ) as exc:
        raise ProviderError(
            f"Fournisseur {cfg.provider} injoignable ou réponse incompatible."
        ) from exc
