"""Clients JSON Chat Completions et Messages. Une seule destination par requête."""

import base64
import json
import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from .profiles import LOCAL, PROVIDERS, REMOTE, read_profiles, vault
from .usage import measure

MAX_ANSWER = 512000


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    provider: Literal[
        "openai_compatible",
        "lmstudio",
        "openrouter",
        "anthropic",
        "llamacpp",
        "ollama",
        "openai",
        "mistral",
    ] = "openai_compatible"
    base_url: str
    model: str
    api_key: SecretStr = SecretStr("")
    credential: str = Field(
        default="", pattern=r"^(?:[0-9a-f]{32}|dpapi:[0-9a-f]+)?$", max_length=32768
    )
    caveman: bool = True
    attempts: int = Field(default=3, ge=1, le=5)
    max_tokens: int | None = Field(default=None, ge=256, le=128000)
    timeout_seconds: int = Field(default=600, ge=10, le=3600)
    max_batches: int = Field(default=1, ge=1, le=40)

    @property
    def endpoint(self):
        return self.base_url + (
            "/messages" if self.provider == "anthropic" else "/chat/completions"
        )

    @classmethod
    def load(cls, path: Path):
        active, profiles = read_profiles(path)
        return cls.parse_profile(profiles[active])

    @classmethod
    def parse_profile(cls, data, *, resolve=True, listing=False):
        try:
            cfg = cls.model_validate(data)
        except ValidationError as exc:
            fields = sorted(
                {
                    e["loc"][0]
                    for e in exc.errors(include_input=False)
                    if e["loc"] and e["loc"][0] in cls.model_fields
                }
            )
            cause = ", ".join(fields) or "champ inconnu"
            raise ValueError(f"Vérifiez config.json ({cause}).") from None
        cfg.base_url = cfg.base_url.rstrip("/")
        if cfg.provider in REMOTE and cfg.base_url != REMOTE[cfg.provider]:
            raise ValueError(
                f"Pour {cfg.provider}, utilisez base_url = {REMOTE[cfg.provider]}."
            )
        try:
            u = urlsplit(cfg.base_url)
            local = u.hostname in ("localhost", "127.0.0.1", "::1")
            if (
                not u.hostname
                or u.username is not None
                or u.password is not None
                or u.fragment
                or u.query
                or u.port == 0
                or not (u.scheme == "https" or local and u.scheme == "http")
            ):
                raise ValueError
        except ValueError:
            raise ValueError(
                f"Adresse base_url incorrecte pour {cfg.provider}."
            ) from None
        if cfg.provider in LOCAL and not local:
            raise ValueError(
                f"{PROVIDERS[cfg.provider][0]} nécessite une adresse locale."
            )
        if not resolve:
            return cfg
        if listing and cfg.provider == "openrouter":
            # Le catalogue public ne nécessite aucune clé.
            cfg.api_key = SecretStr("")
            return cfg
        if not cfg.model and not listing:
            raise ValueError("Indiquez model ou modele dans config.json.")
        var = PROVIDERS[cfg.provider][2]
        if cfg.credential and not cfg.api_key.get_secret_value():
            cfg.api_key = SecretStr(vault(cfg.model_dump()))
        if not cfg.api_key.get_secret_value().strip() and (
            not local or cfg.provider in LOCAL
        ):
            cfg.api_key = SecretStr(os.getenv(var, ""))
        cfg.api_key = SecretStr(cfg.api_key.get_secret_value().strip())
        if not local and not cfg.api_key.get_secret_value():
            raise ValueError(
                f"Clé API absente. Renseignez api_key ou cle_api dans config.json, ou la variable {var}."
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


def claude_stream(response, usage):
    """Assembler uniquement les blocs texte publics et exiger la fin explicite du flux."""
    pieces = []
    size = 0
    for line in response.iter_lines():
        if not line.startswith("data:"):
            continue
        event = json.loads(line[5:])
        kind = event["type"]
        if kind == "message_start":
            usage.update(event["message"].get("usage") or {})
        if kind == "message_delta":
            usage.update(event.get("usage") or {})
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


def problem(code):
    advice = {
        400: "Requête refusée. Vérifiez le modèle et les paramètres, notamment max_tokens.",
        401: "Authentification refusée. Vérifiez la clé API du fournisseur.",
        402: "Crédits insuffisants ou plafond de dépense atteint.",
        403: "Accès refusé. Vérifiez les permissions de la clé et les règles de confidentialité.",
        404: "Route ou modèle indisponible. Vérifiez l’identifiant du modèle et les fournisseurs autorisés.",
        413: "Requête trop volumineuse. Réduisez le contexte.",
        422: "Paramètres incompatibles avec le modèle.",
        429: "Quota ou limite de débit atteint. Réessayez plus tard.",
        502: "Le fournisseur du modèle a renvoyé une réponse incorrecte.",
        503: "Aucun serveur disponible pour ce modèle. Réessayez plus tard.",
        529: "Service surchargé. Réessayez plus tard.",
    }
    return advice.get(code, "Vérifiez l’adresse, le modèle et l’état du service.")


def visual_content(cfg, text, images):
    """Encoder les images traitées en mémoire selon le protocole du profil actif."""
    native = cfg.provider == "anthropic"
    blocks = []
    for image in images:
        data = base64.b64encode(image).decode("ascii")
        if native:
            blocks.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/jpeg",
                        "data": data,
                    },
                }
            )
        else:
            blocks.append(
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/jpeg;base64," + data},
                }
            )
    return [*blocks, {"type": "text", "text": text}]


