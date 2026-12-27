"""Vues cumulatives pour notices. Géométrie et rasterisation du MCP épinglé."""

import math

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .guide import Shot, illustrate


class View:
    """Caméra fixe et tampon de profondeur conservé entre deux ajouts."""

    def __init__(self, server, bounds, azimuth, elevation):
        self.engine = server.studio_render
        az, el = map(math.radians, (azimuth, elevation))
        forward = np.array(
            [-math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el)]
        )
        right = np.array([math.cos(az), 0, math.sin(az)])
        self.matrix = np.stack([right, np.cross(forward, right), forward]).T
        xy = (bounds @ self.matrix)[:, :2]
        lo, hi = xy.min(axis=0), xy.max(axis=0)
        self.center = (lo + hi) / 2
        w, h = 1100, 900
        self.scale = min(np.array([w - 48, h - 48]) / np.maximum(hi - lo, 1))
        self.offset = np.array([w / 2, h / 2])
        self.depth = np.full((h, w), np.inf)
        self.rgb = np.full((h, w, 3), 243, dtype=np.uint8)
        self.owner = np.zeros((h, w), dtype=np.int32)
        self.last = np.zeros((h, w), dtype=bool)
        self.part_count = 0

    def add(self, tris, colors, alpha, part, count):
        first = self.part_count + 1
        self.part_count += count
        if not len(tris):
            return
        # Couche visible la plus proche. La notice utilise une teinte sur fond clair
        # pour les pièces translucides. Aucun changement dans les fichiers Studio.
        view = tris @ self.matrix
        xy = (view[:, :, :2] - self.center) * self.scale + self.offset
        faces = self.engine._rasterize(xy, view[:, :, 2], self.depth)
        hit = faces >= 0
        if not hit.any():
            return
        idx = faces[hit]
        normal = np.cross(view[:, 1] - view[:, 0], view[:, 2] - view[:, 0])
        normal /= np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-9)
        normal[normal[:, 2] > 0] *= -1
        shade = (
            0.56
            + 0.35 * np.clip(normal @ np.array([0.35, -0.75, -0.56]), 0, 1)
            + 0.16 * (-normal[:, 2])
        )
        a = alpha[:, None] / 255.0
        rgb = colors * shade[:, None] * a + 243 * (1 - a)
        self.rgb[hit] = np.clip(rgb[idx], 0, 255).astype(np.uint8)
        self.owner[hit] = part[idx] + first
        self.last[hit] = True

    def score(self):
        # Le nombre d'ajouts lisibles prime sur leur aire, pour ne pas
        # sacrifier une petite pièce derrière une grande.
        ids, counts = np.unique(self.owner[self.last], return_counts=True)
        return len(ids), float(np.sqrt(counts).sum())

    def picture(self, highlight):
        rgb = self.rgb.copy()
        if highlight:
            rgb[self.last] = [255, 65, 157]
        outline = np.zeros_like(self.last)
        for a, b in [(np.s_[:-1, :], np.s_[1:, :]), (np.s_[:, :-1], np.s_[:, 1:])]:
            outline[a] |= self.owner[a] != self.owner[b]
            if self.scale > 0.8:
                visible = (self.owner[a] != 0) & (self.owner[b] != 0)
                outline[a] |= np.abs(
                    np.subtract(
                        self.depth[a],
                        self.depth[b],
                        where=visible,
                        out=np.zeros_like(visible, dtype=float),
                    )
                ) > (2.5 if highlight else 4)
        edge = rgb[outline]
        rgb[outline] = np.where(
            edge.max(axis=1, keepdims=True) < 65, edge * 0.4 + 65, edge * 0.29 + 18
        ).astype(np.uint8)
        return Image.fromarray(rgb)

    def save(self, path, highlight=False):
        mask = self.last if highlight and self.last.any() else self.owner != 0
        y, x = np.nonzero(mask)
        if not len(x):
            raise ValueError("Aucune surface visible pour cette étape.")
        # Repère resserré sur les ajouts, avec une marge de contexte et
        # de la place au-dessus pour le sens de pose.
        pad = max(45, round(max(np.ptp(x), np.ptp(y)) * 0.40)) if highlight else 22
        left, top = int(x.min()) - pad, int(y.min()) - pad
        right, bottom = int(x.max()) + pad + 1, int(y.max()) + pad + 1
        img = ImageOps.expand(self.picture(highlight), border=pad, fill=(243, 243, 243))
        crop = img.crop((left + pad, top + pad, right + pad, bottom + pad))
        scale = min(920 / crop.width, 720 / crop.height)
        crop = crop.resize(
            (round(crop.width * scale), round(crop.height * scale)),
            Image.Resampling.LANCZOS,
        )
        canvas = Image.new("RGB", (920, 720), (243, 243, 243))
        ox, oy = (920 - crop.width) // 2, (720 - crop.height) // 2
        canvas.paste(crop, (ox, oy))
        targets = []
        if highlight and self.last.any():
            draw = ImageDraw.Draw(canvas)
            owners = self.owner[y, x]
            for pid in np.unique(owners)[:32]:
                # L'extrémité touche un pixel visible de la pièce visée.
                px, py = x[owners == pid], y[owners == pid]
                nearest = np.argmin((px - px.mean()) ** 2 + (py - py.min()) ** 2)
                ax = round(ox + (px[nearest] - left) * scale)
                ay = round(oy + (py[nearest] - top) * scale)
                if any(abs(ax - a) < 36 and abs(ay - b) < 65 for a, b in targets):
                    continue
                targets.append((ax, ay))
                length = min(ay - 3, 58)
                for extra, fill in [(3, "white"), (0, "#073a50")]:
                    draw.line(
                        (ax, ay - length, ax, ay - 14), fill=fill, width=8 + 2 * extra
                    )
                    draw.polygon(
                        [
                            (ax - 13 - extra, ay - 19 - extra),
                            (ax + 13 + extra, ay - 19 - extra),
                            (ax, ay + extra),
                        ],
                        fill=fill,
                    )
        canvas.save(path, compress_level=2)
        return len(targets)


