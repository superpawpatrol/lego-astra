"""Recherche bornée d'un pilier sous une pièce faiblement soutenue."""

from .optimise import SHAPES, describe, quantity, rect, rewrite
from .plan import MAX_PARTS
from .quality import analyse, verify_variant
from .scene import Scene


def columns(scene, target, free, colors):
    """Descendre jusqu'au premier obstacle antérieur ou au sol, sans traverser la construction."""
    row = scene.rows[target]
    if row[0] not in SHAPES:
        return
    x, X, z, Z, y, h = rect(row)
    top = y + h
    low, high = scene.bodies.transpose(1, 0, 2)
    step = scene.steps[target]
    ground = round(float(high[scene.steps <= step, 1].max()))
    available = sorted(
        (
            (p, c)
            for (p, c), n in free.items()
            if n and p in ("3003", "3004", "3005") and (colors or c == row[1])
        ),
        key=lambda pair: (pair[1] != row[1], pair),
    )
    for part, color in available:
        width, depth, _ = SHAPES[part]
        for angle in [0, 90] if width != depth else [0]:
            w, d = (width, depth) if not angle else (depth, width)
            for i in range(x, X - 20 * w + 1, 20):
                for k in range(z, Z - 20 * d + 1, 20):
                    overlaps = (
                        (low[:, 0] < i + 20 * w - 0.1)
                        & (high[:, 0] > i + 0.1)
                        & (low[:, 2] < k + 20 * d - 0.1)
                        & (high[:, 2] > k + 0.1)
                        & (high[:, 1] > top + 0.1)
                    )
                    levels = low[overlaps & (scene.steps <= step), 1]
                    bottom = round(float(levels.min())) if len(levels) else ground
                    n, rest = divmod(bottom - top, 24)
                    if rest or not 1 <= n <= min(
                        12, free[part, color], MAX_PARTS - len(scene.rows)
                    ):
                        continue
                    if (overlaps & (low[:, 1] < bottom - 0.1)).any():
                        continue
                    yield [
                        (
                            part,
                            color,
                            i + 10 * w,
                            bottom - 24 * (j + 1),
                            k + 10 * d,
                            angle,
                        )
                        for j in range(n)
                    ]


def reinforce(source, scene, rows, progress, colors=False):
    """N’accepter qu'une réduction mesurée des porte-à-faux sans défaut supplémentaire."""
    frames = source.frames or analyse(scene)
    free = quantity(rows) - source.plan.usage()
    attempts = 0
    targets = list(
        dict.fromkeys(no for frame in reversed(frames) for no in frame.overhang)
    )
    for no in targets[:20]:
        step = int(scene.steps[no - 1])
        for column in columns(scene, no - 1, free, colors):
            attempts += 1
            if attempts > 12:
                raise ValueError(
                    "Limite de douze essais de renforcement atteinte. Modifiez les appuis."
                )
            progress(f"Renfort sous la pièce {no} · essai {attempts}/12")
            layers = [s.parts.copy() for s in source.plan.steps]
            layers[step - 1] = column + layers[step - 1]
            note = f"Étape {step} · ajout de {describe(column)} sous la pièce initiale n° {no}"
            candidate = rewrite(source, layers, rows, [note])
            candidate.frames = analyse(Scene(candidate.plan))
            try:
                verify_variant(candidate.frames, frames)
            except ValueError:
                continue
            if any(
                len(a.overhang) < len(b.overhang)
                for a, b in zip(candidate.frames, frames, strict=True)
            ):
                return candidate
    raise ValueError(
        "Aucun pilier compatible ne réduit les porte-à-faux avec les briques restantes. Vérifiez le stock et les appuis."
    )


def correct(source, rows, progress):
    """Réparer jusqu'à cinq modules par déplacement, toujours sur une copie de travail."""
    from .architect import adjusted

    current = source
    changes = source.changes.copy()
    for _ in range(5):
        defect = next((f for f in current.frames if f.illegal), None)
        if not defect:
            break
        index = next(i for i, end in enumerate(current.ends) if end >= defect.step)
        if index == 0:
            raise ValueError("Le premier module doit être corrigé dans Paramètres.")
        current, note = adjusted(current, index, rows, progress)
        current.frames = analyse(Scene(current.plan))
        changes.append(note)
    verify_variant(current.frames, source.frames)
    current.changes = changes
    return current