def complete(cfg: Config, messages: list[dict]) -> str:
    return _request(cfg, messages)[0]


def probe(cfg: Config) -> str:
    """Une génération courte sans contexte utilisateur. Retourne le modèle demandé."""
    small = cfg.model_copy(
        update={"timeout_seconds": min(30, cfg.timeout_seconds), "max_tokens": 256}
    )
    return _request(
        small, [{"role": "user", "content": "Reply with only OK."}], probe_mode=True
    )[1]


def _request(cfg: Config, messages: list[dict], *, probe_mode=False) -> tuple[str, str]:
    visual = any(isinstance(m.get("content"), list) for m in messages)
    with measure(
        cfg, "Test" if probe_mode else "Vision" if visual else "Génération"
    ) as usage:
        return _send(cfg, messages, probe_mode, usage)


def headers_for(cfg):
    headers = {}
    if token := cfg.api_key.get_secret_value():
        headers["Authorization"] = "Bearer " + token
    if cfg.provider == "anthropic":
        headers["anthropic-version"] = "2026-10-21"
    return headers


def _send(cfg, messages, probe_mode, usage):
    headers = headers_for(cfg)
    payload = {"model": cfg.model, "messages": messages, "stream": False}
    if cfg.provider == "openrouter":
        payload["usage"] = {"include": True}
    if cfg.max_tokens:
        payload["max_tokens"] = cfg.max_tokens
    native = cfg.provider == "anthropic"
    if native:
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
                    "POST", cfg.endpoint, headers=headers, json=payload
                ) as response:
                    response.raise_for_status()
                    text = claude_stream(response, usage)
            else:
                response = client.post(cfg.endpoint, headers=headers, json=payload)
                response.raise_for_status()
                result = response.json()
                if "error" in result:
                    code = result["error"].get("code")
                    if type(code) is int:
                        raise ProviderError(f"Erreur API {code} · {problem(code)}")
                    raise ProviderError("Le fournisseur a signalé une erreur.")
                if isinstance(result.get("usage"), dict):
                    usage.update(result["usage"])
                choice = result["choices"][0]
                if probe_mode and choice.get("finish_reason") == "length":
                    raise ProviderError(
                        "Serveur joint. Réponse interrompue à la limite du test (256 jetons)."
                    )
                check_finish(choice.get("finish_reason"))
                text = choice["message"]["content"]
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_ANSWER:
                raise ValueError
            return text, payload["model"]
    except ProviderError:
        raise
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (400, 404, 413, 415, 422) and any(
            isinstance(m.get("content"), list) for m in messages
        ):
            raise ProviderError(
                f"HTTP {exc.response.status_code} · Requête visuelle refusée. Vérifiez que le modèle accepte les images, la taille et la limite de jetons. {problem(exc.response.status_code)}"
            ) from None
        raise ProviderError(
            f"HTTP {exc.response.status_code} · {problem(exc.response.status_code)}"
        ) from None
    except httpx.TimeoutException:
        raise ProviderError(
            f"Pas de réponse après {cfg.timeout_seconds} s d’inactivité. Vérifiez le serveur."
        ) from None
    except httpx.HTTPError:
        raise ProviderError(
            f"Connexion à {cfg.provider} impossible. Vérifiez l’adresse, le réseau et le certificat TLS."
        ) from None
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
    ) as exc:
        raise ProviderError(f"Réponse de {cfg.provider} vide ou incompatible.") from exc


def discover(cfg):
    """Lire les métadonnées annoncées sans envoyer de demande de génération."""
    with measure(cfg, "Catalogue"):
        models = {}
        try:
            with httpx.Client(
                timeout=min(20, cfg.timeout_seconds),
                trust_env=False,
                follow_redirects=False,
            ) as client:
                params = {}
                for _ in range(10):
                    response = client.get(
                        cfg.base_url + "/models",
                        headers=headers_for(cfg),
                        params=params,
                    )
                    response.raise_for_status()
                    payload = response.json()
                    for item in payload["data"]:
                        name = item["id"]
                        if not isinstance(name, str) or not name.strip():
                            continue
                        context = next(
                            (
                                item[k]
                                for k in (
                                    "context_length",
                                    "max_context_length",
                                    "max_input_tokens",
                                    "n_ctx",
                                )
                                if type(item.get(k)) is int
                            ),
                            None,
                        )
                        price = item.get("pricing") or {}
                        free = name.endswith(":free") or all(
                            str(price.get(k)) in ("0", "0.0")
                            for k in ("prompt", "completion")
                        )
                        models[name] = (context, free)
                    if cfg.provider != "anthropic" or not payload.get("has_more"):
                        break
                    params = {"after_id": payload["last_id"]}
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            raise ProviderError(f"HTTP {code} · {problem(code)}") from None
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError(
                "Catalogue indisponible. Saisissez l’identifiant du modèle manuellement."
            ) from None
        if not models:
            raise ProviderError(
                "Aucun modèle annoncé. Vérifiez le serveur ou saisissez un identifiant."
            )
        return dict(sorted(models.items()))
