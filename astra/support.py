"""Centre d'assistance. Le réseau n'est utilisé qu'à la demande."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtWidgets import QDialog, QFileDialog, QFrame, QMessageBox, QVBoxLayout

from . import __version__, maintenance
from .gui import button, label, row
from .locations import FROZEN, studio_present
from .profiles import atomic
from .project_ui import Operation
from .storage import backup, import_previous


class Support(QDialog):
    def __init__(self, parent, root):
        super().__init__(parent)
        self.w = parent
        self.root = root
        self.job = self.update = None
        self.setWindowTitle("Astra · Assistance et mises à jour")
        self.resize(790, 644)
        main = QVBoxLayout(self)
        main.setContentsMargins(20, 18, 20, 18)
        main.setSpacing(12)
        main.addLayout(
            row(
                label("Assistance et mises à jour", "heading"),
                None,
                label("Astra " + __version__, "tag"),
            )
        )
        self.body = QFrame()
        main.addWidget(self.body, 1)
        layout = QVBoxLayout(self.body)
        layout.setContentsMargins(0, 0, 0, 0)

        def panel(title, description, *buttons):
            frame = QFrame()
            frame.setObjectName("panel")
            area = QVBoxLayout(frame)
            area.setContentsMargins(16, 9, 16, 9)
            area.addWidget(label(title, "step"))
            area.addWidget(label(description, wrap=True))
            for b in buttons:
                b.ensurePolished()
                b.setMinimumHeight(b.sizeHint().height())
            area.addLayout(row(*buttons, None))
            layout.addWidget(frame)

        path = Path(os.environ["STUDIO_DIR"])
        self.browse = button("Choisir le dossier de Studio", self.studio)
        panel(
            "Studio 2.0 détecté" if studio_present(path) else "Studio 2.0 à vérifier",
            str(path),
            self.browse,
        )
        self.check = button("Rechercher une mise à jour", self.look, True)
        self.get = button("Télécharger", self.fetch)
        self.get.hide()
        panel(
            "Version installée" if FROZEN else "Lancement depuis les sources",
            "Astra consulte GitHub à votre demande. Vous décidez quand installer la mise à jour.",
            self.check,
            self.get,
        )
        self.previous = button("Importer la V2", self.migrate)
        panel(
            "Mes données",
            str(root),
            button("Ouvrir le dossier", lambda: self.w.open_file(root)),
            button("Sauvegarder", self.snapshot),
            self.previous,
        )
        panel(
            "Diagnostic technique",
            "Les 200 derniers événements, les versions et l’état de Studio. Aucun chemin, nom de projet, message ou identifiant de modèle. Aucune transmission automatique.",
            button("Exporter le diagnostic JSON", self.export),
        )
        self.message = label(
            "Les projets et modèles exportés restent à leur emplacement.", wrap=True
        )
        self.close_btn = button("Fermer", self.reject)
        self.close_btn.setMaximumWidth(130)
        main.addLayout(row(self.message, self.close_btn))
        for b in self.findChildren(type(self.close_btn)):
            b.setAutoDefault(False)

    def studio(self):
        value = QFileDialog.getExistingDirectory(self, "Dossier contenant Studio.exe")
        if not value:
            return
        if not studio_present(Path(value)):
            self.message.setText(
                "Dossier incomplet. Vérifiez Studio.exe, le répertoire ldraw et les tables de couleurs et de pièces."
            )
            return
        try:
            with TemporaryDirectory(dir=self.root) as tmp:
                file = Path(tmp) / "studio.local.txt"
                file.write_text(value, encoding="utf-8")
                file.replace(self.root / file.name)
            self.message.setText(
                "Dossier mémorisé. Redémarrez Astra. Si vous avez défini STUDIO_DIR dans Windows, cette variable reste prioritaire."
            )
        except OSError:
            self.message.setText("Impossible de mémoriser le dossier de Studio.")

    def look(self):
        self.get.hide()
        self.update = None
        self.run("mise_a_jour", maintenance.latest)

    def fetch(self):
        update = self.update
        if not update:
            return

        def prepare(progress):
            progress("Sauvegarde des réglages et de la collection…")
            backup(self.root)
            return maintenance.download(update, self.root, progress)

        self.run("mise_a_jour", prepare)

    def export(self):
        value, _ = QFileDialog.getSaveFileName(
            self, "Diagnostic anonymisé", "Diagnostic_Astra.json", "JSON (*.json)"
        )
        if not value:
            return
        try:
            path = Path(value)
            if path.resolve().parent == self.root.resolve() and path.name.lower() in {
                "config.json",
                "correspondances.local.json",
                "version.local.json",
                "journal.local.json",
                "diagnostic.local.json",
                "collection.sqlite3",
            }:
                raise ValueError
            atomic(path, maintenance.diagnostic(self.root))
            self.message.setText(
                "Diagnostic enregistré. Vous pouvez l’ouvrir et le vérifier avant de le partager."
            )
        except (ValueError, OSError):
            self.message.setText(
                "Choisissez un nouveau fichier dans un dossier accessible."
            )

    def snapshot(self):
        self.run("sauvegarde", lambda _: backup(self.root))

    def migrate(self):
        path = QFileDialog.getExistingDirectory(
            self, "Ancien dossier Astra contenant Lancer.cmd"
        )
        if not path:
            return
        if (
            QMessageBox.question(
                self,
                "Importer mes données",
                "Importer les profils IA, la collection, les correspondances, le journal et les reprises de ce dossier ? Utilisez uniquement votre propre installation de confiance. Les projets et les exports restent à leur emplacement.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.run(
            "import", lambda progress: import_previous(Path(path), self.root, progress)
        )

    def run(self, kind, action):
        if self.job or not self.w.sessions.flush():
            return
        self.body.setEnabled(False)
        self.close_btn.setText("Annuler")
        self.message.setText("Vérification en cours…")
        self.kind = kind
        self.job = Operation(action)
        self.job.progress.connect(self.message.setText)
        self.job.finished.connect(self.done_job)
        self.job.start()

    def done_job(self):
        job = self.job
        self.job = None
        self.body.setEnabled(True)
        self.close_btn.setText("Fermer")
        job.deleteLater()
        result = job.result
        maintenance.record(self.root, self.kind, "erreur" if job.error else "ok")
        if job.error:
            self.message.setText(job.error[:350])
        elif self.kind == "import":
            self.w.history.clear()
            self.w.profile_hint()
            self.message.setText(
                f"{result} fichier(s) importé(s). Retrouvez vos reprises dans Mes projets."
            )
        elif self.kind == "sauvegarde":
            self.message.setText("Sauvegarde créée dans sauvegardes / " + result.name)
            self.w.open_file(result)
        elif isinstance(result, maintenance.Update):
            self.update = result
            self.get.setText(
                f"Télécharger {result.version} · {result.size / 1048576:.0f} Mio"
            )
            self.get.show()
            self.message.setText(
                "Nouvelle version disponible. Une sauvegarde sera créée avant le téléchargement."
            )
        elif result:
            self.get.hide()
            self.message.setText(
                f"Fichier vérifié. Fermez Astra, puis lancez {result.name} depuis le dossier ouvert."
            )
            self.w.open_file(result.parent)
        else:
            self.message.setText("Aucune version stable plus récente sur GitHub.")

    def reject(self):
        if self.job:
            self.job.requestInterruption()
            self.message.setText("Annulation demandée au prochain point de contrôle.")
            return
        super().reject()
