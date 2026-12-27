"""Recette de l'optimisation, bilan intermédiaire et essais avec le catalogue Studio."""

import json
import os
import time
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PySide6.QtWidgets import QApplication

from astra.architect import compile_design, local_program, prepare
from astra.designer import Designer
from astra.gui import Window
from astra.optimise import Policy, allocate, economise, fit, quantity
from astra.progressive import Construction
from astra.quality import analyse, assess, margin, verify_variant
from astra.quality_ui import Dashboard
from astra.reinforce import correct, reinforce
from astra.scene import Checks, Scene
from astra.stock import read_stock
from astra.studio import ROOT, catalogue
from tests.test_architect import BASE, SECOND, part, program


def place(*rows):
    return {"op": "place", "parts": list(rows)}


class Substitutions(unittest.TestCase):
    def test_strict_missing_reports_counts(self):
        with self.assertRaisesRegex(ValueError, "2 × 3001"):
            fit(program(dict(BASE, part="3001", count=[2, 1, 1])), [part()])

    def test_split_rotated_and_keep_anchor(self):
        rows = [part("3003", w=2, d=2, n=2), part("3005", w=1, n=1)]
        p = fit(
            program(dict(BASE, part="3001", ry=90), dict(SECOND, part="3005")),
            rows,
            Policy.SAME,
        )
        self.assertEqual(
            p.plan.steps[0].parts,
            [("3003", 4, 0, 0, 20, 90), ("3003", 4, 0, 0, -20, 90)],
        )
        self.assertEqual(p.plan.steps[1].parts, [("3005", 4, 0, -24, 0, 0)])
        self.assertEqual(compile_design(p.program, rows).plan, p.plan)
        self.assertEqual(p.plan.usage(), quantity(rows))

    def test_plates_bottom_to_top(self):
        rows = [part("3023", n=3, h=8)]
        p = fit(program(BASE), rows, Policy.SAME)
        self.assertEqual([r[3] for r in p.plan.steps[0].parts], [16, 8, 0])
        self.assertEqual(len(p.changes), 1)

    def test_colors_require_permission(self):
        rows = [part(color=1)]
        with self.assertRaisesRegex(ValueError, "Stock insuffisant"):
            fit(program(BASE), rows, Policy.SAME)
        p = fit(program(BASE), rows, Policy.COLORS)
        self.assertEqual(p.plan.usage(), Counter({("3004", 1): 1}))
        self.assertIn("3004/4 → 1 × 3004/1", p.changes[0])

    def test_reserved_future_pieces(self):
        rows = [part("3005", n=2, w=1), part("3023", h=8, n=3)]
        p = fit(program(BASE, dict(SECOND, part="3005")), rows, Policy.SAME)
        self.assertEqual(p.plan.usage(), Counter({("3023", 4): 3, ("3005", 4): 1}))

    def test_backtracking_not_greedy(self):
        rows = [
            ("3004", 4, 0, 0, 0, 0),
            ("3005", 4, 0, 0, 0, 0),
            ("3005", 4, 0, 0, 0, 0),
        ]
        free = Counter({("3005", 4): 2, ("3023", 4): 3})
        choices = allocate(rows, free, Policy.SAME, 3)
        self.assertEqual([len(c) for c in choices], [3, 1, 1])
        self.assertEqual(free.total(), 0)

    def test_unknown_shape_is_not_inferred(self):
        with self.assertRaisesRegex(ValueError, "absente"):
            fit(program(dict(BASE, part="inconnue")), [part()], Policy.COLORS)

    def test_two_missing_pieces_become_one(self):
        pair = place(("3003", 4, -20, 0, 0, 0), ("3003", 4, 20, 0, 0, 0))
        rows = [part("3001", w=4, d=2, n=1)]
        proposal = fit(program(pair), rows, Policy.SAME)
        self.assertEqual(proposal.plan.usage(), quantity(rows))

    def test_limit_no_overdraw(self):
        self.assertIsNone(
            allocate(
                [("3004", 4, 0, 0, 0, 0)], Counter({("3005", 4): 2}), Policy.SAME, 1200
            )
        )

    def test_fusion_requires_adjacent_same_color(self):
        rows = [
            part("3003", d=2, n=2),
            part("3001", w=4, d=2, n=1),
            part("3003", d=2, n=1, color=1),
        ]
        a = ("3003", 4, -20, 0, 0, 0)
        for x, c in [(40, 4), (20, 1), (-20, 4), (0, 4), (20, 4)]:
            p = compile_design(program(place(a, ("3003", c, x, 0, 0, 0))), rows)
            if (x, c) == (20, 4):
                reduced = economise(p, rows, lambda _: None)
                self.assertEqual(reduced.plan.steps[0].parts, [("3001", 4, 0, 0, 0, 0)])
                self.assertEqual(p.plan.usage().total(), 2)
            else:
                with self.assertRaises(ValueError):
                    economise(p, rows, lambda _: None)


