"""Non-régression des alertes et de l’import XML, sans Studio installé."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from astra.gui import Window
from astra.import_dialog import ImportDialog
from astra.inventory import analyse, collect, preferences, report
from astra.studio import alias_target, bricklink


class Imports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.path = home / "set.xml"
        self.local = home / "prefs.json"
        self.window = Window(home)
        self.addCleanup(self.window.close)
        self.enterContext(patch("astra.inventory.api"))
        self.enterContext(patch("astra.import_dialog.thumbnail", return_value=b""))
        self.enterContext(
            patch(
                "astra.studio.mapping",
                return_value=(
                    {
                        "3069": {"30070", "3069b"},
                        "3001": {"3001", "other"},
                        "x": {"a", "b"},
                    },
                    {"5": {4}, "7": {1}},
                    {k: k for k in ("30070", "3069b", "3001", "a", "b")},
                ),
            )
        )
        self.alias = home / "30070.dat"
        self.alias.write_text(
            "0 !LDRAW_ORG Part Alias UPDATE 2013-02\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 3069b.dat\n"
        )
        self.enterContext(
            patch("astra.studio.api")
        ).return_value.lib_index.return_value = {"30070.dat": self.alias}
        alias_target.cache_clear()
        self.addCleanup(alias_target.cache_clear)

    def xml(self, *items):
        self.path.write_text(
            "<INVENTORY>"
            + "".join(
                f"<ITEM><ITEMID>{ref}</ITEMID><COLOR>{color}</COLOR><QTY>{qty}</QTY></ITEM>"
                for ref, color, qty in items
            )
            + "</INVENTORY>"
        )

    def test_alias_and_exact(self):
        self.assertEqual(bricklink("3069", "5"), ("3069b", 4))
        self.assertEqual(bricklink("3001", "5"), ("3001", 4))
        self.alias.write_text(self.alias.read_text().replace("1 16", "1 15"))
        alias_target.cache_clear()
        with self.assertRaises(ValueError):
            bricklink("3069", "5")

    def test_partial(self):
        self.xml(
            ("3069", 5, 2),
            ("x", 5, 4),
            ("=unknown", 5, 9),
            ("3001", 0, 2),
            ("3001", 5, -1),
        )
        rows = analyse(self.path, {"x/5": "obsolete"})
        self.assertEqual(collect(rows), {("3069b", 4): 2})
        report(self.local, rows)
        output = self.local.read_text(encoding="utf-8-sig")
        self.assertIn("'=unknown", output)
        self.assertIn("Variante à choisir", output)
        self.assertEqual(len(output.splitlines()), 6)

    def test_duplicates_and_remember(self):
        self.xml(("x", 5, 2), ("x", 5, 3), ("x", 7, 8))
        d = ImportDialog(self.window, self.path, self.local)
        self.assertFalse(d.apply.isEnabled())
        d.choice.setCurrentIndex(2)
        self.assertEqual(d.stock, {("b", 4): 5})
        d.save.setChecked(True)
        d.apply.click()
        self.assertEqual(collect(analyse(self.path, preferences(self.local))), d.stock)
        self.assertEqual(d.result(), 1)

    def test_cancel_and_accept(self):
        self.xml(("3069", 5, 3), ("unknown", 5, 1))
        before = self.window.stock.copy()
        with patch(
            "astra.gui.QFileDialog.getOpenFileName", return_value=(str(self.path), "")
        ):
            QTimer.singleShot(0, lambda: self.app.activeModalWidget().reject())
            self.window.import_file()
            self.assertEqual(self.window.stock, before)
            QTimer.singleShot(0, lambda: self.app.activeModalWidget().apply.click())
            self.window.import_file()
            self.assertEqual(self.window.stock, {("3069b", 4): 3})

    def test_invalid_inputs(self):
        for xml in [
            "<INVENTORY/>",
            "<OTHER/>",
            "<!DOCTYPE INVENTORY><INVENTORY/>",
            "<ITEM>",
        ]:
            self.path.write_text(xml)
            with self.assertRaises(ValueError):
                analyse(self.path, {})
        self.xml(("3001", 5, 999999), ("3001", 5, 1))
        d = ImportDialog(self.window, self.path, self.local)
        self.assertFalse(d.apply.isEnabled())

    def test_dark_warning(self):
        palette = self.app.palette()
        self.addCleanup(self.app.setPalette, palette)
        dark = QPalette(palette)
        dark.setColor(QPalette.ColorRole.Window, QColor("#191919"))
        self.app.setPalette(dark)
        colors = []

        def inspect():
            box = self.app.activeModalWidget()
            try:
                label = box.findChild(QLabel, "qt_msgbox_label")
                colors.extend(
                    [
                        box.palette().window().color().name(),
                        label.palette().windowText().color().name(),
                        box.testOption(QMessageBox.Option.DontUseNativeDialog),
                    ]
                )
            finally:
                box.accept()

        QTimer.singleShot(0, inspect)
        self.window.warn("Test")
        self.assertEqual(colors, ["#f5f8fa", "#192f43", True])
