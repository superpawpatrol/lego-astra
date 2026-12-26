"""Paramètres par profil et diagnostics locaux."""

from pathlib import Path
from time import monotonic

from PySide6.QtCore import Qt, QThread
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .profiles import PROVIDERS, atomic, read_profiles, save_profiles
from .providers import Config, ProviderError, discover, probe
from .usage import history, session, summary


class ConnectionTest(QThread):
    def __init__(self, cfg, listing=False):
        super().__init__()
        self.cfg = cfg
        self.listing = listing
        self.models = {}
        self.error = ""
        self.model = cfg.model
        self.entries = []

    def run(self):
        started = monotonic()
        try:
            with session(self.entries):
                if self.listing:
                    self.models = discover(self.cfg)
                else:
                    self.model = probe(self.cfg)
        except ProviderError as exc:
            self.error = str(exc)
        except Exception:  # noqa: BLE001 — ne pas afficher de contenu brut
            self.error = "Test interrompu par une erreur inattendue."
        self.elapsed = monotonic() - started


def action(text, slot):
    btn = QPushButton(text)
    btn.setAutoDefault(False)
    btn.clicked.connect(slot)
    return btn


def caption(text="", style="secondary"):
    label = QLabel(text)
    label.setObjectName(style)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


def number(low, high):
    box = QSpinBox()
    box.setRange(low, high)
    return box


