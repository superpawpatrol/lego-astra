"""Langage déclaratif borné. Aucun texte produit par le modèle n'est exécuté."""

from collections import Counter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from .plan import MAX_PARTS, MAX_STEPS, Coord, Row, Step
from .stock import key

Point = tuple[Coord, Coord, Coord]
Size = Annotated[StrictInt, Field(ge=1, le=MAX_PARTS)]
Offset = Annotated[StrictInt, Field(ge=0, le=MAX_PARTS)]
Shade = Annotated[StrictInt, Field(ge=0, le=999999)]
Title = Annotated[str, Field(min_length=1, max_length=95)]
ZERO = (0, 0, 0)


class Instruction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Oriented(Instruction):
    ry: StrictInt = 0

    @model_validator(mode="after")
    def quarter(self):
        if self.ry % 90 or abs(self.ry) > 360:
            raise ValueError("Rotation Y par quarts de tour uniquement.")
        return self


class Grid(Oriented):
    op: Literal["grid", "foundation", "beam", "column", "chassis", "decoration"]
    part: str
    color: Shade
    origin: Point
    count: tuple[Size, Size, Size] = (1, 1, 1)
    pitch: Point | None = None


class Wall(Oriented):
    op: Literal["build_wall", "facade", "partition", "arch", "tunnel", "pillar"]
    origin: Point
    color: Shade
    length: Size
    height: Size
    thickness: StrictInt = Field(default=1, ge=1, le=2)
    pattern: Literal["staggered", "straight"] = "staggered"
    openings: list[tuple[Offset, Offset, Size, Size]] = Field(
        default_factory=list, max_length=100
    )


class Roof(Oriented):
    op: Literal["roof"]
    origin: Point
    color: Shade
    levels: Size
    depth: Size


class Tower(Instruction):
    op: Literal["tower"]
    origin: Point
    color: Shade
    width: Size
    depth: Size
    height: Size
    first: Offset = 0


class Copy(Oriented):
    op: Literal["copy"]
    source: Size
    delta: Point = ZERO
    copies: Size = 1
    pivot: Point = ZERO
    mirror: Literal["x", "z"] | None = None


class Stack(Oriented):
    op: Literal["stack"]
    anchor: Size
    part: str
    color: Shade
    dx: Coord = 0
    dz: Coord = 0


class Place(Instruction):
    op: Literal["place"]
    parts: list[Row] = Field(min_length=1, max_length=MAX_PARTS)


Operation = Annotated[
    Grid | Wall | Roof | Tower | Copy | Stack | Place, Field(discriminator="op")
]


class Module(Instruction):
    name: Title
    operations: list[Operation] = Field(min_length=1, max_length=MAX_STEPS)
    merge: bool = Field(default=False, strict=True)
    shift: Point = ZERO


class Blueprint(Instruction):
    message: str = Field(min_length=1, max_length=1500)
    modules: list[Module] = Field(max_length=MAX_STEPS)


