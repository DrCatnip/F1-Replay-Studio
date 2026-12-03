"""Retained Qt graphics items for cars and labels."""
from PyQt6.QtCore import Qt, QRectF, QPointF, QLineF
from PyQt6.QtGui import QBrush, QColor, QFont, QPen
from PyQt6.QtWidgets import QGraphicsEllipseItem, QGraphicsSimpleTextItem, QGraphicsItem, QGraphicsLineItem
from app.constants import DRIVER_COLORS
from time import monotonic


class CarRenderer:
    def __init__(self, scene, colors=None):
        self.scene = scene
        self.colors = colors or DRIVER_COLORS
        self.cars = {}
        self.labels = {}
        self.selection = {}
        self.connectors = {}
        self._label_offsets = {}
        self._layout_key = None
        self._layout_at = 0.

    def add_driver(self, driver):
        color = QColor(self.colors.get(driver, "#98a2b3"))
        if not color.isValid():
            color = QColor("#98a2b3")
        marker = QGraphicsEllipseItem(-4, -4, 8, 8)
        marker.setBrush(QBrush(color))
        marker.setPen(QPen(QColor("#101620"), 1.2))
        marker.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        marker.setZValue(5)
        marker.setData(0, driver)
        marker.setToolTip(driver)
        label = QGraphicsSimpleTextItem(driver)
        label.setBrush(QBrush(color.lighter(125)))
        label.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        label.setCacheMode(QGraphicsItem.CacheMode.DeviceCoordinateCache)
        label.setZValue(6)
        label.setData(0, driver)
        self.scene.addItem(marker)
        self.scene.addItem(label)
        connector = QGraphicsLineItem()
        pen = QPen(QColor("#62748c"), .7)
        pen.setCosmetic(True)
        connector.setPen(pen)
        connector.setZValue(4)
        self.scene.addItem(connector)
        self.connectors[driver] = connector
        self.cars[driver], self.labels[driver] = marker, label

    def draw_driver(self, driver, x, y, selected=False):
        marker, label = self.cars[driver], self.labels[driver]
        marker.setPos(x, -y)
        if self.selection.get(driver) != selected:
            size = 12 if selected else 8
            marker.setRect(-size/2, -size/2, size, size)
            marker.setPen(QPen(QColor("#f4f7fd" if selected else "#101620"), 1.5))
            marker.setZValue(9 if selected else 5)
            label.setFont(QFont("Segoe UI", 9 if selected else 8, QFont.Weight.DemiBold))
            label.setZValue(10 if selected else 6)
            self.selection[driver] = selected

    def layout_labels(self, view, show_names=True, reserved=()):
        """Place labels in viewport pixels, preserving focused cars in dense packs."""
        transform = view.viewportTransform()
        inverse, valid = transform.inverted()
        if not valid:
            return
        viewport = QRectF(view.viewport().rect()).adjusted(4, 4, -4, -4)
        points = {driver: transform.map(marker.pos()) for driver, marker in self.cars.items() if marker.isVisible()}
        key = (tuple(points), tuple(driver for driver in points if self.selection.get(driver)), show_names,
               round(transform.m11(), 6), round(transform.m22(), 6), viewport.width(), viewport.height())
        now = monotonic()
        if key == self._layout_key and now - self._layout_at < .12:
            # Keep screen-space offsets attached to moving cars between layout passes.
            for driver, label in self.labels.items():
                point, offset = points.get(driver), self._label_offsets.get(driver)
                visible = point is not None and offset is not None and viewport.contains(point)
                label.setVisible(visible)
                connector = self.connectors[driver]
                connector.setVisible(visible)
                if visible:
                    label.setPos(inverse.map(point + QPointF(offset[0], offset[1])))
                    connector.setLine(QLineF(self.cars[driver].pos(), inverse.map(point + QPointF(offset[2], offset[3]))))
            return
        self._layout_key, self._layout_at = key, now
        self._label_offsets = {}
        obstacles = [QRectF(point.x()-7, point.y()-7, 14, 14) for point in points.values()]
        occupied = list(reserved)
        # Selected labels get the first available slots; stable ordering avoids flicker.
        ordered = sorted(self.cars, key=lambda driver: (not self.selection.get(driver, False), driver))
        for driver in ordered:
            label, connector = self.labels[driver], self.connectors[driver]
            connector.hide()
            point = points.get(driver)
            if point is None or not viewport.contains(point) or not (show_names or self.selection.get(driver)):
                label.hide()
                continue
            size = label.boundingRect()
            width, height = size.width()+4, size.height()+2
            offsets = ((10, -height-3), (10, 3), (-width-10, -height-3), (-width-10, 3),
                       (-width/2, -height-12), (-width/2, 12), (22, -height/2), (-width-22, -height/2),
                       (10, -height-28), (10, 28), (-width-10, -height-28), (-width-10, 28))
            chosen = None
            for dx, dy in offsets:
                rectangle = QRectF(point.x()+dx, point.y()+dy, width, height)
                if (viewport.contains(rectangle) and not any(rectangle.intersects(other) for other in occupied)
                        and not any(rectangle.intersects(other) for other in obstacles)):
                    chosen = rectangle
                    break
            if chosen is None and self.selection.get(driver):
                chosen = QRectF(min(max(point.x()+10, viewport.left()), viewport.right()-width),
                                min(max(point.y()-height-3, viewport.top()), viewport.bottom()-height), width, height)
            label.setVisible(chosen is not None)
            if chosen is not None:
                occupied.append(chosen)
                label.setPos(inverse.map(chosen.topLeft()))
                nearest = QPointF(min(max(point.x(), chosen.left()), chosen.right()),
                                  min(max(point.y(), chosen.top()), chosen.bottom()))
                connector.setLine(QLineF(inverse.map(point), inverse.map(nearest)))
                connector.show()
                self._label_offsets[driver] = (chosen.left()-point.x(), chosen.top()-point.y(),
                                               nearest.x()-point.x(), nearest.y()-point.y())