def boxes(geometry, links=()):
    return SimpleNamespace(
        bodies=np.array(geometry, dtype=float),
        steps=np.arange(1, len(geometry) + 1),
        plan=SimpleNamespace(steps=geometry),
        links=SimpleNamespace(stud_links=links),
        check=lambda _: Checks(set(), set(), set(), 0),
    )


class Stability(unittest.TestCase):
    def test_hull_not_bounding_rectangle(self):
        triangle = [(0, 0), (0, 80), (80, 0)]
        self.assertAlmostEqual(margin(triangle, (20, 20)), 1.0)
        self.assertLess(margin(triangle, (60, 60)), 0)
        self.assertEqual(margin(triangle, (40, 40)), 0)

    def test_future_support_does_not_hide_risk(self):
        scene = boxes(
            [
                [[0, 0, 0], [20, 24, 20]],
                [[0, -24, 0], [80, 0, 20]],
                [[60, 0, 0], [80, 24, 20]],
            ],
            [(0, 1), (2, 1)],
        )
        first, second, third = analyse(scene)
        self.assertEqual(first.center, (10, 12, 10))
        self.assertLess(second.margin, 0)
        self.assertEqual(second.overhang, [2])
        self.assertGreater(third.margin, 0)
        self.assertEqual(third.overhang, [])
        self.assertEqual(third.access, [3])
        with self.assertRaisesRegex(ValueError, "étape 2"):
            verify_variant([first, second, third])

    def test_blocked_access(self):
        scene = boxes([[[0, -24, 0], [20, 0, 20]], [[0, 0, 0], [20, 24, 20]]], [(1, 0)])
        f = analyse(scene)
        with self.assertRaisesRegex(ValueError, "pose verticale"):
            verify_variant(f)

    def test_no_success_when_one_step_invalid(self):
        scene = boxes([[[0, 0, 0], [20, 24, 20]]])
        for flags in (
            Checks({1}, set(), set(), 0),
            Checks(set(), set(), {1}, 0),
            Checks(set(), {1}, set(), 0),
            Checks(set(), set(), set(), 1),
        ):
            scene.check = lambda _, flags=flags: flags
            with self.assertRaisesRegex(ValueError, "étape 1"):
                verify_variant(analyse(scene))


