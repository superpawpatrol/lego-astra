"""Assembler une distribution x64 à partir du dépôt et des dépendances épinglées."""

import hashlib
import importlib.metadata
import os
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from astra import __version__ as version  # noqa: E402
from installer import BINS, CAVE, STUDIO  # noqa: E402


def notices(folder):
    folder.mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "LICENSE", folder / "Astra.txt")
    shutil.copyfile(STUDIO / "LICENSE", folder / "Studio-MCP.txt")
    import sysconfig

    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_license.is_file():
        python_license = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    shutil.copyfile(python_license, folder / "Python.txt")
    cave = ROOT / "build" / "caveman"
    if not (cave / "LICENSE").is_file():
        raise RuntimeError("Licence Caveman absente")
    for filename in ("LICENSE", "LICENSE-MIT", "NOTICE", "engine/trim2/LICENSE-go"):
        if (cave / filename).is_file():
            shutil.copyfile(
                cave / filename, folder / ("Caveman-" + Path(filename).name + ".txt")
            )
    for package in importlib.metadata.distributions():
        for file in package.files or ():
            if file.name.lower().startswith(
                ("license", "copying", "notice", "licence")
            ) and file.suffix.lower() not in (".py", ".pyc"):
                path = Path(file.locate())
                if path.is_file():
                    name = package.name + "-" + file.name
                    shutil.copyfile(path, folder / name)


def build():
    if os.name != "nt" or sys.maxsize < 2**32:
        raise SystemExit("Exécutez cette commande avec Python x64 sous Windows.")
    os.chdir(ROOT)
    if hashlib.file_digest(CAVE.open("rb"), "sha256").hexdigest() != BINS["win32"]:
        raise RuntimeError("Binaire Caveman incorrect")
    work = ROOT / "build"
    work.mkdir(exist_ok=True)
    icon = Image.new("RGBA", (256, 256))
    pen = ImageDraw.Draw(icon)
    pen.rounded_rectangle((0, 0, 255, 255), 56, "#102c40")
    for x, y, color in [
        (23, 146, "#45d0b1"),
        (132, 146, "#f7b851"),
        (77, 59, "#f56f55"),
    ]:
        pen.rounded_rectangle((x + 22, y - 20, x + 74, y + 12), 8, color)
        pen.rounded_rectangle((x, y, x + 96, y + 75), 13, color)
    icon.save(work / "Astra.ico")
    infos = work / "version.txt"
    nums = tuple(map(int, version.split("."))) + (0,)
    infos.write_text(
        f"""VSVersionInfo(ffi=FixedFileInfo(filevers={nums},prodvers={nums},mask=63,flags=0,OS=262148,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040C04B0',[StringStruct('ProductName','Astra'),StringStruct('FileDescription','Astra - Atelier de construction'),StringStruct('FileVersion','{version}'),StringStruct('ProductVersion','{version}')])]),VarFileInfo([VarStruct('Translation',[1036,1200])])])""",
        encoding="utf-8",
    )
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--noupx",
        "--name",
        "Astra",
        "--icon",
        str(work / "Astra.ico"),
        "--version-file",
        str(infos),
        "--specpath",
        "build",
        "--paths",
        str(ROOT),
        "--hidden-import",
        "mcp.server.fastmcp",
        "--copy-metadata",
        "mcp",
        "--hidden-import",
        "filecmp",
        "--hidden-import",
        "numpy",
        "--collect-all",
        "glcontext",
        "--collect-data",
        "reportlab",
        "--hidden-import",
        "win32cred",
        # CredRead importe ce module depuis le code natif pour la date LastWritten.
        "--hidden-import",
        "win32timezone",
        "--hidden-import",
        "win32crypt",
        "--hidden-import",
        "pywintypes",
        "--hidden-import",
        "socksio",
        "--hidden-import",
        "moderngl",
        "--hidden-import",
        "anyio._backends._asyncio",
        str(ROOT / "packaging_win" / "entry.py"),
    ]
    subprocess.run(cmd, check=True)
    home = ROOT / "dist" / "Astra" / "_internal"
    for file in ("config.exemple.json", "astra/style.qss", "astra/tablet.html"):
        (home / file).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / file, home / file)
    shutil.copytree(ROOT / "examples", home / "examples")
    dest = home / "vendor" / STUDIO.name
    dest.mkdir(parents=True)
    for file in STUDIO.glob("*.py"):
        shutil.copyfile(file, dest / file.name)
    shutil.copytree(
        STUDIO / "skills", dest / "skills", ignore=shutil.ignore_patterns("__pycache__")
    )
    shutil.copyfile(CAVE, home / "vendor" / CAVE.name)
    notices(home.parent / "Licences")
    shutil.copyfile(ROOT / "README.md", home.parent / "README.md")
    if any(
        p.name in ("config.json", "journal.local.json")
        or p.suffix in (".astra", ".sqlite3")
        for p in home.parent.rglob("*")
    ):
        raise RuntimeError("Données personnelles dans le paquet")


if __name__ == "__main__":
    build()
