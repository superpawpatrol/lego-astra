"""Centre de projets. Isoler la lecture et les contrôles du remplacement de l'atelier."""

import re
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from PySide6.QtCore import QObject, QSignalBlocker, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QPlainTextEdit,
    QProgressBar,
    QVBoxLayout,
)

from .export import build
from .gui import button, label, row
from .model_import import read_model
from .plan import Plan
from .projects import Project, State, compare, read_project, save_project
from .tower import lighthouse


class Operation(QThread):
    progress = Signal(str)

    def __init__(self, task):
        super().__init__()
        self.task = task
        self.error = self.result = None

    def report(self, message):
        if self.isInterruptionRequested():
            raise InterruptedError("Opération annulée. L’atelier reste inchangé.")
        self.progress.emit(message)

    def run(self):
        try:
            self.result = self.task(self.report)
        except Exception as exc:  # noqa: BLE001 — retour contrôlé au fil de l'interface
            self.error = str(exc)[:900] or type(exc).__name__


class Progress(QDialog):
    """L'annulation attend le prochain point sûr en laissant Qt réactif."""

    def __init__(self, parent, job):
        super().__init__(parent)
        self.job = job
        self.setWindowTitle("Astra · Projets")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)
        self.message = label("Préparation…", wrap=True)
        layout.addWidget(self.message)
        bar = QProgressBar()
        bar.setRange(0, 0)
        layout.addWidget(bar)
        self.cancel = button("Annuler", self.reject)
        layout.addWidget(self.cancel)
        job.progress.connect(self.message.setText)
        job.finished.connect(self.accept)

    def reject(self):
        self.job.requestInterruption()
        self.message.setText("Arrêt demandé au prochain point de contrôle.")
        self.cancel.setEnabled(False)


class Sessions(QObject):
    """Chaque session a son propre fichier de secours. Ne jamais écraser le fichier ouvert."""

    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.directory = w.output / "reprises"
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.flush)
        self.loading = False
        self.start()
        w.prompt.textChanged.connect(self.dirty)
        w.highlight.toggled.connect(self.dirty)

    def start(self):
        self.timer.stop()
        self.path = self.directory / (
            datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid4().hex[:8] + ".astra"
        )
        self.name = "Mon projet"
        self.versions = []
        self.program = None
        self.groups = []
        self.messages = []
        self.pending = False
        self.title()

    def title(self):
        w = self.w
        text = self.name + (f"   ·   V{len(self.versions)}" if self.versions else "")
        w.project_name.setText(
            w.project_name.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideRight, 195
            )
        )
        w.project_name.setToolTip(text)

    def snapshot(self):
        w = self.w
        plan = w.current.plan if w.current else None
        example = (
            ""
            if not w.demo or plan
            else ("phare" if len(w.demo.steps) == 200 else "maison")
        )
        return State(
            inventory=[(p, c, n) for (p, c), n in sorted(w.stock.items())],
            plan=plan,
            step=w.index + 1 if plan else 1,
            highlight=w.highlight.isChecked(),
            assistant=w.mode.currentIndex() == 1,
            collection=w.from_collection,
            example=example,
            prompt=w.prompt.toPlainText(),
            chat=self.messages.copy(),
            recent=[
                (a["content"], Plan.model_validate_json(b["content"]))
                for a, b in zip(w.history[::2], w.history[1::2], strict=True)
            ],
            groups=self.groups.copy(),
            program=self.program,
            draft=w.selection[0] if w.selection else None,
            target=sorted(w.selection[1]) if w.selection else [],
        )

    def book(self):
        return Project(name=self.name, versions=self.versions, current=self.snapshot())

    def dirty(self):
        if not self.loading:
            self.pending = True
            self.timer.start(1400)

    def flush(self):
        if not self.pending or self.loading:
            return True
        if self.w.worker:
            self.timer.start(1500)
            return True
        try:
            self.directory.mkdir(exist_ok=True, parents=True)
            save_project(self.path, self.book(), compact=True)
        except Exception as exc:  # noqa: BLE001 — ne pas perdre l'état en mémoire
            self.w.status.setText(f"Reprise automatique impossible · {str(exc)[:125]}")
            return False
        self.timer.stop()
        self.pending = False
        return True

    def checkpoint(self, name):
        book = self.book().append(name, self.snapshot())
        self.versions = book.versions
        self.title()
        self.dirty()
        self.flush()

    def apply(self, book, result, *, new_session):
        """Appelé uniquement après validation complète de la nouvelle maquette."""
        w = self.w
        self.loading = True
        try:
            if new_session:
                self.start()
            self.name = book.name
            self.versions = book.versions
            state = book.current
            self.program = state.program
            self.groups = state.groups.copy()
            with QSignalBlocker(w.mode), QSignalBlocker(w.highlight):
                w.mode.setCurrentIndex(int(state.assistant))
                w.highlight.setChecked(state.highlight)
            w.reset_set(state.stock(), state.example == "maison")
            if state.example == "phare":
                w.demo = lighthouse()
                w.open3d.setEnabled(True)
                w.preview.setText("Phare · 1 200 pièces · 200 étapes")
            w.from_collection = state.collection
            if result:
                w.show_result(result)
                w.show_step(state.step - 1)
                w.history = [
                    {
                        "role": "user",
                        "content": "Reprends cette maquette de référence.",
                    },
                    {"role": "assistant", "content": result.plan.model_dump_json()},
                ]
            if state.recent:
                w.history = []
                for request, answer in state.recent:
                    w.history.extend(
                        [
                            {"role": "user", "content": request},
                            {"role": "assistant", "content": answer.model_dump_json()},
                        ]
                    )
            if state.draft:
                w.selection = (state.draft, frozenset(state.target))
                w.unlock.setText(
                    f"{len(state.target)} pièce(s) ciblée(s)  ·  Annuler la sélection"
                )
                w.unlock.show()
                w.open3d.setEnabled(True)
            w.prompt.setPlainText(state.prompt)
            w.chat.clear()
            self.messages = []
            for speaker, message in state.chat:
                w.say(speaker, message)
            self.title()
            w.status.setText(
                f"{self.name} · Projet chargé · {len(self.versions)} version(s)"
            )
        finally:
            self.loading = False
        self.dirty()
        self.flush()


