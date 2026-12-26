"""Variantes locales et bornées. Seuls des placements recalculés sur le vrai stock sont proposés."""

from collections import Counter
from enum import IntEnum
from itertools import combinations

from .operations import BRICKS, Blueprint, Module, Wall, at
from .plan import MAX_PARTS
from .stock import check_stock, key


class Policy(IntEnum):
    EXACT = 0
    SAME = 1
    COLORS = 2


# Longueur, profondeur en tenons et hauteur en LDU. Uniquement des formes pleines
# rectangulaires avec tenons classiques, d'origine centrée sur la face du haut.
SHAPES = {
    p: (w, d, 24)
    for d, family in BRICKS.items()
    for w, (p, r) in family.items()
    if not r
}
for depth, refs in [
    (1, ("3024", "3023", "3623", "3710", "3666", "3460")),
    (2, ("3023", "3022", "3021", "3020", "3795", "3034")),
]:
    for length, ref in zip((1, 2, 3, 4, 6, 8), refs, strict=True):
        if length >= depth:
            SHAPES[ref] = (length, depth, 8)
SHAPES["3036"] = (8, 6, 8)


def quantity(rows):
    return Counter({(r["part"], r["color"]): r["qty"] for r in rows})


def template_rows(program, rows, virtual_walls=False):
    """Gabarit de calcul des besoins uniquement. Jamais envoyé à Studio pour construire."""
    shapes = {r["part"]: r for r in rows}
    pairs = set(quantity(rows))
    for module in program.modules:
        for op in module.operations:
            if isinstance(op, Wall):
                if virtual_walls:
                    pairs.update(
                        (p, op.color) for p, _ in BRICKS[op.thickness].values()
                    )
            elif op.op == "place":
                pairs.update(key(*r[:2]) for r in op.parts)
            elif op.op != "copy":
                part = {"roof": "3039", "tower": "3004"}.get(
                    op.op, getattr(op, "part", None)
                )
                pairs.add(key(part, op.color))
    for part, color in sorted(pairs):
        if part in shapes:
            yield dict(shapes[part], color=color, qty=MAX_PARTS)
        elif part in SHAPES:
            w, d, h = SHAPES[part]
            yield {
                "part": part,
                "color": color,
                "qty": MAX_PARTS,
                "xmin": -10 * w,
                "xmax": 10 * w,
                "zmin": -10 * d,
                "zmax": 10 * d,
                "ymin": 0,
                "ymax": h,
            }


def describe(items):
    return " + ".join(
        f"{n} × {p}/{c}" for (p, c), n in Counter(r[:2] for r in items).items()
    )


def tiles(row, free, color):
    """Découpes uniformes ou trois plaques, à empreinte, hauteur et pas de tenons identiques."""
    ref, _, x, y, z, ry = row
    if free[ref, color]:
        yield [(ref, color, x, y, z, ry)]
    if ref not in SHAPES:
        return
    width, depth, height = SHAPES[ref]
    for part, (w, d, h) in SHAPES.items():
        if not free[part, color] or height % h:
            continue
        for a, b, turn in ((w, d, 0), (d, w, 90)):
            if width % a or depth % b or (turn and w == d):
                continue
            n = width // a * (depth // b) * (height // h)
            if n < 2 or n > free[part, color]:
                continue
            yield [
                (
                    part,
                    color,
                    *at(
                        (x, y, z),
                        ry,
                        (2 * i + a - width) * 10,
                        j,
                        (2 * k + b - depth) * 10,
                    ),
                    (ry + turn) % 360,
                )
                for j in range(height - h, -1, -h)
                for i in range(0, width, a)
                for k in range(0, depth, b)
            ]


def rewrite(source, layers, rows, changes):
    """Préserver les opérations inchangées si les ancrages donnent les mêmes placements."""
    from .architect import compile_design

    modules = []
    fixed = []
    start = 0
    for original, end in zip(source.program.modules, source.ends, strict=True):
        section = layers[start:end]
        placed = Module(
            name=original.name,
            operations=[{"op": "place", "parts": parts} for parts in section],
        )
        fixed.append(placed)
        same = section == [s.parts for s in source.plan.steps[start:end]]
        modules.append(original if same else placed)
        start = end
    for attempt in (modules, fixed):
        try:
            proposal = compile_design(
                Blueprint(message=source.program.message, modules=attempt), rows
            )
        except ValueError:
            if attempt is fixed:
                raise
            continue
        if [s.parts for s in proposal.plan.steps] == layers:
            proposal.changes = [*source.changes, *changes]
            return proposal
    raise ValueError("Placements modifiés par un ancrage dépendant. Variante refusée.")


def requirements(program, rows):
    """Calculer la demande même si les quantités disponibles ne suffisent pas."""
    from .architect import compile_design

    try:
        return compile_design(program, list(template_rows(program, rows)))
    except ValueError:
        return compile_design(program, list(template_rows(program, rows, True)))


