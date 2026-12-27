"""Exploration modale. Le projet ouvert reste intact jusqu'à la validation."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .bundle import publish_bundle
from .canvas import Canvas
from .creative import Criteria, available, explore
from .designer import Task
from .gui import button, label, row
from .usage import summary


class Ideas(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.w = parent.w
        self.designer = parent
        self.reference = parent.flow.proposal or (
            self.w.current.plan if self.w.current else None
        )
        self.choice = self.results = self.job = self.canvas = self.folder = None
        self.ai = False
        self.setWindowTitle("Astra 3.0 · Assistant créatif")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1140, 700)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        self.body = QWidget()
        layout.addWidget(self.body, 1)
        root = QVBoxLayout(self.body)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        self.total = label("", "tag")
        root.addLayout(
            row(label("Que puis-je construire ?", "heading"), None, self.total)
        )
        self.prompt = QLineEdit(parent.prompt.text())
        self.prompt.setPlaceholderText("Thème ou consignes pour l’IA…")
        self.prompt.setMaxLength(4000)
        self.prompt.setAccessibleName("Consignes pour l’assistant")
        self.local = button("Explorer localement", lambda: self.search(False), True)
        self.remote = button("Explorer avec l’IA", lambda: self.search(True))
        self.remote.setVisible(not parent.local)
        root.addLayout(row(self.prompt, self.local, self.remote))
        initial = Criteria.from_text(self.prompt.text())
        self.count = QSpinBox()
        self.count.setAccessibleName("Nombre de constructions simultanées")
        self.count.setRange(1, 3)
        self.count.setValue(initial.count)
        self.minimum = QSpinBox()
        self.minimum.setAccessibleName("Pourcentage minimum de pièces utilisées")
        self.minimum.setRange(0, 100)
        self.minimum.setSuffix(" %")
        self.minimum.setValue(initial.minimum)
        self.child = QCheckBox("Enfant · 7 ans et +")
        self.child.setChecked(initial.child)
        self.child.setToolTip(
            "40 pièces, 15 étapes, 5 pièces par étape au plus et aucun avertissement. Repère indicatif, avec supervision."
        )
        self.remaining = QCheckBox("Pièces restantes")
        self.remaining.setChecked(initial.remaining)
        self.maximum = QCheckBox("Maximum de pièces")
        self.maximum.setChecked(initial.maximum)
        root.addLayout(
            row(
                label("Modèles simultanés"),
                self.count,
                label("Minimum"),
                self.minimum,
                None,
                self.child,
                self.remaining,
                self.maximum,
            )
        )
        self.help = label(
            "En local, les filtres s’appliquent aux recettes du set. Le thème libre nécessite l’IA."
            + (
                " L’IA reçoit le texte, le stock disponible et le plan en cas de variante."
                if not parent.local
                else ""
            ),
            wrap=True,
        )
        root.addWidget(self.help)
        split = QHBoxLayout()
        root.addLayout(split, 1)
        left = QVBoxLayout()
        split.addLayout(left, 6)
        self.table = QTableWidget(0, 5)
        self.table.setAccessibleName("Propositions vérifiées")
        self.table.setHorizontalHeaderLabels(
            ["Proposition", "Pièces", "Stock", "Étapes", "Difficulté"]
        )
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(48)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        for k, size in enumerate((62, 78, 66, 90), 1):
            self.table.setColumnWidth(k, size)
        self.table.currentCellChanged.connect(self.select)
        left.addWidget(self.table, 1)
        self.balance = label("", wrap=True)
        left.addWidget(self.balance)
        right = QVBoxLayout()
        split.addLayout(right, 5)
        self.members = QComboBox()
        self.members.setAccessibleName("Construction à visualiser")
        self.members.currentIndexChanged.connect(self.preview)
        self.reset = button(
            "Recentrer", lambda: self.canvas.home() if self.canvas else None
        )
        right.addLayout(row(self.members, self.reset))
        self.view = QStackedWidget()
        hint = label("Sélectionnez une proposition pour l’observer en 3D.", wrap=True)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.view.addWidget(hint)
        right.addWidget(self.view, 1)
        self.info = label("", wrap=True)
        right.addWidget(self.info)
        self.variants = button("Variantes", self.vary)
        self.variants.setToolTip(
            "Rechercher des variantes du modèle affiché avec le même moteur."
        )
        self.use = button("Examiner le plan", self.adopt, True)
        self.open = button("Ouvrir le dossier", lambda: self.w.open_file(self.folder))
        self.open.hide()
        root.addLayout(row(self.variants, None, self.open, self.use))
        self.status = label("", wrap=True)
        self.close_btn = button("Fermer", self.reject)
        self.close_btn.setMaximumWidth(145)
        layout.addLayout(row(self.status, self.close_btn))
        for widget in self.findChildren(type(self.close_btn)):
            widget.setAutoDefault(False)
        for signal in [
            self.minimum.valueChanged,
            self.count.valueChanged,
            self.remaining.toggled,
            self.child.toggled,
            self.maximum.toggled,
            self.prompt.textChanged,
        ]:
            signal.connect(self.clear)
        self.clear()
        self.finished.connect(self.dispose)

    def criteria(self):
        return Criteria(
            self.count.value(),
            self.minimum.value(),
            self.child.isChecked(),
            self.remaining.isChecked(),
            self.maximum.isChecked(),
        )

    def stock(self):
        return available(
            self.designer.flow.stock,
            self.w.current.plan if self.w.current else None,
            self.criteria(),
        )

    def dispose(self):
        if self.canvas:
            self.canvas.close_engine()

    def clear(self):
        self.results = None
        self.variants.setText(
            "Variantes du modèle"
            if self.designer.local
            else "Variantes du modèle avec l’IA"
        )
        self.status.setToolTip("")
        self.table.setRowCount(0)
        self.members.clear()
        self.info.clear()
        self.balance.clear()
        self.view.setCurrentIndex(0)
        self.use.setEnabled(False)
        self.variants.setVisible(True)
        self.variants.setEnabled(
            bool(self.reference)
            and self.count.value() == 1
            and not self.remaining.isChecked()
        )
        try:
            self.total.setText(f"{self.stock().total()} pièces disponibles")
            self.status.setText("Choisissez vos critères, puis lancez une exploration.")
        except ValueError as exc:
            self.total.setText("Stock indisponible")
            self.status.setText(str(exc))

    def start(self, kind, action):
        self.body.setEnabled(False)
        self.status.setText("Préparation…")
        self.close_btn.setText("Interrompre")
        self.job = Task(kind, action)
        self.job.progress.connect(self.status.setText)
        self.job.finished.connect(self.complete)
        self.job.start()

    def search(self, ai, source=None):
        if self.job:
            return
        try:
            stock = self.stock()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        options = self.criteria()
        prompt = self.prompt.text().strip()
        self.pending_ai = ai
        self.start(
            "search",
            lambda job: explore(
                stock, options, job.report, ai=ai, request=prompt, source=source
            ),
        )

    def vary(self):
        if self.results:
            self.search(self.ai, self.selected().models[0].proposal)
        else:
            self.search(not self.designer.local, self.reference)

    def complete(self):
        job = self.job
        self.job = None
        self.body.setEnabled(True)
        self.close_btn.setText("Fermer")
        self.w.log_calls(job)
        if job.entries:
            self.w.say("Activité IA", summary(job.entries))
        job.deleteLater()
        if job.error:
            self.status.setText(
                (
                    "Recherche ou export interrompu."
                    if job.isInterruptionRequested()
                    else job.error[:270]
                )
                + (" Résultats précédents conservés." if self.results else "")
            )
            return
        if job.kind == "export":
            self.folder = job.result
            self.open.show()
            self.status.setText("Atelier exporté dans " + str(self.folder))
            self.w.say("Astra", "Atelier créé dans " + str(self.folder))
            self.w.open_file(self.folder / "index.html")
            return
        self.clear()
        self.ai = self.pending_ai
        self.variants.setText("Variantes avec l’IA" if self.ai else "Variantes locales")
        self.results = job.result
        self.table.setRowCount(len(self.results.choices))
        for i, c in enumerate(self.results.choices):
            name = " + ".join(m.title for m in c.models)
            used = c.used.total()
            steps = sum(len(m.proposal.plan.steps) for m in c.models)
            for k, value in enumerate(
                [
                    name,
                    str(used),
                    f"{used / self.results.stock.total():.1%}".replace(".", ","),
                    str(steps),
                    "★" * c.difficulty + "☆" * (5 - c.difficulty),
                ]
            ):
                item = QTableWidgetItem(value)
                item.setToolTip(name + f" · difficulté {c.difficulty}/5")
                if k:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(i, k, item)
        self.table.setCurrentCell(0, 0)
        self.status.setText(
            ("IA" if self.ai else "Local")
            + f" · {len(self.results.choices)} "
            + (
                "proposition vérifiée"
                if len(self.results.choices) == 1
                else "propositions vérifiées"
            )
            + (
                f" · {len(self.results.excluded)} référence(s) exclue(s)"
                if self.results.excluded
                else ""
            )
            + (" Meilleur taux trouvé en tête." if self.maximum.isChecked() else "")
        )
        self.status.setToolTip(", ".join(self.results.excluded))

    def selected(self):
        return self.results.choices[self.table.currentRow()]

    def select(self):
        if not self.results or self.table.currentRow() < 0:
            return
        group = self.selected()
        self.members.clear()
        self.members.addItems([m.title for m in group.models])
        warnings = sum(m.warnings for m in group.models)
        self.balance.setText(
            f"{self.results.stock.total() - group.used.total()} pièces restantes"
            + (
                f"  ·  {warnings} étape(s) à surveiller"
                if warnings
                else "  ·  Aucun avertissement"
            )
            + (
                "\n" + " + ".join(m.title for m in group.models)
                if len(group.models) > 1
                else ""
            )
        )
        self.variants.setEnabled(len(group.models) == 1)
        self.variants.setVisible(len(group.models) == 1)
        self.use.setEnabled(True)
        self.use.setText(
            "Construire et exporter séparément"
            if len(group.models) > 1 or self.remaining.isChecked()
            else "Examiner le plan"
        )

    def preview(self, index):
        if index < 0 or not self.results:
            return
        m = self.selected().models[index]
        if not self.canvas:
            self.canvas = Canvas(m.scene)
            self.view.addWidget(self.canvas)
        self.canvas.scene = m.scene
        self.canvas.step = len(m.proposal.plan.steps)
        self.canvas.ids = None
        self.canvas.home()
        self.view.setCurrentWidget(self.canvas)
        self.info.setText(
            f"{m.used.total()} pièces · {self.canvas.step} étapes · niveau {m.difficulty}/5 · "
            + (
                f"{m.warnings} étape(s) à surveiller"
                if m.warnings
                else "Géométrie vérifiée"
            )
        )
        self.info.setToolTip(m.proposal.program.message)

    def adopt(self):
        if self.job or not self.results:
            return
        c = self.selected()
        if len(c.models) > 1 or self.remaining.isChecked():
            output = self.w.output
            stock = self.stock()
            self.start(
                "export", lambda job: publish_bundle(c, stock, output, job.report)
            )
            return
        m = c.models[0]
        self.choice = (
            m.proposal,
            self.results.rows,
            self.results.excluded,
            self.prompt.text().strip() or m.title,
            m.scene,
            "Géométrie et stock vérifiés · " + m.title,
        )
        self.accept()

    def reject(self):
        if self.job:
            self.job.requestInterruption()
            self.status.setText("Arrêt demandé au prochain contrôle.")
            return
        super().reject()