class ProjectsDialog(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.session = w.sessions
        self.setWindowTitle("Astra · Mes projets")
        self.resize(990, 650)
        self.setMinimumSize(820, 520)
        root = QVBoxLayout(self)
        root.setContentsMargins(21, 19, 21, 19)
        root.setSpacing(12)
        self.name = QLineEdit(self.session.name)
        self.name.setAccessibleName("Nom du projet")
        self.name.setMaxLength(100)
        self.name.editingFinished.connect(self.rename)
        root.addLayout(
            row(
                label("Mes projets", "heading"),
                self.name,
                button("Ouvrir…", self.open_file),
                button("Enregistrer sous…", self.save, True),
            )
        )
        self.recent = QComboBox()
        self.recent.setAccessibleName("Sauvegardes automatiques")
        self.recent.setMinimumContentsLength(22)
        self.recent.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        recover = button("Reprendre", self.recover)
        directory = self.session.directory
        try:
            files = sorted(
                directory.glob("*.astra"), key=lambda p: p.stat().st_mtime, reverse=True
            )
            for path in files:
                if path == self.session.path:
                    continue
                stamp = datetime.fromtimestamp(path.stat().st_mtime).strftime(
                    "%d/%m/%Y · %H:%M"
                )
                try:
                    with ZipFile(path) as archive:
                        title = archive.comment[:400].decode("utf-8")
                except (OSError, BadZipFile, ValueError):
                    title = "Fichier à vérifier"
                self.recent.addItem(
                    f"{stamp}   /   {title or path.stem} · {path.stem[-4:]}", path
                )
        except OSError:
            self.recent.setToolTip("Dossier des reprises indisponible.")
        if not self.recent.count():
            self.recent.setPlaceholderText("Aucune reprise disponible")
        recover.setEnabled(bool(self.recent.count()))
        root.addLayout(
            row(label("Sauvegardes automatiques", "step"), self.recent, recover)
        )
        root.addWidget(
            label(
                "Chaque construction validée crée une version. Restaurer ou créer une variante ajoute une copie à l’historique.",
                wrap=True,
            )
        )
        area = QHBoxLayout()
        root.addLayout(area, 1)
        left = QVBoxLayout()
        right = QVBoxLayout()
        area.addLayout(left, 4)
        area.addLayout(right, 6)
        self.list = QListWidget()
        self.list.setAccessibleName("Historique")
        left.addLayout(
            row(label("Historique", "step"), None, button("+ Version", self.snapshot))
        )
        left.addWidget(self.list)
        self.restore = button("Restaurer", lambda: self.branch(False))
        self.variant = button("Créer une variante", lambda: self.branch(True))
        left.addLayout(row(self.restore, self.variant))
        self.baseline = QComboBox()
        self.baseline.setAccessibleName("Version de référence")
        self.baseline.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.baseline.setMinimumContentsLength(15)
        right.addLayout(row(label("Comparer depuis", "step"), self.baseline))
        self.diff = QPlainTextEdit()
        self.diff.setReadOnly(True)
        self.diff.setAccessibleName("Différences entre versions")
        right.addWidget(self.diff)
        self.list.currentRowChanged.connect(self.details)
        self.baseline.currentIndexChanged.connect(self.details)
        self.use_stock = QCheckBox("Limiter au stock actuel")
        self.use_stock.setChecked(bool(w.stock))
        self.use_stock.setEnabled(bool(w.stock))
        root.addLayout(
            row(
                button("Importer Studio / LDraw…", self.import_file),
                self.use_stock,
                None,
                button("Fermer", self.reject),
            )
        )
        root.addWidget(
            label(
                "Avec le stock actuel, l’import complète l’historique du montage. Décochez pour créer un nouveau set. Le projet inclut la conversation et exclut les profils IA.",
                wrap=True,
            )
        )
        self.refresh()

    def rename(self):
        text = " ".join(self.name.text().split())
        if text and text != self.session.name:
            self.session.name = text
            self.session.title()
            self.session.dirty()
        self.name.setText(self.session.name)

    def refresh(self):
        versions = self.session.versions
        with QSignalBlocker(self.list), QSignalBlocker(self.baseline):
            self.list.clear()
            self.baseline.clear()
            for i, v in enumerate(versions, 1):
                title = f"V{i} · {v.name}"
                source = f"depuis V{v.parent}" if v.parent else "origine"
                self.list.addItem(
                    f"{title}\n{v.date[:16].replace('T', ' ')} UTC · {source}"
                )
                self.baseline.addItem(title)
            self.list.setCurrentRow(len(versions) - 1)
            self.baseline.setCurrentIndex(max(0, len(versions) - 2))
        for b in (self.variant, self.restore, self.baseline):
            b.setEnabled(bool(versions))
        self.details()

    def details(self):
        i, j = self.list.currentRow(), self.baseline.currentIndex()
        versions = self.session.versions
        if min(i, j) < 0:
            self.diff.setPlainText(
                "Créez une version du stock en cours ou validez une construction pour commencer l’historique."
            )
            return
        state = versions[i].state
        info = f"V{j + 1} → V{i + 1}   ·   {len(state.groups)} sous-ensemble(s) dans V{i + 1}\n\n"
        self.diff.setPlainText(info + compare(versions[j].state, state))

    def snapshot(self):
        name, ok = QInputDialog.getText(self, "Version", "Nom de cette version")
        if ok and name.strip():
            try:
                self.session.checkpoint(name[:100])
                self.refresh()
            except ValueError as exc:
                self.w.warn(exc)

    def run(self, task):
        job = Operation(task)
        dialog = Progress(self, job)
        job.start()
        dialog.exec()
        job.wait()
        dialog.deleteLater()
        job.deleteLater()
        if job.error:
            self.w.warn(job.error)
            return None
        return job.result

    def save(self):
        self.rename()
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Enregistrer le projet",
            re.sub(r"[^\w -]", "_", self.session.name) + ".astra",
            "Projet Astra (*.astra)",
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".astra":
            return self.w.warn("Choisissez un nom terminé par .astra.")
        if path.resolve().parent == self.session.directory.resolve():
            return self.w.warn(
                "Choisissez un dossier en dehors des reprises automatiques."
            )
        try:
            book = self.session.book()
        except ValueError as exc:
            return self.w.warn(exc)
        folder = self.w.current.folder if self.w.current else None

        def write(progress):
            if book.current.plan:
                expected = [step.parts for step in book.current.plan.steps]
                for ext in ("io", "ldr"):
                    progress("Vérification du modèle " + ext.upper())
                    plan, _ = read_model(folder / ("modele." + ext))
                    if len(plan.steps) != len(expected) or any(
                        len(a.parts) != len(b)
                        or any(
                            x[:5] != y[:5] or (x[5] - y[5]) % 360
                            for x, y in zip(a.parts, b, strict=True)
                        )
                        for a, b in zip(plan.steps, expected, strict=True)
                    ):
                        raise ValueError(
                            "Maquette modifiée hors d’Astra. Importez-la comme nouvelle version avant d’enregistrer."
                        )
            save_project(path, book, folder, progress=progress)
            return True

        if self.run(write):
            self.w.status.setText(f"Projet enregistré · {path.name}")
            self.accept()

    def open_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "Ouvrir un projet", "", "Projet Astra (*.astra)"
        )
        if filename:
            self.load(Path(filename))

    def recover(self):
        self.load(self.recent.currentData())

    def branch(self, variant):
        number = self.list.currentRow() + 1
        name = f"Restauration de V{number}"
        if variant:
            name, ok = QInputDialog.getText(self, "Variante", "Nom de la variante")
            if not ok or not name.strip():
                return
        try:
            current = self.session.book()
            if current.versions[-1].state != current.current:
                current = current.append("Avant restauration", current.current)
            book = current.branch(number, name[:100])
        except ValueError as exc:
            return self.w.warn(exc)
        self.load(book)

    def load(self, source):
        output = self.w.output
        from_disk = isinstance(source, Path)

        def read(progress):
            progress("Lecture et contrôle du projet")
            book = read_project(source) if from_disk else source
            state = book.current
            result = (
                build(state.plan, state.stock(), output, progress, groups=state.groups)
                if state.plan
                else None
            )
            return book, result

        self.replace(read, from_disk)

    def import_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "Importer une maquette", "", "Studio et LDraw (*.io *.ldr *.mpd)"
        )
        if filename:
            self.import_model(Path(filename))

    def import_model(self, path):
        output = self.w.output
        stock = self.w.stock.copy() if self.use_stock.isChecked() else None
        collection = self.w.from_collection and stock is not None
        try:
            previous = (
                self.session.book() if self.w.current and stock is not None else None
            )
        except ValueError as exc:
            return self.w.warn(exc)

        def read(progress):
            progress("Lecture du modèle et de ses sous-ensembles")
            plan, groups = read_model(path)
            items = plan.usage() if stock is None else stock
            state = State(
                plan=plan,
                step=len(plan.steps),
                groups=groups,
                recent=[("Reprends cette maquette de référence.", plan)],
                collection=collection,
                inventory=[(p, c, q) for (p, c), q in sorted(items.items())],
                chat=[
                    *(previous.current.chat if previous else []),
                    ("Astra", plan.message),
                ],
            )
            book = previous or Project(name=path.stem[:100], current=state)
            if previous and (
                not book.versions or book.current != book.versions[-1].state
            ):
                book = book.append("Avant import", book.current)
            book = book.append(f"Import · {path.stem[:80]}", state)
            return book, build(plan, items, output, progress, groups=groups)

        self.replace(read, previous is None)

    def replace(self, read, new_session):
        if not self.session.flush():
            return self.w.warn(
                "Reprise impossible. Enregistrez le projet avant de changer de maquette."
            )
        answer = self.run(read)
        if answer:
            self.session.apply(*answer, new_session=new_session)
            self.accept()
