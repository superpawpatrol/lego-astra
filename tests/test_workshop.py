"""Contrats de l'atelier 3D, y compris sans bibliothèque Studio ni carte graphique."""

import importlib.util
import os
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from astra.assistant import design
from astra.export import Result, build
from astra.gui import Window
from astra.plan import Plan, Step, house
from astra.scene import Camera, Checks, Frame, Mesh, Scene, revise
from astra.studio import VENDOR
from astra.tower import lighthouse
from astra.viewport import Renderer, Software
from astra.workshop import Workshop


def sample():
    return Plan(
        message="Essai",
        steps=[
            Step(label="Base", parts=[("3001", 4, -16, 0, 0, 0)]),
            Step(label="Haut", parts=[("3001", 4, 16, -6, 0, 0)]),
        ],
    )


def fixture(plan):
    rows = [row for step in plan.steps for row in step.parts]
    positions = np.array([r[2:5] for r in rows], dtype="f4")
    mesh = Mesh(
        np.array([[[-10, 9, 0], [10, 9, 0], [0, -9, 0]]], dtype="f4"),
        np.array([[0.9, 0.1, 0.2, 1]], dtype="f4"),
    )
    return SimpleNamespace(
        plan=plan,
        rows=rows,
        steps=np.arange(1, len(rows) + 1),
        center=np.zeros(3),
        radius=42,
        rotation=np.array([np.eye(3)] * len(rows)),
        centers=positions,
        positions=positions,
        meshes={("3001", 4): mesh},
        names={"3001": "Brique"},
        shades={4: "Rouge"},
        check=lambda step: Checks(set(), set(), set(), 0),
    )


