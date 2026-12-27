"""Contrats des projets, de leur reprise et de l'import Studio, sans appel IA."""

import importlib
import json
import os
import sys
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtWidgets import QApplication

from astra.export import Result, build
from astra.gui import Window
from astra.model_import import parse_model, read_model
from astra.plan import house
from astra.project_ui import ProjectsDialog
from astra.projects import (
    Group,
    Project,
    State,
    assets,
    compare,
    read_project,
    reassign,
    save_project,
)
from astra.scene import revise
from astra.stock import Stock
from astra.studio import VENDOR
from astra.tower import lighthouse

IDENTITY = "1 0 0 0 1 0 0 0 1"
PART = f"1 4 0 0 0 {IDENTITY} 3001.dat"
MPD = f"""0 FILE Main.ldr
0 STEP
1 4 0 0 0 {IDENTITY} 3001.dat
0 STEP
1 14 10 -24 0 0 0 1 0 1 0 -1 0 0 Toit en pente.ldr
0 NOFILE
0 FILE Toit en pente.ldr
1 16 20 0 0 {IDENTITY} 3003.dat
0 NOFILE
"""


def state(plan=None):
    return State(
        inventory=[(p, c, n) for (p, c), n in house().usage().items()],
        chat=[("Vous", "Ma maison"), ("Astra", "La voici")],
        prompt="Ajoute une porte",
        plan=plan,
        recent=[("Une maison", plan)] if plan else [],
        highlight=True,
    )


