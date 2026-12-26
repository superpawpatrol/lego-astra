"""Gestion visuelle des exemplaires et exploration du stock de l’atelier."""

import csv
import re
import sqlite3
from collections import Counter
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import catalog
from .collection import SetEntry, combine, load, persist
from .import_dialog import ImportDialog
from .inventory import preferences
from .stock import read_stock
from .studio import api, mapping, thumbnail


def text(value, name="secondary"):
    label = QLabel(value)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def button(title, slot):
    btn = QPushButton(title)
    btn.setAutoDefault(False)
    btn.clicked.connect(slot)
    return btn


def line(*items):
    layout = QHBoxLayout()
    for item in items:
        if item is None:
            layout.addStretch()
        else:
            layout.addWidget(item)
    return layout


class CatalogTask(QThread):
    progress = Signal(str)

    def __init__(self, path, number="", spares=False):
        super().__init__()
        self.path = path
        self.number = number
        self.spares = spares
        self.error = ""
        self.rows = []

    def run(self):
        try:
            if self.number:
                self.progress.emit(
                    "Rapprochement des pièces avec la bibliothèque de Studio…"
                )
                try:
                    saved = preferences(self.path.parent / "correspondances.local.json")
                except (OSError, ValueError, RecursionError):
                    saved = {}
                self.rows, self.version = catalog.lookup(
                    self.path, self.number, self.spares, saved
                )
            else:
                catalog.download(self.path, self.progress.emit)
        except (ValueError, OSError, sqlite3.Error) as exc:
            self.error = str(exc)
        except Exception:  # noqa: BLE001 — frontière du fil Qt
            self.error = "Catalogue indisponible. Vérifiez la connexion et les données de Studio. L’ancien catalogue est conservé."


class SetLookup(QDialog):
    def __init__(self, parent, root):
        super().__init__(parent)
        self.setWindowTitle("Ajouter un set par numéro")
        self.setMinimumWidth(505)
        self.path = root / "catalogue.local.sqlite3"
        self.task = None
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 18)
        box.addWidget(text("Inventaires Rebrickable", "heading"))
        note = text(
            "Le téléchargement installe le catalogue public sur ce PC. La recherche est ensuite locale. Les figurines et sous-sets ne sont pas décomposés."
        )
        note.setWordWrap(True)
        box.addWidget(note)
        self.sync = button("", lambda: self.start(False))
        box.addWidget(self.sync)
        self.number = QLineEdit()
        self.number.setPlaceholderText("Ex. 10696 ou 10696-1")
        self.spares = QCheckBox("Inclure les pièces de rechange")
        box.addWidget(self.number)
        box.addWidget(self.spares)
        self.info = text("")
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        self.search = button("Vérifier les pièces", lambda: self.start(True))
        self.search.setObjectName("accent")
        self.cancel = button("Fermer", self.reject)
        box.addLayout(line(None, self.cancel, self.search))
        self.toggle()

    def toggle(self):
        for widget in (self.sync, self.search, self.number, self.spares, self.cancel):
            widget.setEnabled(not self.task)
        self.search.setEnabled(not self.task and self.path.exists())
        self.sync.setText(
            "Actualiser le catalogue"
            if self.path.exists()
            else "Télécharger le catalogue gratuit"
        )

    def start(self, lookup):
        if self.task:
            return
        try:
            number = catalog.normalize(self.number.text()) if lookup else ""
        except ValueError as exc:
            self.info.setText(str(exc))
            return
        self.task = CatalogTask(self.path, number, self.spares.isChecked())
        self.task.progress.connect(self.info.setText)
        self.task.finished.connect(self.completed)
        self.toggle()
        self.task.start()

    def completed(self):
        job = self.task
        self.task = None
        job.deleteLater()
        self.toggle()
        if job.error:
            self.info.setText(job.error)
        elif not job.number:
            self.info.setText("Catalogue prêt. Indiquez le numéro du set.")
        else:
            self.rows = job.rows
            self.code = job.number
            self.version = job.version
            self.accept()

    def reject(self):
        if not self.task:
            super().reject()


