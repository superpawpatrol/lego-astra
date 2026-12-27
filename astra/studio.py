"""Passerelle vers le serveur amont, importé sans modification."""

import importlib
import os
import sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from .locations import DATA, RESOURCES, detect_studio, library_present
from .stock import Stock, check_stock, key

ROOT = RESOURCES
VENDOR = ROOT / "vendor" / "BrickLink-Studio-MCP"
os.environ["STUDIO_DIR"] = str(detect_studio(os.environ, DATA))


@lru_cache
def api():
    home = Path(os.environ["STUDIO_DIR"])
    if not library_present(home):
        raise ValueError(
            f"Bibliothèque Studio absente dans {home}. Installez Studio ou ouvrez le menu Assistance pour indiquer son dossier (STUDIO_DIR)."
        )
    return load_server()


@lru_cache
def load_server():
    """Contrôler le chemin du MCP local, même lors de la recette sans Studio."""
    if not (VENDOR / "server.py").is_file():
        raise ValueError("Serveur Studio absent. Réinstallez Astra.")
    sys.path.insert(0, str(VENDOR))
    s = importlib.import_module("server")
    if Path(s.__file__).resolve() != VENDOR / "server.py":
        raise RuntimeError("Module Studio inattendu.")
    return s


@lru_cache
def mapping():
    s = api()
    ids = defaultdict(set)
    colors = defaultdict(set)
    names = {}
    for row in s.load_parts():
        names[row["ldraw"].lower().removesuffix(".dat")] = row["description"]
        ids[row["bl"].lower()].add(row["ldraw"].lower().removesuffix(".dat"))
    for row in s.load_colors():
        if row["_primary"]:
            colors[row["bricklink_code"]].add(row["ldraw_code"])
    return ids, colors, names


@lru_cache(maxsize=4096)
def alias_target(part: str):
    """Uniquement un alias LDraw déclaré, sans transformation ni couleur imposée."""
    path = api().lib_index().get(part + ".dat")
    if not path:
        return None
    try:
        if path.stat().st_size > 16384:
            return None
        lines = [
            line.split()
            for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        ]
    except (OSError, UnicodeError):
        return None
    if not any(line[:4] == ["0", "!LDRAW_ORG", "Part", "Alias"] for line in lines):
        return None
    body = [line for line in lines if line[0] != "0"]
    if len(body) == 1 and body[0][:-1] == "1 16 0 0 0 1 0 0 0 1 0 0 0 1".split():
        return body[0][-1].lower().removesuffix(".dat")
    return None


def options(ref: str, color: str):
    """Correspondances déclarées par Studio, sans deviner le suffixe."""
    ids, colors, names = mapping()
    candidates = ids.get(ref.lower(), set())
    if not ref or not candidates:
        raise ValueError("Référence absente du catalogue Studio.")
    if not color or color == "0" or len(colors.get(color, ())) != 1:
        raise ValueError("Couleur BrickLink inconnue ou indéterminée.")
    code = next(iter(colors[color]))
    if ref.lower() in candidates:
        candidates = {ref.lower()}
    elif len(candidates) > 1:
        targets = {alias_target(p) or p for p in candidates}
        if len(targets) == 1 and targets <= candidates:
            candidates = targets
    return {key(p, code): names[p] for p in sorted(candidates)}


def bricklink(ref: str, color: str):
    choices = options(ref, color)
    if len(choices) > 1:
        raise ValueError(
            f"Plusieurs variantes pour {ref}. Choisissez-en une dans l’import XML."
        )
    return next(iter(choices))


@lru_cache(maxsize=32)
def thumbnail(part, color):
    s = api()
    model = s.Model(Path("preview.ldr"))
    model.subs.append(
        s.Sub("preview.ldr", [s.fmt_line(color, [0, 0, 0], s.rot_xyz(), part + ".dat")])
    )
    return s.png(s.render_views(model, [(35, 25)], 170, 105))


def catalogue(stock: Stock):
    s = api()
    available = []
    excluded = []
    for (p, c), q in sorted(stock.items()):
        if p + ".dat" not in s.lib_index() or any(
            s.color_problems({(p + ".dat", c): q})
        ):
            excluded.append(f"{p}/{c}")
            continue
        info = s.get_part_info(p + ".dat")
        if "body_bounds" not in info:
            excluded.append(f"{p}/{c}")
            continue
        bounds = info["body_bounds"]
        available.append(
            {
                "part": p,
                "color": c,
                "qty": q,
                "name": s.color_name(c),
                "shape": info.get("description", ""),
                "xmin": bounds["min"][0],
                "ymin": bounds["min"][1],
                "zmin": bounds["min"][2],
                "xmax": bounds["max"][0],
                "ymax": bounds["max"][1],
                "zmax": bounds["max"][2],
            }
        )
    if not available:
        raise ValueError(
            "Aucune paire pièce/couleur vérifiable dans Studio. Vérifiez le set et les codes LDraw."
        )
    return available, excluded


def audit(s, path: Path, expected: Stock, stock: Stock):
    """Relire les placements réels. Les contrôles incomplets bloquent l'export."""
    path = str(path)
    col = s.check_collisions(path)
    con = s.check_connections(path)
    colors = s.check_colors(path)
    actual = Counter()
    for row in s.get_parts_list(path):
        actual[key(row["part"], row["color"])] += row["quantity"]
    check_stock(stock, actual)
    n = expected.total()
    if actual != expected:
        raise ValueError("La liste des pièces exportées diffère du plan.")
    if (
        col.get("missing_geometry")
        or con.get("missing_geometry")
        or (col["checked"], con["checked"], colors["total_parts"]) != (n, n, n)
    ):
        raise ValueError("Géométrie ou contrôle incomplet.")
    if col["overlap_count"]:
        raise ValueError(f"Collision : {col['overlaps'][:3]}")
    if not con["connected"] or con["blocked_stud_count"] or con["assumed_links"]:
        raise ValueError(
            f"Assemblage non confirmé : {con['loose_groups'][:2]} ; tenons bloqués {con['blocked_studs'][:2]} ; attaches supposées {con['assumed_links']}."
        )
    if colors["unavailable_parts"] or colors["unknown"]:
        raise ValueError(
            f"Couleurs inconnues ou indisponibles : {colors['unavailable'][:2]} {colors['unknown'][:2]}"
        )
    return {
        "check_collisions": col,
        "check_connections": con,
        "check_colors": colors,
        "pieces": n,
    }