class Contracts(unittest.TestCase):
    def test_edit_copy_limits_and_empty_steps(self):
        plan = house()
        updated = revise(plan, {19}, (20, 0, -10), -90)
        self.assertEqual(updated.steps[-1].parts[0], ("3005", 0, 30, -120, 20, 270))
        self.assertEqual(plan.steps[-1].parts[0][2], 10)
        self.assertEqual(plan.usage(), updated.usage())
        self.assertEqual(len(revise(updated, {19}, delete=True).steps), 6)
        with self.assertRaises(ValueError):
            revise(plan, set(range(1, 20)), delete=True)
        with self.assertRaises(ValueError):
            revise(plan, {19}, (100000, 0, 0))

    def test_camera_zoom_and_filters(self):
        camera = Camera()
        np.testing.assert_allclose(
            camera.axes() @ camera.axes().T, np.eye(3), atol=1e-6
        )
        camera.magnify(2, np.array([15, 12]))
        np.testing.assert_allclose(camera.pan, [-15, -12])
        scene = fixture(sample())

        def instances(step=2, selected=None, **kwargs):
            return Frame(
                scene, camera, step, (300, 300), selected or set(), **kwargs
            ).batches["3001", 4]

        self.assertEqual(len(instances(step=1)), 1)
        self.assertEqual(instances(cut=0)[-1][-1], 1)
        self.assertEqual(len(instances(selected={2}, isolate=True)), 1)
        self.assertLess(instances(drop=1)[1][1], -6)
        self.assertGreater(instances(explode=1)[1][0], 16)
        scene.check = lambda step: Checks({1}, {2}, set(), 0)
        self.assertEqual(instances()[0][5:8], (1, 0.065, 0.09))
        self.assertEqual(instances()[1][5:8], (1, 0.54, 0.04))
        self.assertEqual(instances(selected={2})[1][5:8], (0.04, 0.85, 0.96))
        self.assertEqual(
            instances(highlight=True, diagnose=False)[1][5:8], (1, 0.18, 0.58)
        )

    def test_protect_placements_outside_selection(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "config.json"
            cfg.write_text(
                '{"base_url":"http://127.0.0.1:8080/v1","model":"test","attempts":2,"caveman":false}'
            )
            plan = sample()
            invalid = revise(plan, {1}, turn=90)
            valid = revise(plan, {2}, turn=-90)
            with (
                patch(
                    "astra.assistant.catalogue",
                    return_value=([{"part": "3001", "color": 4, "qty": 2}], []),
                ),
                patch(
                    "astra.assistant.complete",
                    side_effect=[invalid.model_dump_json(), valid.model_dump_json()],
                ) as llm,
                patch("astra.assistant.build") as export,
            ):
                design(
                    "tourner",
                    plan.usage(),
                    [],
                    False,
                    root,
                    config=cfg,
                    selection=(plan, {2}),
                )
                self.assertIn("hors sélection", llm.call_args.args[1][-1]["content"])
                self.assertIn("sélectionnés : 2", llm.call_args.args[1][0]["content"])
                self.assertEqual(
                    llm.call_args.args[1][2]["content"], plan.model_dump_json()
                )
                export.assert_called_once()
                self.assertEqual(export.call_args.args[0], valid)


class Interface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = Window()
        self.addCleanup(self.window.close)
        self.enterContext(patch("astra.workshop.Scene", side_effect=fixture))
        self.enterContext(
            patch("astra.canvas.Renderer", side_effect=RuntimeError("Sans OpenGL"))
        )
        spec = importlib.util.spec_from_file_location(
            "raster", VENDOR / "studio_render.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.enterContext(
            patch(
                "astra.viewport.api", return_value=SimpleNamespace(studio_render=module)
            )
        )
        self.window.demo = sample()
        self.d = Workshop(self.window, self.window.demo, 2)
        self.addCleanup(self.d.accept)
        self.d.show()
        self.app.processEvents()
        self.c = self.d.canvas
        self.assertEqual(self.d.engine.text(), "Processeur")

    def test_pixels_click_ctrl_rect_pan_and_rotation(self):
        c = self.c

        def pixel(i):
            y, x = np.argwhere(c.ids == i).mean(axis=0).astype(int)
            return QPoint(int(x), int(y))

        left = Qt.MouseButton.LeftButton
        QTest.mouseClick(c, left, pos=pixel(1))
        self.assertEqual(c.selected, {1})
        QTest.mouseClick(c, left, Qt.KeyboardModifier.ControlModifier, pixel(2))
        self.assertEqual(c.selected, {1, 2})
        self.d.clear.click()
        QTest.mousePress(c, left, Qt.KeyboardModifier.ShiftModifier, QPoint(1, 1))
        QTest.mouseRelease(
            c,
            left,
            Qt.KeyboardModifier.ShiftModifier,
            QPoint(c.width() - 2, c.height() - 2),
        )
        self.assertEqual(c.selected, {1, 2})
        for b in [left, Qt.MouseButton.RightButton]:
            QTest.mousePress(c, b, pos=QPoint(5, 5))
            QTest.mouseRelease(c, b, pos=QPoint(65, 35))
        np.testing.assert_allclose(c.camera.pan, [60, 30])
        self.assertNotEqual(c.camera.az, 34)
        self.d.xray.click()
        self.d.spread.setValue(30)
        self.d.cut.setValue(1)
        self.app.processEvents()
        self.assertEqual(set(np.unique(c.ids)), {0, 1})

    def test_named_subset_remap_and_undo(self):
        d = self.d
        d.select({2})
        with patch("astra.workshop.QInputDialog.getText", return_value=("Toit", True)):
            d.group_btn.click()
        self.assertEqual(d.groups[0].name, "Toit")
        d.select({1})
        d.edit(delete=True)
        self.assertEqual(d.groups[0].ids, [1])
        d.revert()
        d.seek(1)
        d.subset(1)
        self.assertEqual(d.canvas.selected, {2})
        self.assertEqual(d.canvas.step, 2)
        d.revert(True)
        self.assertFalse(d.groups)

    def test_playback_draft_and_undo(self):
        d = self.d
        d.play.click()
        self.assertEqual(self.c.step, 1)
        self.assertTrue(d.timer.isActive())
        d.start -= 2
        d.tick()
        self.assertEqual(self.c.step, 2)
        d.start -= 2
        d.tick()
        self.assertFalse(d.timer.isActive())
        d.pick.setValue(2)
        d.edit(turn=90)
        self.assertEqual(self.c.scene.rows[1][-1], 90)
        d.edit(delete=True)
        self.assertEqual(d.number.maximum(), 1)
        d.undo.click()
        self.assertEqual(self.c.selected, {2})
        d.reset.click()
        self.assertEqual(self.c.scene.plan, sample())
        d.timeline.setValue(1)
        self.assertFalse(self.c.selected)

    def test_handoff_requires_send(self):
        self.d.hide()

        def choose():
            dialog = QApplication.activeModalWidget()
            dialog.pick.setValue(1)
            dialog.ask.click()

        QTimer.singleShot(0, choose)
        self.window.open3d.click()
        self.assertEqual(self.window.selection, (sample(), {1}))
        self.assertIsNone(self.window.worker)
        self.window.unlock.click()
        self.assertIsNone(self.window.selection)
        self.window.clear_set()
        self.assertFalse(self.window.open3d.isEnabled())

    def test_failed_publication_keeps_draft(self):
        self.d.select({2})
        self.d.edit(turn=90)
        original = self.c.scene.plan
        result = Result(original, Path("result"))
        with (
            patch(
                "astra.workshop.build", side_effect=[ValueError("collision"), result]
            ),
            patch("astra.workshop.QMessageBox.warning") as warning,
        ):
            for attempt in range(2):
                self.d.save.click()
                deadline = time.monotonic() + 4
                while self.d.job and time.monotonic() < deadline:
                    QTest.qWait(20)
                self.assertIsNone(self.d.job)
                if not attempt:
                    warning.assert_called_once()
                    self.assertTrue(self.d.isVisible())
                    self.assertIsNone(self.d.new_result)
                    self.assertEqual(self.c.scene.plan, original)
            self.assertIs(self.d.new_result, result)


@unittest.skipUnless(
    (Path(os.environ["STUDIO_DIR"]) / "data" / "StudioPartDefinition2.txt").exists(),
    "Studio requis",
)
class Library(unittest.TestCase):
    def test_real_collision_disconnected_and_rollback(self):
        plan = house()
        self.assertEqual(Scene(plan).check(7), Checks(set(), set(), set(), 0))
        broken = revise(plan, {2}, (80, 0, 0))
        scene = Scene(broken)
        self.assertEqual(scene.check(2).collisions, {2, 3})
        self.assertFalse(scene.check(1).collisions)
        self.assertEqual(Scene(revise(plan, {19}, (250, 0, 0))).check(7).loose, {19})
        with TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "Collision"):
                build(broken, plan.usage(), Path(tmp))
            self.assertFalse(list(Path(tmp).iterdir()))
            result = build(revise(plan, {19}, delete=True), plan.usage(), Path(tmp))
            self.assertTrue((result.folder / "modele.io").exists())
            self.assertEqual(result.plan.usage().total(), 18)

    def test_render_backends_and_capacity(self):
        scene = Scene(lighthouse())
        for i in range(1, 201):
            self.assertEqual(scene.check(i), Checks(set(), set(), set(), 0))
        self.assertEqual(len(scene.rows), 1200)
        f = Frame(Scene(house()), Camera(), 7, (360, 280), set())
        image, ids = Software().draw(f, False)
        self.assertIn(19, ids)
        try:
            renderer = Renderer()
        except Exception as exc:  # noqa: BLE001 — pilote optionnel
            self.skipTest(str(exc))
        self.addCleanup(renderer.close)
        raw, owners = renderer.draw(f, False)
        self.assertEqual(len(raw), len(image))
        self.assertGreater(np.mean(owners == ids), 0.96)
        frame = Frame(scene, Camera(), 200, (480, 480), set())
        _, ids = renderer.draw(frame, True)
        self.assertGreater(len(np.unique(ids)), 100)
        self.assertLessEqual(ids.max(), 1200)
