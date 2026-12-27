"""Diagnostic sans données libres et mises à jour déclenchées par l'utilisateur."""

import hashlib
import json
import os
import platform
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit

import httpx
from PySide6 import __version__ as qt_version

from . import __version__
from .locations import FROZEN, library_present, studio_present
from .profiles import atomic
from .storage import COLLECTION

REPO = "superpawpatrol/lego-astra"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
EVENTS = {
    "demarrage",
    "collection",
    "sauvegarde",
    "import",
    "mise_a_jour",
    "studio",
    "construction",
    "connexion",
    "projet",
}
STATES = {"ok", "erreur", "annule", "absent"}
LOG = "diagnostic.local.json"


def events(root):
    """Filtrer même le journal lu sur disque avant de l'inclure dans un export."""
    try:
        values = json.loads((root / LOG).read_text(encoding="utf-8"))
        if not isinstance(values, list):
            return []
        return [
            {"date": r["date"], "operation": r["operation"], "etat": r["etat"]}
            for r in values[-200:]
            if isinstance(r, dict)
            and isinstance(r.get("date"), str)
            and re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}Z", r["date"]
            )
            and isinstance(r.get("operation"), str)
            and r["operation"] in EVENTS
            and isinstance(r.get("etat"), str)
            and r["etat"] in STATES
        ]
    except (OSError, ValueError, RecursionError):
        return []


def record(root, operation, state):
    if operation not in EVENTS or state not in STATES:
        raise ValueError("Événement de diagnostic inconnu.")
    rows = events(root)
    rows.append(
        {
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
            "operation": operation,
            "etat": state,
        }
    )
    try:
        atomic(root / LOG, rows[-200:])
    except OSError:
        pass  # un journal non inscriptible ne doit pas bloquer l'atelier


def diagnostic(root):
    version = None
    db_file = root / COLLECTION
    if db_file.is_file():
        try:
            with closing(
                sqlite3.connect(db_file.resolve().as_uri() + "?mode=ro", uri=True)
            ) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.Error:
            version = "illisible"
    folder = Path(os.environ["STUDIO_DIR"])
    return {
        "astra": __version__,
        "distribution": "Windows" if FROZEN else "sources",
        "systeme": platform.system(),
        "python": platform.python_version(),
        "qt": qt_version,
        "sqlite": sqlite3.sqlite_version,
        "schema_collection": version,
        "studio": studio_present(folder),
        "bibliotheque": library_present(folder),
        "evenements": events(root),
    }


@dataclass(frozen=True)
class Update:
    version: str
    size: int
    digest: str

    @property
    def filename(self):
        return f"Astra-{self.version}-Windows-x64.exe"

    @property
    def url(self):
        return f"https://github.com/{REPO}/releases/download/v{self.version}/{self.filename}"


def version_number(version):
    if not isinstance(version, str) or not re.fullmatch(
        r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}", version
    ):
        raise ValueError("Version GitHub invalide.")
    return tuple(map(int, version.split(".")))


def parse_release(release):
    if (
        not isinstance(release, dict)
        or not isinstance(release.get("tag_name"), str)
        or not release["tag_name"].startswith("v")
    ):
        raise ValueError("Publication GitHub incorrecte.")
    v = release["tag_name"][1:]
    if (
        version_number(v) <= version_number(__version__)
        or release.get("draft")
        or release.get("prerelease")
    ):
        return None
    assets = release.get("assets")
    if isinstance(assets, list):
        for item in assets:
            if not isinstance(item, dict):
                continue
            candidate = Update(v, item.get("size"), item.get("digest"))
            if (
                item.get("name") == candidate.filename
                and item.get("browser_download_url") == candidate.url
                and type(candidate.size) is int
                and 0 < candidate.size <= 500 * 1024**2
                and isinstance(candidate.digest, str)
                and re.fullmatch(r"sha256:[0-9a-f]{64}", candidate.digest)
            ):
                return candidate
    raise ValueError(
        "Installateur Windows ou empreinte SHA-256 manquante. Téléchargement refusé."
    )


def latest(progress):
    progress("Consultation des versions stables sur GitHub…")
    try:
        reply = httpx.get(
            API, timeout=12, headers={"Accept": "application/vnd.github+json"}
        )
        if reply.status_code == 404:
            raise ValueError(
                "Aucune version stable accessible sur GitHub pour le moment."
            )
        reply.raise_for_status()
        return parse_release(reply.json())
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        raise ValueError(
            "Impossible de consulter GitHub. Vérifiez la connexion et réessayez."
        ) from exc


def download(update, root, progress):
    version_number(update.version)
    folder = root / "mises-a-jour"
    folder.mkdir(exist_ok=True, parents=True)
    target = folder / update.filename
    url = update.url
    try:
        with (
            TemporaryDirectory(dir=folder) as tmp,
            httpx.Client(timeout=30, follow_redirects=False) as client,
        ):
            for _ in range(4):
                with client.stream("GET", url) as reply:
                    if reply.is_redirect:
                        url = urljoin(url, reply.headers.get("location", ""))
                        parsed = urlsplit(url)
                        if parsed.scheme != "https" or parsed.netloc not in {
                            "github.com",
                            "release-assets.githubusercontent.com",
                            "objects.githubusercontent.com",
                        }:
                            raise ValueError(
                                "Destination de téléchargement non autorisée."
                            )
                        continue
                    reply.raise_for_status()
                    file = Path(tmp) / "installation.part"
                    digest = hashlib.sha256()
                    size = 0
                    percent = -1
                    with file.open("wb") as stream:
                        for chunk in reply.iter_bytes(256 * 1024):
                            size += len(chunk)
                            if size > update.size:
                                raise ValueError("Taille de téléchargement incorrecte.")
                            digest.update(chunk)
                            stream.write(chunk)
                            if size * 100 // update.size != percent:
                                percent = size * 100 // update.size
                                progress(
                                    f"Réception de la version {update.version} · {percent} %"
                                )
                    if (
                        size != update.size
                        or "sha256:" + digest.hexdigest() != update.digest
                    ):
                        raise ValueError(
                            "Installateur incomplet ou modifié. Téléchargement rejeté."
                        )
                    progress("Intégrité de l’installateur vérifiée")
                    file.replace(target)
                    return target
    except httpx.HTTPError as exc:
        raise ValueError(
            "Téléchargement interrompu. Votre installation reste disponible."
        ) from exc
    raise ValueError("Trop de redirections GitHub.")
