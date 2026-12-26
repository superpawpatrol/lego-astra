"""Contrats exécutables hors Studio et sans fournisseur distant."""

import json
import os
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import httpx

from astra.assistant import Config, complete, design
from astra.caveman import encode
from astra.plan import Plan, Step, house
from astra.stock import check_stock, key, read_stock, write_stock
from astra.studio import ROOT, api, audit
from installer import CAVE


class Case(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.file = self.tmp / "test.csv"
        self.cfg = self.tmp / "config.json"
        self.cfg.write_text(
            '{"base_url":"http://127.0.0.1:8080/v1","model":"test","caveman":false}'
        )
        self.stock = read_stock(ROOT / "examples/maison.csv")

    def test_duplicates(self):
        self.file.write_text("part,color,quantity\n3001.dat,4,1\n3001,4,2\n3001,1,2")
        stock = read_stock(self.file)
        self.assertEqual(stock, {("3001", 4): 3, ("3001", 1): 2})
        write_stock(self.file, stock)
        self.assertEqual(read_stock(self.file), stock)

    def test_invalid_stock(self):
        for row in [
            "",
            "3001;1;-1",
            "3001;1;0",
            "3001;1;2.5",
            ";3;2",
            "../file;4;1",
            "3001;16;2",
            "3001;4;3;5",
        ]:
            self.file.write_text("piece;couleur;quantite\n" + row)
            with self.subTest(row=row), self.assertRaises(ValueError):
                read_stock(self.file)
        with self.assertRaises(ValueError):
            design("x", Counter(), [], True, self.tmp)

    def test_xml_declaration(self):
        xml = self.tmp / "test.xml"
        xml.write_text(
            "<!DOCTYPE INVENTORY><INVENTORY><ITEM><ITEMID>3001</ITEMID><COLOR>5</COLOR><QTY>1</QTY></ITEM></INVENTORY>"
        )
        with self.assertRaisesRegex(ValueError, "XML"):
            read_stock(xml, key)

    def test_by_color(self):
        with self.assertRaises(ValueError):
            check_stock(self.stock, Counter({("3001", 4): 2}))
        self.assertEqual(
            check_stock(self.stock, house().usage()),
            Counter({("3001", 14): 1, ("3005", 0): 1}),
        )

    def test_wrong_schema(self):
        for row in [
            ["3001", True, 0, 0, 0, 0],
            ["3001", 0, 1.3, 1, 0, 0],
            ["3001", 0, 1, 0, 0, 13],
        ]:
            with self.assertRaises(ValueError):
                Step(label="x", parts=[row])
        with self.assertRaises(ValueError):
            Plan(message="x", steps=[], command="open")

    def test_missing_studio(self):
        api.cache_clear()
        with (
            patch.dict(os.environ, STUDIO_DIR=str(self.tmp)),
            self.assertRaisesRegex(ValueError, "STUDIO_DIR"),
        ):
            api()

    def test_no_key_and_insecure_url(self):
        with patch.dict(os.environ, ASTRA_API_KEY=""):
            for url in ["https://example.org/v1", "http://example.org"]:
                self.cfg.write_text(json.dumps({"base_url": url, "model": "x"}))
                with self.assertRaises(ValueError):
                    Config.load(self.cfg)

    def test_provider(self):
        def respond(req):
            self.assertEqual(str(req.url), "http://127.0.0.1:8080/v1/chat/completions")
            self.assertEqual(json.loads(req.content)["model"], "test")
            return httpx.Response(
                200, json={"choices": [{"message": {"content": "OK"}}]}
            )

        client = httpx.Client(transport=httpx.MockTransport(respond))
        with patch("astra.providers.httpx.Client", return_value=client):
            self.assertEqual(complete(Config.load(self.cfg), []), "OK")

    @patch(
        "astra.assistant.catalogue",
        return_value=([{"part": "3001", "color": 4, "qty": 1}], []),
    )
    @patch("astra.assistant.complete")
    @patch("astra.assistant.build")
    def test_retry(self, build, complete, catalogue):
        valid = (
            '{"message":"ok","steps":[{"label":"base","parts":[["3001",4,0,0,0,0]]}]}'
        )
        complete.side_effect = ["invalid", house().model_dump_json(), valid]
        design("test", self.stock, [], False, self.tmp, config=self.cfg)
        self.assertEqual(complete.call_count, 3)
        self.assertIn("Stock insuffisant", complete.call_args.args[1][-1]["content"])
        build.assert_called_once()

    @patch(
        "astra.assistant.catalogue",
        return_value=([{"part": "3001", "color": 4, "qty": 1}], []),
    )
    @patch("astra.assistant.complete", return_value='{"template":"maison"}')
    @patch("astra.assistant.build")
    def test_fail_closed(self, build, complete, catalogue):
        with self.assertRaisesRegex(ValueError, "Aucun plan validé"):
            design("test", self.stock, [], False, self.tmp, config=self.cfg)
        build.assert_not_called()
        self.assertEqual(complete.call_count, 3)

    def test_mismatch_and_uncertainty(self):
        s = Mock()
        s.check_collisions.return_value = {"checked": 1, "overlap_count": 0}
        s.check_connections.return_value = {
            "checked": 1,
            "connected": True,
            "blocked_stud_count": 0,
            "assumed_links": 0,
        }
        s.check_colors.return_value = {
            "total_parts": 1,
            "unknown": ["3001"],
            "unavailable": [],
            "unavailable_parts": 0,
        }
        s.get_parts_list.return_value = [
            {"part": "3001.dat", "color": 4, "quantity": 1}
        ]
        with self.assertRaisesRegex(ValueError, "Couleurs"):
            audit(s, self.file, Counter({("3001", 4): 1}), self.stock)
        with self.assertRaisesRegex(ValueError, "diffère"):
            audit(s, self.file, Counter({("3001", 14): 1}), self.stock)

    def test_cave_missing(self):
        with patch("astra.caveman.CAVE", self.tmp / "absent"):
            self.assertEqual(encode([1, 2])[0], "[1,2]")

    @unittest.skipUnless(CAVE.exists(), "Caveman non installé")
    def test_caveman_stdio(self):
        raw = [{"part": "3001", "color": 4, "qty": i} for i in range(1, 10)]
        self.assertEqual(encode(raw)[1], "Caveman TOON")

    def test_qt(self):
        from PySide6.QtWidgets import QApplication

        from astra.gui import Window

        app = QApplication.instance() or QApplication([])
        w = Window(self.tmp)
        w.show()
        app.processEvents()
        self.assertEqual(w.table.rowCount(), 7)
        self.assertFalse(w.image.isNull())
        self.assertFalse(w.launch.isEnabled())
        w.empty.click()
        self.assertFalse(w.stock)
        w.example.click()
        self.assertEqual(w.stock, self.stock)
        w.close()
