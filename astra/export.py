"""Exports publiés ensemble seulement après validation des fichiers relus."""

import json
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

from .guide import color_label, prepare_guide
from .plan import Plan
from .print_guide import write_pdf
from .render import render_book
from .stock import Stock, check_stock, write_stock
from .studio import api, audit
from .tablet import write_html


@dataclass
class Result:
    plan: Plan
    folder: Path | None = None


def legend(s, step):
    return [
        f"{n} × {p} · {color_label(s, c)} ({c})" for (p, c), n in step.usage().items()
    ]


def is_large(plan: Plan) -> bool:
    return len(plan.steps) > 40 or plan.usage().total() > 200


class Assembly:
    """Transactions par sous-ensemble. Un seul fichier de référence validé, en espace temporaire."""

    def __init__(self, plan, stock, out):
        if not plan.steps:
            raise ValueError("Aucune étape à construire.")
        self.stock = stock.copy()
        check_stock(self.stock, plan.usage())
        self.out = out
        self.large = is_large(plan)
        self.suffix = ".ldr" if self.large else ".io"
        self.steps = []
        self.reports = []
        self.counts = Counter()
        self.server = api()
        out.mkdir(exist_ok=True, parents=True)
        self.tmp = tempfile.TemporaryDirectory(dir=out, prefix=".travail-")
        self.base = Path(self.tmp.name)
        self.reference = self.base / ("valide" + self.suffix)

    def close(self):
        self.tmp.cleanup()

    def compatible(self, plan):
        return (
            self.large == is_large(plan) and self.steps == plan.steps[: len(self.steps)]
        )

    def advance(self, plan, end, progress):
        if not self.compatible(plan) or not len(self.steps) < end <= len(plan.steps):
            raise ValueError("Le plan ou la plage d’étapes a changé.")
        check_stock(self.stock, plan.usage())
        s = self.server
        cumulative = self.counts.copy()
        batch = []
        with tempfile.TemporaryDirectory(dir=self.base) as tmp:
            work = Path(tmp) / ("modele" + self.suffix)
            if self.steps:
                copyfile(self.reference, work)
            else:
                s.create_model(str(work), name="Astra", author="Astra")
            for index in range(len(self.steps), end):
                i = index + 1
                step = plan.steps[index]
                progress(f"Contrôle de l’étape {i} sur {len(plan.steps)}")
                cumulative.update(step.usage())
                try:
                    s.add_parts(str(work), step.specs(), new_step=i > 1)
                    batch.append(audit(s, work, cumulative, self.stock))
                except ValueError as exc:
                    raise ValueError(f"Étape {i} — {exc}") from exc
            progress(f"Validation des étapes jusqu’à {end}")
            work.replace(self.reference)
        self.steps = plan.steps[:end]
        self.reports.extend(batch)
        self.counts = cumulative

    def publish(self, plan, progress, program=None, quality=None, groups=()):
        if not self.steps or self.steps != plan.steps or self.counts != plan.usage():
            raise ValueError(
                "Toutes les étapes doivent être validées avant publication."
            )
        s = self.server
        reports = self.reports
        used = self.counts
        stock = self.stock
        left = check_stock(stock, used)
        large = self.large
        name = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:6]
        with tempfile.TemporaryDirectory(dir=self.base) as tmp:
            folder = Path(tmp) / "export"
            folder.mkdir()
            work = Path(tmp) / ("modele" + self.suffix)
            copyfile(self.reference, work)
            if quality:
                (folder / "qualite.json").write_text(
                    json.dumps(quality, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            if program:
                (folder / "architecture.json").write_text(
                    program.model_dump_json(indent=2), encoding="utf-8"
                )
            progress("Vérification des fichiers Studio et LDraw")
            ldr = Path(tmp) / "modele.ldr"
            studio = Path(tmp) / "modele.io"
            if large:
                ldr_report = reports[-1]
                s.convert_model(str(ldr), str(studio))
                final_io = audit(s, studio, used, stock)
            else:
                s.convert_model(str(work), str(ldr))
                ldr_report = audit(s, ldr, used, stock)
                final_io = reports[-1]
            studio.replace(folder / studio.name)
            ldr.replace(folder / ldr.name)
            for file, items in [
                ("utilisees", used),
                ("restantes", left),
                ("set", stock),
            ]:
                write_stock(folder / f"{file}.csv", items)
            book = prepare_guide(plan, groups)
            render_book(s, folder / "modele.ldr", folder, progress, book)
            write_pdf(book, folder, progress)
            write_html(book, folder, progress)
            (folder / "controles.json").write_text(
                json.dumps(
                    {
                        "io": reports if not large else [final_io],
                        "ldr": ldr_report,
                        "etapes": reports,
                        "format_etapes": "ldr" if large else "io",
                    },
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            (folder / "plan.json").write_text(
                plan.model_dump_json(indent=2), encoding="utf-8"
            )
            progress("Publication de la notice et des maquettes")
            folder.rename(self.out / name)
        return Result(plan, self.out / name)


def build(
    plan: Plan, stock: Stock, out: Path, progress=lambda _: None, *, groups=()
) -> Result:
    assembly = Assembly(plan, stock, out)
    try:
        assembly.advance(plan, len(plan.steps), progress)
        return assembly.publish(plan, progress, groups=groups)
    finally:
        assembly.close()
