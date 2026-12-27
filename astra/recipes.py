"""Recettes hors ligne. Les résultats restent à compiler et à vérifier en 3D."""

from itertools import islice

from .architect import local_program
from .operations import Blueprint, Tower, tower
from .optimise import SHAPES


def placed(title, steps):
    return Blueprint(
        message=title,
        modules=[
            {
                "name": title,
                "operations": [{"op": "place", "parts": parts} for parts in steps],
            }
        ],
    )


def rings(stock):
    """Couronnes à joints croisés, en briques ou plaques 1×2 et 2×4."""
    refs = ("3004", "3001", "3023", "3020")
    ref = max(refs, key=lambda r: sum(n for (p, _), n in stock.items() if p == r))
    _, scale, height_ldu = SHAPES[ref]
    colors = list(
        islice(
            (c for (p, c), n in sorted(stock.items()) if p == ref for _ in range(n)),
            1200,
        )
    )
    for title, w, d, cap in [
        ("Donjon carré", 16, 16, 40),
        ("Enceinte rectangulaire", 18, 10, 20),
        ("Beffroi", 11, 11, 18),
        ("Tour de guet", 9, 9, 20),
        ("Bassin", 12, 8, 4),
        ("Puits", 6, 6, 6),
        ("Jardinière", 6, 4, 3),
        ("Cheminée", 3, 3, 8),
    ]:
        height = min(cap, len(colors) // (w + d - 2))
        if height < 2:
            continue
        op = Tower(
            op="tower", width=w, depth=d, height=height, color=0, origin=(0, 0, 0)
        )
        # Échantillon régulier des couleurs, pour ne pas épuiser la même
        # couleur dans toutes les constructions d'un atelier.
        size = height * (w + d - 2)
        shades = (colors[i * len(colors) // size] for i in range(size))
        yield (
            title,
            placed(
                title,
                [
                    [
                        (
                            ref,
                            next(shades),
                            x * scale,
                            y // 24 * height_ldu,
                            z * scale,
                            ry,
                        )
                        for _, _, x, y, z, ry in step
                    ]
                    for step in tower(op)
                ],
            ),
        )


def stacks(stock):
    """Empile sur la grille des tenons, même pour les largeurs impaires."""
    keys = sorted(
        (k for k in stock if k[0] in SHAPES),
        key=lambda k: (SHAPES[k[0]][:2], k),
        reverse=True,
    )
    for title, subset, limit, turn in [
        ("Totem à étages", keys, 12, True),
        ("Obélisque", keys, 8, False),
        ("Balise", keys[::-1], 4, False),
        ("Piédestal", keys[:1], 3, True),
        ("Tourelle", keys[1:], 6, True),
        ("Borne", keys[-1:], 2, False),
    ]:
        steps = []
        y = 0
        for i, (p, c) in enumerate(
            islice((k for k in subset for _ in range(stock[k])), limit)
        ):
            w, d, h = SHAPES[p]
            ry = 90 if turn and i % 2 else 0
            if ry:
                w, d = d, w
            y -= h
            steps.append([(p, c, w % 2 * 10, y, d % 2 * 10, ry)])
        if len(steps) > 1:
            yield title, placed(title, steps)


def variants(source, stock):
    """Retire un étage ou change une teinte sans modifier le modèle de départ."""
    steps = [step.parts for step in source.plan.steps]
    for cut in (1, 2):
        if len(steps) > cut + 1:
            title = f"Version courte · −{cut} étape(s)"
            yield title, placed(title, steps[:-cut])
    spare = stock - source.plan.usage()
    changed = 0
    for (p, c), n in source.plan.usage().items():
        for (ref, color), qty in spare.items():
            if ref == p and n <= qty:
                title = f"Variante · {p} en couleur {color}"
                yield (
                    title,
                    placed(
                        title,
                        [
                            [
                                (a, color if (a, b) == (p, c) else b, *pos)
                                for a, b, *pos in step
                            ]
                            for step in steps
                        ],
                    ),
                )
                changed += 1
                if changed >= 4:
                    return


def recipes(stock, source=None):
    if source:
        yield from variants(source, stock)
        return
    for name in ("Maison", "Pont", "Console", "Phare"):
        yield name, local_program(name)
    yield (
        "Petit robot",
        placed(
            "Petit robot",
            [
                [("3001", 14, 0, 0, 0, 0)],
                [("3003", 1, 0, -24, 0, 0)],
                [("3001", 14, 0, -48, 0, 0)],
                [("3003", 14, 0, -72, 0, 0)],
                [("3005", 0, -10, -96, -10, 0), ("3005", 0, 10, -96, -10, 0)],
            ],
        ),
    )
    yield (
        "Banc",
        placed(
            "Banc",
            [
                [
                    ("3003", 14, -20, 0, 0, 0),
                    ("3003", 14, 20, 0, 0, 0),
                    ("3001", 14, 0, -24, 0, 0),
                ]
            ],
        ),
    )
    yield (
        "Avion miniature",
        placed(
            "Avion miniature",
            [
                [("3001", 14, 0, 0, 0, 0)],
                [("3001", 14, 0, -24, 0, 90)],
                [("3005", 0, 10, -48, -30, 0)],
            ],
        ),
    )
    yield (
        "Tente de camping",
        placed(
            "Tente de camping",
            [
                [("3001", 14, 0, 0, 0, 0)],
                [("3039", 4, -10, -24, 0, 90), ("3039", 4, 10, -24, 0, 270)],
            ],
        ),
    )
    yield (
        "Rampe de skate",
        placed(
            "Rampe de skate",
            [
                [("3001", 14, 0, 0, 0, 0)],
                [("3039", 4, -30, -24, 0, 270), ("3039", 4, 30, -24, 0, 90)],
            ],
        ),
    )
    yield (
        "Escalier bleu",
        placed(
            "Escalier bleu",
            [
                [("3001", 4, 0, 0, 0, 0)],
                [("3003", 1, -20, -24, 0, 0)],
                [("3003", 1, -20, -48, 0, 0)],
            ],
        ),
    )
    yield from rings(stock)
    yield from stacks(stock)
