"""Formulaire des opérations et édition facultative du programme JSON."""

import json

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .architect import parse
from .gui import button, label, row
from .operations import Blueprint
from .optimise import Policy, fit

FIELDS = {
    "part": "Référence LDraw",
    "color": "Couleur LDraw",
    "origin": "Origine (X, Y, Z)",
    "ry": "Rotation Y (°)",
    "length": "Longueur (tenons)",
    "width": "Largeur (tenons)",
    "height": "Hauteur (rangs)",
    "depth": "Profondeur",
    "levels": "Niveaux",
    "first": "Premier rang (depuis 0)",
    "count": "Nombre (X, Y, Z)",
    "copies": "Copies",
    "pivot": "Pivot (X, Y, Z)",
    "delta": "Pas de copie (X, Y, Z)",
    "pitch": "Pas (X, Y, Z)",
    "thickness": "Épaisseur (tenons)",
    "anchor": "Pièce support",
    "dx": "Décalage X",
    "dz": "Décalage Z",
    "source": "Module source",
}


class Editor(QDialog):
    def __init__(self, parent, program):
        super().__init__(parent)
        self.resize(690, 620)
        self.setWindowTitle("Paramètres de conception")
        root = QVBoxLayout(self)
        self.select = QComboBox()
        self.select.setAccessibleName("Opération du sous-ensemble")
        self.raw = QPlainTextEdit()
        self.raw.setAccessibleName("Programme JSON de l’architecte")
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.data = (
            program.model_dump(mode="json", exclude_none=True)
            if program
            else {"message": "Ma création", "modules": []}
        )
        self.advanced = QCheckBox("JSON avancé")
        root.addLayout(row(self.select, self.advanced))
        root.addWidget(
            label(
                "Les distances sont en unités LDraw. Un tenon mesure 20 unités, une plaque 8 et une brique 24. Le recalcul reste local.",
                wrap=True,
            )
        )
        root.addWidget(self.scroll, 1)
        root.addWidget(self.raw, 1)
        self.error = label("", wrap=True)
        root.addWidget(self.error)
        root.addLayout(
            row(
                None,
                button("Annuler", self.reject),
                button("Recalculer", self.validate, True),
            )
        )
        self.populate(parent.list.currentRow())
        self.select.currentIndexChanged.connect(self.show_operation)
        self.advanced.toggled.connect(self.toggle)
        if program:
            self.toggle(False)
        else:
            self.advanced.setChecked(True)

    def populate(self, selected):
        self.select.blockSignals(True)
        self.select.clear()
        for i, module in enumerate(self.data["modules"]):
            for j, op in enumerate(module["operations"]):
                self.select.addItem(
                    f"{i + 1} · {module['name']}   /   {j + 1} · {op['op']}", (i, j)
                )
                if i == selected and j == 0:
                    self.select.setCurrentIndex(self.select.count() - 1)
        self.select.blockSignals(False)

    def toggle(self, advanced):
        if advanced:
            self.raw.setPlainText(json.dumps(self.data, ensure_ascii=False, indent=2))
        elif self.raw.toPlainText():
            try:
                program = parse(self.raw.toPlainText(), Blueprint)
                if not program.modules:
                    raise ValueError("Ajoutez au moins un sous-ensemble.")
            except ValueError as exc:
                self.advanced.blockSignals(True)
                self.advanced.setChecked(True)
                self.advanced.blockSignals(False)
                self.error.setText(str(exc)[:280])
                return
            self.data = program.model_dump(mode="json", exclude_none=True)
            self.populate(0)
        self.raw.setVisible(advanced)
        self.scroll.setVisible(not advanced)
        self.select.setEnabled(not advanced)
        self.error.clear()
        if not advanced:
            self.show_operation()

    def show_operation(self):
        i, j = self.select.currentData()
        module = self.data["modules"][i]
        op = module["operations"][j]
        widget = QWidget()
        form = QFormLayout(widget)
        form.setSpacing(9)

        def field(name, obj, k):
            value = obj[k]
            if isinstance(value, str):
                edit = QLineEdit(value)
                edit.textChanged.connect(lambda text: obj.__setitem__(k, text))
            else:
                edit = QSpinBox()
                edit.setRange(-100000, 999999)
                if k == "ry":
                    edit.setSingleStep(90)
                edit.setValue(value)
                edit.valueChanged.connect(lambda n: obj.__setitem__(k, n))
            edit.setAccessibleName(name)
            return edit

        form.addRow("Sous-ensemble", field("Nom", module, "name"))

        def vector(name, values):
            form.addRow(
                name,
                row(
                    *(
                        field(f"{name} · {axis}", values, index)
                        for index, axis in enumerate("XYZ")
                    )
                ),
            )

        vector("Décalage du module", module["shift"])
        merge = QCheckBox("Assembler en une étape")
        merge.setChecked(module["merge"])
        merge.toggled.connect(lambda checked: module.update(merge=checked))
        form.addRow(merge)
        for k, name in FIELDS.items():
            if k not in op:
                continue
            if isinstance(op[k], list):
                vector(name, op[k])
            else:
                form.addRow(name, field(name, op, k))
        if "pattern" in op:
            alternate = QCheckBox("Décaler les joints si possible")
            alternate.setChecked(op["pattern"] == "staggered")
            alternate.toggled.connect(
                lambda checked: op.update(
                    pattern="staggered" if checked else "straight"
                )
            )
            form.addRow(alternate)
        if op["op"] == "place" or "openings" in op:
            form.addRow(
                label(
                    "Les placements libres et les ouvertures sont modifiables dans JSON avancé.",
                    wrap=True,
                )
            )
        self.scroll.setWidget(widget)

    def validate(self):
        try:
            self.program = parse(
                self.raw.toPlainText()
                if self.advanced.isChecked()
                else json.dumps(self.data),
                Blueprint,
            )
            if not self.program.modules:
                raise ValueError("Ajoutez au moins un sous-ensemble.")
            if self.parent().rows:
                fit(
                    self.program,
                    self.parent().rows,
                    Policy(self.parent().policy.currentIndex()),
                )
        except ValueError as exc:
            self.error.setText(str(exc)[:320])
            return
        self.accept()
