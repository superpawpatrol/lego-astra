"""Fenêtre de bureau. Un seul travail actif, aucune écriture de widget hors du fil Qt."""

import csv
import os
import sqlite3
import subprocess
import tempfile
from collections import Counter
from html import escape
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import __version__, maintenance
from .assistant import design
from .collection_ui import CollectionDialog
from .export import legend
from .import_dialog import ImportDialog
from .locations import DATA as ROOT
from .locations import RESOURCES
from .plan import house
from .profiles import PROVIDERS, read_profiles
from .projects import reassign
from .providers import Config
from .settings import ConnectionTest, Journal, Settings
from .stock import add, key, read_stock, write_stock
from .studio import api
from .tower import lighthouse
from .usage import record, session, summary

EXAMPLE = RESOURCES / "examples" / "maison.csv"
PROMPT = "Construis une petite maison."
CENTER = Qt.AlignmentFlag.AlignCenter


def label(text, name="secondary", wrap=False):
    w = QLabel()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText(text)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def button(text, slot, primary=False):
    b = QPushButton(text)
    if primary:
        b.setObjectName("accent")
    b.clicked.connect(slot)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for w in items:
        if w is None:
            layout.addStretch()
        else:
            layout.addWidget(w)
    return layout


def logo():
    pix = QPixmap(44, 40)
    pix.fill(Qt.GlobalColor.transparent)
    with QPainter(pix) as p:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        for x, y, color in [
            (1, 22, "#45d0b1"),
            (22, 22, "#f7b851"),
            (11, 5, "#f56f55"),
        ]:
            p.setBrush(QColor(color))
            p.drawRoundedRect(x + 4, y - 4, 11, 7, 2, 2)
            p.drawRoundedRect(x, y, 19, 15, 3, 3)
    return pix


class Worker(QThread):
    progress = Signal(str)

    def __init__(self, *args, selection=None):
        super().__init__()
        self.args = args
        self.selection = selection
        self.entries = []
        self.result = None
        self.error = None

    def report(self, message):
        if self.isInterruptionRequested():
            raise InterruptedError(
                "Traitement annulé. Le dernier export reste disponible."
            )
        self.progress.emit(message)

    def run(self):
        try:
            with session(self.entries):
                self.result = design(
                    *self.args, progress=self.report, selection=self.selection
                )
        except Exception as exc:  # noqa: BLE001 — frontière du fil Qt
            self.error = str(exc)[:1100] or type(exc).__name__


