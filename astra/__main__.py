"""Point d’entrée Windows, appelé par Lancer.cmd."""

import sys

from PySide6.QtWidgets import QApplication

from .gui import Window

app = QApplication(sys.argv)
window = Window()
window.show()
sys.exit(app.exec())