class Settings(QDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = path
        self.original = path.read_bytes() if path.exists() else None
        self.job = None
        self.models = {}
        self.current = None
        self.credential = ""
        self.setWindowTitle("Astra · Configuration IA")
        self.resize(880, 605)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        self.editor = QWidget()
        root.addWidget(self.editor, 1)
        body = QHBoxLayout(self.editor)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(22)
        side = QVBoxLayout()
        side.addWidget(caption("Profils", "heading"))
        self.profiles = QListWidget()
        self.profiles.setFixedWidth(185)
        side.addWidget(self.profiles, 1)
        side.addWidget(action("+  Nouveau profil", self.new))
        self.remove = action("Retirer le profil", self.drop)
        side.addWidget(self.remove)
        body.addLayout(side)
        form = QGridLayout()
        form.setColumnStretch(1, 1)
        form.setColumnStretch(3, 1)
        form.setVerticalSpacing(9)
        body.addLayout(form, 1)
        self.name = QLineEdit()
        self.name.setMaxLength(60)
        self.name.textEdited.connect(lambda t: self.current.setText(t))
        self.provider = QComboBox()
        for key, (title, _, _) in PROVIDERS.items():
            self.provider.addItem(title, key)
        self.url = QLineEdit()
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.forget = action("Dissocier la clé", self.clear_secret)
        self.fetch = action("Charger les modèles", lambda: self.start(True))
        self.free = QCheckBox("Gratuits uniquement")
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.meta = caption()
        self.tokens = number(0, 128000)
        self.tokens.setSpecialValueText("Par défaut")
        self.timeout = number(10, 3600)
        self.timeout.setSuffix(" s")
        self.attempts = number(1, 5)
        self.batches = number(1, 40)
        self.cave = QCheckBox("Compresser le stock avec Caveman")
        self.test = action("Tester ce profil", lambda: self.start(False))
        for i, (text, widget) in enumerate(
            [
                ("Nom", self.name),
                ("Fournisseur", self.provider),
                ("Adresse API", self.url),
                ("Clé API", self.key),
            ]
        ):
            form.addWidget(QLabel(text), i, 0)
            form.addWidget(widget, i, 1, 1, 2 if i == 3 else 3)
        form.addWidget(self.forget, 3, 3)
        form.addWidget(self.fetch, 4, 1, 1, 2)
        form.addWidget(self.free, 4, 3)
        form.addWidget(QLabel("Modèle"), 5, 0)
        form.addWidget(self.model, 5, 1, 1, 3)
        form.addWidget(self.meta, 6, 1, 1, 3)
        for i, (title, widget) in enumerate(
            [
                ("Jetons max.", self.tokens),
                ("Délai réseau", self.timeout),
                ("Tentatives", self.attempts),
                ("Lots par essai", self.batches),
            ]
        ):
            form.addWidget(QLabel(title), 7 + i // 2, 2 * (i % 2))
            form.addWidget(widget, 7 + i // 2, 2 * (i % 2) + 1)
        form.addWidget(self.cave, 9, 0, 1, 3)
        form.addWidget(self.test, 9, 3)
        form.addWidget(
            caption(
                "Les clés saisies sont enregistrées dans le coffre Windows. Le test envoie un court message qui peut être facturé."
            ),
            10,
            0,
            1,
            4,
        )
        self.notice = caption(
            "Le profil sélectionné deviendra actif à l’enregistrement."
        )
        self.notice.setMinimumHeight(40)
        root.addWidget(self.notice)
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(action("Annuler", self.reject))
        save = action("Enregistrer et activer", self.commit)
        save.setObjectName("accent")
        actions.addWidget(save)
        self.actions = QWidget()
        self.actions.setLayout(actions)
        root.addWidget(self.actions)
        self.provider.currentIndexChanged.connect(self.change_provider)
        self.url.textEdited.connect(self.destination_changed)
        self.free.toggled.connect(self.populate)
        self.model.currentTextChanged.connect(self.describe)
        if path.exists():
            active, profiles = read_profiles(path)
            for name, data in profiles.items():
                self.insert(name, Config.parse_profile(data, resolve=False))
        else:
            self.insert(
                "Principal",
                Config(
                    provider="openrouter", base_url=PROVIDERS["openrouter"][1], model=""
                ),
            )
        self.profiles.currentItemChanged.connect(self.select)
        self.profiles.setCurrentRow(0)

    def insert(self, name, cfg):
        item = QListWidgetItem(name)
        item.values = cfg.model_dump()
        item.values["api_key"] = cfg.api_key.get_secret_value()
        self.profiles.addItem(item)

    def new(self):
        self.insert(
            f"Profil {self.profiles.count() + 1}",
            Config(
                provider="openrouter", base_url=PROVIDERS["openrouter"][1], model=""
            ),
        )
        self.profiles.setCurrentRow(self.profiles.count() - 1)
        self.name.selectAll()
        self.name.setFocus()

    def drop(self):
        if self.profiles.count() > 1:
            self.profiles.takeItem(self.profiles.currentRow())
            self.remove.setEnabled(self.profiles.count() > 1)

    def fields(self):
        return {
            "provider": self.provider.currentData(),
            "base_url": self.url.text().strip(),
            "api_key": self.key.text().strip(),
            "credential": "" if self.key.text().strip() else self.credential,
            "model": self.model.currentText().strip(),
            "attempts": self.attempts.value(),
            "max_batches": self.batches.value(),
            "max_tokens": self.tokens.value() or None,
            "timeout_seconds": self.timeout.value(),
            "caveman": self.cave.isChecked(),
        }

    def stash(self):
        if self.current is not None:
            self.current.values = self.fields()
            self.current.setText(self.name.text().strip())

    def select(self, item):
        self.stash()
        self.current = item
        if not item:
            return
        d = item.values
        self.name.setText(item.text())
        self.provider.blockSignals(True)
        self.provider.setCurrentIndex(self.provider.findData(d["provider"]))
        self.provider.blockSignals(False)
        self.change_provider()
        self.url.setText(d["base_url"])
        self.credential = d["credential"]
        self.key.setText(d["api_key"])
        self.placeholder()
        self.model.setEditText(d["model"])
        self.tokens.setValue(d["max_tokens"] or 0)
        self.timeout.setValue(d["timeout_seconds"])
        self.batches.setValue(d["max_batches"])
        self.attempts.setValue(d["attempts"])
        self.cave.setChecked(d["caveman"])
        self.remove.setEnabled(self.profiles.count() > 1)

    def placeholder(self):
        self.key.setPlaceholderText(
            "Clé du coffre Windows"
            if self.credential
            else PROVIDERS[self.provider.currentData()][2]
        )

    def clear_secret(self):
        self.key.clear()
        self.credential = ""
        self.placeholder()

    def destination_changed(self):
        self.clear_secret()
        self.models = {}
        self.free.setChecked(False)
        self.model.clear()
        self.describe()

    def change_provider(self):
        provider = self.provider.currentData()
        self.url.setText(PROVIDERS[provider][1])
        self.url.setReadOnly(
            provider in ("openrouter", "openai", "anthropic", "mistral")
        )
        self.destination_changed()
        self.free.setEnabled(provider == "openrouter")
        self.notice.setText("Le profil sélectionné deviendra actif à l’enregistrement.")
        if provider == "lmstudio":
            self.model.setEditText("auto")

    def populate(self):
        prev = self.model.currentText()
        self.model.clear()
        self.model.addItems(
            [
                k
                for k, (_, free) in self.models.items()
                if free or not self.free.isChecked()
            ]
        )
        self.model.setEditText(
            prev if not self.free.isChecked() or self.model.findText(prev) >= 0 else ""
        )
        self.describe()

    def describe(self):
        context, free = self.models.get(self.model.currentText(), (None, False))
        if not self.models:
            self.meta.setText("Saisissez un identifiant ou chargez le catalogue.")
            return
        self.meta.setText(
            f"{self.model.count()} modèle(s)  ·  Contexte {context or 'non communiqué'}"
            + ("  ·  Gratuit" if free else "")
        )

    def start(self, listing):
        if self.job:
            return
        try:
            cfg = Config.parse_profile(self.fields(), listing=listing)
        except ValueError as exc:
            self.notice.setText(str(exc))
            return
        self.job = ConnectionTest(cfg, listing)
        self.editor.setEnabled(False)
        self.actions.setEnabled(False)
        self.notice.setText(f"Connexion à {cfg.base_url}…")
        self.job.finished.connect(self.job_finished)
        self.job.start()

    def job_finished(self):
        job = self.job
        self.job = None
        self.editor.setEnabled(True)
        self.actions.setEnabled(True)
        if job.error:
            self.notice.setText(job.error)
        elif job.listing:
            self.models = job.models
            self.populate()
            self.notice.setText(
                "Catalogue chargé. Choisissez un modèle ou saisissez son identifiant."
            )
        else:
            self.notice.setText(
                f"Connexion réussie · {job.model} · {job.elapsed:.2f} s\n{job.cfg.endpoint}"
            )
        self.parent().log_calls(job)
        job.deleteLater()

    def reject(self):
        if not self.job:
            super().reject()

    def commit(self):
        self.stash()
        profiles = {}
        try:
            for i in range(self.profiles.count()):
                item = self.profiles.item(i)
                name = item.text().strip()
                if not name or name in profiles:
                    raise ValueError("Donnez un nom distinct à chaque profil.")
                Config.parse_profile(item.values, resolve=False)
                profiles[name] = item.values
            Config.parse_profile(self.current.values)
            if (
                self.path.read_bytes() if self.path.exists() else None
            ) != self.original:
                raise ValueError(
                    "Le fichier a changé depuis son ouverture. Annulez puis rouvrez la configuration."
                )
            save_profiles(self.path, self.current.text(), profiles)
        except (OSError, ValueError) as exc:
            self.notice.setText(str(exc))
            return
        self.accept()


class Journal(QDialog):
    def __init__(self, parent, path):
        super().__init__(parent)
        self.path = path
        self.rows = history(path)
        self.setWindowTitle("Astra · Consommation et diagnostic")
        self.resize(990, 540)
        box = QVBoxLayout(self)
        box.setContentsMargins(18, 18, 18, 18)
        box.addWidget(caption("Activité IA", "heading"))
        self.filter = QComboBox()
        self.filter.addItem("Toutes les opérations", "")
        seen = set()
        for row in self.rows:
            if row["group"] not in seen:
                self.filter.addItem(
                    f"{row['date']} · {row['operation']} · {row['model']} · {row['result']}",
                    row["group"],
                )
                seen.add(row["group"])
        box.addWidget(self.filter)
        self.totals = caption()
        box.addWidget(self.totals)
        self.table = QTableWidget(0, 9)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setHorizontalHeaderLabels(
            [
                "Heure locale",
                "Action",
                "Fournisseur",
                "Modèle",
                "Entrée",
                "Sortie",
                "USD",
                "Sec.",
                "État",
            ]
        )
        self.table.verticalHeader().hide()
        for i, width in enumerate([161, 102, 105, 182, 72, 72, 84, 59, 103]):
            self.table.setColumnWidth(i, width)
        box.addWidget(self.table, 1)
        box.addWidget(
            caption(
                "500 derniers appels. Les tirets signalent des données non communiquées. L’export exclut les noms de modèles, les clés et les messages."
            )
        )
        bar = QHBoxLayout()
        bar.addWidget(action("Exporter le diagnostic JSON", self.export))
        bar.addStretch()
        bar.addWidget(action("Fermer", self.accept))
        box.addLayout(bar)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        group = self.filter.currentData()
        self.visible_rows = [r for r in self.rows if not group or r["group"] == group]
        self.totals.setText(
            summary([r for r in self.visible_rows if r["operation"] != "Catalogue"])
        )
        self.table.setRowCount(len(self.visible_rows))
        for i, row in enumerate(self.visible_rows):
            for j, k in enumerate(
                (
                    "date",
                    "operation",
                    "provider",
                    "model",
                    "input",
                    "output",
                    "usd",
                    "seconds",
                    "status",
                )
            ):
                self.table.setItem(
                    i, j, QTableWidgetItem(str(row[k]) if row[k] is not None else "—")
                )

    def export(self):
        name, _ = QFileDialog.getSaveFileName(
            self, "Diagnostic", "diagnostic-astra.json", "JSON (*.json)"
        )
        if name:
            try:
                atomic(
                    Path(name),
                    [
                        {k: v for k, v in row.items() if k != "model"}
                        for row in self.visible_rows
                    ],
                )
            except OSError as exc:
                self.parent().warn(exc)
