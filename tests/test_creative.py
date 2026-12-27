"""Recherche locale et IA, montage autonome et isolation du projet courant."""

import json
import os
import time
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from astra.bundle import publish_bundle
from astra.creative import (
    Choice,
    Criteria,
    Idea,
    available,
    combine,
    creative_request,
    explore,
    inspect,
    signature,
)
from astra.creative_ui import Ideas
from astra.designer import Designer
from astra.gui import Window
from astra.projects import read_project
from astra.providers import ProviderError
from astra.stock import read_stock
from astra.studio import ROOT, catalogue
from tests.test_architect import BASE, CONFIG, SECOND, part, program

SET = read_stock(ROOT / "examples/maison.csv")
STUDIO = (Path(os.environ["STUDIO_DIR"]) / "data/StudioPartDefinition2.txt").exists()
PAIR = Counter({("3004", 4): 2})


def silence(message):
    pass


def pair():
    with patch("astra.creative.inspect_proposal"):
        return inspect("Borne", program(BASE, SECOND), [part()], False)


class Filters(unittest.TestCase):
    def test_requests(self):
        for text, options in [
            ("Que puis-je construire ?", Criteria()),
            (
                "Propose-moi trois constructions réalisables simultanément",
                Criteria(count=3),
            ),
            ("Construis avec mes pièces restantes", Criteria(remaining=True)),
            ("Utilise au moins 90 % de mon stock", Criteria(minimum=90)),
            (
                "Trouve une construction adaptée à un enfant de 7 ans",
                Criteria(child=True),
            ),
            ("Une construction maximale", Criteria(maximum=True)),
        ]:
            self.assertTrue(creative_request(text))
            self.assertEqual(Criteria.from_text(text), options)
        self.assertFalse(creative_request("Construis une maison"))
        with self.assertRaises(ValueError):
            Criteria(count=4)

    def test_remaining(self):
        current = pair().proposal.plan
        stock = PAIR + SET
        c = Criteria(remaining=True)
        self.assertEqual(available(stock, current, c), SET)
        self.assertEqual(stock, PAIR + SET)
        for inventory, plan in [(PAIR, current), (SET, current), (PAIR, None)]:
            with self.assertRaises(ValueError):
                available(inventory, plan, c)

    def test_color_and_unrounded_threshold(self):
        a = pair()
        b = Idea("Autre", a.proposal, a.scene, Counter({("3004", 4): 1}), 3, 0)
        stock = PAIR + Counter({("3004", 1): 1})
        self.assertFalse(combine([a, b], stock, Criteria(count=2)))
        self.assertFalse(combine([a], stock, Criteria(minimum=67)))
        self.assertTrue(combine([a], stock, Criteria(minimum=66)))
        self.assertEqual(combine([b, a], stock, Criteria(maximum=True))[0].models, (a,))
        self.assertEqual(len(combine([a] * 8, stock, Criteria())), 6)

    def test_recheck_before_writing(self):
        a = pair()
        with (
            TemporaryDirectory() as folder,
            self.assertRaisesRegex(ValueError, "Stock insuffisant"),
        ):
            publish_bundle(Choice((a, a), PAIR), PAIR, Path(folder), silence)

    def test_cancel_no_partial_export(self):
        a = pair()
        with (
            TemporaryDirectory() as folder,
            patch("astra.bundle.Construction.run", side_effect=InterruptedError),
        ):
            with self.assertRaises(InterruptedError):
                publish_bundle(Choice((a,), PAIR), PAIR, Path(folder), silence)
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_child_limits_precede_geometry(self):
        with patch("astra.creative.inspect_proposal") as check:
            with self.assertRaisesRegex(ValueError, "enfant"):
                inspect("Grille", program(dict(BASE, count=[6, 1, 1])), [part()], True)
            check.assert_not_called()


