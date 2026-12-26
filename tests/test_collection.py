"""Recette sans réseau des inventaires persistants et de la sélection."""

import gzip
import sqlite3
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from astra import catalog
from astra.collection import SetEntry, combine, load, persist
from astra.collection_ui import CollectionDialog
from astra.gui import Window
from astra.import_dialog import ImportDialog
from astra.inventory import Entry, collect


class Collection(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "collection.sqlite3"
        self.a = SetEntry("École", Counter({("3001", 4): 2, ("3001", 1): 1}), 2)
        self.b = SetEntry("Tour", Counter({("3001", 4): 4}), 1)

    def test_roundtrip(self):
        revision, entries = load(self.path)
        self.assertEqual(entries, [])
        persist(self.path, revision, [self.a, self.b])
        revision, entries = load(self.path)
        self.assertEqual(entries, [self.a, self.b])
        self.assertEqual(combine(entries), {("3001", 4): 8, ("3001", 1): 2})
        entries[0].selected = False
        persist(self.path, revision, entries)
        self.assertEqual(combine(load(self.path)[1]), self.b.stock)
        persist(self.path, revision + 1, [])
        self.assertFalse(load(self.path)[1])

    def test_rollback(self):
        persist(self.path, 0, [self.a])
        with self.assertRaises(sqlite3.IntegrityError):
            persist(self.path, 1, [self.b, self.b])
        with self.assertRaisesRegex(ValueError, "autre fenêtre"):
            persist(self.path, 0, [self.b])
        self.assertEqual(load(self.path), (1, [self.a]))

    def test_limits(self):
        self.b.stock["3001", 4] = 999999
        with self.assertRaises(ValueError):
            combine([self.a, self.b])
        self.b.selected = False
        self.assertEqual(combine([self.b]), {})
        self.b.copies = -1
        with self.assertRaises(ValueError):
            persist(self.path, 0, [self.b])

    def test_version(self):
        load(self.path)
        with sqlite3.connect(self.path) as db:
            db.execute("PRAGMA user_version=9")
        db.close()
        with self.assertRaisesRegex(ValueError, "récente"):
            load(self.path)

    def test_cache(self):
        files = {
            "inventories": "id,version,set_num\n1,1,123-1\n2,2,123-1\n",
            "inventory_parts": "inventory_id,part_num,color_id,quantity,is_spare\n1,x,2,10,False\n2,a,2,3,False\n2,b,2,2,False\n2,c,1,1,True\n2,d,1,7,False\n",
            "elements": "element_id,part_num,color_id\n1,a,2\n2,a,2\n3,b,2\n4,c,1\n",
        }
        for name, data in files.items():
            (self.root / (name + ".csv.gz")).write_bytes(gzip.compress(data.encode()))
        catalog.build_index(self.root, self.path)
        links = {
            "1": {("3001", "5")},
            "2": {("3001", "5")},
            "3": {("a", "5"), ("b", "5")},
            "4": {("3001", "5")},
        }

        def choices(part, color):
            return {(part, 4): "test"}

        with (
            patch("astra.catalog.element_map", return_value=links),
            patch("astra.catalog.options", side_effect=choices),
            patch("astra.inventory.options", side_effect=choices),
        ):
            rows, v = catalog.lookup(self.path, "123", False, {})
            self.assertEqual(v, 2)
            self.assertEqual(len(rows), 3)
            self.assertEqual(collect(rows), {("3001", 4): 3})
            rows, _ = catalog.lookup(self.path, "123-1", True, {"rb b/5": "a"})
            self.assertEqual(collect(rows), {("3001", 4): 4, ("a", 4): 2})
            with self.assertRaisesRegex(ValueError, "absent"):
                catalog.lookup(self.path, "124", False, {})
        with self.assertRaises(ValueError):
            catalog.normalize("../123")

    def test_failed_download_preserves_catalog(self):
        self.path.write_bytes(b"old")
        with (
            patch("astra.catalog.httpx.stream", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            catalog.download(self.path, lambda msg: None)
        self.assertEqual(self.path.read_bytes(), b"old")


class CollectionUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.w = Window()
        self.addCleanup(self.w.close)
        self.enterContext(patch("astra.gui.ROOT", self.root))
        self.enterContext(
            patch(
                "astra.collection_ui.mapping",
                return_value=({}, {}, {"3001": "Brick 2 x 4", "3020": "Plate 2 x 4"}),
            )
        )
        self.enterContext(
            patch(
                "astra.collection_ui.api",
                return_value=Mock(color_name=lambda c: "Red" if c == 4 else "Blue"),
            )
        )

    def test_filters(self):
        d = CollectionDialog(self.w, self.root)
        d.insert("A", Counter({("3001", 4): 2, ("3020", 1): 1}))
        d.insert("B", Counter({("3001", 4): 3}))
        browser = d.browser
        self.assertEqual(d.stock.total(), 6)
        browser.minimum.setValue(2)
        self.assertEqual(browser.table.rowCount(), 1)
        browser.minimum.setValue(1)
        browser.query.setText("plate")
        self.assertEqual(browser.table.rowCount(), 1)
        browser.kind.setCurrentText("Briques")
        self.assertEqual(browser.table.rowCount(), 0)
        browser.query.clear()
        browser.size.setCurrentText("2 × 4")
        self.assertEqual(browser.table.rowCount(), 1)
        browser.color.setCurrentText("1 · Blue")
        self.assertEqual(browser.table.rowCount(), 0)
        self.assertEqual(d.stock.total(), 6)
        browser.reset_filters()
        self.assertEqual(browser.table.rowCount(), 2)
        d.copies.setValue(2)
        self.assertEqual(d.stock.total(), 9)
        d.list.item(0).setCheckState(Qt.CheckState.Unchecked)
        self.assertEqual(d.stock.total(), 6)
        d.commit(False)
        self.assertIsNone(d.stock)
        self.assertEqual(self.w.stock.total(), 21)
        restored = CollectionDialog(self.w, self.root)
        self.assertEqual(restored.stock.total(), 6)
        restored.drop()
        restored.reject()
        self.assertEqual(len(load(d.path)[1]), 2)

    def test_apply_and_duplicate(self):
        def use():
            d = self.app.activeModalWidget()
            d.capture()
            with patch.object(d, "warn"):
                d.capture()
            d.copies.setValue(2)
            d.commit(True)

        QTimer.singleShot(0, use)
        self.w.collection.click()
        self.assertEqual(self.w.stock.total(), 42)
        self.assertEqual(self.w.mode.currentIndex(), 1)
        d = CollectionDialog(self.w, self.root)
        self.assertFalse(d.current.isEnabled())
        self.assertEqual(len(d.entries), 1)

    def test_unmatched(self):
        row = Entry("RB 4600", "RB 0", "2", status="À vérifier")
        d = ImportDialog(
            self.w, None, local=self.root / "prefs.json", rows=[row], collection=True
        )
        self.assertFalse(d.apply.isEnabled())
        studio = Mock(
            lib_index=lambda: {"3001.dat": 1}, color_problems=lambda p: ([], [])
        )
        with (
            patch("astra.import_dialog.api", return_value=studio),
            patch("astra.import_dialog.mapping", return_value=({}, {}, {})),
            patch("astra.import_dialog.thumbnail", return_value=b""),
        ):
            d.manual_part.setText("3001")
            d.manual_color.setText("16")
            d.assign()
            self.assertFalse(d.apply.isEnabled())
            d.manual_color.setText("4")
            d.assign()
            self.assertEqual(d.stock, {("3001", 4): 2})
            d.choice.setCurrentIndex(0)
            self.assertFalse(d.apply.isEnabled())
