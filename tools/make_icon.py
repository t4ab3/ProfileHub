"""Рисует иконку приложения: app/resources/icon.png и icon.icns."""
import subprocess, sys, tempfile
from pathlib import Path
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPolygonF

ROOT = Path(__file__).resolve().parents[1] / "app/resources"


def draw(size):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    m = size * 0.1  # отступ как у иконок macOS
    r = QRectF(m, m, size - 2 * m, size - 2 * m)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor("#7C86FF"))
    g.setColorAt(1, QColor("#3B2C8F"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(r, r.width() * 0.225, r.width() * 0.225)
    # три «карточки-профиля» ромбами
    c, s = r.center(), r.width()
    for dx, dy, col in ((-0.17, 0.08, "#3DD68C"), (0.17, 0.08, "#FFB547"), (0, -0.12, "#FFFFFF")):
        cx, cy, h = c.x() + dx * s, c.y() + dy * s, s * 0.17
        p.setBrush(QColor(col))
        p.drawPolygon(QPolygonF([QPointF(cx, cy - h), QPointF(cx + h, cy), QPointF(cx, cy + h), QPointF(cx - h, cy)]))
    p.end()
    return img


app = QGuiApplication(sys.argv)
ROOT.mkdir(parents=True, exist_ok=True)
draw(512).save(str(ROOT / "icon.png"))
with tempfile.TemporaryDirectory() as t:
    iset = Path(t) / "icon.iconset"
    iset.mkdir()
    for n in (16, 32, 128, 256, 512):
        draw(n).save(str(iset / f"icon_{n}x{n}.png"))
        draw(n * 2).save(str(iset / f"icon_{n}x{n}@2x.png"))
    subprocess.run(["iconutil", "-c", "icns", str(iset), "-o", str(ROOT / "icon.icns")], check=True)
print("ok")
