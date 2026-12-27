"""Recette complète facultative avec les données locales de Studio."""

import json
import os
import unittest
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from astra.architect import prepare
from astra.assistant import design, placements
from astra.model_import import read_model
from astra.operations import Blueprint
from astra.progressive import Construction
from astra.stock import read_stock
from astra.studio import ROOT


@unittest.skipUnless(
    os.getenv("ASTRA_TEST_LARGE") == "1",
    "Activer ASTRA_TEST_LARGE=1 pour construire le phare",
)
class FullCapacity(unittest.TestCase):
    def test_tower(self):
        with TemporaryDirectory(prefix="Astra essai ") as tmp:
            out = Path(os.environ.get("ASTRA_TEST_OUTPUT", tmp))
            data = read_stock(ROOT / "examples/phare.csv")
            result = design(
                "Construis la tour du phare",
                data,
                [],
                True,
                out,
                lambda line: print(line, flush=True),
            )
            self.verify_tower(result, data)

    def test_progressive_tower(self):
        with TemporaryDirectory(prefix="Astra V2 ") as tmp:
            data = read_stock(ROOT / "examples/phare.csv")
            proposal, _, _ = prepare("phare", data, True, print)
            flow = Construction(data, Path(tmp))
            seen = []
            try:
                flow.review(proposal)
                result = flow.run(False, print, seen.append)
                self.assertEqual(seen, list(range(1, 13)))
                self.verify_tower(result, data)
                for ext in ("io", "ldr"):
                    plan, _ = read_model(result.folder / f"modele.{ext}")
                    self.assertEqual(placements(plan), placements(proposal.plan))
                saved = (result.folder / "architecture.json").read_bytes()
                self.assertEqual(Blueprint.model_validate_json(saved), proposal.program)
            finally:
                flow.close()

    def verify_tower(self, result, data):
        folder = result.folder
        print(folder, flush=True)
        self.assertEqual(len(result.plan.steps), 200)
        self.assertEqual(result.plan.usage(), data)
        self.assertEqual(read_stock(folder / "utilisees.csv").total(), 1200)
        self.assertEqual(len((folder / "restantes.csv").read_text().splitlines()), 1)
        reports = json.loads((folder / "controles.json").read_text())
        self.assertEqual(len(reports["etapes"]), 200)
        for record in reports["etapes"] + [reports["io"][-1], reports["ldr"]]:
            self.assertEqual(record["check_collisions"]["overlap_count"], 0)
            self.assertTrue(record["check_connections"]["connected"])
            self.assertEqual(record["check_colors"]["unavailable_parts"], 0)
        with zipfile.ZipFile(folder / "modele.io") as archive:
            self.assertIsNone(archive.testzip())
            model = archive.read("model.ldr").decode("utf-8-sig")
        for text in [model, (folder / "modele.ldr").read_text()]:
            self.assertEqual(text.count("0 STEP"), 200)
            self.assertEqual(sum(r.startswith("1 ") for r in text.splitlines()), 1200)
        pdf = (folder / "notice.pdf").read_bytes()
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", pdf[-30:])
        manual = (folder / "notice.html").read_text(encoding="utf-8")
        self.assertEqual(manual.count("<section"), 200)
        for i in range(1, 201):
            for kind in ("etape", "ajouts"):
                name = f"{kind}-{i:02}.png"
                self.assertIn(name, manual)
                with Image.open(folder / name) as image:
                    image.verify()
