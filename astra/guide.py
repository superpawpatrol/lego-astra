"""Données communes aux notices imprimées et tactiles. Les identifiants sont ceux du plan validé."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
from io import BytesIO

from .plan import Plan, house
from .stock import Stock


@dataclass
class Bag:
    first: int
    last: int
    stock: Stock = field(default_factory=Counter)


@dataclass
class Section:
    name: str
    ids: list[int]
    steps: list[int]
    image: bytes = b""
    repeat: int = 1
    occurrence: int = 1


@dataclass
class Shot:
    angle: str
    hidden: int
    arrows: int


@dataclass
class Guide:
    plan: Plan
    bags: list[Bag]
    sections: list[Section]
    repeats: dict[int, list[int]]
    shots: list[Shot] = field(default_factory=list)
    icons: dict = field(default_factory=dict)
    colors: dict = field(default_factory=dict)

    @property
    def key(self):
        return sha256(self.plan.model_dump_json().encode()).hexdigest()[:24]

    def bag(self, i):
        return next(
            n for n, bag in enumerate(self.bags, 1) if bag.first <= i <= bag.last
        )

    def headings(self, i):
        return [s for s in self.sections if i in s.steps]

    def repetition(self, i):
        indices = self.repeats.get(i, [])
        if len(indices) < 2:
            return ""
        return f"Motif ×{len(indices)} · pose {indices.index(i) + 1}/{len(indices)}"


def shape(parts):
    """Deux poses identiques à une translation près, orientation et couleur comprises."""
    dx, dy, dz = (min(r[k] for r in parts) for k in (2, 3, 4))
    return tuple(
        sorted((p, c, x - dx, y - dy, z - dz, r % 360) for p, c, x, y, z, r in parts)
    )


def prepare_guide(plan, groups=()):
    bags = []
    placements = {}
    patterns = defaultdict(list)
    for i, step in enumerate(plan.steps, 1):
        # Une étape reste indivisible, même si elle dépasse le seuil d'un sachet.
        if (
            not bags
            or i - bags[-1].first >= 10
            or bags[-1].stock.total() + len(step.parts) > 50
        ):
            bags.append(Bag(i, i))
        bags[-1].last = i
        bags[-1].stock.update(step.usage())
        for part in step.parts:
            placements[len(placements) + 1] = (i, part)
        if len(step.parts) > 1:
            patterns[shape(step.parts)].append(i)
    repeats = {
        n: indices for indices in patterns.values() if len(indices) > 1 for n in indices
    }
    sections = []
    # L'exemple du chat précède l'architecte et ne porte pas de modules.
    # On peut nommer ses étapes uniquement si le plan complet correspond.
    if not groups and plan == house():
        for name, first, last in [
            ("Socle", 1, 1),
            ("Murs et porte", 2, 3),
            ("Toiture", 4, 6),
            ("Cheminée", 7, 7),
        ]:
            ids = [k for k, (i, _) in placements.items() if first <= i <= last]
            sections.append(Section(name, ids, list(range(first, last + 1))))
    by_shape = defaultdict(list)
    for group in groups:
        steps = sorted({placements[k][0] for k in group.ids})
        section = Section(group.name, group.ids, steps)
        sections.append(section)
        by_shape[shape([placements[k][1] for k in group.ids])].append(section)
    for instances in by_shape.values():
        for i, section in enumerate(instances, 1):
            section.repeat = len(instances)
            section.occurrence = i
    return Guide(plan, bags, sections, repeats)


def encoded(image, fmt="PNG"):
    buffer = BytesIO()
    image.save(buffer, format=fmt, quality=90)
    return buffer.getvalue()


def color_label(server, c):
    return {0: "Noir", 1: "Bleu", 2: "Vert", 4: "Rouge", 14: "Jaune", 15: "Blanc"}.get(
        c, server.color_name(c)
    )


def illustrate(server, model, lines, book, progress):
    """Une miniature par référence et couleur. Le rendu reprend les véritables maillages Studio."""
    lookup = {}
    for i, part in enumerate(part for step in book.plan.steps for part in step.parts):
        lookup.setdefault(part[:2], i)
    for key, index in lookup.items():
        progress(f"Inventaire illustré · {key[0]} / {key[1]}")
        book.colors[key[1]] = color_label(server, key[1])
        sub = server.Sub("piece", [lines[index]])
        image = server.render_views(model, [(35, 27)], 160, 110, sub=sub)
        book.icons[key] = encoded(image)
    for section in book.sections:
        progress("Sous-ensemble · " + section.name)
        sub = server.Sub("groupe", [lines[i - 1] for i in section.ids])
        image = server.render_views(model, [(35, 27)], 380, 245, sub=sub)
        section.image = encoded(image, "JPEG")
