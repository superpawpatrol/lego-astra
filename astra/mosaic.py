"""Mosaïque hors ligne. Une plaque de support et une couche de carrés 1 × 1."""

import io
from math import ceil, sqrt

from PIL import Image, ImageOps

from .architect import compile_design
from .operations import Blueprint
from .studio import api
from .vision import inspect_proposal

BASES = {
    "3020",
    "3027",
    "3028",
    "3031",
    "3032",
    "3033",
    "3036",
    "3811",
    "3867",
    "3958",
    "41539",
    "91405",
    "92438",
}


def layout(photo, rows, prefs):
    """Sélectionner le format le plus détaillé qui respecte l'enveloppe disponible."""
    options = []
    for base in rows:
        if base["part"] not in BASES or not base["qty"]:
            continue
        w, d = (round((base[k + "max"] - base[k + "min"]) / 20) for k in ("x", "z"))
        if max(w, d) > prefs.size:
            continue
        if (w < d) != (photo.width < photo.height):
            w, d, rotation = d, w, 90
        else:
            rotation = 0
        for ref in ("3024", "3005"):
            n = min(sum(r["qty"] for r in rows if r["part"] == ref), prefs.count - 1)
            if n < 4:
                continue
            ratio = photo.width / photo.height
            x_scale = min(w, d * ratio, sqrt(n * ratio))
            nx = max(1, min(w, n, round(x_scale)))
            nz = max(1, min(d, n // nx, round(x_scale / ratio)))
            if nx * nz >= 4:
                options.append(
                    (
                        nx * nz,
                        ref == "3024",
                        -(w * d),
                        base,
                        rotation,
                        w,
                        d,
                        nx,
                        nz,
                        ref,
                    )
                )
    if not options:
        raise ValueError(
            "Mosaïque impossible. Prévoyez une plaque compatible et au moins quatre 3024 ou quatre 3005. Vérifiez la taille et la limite de pièces. Essayez examples/mosaique.csv."
        )
    return max(options, key=lambda entry: entry[:3])[3:]


def mosaic(photo, rows, prefs, progress):
    base, rotation, w, d, nx, nz, ref = layout(photo, rows, prefs)
    stock = {r["color"]: r["qty"] for r in rows if r["part"] == ref}
    colors = {c: api().color_rgba(c)[:3] for c in stock}
    progress(f"Conversion en mosaïque de {nx} × {nz} tenons")
    with Image.open(io.BytesIO(photo.jpeg)) as image:
        if prefs.fidelity == "Silhouette":
            image = ImageOps.autocontrast(image.convert("L")).convert("RGB")
        image = image.resize(
            (nx, nz),
            Image.Resampling.LANCZOS
            if prefs.fidelity == "Détails"
            else Image.Resampling.BOX,
        )
    targets = {}
    for i, pixel in enumerate(image.get_flattened_data()):

        def difference(c, px=pixel):
            return sum(
                weight * (a - b) ** 2
                for weight, a, b in zip((3, 6, 1), colors[c], px, strict=True)
            )

        targets[i] = sorted((difference(c), c) for c in colors)
    # Donner la priorité aux cases qui perdraient le plus avec le second choix.
    chosen = {}
    changed = 0
    for i, ranking in sorted(
        targets.items(),
        key=lambda item: item[1][0][0] - item[1][min(1, len(colors) - 1)][0],
    ):
        available = [(diff, c) for diff, c in ranking if stock[c]]
        if prefs.colors == "Libres":
            _, c = min(available, key=lambda pair: pair[0] / sqrt(stock[pair[1]]))
        else:
            _, c = available[0]
        changed += int(c != ranking[0][1])
        stock[c] -= 1
        chosen[i] = c
    modules = [
        {
            "name": "Plaque de support",
            "operations": [
                {
                    "op": "foundation",
                    "origin": [0, 0, 0],
                    "part": base["part"],
                    "color": base["color"],
                    "ry": rotation,
                }
            ],
        }
    ]
    group = ceil(nz / (prefs.steps - 1))
    for first in range(0, nz, group):
        stop = min(nz, first + group)
        parts = []
        for j in range(first, stop):
            for i in range(nx):
                x = 10 * (2 * (i + (w - nx) // 2) + 1 - w)
                # Dans la vue de dessus, Z positif pointe vers le haut.
                z = -10 * (2 * (j + (d - nz) // 2) + 1 - d)
                parts.append(
                    (ref, chosen[j * nx + i], x, -8 if ref == "3024" else -24, z, 0)
                )
        title = (
            f"Ligne {first + 1}"
            if stop == first + 1
            else f"Lignes {first + 1} à {stop}"
        )
        modules.append({"name": title, "operations": [{"op": "place", "parts": parts}]})
    message = f"Mosaïque locale de {nx} × {nz} tenons. "
    if changed:
        message += f"Couleurs adaptées au stock sur {changed} cases."
    else:
        message += "Chaque case utilise la couleur disponible la plus proche."
    proposal = compile_design(Blueprint(message=message, modules=modules), rows)
    progress("Vérification du stock et des étapes")
    return proposal, inspect_proposal(proposal, prefs)
