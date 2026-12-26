"""Contrats du programme V2, de l'approbation et des transactions de montage."""

import json
import os
import time
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
from PySide6.QtWidgets import QApplication, QSpinBox

from astra.architect import adjusted, compile_design, local_program, prepare, suggest
from astra.assistant import placements
from astra.designer import Designer
from astra.gui import Window
from astra.operations import Blueprint, Module
from astra.parameters import Editor
from astra.plan import house
from astra.progressive import Construction
from astra.projects import Project, State, read_project, save_project
from astra.providers import Config, ProviderError
from astra.stock import read_stock
from astra.studio import ROOT, catalogue
from astra.tower import lighthouse
from astra.usage import session


def part(ref="3004", n=20, w=2, d=1, h=24, color=4):
    return {
        "part": ref,
        "color": color,
        "qty": n,
        "xmin": -10 * w,
        "xmax": 10 * w,
        "ymin": 0,
        "ymax": h,
        "zmin": -10 * d,
        "zmax": 10 * d,
    }


def program(*ops):
    return Blueprint(
        message="Essai",
        modules=[
            {"name": f"Module {i}", "operations": [op]} for i, op in enumerate(ops, 1)
        ],
    )


BASE = {"op": "foundation", "part": "3004", "color": 4, "origin": [0, 0, 0]}
SECOND = {"op": "stack", "part": "3004", "color": 4, "anchor": 1}
CONFIG = Config(
    model="essai",
    base_url="http://127.0.0.1:1234/v1",
    provider="lmstudio",
    attempts=2,
    caveman=False,
)


