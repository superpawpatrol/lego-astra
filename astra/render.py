"""Vues cumulatives des grands plans. Géométrie et rasterisation du MCP épinglé."""

import math
from pathlib import Path

import numpy as np
from PIL import Image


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

    def add(self, tris, colors, alpha, part):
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
        self.owner[hit] = part[idx] + self.part_count + 1
        self.part_count += int(part.max()) + 1
        self.last[hit] = True

    def save(self, path: Path, highlight: bool):
        rgb = self.rgb.copy()
        if highlight:
            rgb[self.last] = [255, 42, 169]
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
        # Recentrer les étapes initiales qui n'occupent qu'une fraction du cadre.
        y, x = np.nonzero(self.owner)
        image = Image.fromarray(rgb)
        if len(y):
            image = image.crop(
                (
                    max(0, int(x.min()) - 20),
                    max(0, int(y.min()) - 20),
                    int(x.max()) + 21,
                    int(y.max()) + 21,
                )
            )
        image.thumbnail((920, 720), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (920, 720), (243, 243, 243))
        canvas.paste(image, ((920 - image.width) // 2, (720 - image.height) // 2))
        canvas.save(path, compress_level=2)
        self.last.fill(False)


def render_book(s, ldr, folder, progress):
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
    next_frame = 1
    for i, lines in groups.items():
        progress(f"Illustrations · étape {i} sur {len(groups)}")
        if i == next_frame:
            end = min(len(groups), max(1, 2 * (i - 1)))
            next_frame = end + 1
            camera_bounds = bounds[: 8 * ends[end - 1]]
            front = View(s, camera_bounds, 35, 27)
            top = View(s, camera_bounds, 0, 90)
            if i > 1:
                for start in range(0, ends[i - 2], 12):
                    batch = s.Sub(
                        "batch", all_lines[start : min(start + 12, ends[i - 2])]
                    )
                    mesh = s.model_triangles(model, batch)
                    front.add(*mesh)
                    top.add(*mesh)
                top.last.fill(False)
        for start in range(0, len(lines), 12):
            batch = s.Sub("batch", lines[start : start + 12])
            mesh = s.model_triangles(model, batch)
            front.add(*mesh)
            top.add(*mesh)
        front.save(folder / f"etape-{i:02}.png", False)
        top.save(folder / f"ajouts-{i:02}.png", True)
