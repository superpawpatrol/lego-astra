"""Surface de l'atelier. La sélection suit les pixels visibles de la dernière image."""

import numpy as np
from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .scene import Camera, Frame
from .viewport import Renderer, Software


class Canvas(QWidget):
    picked = Signal(object)
    status = Signal(str)

    def __init__(self, scene):
        super().__init__()
        self.setMinimumSize(400, 280)
        self.setAccessibleName("Maquette 3D")
        self.camera = Camera()
        self.scene = scene
        self.step = len(scene.plan.steps)
        self.selected = set()
        self.explode = self.drop = 0.0
        self.transparent = self.isolate = self.highlight = False
        self.diagnose = True
        self.cut = None
        self.image = self.ids = self.anchor = self.box = None
        self.engine = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def close_engine(self):
        if self.engine:
            self.engine.close()
            self.engine = None

    def redraw(self):
        self.image = None
        self.update()

    def home(self, az=34, el=26):
        self.camera.home()
        self.camera.az = az
        self.camera.el = el
        self.redraw()

    def zoom(self, factor):
        self.camera.magnify(factor, np.zeros(2))
        self.redraw()

    def render_image(self):
        w, h = self.width(), self.height()
        frame = Frame(
            self.scene,
            self.camera,
            self.step,
            (w, h),
            self.selected,
            self.explode,
            self.drop,
            self.highlight,
            self.diagnose,
            self.isolate,
            self.cut,
        )
        try:
            if self.engine is None:
                self.engine = Renderer()
            raw, self.ids = self.engine.draw(frame, self.transparent)
        except Exception:  # noqa: BLE001 — pilote absent ou contexte perdu
            if isinstance(self.engine, Software):
                raise
            self.close_engine()
            self.engine = Software()
            raw, self.ids = self.engine.draw(frame, self.transparent)
        self.image = QImage(raw, w, h, 4 * w, QImage.Format.Format_RGBA8888).copy()
        self.status.emit(self.engine.name)

    def paintEvent(self, event):
        if self.image is None or self.image.size() != self.size():
            try:
                self.render_image()
            except Exception as exc:  # noqa: BLE001 — ne pas propager dans la boucle Qt
                self.ids = None
                self.image = QImage(self.size(), QImage.Format.Format_RGB32)
                self.image.fill(QColor("#eef3f6"))
                self.status.emit("Erreur de rendu")
                p = QPainter(self.image)
                p.drawText(
                    self.rect().adjusted(20, 20, -20, -20),
                    Qt.TextFlag.TextWordWrap,
                    f"Rendu impossible. {str(exc)[:240]}",
                )
                p.end()
        p = QPainter(self)
        p.drawImage(0, 0, self.image)
        if self.box is not None:
            p.setPen(QPen(QColor("#00796c"), 2))
            p.setBrush(QColor(0, 164, 146, 45))
            p.drawRect(self.box)
        p.end()

    def mousePressEvent(self, event):
        if event.button() not in (
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.RightButton,
        ):
            return
        self.anchor = self.last = event.position().toPoint()
        self.panning = event.button() == Qt.MouseButton.RightButton
        self.region = not self.panning and bool(
            event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        )
        self.add = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        self.drag = False
        self.setCursor(
            Qt.CursorShape.CrossCursor
            if self.region
            else Qt.CursorShape.ClosedHandCursor
        )

    def mouseMoveEvent(self, event):
        if self.anchor is None:
            return
        point = event.position().toPoint()
        if not self.drag and (point - self.anchor).manhattanLength() < 4:
            return
        self.drag = True
        diff = point - self.last
        self.last = point
        if self.region:
            self.box = QRect(self.anchor, point).normalized().intersected(self.rect())
            self.update()
            return
        if self.panning:
            self.camera.pan += [diff.x(), diff.y()]
        else:
            self.camera.az = (self.camera.az + diff.x() * 0.55) % 360
            self.camera.el = max(-90, min(90, self.camera.el - diff.y() * 0.55))
        self.redraw()

    def mouseReleaseEvent(self, event):
        if self.anchor is None:
            return
        self.mouseMoveEvent(event)
        self.anchor = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if self.ids is not None and not self.panning and (self.region or not self.drag):
            point = event.position().toPoint()
            area = (
                self.box
                if self.box is not None
                else QRect(point, point).intersected(self.rect())
            )
            found = set(
                map(
                    int,
                    np.unique(
                        self.ids[
                            area.top() : area.bottom() + 1,
                            area.left() : area.right() + 1,
                        ]
                    ),
                )
            ) - {0}
            if self.add:
                found = self.selected | found if self.region else self.selected ^ found
            self.picked.emit(found)
        self.box = None
        self.update()

    def wheelEvent(self, event):
        point = event.position()
        self.camera.magnify(
            1.18 ** (event.angleDelta().y() / 120),
            np.array([point.x() - self.width() / 2, point.y() - self.height() / 2]),
        )
        self.redraw()
        event.accept()