@patch("astra.creative.catalogue", return_value=([part(n=2)], []))
class Provider(unittest.TestCase):
    def test_invalid_siblings_duplicates_and_retry(self, catalog):
        a = program(BASE, SECOND)
        translated = program(dict(BASE, origin=[40, 0, 0]), SECOND)
        payload = json.dumps(
            {
                "ideas": [
                    {},
                    {"title": "Double", "program": a.model_dump()},
                    {"title": "Copie", "program": translated.model_dump()},
                    {
                        "title": "Manque",
                        "program": program(BASE, SECOND, SECOND).model_dump(),
                    },
                ]
            }
        )
        with (
            patch("astra.creative.complete", side_effect=["invalide", payload]) as llm,
            patch("astra.creative.inspect_proposal"),
        ):
            result = explore(
                PAIR, Criteria(minimum=100), silence, ai=True, config=CONFIG
            )
        self.assertEqual(llm.call_count, 2)
        self.assertIn("corrections", llm.call_args.args[1][-1]["content"])
        self.assertEqual(len(result.choices), 1)
        self.assertEqual(result.choices[0].models[0].title, "Double")

    def test_no_remote_fallback(self, catalog):
        with patch(
            "astra.creative.complete", side_effect=ProviderError("Indisponible")
        ) as llm:
            with self.assertRaises(ProviderError):
                explore(PAIR, Criteria(), silence, ai=True, config=CONFIG)
            llm.assert_called_once()

    def test_invalid_geometry_fails_closed(self, catalog):
        payload = json.dumps(
            {
                "ideas": [
                    {"title": "Erroné", "program": program(BASE, SECOND).model_dump()}
                ]
            }
        )
        with (
            patch("astra.creative.complete", return_value=payload),
            patch(
                "astra.creative.inspect_proposal", side_effect=ValueError("collision")
            ),
        ):
            with self.assertRaisesRegex(ValueError, "collision"):
                explore(PAIR, Criteria(), silence, ai=True, config=CONFIG)


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.w = Window(Path(tmp.name))
        self.addCleanup(self.w.close)
        self.w.example_set()
        self.w.prompt.setPlainText("Utilise au moins 90 % de mon stock")
        self.d = Designer(self.w)
        self.addCleanup(self.d.reject)
        self.dlg = Ideas(self.d)
        self.addCleanup(self.dlg.reject)

    def test_chat_and_explicit_action(self):
        self.assertEqual(self.dlg.minimum.value(), 90)
        self.assertFalse(self.dlg.use.isEnabled())
        self.dlg.remaining.setChecked(True)
        self.assertIn("Ouvrez", self.dlg.status.text())
        with patch.object(self.w, "open_designer") as show:
            self.w.submit()
            show.assert_called_once_with(ideas=True)

    @unittest.skipUnless(STUDIO, "Studio requis")
    def test_review_and_filter_reset(self):
        with patch("astra.creative.complete") as llm:
            self.dlg.local.click()
            start = time.monotonic()
            while self.dlg.job and time.monotonic() - start < 45:
                self.app.processEvents()
                time.sleep(0.02)
            self.assertTrue(self.dlg.use.isEnabled(), self.dlg.status.text())
            self.assertEqual(self.dlg.members.currentText(), "Maison")
            self.assertIsNone(self.w.current)
            self.dlg.minimum.setValue(95)
            self.assertFalse(self.dlg.use.isEnabled())
            self.assertIsNone(self.dlg.results)
            llm.assert_not_called()


@unittest.skipUnless(STUDIO, "Studio requis")
class RealLibrary(unittest.TestCase):
    def test_house_variants_and_remainder(self):
        r = explore(SET, Criteria(minimum=90, child=True), silence)
        a = r.choices[0].models[0]
        self.assertEqual(a.used.total(), 19)
        self.assertFalse(a.warnings)
        more = explore(SET, Criteria(), silence, source=a.proposal.plan)
        for c in more.choices:
            self.assertNotEqual(
                signature(c.models[0].proposal.plan), signature(a.proposal.plan)
            )
        rest = available(SET, a.proposal.plan, Criteria(remaining=True))
        self.assertEqual(explore(rest, Criteria(), silence).choices[0].used, rest)
        with self.assertRaisesRegex(ValueError, "Meilleur taux"):
            explore(SET, Criteria(minimum=100), silence)

    def test_bricks_and_plates(self):
        for ref in ("3001", "3020", "3023"):
            stock = Counter({(ref, 4): 24})
            c = explore(stock, Criteria(minimum=100), silence).choices[0]
            self.assertEqual(c.used, stock)
            self.assertFalse(any(f.illegal for f in c.models[0].proposal.frames))

    def test_collisions_and_disconnected(self):
        rows, _ = catalogue(PAIR)
        for offset in (0, 100):
            with self.assertRaisesRegex(ValueError, "Étape"):
                inspect(
                    "Refus",
                    program(BASE, dict(BASE, origin=[offset, 0, 0])),
                    rows,
                    False,
                )

    def test_three_models(self):
        c = explore(SET, Criteria(count=3, maximum=True), silence).choices[0]
        self.assertEqual(c.used.total(), 16)
        with TemporaryDirectory() as folder:
            root = publish_bundle(c, SET, Path(folder), silence)
            used = Counter()
            for i, idea in enumerate(c.models, 1):
                name = f"modele-{i:02}"
                project = read_project(root / (name + ".astra"))
                self.assertEqual(project.current.plan, idea.proposal.plan)
                self.assertEqual(project.current.stock(), idea.used)
                used.update(project.current.plan.usage())
                for file in (
                    "modele.io",
                    "modele.ldr",
                    "notice.html",
                    "controles.json",
                ):
                    self.assertTrue((root / name / file).is_file())
            self.assertEqual(used, read_stock(root / "utilisees.csv"))
            self.assertEqual(SET, used + read_stock(root / "restantes.csv"))

    def test_full_inventory(self):
        stock = read_stock(ROOT / "examples/phare.csv")
        c = explore(stock, Criteria(count=3, minimum=100), silence).choices[0]
        self.assertEqual(c.used, stock)
        self.assertEqual([m.used.total() for m in c.models], [520, 360, 320])
