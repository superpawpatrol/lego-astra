"""Comparer une référence à la maquette. La photo reste en mémoire pendant la revue."""

from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .canvas import Canvas
from .designer import Task
from .gui import button, label, row
from .locations import DATA as ROOT
from .locations import RESOURCES
from .mosaic import mosaic
from .optimise import Policy
from .providers import Config
from .studio import catalogue
from .usage import summary
from .vision import Preferences, describe, design, load_picture, prepare_image


class Reference(QWidget):
    """Affichage à proportions conservées, y compris au redimensionnement."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(270, 175)
        self.pixmap = QPixmap()
        self.setAccessibleName("Image de référence")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), "#e9eff3")
        if self.pixmap.isNull():
            painter.setPen("#42596a")
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Importez une photo ou un dessin\nJPEG, PNG ou WebP",
            )
        else:
            pix = self.pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                (self.width() - pix.width()) // 2,
                (self.height() - pix.height()) // 2,
                pix,
            )
        painter.end()


def capture(canvas):
    """Encoder exactement la vue 3D présentée, sans éléments de l'interface."""
    canvas.render_image()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not canvas.image.save(buffer, "PNG"):
        raise ValueError("Rendu 3D indisponible.")
    return prepare_image(bytes(buffer.data()))


class VisionDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.setWindowTitle("Astra 3.0 · Photo ou dessin")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(1120, 730)
        self.job = self.picture = self.canvas = self.cfg = None
        self.candidate = self.previous = None
        self.rows = []
        self.excluded = []
        self.result_preview = None
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14)
        self.body = QWidget()
        root.addWidget(self.body, 1)
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        self.open_btn = button("Importer une image…", self.browse, True)
        self.remove = button("Retirer", self.clear_image)
        self.swatches = QHBoxLayout()
        self.swatches.setSpacing(3)
        self.info = label("20 Mio maximum")
        toolbar = row(
            label("Photo ou dessin", "heading"), self.open_btn, self.remove, self.info
        )
        toolbar.addLayout(self.swatches)
        toolbar.addStretch()
        self.example = button(
            "Exemple maison", lambda: self.load(RESOURCES / "examples/maison.png")
        )
        toolbar.addWidget(self.example)
        layout.addLayout(toolbar)
        self.prompt = QLineEdit()
        self.prompt.setPlaceholderText(
            "Facultatif · Que faut-il conserver ou modifier dans la maquette ?"
        )
        self.prompt.setMaxLength(4000)
        self.prompt.setAccessibleName("Consignes pour la maquette")
        if not owner.local:
            self.prompt.setText(owner.prompt.text())
        layout.addWidget(self.prompt)
        controls = QGridLayout()
        layout.addLayout(controls)
        self.fields = {}
        for i, (name, title, options) in enumerate(
            [
                ("fidelity", "Fidélité", ["Silhouette", "Équilibrée", "Détails"]),
                ("strength", "Solidité", ["Standard", "Renforcée"]),
                ("size", "Côté max. (tenons)", 1200),
                ("count", "Pièces max.", min(1200, owner.flow.stock.total())),
                ("colors", "Couleurs", ["Proches", "Libres"]),
                ("complexity", "Complexité", ["Simple", "Intermédiaire", "Avancée"]),
            ]
        ):
            if isinstance(options, list):
                field = QComboBox()
                field.addItems(options)
                field.setCurrentText(getattr(Preferences(), name))
            else:
                field = QSpinBox()
                field.setRange(1, options)
                field.setValue(min(getattr(Preferences(), name), options))
            self.fields[name] = field
            field.setAccessibleName(title)
            controls.addWidget(label(title), 0, i)
            controls.addWidget(field, 1, i)
        self.fields["strength"].setToolTip(
            "Renforcée refuse les porte-à-faux et les marges d’appui nulles ou négatives."
        )
        self.fields["complexity"].setToolTip(
            "Simple · 15 étapes au plus. Intermédiaire · 60. Avancée · 200."
        )
        self.fields["colors"].setToolTip(
            "Proches privilégie la ressemblance. Libres laisse plus de choix au moteur dans le stock."
        )
        self.source = Reference()
        self.views = QStackedWidget()
        self.empty = label("Votre maquette 3D apparaîtra ici.", "preview")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.views.addWidget(self.empty)
        pair = QHBoxLayout()
        pair.addWidget(self.source, 1)
        pair.addWidget(self.views, 1)
        layout.addLayout(pair, 1)
        self.stats = label(
            "Glissez la vue 3D pour choisir l’angle de comparaison.", "step", True
        )
        self.stats.setMinimumWidth(410)
        self.front = button("Face", lambda: self.canvas.home(0, 0))
        self.top = button("Dessus", self.from_top)
        self.iso = button("Vue 3D", lambda: self.canvas.home())
        self.undo = button("Variante précédente", self.swap)
        layout.addLayout(
            row(self.stats, None, self.undo, self.front, self.top, self.iso)
        )
        self.notes = QPlainTextEdit()
        self.notes.setAccessibleName("Observations et corrections à transmettre")
        self.notes.setPlaceholderText(
            "Observations modifiables · L’analyse et la comparaison IA renseignent ce champ. Corrigez le texte avant de proposer ou d’affiner."
        )
        self.notes.setMaximumHeight(95)
        self.notes.setMinimumHeight(65)
        layout.addWidget(self.notes)
        self.privacy = label("", wrap=True)
        layout.addWidget(self.privacy)
        self.local_btn = button("Mosaïque locale", lambda: self.run("local"))
        self.local_btn.setToolTip(
            "Plaque + pièces 1 × 1. Conversion des pixels sur ce PC, sans IA."
        )
        self.analyse_btn = button("Analyser · IA", lambda: self.run("analyse"))
        self.generate_btn = button("Proposer · IA", lambda: self.run("create"))
        self.compare_btn = button("Comparer · IA", lambda: self.run("compare"))
        self.refine_btn = button("Affiner · IA", lambda: self.run("refine"))
        self.apply = button("Revoir dans l’architecte", self.adopt, True)
        self.ai_buttons = [
            self.analyse_btn,
            self.generate_btn,
            self.compare_btn,
            self.refine_btn,
        ]
        layout.addLayout(row(self.local_btn, *self.ai_buttons, None, self.apply))
        self.status = label("Importez une référence pour commencer.", wrap=True)
        self.status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self.close_btn = button("Fermer", self.reject)
        self.close_btn.setFixedWidth(135)
        root.addLayout(row(self.status, self.close_btn))
        for btn in self.findChildren(QPushButton):
            btn.setAutoDefault(False)
        self.configure()

    def configure(self):
        self.cfg = None
        if self.owner.local:
            notice = "Exemple local · Aucun envoi. Pour créer un modèle en volume depuis une image, choisissez Assistant IA dans la conversation."
        else:
            try:
                self.cfg = Config.load(ROOT / "config.json")
                cfg = self.cfg
                notice = f"{cfg.provider} · {cfg.model} · {urlsplit(cfg.base_url).netloc}   —   Les boutons IA transmettent l’image réduite, les consignes, les réglages et le stock. Comparer et Affiner joignent la vue 3D. Proposer et Affiner utilisent vos observations et permettent jusqu’à {cfg.attempts} essai(s). Affiner joint aussi le plan."
            except ValueError as exc:
                notice = f"IA indisponible · {exc} La mosaïque reste disponible."
        self.notes.setVisible(not self.owner.local)
        self.prompt.setVisible(not self.owner.local)
        self.privacy.setText(notice)
        self.privacy.setToolTip(notice)
        self.controls()

    def controls(self):
        ready = self.picture is not None
        shown = self.candidate is not None
        self.remove.setEnabled(ready)
        self.local_btn.setEnabled(ready)
        self.apply.setEnabled(
            shown and self.candidate[0] is not self.owner.flow.proposal
        )
        self.undo.setVisible(self.previous is not None)
        for action in (self.top, self.front, self.iso):
            action.setEnabled(shown)
        for action in self.ai_buttons:
            action.setVisible(not self.owner.local)
            action.setEnabled(
                bool(
                    self.cfg
                    and ready
                    and (shown or action in (self.analyse_btn, self.generate_btn))
                )
            )

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choisir la référence", "", "Images (*.jpg *.jpeg *.png *.webp)"
        )
        if path:
            self.load(Path(path))

    def clear_image(self):
        self.picture = None
        self.source.pixmap = QPixmap()
        self.source.update()
        self.notes.clear()
        self.info.setText("20 Mio maximum")
        while self.swatches.count():
            self.swatches.takeAt(0).widget().deleteLater()
        self.status.setText(
            "Image retirée. Les maquettes déjà proposées sont conservées."
        )
        self.controls()

    def load(self, path):
        try:
            picture = load_picture(path)
        except ValueError as exc:
            self.clear_image()
            self.status.setText(str(exc))
            return
        self.clear_image()
        self.picture = picture
        if not self.source.pixmap.loadFromData(picture.jpeg):
            self.clear_image()
            self.status.setText("L’aperçu de cette image est indisponible.")
            return
        self.source.update()
        self.info.setText(f"{picture.width} × {picture.height} px")
        for color in picture.palette:
            tile = QWidget()
            tile.setFixedSize(20, 20)
            tile.setStyleSheet(
                f"background:{color};border:1px solid #8c9ca3;border-radius:4px"
            )
            tile.setToolTip(color)
            self.swatches.addWidget(tile)
        self.status.setText(
            "Image prête · Palette calculée sur ce PC. Aucun envoi effectué."
        )
        self.controls()

    def preferences(self):
        return Preferences(
            **{
                k: f.value() if isinstance(f, QSpinBox) else f.currentText()
                for k, f in self.fields.items()
            }
        )

    def run(self, kind):
        if self.job or not self.picture or (kind != "local" and not self.cfg):
            return
        photo = self.picture
        prefs = self.preferences()
        cfg = self.cfg
        prompt = self.prompt.text().strip()
        notes = self.notes.toPlainText().strip()
        if kind in ("create", "refine") and len(notes) > 8000:
            self.status.setText("Réduisez les observations à 8 000 caractères.")
            return
        policy = Policy(self.owner.policy.currentIndex())
        current = None
        render = None
        if kind in ("compare", "refine"):
            if not self.candidate:
                return
            try:
                render = capture(self.canvas)
            except Exception:  # noqa: BLE001 — aucun envoi si l'image n'est pas disponible
                self.status.setText(
                    "Rendu 3D indisponible. Recentrer la vue puis réessayer."
                )
                return
            current = self.candidate[0].program

        def calculate(job):
            job.report("Vérification du stock dans Studio")
            rows, excluded = (
                (self.rows, self.excluded)
                if self.rows
                else catalogue(self.owner.flow.stock)
            )
            if kind == "local":
                proposal, scene = mosaic(photo, rows, prefs, job.report)
                request = "Mosaïque d’après une image"
            elif kind in ("analyse", "compare"):
                job.report("Analyse visuelle en cours…")
                result = describe(cfg, photo, rows, prefs, prompt, render)
                job.report("Lecture de la réponse")
                return result
            else:
                proposal, scene = design(
                    cfg,
                    photo,
                    rows,
                    prefs,
                    prompt,
                    notes,
                    job.report,
                    policy,
                    current=current,
                    render=render,
                )
                request = prompt or "Construction d’après une image"
            job.report("Préparation de la maquette")
            return proposal, rows, excluded, request, scene, proposal.program.message

        self.body.setEnabled(False)
        self.close_btn.setText("Interrompre")
        self.job = Task(kind, calculate)
        self.job.progress.connect(self.status.setText)
        self.job.finished.connect(self.done_job)
        self.job.start()

    def done_job(self):
        job = self.job
        self.job = None
        self.body.setEnabled(True)
        self.close_btn.setText("Fermer")
        self.owner.w.log_calls(job)
        if job.entries:
            self.owner.w.say("Activité IA", summary(job.entries))
        if job.error:
            self.status.setText(job.error[:300])
            self.status.setToolTip(job.error)
        elif job.kind in ("analyse", "compare"):
            accents = {"details": "Détails", "ecarts": "Écarts"}
            result = "\n".join(
                f"{accents.get(key, key.capitalize())} · {value}"
                for key, value in job.result.model_dump().items()
            )
            self.notes.setPlainText(result)
            self.status.setText(
                "Observations modifiables. Utilisez Affiner pour réviser la maquette."
                if job.kind == "compare"
                else "Analyse prête. Vérifiez le texte avant de proposer une maquette."
            )
        else:
            self.display(job.result, job.kind == "local")
        job.deleteLater()
        self.controls()

    def display(self, preview, top=False):
        self.previous = self.candidate
        self.candidate = preview
        proposal, self.rows, self.excluded, _, scene, note = preview
        if not self.canvas:
            self.canvas = Canvas(scene)
            self.canvas.setMinimumSize(270, 175)
            self.canvas.diagnose = False
            self.views.addWidget(self.canvas)
            self.views.setCurrentWidget(self.canvas)
        self.canvas.scene = scene
        self.canvas.ids = None
        self.canvas.step = proposal.ends[-1]
        if top:
            self.from_top()
        else:
            self.canvas.home()
        self.stats.setText(
            f"{proposal.plan.usage().total()} pièces  ·  {len(proposal.plan.steps)} étapes  ·  {proposal.size[0] / 20:g} × {proposal.size[2] / 20:g} tenons"
        )
        if proposal.changes:
            note = (
                f"{len(proposal.changes)} adaptation(s) du stock. Consultez Qualité et optimisation avant le montage. "
                + note
            )
        self.status.setText(note[:270])
        self.status.setToolTip(note)
        self.controls()

    def from_top(self):
        self.canvas.home(0, 90)
        self.canvas.zoom(1.37)

    def swap(self):
        if self.previous:
            self.display(
                self.previous,
                self.previous[0].plan.message.startswith("Mosaïque locale"),
            )

    def adopt(self):
        if not self.job and self.candidate:
            self.result_preview = self.candidate
            self.accept()

    def reject(self):
        if self.job:
            self.job.requestInterruption()
            self.status.setText("Arrêt demandé. Attente du prochain point de contrôle.")
            return
        super().reject()
