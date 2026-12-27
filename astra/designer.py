"""Revue du programme, autorisation explicite et suivi par sous-ensemble."""

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .architect import adjusted, prepare, suggest
from .canvas import Canvas
from .gui import button, label, row
from .optimise import Policy, economise, fit
from .parameters import Editor
from .progressive import Construction
from .quality import assess
from .quality_ui import Dashboard
from .reinforce import correct, reinforce
from .scene import Scene
from .studio import catalogue
from .usage import session, summary


class Task(QThread):
    progress = Signal(str)
    checked = Signal(int)

    def __init__(self, kind, action):
        super().__init__()
        self.kind = kind
        self.action = action
        self.entries = []
        self.result = self.error = None

    def report(self, message):
        if self.isInterruptionRequested():
            raise InterruptedError(
                "Opération interrompue. Vous pouvez reprendre au dernier sous-ensemble validé."
            )
        self.progress.emit(message)

    def run(self):
        try:
            with session(self.entries):
                self.result = self.action(self)
        except Exception as exc:  # noqa: BLE001 — transfert de l'erreur vers le fil Qt
            self.error = str(exc)[:800] or type(exc).__name__


class Designer(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.w = parent
        self.setWindowTitle("Astra 3.0 · Architecte")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1140, 745)
        self.local = parent.mode.currentIndex() == 0
        self.flow = Construction(parent.stock, parent.output)
        self.rows = []
        self.excluded = []
        self.canvas = self.job = self.result = None
        self.previous = None
        self.vision_dialog = None
        self.problem = ""
        self.request = ""
        self.saved = parent.sessions.program
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)
        self.stats = label(f"{self.flow.stock.total()} pièces en stock", "tag")
        root.addLayout(
            row(
                label("Architecte", "heading"),
                self.stats,
                None,
                label(
                    "Exemple local · sans API"
                    if self.local
                    else "Assistant IA · profil actif",
                    "tag",
                ),
            )
        )
        self.body = QWidget()
        root.addWidget(self.body, 1)
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.prompt = QLineEdit()
        self.prompt.setAccessibleName("Demande de conception")
        self.prompt.setMaxLength(4000)
        self.prompt.setText(parent.prompt.toPlainText())
        self.prompt.setPlaceholderText("Décrivez le modèle à concevoir…")
        self.plan_btn = button(
            "Préparer l’exemple" if self.local else "Proposer avec l’IA",
            self.generate,
            True,
        )
        self.vision_btn = button("Photo ou dessin", self.open_vision)
        self.vision_btn.setToolTip(
            "Comparer une référence avec un modèle 3D ou créer une mosaïque locale."
        )
        self.edit_btn = button("Paramètres", self.edit)
        self.resume_btn = button("Reprendre le plan", self.resume)
        self.resume_btn.setVisible(bool(self.saved))
        layout.addLayout(
            row(
                self.prompt,
                button("Idées", self.open_ideas),
                self.vision_btn,
                self.plan_btn,
                self.resume_btn,
                self.edit_btn,
            )
        )
        self.policy = QComboBox()
        self.policy.addItems(
            [
                "Références exactes",
                "Équivalents de même couleur",
                "Autres couleurs autorisées",
            ]
        )
        self.policy.setMinimumWidth(295)
        self.policy.setAccessibleName("Politique de substitution")
        self.policy.setToolTip(
            "En cas de manque, le prochain calcul pourra proposer des équivalents du set. Les changements de couleur exigent la troisième option."
        )
        self.balance = button("Qualité et optimisation", self.dashboard)
        self.undo_btn = button("Plan précédent", self.undo)
        self.undo_btn.hide()
        layout.addLayout(
            row(
                label("Pièces manquantes"),
                self.policy,
                None,
                self.undo_btn,
                self.balance,
            )
        )
        self.message = label(
            "Le plan sera présenté avant construction. Chaque demande IA envoie votre texte, le stock utilisable et, s’il existe, le programme en cours au fournisseur."
            if not self.local
            else "Préparez une maison, un pont, une console ou un phare sans clé. Vous pourrez modifier les paramètres avant le montage.",
            wrap=True,
        )
        self.message.setMaximumHeight(65)
        layout.addWidget(self.message)
        center = QHBoxLayout()
        layout.addLayout(center, 1)
        left = QVBoxLayout()
        center.addLayout(left, 4)
        left.addWidget(label("Sous-ensembles", "step"))
        self.list = QListWidget()
        self.list.setAccessibleName("Sous-ensembles dans l’ordre du montage")
        self.list.currentRowChanged.connect(self.inspect)
        left.addWidget(self.list, 1)
        self.items = QPlainTextEdit()
        self.items.setReadOnly(True)
        self.items.setAccessibleName("Détail des pièces du sous-ensemble")
        self.items.setMaximumHeight(108)
        left.addWidget(self.items)
        self.adjust_btn = button("Ajuster localement", self.adjust)
        self.repair_btn = button("Réviser avec l’IA", self.repair)
        self.repair_btn.setVisible(not self.local)
        left.addLayout(row(self.adjust_btn, self.repair_btn))
        right = QVBoxLayout()
        center.addLayout(right, 7)
        self.size_text = label("Aperçu de la proposition", "step")
        self.whole = QCheckBox("Vue complète")
        self.whole.setChecked(True)
        self.whole.toggled.connect(self.inspect)
        self.highlight = QCheckBox("Surbrillance")
        self.highlight.setChecked(True)
        self.highlight.toggled.connect(self.inspect)
        right.addLayout(row(self.size_text, None, self.highlight, self.whole))
        self.view = QStackedWidget()
        self.empty = label(
            "Préparez un plan pour examiner les dimensions, les quantités et les étapes avant de lancer les contrôles Studio.",
            "preview",
            True,
        )
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMargin(36)
        self.view.addWidget(self.empty)
        right.addWidget(self.view, 1)
        self.hint = label(
            "Glisser pour tourner · molette pour zoomer · cyan pour le module sélectionné",
            wrap=True,
        )
        right.addLayout(row(self.hint, None, button("Recentrer", self.home)))
        self.mode = QCheckBox("Pause après chaque sous-ensemble")
        self.build_btn = button("Valider et construire", self.build, True)
        layout.addLayout(row(self.mode, None, self.build_btn))
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        root.addWidget(self.progress)
        self.status = label(
            "Aucun fichier créé. La maquette actuelle est conservée jusqu’à la fin des contrôles.",
            wrap=True,
        )
        self.status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.close_btn = button("Fermer", self.reject)
        self.close_btn.setFixedWidth(144)
        root.addLayout(row(self.status, self.close_btn))
        for btn in self.findChildren(QPushButton):
            btn.setAutoDefault(False)
        self.actions()
        self.finished.connect(self.dispose)

    def open_ideas(self):
        from .creative_ui import Ideas

        dlg = Ideas(self)
        try:
            if dlg.exec() and dlg.choice:
                self.present(*dlg.choice)
                self.prompt.setText(self.request)
                self.actions()
                return True
            return False
        finally:
            dlg.deleteLater()

    def open_vision(self):
        from .vision_ui import VisionDialog

        if not self.vision_dialog:
            self.vision_dialog = VisionDialog(self)
        dlg = self.vision_dialog
        current = self.flow.proposal
        if current and (not dlg.candidate or dlg.candidate[0] is not current):
            dlg.display(
                (
                    current,
                    self.rows,
                    self.excluded,
                    self.request,
                    self.canvas.scene,
                    current.program.message,
                )
            )
        dlg.result_preview = None
        if dlg.exec() and dlg.result_preview:
            self.present(*dlg.result_preview)
            self.prompt.setText(self.request)
            self.actions()

    def dispose(self):
        if self.vision_dialog:
            if self.vision_dialog.canvas:
                self.vision_dialog.canvas.close_engine()
            self.vision_dialog.clear_image()
            self.vision_dialog.deleteLater()
            self.vision_dialog = None
        if self.canvas:
            self.canvas.close_engine()
        self.flow.close()

    def home(self):
        if self.canvas:
            self.canvas.home()

    def actions(self):
        enabled = bool(self.flow.proposal and self.flow.proposal.ends)
        self.build_btn.setEnabled(enabled)
        self.balance.setEnabled(enabled)
        self.repair_btn.setEnabled(enabled)
        if not enabled:
            self.adjust_btn.setEnabled(False)
        self.highlight.setEnabled(enabled)
        self.whole.setEnabled(enabled)
        self.build_btn.setText(
            "Valider et poursuivre" if self.flow.done else "Valider et construire"
        )

    def start(self, kind, action):
        if self.job:
            return
        self.body.setEnabled(False)
        self.close_btn.setText("Interrompre")
        self.status.setText("Préparation…")
        self.progress.setRange(0, 0)
        self.job = Task(kind, action)
        self.job.progress.connect(self.status.setText)
        self.job.checked.connect(self.checked)
        self.job.finished.connect(self.complete)
        self.job.start()

    def checked(self, n):
        self.progress.setRange(0, len(self.flow.proposal.ends))
        self.progress.setValue(n)
        self.list.item(n - 1).setText(
            "✓  " + self.list.item(n - 1).text().removeprefix("✓  ")
        )
        self.list.setCurrentRow(n - 1)
        self.inspect()

    def generate(self):
        request = self.prompt.text().strip()
        policy = Policy(self.policy.currentIndex())
        current = self.flow.proposal.program if self.flow.proposal else self.saved

        def calculate(job):
            plan, rows, excluded = prepare(
                request,
                self.flow.stock,
                self.local,
                job.report,
                current=current,
                policy=policy,
            )
            return self.preview(job, plan, rows, excluded, request)

        self.start("review", calculate)

    def preview(self, job, plan, rows, excluded, request, note="", baseline=None):
        job.report("Calcul de l’aperçu 3D local")
        scene = Scene(plan.plan) if plan.ends else None
        if scene:
            job.report("Analyse des appuis et de l’accès à chaque étape")
            assess(plan, scene, baseline)
        job.report("Préparation de la revue")
        return plan, rows, excluded, request, scene, note

    def dashboard(self):
        dlg = Dashboard(self)
        if dlg.exec():
            if dlg.action == "locate":
                frame = dlg.frames[dlg.steps.currentRow()]
                self.locate(frame)
            else:
                self.improve(dlg.action)
        dlg.deleteLater()

    def locate(self, frame):
        p = self.flow.proposal
        module = next(i for i, end in enumerate(p.ends) if end >= frame.step)
        self.whole.setChecked(False)
        self.list.setCurrentRow(module)
        self.highlight.setChecked(True)
        self.canvas.step = frame.step
        self.canvas.selected = frame.problem_ids or set(p.groups[module].ids)
        self.canvas.redraw()
        self.hint.setText(
            f"Étape {frame.step} · marge {frame.margin:.2f} tenons · {len(frame.overhang)} en surplomb · {len(frame.access)} accès à vérifier"
        )

    def improve(self, action):
        source = self.flow.proposal
        colors = Policy(self.policy.currentIndex()) == Policy.COLORS

        def calculate(job):
            if action == "strengthen":
                proposal = reinforce(
                    source, self.canvas.scene, self.rows, job.report, colors
                )
            elif action == "save":
                proposal = economise(source, self.rows, job.report)
            else:
                proposal = correct(source, self.rows, job.report)
            note = proposal.changes[-1] + " · Vérifiez la variante avant de valider."
            return self.preview(
                job,
                proposal,
                self.rows,
                self.excluded,
                self.request,
                note,
                source.frames,
            )

        self.start("review", calculate)

    def undo(self):
        if self.previous and not self.job:
            proposal, rows, excluded, request, scene = self.previous
            self.present(
                proposal,
                rows,
                excluded,
                request,
                scene,
                "Proposition précédente rétablie.",
            )

    def resume(self):
        self.recalculate(self.saved, "Reprise du programme enregistré")

    def recalculate(self, program, request):
        policy = Policy(self.policy.currentIndex())

        def calculate(job):
            job.report("Recalcul sur le stock disponible")
            rows, excluded = (
                (self.rows, self.excluded) if self.rows else catalogue(self.flow.stock)
            )
            return self.preview(
                job, fit(program, rows, policy), rows, excluded, request
            )

        self.start("review", calculate)

    def edit(self):
        dlg = Editor(
            self, self.flow.proposal.program if self.flow.proposal else self.saved
        )
        if dlg.exec():
            self.recalculate(dlg.program, self.request or "Programme local")
        dlg.deleteLater()

    def adjust(self):
        index = self.list.currentRow()

        def calculate(job):
            candidate, note = adjusted(self.flow.proposal, index, self.rows, job.report)
            return self.preview(
                job, candidate, self.rows, self.excluded, self.request, note
            )

        self.start("review", calculate)

    def repair(self):
        index = self.list.currentRow()
        request = self.prompt.text().strip() or self.request
        reason = self.problem

        def calculate(job):
            candidate = suggest(
                request + "\nDiagnostic Studio · " + reason,
                self.rows,
                job.report,
                current=self.flow.proposal.program,
                repair=index,
            )
            return self.preview(
                job,
                candidate,
                self.rows,
                self.excluded,
                request,
                "Seul le module sélectionné a été révisé. Vérifiez le nouveau plan.",
            )

        self.start("review", calculate)

    def build(self):
        one = self.mode.isChecked()
        self.whole.setChecked(False)
        self.start(
            "build", lambda job: self.flow.run(one, job.report, job.checked.emit)
        )

    def complete(self):
        job = self.job
        self.job = None
        job.deleteLater()
        self.w.log_calls(job)
        if job.entries:
            self.w.say("Activité IA", summary(job.entries))
        self.body.setEnabled(True)
        self.close_btn.setText("Fermer")
        self.progress.setRange(
            0, max(1, len(self.flow.proposal.ends) if self.flow.proposal else 1)
        )
        self.progress.setValue(self.flow.done)
        if job.error:
            self.problem = (
                job.error
                if job.kind == "build" and job.error.startswith("Étape ")
                else ""
            )
            if job.kind == "build" and self.flow.done < len(self.flow.proposal.ends):
                self.list.setCurrentRow(self.flow.done)
                self.inspect()
            note = (
                "Plan précédent conservé. "
                if job.kind == "review" and self.flow.proposal
                else ""
            )
            self.status.setText(note + job.error[:350] + " · Aucun export publié.")
            self.status.setToolTip(job.error)
        elif job.kind == "review":
            self.present(*job.result)
        elif job.result:
            self.result = job.result
            self.accept()
            return
        else:
            self.status.setText(
                f"{self.flow.done} sous-ensemble(s) validé(s). Décochez la pause pour terminer en une fois."
            )
        self.actions()

    def present(self, proposal, rows, excluded, request, scene, note):
        if not proposal.ends:
            note = "Plan précédent conservé. " if self.flow.proposal else ""
            self.status.setText(note + proposal.program.message[:400])
            self.status.setToolTip(proposal.program.message)
            self.w.say("Astra", proposal.program.message)
            return
        if self.flow.proposal:
            self.previous = (
                self.flow.proposal,
                self.rows,
                self.excluded,
                self.request,
                self.canvas.scene,
            )
            self.undo_btn.show()
        self.rows, self.excluded, self.request = rows, excluded, request
        self.problem = ""
        self.flow.review(proposal)
        issues = sum(f.warning or f.illegal for f in proposal.frames)
        self.balance.setText(
            "Qualité et optimisation" + (f" · {issues} à vérifier" if issues else "")
        )
        used = proposal.plan.usage().total()
        self.stats.setText(
            f"{used} pièces · {len(proposal.plan.steps)} étapes · {self.flow.stock.total() - used} restantes"
        )
        x, y, z = proposal.size
        self.size_text.setText(
            f"{x / 20:g} × {z / 20:g} tenons · hauteur {y / 24:.2f} briques"
        )
        self.message.setText(proposal.program.message[:200])
        self.message.setToolTip(proposal.program.message)
        if not self.canvas:
            self.canvas = Canvas(scene)
            self.canvas.picked.connect(self.select_group)
            self.canvas.setToolTip(
                "Cliquez sur une pièce pour retrouver son sous-ensemble."
            )
            self.view.addWidget(self.canvas)
            self.view.setCurrentWidget(self.canvas)
        else:
            self.canvas.ids = None
            self.canvas.scene = scene
            self.canvas.home()
        self.list.clear()
        for i, (name, count, start, end) in enumerate(proposal.rows()):
            mark = "✓  " if i < self.flow.done else ""
            piece = "pièce" if count == 1 else "pièces"
            span = f"étape {end}" if start == end else f"étapes {start} à {end}"
            self.list.addItem(f"{mark}{i + 1} · {name}\n{count} {piece}   /   {span}")
        self.progress.setRange(0, len(proposal.ends))
        self.progress.setValue(self.flow.done)
        self.whole.setChecked(True)
        self.list.setCurrentRow(min(self.flow.done, len(proposal.ends) - 1))
        status = (
            note
            or "Proposition à vérifier. Les contrôles Studio s’effectueront après validation."
        )
        if proposal.changes and not note:
            status = f"{len(proposal.changes)} adaptation(s) · {proposal.changes[0]} · Consultez les modifications dans Qualité avant de valider."
        if excluded:
            status += f" {len(excluded)} référence(s) écartée(s) par Studio."
        self.status.setToolTip(", ".join(excluded))
        self.status.setText(status)

    def select_group(self, ids):
        if self.job or len(ids) != 1:
            return
        selected = next(iter(ids))
        for index, group in enumerate(self.flow.proposal.groups):
            if selected in group.ids:
                self.list.setCurrentRow(index)
                return

    def inspect(self):
        i = self.list.currentRow()
        if not self.canvas or i < 0:
            return
        p = self.flow.proposal
        end = p.ends[i]
        start = p.ends[i - 1] if i else 0
        self.canvas.step = p.ends[-1] if self.whole.isChecked() else end
        self.canvas.selected = (
            set(p.groups[i].ids) if self.highlight.isChecked() else set()
        )
        faulty = bool(self.problem and self.flow.done == i)
        for step in range(start + 1, end + 1):
            flags = self.canvas.scene.check(step)
            if flags.collisions or flags.loose or flags.blocked:
                faulty = True
                break
        self.adjust_btn.setEnabled(i > 0 and faulty)
        self.canvas.redraw()
        counts = p.plan.usage()
        local = sum(
            (step.usage() for step in p.plan.steps[start:end]), start=type(counts)()
        )
        self.items.setPlainText(
            "\n".join(
                f"{n} × {part} · couleur {color} · reste final {self.flow.stock[part, color] - counts[part, color]}"
                for (part, color), n in local.items()
            )
        )
        checks = self.canvas.scene.check(self.canvas.step)
        conflicts = len(checks.collisions | checks.blocked)
        self.hint.setText(
            f"Étape {self.canvas.step} · conflits {conflicts} · hors groupe {len(checks.loose)} · liaisons supposées {checks.assumed}"
        )

    def reject(self):
        if self.job:
            self.job.requestInterruption()
            self.status.setText("Interruption demandée au prochain point de contrôle.")
            return
        super().reject()