class Window(QMainWindow):
    def __init__(self, output=ROOT / "sorties"):
        super().__init__()
        self.output = output
        self.setWindowTitle(f"Astra {__version__}  ·  Atelier de construction")
        self.setWindowIcon(QIcon(logo()))
        self.resize(1290, 790)
        self.setMinimumSize(1040, 660)
        self.setStyleSheet((RESOURCES / "astra/style.qss").read_text(encoding="utf-8"))
        self.worker = None
        self.connection = None
        self.history = []
        self.current = None
        self.index = 0
        self.stock = Counter()
        self.image = QPixmap()
        body = QWidget()
        body.setObjectName("body")
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 14)
        layout.setSpacing(0)
        head = QFrame()
        head.setObjectName("top")
        mark = QLabel()
        mark.setPixmap(logo())
        self.test_button = button("Tester la connexion IA", self.test_connection)
        self.test_button.setToolTip(
            "Envoie un court message au modèle configuré, sans votre set ni la conversation. Cet appel peut être facturé."
        )
        self.collection = button("Ma collection", self.open_collection)
        self.logs = button("Activité IA", self.open_journal)
        self.settings = button("Configuration IA", self.configure)
        self.projects_button = button("Mes projets", self.open_projects)
        self.project_name = label("", "product")
        bar = row(
            mark,
            label("ASTRA", "brand"),
            self.project_name,
            None,
            self.projects_button,
            self.collection,
            self.logs,
            self.test_button,
            self.settings,
        )
        bar.setContentsMargins(23, 13, 23, 13)
        head.setLayout(bar)
        layout.addWidget(head)
        area = QHBoxLayout()
        area.setContentsMargins(18, 18, 18, 14)
        area.setSpacing(14)
        layout.addLayout(area, 1)

        def panel(weight):
            frame = QFrame()
            frame.setObjectName("panel")
            box = QVBoxLayout(frame)
            box.setContentsMargins(17, 18, 17, 18)
            box.setSpacing(12)
            area.addWidget(frame, weight)
            return box

        chat = panel(28)
        chat.addWidget(label("Conversation", "heading"))
        self.mode = QComboBox()
        self.mode.addItems(["Exemple local  ·  sans clé", "Assistant IA"])
        self.mode.currentIndexChanged.connect(self.change_mode)
        chat.addWidget(self.mode)
        self.unlock = button("", self.clear_selection)
        chat.addWidget(self.unlock)
        self.chat = QTextBrowser()
        self.chat.setOpenLinks(False)
        chat.addWidget(self.chat, 1)
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText("Décrivez un objet ou une modification…")
        self.prompt.setFixedHeight(92)
        chat.addWidget(self.prompt)
        self.send = button("Envoyer", self.submit)
        self.architect = button("Architecte V3.0", self.open_designer, True)
        self.architect.setToolTip(
            "Proposer un plan paramétrique et valider avant le montage. Les modifications ciblées utilisent Envoyer."
        )
        chat.addLayout(row(self.send, self.architect))
        self.ideas = button(
            "Que puis-je construire ?", lambda: self.open_designer(ideas=True)
        )
        chat.addWidget(self.ideas)
        self.note = label("Aucun appel à une API.", wrap=True)
        chat.addWidget(self.note)

        view = panel(44)
        self.badge = label("Exemple", "tag")
        self.jump = QSpinBox()
        self.jump.setAccessibleName("Accéder à une étape")
        self.jump.setPrefix("Étape ")
        self.jump.setKeyboardTracking(False)
        self.jump.setToolTip("Saisissez un numéro puis appuyez sur Entrée.")
        self.jump.valueChanged.connect(lambda value: self.show_step(value - 1))
        self.open3d = button("Atelier 3D", self.open_workshop)
        view.addLayout(
            row(label("Montage", "heading"), None, self.open3d, self.badge, self.jump)
        )
        self.preview = label("", "preview", True)
        self.preview.setAlignment(CENTER)
        self.preview.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored
        )
        self.preview.setMinimumHeight(140)
        view.addWidget(self.preview, 1)
        self.preview.installEventFilter(self)
        self.prev = button("‹  Préc.", lambda: self.show_step(self.index - 1))
        self.next = button("Suiv.  ›", lambda: self.show_step(self.index + 1))
        self.highlight = QCheckBox("Ajouts en rose")
        self.highlight.toggled.connect(lambda: self.show_step(self.index))
        view.addLayout(row(self.prev, self.next, None, self.highlight))
        self.instruction = label("", "step", True)
        view.addWidget(self.instruction)
        self.parts = label("", "secondary", True)
        self.parts.setMaximumHeight(65)
        view.addWidget(self.parts)
        self.open_notice = button(
            "Notice", lambda: self.open_file(self.current.folder / "notice.html")
        )
        self.pdf = button(
            "PDF", lambda: self.open_file(self.current.folder / "notice.pdf")
        )
        self.pdf.setToolTip("Ouvrir la notice A4 prête à imprimer")
        self.open_notice.setToolTip(
            "Notice interactive avec reprise de lecture et mode enfant"
        )
        self.folder = button("Dossier", lambda: self.open_file(self.current.folder))
        self.launch = button("Ouvrir dans Studio", self.open_studio, True)
        self.launch.setMinimumWidth(
            self.launch.fontMetrics().horizontalAdvance("Ouvrir dans Studio") + 50
        )
        view.addLayout(row(self.open_notice, self.pdf, self.folder, self.launch))

        inv = panel(28)
        self.total = label("", "tag")
        inv.addLayout(row(label("Mon set", "heading"), None, self.total))
        self.counter = label("")
        inv.addWidget(self.counter)
        self.gauge = QProgressBar()
        self.gauge.setTextVisible(False)
        inv.addWidget(self.gauge)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Pièce", "Couleur", "Total", "Reste"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setMinimumWidth(222)
        inv.addWidget(self.table, 1)
        inv.addWidget(label("Codes LDraw · Stock du modèle entier", wrap=True))
        self.more = button("+ Ajouter", self.manual)
        self.less = button("Retirer la ligne", self.remove)
        self.load = button("Importer CSV / XML", self.import_file)
        self.save = button("Enregistrer", self.save_file)
        self.example = button("Maison", self.example_set)
        self.tower = button("Phare · 1 200 pièces", self.tower_set)
        self.empty = button("Set vide", self.clear_set)
        inv.addLayout(row(self.more, self.less))
        inv.addLayout(row(self.load, self.save))
        inv.addLayout(row(self.example, self.empty))
        inv.addWidget(self.tower)
        self.status = label("", wrap=True)
        self.support = button("Assistance et mises à jour", self.open_support)
        layout.addLayout(row(label("  "), self.status, None, self.support, label(" ")))
        from .project_ui import Sessions

        self.sessions = Sessions(self)
        self.sessions.loading = True
        self.example_set()
        self.sessions.loading = False

    def open_support(self):
        if self.worker or self.connection:
            return
        from .support import Support

        dialog = Support(self, ROOT)
        dialog.exec()
        dialog.deleteLater()

    def open_projects(self):
        from .project_ui import ProjectsDialog

        if self.worker or self.connection:
            return
        dialog = ProjectsDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def say(self, who, text, *, keep=True):
        if keep:
            self.sessions.messages.append((who, text))
            self.sessions.dirty()
        color = "#067461" if who == "Astra" else "#375273"
        self.chat.append(
            f'<p style="color:{color}"><b>{who}</b></p><p style="line-height:135%">{escape(text).replace(chr(10), "<br>")}</p><br>'
        )
        self.chat.verticalScrollBar().setValue(self.chat.verticalScrollBar().maximum())

    def profile_hint(self):
        if self.mode.currentIndex() == 0:
            self.note.setText("Aucun appel à une API.")
            return
        try:
            active, profiles = read_profiles(ROOT / "config.json")
            cfg = Config.parse_profile(profiles[active], resolve=False)
            provider = PROVIDERS[cfg.provider][0]
            self.note.setText(
                f"{active} · {provider} reçoit le stock, le contexte récent et la demande."
            )
            self.note.setToolTip(cfg.model)
        except ValueError:
            self.note.setText("Vérifiez votre profil dans Configuration IA.")

    def clear_selection(self):
        self.selection = None
        self.unlock.hide()
        self.sessions.dirty()

    def change_mode(self):
        self.clear_selection()
        self.history.clear()
        local = self.mode.currentIndex() == 0
        self.profile_hint()
        self.prompt.setPlainText(PROMPT if local else "")
        if self.current:
            if not local:
                self.history = [
                    {"role": "user", "content": "Reprends la maquette de référence."},
                    {
                        "role": "assistant",
                        "content": self.current.plan.model_dump_json(),
                    },
                ]
            return
        self.chat.clear()
        self.sessions.messages = []
        self.say(
            "Astra",
            "Envoyez la demande pour construire la maison avec le set d’exemple."
            if local
            else "Que souhaitez-vous construire avec ce set ? Vous pourrez ensuite demander des modifications.",
        )

    def clear_set(self):
        self.reset_set(Counter(), mode=1)

    def example_set(self):
        self.reset_set(read_stock(EXAMPLE), True, mode=0)

    def tower_set(self):
        if not self.reset_set(read_stock(RESOURCES / "examples/phare.csv"), mode=0):
            return
        self.demo = lighthouse()
        self.open3d.setEnabled(True)
        self.prompt.setPlainText("Construis la tour du phare.")
        self.chat.clear()
        self.sessions.messages = []
        self.say(
            "Astra",
            "Le phare comprend 1 200 briques et 200 étapes. Prévoyez plusieurs minutes pour les contrôles et les images.",
        )
        self.instruction.setText("La tour du phare")
        self.parts.setText("40 rangs · 1 200 pièces · 200 étapes")
        self.preview.setText("Envoyez la demande pour lancer la construction.")

    def reset_set(self, stock, example=False, mode=None, editing=False):
        if not self.sessions.loading and not (
            editing
            and not self.current
            and not self.sessions.versions
            and not self.demo
            and not self.sessions.messages[1:]
        ):
            if not self.sessions.flush():
                self.warn(
                    "Impossible de sauvegarder la reprise. Le set reste inchangé."
                )
                return False
            self.sessions.start()
        if mode is not None:
            self.mode.blockSignals(True)
            self.mode.setCurrentIndex(mode)
            self.mode.blockSignals(False)
        self.stock = stock
        self.from_collection = False
        self.demo = house() if example else None
        self.open3d.setEnabled(example)
        self.current = None
        self.change_mode()
        self.refresh()
        self.jump.hide()
        self.badge.show()
        self.badge.setText("Exemple" if example else "En attente")
        self.image = QPixmap(str(EXAMPLE.with_suffix(".png"))) if example else QPixmap()
        self.scale_preview()
        self.instruction.setText(
            "La petite maison" if example else "Prêt pour une nouvelle construction"
        )
        self.parts.setText(
            "Aperçu de l’exemple  ·  7 étapes  ·  19 pièces"
            if example
            else "Les étapes apparaîtront après validation."
        )
        for w in [
            self.open_notice,
            self.pdf,
            self.launch,
            self.folder,
            self.prev,
            self.next,
            self.highlight,
        ]:
            w.setEnabled(False)
        self.status.setText(
            "Prêt"
            if (Path(os.environ["STUDIO_DIR"]) / "Studio.exe").exists()
            else "Studio.exe introuvable. Vérifiez STUDIO_DIR pour ouvrir une maquette."
        )
        return True

    def refresh(self):
        used = self.current.plan.usage() if self.current else Counter()
        self.total.setText(f"{self.stock.total()} pièces")
        self.counter.setText(
            f"{used.total()} utilisées   ·   {self.stock.total() - used.total()} disponibles"
        )
        self.gauge.setRange(0, 1000)
        self.gauge.setValue(round(1000 * used.total() / max(1, self.stock.total())))
        self.table.setRowCount(len(self.stock))
        for i, ((p, c), q) in enumerate(sorted(self.stock.items())):
            for j, value in enumerate([p, c, q, q - used[p, c]]):
                cell = QTableWidgetItem(str(value))
                cell.setTextAlignment(CENTER)
                if j == 1:
                    shades = {
                        0: "#101820",
                        1: "#0054be",
                        2: "#24793d",
                        4: "#c81908",
                        14: "#f1cc36",
                        15: "#f4f4f4",
                    }
                    if c in shades:
                        mark = QPixmap(12, 12)
                        mark.fill(QColor(shades[c]))
                        cell.setIcon(QIcon(mark))
                if j == 3:
                    cell.setForeground(QColor("#00715e" if value else "#718290"))
                self.table.setItem(i, j, cell)

    def manual(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Ajouter au set")
        form = QFormLayout(dialog)
        part = QLineEdit()
        part.setPlaceholderText("3001")
        color = QSpinBox()
        color.setRange(0, 999999)
        quantity = QSpinBox()
        quantity.setRange(1, 999999)
        form.addRow("Référence LDraw", part)
        form.addRow("Couleur LDraw", color)
        form.addRow("Quantité", quantity)
        actions = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        actions.accepted.connect(dialog.accept)
        actions.rejected.connect(dialog.reject)
        actions.button(QDialogButtonBox.StandardButton.Cancel).setText("Annuler")
        form.addRow(actions)
        if dialog.exec():
            stock = self.stock.copy()
            try:
                add(stock, key(part.text(), color.value()), quantity.value())
            except ValueError as exc:
                return self.warn(exc)
            self.reset_set(stock, editing=True)

    def remove(self):
        i = self.table.currentRow()
        if i < 0:
            return self.warn("Sélectionnez une ligne.")
        stock = self.stock.copy()
        del stock[sorted(stock)[i]]
        self.reset_set(stock, editing=True)

    def open_collection(self):
        try:
            dialog = CollectionDialog(self, ROOT)
        except (ValueError, sqlite3.Error, OSError) as exc:
            return self.warn(f"Collection indisponible. {exc}")
        dialog.finished.connect(dialog.deleteLater)
        if dialog.exec():
            if dialog.stock is not None:
                if not self.reset_set(dialog.stock, mode=1):
                    return
                self.from_collection = True
                self.status.setText("Sélection chargée depuis la collection.")
            else:
                self.status.setText(
                    "Collection enregistrée. Stock de l’atelier inchangé."
                )

    def import_file(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "Remplacer le set", "", "Inventaire (*.csv *.xml)"
        )
        if filename:
            try:
                path = Path(filename)
                if path.suffix.lower() == ".xml":
                    dialog = ImportDialog(self, path)
                    dialog.finished.connect(dialog.deleteLater)
                    if not dialog.exec():
                        return
                    stock = dialog.stock
                else:
                    stock = read_stock(path)
            except (OSError, ValueError, csv.Error) as exc:
                return self.warn(exc)
            self.reset_set(stock, mode=1)

    def save_file(self):
        filename, _ = QFileDialog.getSaveFileName(
            self, "Enregistrer le set", "set.csv", "Inventaire (*.csv)"
        )
        if filename:
            path = Path(filename)
            try:
                with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
                    new = Path(tmp) / "set.csv"
                    write_stock(new, self.stock)
                    new.replace(path)
            except OSError as exc:
                self.warn(exc)

    def test_connection(self):
        if self.worker or self.connection:
            return
        path = ROOT / "config.json"
        try:
            cfg = Config.load(path)
        except ValueError as exc:
            return self.warn(
                f"Configuration incorrecte. Aucun appel envoyé.\n{exc}\n\n{path}"
            )
        self.connection = ConnectionTest(cfg)
        self.connection.finished.connect(self.connection_finished)
        self.busy(True)
        self.send.setEnabled(False)
        self.send.setText("Envoyer")
        self.test_button.setText("Test en cours…")
        self.status.setText(f"Test de {cfg.provider} · {cfg.model} · {cfg.base_url}")
        self.connection.start()

    def connection_finished(self):
        job = self.connection
        self.connection = None
        self.log_calls(job)
        maintenance.record(ROOT, "connexion", "erreur" if job.error else "ok")
        self.busy(False)
        self.test_button.setText("Tester la connexion IA")
        job.deleteLater()
        title = "Échec du test" if job.error else "Connexion réussie"
        cfg = job.cfg
        self.status.setText(f"{title} · {cfg.provider} · {job.elapsed:.2f} s")
        details = f"{title} · {job.elapsed:.2f} s\n{cfg.provider} · {job.model}\n{cfg.endpoint}\n\n{job.error or 'Le modèle a renvoyé une réponse texte.'}\n\nConfiguration utilisée\n{ROOT / 'config.json'}"
        secret = cfg.api_key.get_secret_value()
        if secret:
            details = details.replace(secret, "[masqué]")
        self.warn(details, info=not job.error)

    def warn(self, text, *, info=False):
        dialog = QMessageBox(self)
        dialog.setOption(QMessageBox.Option.DontUseNativeDialog, True)
        dialog.setIcon(
            QMessageBox.Icon.Information if info else QMessageBox.Icon.Warning
        )
        dialog.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        dialog.setWindowTitle("Astra")
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setText(str(text))
        dialog.exec()
        dialog.deleteLater()

    def log_calls(self, job):
        try:
            record(ROOT / "journal.local.json", job.entries, not job.error)
        except (ValueError, OSError) as exc:
            self.logs.setText("Journal indisponible")
            self.logs.setToolTip(str(exc))

    def open_journal(self):
        try:
            dialog = Journal(self, ROOT / "journal.local.json")
        except (ValueError, OSError) as exc:
            return self.warn(exc)
        dialog.exec()
        dialog.deleteLater()

    def configure(self):
        path = ROOT / "config.json"
        try:
            dialog = Settings(self, path)
        except (ValueError, OSError) as exc:
            self.warn(f"{exc}\nCorrigez le fichier dans l’éditeur.\n{path}")
            if os.name == "nt":
                try:
                    subprocess.Popen(
                        [
                            str(
                                Path(os.environ["SystemRoot"])
                                / "System32"
                                / "notepad.exe"
                            ),
                            str(path),
                        ]
                    )
                except OSError:
                    self.open_file(path)
            return
        if dialog.exec():
            self.history.clear()
            self.profile_hint()
            self.status.setText(
                f"Profil actif · {dialog.current.text()} · Contexte IA réinitialisé"
            )
        dialog.deleteLater()

    def open_file(self, path):
        if not path.exists() or not QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(path))
        ):
            self.warn(f"Ouverture impossible. Vérifiez le fichier {path}.")

    def open_studio(self):
        try:
            api().open_in_studio(str(self.current.folder / "modele.io"))
        except (ValueError, OSError) as exc:
            self.warn(
                f"Ouverture impossible. Vérifiez Studio.exe et STUDIO_DIR.\n{exc}"
            )

    def open_designer(self, *, ideas=False):
        from .designer import Designer

        if self.worker or self.connection:
            return
        if self.selection:
            return self.warn(
                "Utilisez Envoyer pour la sélection 3D ou annulez la sélection avant une nouvelle conception."
            )
        if not self.stock:
            return self.warn("Set vide. Importez un inventaire avant de concevoir.")
        dialog = Designer(self)
        if ideas and not dialog.open_ideas():
            dialog.reject()
            dialog.deleteLater()
            return
        dialog.exec()
        result = dialog.result
        if result:
            proposal = dialog.flow.proposal
            self.say("Vous", dialog.request)
            self.say("Astra", result.plan.message)
            self.history = [
                {"role": "user", "content": dialog.request},
                {"role": "assistant", "content": result.plan.model_dump_json()},
            ]
            self.prompt.clear()
            self.sessions.groups = proposal.groups
            self.sessions.program = proposal.program
            self.show_result(result, "Architecte V3.0")
        dialog.deleteLater()

    def open_workshop(self):
        from .workshop import Workshop

        plan = self.current.plan if self.current else self.demo
        if self.selection:
            plan = self.selection[0]
        if not plan or self.worker or self.connection:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            dialog = Workshop(
                self,
                plan,
                self.index + 1
                if self.current and not self.selection
                else len(plan.steps),
            )
        except Exception as exc:  # noqa: BLE001 — chargement de la bibliothèque locale
            error = str(exc)[:600] or type(exc).__name__
        else:
            error = None
        finally:
            QApplication.restoreOverrideCursor()
        if error:
            return self.warn(error)
        if self.selection:
            dialog.select(self.selection[1])
        dialog.exec()
        if dialog.new_result:
            self.clear_selection()
            self.say("Astra", "Nouvelle version exportée depuis l’atelier 3D.")
            self.history = [
                {
                    "role": "user",
                    "content": "Voici le plan de référence après édition 3D.",
                },
                {
                    "role": "assistant",
                    "content": dialog.new_result.plan.model_dump_json(),
                },
            ]
            self.sessions.program = None
            self.sessions.groups = dialog.groups
            self.show_result(dialog.new_result, "Modification 3D")
        elif dialog.selection_ids:
            self.target_selection(dialog.canvas.scene.plan, dialog.selection_ids)
        elif self.current and not self.selection and not dialog.stack:
            self.show_step(dialog.canvas.step - 1)
        dialog.deleteLater()

    def target_selection(self, plan, ids):
        self.mode.setCurrentIndex(1)
        self.selection = (plan, frozenset(ids))
        self.unlock.setText(f"{len(ids)} pièce(s) ciblée(s)  ·  Annuler la sélection")
        self.unlock.show()
        self.say(
            "Astra",
            "Décrivez la modification souhaitée. Le prochain envoi inclura le plan 3D complet et la sélection. Les autres placements sont protégés.",
        )
        self.prompt.setFocus()

    def submit(self):
        if self.connection:
            return
        if self.worker:
            self.worker.requestInterruption()
            self.send.setEnabled(False)
            self.status.setText(
                "Arrêt demandé à la prochaine étape ou après la réponse du fournisseur."
            )
            return
        self.request = self.prompt.toPlainText().strip()
        if not self.request or len(self.request) > 4000:
            return self.warn("Saisissez entre 1 et 4 000 caractères.")
        from .creative import creative_request

        if not self.selection and creative_request(self.request):
            return self.open_designer(ideas=True)
        self.say("Vous", self.request)
        self.prompt.clear()
        self.worker = Worker(
            self.request,
            self.stock.copy(),
            self.history.copy(),
            self.mode.currentIndex() == 0,
            self.output,
            selection=self.selection,
        )
        self.worker.progress.connect(self.status.setText)
        self.worker.finished.connect(self.finished)
        self.busy(True)
        self.worker.start()

    def busy(self, flag):
        self.open3d.setEnabled(not flag and bool(self.current or self.demo))
        self.unlock.setEnabled(not flag)
        for w in [
            self.support,
            self.projects_button,
            self.architect,
            self.ideas,
            self.collection,
            self.more,
            self.less,
            self.load,
            self.save,
            self.example,
            self.tower,
            self.empty,
            self.prompt,
            self.mode,
            self.test_button,
            self.settings,
        ]:
            w.setEnabled(not flag)
        self.send.setEnabled(True)
        self.send.setText("Annuler" if flag else "Envoyer")

    def finished(self):
        job = self.worker
        self.worker = None
        self.log_calls(job)
        if job.entries:
            self.say("Activité IA", summary(job.entries))
        self.busy(False)
        job.deleteLater()
        if job.error:
            maintenance.record(ROOT, "construction", "erreur")
            self.say("Astra", job.error, keep=False)
            self.prompt.setPlainText(self.request)
            self.status.setText("Aucun changement du stock ni de la maquette.")
            return
        result = job.result
        self.say("Astra", result.plan.message)
        if self.selection and result.folder:
            self.history.clear()
        self.history.extend(
            [
                {"role": "user", "content": self.request},
                {"role": "assistant", "content": result.plan.model_dump_json()},
            ]
        )
        self.history = self.history[-6:]
        if not result.folder:
            self.status.setText("Réponse sans modification de la maquette.")
            return
        self.clear_selection()
        self.sessions.program = None
        self.sessions.groups = reassign(
            self.sessions.groups,
            self.current.plan if self.current else None,
            result.plan,
        )
        self.show_result(
            result, "Construction IA" if self.mode.currentIndex() else "Exemple local"
        )

    def show_result(self, result, revision=None):
        maintenance.record(ROOT, "construction", "ok")
        self.open3d.setEnabled(True)
        self.current = result
        self.refresh()
        self.show_step(len(result.plan.steps) - 1)
        for w in [self.open_notice, self.pdf, self.launch, self.folder, self.highlight]:
            w.setEnabled(True)
        self.status.setText(
            "Contrôles réussis   ·   Stock, collisions, connexions et couleurs   ·   "
            + result.folder.name
        )
        if revision:
            try:
                self.sessions.checkpoint(revision)
            except ValueError as exc:
                self.status.setText(
                    "Export réussi. Version non enregistrée · " + str(exc)[:130]
                )

    def show_step(self, index):
        if not self.current:
            return
        steps = self.current.plan.steps
        if not 0 <= index < len(steps):
            return
        self.index = index
        self.sessions.dirty()
        self.jump.blockSignals(True)
        self.jump.setRange(1, len(steps))
        self.jump.setSuffix(f" / {len(steps)}")
        self.jump.setValue(index + 1)
        self.jump.blockSignals(False)
        self.badge.hide()
        self.jump.show()
        self.highlight.setToolTip(
            "Gros plan automatique avec flèches et ajouts visibles en rose"
        )
        step = steps[index]
        self.prev.setEnabled(index > 0)
        self.next.setEnabled(index < len(steps) - 1)
        self.badge.setText(f"Étape {index + 1} / {len(steps)}")
        self.instruction.setText(step.label)
        items = legend(api(), step)
        self.parts.setToolTip("\n".join(items))
        self.parts.setText(
            "   •   ".join(items[:3]) + ("   …" if len(items) > 3 else "")
        )
        prefix = "ajouts" if self.highlight.isChecked() else "etape"
        self.image = QPixmap(str(self.current.folder / f"{prefix}-{index + 1:02}.png"))
        self.scale_preview()

    def scale_preview(self):
        if self.image.isNull():
            self.preview.setText("Aucune maquette")
        else:
            self.preview.setPixmap(
                self.image.scaled(
                    self.preview.size() - QSize(22, 22),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize and obj is self.preview:
            self.scale_preview()
        return super().eventFilter(obj, event)

    def closeEvent(self, event):
        if self.worker or self.connection:
            event.ignore()
            self.status.setText(
                "Attendez la fin du traitement avant de fermer l’atelier."
            )
        elif not self.sessions.flush():
            if (
                QMessageBox.question(
                    self,
                    "Reprise non enregistrée",
                    "La sauvegarde automatique a échoué. Fermer et perdre les changements non enregistrés ?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                == QMessageBox.StandardButton.Yes
            ):
                event.accept()
            else:
                event.ignore()
        else:
            super().closeEvent(event)