def choose(views, previous):
    scores = [v.score() for v in views]
    best = max(range(len(scores)), key=scores.__getitem__)
    # Hystérésis pour limiter les rotations entre deux étapes proches.
    if (
        scores[previous][0] == scores[best][0]
        and scores[previous][1] >= 0.80 * scores[best][1]
    ):
        best = previous
    return best, scores[best][0]


def render_book(s, ldr, folder, progress, book):
    """Le LDraw validé est l'unique source des positions et des limites d'étape."""
    model = s.Model.load(str(ldr))
    geo = s.geo_for(model)
    sub = model.sub("")
    placements = sub.placements()
    boxes = [s.world_aabb(geo, p.ref, p.pos, p.rot, True) for p in placements]
    bounds = np.array([lo + s.CORNERS * (hi - lo) for lo, hi in boxes]).reshape(-1, 3)
    groups = {}
    for p in placements:
        groups.setdefault(p.step, []).append(sub.lines[p.line])
    # Fenêtres de taille doublée. Le recadrage des premières étapes ne coûte
    # qu'une relecture géométrique des préfixes 1, 2, 4, 8, … du montage.
    ends = np.cumsum([len(lines) for lines in groups.values()])
    all_lines = [sub.lines[p.line] for p in placements]
    if [len(lines) for lines in groups.values()] != [
        len(step.parts) for step in book.plan.steps
    ]:
        raise ValueError("Étapes du fichier LDraw non conformes au plan.")
    illustrate(s, model, all_lines, book, progress)
    next_frame = 1
    angles = [
        ("Avant droit", 35, 28),
        ("Arrière gauche", 215, 30),
        ("Vue plongeante", 0, 72),
    ]
    previous = 0
    for i, lines in groups.items():
        progress(f"Illustrations · étape {i} sur {len(groups)}")
        if i == next_frame:
            end = min(len(groups), max(1, 2 * (i - 1)))
            next_frame = end + 1
            camera_bounds = bounds[: 8 * ends[end - 1]]
            views = [View(s, camera_bounds, az, el) for _, az, el in angles]
            if i > 1:
                for start in range(0, ends[i - 2], 12):
                    chunk = all_lines[start : min(start + 12, ends[i - 2])]
                    mesh = s.model_triangles(model, s.Sub("batch", chunk))
                    for view in views:
                        view.add(*mesh, len(chunk))
        for view in views:
            view.last.fill(False)
        for start in range(0, len(lines), 12):
            chunk = lines[start : start + 12]
            mesh = s.model_triangles(model, s.Sub("batch", chunk))
            for view in views:
                view.add(*mesh, len(chunk))
        previous, visible = choose(views, previous)
        selected = views[previous]
        views[0].save(folder / f"etape-{i:02}.png")
        arrows = selected.save(folder / f"ajouts-{i:02}.png", True)
        book.shots.append(Shot(angles[previous][0], len(lines) - visible, arrows))
