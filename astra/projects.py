"""Instantanés de l'atelier et format portable .astra. Aucune configuration réseau."""

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationError,
    model_validator,
)

from . import __version__
from .assistant import placements
from .operations import Blueprint
from .plan import MAX_PARTS, MAX_STEPS, Plan
from .stock import Stock, add, check_stock, key, write_stock

Name = Annotated[str, Field(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f]+$")]
Number = Annotated[StrictInt, Field(ge=1, le=MAX_PARTS)]
MAX_DOCUMENT = 32 * 1024**2
MAX_ARCHIVE = 512 * 1024**2


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Group(Record):
    name: Name
    ids: list[Number] = Field(min_length=1, max_length=MAX_PARTS)

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.ids)) != len(self.ids):
            raise ValueError("Numéro répété dans un sous-ensemble.")
        return self


class State(Record):
    inventory: list[tuple[str, int, int]] = Field(max_length=100000)
    plan: Plan | None = None
    program: Blueprint | None = None
    step: int = Field(default=1, ge=1, le=MAX_STEPS)
    highlight: bool = False
    assistant: bool = True
    collection: bool = False
    example: Literal["maison", "phare", ""] = ""
    prompt: str = Field(default="", max_length=1_000_000)
    chat: list[
        tuple[
            Literal["Vous", "Astra", "Activité IA"],
            Annotated[str, Field(max_length=16000)],
        ]
    ] = Field(default_factory=list, max_length=10000)
    recent: list[tuple[Annotated[str, Field(max_length=4000)], Plan]] = Field(
        default_factory=list, max_length=3
    )
    groups: list[Group] = Field(default_factory=list, max_length=5000)
    draft: Plan | None = None
    target: list[Number] = Field(default_factory=list, max_length=MAX_PARTS)

    def stock(self) -> Stock:
        result = Counter()
        for p, c, n in self.inventory:
            pair = key(p, c)
            if pair in result:
                raise ValueError("Doublon dans le stock du projet.")
            add(result, pair, n)
        return result

    @model_validator(mode="after")
    def consistent(self):
        stock = self.stock()
        if self.step > (len(self.plan.steps) if self.plan else 1):
            raise ValueError("Étape hors du plan.")
        for plan in [self.plan, self.draft]:
            if plan:
                if not plan.steps:
                    raise ValueError("Plan sans étape.")
                check_stock(stock, plan.usage())
        if self.program and (not self.plan or not self.program.modules):
            raise ValueError("Programme sans maquette.")
        if self.example and self.plan:
            raise ValueError("Le projet mélange exemple et maquette.")
        if self.groups:
            n = self.plan.usage().total() if self.plan else 0
            if any(max(g.ids) > n for g in self.groups):
                raise ValueError("Sous-ensemble hors du plan.")
        if bool(self.target) != bool(self.draft) or (
            self.draft
            and (not self.assistant or max(self.target) > self.draft.usage().total())
        ):
            raise ValueError("Sélection 3D invalide.")
        return self


class Revision(Record):
    name: Name
    date: str = Field(max_length=32)
    parent: int = Field(ge=0)
    state: State


