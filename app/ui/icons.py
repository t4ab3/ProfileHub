"""Линейные иконки lucide (ISC, app/resources/icons) в цвете текста."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..config import resource

# Знаки профилей. Старые профили хранят эмодзи — показываем их похожей линейной иконкой.
PROFILE_ICONS = ["globe", "mic", "search", "briefcase", "house", "star", "music", "mail",
                 "shopping-cart", "gamepad-2", "chart-column", "flask-conical", "lock", "rocket",
                 "palette", "smartphone", "bot", "message-circle", "folder", "cat"]
FROM_EMOJI = dict(zip(["🌐", "🎙️", "🔍", "💼", "🏠", "⭐", "🎵", "📧", "🛒", "🎮",
                       "📊", "🧪", "🔐", "🚀", "🎨", "📱", "🤖", "💬", "📁", "🦊"], PROFILE_ICONS))


def profile_icon_name(value: str) -> str:
    return value if value in PROFILE_ICONS else FROM_EMOJI.get(value, "globe")


@lru_cache(maxsize=512)
def pixmap(name: str, color: str, size: int = 16, stroke: float = 1.5, ratio: float = 2.0) -> QPixmap:
    svg = resource(f"icons/{name}.svg").read_text("utf-8")
    svg = svg.replace("currentColor", color).replace('stroke-width="2"', f'stroke-width="{stroke}"')
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(ratio)   # чёткость на Retina
    return pm


def icon(name: str, color: str, size: int = 16) -> QIcon:
    return QIcon(pixmap(name, color, size))
