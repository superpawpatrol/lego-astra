"""Profils locaux, remplacement atomique et références au coffre Windows."""

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

PROVIDERS = {
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "lmstudio": ("LM Studio", "http://127.0.0.1:1234/v1", "LM_API_TOKEN"),
    "llamacpp": ("llama.cpp", "http://127.0.0.1:8080/v1", "LLAMA_API_KEY"),
    "ollama": ("Ollama", "http://127.0.0.1:11434/v1", "OLLAMA_API_KEY"),
    "anthropic": ("Anthropic", "https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "openai": ("OpenAI", "https://api.openai.com/v1", "OPENAI_API_KEY"),
    "mistral": ("Mistral AI", "https://api.mistral.ai/v1", "MISTRAL_API_KEY"),
    "openai_compatible": ("Compatible OpenAI", "", "ASTRA_API_KEY"),
}
LOCAL = {"lmstudio", "llamacpp", "ollama"}
REMOTE = {p: v[1] for p, v in PROVIDERS.items() if p not in LOCAL and v[1]}


def vault(data, secret=None):
    """Une clé reste liée à la destination qui a été autorisée."""
    origin = data["provider"] + "|" + data["base_url"].rstrip("/")
    target = (
        "Astra/"
        + data["credential"]
        + "/"
        + hashlib.sha256(origin.encode()).hexdigest()
    )
    try:
        import win32cred

        if secret is None:
            return win32cred.CredRead(target, 1, 0)["CredentialBlob"].decode(
                "utf-16-le"
            )
        win32cred.CredWrite(
            {
                "Type": 1,
                "TargetName": target,
                "UserName": "Astra",
                "CredentialBlob": secret.encode("utf-16-le"),
                "Persist": 2,
            },
            0,
        )
    except Exception:  # noqa: BLE001 — la bibliothèque Windows peut être absente
        raise ValueError(
            "Clé inaccessible dans le coffre Windows. Relancez Installer.cmd ou saisissez de nouveau la clé sur ce PC."
        ) from None


def atomic(path: Path, data):
    with TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp) / path.name
        target.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        target.replace(path)


def read_profiles(path):
    try:
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError:
        raise ValueError(f"Fichier inaccessible : {path}") from None
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"JSON incorrect dans config.json, ligne {exc.lineno}, colonne {exc.colno}."
        ) from None
    except (UnicodeError, RecursionError, ValueError):
        raise ValueError(
            "Vérifiez le format JSON et l’encodage UTF-8 de config.json."
        ) from None
    if not isinstance(obj, dict):
        raise ValueError("config.json doit contenir un objet JSON.")
    active = obj.pop("profile", "Principal")
    profiles = obj.pop("profiles", {})
    if (
        not isinstance(active, str)
        or not active.strip()
        or not isinstance(profiles, dict)
        or active in profiles
        or not all(isinstance(v, dict) for v in profiles.values())
    ):
        raise ValueError("Liste de profils incorrecte dans config.json.")
    profiles = {active: obj, **profiles}
    for data in profiles.values():
        for alias, field in (("modele", "model"), ("cle_api", "api_key")):
            if alias in data:
                if field in data:
                    raise ValueError(
                        f"Gardez uniquement {field} ou {alias} dans config.json."
                    )
                data[field] = data.pop(alias)
    return active, profiles


def save_profiles(path, active, profiles):
    """Le profil actif reste lisible à la racine. Aucune clé en clair après écriture."""
    result = {}
    for name, values in profiles.items():
        data = values.copy()
        secret = data.pop("api_key", "").strip()
        if secret:
            data["credential"] = uuid4().hex
            vault(data, secret)
        result[name] = data
    main = result.pop(active)
    atomic(path, {**main, "profile": active, "profiles": result})
