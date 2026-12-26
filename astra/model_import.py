"""Lecture seule de Studio et LDraw. Expansion bornée des instances de sous-modèles."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

import numpy as np

from .plan import MAX_PARTS, MAX_STEPS, Plan, Step
from .projects import Group
from .stock import key
from .studio import api

MAX_TEXT = 8 * 1024**2


def read_model(path: Path):
    s = api()
    if path.suffix.lower() == ".io":
        if path.stat().st_size > 128 * 1024**2:
            raise ValueError("Maquette Studio supérieure à 128 Mio.")
        try:
            with ZipFile(path) as archive:
                if archive.namelist().count("model.ldr") != 1:
                    raise ValueError(
                        "L’archive Studio doit contenir un unique model.ldr."
                    )
                entry = archive.getinfo("model.ldr")
                if entry.file_size > MAX_TEXT or entry.compress_type not in (
                    ZIP_DEFLATED,
                    ZIP_STORED,
                ):
                    raise ValueError(
                        "model.ldr trop volumineux ou compression incompatible."
                    )
                if any(
                    n.lower().startswith("customparts/") and n.lower().endswith(".dat")
                    for n in archive.namelist()
                ):
                    raise ValueError(
                        "Les pièces personnalisées intégrées au .io ne sont pas prises en charge."
                    )
                data = s._zread(archive, "model.ldr")
        except (BadZipFile, RuntimeError) as exc:
            raise ValueError(
                "Archive Studio illisible. Essayez un export LDraw depuis Studio."
            ) from exc
    elif path.suffix.lower() in (".ldr", ".mpd"):
        if path.stat().st_size > MAX_TEXT:
            raise ValueError("Fichier LDraw supérieur à 8 Mio.")
        data = path.read_bytes()
    else:
        raise ValueError("Sélectionnez un fichier .io, .ldr ou .mpd.")
    return parse_model(data.decode("utf-8-sig"), s)


def parse_model(text, s):
    """Conserver les étapes principales et les groupes. Ne jamais arrondir un placement incompatible."""
    sections = {}
    current = None
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split()
        if not words:
            continue
        kind = words[0]
        if kind == "0":
            tag = words[1].upper() if len(words) > 1 else ""
            if tag == "FILE":
                name = " ".join(words[2:])
                if not name or name.casefold() in sections:
                    raise ValueError(
                        f"Sous-modèle absent ou répété à la ligne {number}."
                    )
                current = sections[name.casefold()] = (name, [])
            elif tag == "NOFILE":
                current = None
            elif tag in ("STEP", "ROTSTEP") and current:
                current[1].append("0 STEP")
            continue
        if kind != "1":
            raise ValueError(
                f"Géométrie LDraw non prise en charge à la ligne {number}."
            )
        if current is None:
            if sections:
                raise ValueError(f"Placement hors sous-modèle à la ligne {number}.")
            current = sections[""] = ("Principal", [])
        current[1].append(" ".join(words))
    if not sections:
        raise ValueError("Aucune pièce dans le fichier.")
    parts = {}
    for name, (title, lines) in sections.items():
        rows = s.Sub(title, lines).placements()
        if len(rows) != sum(line.startswith("1 ") for line in lines):
            raise ValueError(f"Placement LDraw illisible dans {title[:80]}.")
        parts[name] = rows
    rotations = {r: s.rot_xyz(ry=r) for r in range(0, 360, 90)}
    steps = {}
    groups = []
    count = 0
    visits = 0

    def expand(name, offset, rotation, color, parents, stage=None):
        nonlocal count, visits
        if name in parents or len(parents) > 32:
            raise ValueError("Sous-modèle récursif ou trop imbriqué.")
        if not parts[name]:
            raise ValueError("Sous-modèle vide.")
        start = count + 1
        for row in parts[name]:
            visits += 1
            if visits > MAX_PARTS * 34:
                raise ValueError("Trop d’instances imbriquées.")
            step = stage or row.step
            if step > MAX_STEPS:
                raise ValueError(f"Le fichier dépasse {MAX_STEPS} étapes.")
            if (
                not np.isfinite(row.pos).all()
                or not np.isfinite(row.rot).all()
                or np.max(np.abs(row.rot)) > 1.00001
            ):
                raise ValueError("Matrice de placement incorrecte.")
            xyz = rotation @ np.array(row.pos) + offset
            rot = rotation @ row.rot
            c = color if row.color == 16 else row.color
            ref = row.ref.casefold()
            if ref in parts:
                expand(ref, xyz, rot, c, (*parents, name), step)
                continue
            count += 1
            if count > MAX_PARTS:
                raise ValueError(f"Le fichier dépasse {MAX_PARTS} pièces.")
            angle = next(
                (
                    r
                    for r, m in rotations.items()
                    if np.allclose(m, rot, atol=1e-5, rtol=0)
                ),
                None,
            )
            if angle is None or not np.allclose(xyz, np.rint(xyz), atol=1e-5, rtol=0):
                raise ValueError(
                    f"Pièce {count} ({ref[:64]}) incompatible. Astra accepte les coordonnées LDU entières et les rotations verticales par quarts de tour."
                )
            if not ref.endswith(".dat"):
                raise ValueError(
                    f"Sous-modèle externe ou pièce introuvable · {ref[:64]}"
                )
            steps.setdefault(step, []).append((*key(ref, c), *map(round, xyz), angle))
        if parents:
            groups.append(
                Group(
                    name=f"{sections[name][0][:75]} · n° {start}–{count}",
                    ids=list(range(start, count + 1)),
                )
            )

    expand(next(iter(parts)), np.zeros(3), np.eye(3), 16, ())
    return Plan(
        message="Maquette importée depuis Studio ou LDraw.",
        steps=[
            Step(label=f"Montage de l’étape {i}", parts=rows)
            for i, rows in steps.items()
        ],
    ), groups
