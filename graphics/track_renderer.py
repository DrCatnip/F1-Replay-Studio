"""Native Qt replay rendering; static paths and retained moving items."""
from __future__ import annotations
from PyQt6.QtCore import QObject, pyqtSignal, Qt, QRectF
from PyQt6.QtGui import QColor, QBrush, QPainter, QPainterPath, QPen, QFont
from PyQt6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsEllipseItem, QGraphicsSimpleTextItem, QGraphicsItem, QLabel, QFrame
from graphics.camera import CameraController
from graphics.car_renderer import CarRenderer
from core.race_control import TRACK_FLAGS


class TrackView(QGraphicsView):
    driver_clicked = pyqtSignal(str, bool)
    resized = pyqtSignal()
    zoom_requested = pyqtSignal(int)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.resized.emit()

    def mousePressEvent(self, event):
        item = self.itemAt(event.position().toPoint())
        driver = item.data(0) if item is not None else None
        if driver and event.button() == Qt.MouseButton.LeftButton:
            self.driver_clicked.emit(driver, bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
        super().mousePressEvent(event)

    def wheelEvent(self, event):
        self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
        event.accept()


class TrackRenderer(QObject):
    driver_clicked = pyqtSignal(str, bool)
    zoom_changed = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self.scene = QGraphicsScene()
        self.scene.setItemIndexMethod(QGraphicsScene.ItemIndexMethod.NoIndex)
        self.view = TrackView(self.scene)
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setBackgroundBrush(QBrush(QColor("#101620")))
        self.view.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.view.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.MinimalViewportUpdate)
        self.view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.view.driver_clicked.connect(self.driver_clicked.emit)
        self.view.resized.connect(self._fit_camera)
        self.view.zoom_requested.connect(lambda direction: self.zoom_in() if direction > 0 else self.zoom_out())
        self.camera = CameraController()
        self.driver_colors = {}
        self.car_renderer = CarRenderer(self.scene)
        self.race_control = None
        self.leader_driver = ""
        self.show_labels = True
        self.reference_track = None
        self._bounds = QRectF(-5000, -5000, 10000, 10000)
        self.scene.setSceneRect(self._bounds)
        self.sc_marker = None
        self.sc_label = None
        self.sc_ring = None
        self._flag_state = None
        self._drs_items = []
        self._last_timestamp = None
        self.flag_label = QLabel(self.view.viewport())
        self.flag_label.move(12, 12)
        self.flag_label.hide()
        self.empty_label = QLabel("<b>Your next race starts here</b><br/><br/>Choose a season, Grand Prix and session above", self.view.viewport())
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet("background: transparent; color: #91a4be; font-size: 15px;")
        self._fit_camera()
        self.zoom_changed.emit(self.camera.zoom_level)

    def widget(self):
        return self.view

    def load_scene(self, reference_track, drivers, title="Session Replay"):
        self.scene.clear()
        self._drs_items = []
        self.reference_track = reference_track
        self.camera.reset()
        self.car_renderer = CarRenderer(self.scene, self.driver_colors)
        if reference_track is not None and len(reference_track.x):
            path = QPainterPath()
            path.moveTo(float(reference_track.x[0]), -float(reference_track.y[0]))
            for x, y in zip(reference_track.x[1:], reference_track.y[1:]):
                path.lineTo(float(x), -float(y))
            path.closeSubpath()
            for width, color in ((15, "#29394f"), (7, "#526781"), (1, "#9cacc1")):
                pen = QPen(QColor(color), width)
                pen.setCosmetic(True)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                item = self.scene.addPath(path, pen)
                item.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
            bounds = path.boundingRect()
            margin = max(bounds.width(), bounds.height()) * .12
            self._bounds = bounds.adjusted(-margin, -margin, margin, margin)
        self.scene.setSceneRect(self._bounds)
        for driver in drivers:
            self.car_renderer.add_driver(driver)
        self.sc_marker = QGraphicsEllipseItem(-6, -6, 12, 12)
        self.sc_marker.setBrush(QBrush(QColor("#f3cd62")))
        self.sc_marker.setPen(QPen(QColor("#101620"), 1.5))
        self.sc_marker.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.sc_marker.setZValue(12)
        self.sc_label = QGraphicsSimpleTextItem("SC (simulated)")
        self.sc_label.setBrush(QBrush(QColor("#f3cd62")))
        self.sc_label.setFont(QFont("Segoe UI", 8))
        self.sc_label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.sc_label.setZValue(12)
        self.scene.addItem(self.sc_marker)
        self.scene.addItem(self.sc_label)
        self.sc_ring = QGraphicsEllipseItem(-10, -10, 20, 20)
        self.sc_ring.setPen(QPen(QColor("#f3cd62"), 1.3))
        self.sc_ring.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self.sc_ring.setZValue(11)
        self.scene.addItem(self.sc_ring)
        self.sc_marker.hide()
        self.sc_label.hide()
        self.sc_ring.hide()
        self.empty_label.setVisible(not drivers)
        self.flag_label.show()
        self._fit_camera()
        self.zoom_changed.emit(self.camera.zoom_level)

    def render_frame(self, frame):
        if self._last_timestamp is None or not 0 <= (frame.timestamp-self._last_timestamp).total_seconds() <= 1:
            self.car_renderer._layout_key = None
        self._last_timestamp = frame.timestamp
        visible = {state.driver for state in frame.drivers}
        for driver in self.car_renderer.cars:
            self.car_renderer.cars[driver].setVisible(driver in visible)
        for state in frame.drivers:
            if state.driver not in self.car_renderer.cars:
                self.car_renderer.add_driver(state.driver)
            self.car_renderer.draw_driver(state.driver, state.x, state.y, state.selected)
        primary = next((state for state in frame.drivers if state.driver == frame.selected_driver), None)
        if self.camera.follow_driver and primary is not None:
            centre = self.view.mapToScene(self.view.viewport().rect().center())
            self.view.centerOn(centre.x() + (primary.x-centre.x()) * .2,
                               centre.y() + (-primary.y-centre.y()) * .2)
        name, color = "STATUS UNAVAILABLE", "#91a4be"
        sc = None
        if self.race_control is not None:
            code = str(self.race_control.track.at(frame.timestamp).get("Status", ""))
            name, color = TRACK_FLAGS.get(code, (name, color))
            status = self.race_control.session_status.at(frame.timestamp).get("Status")
            if status == "Aborted":
                name, color = TRACK_FLAGS["5"]
            elif status in {"Finished", "Finalised", "Ends"}:
                name, color = "CHEQUERED", "#e8edf5"
            leader = next((s for s in frame.drivers if s.driver == self.leader_driver), None)
            sc = self.race_control.safety_car_visual_at(frame.timestamp, self.reference_track, (leader.x, leader.y) if leader else None)
        if (name, color) != self._flag_state:
            self.flag_label.setText(name)
            self.flag_label.setStyleSheet(f"background: #101620; color: {color}; font-size: 11px; font-weight: 600; padding: 4px 8px;")
            self.flag_label.adjustSize()
            self._flag_state = (name, color)
        self.flag_label.move(12, 12)
        self.flag_label.raise_()
        if self.sc_marker is not None:
            self.sc_marker.setVisible(sc is not None)
            self.sc_label.setVisible(sc is not None)
            self.sc_ring.setVisible(sc is not None)
            if sc is not None:
                x, y = sc["position"]
                for item in (self.sc_marker, self.sc_label, self.sc_ring):
                    item.setOpacity(sc["opacity"])
                    item.setPos(x, -y)
                self.sc_ring.setScale(sc["pulse"])
                caption = {"deploying": "SC deploying", "on_track": "SC", "returning": "SC returning"}[sc["phase"]]
                self.sc_label.setText(caption + " (simulated)")
                self.sc_label.setToolTip("Illustrative position and animation; actual safety-car GPS and pit-lane route are unavailable")
                transform = self.view.viewportTransform()
                point = transform.map(self.sc_marker.pos())
                from PyQt6.QtCore import QPointF
                self.sc_label.setPos(transform.inverted()[0].map(QPointF(point.x()+12, point.y()-20)))
        reserved = []
        if self.sc_label is not None and self.sc_label.isVisible():
            point = self.view.viewportTransform().map(self.sc_label.pos())
            reserved.append(QRectF(point, self.sc_label.boundingRect().size()).adjusted(-3, -3, 3, 3))
        self.car_renderer.layout_labels(self.view, self.show_labels, reserved)
        if self.reference_track is None and frame.drivers:
            bounds = self.scene.itemsBoundingRect()
            if not self._bounds.contains(bounds):
                self._bounds = bounds.adjusted(-500, -500, 500, 500)
                self.scene.setSceneRect(self._bounds)
                self._fit_camera()

    def _fit_camera(self):
        self.view.fitInView(self._bounds, Qt.AspectRatioMode.KeepAspectRatio)
        self.view.scale(self.camera.zoom_level, self.camera.zoom_level)
        self.empty_label.setGeometry(self.view.viewport().rect())
        self.flag_label.move(12, 12)

    def zoom_in(self):
        self.camera.zoom_in()
        self._fit_camera()
        self.zoom_changed.emit(self.camera.zoom_level)

    def zoom_out(self):
        self.camera.zoom_out()
        self._fit_camera()
        self.zoom_changed.emit(self.camera.zoom_level)

    def reset_camera(self):
        self.camera.reset()
        self.camera.set_follow_driver(False)
        self._fit_camera()
        self.zoom_changed.emit(self.camera.zoom_level)

    def set_follow_driver(self, enabled):
        self.camera.set_follow_driver(enabled)
        if enabled:
            self.camera.zoom_level = max(2.5, self.camera.zoom_level)
            self._fit_camera()
        if not enabled:
            self._fit_camera()
        self.zoom_changed.emit(self.camera.zoom_level)

    def set_drs_segments(self, segments, caption=""):
        for item in self._drs_items:
            self.scene.removeItem(item)
        self._drs_items = []
        pen = QPen(QColor("#65d89a"), 4)
        pen.setCosmetic(True)
        for points in segments:
            path = QPainterPath()
            path.moveTo(points[0][0], -points[0][1])
            for x, y in points[1:]:
                path.lineTo(x, -y)
            item = self.scene.addPath(path, pen)
            item.setZValue(3)
            item.setToolTip(caption)
            self._drs_items.append(item)
