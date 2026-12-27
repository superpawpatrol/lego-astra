"""Chemins des ressources livrées, des données personnelles et de Studio 2.0."""

import os
import sys
from pathlib import Path

RESOURCES = Path(__file__).resolve().parents[1]
FROZEN = bool(getattr(sys, "frozen", False))


def data_dir(frozen, env):
    if not frozen:
        return RESOURCES
    base = Path(env.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    if not base.is_absolute():
        raise ValueError("Le dossier local de Windows est introuvable.")
    return base / "Astra"


DATA = data_dir(FROZEN, os.environ)
DEFAULT = Path(r"C:\Program Files\Studio 2.0")


def library_present(folder):
    return (folder / "ldraw" / "parts").is_dir() and all(
        (folder / "data" / p).is_file()
        for p in ("StudioColorDefinition.txt", "StudioPartDefinition2.txt")
    )


def studio_present(folder):
    return library_present(folder) and (folder / "Studio.exe").is_file()


def registry_folders():
    if os.name != "nt":
        return
    import winreg

    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            for key, field in [
                (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Studio.exe", ""),
                (
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Studio 2.0_is1",
                    "InstallLocation",
                ),
            ]:
                try:
                    with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as k:
                        raw, _ = winreg.QueryValueEx(k, field)
                    if isinstance(raw, str) and raw:
                        path = Path(os.path.expandvars(raw.strip('"')))
                        yield path if field else path.parent
                except OSError:
                    continue


def detect_studio(env, root, registry=None):
    if env.get("STUDIO_DIR"):
        return Path(env["STUDIO_DIR"].strip('"'))
    try:
        selected = Path((root / "studio.local.txt").read_text(encoding="utf-8").strip())
        if selected.is_absolute() and studio_present(selected):
            return selected
    except (OSError, UnicodeError):
        pass
    paths = [
        Path(env[k]) / "Studio 2.0"
        for k in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)")
        if env.get(k)
    ]
    if env.get("LOCALAPPDATA"):
        paths.append(Path(env["LOCALAPPDATA"]) / "Programs" / "Studio 2.0")
    paths.extend(registry_folders() if registry is None else registry)
    return next((p for p in paths if p.is_absolute() and studio_present(p)), DEFAULT)
