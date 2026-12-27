"""Exploration, brouillon et publication d'une nouvelle version depuis l'atelier 3D."""

import time

from PySide6.QtCore import QSignalBlocker, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .canvas import Canvas
from .export import build
from .gui import button, label, row
from .projects import Group
from .scene import Scene, revise


class Publication(QThread):
    progress = Signal(str)

    def __init__(self, plan, stock, output, groups=()):
        super().__init__()
        self.groups = groups
        self.args = (plan, stock.copy(), output)
        self.error = self.result = None

    def report(self, message):
        if self.isInterruptionRequested():
            raise InterruptedError(
                "Publication annulée. Le brouillon reste disponible."
            )
        self.progress.emit(message)

    def run(self):
        try:
            self.result = build(*self.args, progress=self.report, groups=self.groups)
        except Exception as exc:  # noqa: BLE001 — remonter l’erreur à l’utilisateur
            self.error = str(exc)[:800] or type(exc).__name__


def slider(name, maximum):
    control = QSlider(Qt.Orientation.Horizontal)
    control.setRange(0, maximum)
    control.setAccessibleName(name)
    return control


class Workshop(QDialog):
    def __init__(self, parent, plan, step):
        super().__init__(parent)
        self.setWindowTitle("Astra  ·  Atelier 3D")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1160, 735)
        self.stack = []
        self.groups = (
            parent.sessions.groups.copy()
            if parent.current and plan == parent.current.plan
            else []
        )
        self.job = self.new_result = None
        self.selection_ids = set()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.canvas = Canvas(Scene(plan))
        self.finished.connect(self.canvas.close_engine)
        self.canvas.picked.connect(self.select)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        self.body = QWidget()
        root.addWidget(self.body, 1)
        layout = QHBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        view = QVBoxLayout()
        layout.addLayout(view, 1)
        self.engine = label("3D", "tag")
        self.engine.setMinimumWidth(118)
        self.canvas.status.connect(self.engine.setText)
        view.addLayout(
            row(
                label("Atelier 3D", "heading"),
                self.engine,
                None,
                button("Recentrer", lambda: self.canvas.home()),
                button("Face", lambda: self.canvas.home(0, 0)),
                button("Dessus", lambda: self.canvas.home(0, 90)),
                button("−", lambda: self.canvas.zoom(0.8)),
                button("+", lambda: self.canvas.zoom(1.25)),
            )
        )
        view.addWidget(self.canvas, 1)
        view.addWidget(
            label(
                "Glisser pour tourner   ·   Clic droit maintenu pour déplacer   ·   Molette pour zoomer",
                wrap=True,
            )
        )
        self.title = label("", "step", True)
        view.addWidget(self.title)
        self.play = button("Lire", self.toggle)
        self.speed = QComboBox()
        self.speed.addItems(["× 0,5", "× 1", "× 2", "× 4"])
        self.speed.setCurrentIndex(1)
        self.speed.setAccessibleName("Vitesse de lecture")
        self.timeline = slider("Étape de montage", len(plan.steps))
        self.number = QSpinBox()
        self.number.setPrefix("Étape ")
        self.number.setKeyboardTracking(False)
        for ctrl in (self.number, self.timeline):
            ctrl.valueChanged.connect(self.seek)
        view.addLayout(row(self.play, self.speed, self.timeline, self.number))

        scroll = QScrollArea()
        scroll.setFixedWidth(328)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        dock = QFrame()
        dock.setObjectName("panel")
        scroll.setWidget(dock)
        layout.addWidget(scroll)
        panel = QVBoxLayout(dock)
        panel.setContentsMargins(14, 12, 14, 12)
        panel.setSpacing(8)
        self.count = label("", "tag")
        panel.addLayout(row(label("Affichage", "heading"), None, self.count))
        self.xray = QCheckBox("Transparence")
        self.pink = QCheckBox("Ajouts roses")
        panel.addLayout(row(self.xray, self.pink))
        self.spread = slider("Vue éclatée", 150)
        self.cut = slider("Coupe par niveau", 0)
        panel.addLayout(
            row(
                label("Éclaté"),
                self.spread,
                button("Réunir", lambda: self.spread.setValue(0)),
            )
        )
        panel.addLayout(
            row(
                label("Coupe"), self.cut, button("Entier", lambda: self.cut.setValue(0))
            )
        )
        self.diagnose = QCheckBox("Afficher les défauts de l’étape")
        self.diagnose.setChecked(True)
        panel.addWidget(self.diagnose)
        self.overlap = button("", lambda: self.reveal(self.danger))
        self.loose = button("", lambda: self.reveal(self.checks.loose))
        self.overlap.setToolTip("Rouge · collisions ou tenons bloqués")
        self.loose.setToolTip("Orange · pièces hors du groupe principal")
        self.overlap.setStyleSheet(
            "QPushButton:enabled{color:#9e1725;background:#ffe5e9}"
        )
        self.loose.setStyleSheet(
            "QPushButton:enabled{color:#903400;background:#ffe8ca}"
        )
        panel.addLayout(row(self.overlap, self.loose))
        self.detail = label("", wrap=True)
        panel.addWidget(self.detail)
        self.pick = QSpinBox()
        self.pick.setPrefix("N° ")
        self.pick.setSpecialValueText("Pièce…")
        self.pick.setKeyboardTracking(False)
        self.pick.valueChanged.connect(lambda i: self.reveal({i} if i else set()))
        self.clear = button("Effacer", lambda: self.select(set()))
        panel.addLayout(row(label("Sélection", "heading"), None, self.pick, self.clear))
        self.info = label("", wrap=True)
        self.info.setMinimumHeight(66)
        self.info.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        panel.addWidget(self.info)
        self.solo = QCheckBox("Isoler")
        self.ask = button("Modifier avec l’IA", self.prepare)
        panel.addLayout(row(self.solo, self.ask))
        self.subsets = QComboBox()
        self.subsets.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.subsets.setMinimumContentsLength(12)
        self.subsets.setAccessibleName("Sous-ensembles")
        self.subsets.activated.connect(self.subset)
        self.group_btn = button("+ Groupe", self.group)
        panel.addLayout(row(self.subsets, self.group_btn))
        for ctrl in [self.solo, self.pink, self.xray, self.diagnose]:
            ctrl.toggled.connect(self.display)
        for ctrl in [self.cut, self.spread]:
            ctrl.valueChanged.connect(self.display)
        panel.addWidget(label("Brouillon", "heading"))
        self.editors = QWidget()
        actions = QVBoxLayout(self.editors)
        actions.setContentsMargins(0, 0, 0, 0)
        self.unit = QSpinBox()
        self.unit.setRange(1, 1000)
        self.unit.setValue(20)
        self.unit.setSuffix(" LDU")
        self.unit.setAccessibleName("Pas de déplacement")
        actions.addLayout(
            row(
                label("Pas"),
                self.unit,
                button("Plaque", lambda: self.unit.setValue(8)),
                button("Tenon", lambda: self.unit.setValue(20)),
            )
        )

        def move(axis, sign):
            return lambda: self.edit(
                delta=tuple(
                    sign * self.unit.value() if i == axis else 0 for i in range(3)
                )
            )

        actions.addLayout(
            row(
                *(
                    button(axis + symbol, move(i, sign))
                    for i, axis in enumerate("XYZ")
                    for sign, symbol in [(-1, "−"), (1, "+")]
                )
            )
        )
        actions.addLayout(
            row(
                button("↶ 90°", lambda: self.edit(turn=-90)),
                button("↷ 90°", lambda: self.edit(turn=90)),
                button("Retirer", lambda: self.edit(delete=True)),
            )
        )
        panel.addWidget(self.editors)
        self.undo = button("Annuler le geste", self.revert)
        self.reset = button("Tout rétablir", lambda: self.revert(True))
        panel.addLayout(row(self.undo, self.reset))
        panel.addStretch()
        self.message = label("", wrap=True)
        self.message.setMinimumWidth(400)
        self.close_btn = button("Fermer", self.reject)
        self.save = button("Valider et exporter", self.publish, True)
        root.addLayout(row(self.message, None, self.close_btn, self.save))
        for b in self.findChildren(QPushButton):
            b.setAutoDefault(False)
        self.load(self.canvas.scene, step, set())

    def subset(self, index):
        if index:
            ids = self.groups[index - 1].ids
            self.seek(max(self.canvas.step, int(self.canvas.scene.steps[max(ids) - 1])))
            self.reveal(set(ids))
            self.subsets.setCurrentIndex(0)

    def group(self):
        self.pause()
        name, ok = QInputDialog.getText(
            self, "Nouveau sous-ensemble", "Nom du groupe de pièces"
        )
        if ok and name.strip():
            c = self.canvas
            self.stack.append((c.scene.plan, c.step, c.selected, self.groups))
            self.groups = [
                *self.groups,
                Group(name=name.strip()[:100], ids=sorted(c.selected)),
            ]
            self.load(c.scene, c.step, c.selected)

    def load(self, scene, step, selected):
        self.subsets.clear()
        self.subsets.addItem(f"Sous-ensembles ({len(self.groups)})")
        for group in self.groups:
            self.subsets.addItem(group.name)
            self.subsets.setItemData(
                self.subsets.count() - 1, group.name, Qt.ItemDataRole.ToolTipRole
            )
        self.canvas.ids = None
        self.canvas.scene = scene
        self.levels = sorted(set(scene.centers[:, 1]))
        self.cut.setValue(0)
        self.cut.setMaximum(len(self.levels) - 1)
        self.set_step(min(step, len(scene.plan.steps)))
        self.select(selected)
        self.undo.setEnabled(bool(self.stack))
        self.reset.setEnabled(bool(self.stack))
        self.message.setText(
            "Modifications locales. L’export crée un nouveau dossier après contrôle de toutes les étapes."
            if self.stack
            else "La vue 3D ne modifie ni le stock ni les fichiers."
        )

    def display(self):
        c = self.canvas
        c.transparent = self.xray.isChecked()
        c.highlight = self.pink.isChecked()
        c.isolate = self.solo.isChecked()
        c.diagnose = self.diagnose.isChecked()
        c.explode = self.spread.value() / 100
        c.cut = self.levels[self.cut.value()] if self.cut.value() else None
        c.redraw()

    def set_step(self, step):
        c = self.canvas
        if c.step != step:
            c.ids = None
        c.step = step
        steps = c.scene.plan.steps
        for ctrl in (self.number, self.timeline):
            with QSignalBlocker(ctrl):
                ctrl.setRange(1, len(steps))
                ctrl.setValue(step)
        self.number.setSuffix(f" / {len(steps)}")
        n = int((c.scene.steps <= step).sum())
        self.count.setText(f"{n} / {len(c.scene.rows)} pièces")
        self.title.setText(steps[step - 1].label)
        self.checks = c.scene.check(step)
        self.danger = self.checks.collisions | self.checks.blocked
        self.overlap.setText(f"Conflits · {len(self.danger)}")
        self.loose.setText(f"Isolées · {len(self.checks.loose)}")
        self.overlap.setEnabled(bool(self.danger))
        self.loose.setEnabled(bool(self.checks.loose))
        self.detail.setText(
            f"Tenons bloqués sur {len(self.checks.blocked)} pièce(s) · Liaisons supposées {self.checks.assumed}"
            if self.checks.blocked or self.checks.assumed
            else "Aucun tenon bloqué ni liaison supposée."
        )
        with QSignalBlocker(self.pick):
            self.pick.setMaximum(n)
        self.select({i for i in c.selected if i <= n})

    def reveal(self, ids):
        self.pause()
        self.cut.setValue(0)
        self.select(ids)

    def select(self, ids):
        c = self.canvas
        c.selected = set(ids)
        with QSignalBlocker(self.pick):
            self.pick.setValue(min(ids) if len(ids) == 1 else 0)
        if not ids:
            self.solo.setChecked(False)
            text = "Cliquez sur une pièce. Ctrl ajoute ou retire une pièce. Maj + glisser sélectionne une zone visible."
        elif len(ids) == 1:
            i = min(ids)
            p, color, x, y, z, r = c.scene.rows[i - 1]
            text = f"{p} · {c.scene.names.get(p, 'Pièce')}\n{c.scene.shades[color]} ({color}) · Étape {c.scene.steps[i - 1]}\nX {x}   Y {y}   Z {z}   ·   {r % 360}°"
        else:
            text = (
                f"{len(ids)} pièces sélectionnées en cyan\nN° "
                + ", ".join(map(str, sorted(ids)[:10]))
                + ("…" if len(ids) > 10 else "")
            )
        if ids & self.danger:
            text += f"\nEn conflit dans la sélection · {len(ids & self.danger)}"
        if ids & self.checks.loose:
            text += f"\nHors du groupe principal · {len(ids & self.checks.loose)}"
        self.info.setText(text)
        for w in (self.editors, self.solo, self.ask, self.clear, self.group_btn):
            w.setEnabled(bool(ids))
        self.display()

    def pause(self):
        self.timer.stop()
        self.play.setText("Lire")
        self.canvas.drop = 0
        self.canvas.redraw()

    def seek(self, step):
        self.pause()
        self.set_step(step)

    def toggle(self):
        if self.timer.isActive():
            return self.pause()
        self.select(set())
        self.cut.setValue(0)
        self.play.setText("Pause")
        self.start_step(
            1 if self.canvas.step == self.number.maximum() else self.canvas.step + 1
        )
        self.timer.start(33)

    def start_step(self, step):
        self.start = time.monotonic()
        self.canvas.drop = 1
        self.set_step(step)

    def tick(self):
        t = (time.monotonic() - self.start) * (0.5, 1, 2, 4)[self.speed.currentIndex()]
        if t >= 1:
            if self.canvas.step == self.number.maximum():
                self.pause()
            else:
                self.start_step(self.canvas.step + 1)
        else:
            self.canvas.drop = max(0, 1 - t * 1.6) ** 2
            self.canvas.redraw()

    def edit(self, **change):
        self.pause()
        c = self.canvas
        try:
            updated = Scene(revise(c.scene.plan, c.selected, **change))
        except Exception as exc:  # noqa: BLE001 — la scène d'origine reste en place
            QMessageBox.warning(self, "Geste impossible", str(exc)[:400])
            return
        self.stack.append((c.scene.plan, c.step, c.selected, self.groups))
        step = c.step
        if change.get("delete"):
            kept = [i for i in range(1, len(c.scene.rows) + 1) if i not in c.selected]
            remap = {old: new for new, old in enumerate(kept, 1)}
            self.groups = [
                Group(name=g.name, ids=ids)
                for g in self.groups
                if (ids := [remap[i] for i in g.ids if i in remap])
            ]
            step = max(1, len(updated.plan.steps) - (len(c.scene.plan.steps) - step))
        self.load(updated, step, set() if change.get("delete") else c.selected)

    def revert(self, all_changes=False):
        self.pause()
        plan, step, ids, groups = self.stack[0 if all_changes else -1]
        scene = Scene(plan)
        if all_changes:
            self.stack.clear()
        else:
            self.stack.pop()
        self.groups = groups
        self.load(scene, step, ids)

    def prepare(self):
        self.pause()
        self.selection_ids = self.canvas.selected.copy()
        self.accept()

    def publish(self):
        self.pause()
        self.body.setEnabled(False)
        self.save.setEnabled(False)
        self.close_btn.setText("Interrompre")
        self.job = Publication(
            self.canvas.scene.plan,
            self.parent().stock,
            self.parent().output,
            self.groups,
        )
        self.job.progress.connect(self.message.setText)
        self.job.finished.connect(self.published)
        self.job.start()

    def published(self):
        job = self.job
        self.job = None
        job.deleteLater()
        if job.error:
            self.body.setEnabled(True)
            self.save.setEnabled(True)
            self.close_btn.setText("Fermer")
            self.message.setText("Aucune version créée. Le brouillon est conservé.")
            QMessageBox.warning(self, "Export interrompu", job.error)
        else:
            self.new_result = job.result
            self.accept()

    def reject(self):
        if self.job:
            self.job.requestInterruption()
            self.message.setText("Arrêt demandé au prochain point de contrôle.")
            return
        self.pause()
        if (
            self.stack
            and QMessageBox.question(
                self,
                "Brouillon",
                "Fermer et abandonner les modifications ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        super().reject()
