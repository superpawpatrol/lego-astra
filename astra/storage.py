"""Reprise de données locales. Aucun fichier de programme ne provient du dossier choisi."""

import json
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

from . import __version__
from .locations import RESOURCES
from .profiles import atomic, read_profiles, save_profiles

CONFIG = "config.json"
COLLECTION = "collection.sqlite3"
PREFERENCES = ("correspondances.local.json", "journal.local.json")
DEFAULT_CONFIG = RESOURCES / "config.exemple.json"


def copy_database(source, target):
    """L'API SQLite inclut les écritures validées présentes dans le journal WAL."""
    with (
        closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        ) as src,
        closing(sqlite3.connect(target)) as dst,
    ):
        src.execute("PRAGMA trusted_schema=OFF")
        dst.execute("PRAGMA trusted_schema=OFF")
        src.backup(dst)
        if dst.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("La copie de la collection est illisible.")


def backup_db(path):
    directory = path.parent / "sauvegardes"
    directory.mkdir(exist_ok=True)
    name = (
        datetime.now().strftime("collection-%Y%m%d-%H%M%S-")
        + uuid4().hex[:8]
        + ".sqlite3"
    )
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        target = Path(tmp) / name
        copy_database(path, target)
        target.replace(directory / name)
    return directory / name


def protected_config(source, target):
    from .providers import Config

    active, profiles = read_profiles(source)
    if source != target and json.loads(
        source.read_text(encoding="utf-8-sig")
    ) == json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8")):
        copyfile(source, target)
        return
    for data in profiles.values():
        cfg = Config.parse_profile(data, resolve=False)
        data["provider"] = cfg.provider
        data["base_url"] = cfg.base_url
    save_profiles(target, active, profiles)


def backup(root):
    """Instantané des données modifiables par une mise à niveau, sans clé en clair."""
    folder = root / "sauvegardes"
    folder.mkdir(exist_ok=True)
    name = datetime.now().strftime("astra-%Y%m%d-%H%M%S-") + uuid4().hex[:8]
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        stage = Path(temp) / name
        stage.mkdir()
        if (root / CONFIG).exists():
            protected_config(root / CONFIG, stage / CONFIG)
        if (root / COLLECTION).exists():
            copy_database(root / COLLECTION, stage / COLLECTION)
        for file in (*PREFERENCES, "studio.local.txt", "version.local.json"):
            if (root / file).is_file():
                copyfile(root / file, stage / file)
        stage.rename(folder / name)
    return folder / name


def initialize(root):
    """Initialisation du profil distribué. La version n'est marquée qu'après succès."""
    from .collection import load

    root.mkdir(exist_ok=True, parents=True)
    version = root / "version.local.json"
    old = (
        json.loads(version.read_text(encoding="utf-8"))["version"]
        if version.exists()
        else None
    )
    if old and tuple(map(int, old.split("."))) > tuple(
        map(int, __version__.split("."))
    ):
        raise ValueError(
            "Ces données sont plus récentes. Installez la dernière version d’Astra."
        )
    config = root / CONFIG
    if old != __version__ and (config.exists() or (root / COLLECTION).exists()):
        backup(root)
    if not config.exists():
        atomic(config, json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8")))
    elif os.name == "nt":
        try:
            _, profiles = read_profiles(config)
        except ValueError:
            profiles = {}  # le dialogue Configuration permet la réparation
        if any(data.get("api_key") for data in profiles.values()):
            protected_config(config, config)
    if (root / COLLECTION).exists():
        load(root / COLLECTION)
    if old != __version__:
        atomic(version, {"version": __version__})


def import_previous(source, root, progress):
    """Préparer et valider avant import. Un profil de destination utilisé est protégé."""
    from .collection import load
    from .projects import read_project

    if source.resolve() == root.resolve():
        raise ValueError("Sélectionnez le dossier d’une autre installation.")
    names = [
        name for name in (CONFIG, COLLECTION, *PREFERENCES) if (source / name).is_file()
    ]
    files = list((source / "sorties" / "reprises").glob("*.astra"))
    if not names and not files:
        raise ValueError("Aucune donnée Astra trouvée dans ce dossier.")
    for name in names:
        if (source / name).is_symlink():
            raise ValueError("Lien symbolique refusé.")
        dest = root / name
        if not dest.exists():
            continue
        if name == CONFIG and json.loads(
            dest.read_text(encoding="utf-8-sig")
        ) == json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8")):
            continue
        if name == COLLECTION and load(dest) == (0, []):
            continue
        raise ValueError(
            f"{name} existe déjà dans Astra. Import annulé pour conserver vos données."
        )
    with tempfile.TemporaryDirectory(dir=root) as temp:
        stage = Path(temp)
        for name in names:
            progress("Validation de " + name)
            if name == CONFIG:
                protected_config(source / name, stage / name)
            elif name == COLLECTION:
                copy_database(source / name, stage / name)
                load(stage / name)
            else:
                value = json.loads((source / name).read_text(encoding="utf-8-sig"))
                if not isinstance(value, list if name.startswith("journal") else dict):
                    raise ValueError("Format inattendu pour " + name)
                atomic(stage / name, value)
        for file in files:
            progress("Vérification des reprises…")
            if file.is_symlink() or file.stat().st_size > 512 * 1024**2:
                raise ValueError("Fichier de reprise non pris en charge.")
            rel = Path("sorties") / "reprises" / file.name
            if (root / rel).exists():
                continue
            (stage / rel).parent.mkdir(exist_ok=True, parents=True)
            copyfile(file, stage / rel)
            read_project(stage / rel)
            names.append(rel)
        if not names:
            raise ValueError("Toutes les reprises existent déjà.")
        progress("Sauvegarde des données actuelles…")
        snapshot = backup(root)
        applied = []
        try:
            for name in names:
                dest = root / name
                dest.parent.mkdir(exist_ok=True, parents=True)
                (stage / name).replace(dest)
                applied.append(name)
        except OSError:
            for name in reversed(applied):
                if (snapshot / name).is_file():
                    copyfile(snapshot / name, root / name)
                else:
                    (root / name).unlink(missing_ok=True)
            raise
    return len(applied)
