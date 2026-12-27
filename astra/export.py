"""Exports publiés ensemble seulement après validation des fichiers relus."""

import json
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from html import escape
from pathlib import Path
from shutil import copyfile
from uuid import uuid4

from .plan import Plan
from .render import render_book
from .stock import Stock, check_stock, write_stock
from .studio import api, audit


@dataclass
class Result:
    plan: Plan
    folder: Path | None = None


def color_label(s, c):
    return {0: "Noir", 1: "Bleu", 2: "Vert", 4: "Rouge", 14: "Jaune", 15: "Blanc"}.get(
        c, s.color_name(c)
    )


def legend(s, step):
    return [
        f"{n} × {p} · {color_label(s, c)} ({c})" for (p, c), n in step.usage().items()
    ]


def manual(s, plan: Plan, folder: Path):
    cards = []
    large = is_large(plan)
    nav = ""
    if large:
        links = "".join(
            f'<a href="#etape-{i}">{i}</a>'
            for i in [1, *range(10, len(plan.steps) + 1, 10)]
        )
        nav = f'<nav aria-label="Aller à une étape">Accès rapide {links}</nav>'
    for i, step in enumerate(plan.steps, 1):
        parts = "".join(f"<li>{escape(label)}</li>" for label in legend(s, step))
        cards.append(f"""<section id="etape-{i}">
        <div><small>ÉTAPE {i:02} / {len(plan.steps):02}</small>
        <h2>{escape(step.label)}</h2><h3>Pièces à ajouter</h3><ul>{parts}</ul>
        <p>Les ajouts visibles apparaissent en rose sur la vue {"du dessus" if large else "de repérage"}.</p></div>
        <figure><img loading="lazy" alt="Étape {i}, couleurs réelles" src="etape-{i:02}.png">
        <img loading="lazy" alt="Ajouts en rose" src="ajouts-{i:02}.png"></figure></section>""")
    html = (
        """<!doctype html><html lang="fr"><meta charset="UTF-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Astra · Notice de montage</title>
    <style>
    *{box-sizing:border-box}body{margin:0 auto;padding:24px;max-width:1060px;background:#eef2f6;
    color:#14283a;font:17px/1.5 "Segoe UI",sans-serif}header,section{border-radius:18px;padding:4%;margin-bottom:20px}
    header{background:#102e40;color:white}header small{color:#7eeed3}small{font-weight:bold;letter-spacing:2px;color:#007562}
    section{background:white;display:grid;grid-template-columns:38% 58%;gap:4%;align-items:center}
    h2{line-height:1.28;margin:10px 0 25px}h3{font-size:16px;margin-bottom:8px}ul{padding:0;list-style:none}
    li{border-top:1px solid #dfe5ec;padding:8px 0;font-weight:600}p{font-size:15px}
    figure{margin:0}img{border-radius:12px;width:100%;display:block}img+img{width:53%;margin:12px auto}
    nav{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:20px}
    nav a{padding:.25em .6em;background:white;color:#06715d;border-radius:6px}
    @media print{nav{display:none}}
    @media(max-width:680px){section{display:block}}
    @page{size:A4;margin:12mm}@media print{body{padding:0;background:white;font-size:12pt}header{color:#123;background:white}
    header small{color:#123}section{break-inside:avoid;break-after:page;padding:0;display:grid}
    section:last-child{break-after:auto}figure{max-width:95mm}}
    </style><header><small>ASTRA &nbsp; / &nbsp; NOTICE DE MONTAGE</small>
    """
        + f"<h1>{plan.usage().total()} pièces · {len(cards)} étapes</h1><p>{escape(plan.message)}</p></header>"
        + nav
        + "".join(cards)
        + "</html>"
    )
    (folder / "notice.html").write_text(html, encoding="utf-8")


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
        self.images = self.base / "images"
        self.images.mkdir()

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
                    added = s.add_parts(str(work), step.specs(), new_step=i > 1)
                    batch.append(audit(s, work, cumulative, self.stock))
                except ValueError as exc:
                    raise ValueError(f"Étape {i} — {exc}") from exc
                if not self.large:
                    for stem, ids in [("etape", None), ("ajouts", added["ids"])]:
                        image = s.render_model(
                            str(work), width=920, height=660, highlight_ids=ids
                        )
                        (self.images / f"{stem}-{i:02}.png").write_bytes(image.data)
            progress(f"Validation des étapes jusqu’à {end}")
            work.replace(self.reference)
        self.steps = plan.steps[:end]
        self.reports.extend(batch)
        self.counts = cumulative

    def publish(self, plan, progress, program=None, quality=None):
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
            if not large:
                for i in range(1, len(self.steps) + 1):
                    for stem in ("etape", "ajouts"):
                        filename = f"{stem}-{i:02}.png"
                        copyfile(self.images / filename, folder / filename)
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
                render_book(s, ldr, folder, progress)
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
            manual(s, plan, folder)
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


def build(plan: Plan, stock: Stock, out: Path, progress=lambda _: None) -> Result:
    assembly = Assembly(plan, stock, out)
    try:
        assembly.advance(plan, len(plan.steps), progress)
        return assembly.publish(plan, progress)
    finally:
        assembly.close()
