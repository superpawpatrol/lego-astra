"""Intégration avec la bibliothèque d'une installation de Studio."""

import json
import os
import tempfile
import time
import unittest
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from astra.caveman import encode
from astra.export import build
from astra.plan import Plan, Step
from astra.stock import read_stock
from astra.studio import ROOT, api, bricklink, catalogue


@unittest.skipUnless(
    (Path(os.environ["STUDIO_DIR"]) / "data/StudioPartDefinition2.txt").exists(),
    "Installer Studio pour les essais géométriques",
)
class Studio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)
        self.stock = read_stock(ROOT / "examples/maison.csv")

    def test_xml(self):
        self.assertEqual(
            read_stock(ROOT / "examples/maison.xml", bricklink), self.stock
        )
        rows, excluded = catalogue(self.stock)
        self.assertFalse(excluded)
        self.assertEqual(encode(rows)[1], "Caveman TOON")

    def test_bad_geometry(self):
        for dx, error in [(0, "Collision"), (200, "Assemblage")]:
            step = Step(label="base", parts=[("3001", 14, x, 0, 0, 0) for x in (0, dx)])
            with self.assertRaisesRegex(ValueError, error):
                build(Plan(message="test", steps=[step]), self.stock, self.out)
            self.assertFalse(list(self.out.iterdir()))

    def test_house_through_gui(self):
        from PySide6.QtWidgets import QApplication

        from astra.gui import Window

        app = QApplication.instance() or QApplication([])
        w = Window(self.out)
        w.show()
        w.send.click()
        deadline = time.monotonic() + 240
        while w.worker and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        self.assertIsNotNone(w.current, w.chat.toPlainText())
        folder = w.current.folder
        self.assertEqual(w.index, 6)
        self.assertTrue(w.launch.isEnabled())
        self.assertTrue(w.pdf.isEnabled())
        with patch.object(w, "open_file") as open_file:
            w.pdf.click()
            open_file.assert_called_once_with(folder / "notice.pdf")
        self.assertTrue((folder / "notice.pdf").read_bytes().startswith(b"%PDF-"))
        w.prev.click()
        w.highlight.click()
        self.assertEqual(w.index, 5)
        self.assertFalse(w.image.isNull())
        with patch.object(api(), "open_in_studio") as launch:
            w.launch.click()
            launch.assert_called_once_with(str(folder / "modele.io"))
        w.close()
        self.assertEqual(
            read_stock(folder / "restantes.csv"),
            Counter({("3001", 14): 1, ("3005", 0): 1}),
        )
        self.assertEqual(read_stock(folder / "utilisees.csv").total(), 19)
        with zipfile.ZipFile(folder / "modele.io") as archive:
            self.assertIsNone(archive.testzip())
            self.assertIn("model.ldr", archive.namelist())
        self.assertEqual((folder / "modele.ldr").read_text().count("0 STEP"), 7)
        checks = json.loads((folder / "controles.json").read_text())
        self.assertEqual(checks["ldr"]["pieces"], 19)
        self.assertEqual(len(checks["io"]), 7)
        html = (folder / "notice.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("<section"), 7)
        images = list(folder.glob("*.png"))
        self.assertEqual(len(images), 14)
        for img in images:
            self.assertIn(img.name, html)
            with Image.open(img) as im:
                im.verify()

    def test_ai_correction_end_to_end(self):
        """Un serveur HTTP local scénarisé renvoie d'abord un plan en collision."""
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        from astra.assistant import design

        calls = []

        class Server(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                req = json.loads(self.rfile.read(int(self.headers["content-length"])))
                calls.append((self.path, req))
                y = 0 if len(calls) == 1 else -24
                plan = {
                    "message": "Une tour <test>",
                    "steps": [
                        {
                            "label": "Superposer les deux briques",
                            "parts": [
                                ["3001", 14, 0, 0, 0, 0],
                                ["3001", 14, 0, y, 0, 0],
                            ],
                        }
                    ],
                }
                body = json.dumps(
                    {"choices": [{"message": {"content": json.dumps(plan)}}]}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        with HTTPServer(("127.0.0.1", 0), Server) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            config = self.out / "settings.json"
            config.write_text(
                json.dumps(
                    {
                        "base_url": f"http://127.0.0.1:{server.server_port}/v1",
                        "model": "test",
                    }
                )
            )
            try:
                result = design(
                    "Une tour", self.stock, [], False, self.out / "plans", config=config
                )
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][0], "/v1/chat/completions")
        self.assertIn("Collision", calls[1][1]["messages"][-1]["content"])
        self.assertIn(
            "&lt;test&gt;", (result.folder / "notice.html").read_text(encoding="utf-8")
        )
        self.assertEqual(len(list((self.out / "plans").iterdir())), 1)