class Compiler(unittest.TestCase):
    def test_examples_capacity(self):
        rows = [
            part("3004", n=n, color=c)
            for (_, c), n in read_stock(ROOT / "examples/phare.csv").items()
        ]
        p = compile_design(local_program("phare"), rows)
        self.assertEqual(p.size, (320, 960, 320))
        self.assertEqual(len(p.groups), 12)
        self.assertEqual(p.ends[-1], 200)
        self.assertEqual(
            [s.parts for s in p.plan.steps], [s.parts for s in lighthouse().steps]
        )
        self.assertEqual([i for g in p.groups for i in g.ids], list(range(1, 1201)))

    def test_grid_copy_stack_and_mirror(self):
        p = compile_design(
            program(
                dict(BASE, count=[2, 2, 1], ry=90),
                {
                    "op": "copy",
                    "source": 1,
                    "delta": [60, 0, 0],
                    "copies": 2,
                    "mirror": "z",
                },
                SECOND,
            ),
            [part()],
        )
        self.assertEqual(p.plan.steps[0].parts[1][2:5], (0, 0, -40))
        self.assertEqual(p.plan.steps[3].parts[1][2:5], (60, -24, 40))
        self.assertEqual(p.plan.steps[-1].parts[0][2:5], (0, -24, 0))
        self.assertEqual(p.plan.usage().total(), 13)
        self.assertEqual(p.ends, [2, 6, 7])

    def test_wall_staggered(self):
        p = compile_design(
            program(
                {
                    "op": "build_wall",
                    "origin": [0, -24, 0],
                    "length": 8,
                    "height": 2,
                    "color": 4,
                }
            ),
            [part("3010", w=4), part()],
        )
        a, b = p.plan.steps
        self.assertEqual([r[0] for r in a.parts], ["3010", "3010"])
        self.assertEqual([r[0] for r in b.parts], ["3004", "3010", "3004"])

    def test_wall_opening_rotation_and_backtracking(self):
        wall = {
            "op": "build_wall",
            "origin": [10, -24, 20],
            "ry": 90,
            "length": 6,
            "height": 2,
            "color": 4,
            "openings": [[2, 0, 2, 1]],
        }
        p = compile_design(
            program(wall), [part(n=2), part("3622", w=3, n=2), part("3010", w=4, n=1)]
        )
        self.assertEqual([r[4] for r in p.plan.steps[0].parts], [10, -70])
        self.assertEqual([r[0] for r in p.plan.steps[1].parts], ["3622", "3622"])
        for holes in ([[5, 0, 2, 1]], [[2, 0, 2, 1], [2, 0, 1, 1]], [[0, 0, 6, 1]]):
            with self.assertRaises(ValueError):
                compile_design(program(dict(wall, openings=holes)), [part()])

    def test_reject_invalid_contracts_and_limits(self):
        for op in [
            dict(BASE, ry=45),
            dict(BASE, run="shell"),
            dict(BASE, color=True),
            dict(BASE, count=[1, 0, 1]),
            dict(BASE, count=[1200, 1200, 1200]),
            dict(BASE, count=[1, 201, 1]),
            dict(BASE, color=15),
            dict(BASE, origin=[1.25, 2, 3]),
            {"op": "copy", "source": 1},
            SECOND,
            {"op": "exec"},
        ]:
            with self.subTest(op=op), self.assertRaises(ValueError):
                compile_design(program(op), [part(n=1400)])
        with self.assertRaisesRegex(ValueError, "Sous-ensemble 2.*Stock insuffisant"):
            compile_design(program(BASE, SECOND), [part(n=1)])

    def test_proposal_without_parts(self):
        p = compile_design(
            Blueprint(message="Inventaire insuffisant", modules=[]), [part()]
        )
        self.assertFalse(p.ends)
        self.assertFalse(p.plan.steps)
        with self.assertRaisesRegex(ValueError, "Set vide"):
            prepare("x", Counter(), True, print)

    def test_v1_compatibility_and_v2_resume(self):
        state = State(
            inventory=[("3004", 4, 1)],
            program=program(BASE),
            plan=compile_design(program(BASE), [part()]).plan,
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "tour.astra"
            save_project(path, Project(current=state), compact=True)
            self.assertEqual(read_project(path).current, state)
        legacy = {
            "schema_version": 1,
            "application": "1.5.0",
            "current": {"inventory": [["3004", 4, 1]]},
        }
        self.assertIsNone(
            Project.model_validate_json(json.dumps(legacy)).current.program
        )


class Architect(unittest.TestCase):
    def test_protocol_and_stock_retry(self):
        sent = []

        def answer(request):
            sent.append(json.loads(request.content))
            p = program(BASE, SECOND) if len(sent) == 1 else program(BASE)
            return httpx.Response(
                200, json={"choices": [{"message": {"content": p.model_dump_json()}}]}
            )

        clients = [
            httpx.Client(transport=httpx.MockTransport(answer)) for _ in range(2)
        ]
        entries = []
        with (
            patch("astra.architect.Config.load", return_value=CONFIG),
            patch("astra.providers.httpx.Client", side_effect=clients),
            session(entries),
        ):
            p = suggest("socle", [part(n=1)], lambda _: None)
        self.assertEqual(len(sent), 2)
        self.assertEqual(entries[-1]["operation"], "Correction")
        self.assertIn("Stock insuffisant", sent[1]["messages"][-1]["content"])
        self.assertEqual(p.plan.usage().total(), 1)

    def test_only_one_module_changes(self):
        original = program(BASE, SECOND)
        replacement = Module(name="Pilier", operations=[dict(SECOND, dx=20)])
        with (
            patch("astra.architect.Config.load", return_value=CONFIG),
            patch(
                "astra.architect.complete", return_value=replacement.model_dump_json()
            ),
        ):
            p = suggest(
                "déplacer", [part()], lambda _: None, current=original, repair=1
            )
        self.assertEqual(p.program.modules[0], original.modules[0])
        self.assertEqual(p.program.modules[1], replacement)
        self.assertNotEqual(original.modules[1], replacement)

    def test_transport_no_retry(self):
        with (
            patch("astra.architect.Config.load", return_value=CONFIG),
            patch("astra.architect.complete", side_effect=ProviderError("429")) as llm,
            self.assertRaises(ProviderError),
        ):
            suggest("tour", [part()], lambda _: None)
        llm.assert_called_once()

    def test_no_execution_or_implicit_export(self):
        with (
            patch("astra.architect.Config.load", return_value=CONFIG),
            patch("astra.architect.complete", return_value='{"cmd":"go"}'),
            self.assertRaisesRegex(ValueError, "Aucune proposition"),
        ):
            suggest("x", [part()], lambda _: None)


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = Window(Path(tmp.name))
        self.addCleanup(self.w.close)
        self.d = Designer(self.w)
        self.addCleanup(self.d.reject)

    def test_editor_no_build(self):
        d = self.d
        d.rows = [part()]
        editor = Editor(d, program(BASE, SECOND))
        self.addCleanup(editor.close)
        editor.select.setCurrentIndex(1)
        spin = next(
            i
            for i in editor.scroll.widget().findChildren(QSpinBox)
            if i.accessibleName() == "Décalage X"
        )
        spin.setValue(20)
        editor.advanced.click()
        self.assertIn('"dx": 20', editor.raw.toPlainText())
        editor.validate()
        self.assertEqual(editor.program.modules[1].operations[0].dx, 20)
        self.assertIsNone(d.flow.workspace)
        self.assertFalse(d.build_btn.isEnabled())

    def test_invalid_module_does_not_replace_plan(self):
        p = program(BASE)
        self.d.rows = [part()]
        editor = Editor(self.d, p)
        self.addCleanup(editor.close)
        editor.advanced.click()
        editor.raw.setPlainText('{"message":"x","modules":[]}')
        editor.validate()
        self.assertTrue(editor.error.text())
        self.assertEqual(editor.result(), 0)


@unittest.skipUnless(
    (Path(os.environ["STUDIO_DIR"]) / "data/StudioPartDefinition2.txt").exists(),
    "Studio requis",
)
class Studio(unittest.TestCase):
    def test_house_demo(self):
        stock = read_stock(ROOT / "examples/maison.csv")
        with patch("astra.architect.complete") as provider:
            p, _, _ = prepare("maison", stock, True, lambda _: None)
            provider.assert_not_called()
        self.assertEqual(placements(p.plan), placements(house()))
        self.assertEqual(p.ends, [1, 2, 3, 6, 7])

    def test_bridge_demo(self):
        stock = read_stock(ROOT / "examples/maison.csv")
        with patch("astra.architect.complete") as provider:
            p, _, _ = prepare("passerelle", stock, True, lambda _: None)
            provider.assert_not_called()
        self.assertEqual(len(p.groups), 6)
        self.assertEqual(len(p.plan.steps), 7)
        self.assertEqual(p.plan.usage().total(), 10)
        self.assertEqual((stock - p.plan.usage()).total(), 11)

    def test_progressive_rollback_and_correction(self):
        stock = Counter({("3004", 4): 2})
        rows, _ = catalogue(stock)
        broken = compile_design(program(BASE, dict(BASE, origin=[0, -32, 0])), rows)
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            flow = Construction(stock, out)
            try:
                flow.review(broken)
                self.assertIsNone(flow.workspace)
                seen = []
                self.assertIsNone(flow.run(True, lambda _: None, seen.append))
                path = flow.workspace.reference
                checkpoint = path.read_bytes()
                with self.assertRaisesRegex(ValueError, "Étape 2"):
                    flow.run(False, lambda _: None, seen.append)
                self.assertEqual(flow.done, 1)
                self.assertEqual(path.read_bytes(), checkpoint)
                self.assertFalse(list(out.glob("*/modele.io")))
                corrected, _ = adjusted(broken, 1, rows, lambda _: None)
                flow.review(corrected)
                self.assertEqual(flow.done, 1)
                result = flow.run(False, lambda _: None, seen.append)
                self.assertEqual(seen, [1, 2])
                self.assertEqual(result.plan.steps[1].parts[0][3], -24)
                self.assertTrue((result.folder / "modele.io").exists())
                self.assertTrue((result.folder / "architecture.json").exists())
            finally:
                flow.close()

    def test_real_approval_dialog(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp:
            w = Window(Path(tmp))
            d = Designer(w)

            def wait():
                deadline = time.monotonic() + 80
                while d.job and time.monotonic() < deadline:
                    app.processEvents()
                    time.sleep(0.02)
                self.assertIsNone(d.job)

            try:
                d.plan_btn.click()
                wait()
                self.assertTrue(d.build_btn.isEnabled(), d.status.text())
                self.assertFalse(list(Path(tmp).iterdir()))
                d.canvas.picked.emit({19})
                self.assertEqual(d.list.currentRow(), 4)
                self.assertEqual(d.canvas.selected, {19})
                self.assertFalse(d.adjust_btn.isEnabled())
                d.highlight.setChecked(False)
                self.assertFalse(d.canvas.selected)
                d.mode.setChecked(True)
                d.build_btn.click()
                wait()
                self.assertEqual(d.flow.done, 1)
                self.assertIsNone(d.result)
                self.assertIsNone(w.current)
            finally:
                d.reject()
                w.close()
            self.assertEqual(list(Path(tmp).iterdir()), [])
