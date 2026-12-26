"""Installation locale reproductible des deux intégrations, sans changer Studio."""

import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STUDIO = ROOT / "vendor" / "BrickLink-Studio-MCP"
REV = "3b3668b73c8dde949f3a0585c436a01657db07f2"
RELEASE = "bin-v5.1.0"
BINS = {
    "win32": "539b5e42bfd2468ba743f37b8e97007147a3c2146c9e73897690b4a9f33d5d70",
    "linux": "281f753e9f1e05997306e3a2d3a89a7c598f740c7f25436658a6b7be04ed1fcd",
}
CAVE = ROOT / "vendor" / ("caveman-mcp.exe" if os.name == "nt" else "caveman-mcp")


def caveman():
    """Contrôler l'empreinte publiée avant d'installer le binaire x64."""
    expected = BINS[sys.platform]
    if CAVE.exists() and hashlib.sha256(CAVE.read_bytes()).hexdigest() == expected:
        return
    url = f"https://github.com/JuliusBrussee/caveman/releases/download/{RELEASE}/caveman-mcp_{sys.platform}_amd64"
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read(100_000_000)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Empreinte Caveman incorrecte.")
    tmp = CAVE.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.chmod(0o755)
    tmp.replace(CAVE)


def install():
    if not STUDIO.exists():
        subprocess.run(
            [
                "git",
                "clone",
                "https://github.com/kacper673/BrickLink-Studio-MCP.git",
                str(STUDIO),
            ],
            check=True,
        )
        subprocess.run(["git", "checkout", "--detach", REV], cwd=STUDIO, check=True)
    if (
        subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=STUDIO, text=True
        ).strip()
        != REV
    ):
        raise RuntimeError(
            "Version du serveur inattendue. Renommez le dossier vendor puis relancez."
        )
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "-r",
            str(STUDIO / "requirements.txt"),
            "-r",
            str(ROOT / "requirements.txt"),
        ],
        check=True,
    )
    try:
        caveman()
    except (OSError, ValueError, KeyError) as exc:
        print("Caveman indisponible, le stock sera transmis en JSON.", exc)
    if not (ROOT / "config.json").exists():
        shutil.copyfile(ROOT / "config.exemple.json", ROOT / "config.json")


if __name__ == "__main__":
    install()
