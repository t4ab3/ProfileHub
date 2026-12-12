"""Рисует иконку приложения: app/resources/icon.png и icon.icns."""
import subprocess, sys, tempfile
from pathlib import Path
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1] / "app/resources"


def draw(size):
    """Латунный ключ (как в логотипе окна) на графитовой плашке."""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    m = size * 0.1  # отступ как у иконок macOS
    r = QRectF(m, m, size - 2 * m, size - 2 * m)
    g = QLinearGradient(r.topLeft(), r.bottomLeft())   # лёгкий перепад тона внутри одного серого
    g.setColorAt(0, QColor("#232325"))
    g.setColorAt(1, QColor("#141415"))
    p.setPen(QPen(QColor(237, 237, 237, 24), max(1.0, size / 512)))
    p.setBrush(g)
    p.drawRoundedRect(r, r.width() * 0.225, r.width() * 0.225)
    svg = (ROOT / "icons/key-round.svg").read_text().replace("currentColor", "#d4a24c")
    if size <= 32:   # на мелких размерах линия толще, иначе ключ теряется
        svg = svg.replace('stroke-width="2"', 'stroke-width="2.4"')
    k = r.width() * 0.56
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(r.center().x() - k / 2, r.center().y() - k / 2, k, k))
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
