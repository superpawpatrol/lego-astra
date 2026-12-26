"""Scène locale en unités LDraw. Les identifiants suivent l’ordre du plan, à partir de 1."""

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .plan import Plan, Step
from .studio import api, mapping


@dataclass
class Mesh:
    triangles: np.ndarray
    colors: np.ndarray


@dataclass
class Checks:
    collisions: set[int]
    loose: set[int]
    blocked: set[int]
    assumed: int


def revise(plan, ids, delta=(0, 0, 0), turn=0, delete=False):
    """Les gestes modifient une copie. Les rotations se font autour de chaque origine."""
    steps = []
    i = 0
    for step in plan.steps:
        parts = []
        for row in step.parts:
            i += 1
            if i not in ids:
                parts.append(row)
            elif not delete:
                p, c, x, y, z, r = row
                parts.append(
                    (p, c, x + delta[0], y + delta[1], z + delta[2], (r + turn) % 360)
                )
        if parts:
            label = (
                step.label
                if parts == step.parts
                else "Placez les pièces de cette étape selon l’illustration mise à jour."
            )
            steps.append(Step(label=label, parts=parts))
    if not steps:
        raise ValueError("Conservez au moins une pièce.")
    return Plan(message="Version modifiée dans l’atelier 3D.", steps=steps)


class Scene:
    def __init__(self, plan):
        s = api()
        self.plan = plan
        self.rows = [row for step in plan.steps for row in step.parts]
        self.steps = np.array(
            [i for i, step in enumerate(plan.steps, 1) for _ in step.parts]
        )
        self.meshes = {}
        self.names = mapping()[2]
        self.shades = {c: s.color_name(c) for _, c, *_ in self.rows}
        self.model = s.Model(Path("atelier.ldr"))
        self.geo = s.geo_for(self.model)
        lines = []
        rotations = []
        extents = []
        bodies = []
        for p, c, x, y, z, r in self.rows:
            ref = p + ".dat"
            rot = s.rot_xyz(ry=r)
            lines.append(s.fmt_line(c, [x, y, z], rot, ref))
            rotations.append(rot)
            if (p, c) not in self.meshes:
                v, codes = self.geo.tris(ref)
                if not len(v):
                    raise ValueError(f"Géométrie indisponible pour {p}.")
                keys, idx = np.unique(
                    np.where(codes == 16, c, codes), return_inverse=True
                )
                colors = (
                    np.array([s.color_rgba(int(k)) for k in keys], dtype="f4")[idx]
                    / 255
                )
                self.meshes[p, c] = Mesh(np.asarray(v, dtype="f4"), colors)
            low, high = s.world_aabb(self.geo, ref, [x, y, z], rot, True)
            extents.append([low, high])
            bodies.append(
                s.world_aabb(self.geo, ref, [x, y, z], rot, False) or (low, high)
            )
        self.model.subs.append(s.Sub("atelier.ldr", lines))
        self.rotation = np.array(rotations, dtype="f4")
        self.positions = np.array([r[2:5] for r in self.rows], dtype="f4")
        self.bodies = np.array(bodies, dtype="f4")
        self.bounds = np.array(extents, dtype="f4")
        self.centers = self.bounds.mean(axis=1)
        self.center = (
            self.bounds[:, 0].min(axis=0) + self.bounds[:, 1].max(axis=0)
        ) / 2
        self.radius = max(
            1, float(np.linalg.norm(self.bounds - self.center, axis=2).max())
        )
        self.links = s.Connections(self.model)
        if len(self.links.parts) != len(self.rows):
            raise ValueError("Certaines pièces ne peuvent pas être contrôlées.")
        self.hits = [
            (i, j)
            for i, j, _, _ in s.collisions(self.geo, [f[1:4] for f in self.links.parts])
        ]
        self.cache = {}

    def check(self, step):
        """Recalculer les composantes du préfixe, sans troncature des groupes."""
        if step in self.cache:
            return self.cache[step]
        n = int(np.searchsorted(self.steps, step, side="right"))
        roots = list(range(n))

        def find(i):
            while roots[i] != i:
                roots[i] = roots[roots[i]]
                i = roots[i]
            return i

        for a, b in self.links.stud_links + self.links.joint_links:
            if max(a, b) < n:
                roots[find(a)] = find(b)
        groups = {}
        for i in range(n):
            groups.setdefault(find(i), set()).add(i + 1)
        main = max(groups.values(), key=len)

        def involved(pairs):
            return {i + 1 for pair in pairs if max(pair) < n for i in pair}

        result = Checks(
            involved(self.hits),
            set(range(1, n + 1)) - main,
            involved(self.links.blocked),
            sum(max(pair) < n for pair in self.links.joint_links),
        )
        self.cache[step] = result
        return result


class Camera:
    """Projection orthographique. Y est dirigé vers le bas dans Studio."""

    def __init__(self):
        self.home()

    def home(self):
        self.az = 34.0
        self.el = 26.0
        self.zoom = 1.0
        self.pan = np.zeros(2)

    def axes(self):
        az, el = map(math.radians, (self.az, self.el))
        z = np.array(
            [-math.sin(az) * math.cos(el), math.sin(el), math.cos(az) * math.cos(el)]
        )
        x = np.array([math.cos(az), 0, math.sin(az)])
        return np.array([x, np.cross(z, x), z], dtype="f4")

    def magnify(self, factor, point):
        new = np.clip(self.zoom * factor, 0.12, 32)
        self.pan = point + (self.pan - point) * (new / self.zoom)
        self.zoom = new


class Frame:
    """Un instant du montage. Les décalages visuels ne modifient jamais le plan."""

    def __init__(
        self,
        scene,
        camera,
        step,
        size,
        selected,
        explode=0.0,
        drop=0.0,
        highlight=False,
        diagnose=True,
        isolate=False,
        cut=None,
    ):
        self.size = size
        self.axes = camera.axes()
        self.scale = (
            min(size) * 0.46 * camera.zoom / (scene.radius * (1 + explode * 0.62))
        )
        self.pan = camera.pan.copy()
        self.depth = scene.radius * (2 + explode) + 100
        self.scene = scene
        self.batches = {}
        checks = scene.check(step)
        danger = checks.collisions | checks.blocked
        for i, row in enumerate(scene.rows):
            k = i + 1
            if scene.steps[i] > step:
                break
            if cut is not None and scene.centers[i, 1] < cut:
                continue
            if isolate and selected and k not in selected:
                continue
            shift = (
                scene.positions[i]
                - scene.center
                + explode * (scene.centers[i] - scene.center)
            )
            tint = (-1, -1, -1)
            if scene.steps[i] == step:
                shift[1] -= drop * min(96, scene.radius)
                if highlight:
                    tint = (1, 0.18, 0.58)
            if diagnose and k in checks.loose:
                tint = (1, 0.54, 0.04)
            if diagnose and k in danger:
                tint = (1, 0.065, 0.09)
            if k in selected:
                tint = (0.04, 0.85, 0.96)
            self.batches.setdefault(row[:2], []).append(
                (*shift, scene.rotation[i, 0, 0], scene.rotation[i, 0, 2], *tint, k)
            )