def rotate(x, z, ry):
    return ((x, z), (z, -x), (-x, -z), (-z, x))[(ry // 90) % 4]


def at(origin, ry, x, y, z):
    a, b = rotate(x, z, ry)
    return origin[0] + a, origin[1] + y, origin[2] + b


def bounds(row, info):
    """Boîte du corps hors tenons, y compris les origines décentrées des pentes."""
    _, _, x, y, z, ry = row
    corners = [
        rotate(i, j, ry)
        for i in (info["xmin"], info["xmax"])
        for j in (info["zmin"], info["zmax"])
    ]
    xs, zs = zip(*corners, strict=True)
    return (min(xs) + x, info["ymin"] + y, min(zs) + z), (
        max(xs) + x,
        info["ymax"] + y,
        max(zs) + z,
    )


def grid(op, info):
    nx, ny, nz = op.count
    if nx * ny * nz > MAX_PARTS:
        raise ValueError("Grille de plus de 1 200 pièces.")
    pitch = op.pitch
    if pitch is None:
        pitch = tuple(round(info[a + "max"] - info[a + "min"]) for a in "xyz")
    if any(n > 1 and d == 0 for n, d in zip(op.count, pitch, strict=True)):
        raise ValueError("Pas de répétition nul.")
    for j in range(ny):
        yield [
            (
                op.part,
                op.color,
                *at(op.origin, op.ry, i * pitch[0], -j * pitch[1], k * pitch[2]),
                op.ry % 360,
            )
            for i in range(nx)
            for k in range(nz)
        ]


# longueur en tenons -> (référence, rotation locale). 3004 se pose aussi en travers.
BRICKS = {
    1: {
        1: ("3005", 0),
        2: ("3004", 0),
        3: ("3622", 0),
        4: ("3010", 0),
        6: ("3009", 0),
        8: ("3008", 0),
    },
    2: {
        1: ("3004", 90),
        2: ("3003", 0),
        3: ("3002", 0),
        4: ("3001", 0),
        6: ("2456", 0),
        8: ("3007", 0),
    },
}


def wall(op, available):
    """Pavage exact par recherche bornée. Éviter les joints du rang précédent si possible."""
    if op.length * op.height > 8 * MAX_PARTS or op.height > MAX_STEPS:
        raise ValueError("Mur trop grand.")
    holes = set()
    for x, y, w, h in op.openings:
        if x + w > op.length or y + h > op.height:
            raise ValueError("Ouverture hors du mur.")
        cells = {(j, i) for i in range(x, x + w) for j in range(y, y + h)}
        if holes & cells:
            raise ValueError("Ouvertures superposées.")
        holes.update(cells)
    cells = [
        (j, i)
        for j in range(op.height)
        for i in range(op.length)
        if (j, i) not in holes
    ]
    if len({j for j, _ in cells}) != op.height:
        raise ValueError("Une ouverture supprime un rang entier.")
    bricks = BRICKS[op.thickness]
    stock = available.copy()
    if sum(n * stock[p, op.color] for n, (p, _) in bricks.items()) < len(cells):
        raise ValueError(
            f"Mur couleur {op.color} · réduisez la longueur ou la hauteur, ou ajoutez des briques compatibles."
        )
    # Pile explicite, y compris pour un mur de plus de mille briques.
    seams = set()
    path = []
    options = []
    pos = 0
    for _ in range(30000):
        if pos == len(cells):
            break
        j, i = cells[pos]
        if len(options) == len(path):
            valid = [
                n
                for n, (p, _) in bricks.items()
                if stock[p, op.color] > 0
                and pos + n <= len(cells)
                and cells[pos + n - 1] == (j, i + n - 1)
            ]
            valid.sort(
                key=lambda n: (
                    int(
                        op.pattern == "staggered"
                        and (j - 1, i + n) in seams
                        and i + n < op.length
                    ),
                    -n,
                ),
                reverse=True,
            )
            options.append(valid)
        if not options[-1]:
            options.pop()
            if not path:
                raise ValueError(
                    f"Aucun pavage exact en couleur {op.color}. Revoyez les ouvertures ou la longueur."
                )
            j, i, n = path.pop()
            stock[bricks[n][0], op.color] += 1
            seams.remove((j, i + n))
            pos -= n
            continue
        n = options[-1].pop()
        stock[bricks[n][0], op.color] -= 1
        path.append((j, i, n))
        seams.add((j, i + n))
        pos += n
        if len(path) > MAX_PARTS:
            raise ValueError("Mur de plus de 1 200 pièces.")
    else:
        raise ValueError("Recherche de pavage trop complexe. Scindez le mur.")
    layers = [[] for _ in range(op.height)]
    for j, i, n in path:
        ref, angle = bricks[n]
        layers[j].append(
            (
                ref,
                op.color,
                *at(op.origin, op.ry, i * 20 + (n - 1) * 10, -j * 24, 0),
                (op.ry + angle) % 360,
            )
        )
    yield from layers


def roof(op):
    if op.depth * op.levels * 2 > MAX_PARTS:
        raise ValueError("Toiture trop grande.")
    for j in range(op.levels):
        yield [
            (
                "3039",
                op.color,
                *at(
                    op.origin,
                    op.ry,
                    side * ((op.levels - j) * 20 - 10),
                    -24 * j,
                    40 * k - 20 * (op.depth - 1),
                ),
                (op.ry - side * 90) % 360,
            )
            for side in (-1, 1)
            for k in range(op.depth)
        ]


def tower(op):
    """Couronne creuse, joints alternés. Les deux premiers rangs s'attachent ensemble."""
    w, d = op.width, op.depth
    n = w + d - 2
    if min(w, d) < 3 or n * op.height > MAX_PARTS or (op.first == 0 and op.height < 2):
        raise ValueError(
            "Tour de 3 × 3 tenons minimum, au moins deux rangs de départ, 1 200 pièces maximum."
        )
    edge = (
        [(x, 0) for x in range(w - 1)]
        + [(w - 1, z) for z in range(d - 1)]
        + [(x, d - 1) for x in range(w - 1, 0, -1)]
        + [(0, z) for z in range(d - 1, 0, -1)]
    )

    def brick(j, k):
        i = 2 * k + j % 2
        a, b = edge[i], edge[(i + 1) % (2 * n)]
        x, y, z = op.origin
        return (
            "3004",
            op.color,
            x + 10 * (a[0] + b[0] + 1 - w),
            y - j * 24,
            z + 10 * (a[1] + b[1] + 1 - d),
            90 if a[0] == b[0] else 0,
        )

    if not op.first:
        ring = [brick(0, 0)]
        for i in range(1, n):
            ring.extend((brick(0, i), brick(1, i - 1)))
        ring.append(brick(1, n - 1))
        start = 0
        while len(ring) - start > 7:
            end = start + (5 if not start else 6)
            yield ring[start:end]
            start = end
        yield ring[start:]
    for j in range(op.first or 2, op.first + op.height):
        for start in range(0, n, 6):
            yield [brick(j, k) for k in range(start, min(n, start + 6))]


def copies(op, sections):
    if op.source > len(sections):
        raise ValueError("Copie possible uniquement depuis un sous-ensemble antérieur.")
    steps = sections[op.source - 1]
    if sum(len(s.parts) for s in steps) * op.copies > MAX_PARTS:
        raise ValueError("Répétition de plus de 1 200 pièces.")
    symmetric = {p for family in BRICKS.values() for p, _ in family.values()} | {
        "3039",
        "3036",
        "3020",
        "3021",
        "3022",
        "3023",
        "3024",
        "3028",
        "3032",
        "3034",
        "3035",
    }
    x0, y0, z0 = op.pivot
    for index in range(1, op.copies + 1):
        for step in steps:
            result = []
            for p, c, x, y, z, r in step.parts:
                x, z = x - x0, z - z0
                if op.mirror:
                    if p not in symmetric:
                        raise ValueError(f"Symétrie non vérifiée pour {p}.")
                    if op.mirror == "x":
                        x, r = -x, -r
                    else:
                        z, r = -z, 180 - r
                x, z = rotate(x, z, index * op.ry)
                dx, dy, dz = (index * v for v in op.delta)
                result.append(
                    (p, c, x + x0 + dx, y + dy, z + z0 + dz, (r + index * op.ry) % 360)
                )
            yield result


def expand(module, sections, catalog, available, previous):
    """Compiler un sous-ensemble sans modifier le stock ni les résultats précédents."""
    rows = []
    layers = []
    used = Counter()

    def info(part, color):
        pair = key(part, color)
        if pair not in catalog:
            raise ValueError(
                f"Pièce {part} couleur {color} absente du catalogue utilisable."
            )
        return catalog[pair]

    for op in module.operations:
        if isinstance(op, Grid):
            chunks = grid(op, info(op.part, op.color))
        elif isinstance(op, Wall):
            chunks = wall(op, available - used)
        elif isinstance(op, Roof):
            chunks = roof(op)
        elif isinstance(op, Tower):
            chunks = tower(op)
        elif isinstance(op, Copy):
            chunks = copies(op, sections)
        elif isinstance(op, Stack):
            if op.anchor > len(previous):
                raise ValueError(
                    "L’ancrage doit appartenir à un sous-ensemble précédent."
                )
            parent = previous[op.anchor - 1]
            top = bounds(parent, info(*parent[:2]))[0][1]
            bottom = info(op.part, op.color)["ymax"]
            chunks = [
                [
                    (
                        op.part,
                        op.color,
                        parent[2] + op.dx,
                        round(top - bottom),
                        parent[4] + op.dz,
                        op.ry % 360,
                    )
                ]
            ]
        else:
            chunks = [op.parts]
        for chunk in chunks:
            if len(previous) + len(rows) + len(chunk) > MAX_PARTS:
                raise ValueError("Limite de 1 200 pièces dépassée.")
            dx, dy, dz = module.shift
            layer = Step(
                label=module.name,
                parts=[(p, c, x + dx, y + dy, z + dz, r) for p, c, x, y, z, r in chunk],
            )
            for row in layer.parts:
                info(*row[:2])
            rows.extend(layer.parts)
            used.update(layer.usage())
            layers.append(layer)
    if module.merge:
        return [Step(label=module.name, parts=rows)]
    for i, step in enumerate(layers, 1):
        if len(layers) > 1:
            step.label = f"{module.name} · {i}/{len(layers)}"
    return layers