def allocate(requests, free, policy, count):
    """Recherche en profondeur bornée, sans récursion, y compris à 1 200 pièces."""
    colors = sorted({c for p, c in free if p in SHAPES})
    by_ref = {}
    for part, color in sorted(free):
        by_ref.setdefault(part, []).append(color)

    def choices(row):
        palettes = colors if row[0] in SHAPES else by_ref.get(row[0], [])
        allowed = [row[1]]
        if policy == Policy.COLORS:
            allowed.extend(c for c in palettes if c != row[1])
        for color in allowed:
            yield from sorted(
                tiles(row, free, color), key=lambda parts: (len(parts), parts[0][0])
            )

    stack = []
    path = []
    for _ in range(12000):
        i = len(path)
        if i == len(requests):
            return path
        if i == len(stack):
            stack.append(choices(requests[i]))
        choice = next(stack[-1], None)
        if choice is None:
            stack.pop()
            if not path:
                return None
            previous = path.pop()
            free.update(r[:2] for r in previous)
            count -= len(previous) - 1
        elif count + len(choice) - 1 <= MAX_PARTS:
            path.append(choice)
            count += len(choice) - 1
            free.subtract(r[:2] for r in choice)
    raise ValueError("Recherche trop complexe. Réduisez le nombre de substitutions.")


def substitute(source, rows, policy):
    """Réserver les références exactes pour tout le plan avant de couvrir les déficits."""
    stock = quantity(rows)
    needed = source.plan.usage()
    reserved = needed & stock
    requests = {}
    for number, step in enumerate(source.plan.steps, 1):
        for index, row in enumerate(step.parts):
            pair = row[:2]
            if reserved[pair]:
                reserved[pair] -= 1
            else:
                requests[number, index] = row
    choices = allocate(list(requests.values()), stock - needed, policy, needed.total())
    if not choices:
        # Deux petites références absentes peuvent aussi former une pièce plus grande.
        try:
            merged = economise(source, rows, lambda _: None)
        except ValueError:
            check_stock(stock, needed)
            raise
        merged.reference = source.plan
        return merged
    selected = dict(zip(requests, choices, strict=True))
    layers = []
    changes = []
    for number, step in enumerate(source.plan.steps, 1):
        layer = []
        for index, row in enumerate(step.parts):
            choice = selected.get((number, index))
            if choice:
                changes.append(
                    f"Étape {number} · {describe([row])} → {describe(choice)}"
                )
                layer.extend(choice)
            else:
                layer.append(row)
        layers.append(layer)
    proposal = rewrite(source, layers, rows, changes)
    proposal.reference = source.plan
    return proposal


def fit(program, rows, policy=Policy.EXACT):
    from .architect import compile_design

    try:
        return compile_design(program, rows)
    except ValueError as original:
        try:
            source = requirements(program, rows)
        except ValueError:
            raise original from None
        if not source.plan.usage() - quantity(rows):
            raise original
        if policy == Policy.EXACT:
            check_stock(quantity(rows), source.plan.usage())
        try:
            return substitute(source, rows, policy)
        except ValueError as exc:
            if "Stock insuffisant" in str(exc):
                raise ValueError(
                    f"{exc} · Aucune substitution complète dans la limite de 1 200 pièces. Vérifiez les couleurs et les quantités."
                ) from exc
            raise


def rect(row):
    w, d, h = SHAPES[row[0]]
    if row[-1] % 180:
        w, d = d, w
    _, _, x, y, z, _ = row
    return x - 10 * w, x + 10 * w, z - 10 * d, z + 10 * d, y, h


def join(a, b, free):
    """Deux rectangles voisins d’une étape peuvent former une pièce d’un seul tenant."""
    if a[1] != b[1] or a[0] not in SHAPES or b[0] not in SHAPES:
        return None
    x, X, z, Z, y, h = rect(a)
    u, U, v, V, t, k = rect(b)
    if (y, h) != (t, k) or not (
        ((x, X) == (u, U) and (z == V or Z == v))
        or ((z, Z) == (v, V) and (x == U or X == u))
    ):
        return None
    x, X, z, Z = min(x, u), max(X, U), min(z, v), max(Z, V)
    w, d = (X - x) // 20, (Z - z) // 20
    for ref, shape in SHAPES.items():
        if free[ref, a[1]] and shape == (max(w, d), min(w, d), h):
            return ref, a[1], (x + X) // 2, y, (z + Z) // 2, 90 if d > w else 0
    return None


def economise(source, rows, progress):
    free = quantity(rows) - source.plan.usage()
    layers = []
    changes = []
    for number, step in enumerate(source.plan.steps, 1):
        progress(f"Regroupement · étape {number}")
        layer = step.parts.copy()
        taken = set()
        if free:
            for i, j in combinations(range(len(layer)), 2):
                if i in taken or j in taken:
                    continue
                a, b = layer[i], layer[j]
                replacement = join(a, b, free)
                if replacement:
                    free[replacement[:2]] -= 1
                    free.update([a[:2], b[:2]])
                    changes.append(
                        f"Étape {number} · {describe([a, b])} → {describe([replacement])}"
                    )
                    taken.add(j)
                    layer[i] = replacement
        layers.append([item for i, item in enumerate(layer) if i not in taken])
    if not changes:
        raise ValueError(
            "Aucun regroupement disponible à couleur et volume identiques."
        )
    return rewrite(source, layers, rows, changes)
