"""Lecture du bilan de conception et choix explicite d'une amélioration locale."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHeaderView,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from .gui import button, label, row


def table(headings):
    widget = QTableWidget(0, len(headings))
    widget.setHorizontalHeaderLabels(headings)
    widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    widget.verticalHeader().hide()
    widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    widget.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    return widget


def append(widget, values, color=None):
    idx = widget.rowCount()
    widget.insertRow(idx)
    for j, value in enumerate(values):
        item = QTableWidgetItem(str(value))
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        if color:
            item.setBackground(QColor(color))
        widget.setItem(idx, j, item)


class Dashboard(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Astra · Qualité du montage")
        self.resize(1020, 640)
        self.action = None
        p = parent.flow.proposal
        self.frames = p.frames
        stock = parent.flow.stock
        used = p.plan.usage()
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)
        errors = sum(f.illegal for f in self.frames)
        alerts = sum(f.warning for f in self.frames)
        root.addLayout(
            row(
                label("Qualité du montage", "heading"),
                None,
                label(
                    f"{used.total()} / {stock.total()} pièces  ·  Stock respecté",
                    "tag",
                ),
                label(f"Couleurs vérifiées · {len({c for _, c in used})}", "tag"),
            )
        )
        root.addWidget(
            label(
                f"{len(self.frames)} étapes   ·   Défauts de géométrie ou de liaison sur {errors}   ·   Appuis ou accès à vérifier sur {alerts}. Les contrôles Studio restent obligatoires.",
                wrap=True,
            )
        )
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.steps = table(
            [
                "Étape",
                "Pièces",
                "Marge¹",
                "Collisions",
                "Bloquées",
                "Isolées",
                "Liaisons²",
                "En surplomb",
                "Accès",
            ]
        )
        self.steps.setAccessibleName("Contrôles par étape")
        for f in self.frames:
            append(
                self.steps,
                [
                    f.step,
                    f.count,
                    f"{f.margin:.2f}",
                    len(f.collisions),
                    len(f.blocked),
                    len(f.loose),
                    f.assumed,
                    len(f.overhang),
                    len(f.access),
                ],
                "#ffe5df" if f.illegal else "#fff1ce" if f.warning else None,
            )
        self.tabs.addTab(self.steps, "Étapes")
        inventory = table(
            ["Référence", "Couleur LDraw", "Stock", "Utilisées", "Restantes"]
        )
        for (ref, color), n in sorted(stock.items()):
            qty = used[ref, color]
            append(inventory, [ref, color, n, qty, n - qty])
        self.tabs.addTab(inventory, "Stock")
        log = QPlainTextEdit()
        log.setReadOnly(True)
        log.setPlainText(
            "\n".join(p.changes) or "Aucune adaptation sur cette proposition."
        )
        self.tabs.addTab(log, f"Modifications ({len(p.changes)})")
        self.details = label("", "step", True)
        root.addWidget(self.details)
        self.filter = QCheckBox("Étapes à examiner uniquement")
        self.filter.toggled.connect(self.filter_rows)
        self.locate = button("Voir dans la 3D", lambda: self.choose("locate"))
        root.addLayout(row(self.filter, None, self.locate))
        self.steps.itemSelectionChanged.connect(self.update_details)
        self.steps.cellDoubleClicked.connect(lambda *_: self.choose("locate"))
        self.tabs.currentChanged.connect(self.change_tab)
        self.steps.selectRow(
            next(
                (i for i, f in enumerate(self.frames) if f.illegal or f.warning),
                len(self.frames) - 1,
            )
        )
        root.addWidget(
            label(
                "¹ Marge en tenons entre le centre de gravité estimé et les bords d’appui au sol. Une valeur négative indique un risque de basculement. ² Liaisons supposées. Les volumes, contacts et obstacles à la pose verticale sont approximés. Vérifiez la solidité et l’ordre de montage à la main.",
                wrap=True,
            )
        )
        self.fix = button("Autocorriger", lambda: self.choose("fix"))
        self.fix.setEnabled(bool(errors))
        self.strengthen = button("Renforcer", lambda: self.choose("strengthen"))
        self.strengthen.setEnabled(any(f.overhang for f in self.frames))
        self.save_parts = button("Économiser des pièces", lambda: self.choose("save"))
        root.addLayout(
            row(
                self.fix,
                self.strengthen,
                self.save_parts,
                None,
                button("Fermer", self.reject),
            )
        )
        for b in (self.fix, self.strengthen, self.save_parts):
            b.setToolTip(
                "Proposer une variante locale à examiner avant construction. Aucun appel IA."
            )
        self.change_tab(0)

    def filter_rows(self, enabled):
        for i, f in enumerate(self.frames):
            self.steps.setRowHidden(i, enabled and not (f.illegal or f.warning))
        first = next(
            (i for i in range(len(self.frames)) if not self.steps.isRowHidden(i)), None
        )
        if first is None:
            self.steps.clearSelection()
        else:
            self.steps.selectRow(first)
        self.update_details()

    def change_tab(self, index):
        for w in (self.filter, self.details, self.locate):
            w.setVisible(index == 0)

    def update_details(self):
        active = bool(self.steps.selectedItems())
        self.locate.setEnabled(active)
        if not active:
            self.details.setText("Aucune étape à signaler.")
            return
        f = self.frames[self.steps.currentRow()]
        center = " / ".join(f"{v:.1f}" for v in f.center)
        ids = ", ".join(map(str, sorted(f.problem_ids)))
        self.details.setText(
            f"Étape {f.step} · centre X / Y / Z en LDraw   {center}"
            + (
                "   ·   Pièces " + ids[:56] + ("…" if len(ids) > 56 else "")
                if ids
                else ""
            )
        )
        self.details.setToolTip(ids)

    def choose(self, action):
        self.action = action
        self.accept()