class Files(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "maison.astra"
        self.plan = house()
        self.state = state(self.plan)
        self.project = Project(name="Un été", current=self.state).append(
            "Départ", self.state
        )

    def test_roundtrip_full_and_allowlist(self):
        for name in assets(self.plan):
            (self.root / name).write_bytes(b"test")
        (self.root / "plan.json").write_text(
            self.plan.model_dump_json(), encoding="utf-8"
        )
        (self.root / "config.json").write_text('{"cle_api":"jamais-exporter"}')
        with patch.dict(os.environ, OPENROUTER_API_KEY="ne-pas-copier"):
            save_project(self.path, self.project, self.root)
        with ZipFile(self.path) as z:
            self.assertIn("export/notice.html", z.namelist())
            self.assertIn("export/notice.pdf", z.namelist())
            self.assertIn("export/controles.json", z.namelist())
            self.assertIn("export/etape-07.png", z.namelist())
            self.assertNotIn("config.json", z.namelist())
            self.assertNotIn(b"ne-pas-copier", z.read("projet.json"))
            self.assertEqual(len(z.read("restantes.csv").splitlines()), 1)
        self.assertEqual(read_project(self.path), self.project)

    def test_atomic_save_and_interruption(self):
        save_project(self.path, self.project, compact=True)
        data = self.path.read_bytes()
        with self.assertRaises(OSError):
            save_project(self.path, self.project, self.root)
        with self.assertRaises(InterruptedError):
            save_project(
                self.path, self.project, compact=True, progress=lambda _: self.stop()
            )
        self.assertEqual(self.path.read_bytes(), data)
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def stop(self):
        raise InterruptedError

    def test_invalid_archive_no_extraction(self):
        save_project(self.path, self.project, compact=True)
        with ZipFile(self.path, "a") as z:
            z.writestr("../test.txt", "no")
        with self.assertRaises(ValueError):
            read_project(self.path)
        self.assertFalse((self.root / "test.txt").exists())
        self.path.write_bytes(b"not a zip")
        with self.assertRaises(ValueError):
            read_project(self.path)

    def test_corruption_and_future_version(self):
        for version in (1, 990):
            with ZipFile(self.path, "w") as z:
                body = json.dumps(
                    {"schema_version": version, "current": {"inventory": []}}
                ).encode()
                z.writestr("projet.json", body)
                z.writestr("format", "reprise")
                z.writestr(
                    "projet.sha256",
                    sha256(body).hexdigest() if version != 1 else "a" * 64,
                )
            with self.assertRaisesRegex(
                ValueError, "endommagées" if version == 1 else "version"
            ):
                read_project(self.path)

    def test_bad_inventory_and_indices(self):
        for change in (
            {"inventory": []},
            {"step": 8},
            {"target": [1]},
            {"groups": [{"name": "invalide", "ids": [20]}]},
            {"cle_api": "no"},
        ):
            body = json.loads(self.state.model_dump_json())
            body.update(change)
            with self.assertRaises(ValueError):
                State.model_validate_json(json.dumps(body))

    def test_history_diff_variant_and_restore(self):
        variant = state(revise(self.plan, {19}, delete=True))
        book = self.project.append("Toit", variant).branch(1, "Retour")
        self.assertEqual([v.parent for v in book.versions], [0, 1, 1])
        self.assertEqual(book.current, self.state)
        self.assertEqual(book.versions[1].state, variant)
        self.assertIn("19 → 18", compare(self.state, variant))
        self.assertIn("reste 0 → 1", compare(self.state, variant))
        self.assertIn("3005", compare(self.state, variant))
        with self.assertRaises(ValueError):
            book.branch(0, "Hors limites")

    def test_group_reassignment(self):
        groups = [Group(name="Murs", ids=[2, 3, 4])]
        edited = revise(self.plan, {2}, delete=True)
        self.assertEqual(
            reassign(groups, self.plan, edited), [Group(name="Murs", ids=[2, 3])]
        )

    def test_large_snapshot(self):
        plan = lighthouse()
        obj = State(
            plan=plan,
            inventory=[(p, c, n) for (p, c), n in plan.usage().items()],
            step=200,
        )
        project = Project(current=obj).append("Phare", obj)
        save_project(self.path, project, compact=True)
        self.assertEqual(read_project(self.path), project)


class Import(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.object(sys, "path", [str(VENDOR), *sys.path]):
            cls.s = importlib.import_module("server")

    def test_mpd_transform_color_steps_and_groups(self):
        plan, groups = parse_model(MPD, self.s)
        self.assertEqual(len(plan.steps), 2)
        self.assertEqual(plan.steps[1].parts, [("3003", 14, 10, -24, -20, 90)])
        self.assertEqual(groups[0].ids, [2])
        self.assertIn("Toit", groups[0].name)

    def test_studio_archive_and_ldr(self):
        with (
            TemporaryDirectory() as tmp,
            patch("astra.model_import.api", return_value=self.s),
        ):
            io = Path(tmp) / "studio.io"
            ldr = Path(tmp) / "model.ldr"
            ldr.write_text(MPD, encoding="utf-8-sig")
            with ZipFile(io, "w") as z:
                z.write(ldr, "model.ldr")
            self.assertEqual(read_model(io), read_model(ldr))
            with ZipFile(io, "a") as z:
                z.writestr("CustomParts/x.dat", "0 Custom part")
            with self.assertRaisesRegex(ValueError, "personnalisées"):
                read_model(io)

    def test_reject_unsupported_or_partial_models(self):
        for text in [
            MPD.replace("3003.dat", "Main.ldr"),
            PART + "\n1 4 bogus",
            PART.replace("0 0 0", "0.1 0 0", 1),
            PART.replace(IDENTITY, "1 0 0 0 0 1 0 -1 0"),
            "\n".join([PART] * 1201),
            "\n0 STEP\n".join([PART] * 201),
            PART.replace("3001.dat", "../3001.dat"),
            "0 empty",
            PART + "\n2 1 2 3",
        ]:
            with self.subTest(text=text[:40]), self.assertRaises(ValueError):
                parse_model(text, self.s)


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w = Window(self.root)
        self.addCleanup(self.w.close)

    def test_save_resume_and_branch(self):
        w = self.w
        w.clear_set()
        w.prompt.setPlainText("Une tour")
        w.sessions.checkpoint("Tour")
        path = w.sessions.path
        w.example_set()
        dialog = ProjectsDialog(w)
        self.assertEqual(dialog.recent.currentData(), path)
        with patch("astra.assistant.complete") as llm:
            dialog.recover()
            self.assertEqual(w.prompt.toPlainText(), "Une tour")
            self.assertEqual(w.mode.currentIndex(), 1)
            self.assertFalse(w.stock)
            self.assertNotEqual(w.sessions.path, path)
            self.assertEqual(len(w.sessions.versions), 1)
            d = ProjectsDialog(w)
            d.branch(False)
            self.assertEqual(len(w.sessions.versions), 2)
            self.assertEqual(w.sessions.versions[-1].parent, 1)
            llm.assert_not_called()

    def test_failed_load_keeps_workspace(self):
        w = self.w
        d = ProjectsDialog(w)
        state0 = w.sessions.snapshot()
        with patch.object(w, "warn") as warn:
            d.load(self.root / "missing.astra")
            warn.assert_called_once()
        self.assertEqual(w.sessions.snapshot(), state0)

    def test_import_stock_and_fresh_inventory(self):
        w = self.w
        w.reset_set(Stock({("3001", 4): 1}))
        d = ProjectsDialog(w)
        with (
            patch("astra.project_ui.read_model", return_value=(house(), [])),
            patch(
                "astra.project_ui.build", return_value=Result(house(), self.root)
            ) as build_job,
            patch("astra.gui.api"),
            patch.object(w, "warn") as warn,
        ):
            d.import_model(self.root / "Maison.io")
            build_job.assert_not_called()
            self.assertIn("Stock insuffisant", warn.call_args.args[0])
            d.use_stock.setChecked(False)
            d.import_model(self.root / "Maison.io")
            self.assertEqual(w.stock, house().usage())
            self.assertEqual(w.index, 6)
            self.assertEqual(len(w.sessions.versions), 1)
            self.assertEqual(read_project(w.sessions.path).current.plan, house())

    def test_external_modification_and_new_version(self):
        w = self.w
        original = house()
        edited = revise(original, {19}, delete=True)
        with (
            patch("astra.gui.api"),
            patch.object(w, "warn") as warn,
            patch(
                "astra.project_ui.build",
                side_effect=lambda plan, *args, **kwargs: Result(plan, self.root),
            ),
            patch(
                "astra.project_ui.read_model",
                side_effect=[(original, []), (edited, []), (edited, [])],
            ),
            patch(
                "astra.project_ui.QFileDialog.getSaveFileName",
                return_value=(str(self.root / "fail.astra"), ""),
            ),
        ):
            ProjectsDialog(w).import_model(self.root / "Version1.io")
            first = w.sessions.path
            d = ProjectsDialog(w)
            d.save()
            self.assertIn("hors d’Astra", warn.call_args.args[0])
            self.assertFalse((self.root / "fail.astra").exists())
            d.import_model(self.root / "Version2.io")
            self.assertEqual(w.sessions.path, first)
            self.assertEqual(
                [v.state.plan for v in w.sessions.versions], [original, edited]
            )
            self.assertEqual(w.stock.total(), 21)

    def test_resume_target_and_history(self):
        w = self.w
        w.target_selection(house(), {19})
        w.history = [
            {"role": "user", "content": "Maison"},
            {"role": "assistant", "content": house().model_dump_json()},
        ]
        saved = w.sessions.book()
        w.clear_set()
        w.sessions.apply(saved, None, new_session=True)
        self.assertEqual(w.selection, (house(), {19}))
        self.assertEqual(w.history[0]["content"], "Maison")
        self.assertTrue(w.demo)


@unittest.skipUnless(
    (Path(os.environ["STUDIO_DIR"]) / "data" / "StudioPartDefinition2.txt").exists(),
    "Studio requis",
)
class RoundTrip(unittest.TestCase):
    def test_real_studio_to_project(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = revise(house(), set(range(2, 20)), delete=True)
            result = build(plan, plan.usage(), root)
            for ext in ["io", "ldr"]:
                parsed, _ = read_model(result.folder / ("modele." + ext))
                self.assertEqual(parsed.steps[0].parts, plan.steps[0].parts)
            s = state(plan)
            file = root / "réouverture.astra"
            save_project(file, Project(current=s), result.folder)
            self.assertEqual(read_project(file).current, s)
