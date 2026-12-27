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
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .inventory import analyse, collect, preferences, remember, report
from .locations import DATA as ROOT
from .stock import key
from .studio import api, mapping, thumbnail


class ImportDialog(QDialog):
    def __init__(
        self,
        parent,
        path,
        local=ROOT / "correspondances.local.json",
        *,
        rows=None,
        collection=False,
    ):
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
        self.rows = analyse(path, saved) if rows is None else rows
        self.unresolved = {
            id(row) for row in self.rows if rows is not None and not row.choices
        }
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        self.summary = QLabel()
        self.summary.setObjectName("heading")
        layout.addWidget(self.summary)
        layout.addWidget(
            QLabel(
                "Ajout à la collection · Les lignes RB viennent de Rebrickable. Les lignes sans code LDraw seront exclues."
                if collection
                else "L’import remplacera le set actuel. Les lignes sans code LDraw seront exclues."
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
        edit = QHBoxLayout()
        self.manual_part = QLineEdit()
        self.manual_part.setPlaceholderText("Référence LDraw")
        self.manual_color = QLineEdit()
        self.manual_color.setPlaceholderText("Couleur LDraw")
        self.manual_apply = QPushButton("Confirmer cette pièce")
        self.manual_apply.clicked.connect(self.assign)
        for w in (self.manual_part, self.manual_color, self.manual_apply):
            edit.addWidget(w)
        panel.addLayout(edit)
        self.save = QCheckBox(
            "Mémoriser les variantes proposées par référence et couleur"
        )
        self.save.setVisible(any(r.needs_choice for r in self.rows))
        panel.addWidget(self.save)
        details.addLayout(panel, 1)
        layout.addLayout(details)
        buttons = QHBoxLayout()
        export = QPushButton("Exporter le rapport CSV")
        export.clicked.connect(self.export)
        buttons.addWidget(export)
        self.next_issue = QPushButton("Ligne à vérifier ↓")
        self.next_issue.clicked.connect(self.jump_issue)
        buttons.addWidget(self.next_issue)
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

    def jump_issue(self):
        start = self.table.currentRow()
        for step in range(1, len(self.rows) + 1):
            i = (start + step) % len(self.rows)
            if not self.rows[i].selected:
                self.table.setCurrentCell(i, 0)
                return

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
        self.next_issue.setEnabled(bool(omitted))
        self.apply.setEnabled(bool(self.stock))
        self.apply.setText(
            "Importer uniquement les lignes validées" if omitted else "Importer le set"
        )

    def inspect(self, i):
        if i < 0:
            return
        row = self.rows[i]
        for w in (self.manual_part, self.manual_color, self.manual_apply):
            w.setVisible(id(row) in self.unresolved)
        self.manual_part.clear()
        self.manual_color.clear()
        self.choice.blockSignals(True)
        self.choice.clear()
        if row.needs_choice:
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
        self.choice.setEnabled(row.needs_choice)
        self.choice.blockSignals(False)
        self.note.setText(
            "Choisissez la variante LDraw pour toutes les lignes de même référence et couleur."
            if row.needs_choice
            else (row.choices.get(row.selected) or row.status)
        )
        if id(row) in self.unresolved:
            self.note.setText(
                "Vérifiez la pièce et sa couleur sur votre set avant de confirmer les codes LDraw."
            )
        self.preview(row)

    def assign(self):
        row = self.rows[self.table.currentRow()]
        if id(row) not in self.unresolved:
            return
        try:
            pair = key(self.manual_part.text(), self.manual_color.text())
            part, color = pair
            if part + ".dat" not in api().lib_index() or any(
                api().color_problems({(part + ".dat", color): 1})
            ):
                raise ValueError("Pièce ou couleur non vérifiable dans Studio.")
        except (ValueError, OSError) as exc:
            self.note.setText(str(exc))
            return
        row.manual = True
        row.choices = {pair: mapping()[2].get(part, "")}
        row.selected = pair
        row.status = "Confirmée manuellement"
        self.refresh()
        self.inspect(self.table.currentRow())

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
            if (
                other is row
                or not row.manual
                and not other.manual
                and other.token == row.token
            ) and other.needs_choice:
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
