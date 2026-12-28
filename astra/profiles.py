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


def credential_target(data):
    """Conserver exactement le nom utilisé par les profils existants."""
    origin = data["provider"] + "|" + data["base_url"].rstrip("/")
    return f"Astra/{data['credential']}/" + hashlib.sha256(origin.encode()).hexdigest()


def vault(data, secret=None):
    """Une clé reste liée à la destination qui a été autorisée."""
    origin = data["provider"] + "|" + data["base_url"].rstrip("/")
    ref = data["credential"]
    target = credential_target(data)
    try:
        import pywintypes
        import win32cred
        import win32crypt

        if secret is None:
            if ref.startswith("dpapi:"):
                blob = bytes.fromhex(ref[6:])
                return win32crypt.CryptUnprotectData(
                    blob, origin.encode(), None, None, 1
                )[1].decode()
            return win32cred.CredRead(target, win32cred.CRED_TYPE_GENERIC, 0)[
                "CredentialBlob"
            ].decode("utf-16-le")
        try:
            win32cred.CredWrite(
                {
                    "Type": win32cred.CRED_TYPE_GENERIC,
                    "TargetName": target,
                    "UserName": "Astra",
                    "CredentialBlob": secret,
                    "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
                },
                0,
            )
        except pywintypes.error as exc:
            if exc.winerror != 1312:  # ERROR_NO_SUCH_LOGON_SESSION
                raise
            # Certaines sessions de service ne disposent pas de coffre.
            blob = win32crypt.CryptProtectData(
                secret.encode(), "Astra", origin.encode(), None, None, 1
            )
            data["credential"] = "dpapi:" + blob.hex()
    except ImportError as exc:
        # Ne jamais afficher le texte brut de l'exception ou les données du profil.
        modules = {"win32timezone", "win32cred", "win32crypt", "pywintypes"}
        detail = f" ({exc.name})" if exc.name in modules else ""
        raise ValueError(
            f"Composant du coffre Windows indisponible{detail}. "
            "Réinstallez la dernière version d’Astra sur ce PC. "
            "Conservez votre profil et votre clé."
        ) from None
    except Exception as exc:  # noqa: BLE001 — ne jamais exposer la clé dans une erreur
        code = getattr(exc, "winerror", type(exc).__name__)
        raise ValueError(
            f"Clé inaccessible dans le coffre Windows ({code}). Relancez Astra ou saisissez de nouveau la clé sur ce PC."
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
