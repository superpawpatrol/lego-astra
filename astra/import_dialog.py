"""Contrôle du stock avant remplacement et résolution des variantes."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .inventory import analyse, collect, preferences, remember, report
from .studio import ROOT, thumbnail


class ImportDialog(QDialog):
    def __init__(self, parent, path, local=ROOT / "correspondances.local.json"):
        super().__init__(parent)
        self.setWindowTitle("Astra · Vérifier l’inventaire BrickLink")
        self.resize(930, 610)
        self.local = local
        try:
            saved = preferences(local)
        except (OSError, ValueError, RecursionError):
            parent.warn(
                "Correspondances locales illisibles. Astra les ignore pour cet import."
            )
            saved = {}
        self.rows = analyse(path, saved)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        self.summary = QLabel()
        self.summary.setObjectName("heading")
        layout.addWidget(self.summary)
        layout.addWidget(
            QLabel(
                "L’import remplacera le set actuel. Les lignes sans code LDraw seront exclues."
            )
        )
        self.table = QTableWidget(len(self.rows), 5)
        self.table.setHorizontalHeaderLabels(
            ["BrickLink", "Couleur BL", "Quantité", "LDraw / couleur", "État"]
        )
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.Interactive
        )
        self.table.setColumnWidth(4, 315)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for i, row in enumerate(self.rows):
            for j, text in enumerate((row.ref, row.color, row.qty, "", "")):
                self.table.setItem(i, j, QTableWidgetItem(text))
        layout.addWidget(self.table, 1)
        details = QHBoxLayout()
        self.image = QLabel()
        self.image.setFixedSize(180, 110)
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setWordWrap(True)
        details.addWidget(self.image)
        panel = QVBoxLayout()
        self.note = QLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        panel.addWidget(self.note)
        self.choice = QComboBox()
        self.choice.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.choice.currentIndexChanged.connect(self.choose)
        panel.addWidget(self.choice)
        self.save = QCheckBox(
            "Mémoriser mes choix sur cet ordinateur par référence et couleur BrickLink"
        )
        self.save.setVisible(any(len(r.choices) > 1 for r in self.rows))
        panel.addWidget(self.save)
        details.addLayout(panel, 1)
        layout.addLayout(details)
        buttons = QHBoxLayout()
        export = QPushButton("Exporter le rapport CSV")
        export.clicked.connect(self.export)
        buttons.addWidget(export)
        buttons.addStretch()
        cancel = QPushButton("Annuler")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.apply = QPushButton()
        self.apply.setObjectName("accent")
        self.apply.clicked.connect(self.commit)
        buttons.addWidget(self.apply)
        layout.addLayout(buttons)
        self.table.currentCellChanged.connect(self.inspect)
        self.refresh()
        self.table.setCurrentCell(
            next((i for i, r in enumerate(self.rows) if not r.selected), 0), 0
        )

    def refresh(self):
        for i, row in enumerate(self.rows):
            self.table.item(i, 3).setText(
                "%s / %s" % row.selected if row.selected else "—"
            )
            self.table.item(i, 4).setText(row.status)
        omitted = sum(not r.selected for r in self.rows)
        try:
            self.stock = collect(self.rows)
            count = self.stock.total()
            pieces = "pièces retenues" if count > 1 else "pièce retenue"
            lines = "lignes exclues" if omitted > 1 else "ligne exclue"
            self.summary.setText(
                f"{count} {pieces}   ·   {omitted} {lines} sur {len(self.rows)}"
            )
        except ValueError as exc:
            self.stock = None
            self.summary.setText(str(exc))
        self.apply.setEnabled(bool(self.stock))
        self.apply.setText(
            "Importer uniquement les lignes validées" if omitted else "Importer le set"
        )

    def inspect(self, i):
        if i < 0:
            return
        row = self.rows[i]
        self.choice.blockSignals(True)
        self.choice.clear()
        if len(row.choices) > 1:
            self.choice.addItem(
                "Ne pas importer cette référence dans cette couleur", None
            )
        for pair, name in row.choices.items():
            self.choice.addItem(f"{pair[0]}  ·  {name}", pair)
        self.choice.setCurrentIndex(
            next(
                (
                    j
                    for j in range(self.choice.count())
                    if self.choice.itemData(j) == row.selected
                ),
                -1,
            )
        )
        self.choice.setVisible(bool(row.choices))
        self.choice.setEnabled(len(row.choices) > 1)
        self.choice.blockSignals(False)
        self.note.setText(
            "Choisissez la variante LDraw pour toutes les lignes de même référence et couleur."
            if len(row.choices) > 1
            else (row.choices.get(row.selected) or row.status)
        )
        self.preview(row)

    def preview(self, row):
        self.image.setText(
            "Aperçu indisponible" if row.selected else "Aucune pièce retenue"
        )
        if row.selected:
            pix = QPixmap()
            try:
                if pix.loadFromData(thumbnail(*row.selected)):
                    self.image.setPixmap(pix)
            except Exception:  # noqa: BLE001 — un rendu facultatif ne doit pas bloquer l'import
                return

    def choose(self):
        row = self.rows[self.table.currentRow()]
        for other in self.rows:
            if other.token == row.token and len(other.choices) > 1:
                other.selected = self.choice.currentData()
                other.status = "Choisie" if other.selected else "Variante à choisir"
        self.preview(row)
        self.refresh()

    def commit(self):
        if not self.stock:
            return
        if self.save.isChecked():
            try:
                remember(self.local, self.rows)
            except (OSError, ValueError, RecursionError) as exc:
                self.parent().warn(
                    f"Choix non enregistrés. Décochez la mémorisation pour continuer.\n{exc}"
                )
                return
        self.accept()

    def export(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "Rapport d’import", "rapport-import.csv", "CSV (*.csv)"
        )
        if name:
            try:
                report(Path(name), self.rows)
            except OSError as exc:
                self.parent().warn(exc)
