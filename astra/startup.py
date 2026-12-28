"""Entrée commune à Lancer.cmd et à l'application autonome."""

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from .locations import DATA, FROZEN
from .storage import initialize


def check_vault(folder):
    """Tester dans l’exécutable la lecture après enregistrement, sans clé personnelle."""
    import json
    import os
    from uuid import uuid4

    if os.name != "nt":
        return
    import win32cred

    from .profiles import PROVIDERS, credential_target, save_profiles
    from .providers import Config

    path = folder / "test-profil.json"
    secret = uuid4().hex
    profile = {
        "provider": "openrouter",
        "base_url": PROVIDERS["openrouter"][1],
        "model": "test-hors-ligne",
        "api_key": secret,
    }
    # Ne supprimer que la référence temporaire que ce test vient de créer.
    save_profiles(path, "Principal", {"Principal": profile})
    saved = json.loads(path.read_bytes())
    try:
        if secret in path.read_text(encoding="utf-8"):
            raise ValueError("Clé de test présente en clair")
        if Config.load(path).api_key.get_secret_value() != secret:
            raise ValueError("La relecture du profil Principal a échoué")
    finally:
        if not saved["credential"].startswith("dpapi:"):
            win32cred.CredDelete(
                credential_target(saved), win32cred.CRED_TYPE_GENERIC, 0
            )


def smoke(app, window, theme):
    """Recette de l'application installée, sans appel réseau ni bibliothèque commerciale."""
    from PIL import Image
    from PySide6.QtWidgets import QLabel

    from .caveman import encode
    from .collection import load
    from .guide import Shot, encoded, prepare_guide
    from .plan import house
    from .print_guide import write_pdf
    from .studio import load_server
    from .tablet import write_html

    if not callable(load_server().create_model):
        raise RuntimeError("Module Studio inaccessible")
    _, mode = encode([{"reference": "3001", "quantite": 4}] * 12)
    if "indisponible" in mode:
        raise RuntimeError("Caveman absent")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        check_vault(folder)
        load(folder / "collection.sqlite3")
        book = prepare_guide(house())
        image = Image.new("RGB", (150, 100), "#005566")
        for section in book.sections:
            section.image = encoded(image, "JPEG")
        for key in book.plan.usage():
            book.icons[key] = encoded(image)
            book.colors[key[1]] = "Test"
        for i in range(1, 8):
            book.shots.append(Shot("Test", 0, 1))
            for prefix in ("etape", "ajouts"):
                image.save(folder / f"{prefix}-{i:02}.png")
        write_pdf(book, folder, lambda _: None)
        write_html(book, folder, lambda _: None)
    window.show()
    app.processEvents()
    if window.image.isNull() or window.stock.total() != 21:
        raise ValueError("Exemple incomplet")
    font = window.support.fontMetrics()
    if not all(
        font.inFont(c) for c in "Référence à vérifier"
    ) or font.horizontalAdvance("iii") >= font.horizontalAdvance("WWW"):
        raise ValueError("Police de l’interface indisponible ou illisible")
    if not window.grab().save(str(DATA / f"atelier-{theme}.png")):
        raise OSError("Capture de recette impossible")
    from .support import Support

    support = Support(window, DATA)
    support.show()
    app.processEvents()
    if not support.grab().save(str(DATA / f"atelier-assistance-{theme}.png")):
        raise OSError("Capture de l’assistance impossible")
    support.close()
    alert = QMessageBox(window)
    alert.setOption(QMessageBox.Option.DontUseNativeDialog)
    alert.setText("Référence de pièce à vérifier")
    alert.show()
    app.processEvents()
    if not alert.grab().save(str(DATA / f"atelier-message-{theme}.png")):
        raise OSError("Capture du message impossible")
    # Mesurer les pixels du libellé, sans inclure le cadre ni le bouton OK.
    text = next(
        label for label in alert.findChildren(QLabel) if label.text() == alert.text()
    )
    region = alert.grab(text.geometry()).toImage()
    levels = [
        region.pixelColor(x, y).lightness()
        for x in range(region.width())
        for y in range(region.height())
    ]
    if not levels or max(levels) - min(levels) < 120:
        raise ValueError("Contraste insuffisant du texte de l’alerte")
    alert.close()
    window.close()


def main():
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Astra")
    test = sys.argv[1:] in (["--test-light"], ["--test-dark"])
    try:
        if FROZEN:
            DATA.mkdir(exist_ok=True, parents=True)
            lock = QLockFile(str(DATA / "session.lock"))
            if not lock.tryLock(0):
                raise ValueError(
                    "Astra est déjà ouvert ou le dossier de données est inaccessible."
                )
            initialize(DATA)
        if test:
            theme = sys.argv[1].removeprefix("--test-")
            app.styleHints().setColorScheme(
                Qt.ColorScheme.Dark if theme == "dark" else Qt.ColorScheme.Light
            )
            # Reproduire les deux palettes quel que soit le thème du poste de test.
            from PySide6.QtGui import QColor, QPalette

            palette = app.palette()
            for role in ("Window", "Base", "Button"):
                palette.setColor(
                    getattr(QPalette.ColorRole, role),
                    QColor("#202020" if theme == "dark" else "#ffffff"),
                )
            for role in ("WindowText", "Text", "ButtonText"):
                palette.setColor(
                    getattr(QPalette.ColorRole, role),
                    QColor("#ffffff" if theme == "dark" else "#202020"),
                )
            app.setPalette(palette)
        import os

        from .gui import Window
        from .locations import studio_present
        from .maintenance import record

        window = Window()
        record(DATA, "demarrage", "ok")
        record(
            DATA,
            "studio",
            "ok" if studio_present(Path(os.environ["STUDIO_DIR"])) else "absent",
        )
        if test:
            smoke(app, window, theme)
            return 0
        window.show()
        return app.exec()
    except Exception as exc:  # noqa: BLE001 — pas de console dans la distribution
        if test:
            import traceback

            (DATA / "test-erreur.txt").write_text(
                traceback.format_exc(), encoding="utf-8"
            )
        else:
            reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            QMessageBox.critical(
                None,
                "Astra",
                f"Démarrage impossible. {reason}\nVérifiez votre installation et le dossier {DATA}.",
            )
        return 1