class Desktop(unittest.TestCase):
    def test_dashboard_filter_and_jump(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp:
            w = Window(Path(tmp))
            d = Designer(w)
            p = compile_design(program(BASE, SECOND), [part()])
            p.frames = analyse(
                boxes([[[0, 0, 0], [20, 24, 20]], [[0, -24, 0], [40, 0, 20]]], [(0, 1)])
            )
            d.flow.stock = p.plan.usage()
            d.flow.review(p)
            q = Dashboard(d)
            try:
                self.assertEqual(q.steps.rowCount(), 2)
                self.assertEqual(q.steps.currentRow(), 1)
                q.filter.click()
                self.assertTrue(q.steps.isRowHidden(0))
                self.assertFalse(q.steps.isRowHidden(1))
                self.assertTrue(q.strengthen.isEnabled())
                self.assertFalse(q.fix.isEnabled())
                q.locate.click()
                self.assertEqual(q.action, "locate")
            finally:
                q.close()
                d.reject()
                w.close()
                app.processEvents()


@unittest.skipUnless(
    (Path(os.environ["STUDIO_DIR"]) / "data/StudioPartDefinition2.txt").exists(),
    "Studio requis",
)
class Studio(unittest.TestCase):
    def test_bridge_substitution_export(self):
        stock = read_stock(ROOT / "examples/pont-equivalents.csv")
        with patch("astra.architect.complete") as llm:
            proposal, rows, _ = prepare(
                "pont", stock, True, lambda _: None, policy=Policy.SAME
            )
            llm.assert_not_called()
        self.assertEqual(len(proposal.changes), 1)
        self.assertEqual(proposal.plan.usage(), stock)
        self.assertEqual(proposal.ends, [1, 2, 4, 5, 6, 7])
        with TemporaryDirectory() as tmp:
            flow = Construction(stock, Path(tmp))
            try:
                flow.review(proposal)
                result = flow.run(False, lambda _: None, lambda _: None)
                report = json.loads(
                    (result.folder / "qualite.json").read_text(encoding="utf-8")
                )
                self.assertEqual(len(report["etapes"]), 7)
                self.assertEqual(report["restantes"], 0)
                self.assertEqual(report["modifications"], proposal.changes)
                self.assertTrue((result.folder / "modele.io").exists())
            finally:
                flow.close()

    def test_preview_undo_no_files(self):
        app = QApplication.instance() or QApplication([])
        with TemporaryDirectory() as tmp:
            w = Window(Path(tmp))
            d = Designer(w)

            def wait():
                limit = time.monotonic() + 60
                while d.job and time.monotonic() < limit:
                    app.processEvents()
                    time.sleep(0.02)
                self.assertIsNone(d.job)

            try:
                d.prompt.setText("console")
                d.plan_btn.click()
                wait()
                original = d.flow.proposal
                d.locate(original.frames[-1])
                self.assertEqual(d.canvas.selected, {3})
                d.improve("strengthen")
                wait()
                self.assertFalse(d.flow.proposal.frames[-1].warning)
                d.undo_btn.click()
                self.assertIs(d.flow.proposal, original)
                self.assertTrue(d.flow.proposal.frames[-1].warning)
                self.assertFalse(list(Path(tmp).iterdir()))
            finally:
                d.reject()
                w.close()

    def test_fix_module(self):
        rows, _ = catalogue(Counter({("3004", 4): 2}))
        original = compile_design(program(BASE, dict(BASE, origin=[0, -32, 0])), rows)
        original.frames = analyse(Scene(original.plan))
        proposal = correct(original, rows, lambda _: None)
        self.assertEqual(proposal.plan.steps[1].parts[0][3], -24)
        self.assertTrue(original.frames[1].illegal)
        self.assertFalse(proposal.frames[1].illegal)

    def test_reinforce_console(self):
        stock = read_stock(ROOT / "examples/maison.csv")
        rows, _ = catalogue(stock)
        p = compile_design(local_program("console"), rows)
        scene = Scene(p.plan)
        assess(p, scene)
        self.assertEqual(p.frames[-1].overhang, [3])
        candidate = reinforce(p, scene, rows, lambda _: None)
        self.assertFalse(candidate.frames[-1].warning)
        self.assertEqual(
            candidate.plan.usage() - p.plan.usage(), Counter({("3003", 14): 1})
        )
        with self.assertRaises(ValueError):
            reinforce(candidate, Scene(candidate.plan), rows, lambda _: None)

    def test_reject_detached_substitution(self):
        rows, _ = catalogue(Counter({("3003", 14): 3, ("3036", 2): 1}))
        p = fit(local_program("console"), rows, Policy.SAME)
        with self.assertRaisesRegex(ValueError, "étape 3"):
            assess(p, Scene(p.plan))
        self.assertFalse(p.frames)
