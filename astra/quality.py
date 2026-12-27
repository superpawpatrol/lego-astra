"""Diagnostic local, indicatif. Les volumes des corps servent de masses relatives."""

from dataclasses import asdict, dataclass
from math import hypot

import numpy as np


def cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def hull(points):
    """Enveloppe convexe du polygone d'appui dans le plan XZ."""
    ordered = sorted(set(points))
    if len(ordered) < 3:
        return ordered

    def chain(seq):
        out = []
        for point in seq:
            while len(out) >= 2 and cross(out[-2], out[-1], point) <= 0:
                out.pop()
            out.append(point)
        return out[:-1]

    return chain(ordered) + chain(reversed(ordered))


def margin(points, center):
    """Distance signée minimale aux droites des bords, exprimée en tenons."""
    polygon = hull(points)
    if len(polygon) < 3:
        return 0.0
    return (
        min(
            cross(a, b, center) / hypot(b[0] - a[0], b[1] - a[1])
            for a, b in zip(polygon, polygon[1:] + polygon[:1], strict=True)
        )
        / 20
    )


def corners(low, high):
    return [(float(x), float(z)) for x in (low[0], high[0]) for z in (low[2], high[2])]


@dataclass(frozen=True)
class Snapshot:
    step: int
    count: int
    center: tuple[float, float, float]
    margin: float
    collisions: list[int]
    blocked: list[int]
    loose: list[int]
    assumed: int
    overhang: list[int]
    access: list[int]

    @property
    def illegal(self):
        return bool(self.collisions or self.blocked or self.loose or self.assumed)

    @property
    def warning(self):
        return self.margin <= 0 or bool(self.overhang or self.access)

    @property
    def problem_ids(self):
        return set(
            self.collisions + self.blocked + self.loose + self.overhang + self.access
        )


def analyse(scene):
    """Rejouer les préfixes. Les appuis futurs ne comptent jamais aux étapes antérieures."""
    low, high = scene.bodies.astype(float).transpose(1, 0, 2)
    centers = (low + high) / 2
    weight = np.maximum(1, np.prod(high - low, axis=1))
    gravity = np.cumsum(centers * weight[:, None], axis=0) / np.cumsum(weight)[:, None]
    contacts = [[] for _ in low]
    for base, held in scene.links.stud_links:
        if centers[base, 1] <= centers[held, 1]:
            continue
        lo = np.maximum(low[base], low[held])
        hi = np.minimum(high[base], high[held])
        if lo[0] < hi[0] and lo[2] < hi[2]:
            contacts[held].append((int(base), corners(lo, hi)))
    # Une pièce ancienne au-dessus du trajet d'insertion peut empêcher la pose verticale.
    obstructed = set()
    support_cache = {}
    ground = None
    footprint = []
    result = []
    start = 0
    for step in range(1, len(scene.plan.steps) + 1):
        end = int(np.searchsorted(scene.steps, step, side="right"))
        level = float(high[:end, 1].max())
        if level != ground:
            ground = level
            footprint = []
            first = 0
        else:
            first = start
        for i in range(first, end):
            if high[i, 1] >= level - 0.1:
                footprint.extend(corners(low[i], high[i]))
        for i in range(start, end):
            if np.any(
                (high[:start, 1] <= low[i, 1] + 0.1)
                & (low[:start, 0] < high[i, 0] - 0.1)
                & (high[:start, 0] > low[i, 0] + 0.1)
                & (low[:start, 2] < high[i, 2] - 0.1)
                & (high[:start, 2] > low[i, 2] + 0.1)
            ):
                obstructed.add(i + 1)
        weak = []
        for i in range(end):
            if high[i, 1] >= level - 0.1:
                continue
            bases = tuple(base for base, _ in contacts[i] if base < end)
            key = (i, bases)
            if key not in support_cache:
                feet = [p for base, points in contacts[i] if base < end for p in points]
                support_cache[key] = not feet or margin(feet, centers[i, ::2]) <= 0
            if support_cache[key]:
                weak.append(i + 1)
        flags = scene.check(step)
        center = tuple(float(v) for v in gravity[end - 1])
        result.append(
            Snapshot(
                step,
                end,
                center,
                margin(footprint, center[::2]),
                sorted(flags.collisions),
                sorted(flags.blocked),
                sorted(flags.loose),
                int(flags.assumed),
                weak,
                sorted(obstructed),
            )
        )
        start = end
    return result


def report(frames, stock, plan, changes):
    used = plan.usage()
    return {
        "methode": "Volumes des boîtes des corps, polygone d’appui au sol, liaisons Studio. Estimation sans calcul de résistance. Coordonnées LDraw, marge en tenons.",
        "stock": stock.total(),
        "utilisees": used.total(),
        "restantes": (stock - used).total(),
        "manquantes": (used - stock).total(),
        "inventaire": [
            {"piece": p, "couleur": c, "utilisees": n, "restantes": stock[p, c] - n}
            for (p, c), n in sorted(used.items())
        ],
        "modifications": changes,
        "etapes": [asdict(frame) for frame in frames],
    }


def verify_variant(frames, baseline=None):
    """Les opérations locales ne doivent dégrader aucun préfixe du plan."""
    for i, current in enumerate(frames):
        prefix = f"Variante refusée à l’étape {current.step} · "
        if current.illegal:
            raise ValueError(
                prefix + "collision, tenon bloqué ou connexion incertaine."
            )
        old = baseline[i] if baseline else None
        if current.margin <= 0 and (not old or current.margin < old.margin):
            raise ValueError(prefix + "centre estimé hors de la zone d’appui.")
        if len(current.access) > (len(old.access) if old else 0):
            raise ValueError(prefix + "pose verticale potentiellement bloquée.")
        if old and len(current.overhang) > len(old.overhang):
            raise ValueError(prefix + "davantage de porte-à-faux.")


def assess(proposal, scene, baseline=None):
    """Ne mémoriser le diagnostic d'une variante qu'après tous les contrôles."""
    frames = analyse(scene)
    if proposal.changes:
        if proposal.reference:
            from .scene import Scene

            baseline = analyse(Scene(proposal.reference))
        verify_variant(frames, baseline)
    proposal.frames = frames