def size_in_name(name):
    match = re.search(r"\b(\d+)\s*[x×]\s*(\d+)\b", name, re.I)
    return " × ".join(match.groups()) if match else "Autres"


def category(name):
    name = name.lower()
    for prefix, label in (
        ("plate", "Plaques"),
        ("brick", "Briques"),
        ("tile", "Tuiles"),
        ("slope", "Pentes"),
        ("technic", "Technic"),
        ("wheel", "Roues"),
        ("minifig", "Figurines"),
        ("wedge", "Biseaux"),
        ("window", "Fenêtres"),
        ("door", "Portes"),
        ("baseplate", "Bases"),
    ):
        if name.startswith(prefix):
            return label
    return "Autres"


class Browser(QWidget):
    """Les filtres portent uniquement sur l’affichage du stock combiné."""

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.title = text("Pièces de la sélection", "heading")
        layout.addWidget(self.title)
        self.query = QLineEdit()
        self.query.setPlaceholderText(
            "Rechercher par référence, description Studio ou couleur"
        )
        self.query.setClearButtonEnabled(True)
        layout.addWidget(self.query)
        self.color = QComboBox()
        self.kind = QComboBox()
        self.size = QComboBox()
        for w in (self.color, self.kind, self.size):
            w.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            w.currentIndexChanged.connect(self.filter)
        self.minimum = QSpinBox()
        self.minimum.setRange(1, 999999)
        self.minimum.setPrefix("Min. ")
        self.minimum.setToolTip("Quantité minimale de la référence dans cette couleur")
        self.minimum.valueChanged.connect(self.filter)
        self.query.textChanged.connect(self.filter)
        layout.addLayout(line(self.color, self.kind, self.size, self.minimum))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            ["Aperçu", "Pièce", "Description Studio", "Couleur", "Qté"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(56)
        self.table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch
        )
        for col, width in [(0, 84), (1, 100), (3, 150), (4, 66)]:
            self.table.setColumnWidth(col, width)
        self.table.setIconSize(QSize(72, 48))
        self.table.setShowGrid(False)
        layout.addWidget(self.table, 1)
        self.note = text("")
        layout.addLayout(
            line(
                self.note, None, button("Réinitialiser les filtres", self.reset_filters)
            )
        )
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.render_one)
        self.table.verticalScrollBar().valueChanged.connect(
            lambda: self.timer.start(90)
        )
        self.rows = []
        self.names = None
        self.icons = {}

    def reset_filters(self):
        for widget in (self.query, self.color, self.size, self.kind, self.minimum):
            widget.blockSignals(True)
        self.query.clear()
        for combo in (self.color, self.size, self.kind):
            combo.setCurrentIndex(0)
        self.minimum.setValue(1)
        for widget in (self.query, self.color, self.size, self.kind, self.minimum):
            widget.blockSignals(False)
        self.filter()

    def show_stock(self, stock):
        if stock and self.names is None:
            try:
                self.names = mapping()[2]
            except (OSError, ValueError, ImportError, RuntimeError):
                self.names = {}
        self.rows = []
        for (part, color), n in sorted(stock.items()):
            desc = self.names.get(part, "")
            shade = f"{color} · {api().color_name(color)}" if self.names else str(color)
            self.rows.append(
                (part, color, n, desc, shade, category(desc), size_in_name(desc))
            )
        for combo, title, col in (
            (self.color, "Couleurs", 4),
            (self.kind, "Catégories", 5),
            (self.size, "Dimensions", 6),
        ):
            old = combo.currentData()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(title, None)
            for name in sorted({r[col] for r in self.rows}):
                combo.addItem(name, name)
            combo.setCurrentIndex(max(0, combo.findData(old)))
            combo.blockSignals(False)
        self.filter()

    def filter(self):
        needle = self.query.text().casefold().strip()
        filters = (
            self.color.currentData(),
            self.kind.currentData(),
            self.size.currentData(),
        )
        rows = [
            r
            for r in self.rows
            if r[2] >= self.minimum.value()
            and all(f is None or f == v for f, v in zip(filters, r[4:], strict=True))
            and needle in " ".join((r[0], r[3], r[4], r[5])).casefold()
        ]
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        for i, (p, c, n, desc, shade, _, _) in enumerate(rows):
            for col, value in enumerate(("", p, desc or "—", shade, str(n))):
                cell = QTableWidgetItem(value)
                if col == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, (p, c))
                cell.setToolTip(value)
                self.table.setItem(i, col, cell)
        self.table.setUpdatesEnabled(True)
        self.note.setText(
            f"{len(rows)} lignes visibles · {sum(r[2] for r in rows)} pièces affichées"
            + (" · Studio indisponible" if self.names == {} else "")
        )
        self.timer.start(30)

    def render_one(self):
        if not self.isVisible() or not self.names:
            return
        first = self.table.rowAt(0)
        if first < 0:
            return
        for i in range(
            first, min(self.table.rowCount(), first + self.table.height() // 56 + 2)
        ):
            cell = self.table.item(i, 0)
            if cell.text() or not cell.icon().isNull():
                continue
            pair = tuple(cell.data(Qt.ItemDataRole.UserRole))
            cached = pair in self.icons
            if not cached:
                pix = QPixmap()
                try:
                    if pair[0] + ".dat" in api().lib_index():
                        pix.loadFromData(thumbnail(*pair))
                except Exception:  # noqa: BLE001 — miniature facultative
                    pass
                if len(self.icons) >= 400:
                    self.icons.pop(next(iter(self.icons)))
                self.icons[pair] = QIcon(pix) if not pix.isNull() else None
            if self.icons[pair]:
                cell.setIcon(self.icons[pair])
            else:
                cell.setText("—")
            if not cached:
                self.timer.start(15)
                return


class CollectionDialog(QDialog):
    def __init__(self, parent, root):
        super().__init__(parent)
        self.root = root
        self.path = root / "collection.sqlite3"
        self.revision, self.entries = load(self.path)
        self.stock = None
        self.setWindowTitle("Astra · Ma collection")
        self.resize(1060, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        top = QHBoxLayout()
        layout.addLayout(top, 1)
        top.setSpacing(18)
        panel = QWidget()
        panel.setFixedWidth(302)
        top.addWidget(panel)
        left = QVBoxLayout(panel)
        left.setContentsMargins(0, 0, 0, 0)
        left.addWidget(text("Mes sets", "heading"))
        left.addWidget(text("Cochez les sets à combiner dans l’atelier."))
        self.list = QListWidget()
        self.list.currentRowChanged.connect(self.controls)
        self.list.itemChanged.connect(self.check)
        left.addWidget(self.list, 1)
        self.name = QLineEdit()
        self.name.setMaxLength(100)
        self.name.setPlaceholderText("Nom du set")
        self.name.textEdited.connect(self.rename)
        left.addWidget(self.name)
        self.copies = QSpinBox()
        self.copies.setRange(1, 999)
        self.copies.valueChanged.connect(self.multiply)
        self.delete = button("Retirer", self.drop)
        left.addLayout(line(QLabel("Exemplaires"), self.copies, None, self.delete))
        self.current = button("+  Stock de l’atelier", self.capture)
        self.current.setEnabled(bool(parent.stock) and not parent.from_collection)
        if parent.from_collection:
            self.current.setToolTip("Ce stock provient déjà de la collection.")
        left.addWidget(self.current)
        left.addLayout(
            line(
                button("+  CSV / XML", self.file),
                button("+  N° de set", self.by_number),
            )
        )
        self.browser = Browser()
        top.addWidget(self.browser, 1)
        self.total = text("", "tag")
        self.save = button("Enregistrer", lambda: self.commit(False))
        self.apply = button("Enregistrer et utiliser", lambda: self.commit(True))
        self.apply.setObjectName("accent")
        layout.addLayout(
            line(
                self.total, None, button("Annuler", self.reject), self.save, self.apply
            )
        )
        help_label = text(
            "Les filtres ne modifient pas le stock. « Enregistrer et utiliser » remplace le stock de l’atelier et réinitialise la conversation."
        )
        help_label.setWordWrap(True)
        layout.addWidget(help_label)
        self.rebuild(0)

    def warn(self, message):
        self.parent().warn(message)

    def rebuild(self, index):
        self.list.blockSignals(True)
        self.list.clear()
        for e in self.entries:
            item = QListWidgetItem()
            item.setCheckState(
                Qt.CheckState.Checked if e.selected else Qt.CheckState.Unchecked
            )
            self.list.addItem(item)
            self.describe(self.list.count() - 1)
        self.list.setCurrentRow(index)
        self.list.blockSignals(False)
        self.controls(self.list.currentRow())
        self.refresh()

    def describe(self, i):
        e = self.entries[i]
        item = self.list.item(i)
        old = self.list.blockSignals(True)
        item.setText(f"{e.name}\n{e.copies} × {e.stock.total()} pièces")
        item.setToolTip(e.name + " " + e.number)
        self.list.blockSignals(old)

    def controls(self, i):
        for widget in (self.name, self.copies, self.delete):
            widget.setEnabled(i >= 0)
        self.name.setText(self.entries[i].name if i >= 0 else "")
        self.copies.blockSignals(True)
        self.copies.setValue(self.entries[i].copies if i >= 0 else 1)
        self.copies.blockSignals(False)

    def rename(self, name):
        i = self.list.currentRow()
        self.entries[i].name = name
        self.describe(i)
        if not self.stock or not name.strip():
            self.refresh()

    def multiply(self, n):
        i = self.list.currentRow()
        self.entries[i].copies = n
        self.describe(i)
        self.refresh()

    def check(self, item):
        self.entries[self.list.row(item)].selected = (
            item.checkState() == Qt.CheckState.Checked
        )
        self.refresh()

    def refresh(self):
        try:
            self.stock = combine(self.entries)
            count = sum(e.copies for e in self.entries if e.selected)
            unit = "exemplaires" if count > 1 else "exemplaire"
            self.total.setText(f"{count} {unit} · {self.stock.total()} pièces")
        except ValueError as exc:
            self.stock = Counter()
            self.total.setText(str(exc))
        self.browser.show_stock(self.stock)
        self.apply.setEnabled(bool(self.stock))

    def drop(self):
        i = self.list.currentRow()
        self.entries.pop(i)
        self.rebuild(min(i, len(self.entries) - 1))

    def insert(self, name, stock, number=""):
        for i, e in enumerate(self.entries):
            if (number and e.number == number) or stock == e.stock:
                self.list.setCurrentRow(i)
                self.warn(
                    "Ce set ou cet inventaire existe déjà. Ajustez le nombre d’exemplaires. Pour le remplacer, retirez-le puis ajoutez-le à nouveau avant d’enregistrer."
                )
                return
        self.entries.append(SetEntry(name[:100], stock.copy(), number=number))
        self.rebuild(len(self.entries) - 1)

    def capture(self):
        self.insert(f"Atelier {len(self.entries) + 1}", self.parent().stock)

    def file(self):
        name, _ = QFileDialog.getOpenFileName(
            self, "Ajouter un inventaire", "", "Inventaire (*.csv *.xml)"
        )
        if not name:
            return
        path = Path(name)
        try:
            if path.suffix.lower() == ".xml":
                dialog = ImportDialog(self, path, collection=True)
                dialog.finished.connect(dialog.deleteLater)
                if not dialog.exec():
                    return
                stock = dialog.stock
            else:
                stock = read_stock(path)
            self.insert(path.stem, stock)
        except (ValueError, OSError, csv.Error) as exc:
            self.warn(exc)

    def by_number(self):
        source = SetLookup(self, self.root)
        source.finished.connect(source.deleteLater)
        if not source.exec():
            return
        name = f"Set {source.code} · v{source.version}"
        dialog = ImportDialog(self, None, rows=source.rows, collection=True)
        dialog.setWindowTitle(f"Astra · {name} · Rebrickable")
        dialog.finished.connect(dialog.deleteLater)
        if dialog.exec():
            self.insert(name, dialog.stock, source.code)

    def commit(self, use):
        try:
            stock = combine(self.entries)
            if use and not stock:
                raise ValueError("Cochez au moins un set.")
            persist(self.path, self.revision, self.entries)
        except (OSError, ValueError, sqlite3.Error) as exc:
            return self.warn(exc)
        self.stock = stock if use else None
        self.accept()
