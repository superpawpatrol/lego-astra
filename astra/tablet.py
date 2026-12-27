"""Lecture locale de la notice. Aucun script, chemin ou balisage issu du modèle."""

from base64 import b64encode
from html import escape
from pathlib import Path


def data(image, kind="png"):
    return f"data:image/{kind};base64," + b64encode(image).decode("ascii")


def write_html(book, folder, progress):
    plan = book.plan
    n = len(plan.steps)
    icons = {k: data(v) for k, v in book.icons.items()}

    def parts(stock):
        return (
            '<ul class="pieces">'
            + "".join(
                f'<li><img alt="" loading="lazy" src="{icons[p, c]}"><div><strong>×{q} &nbsp; {escape(p)}</strong><small>{escape(book.colors[c])} ({c})</small></div></li>'
                for (p, c), q in stock.items()
            )
            + "</ul>"
        )

    bags = []
    for number, bag in enumerate(book.bags, 1):
        bags.append(
            f'<details><summary>Sachet {number:02} · étapes {bag.first} à {bag.last} · {bag.stock.total()} pièces</summary>{parts(bag.stock)}<a href="#etape-{bag.first}">Commencer ce sachet</a></details>'
        )

    groups = []
    for s in book.sections:
        repeat = f" · ×{s.repeat} ({s.occurrence}/{s.repeat})" if s.repeat > 1 else ""
        groups.append(
            f'<article><img alt="" loading="lazy" src="{data(s.image, "jpeg")}"><strong>{escape(s.name)}{repeat}</strong><p>'
            + " ".join(f'<a href="#etape-{i}">{i}</a>' for i in s.steps)
            + "</p></article>"
        )
    sections = (
        '<details><summary>Sous-ensembles</summary><p>Vues isolées pour vous repérer. Suivez les étapes dans l’ordre.</p><div class="groups">'
        + "".join(groups)
        + "</div></details>"
        if groups
        else ""
    )
    steps = []
    for i, (step, shot) in enumerate(zip(plan.steps, book.shots, strict=True), 1):
        progress(f"Notice interactive · étape {i} sur {n}")
        heading = " · ".join(escape(s.name) for s in book.headings(i))
        warning = (
            f'<p class="warning">{shot.hidden} pièce(s) masquée(s) sur le détail. Vérifiez la liste des ajouts.</p>'
            if shot.hidden
            else ""
        )
        repeat = book.repetition(i)
        caption = "Les flèches indiquent les emplacements. " if shot.arrows else ""
        steps.append(f"""<section id="etape-{i}">
<div class="eyebrow">Sachet {book.bag(i):02} &nbsp; / &nbsp; Étape {i:02} sur {n:02}</div>
<h2>{escape(step.label)}</h2>
{f'<p class="meta">{heading}</p>' if heading else ""}
{f'<p class="meta">{repeat} · Quantités déjà comptées</p>' if repeat else ""}
<div class="panes"><div><h3>Vue d’ensemble</h3>
<a href="etape-{i:02}.png" target="_blank" rel="noopener"><img class="view" loading="lazy" alt="Étape {i}, couleurs réelles" src="etape-{i:02}.png"></a></div>
<div><h3>Détail · {shot.angle}</h3>
<a href="ajouts-{i:02}.png" target="_blank" rel="noopener"><img class="view" loading="lazy" alt="Détail des ajouts" src="ajouts-{i:02}.png"></a>
<p>{caption}Ajouts visibles en rose.</p>{warning}</div></div>
<h3>Pièces à ajouter · {len(step.parts)}</h3>{parts(step.usage())}
</section>""")
    template = Path(__file__).with_name("tablet.html").read_text(encoding="utf-8")
    page = template.replace("@KEY@", book.key).replace("@TOTAL@", str(n))
    body = f"""<div id="cover"><div class="panes"><div>
<div class="eyebrow">Notice de montage</div><h1>{plan.usage().total()} pièces<br>{n} étapes</h1>
<p>{escape(plan.message)}</p>
<a class="primary" href="#etape-1">Commencer</a> <a id="resume" hidden>Reprendre</a></div>
<img class="view" alt="Maquette terminée" src="etape-{n:02}.png"></div>
<details><summary>Inventaire illustré · {len(icons)} références et couleurs</summary>{parts(plan.usage())}</details>
{"".join(bags)}{sections}</div>"""
    (folder / "notice.html").write_text(
        page.replace("@CONTENT@", body + "".join(steps)), encoding="utf-8"
    )
