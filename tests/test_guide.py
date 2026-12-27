"""Contrats des notices A4 et interactives indépendants de Studio sauf essai réel."""

import os
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from zipfile import ZipFile

import numpy as np
from PIL import Image

from astra.export import build
from astra.guide import Shot, encoded, prepare_guide
from astra.plan import Plan, Step, house
from astra.print_guide import write_pdf
from astra.projects import Group, Project, State, assets, read_project, save_project
from astra.render import View, choose
from astra.tablet import write_html
from astra.tower import lighthouse


def noop(message):
    pass


def mock_guide(folder, plan, groups=()):
    book = prepare_guide(plan, groups)
    image = Image.new("RGB", (120, 80), "#e5e5e5")
    for section in book.sections:
        section.image = encoded(image, "JPEG")
    for pair in plan.usage():
        book.icons[pair] = encoded(image)
        book.colors[pair[1]] = "Bleu"
    for i in range(1, len(plan.steps) + 1):
        book.shots.append(Shot("Avant droit", 1, 2))
        for stem in ("etape", "ajouts"):
            image.save(folder / f"{stem}-{i:02}.png")
    return book


class Contents(unittest.TestCase):
    def test_sachets_conserve_inventory(self):
        plan = lighthouse()
        book = prepare_guide(plan)
        self.assertEqual(sum((b.stock for b in book.bags), Counter()), plan.usage())
        self.assertEqual(
            [i for bag in book.bags for i in range(bag.first, bag.last + 1)],
            list(range(1, 201)),
        )
        self.assertTrue(
            all(
                bag.last - bag.first < 10 and bag.stock.total() <= 50
                for bag in book.bags
            )
        )

    def test_big_step_indivisible(self):
        parts = [("3004", 4, 0, 0, i * 20, 0) for i in range(60)]
        step = Step(label="Base", parts=parts)
        book = prepare_guide(
            Plan(
                message="Test",
                steps=[step] + [Step(label="Bloc", parts=parts[:1])] * 11,
            )
        )
        self.assertEqual([b.stock.total() for b in book.bags], [60, 10, 1])

    def test_repeated_groups_and_patterns(self):
        plan = house()
        groups = [Group(name="A", ids=[2, 3, 4, 5]), Group(name="B", ids=[6, 7, 8, 9])]
        book = prepare_guide(plan, groups)
        self.assertEqual(book.sections[1].repeat, 2)
        self.assertEqual(book.headings(3)[0].name, "B")
        self.assertIn("×2", book.repetition(2))
        self.assertEqual(book.repetition(5), "")
        plan.steps[2].parts[0] = ("3001", 4, -40, -48, 0, 90)
        self.assertFalse(prepare_guide(plan).repetition(2))

    def test_more_visible_parts_before_larger_area(self):
        a, b, c = Mock(), Mock(), Mock()
        a.score.return_value = (1, 100)
        b.score.return_value = (2, 16)
        c.score.return_value = (2, 15)
        self.assertEqual(choose([a, b, c], 0), (1, 2))
        self.assertEqual(choose([a, b, c], 2), (2, 2))

    def test_arrows_and_unseen_parts(self):
        v = View(Mock(), np.array([[0, 0, 0], [20, 24, 40]]), 30, 25)
        v.owner[200:250, 100:200] = 1
        v.owner[200:250, 400:500] = 2
        v.last = v.owner != 0
        v.depth[v.last] = 1.0
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "detail.png"
            self.assertEqual(v.save(out, True), 2)
            v.last.fill(False)
            self.assertEqual(v.save(out, True), 0)

    def test_navigation_and_escaping(self):
        plan = house()
        plan.message = "<script>attaque()</script>"
        plan.steps[0].label = "A & B"
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            book = mock_guide(folder, plan, [Group(name="<a>", ids=[1])])
            write_html(book, folder, noop)
            text = (folder / "notice.html").read_text(encoding="utf-8")
            self.assertNotIn(plan.message, text)
            for value in (
                "A &amp; B",
                "&lt;a&gt;",
                "data:image/png;base64,",
                "masquée",
                "Mode enfant",
                "notice.pdf",
                "Reprendre",
                "localStorage",
                book.key,
            ):
                self.assertIn(value, text)
            self.assertNotEqual(book.key, prepare_guide(house()).key)
            self.assertEqual(text.count("<section"), 7)
            self.assertNotIn("https://", text)

    def test_multipage_pdf(self):
        plan = Plan(
            message="Essai",
            steps=[
                Step(
                    label="Placement",
                    parts=[(str(3000 + i), 1, i * 20, 0, 0, 0) for i in range(21)],
                )
            ],
        )
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            book = mock_guide(folder, plan, [Group(name="Groupe A", ids=[2, 4, 6])])
            write_pdf(book, folder, noop)
            pdf = (folder / "notice.pdf").read_bytes()
            self.assertTrue(pdf.startswith(b"%PDF-"))
            self.assertIn(b"%%EOF", pdf[-30:])
            self.assertIn(b"/Outlines", pdf)
            self.assertIn(b"/Count 7", pdf)

    def test_legacy_and_missing_pdf(self):
        plan = house()
        state = State(
            plan=plan, inventory=[(p, c, n) for (p, c), n in plan.usage().items()]
        )
        project = Project(current=state)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for filename in assets(plan):
                (folder / filename).write_bytes(b"test")
            (folder / "plan.json").write_text(plan.model_dump_json(), encoding="utf-8")
            path = folder / "test.astra"
            save_project(path, project, folder)
            self.assertEqual(read_project(path), project)
            with ZipFile(path) as src:
                for legacy in (False, True):
                    copy = folder / f"{legacy}.astra"
                    with ZipFile(copy, "w") as dst:
                        for name in src.namelist():
                            if name != "export/notice.pdf":
                                dst.writestr(
                                    name,
                                    b"portable"
                                    if name == "format" and legacy
                                    else src.read(name),
                                )
                    if legacy:
                        self.assertEqual(read_project(copy), project)
                    else:
                        with self.assertRaises(ValueError):
                            read_project(copy)

    @unittest.skipUnless(
        (Path(os.environ["STUDIO_DIR"]) / "data/StudioPartDefinition2.txt").exists(),
        "Studio requis",
    )
    def test_failed_pdf_keeps_output_clean(self):
        plan = Plan(message="Maison", steps=house().steps[:1])
        with (
            TemporaryDirectory() as tmp,
            patch("astra.export.write_pdf", side_effect=OSError("Disque plein")),
        ):
            with self.assertRaises(OSError):
                build(plan, plan.usage(), Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])
