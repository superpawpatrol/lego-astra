"""Publication d'un lot autonome, sans remplacer le projet ouvert."""

from collections import Counter
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from .progressive import Construction
from .projects import Project, State, save_project
from .stock import check_stock, write_stock


def publish_bundle(choice, stock, output, progress):
    used = sum((m.proposal.plan.usage() for m in choice.models), Counter())
    remaining = check_stock(stock, used)
    output.mkdir(parents=True, exist_ok=True)
    target = output / ("atelier-" + uuid4().hex[:12])
    with TemporaryDirectory(dir=output) as temp:
        bundle = Path(temp) / "lot"
        bundle.mkdir()
        links = []
        for i, model in enumerate(choice.models, 1):
            p = model.proposal
            allocation = p.plan.usage()
            name = f"modele-{i:02}"
            progress(f"Construction {i}/{len(choice.models)} · {model.title}")
            flow = Construction(allocation, bundle)
            try:
                flow.review(p)
                result = flow.run(False, progress, lambda n: None)
            finally:
                flow.close()
            folder = bundle / name
            result.folder.rename(folder)
            state = State(
                inventory=[(ref, c, n) for (ref, c), n in allocation.items()],
                plan=p.plan,
                step=len(p.plan.steps),
                groups=p.groups,
                program=p.program,
                assistant=False,
            )
            project = Project(name=" ".join(model.title.split()), current=state).append(
                "Assistant créatif", state
            )
            save_project(bundle / (name + ".astra"), project, folder, progress=progress)
            links.append(
                f'<article><h2>{escape(model.title)}</h2><p>{allocation.total()} pièces · {state.step} étapes · niveau {model.difficulty}/5</p><a href="{name}/notice.html">Notice interactive</a> · <a href="{name}/notice.pdf">PDF A4</a> · <a href="{name}/modele.io">Studio</a> · <a href="{name}.astra">Projet Astra</a></article>'
            )
        for name, inventory in [
            ("disponibles", stock),
            ("utilisees", used),
            ("restantes", remaining),
        ]:
            write_stock(bundle / (name + ".csv"), inventory)
        (bundle / "index.html").write_text(
            f"""<!doctype html><html lang="fr"><meta charset="utf-8">
<title>Astra · Atelier de construction</title>
<style>body{{font:18px system-ui;color:#153245;background:#f3f7fa;margin:5% auto;max-width:760px;padding:20px}}article{{background:white;padding:8px 26px 26px;margin:20px 0;border-radius:16px}}a{{color:#006656}}</style>
<h1>Atelier de construction</h1><p>{used.total()} pièces sur {stock.total()} disponibles · {remaining.total()} restantes</p>
{"".join(links)}<a href="disponibles.csv">Stock de départ</a> · <a href="utilisees.csv">Pièces utilisées</a> · <a href="restantes.csv">Stock restant</a></html>""",
            encoding="utf-8",
        )
        progress("Publication de l’atelier…")
        bundle.rename(target)
    return target