class Project(Record):
    schema_version: Literal[1, 2] = 2
    application: str = Field(default=__version__, max_length=32)
    name: Name = "Mon projet"
    versions: list[Revision] = Field(default_factory=list, max_length=1000)
    current: State

    @model_validator(mode="after")
    def ancestry(self):
        if any(v.parent > i for i, v in enumerate(self.versions)):
            raise ValueError("Historique de versions incohérent.")
        return self

    def append(self, name, state, parent=None):
        revision = Revision(
            name=name.strip(),
            state=state,
            parent=len(self.versions) if parent is None else parent,
            date=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        return Project(
            name=self.name, versions=[*self.versions, revision], current=state
        )

    def branch(self, number, name):
        if not 1 <= number <= len(self.versions):
            raise ValueError("Version absente.")
        return self.append(name, self.versions[number - 1].state, number)


def reassign(groups, old, new):
    """Réaffecter uniquement les pièces inchangées après une réécriture du plan par l'IA."""
    if not groups or not old:
        return []

    def ids(plan):
        rows = (row for step in plan.steps for row in step.parts)
        return {(*row[:-1], row[-1] % 360): i for i, row in enumerate(rows, 1)}

    lookup = ids(new)
    pairs = {i: lookup[r] for r, i in ids(old).items() if r in lookup}
    return [
        Group(name=g.name, ids=matched)
        for g in groups
        if (matched := [pairs[i] for i in g.ids if i in pairs])
    ]


def assets(plan, *, pdf=True):
    if pdf:
        yield "notice.pdf"
    yield from ("modele.io", "modele.ldr", "notice.html", "controles.json", "plan.json")
    for step in range(1, len(plan.steps) + 1):
        for kind in ("etape", "ajouts"):
            yield f"{kind}-{step:02}.png"


def save_project(
    path: Path, project: Project, folder=None, *, compact=False, progress=lambda _: None
):
    """Le dernier export accompagne la sauvegarde manuelle. L'historique reste reconstructible."""
    state = project.current
    stock = state.stock()
    used = state.plan.usage() if state.plan else Counter()
    document = project.model_dump_json().encode("utf-8")
    if len(document) > MAX_DOCUMENT:
        raise ValueError("Historique supérieur à 32 Mio. Créez un projet séparé.")
    with TemporaryDirectory(dir=path.parent) as tmp:
        target = Path(tmp) / "projet.astra"
        with ZipFile(target, "w", compression=ZIP_DEFLATED) as z:
            z.comment = project.name.encode("utf-8")
            z.writestr("projet.json", document)
            z.writestr("projet.sha256", sha256(document).hexdigest())
            z.writestr("format", "reprise" if compact else "portable24")
            for name, data in [
                ("set", stock),
                ("utilisees", used),
                ("restantes", stock - used),
            ]:
                file = Path(tmp) / f"{name}.csv"
                write_stock(file, data)
                z.write(file, file.name)
            if state.plan and not compact:
                if (
                    not folder
                    or Plan.model_validate_json((folder / "plan.json").read_bytes())
                    != state.plan
                ):
                    raise ValueError(
                        "L’export actif est absent ou modifié. Restaurez sa version avant d’enregistrer."
                    )
                total = 0
                for name in assets(state.plan):
                    progress("Enregistrement du projet · " + name)
                    file = folder / name
                    if file.is_symlink() or not file.is_file():
                        raise ValueError(
                            "Fichier d’export absent ou inattendu · " + name
                        )
                    total += file.stat().st_size
                    if total > MAX_ARCHIVE - MAX_DOCUMENT - 32 * 1024**2:
                        raise ValueError(
                            "Export trop volumineux pour un projet portable."
                        )
                    z.write(
                        file,
                        "export/" + name,
                        compress_type=ZIP_STORED
                        if name.endswith(".png")
                        else ZIP_DEFLATED,
                    )
        progress("Vérification de la sauvegarde")
        read_project(target)
        target.replace(path)


def read_project(path: Path) -> Project:
    """Ne jamais extraire ni ouvrir les fichiers binaires/HTML d'un projet reçu."""
    try:
        if path.stat().st_size > MAX_ARCHIVE:
            raise ValueError("Projet supérieur à 512 Mio.")
        with ZipFile(path) as z:
            entries = z.infolist()
            names = set(z.namelist())
            if (
                len(entries) > 420
                or len(names) != len(entries)
                or sum(f.file_size for f in entries) > MAX_ARCHIVE
                or any(
                    f.compress_type not in (ZIP_DEFLATED, ZIP_STORED) or f.flag_bits & 1
                    for f in entries
                )
                or z.getinfo("projet.json").file_size > MAX_DOCUMENT
                or z.getinfo("projet.sha256").file_size != 64
                or z.getinfo("format").file_size > 10
            ):
                raise ValueError("Taille ou structure du projet invalide.")
            data = z.read("projet.json")
            if sha256(data).hexdigest().encode() != z.read("projet.sha256"):
                raise ValueError("Données du projet endommagées.")
            project = Project.model_validate_json(data)
            expected = {
                "projet.json",
                "projet.sha256",
                "format",
                "set.csv",
                "utilisees.csv",
                "restantes.csv",
            }
            mode = z.read("format")
            if mode not in (b"portable", b"portable24", b"reprise"):
                raise ValueError("Format de sauvegarde inconnu.")
            if mode != b"reprise" and project.current.plan:
                expected.update(
                    "export/" + name
                    for name in assets(project.current.plan, pdf=mode == b"portable24")
                )
            if names != expected or z.testzip():
                raise ValueError("Contenu du projet incomplet ou inattendu.")
            return project
    except ValidationError as exc:
        raise ValueError(
            "Projet invalide ou version non prise en charge. Vérifiez le format et les stocks."
        ) from exc
    except (BadZipFile, KeyError, RuntimeError, EOFError) as exc:
        raise ValueError("Fichier .astra illisible ou endommagé.") from exc


def compare(a: State, b: State):
    """Les placements identiques s'annulent avant d'apparier les mouvements par référence et couleur."""
    before, after = [placements(s.plan) if s.plan else Counter() for s in (a, b)]
    old, new = before - after, after - before

    def by_pair(rows):
        result = {}
        for p, c, *pos in sorted(rows.elements()):
            result.setdefault((p, c), []).append(tuple(pos))
        return result

    removed, added = by_pair(old), by_pair(new)
    lines = []
    for p, c in sorted(removed.keys() | added.keys()):
        left, right = removed.get((p, c), []), added.get((p, c), [])
        for i in range(max(len(left), len(right))):
            start = str(left[i]) if i < len(left) else "—"
            end = str(right[i]) if i < len(right) else "—"
            lines.append(f"{p} · couleur {c}    {start}  →  {end}")
    steps = [s.plan.steps if s.plan else [] for s in (a, b)]
    changed = [
        i + 1
        for i in range(max(map(len, steps)))
        if any(i >= len(v) for v in steps) or steps[0][i] != steps[1][i]
    ]
    return "\n".join(
        [
            f"{before.total()} → {after.total()} pièces   ·   {len(steps[0])} → {len(steps[1])} étapes",
            f"Placements inchangés · {(before & after).total()}",
            "Étapes différentes · " + (", ".join(map(str, changed)) or "aucune"),
            "",
            "Placements (X, Y, Z, rotation) · — indique une absence",
            *(lines or ["Aucun changement de placement."]),
            "",
            "Stock initial et reste par référence",
            *stock_changes(a, b),
        ]
    )


def stock_changes(a, b):
    initial, final = a.stock(), b.stock()
    left = initial - (a.plan.usage() if a.plan else Counter())
    right = final - (b.plan.usage() if b.plan else Counter())
    return [
        f"{p} · {c}    stock {initial[p, c]} → {final[p, c]}    reste {left[p, c]} → {right[p, c]}"
        for p, c in sorted(initial.keys() | final.keys())
        if (initial[p, c], left[p, c]) != (final[p, c], right[p, c])
    ] or ["Aucun écart de stock."]
