"""Карточка профиля (плитка или строка списка) и раскладка плиток с переносом."""
import time
from urllib.parse import urlparse

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

from ..models import Profile, Service


def sites(p: Profile) -> list[str]:
    return [s.strip() for s in p.site.split(",") if s.strip()]


def domain(url: str) -> str:
    host = urlparse(url if "://" in url else "https://" + url).netloc or url
    return host.removeprefix("www.")


def ago(ts: float | None) -> str:
    if not ts:
        return "ещё не запускался"
    d = time.time() - ts
    if d < 60:
        return "только что"
    if d < 3600:
        return f"{int(d // 60)} мин назад"
    if d < 86400:
        return f"{int(d // 3600)} ч назад"
    if d < 7 * 86400:
        return f"{int(d // 86400)} дн назад"
    return time.strftime("%d.%m.%Y", time.localtime(ts))


def num(n: int) -> str:
    return f"{n:,}".replace(",", "\u202f")   # 10 000 с узким пробелом


def service_text(sv: Service) -> tuple[str, str]:
    """(текст остатка, objectName для цвета)."""
    if sv.left is not None:
        low = sv.quota and sv.left / sv.quota < 0.1
        text = f"{num(sv.left)} из {num(sv.quota)}"
        if sv.error:
            text += " (устарело)"
        return text, "CreditsLow" if low else "CreditsOk"
    if sv.error:
        return sv.error, "CreditsLow"
    if sv.note:
        return sv.note, "Muted"
    return ("проверяю…" if sv.kind != "custom" else ""), "Muted"


class Avatar(QLabel):
    def __init__(self, p: Profile, size: int):
        super().__init__(p.icon)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        r, g, b = (int(p.color[i:i + 2], 16) for i in (1, 3, 5))   # Qt читает #RRGGBBAA как #AARRGGBB
        self.setStyleSheet(f"background: rgba({r},{g},{b},0.2); border: 1px solid rgba({r},{g},{b},0.55);"
                           f"border-radius: {size // 4}px; font-size: {int(size * 0.5)}px;")


class ProfileCard(QFrame):
    launch = Signal(object)      # Profile
    stop = Signal(object)
    menu_requested = Signal(object, QPoint)

    def __init__(self, p: Profile, running: bool, mode: str = "grid", services: list[Service] = ()):
        super().__init__()
        self.profile = p
        self.setObjectName("Card")
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(p.description or "")
        self.status = QLabel()
        self.button = QPushButton()
        self.button.clicked.connect(self._on_button)
        more = QToolButton()
        more.setText("•••")
        more.setToolTip("Действия")
        more.clicked.connect(lambda: self.menu_requested.emit(p, more.mapToGlobal(more.rect().bottomLeft())))

        name = QLabel(("★ " if p.favorite else "") + p.name)
        name.setObjectName("CardName")
        email = QLabel(p.email or "—")
        email.setObjectName("Muted")
        chips = QHBoxLayout()
        chips.setSpacing(4)
        for s in sites(p)[:3]:
            c = QLabel(domain(s))
            c.setObjectName("Chip")
            c.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            chips.addWidget(c, 0, Qt.AlignVCenter)
        chips.addStretch()

        svc_rows = []
        for sv in services:
            text, kind = service_text(sv)
            n = QLabel(sv.name)
            n.setObjectName("ServiceName")
            v = QLabel(text)
            v.setObjectName(kind)
            tip = [sv.note] if sv.note else []
            if sv.reset_at:
                tip.append("кредиты обновятся " + time.strftime("%d.%m.%Y", time.localtime(sv.reset_at)))
            if sv.checked_at:
                tip.append("проверено " + ago(sv.checked_at))
            v.setToolTip("\n".join(tip))
            svc_rows.append((n, v))

        if mode == "grid":
            self.setFixedSize(272, 176 + 22 * len(svc_rows))
            top = QHBoxLayout()
            top.setSpacing(12)
            top.addWidget(Avatar(p, 44))
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addWidget(name)
            col.addWidget(email)
            top.addLayout(col, 1)
            bottom = QHBoxLayout()
            bottom.addWidget(self.button)
            bottom.addStretch()
            bottom.addWidget(more)
            lay = QVBoxLayout(self)
            lay.setContentsMargins(16, 14, 12, 12)
            lay.addLayout(top)
            lay.addLayout(chips)
            lay.addWidget(self.status)
            for n, v in svc_rows:
                row = QHBoxLayout()
                row.addWidget(n)
                row.addStretch()
                row.addWidget(v)
                v.setMaximumWidth(170)
                lay.addLayout(row)
            lay.addStretch()
            lay.addLayout(bottom)
            for w in (name, email):
                w.setMaximumWidth(180)
        else:
            self.setFixedHeight(62)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            lay = QHBoxLayout(self)
            lay.setContentsMargins(12, 8, 12, 8)
            lay.setSpacing(12)
            lay.addWidget(Avatar(p, 38))
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(name)
            col.addWidget(email)
            lay.addLayout(col, 3)
            lay.addLayout(chips, 3)
            if svc_rows:
                col2 = QVBoxLayout()
                col2.setSpacing(0)
                for n, v in svc_rows[:2]:   # в строке списка помещаются два сервиса
                    r = QHBoxLayout()
                    r.setSpacing(6)
                    r.addWidget(n)
                    r.addWidget(v)
                    r.addStretch()
                    col2.addLayout(r)
                lay.addLayout(col2, 3)
            lay.addWidget(self.status, 2)
            lay.addWidget(self.button)
            lay.addWidget(more)
        self.set_running(running)

    def set_running(self, running: bool):
        self.running = running
        when = ago(self.profile.last_launched)
        self.status.setText(f"● Запущен · {when}" if running else f"○ Остановлен · {when}")
        self.status.setObjectName("StatusOn" if running else "Status")
        self.status.style().polish(self.status)
        self.button.setText("Закрыть" if running else "▶  Запустить")
        self.button.setObjectName("" if running else "Primary")
        self.button.style().polish(self.button)

    def _on_button(self):
        (self.stop if self.running else self.launch).emit(self.profile)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.launch.emit(self.profile)

    def contextMenuEvent(self, e):
        self.menu_requested.emit(self.profile, e.globalPos())


class FlowLayout(QLayout):
    """Плитки по строкам с переносом (классический пример из документации Qt)."""

    def __init__(self, parent=None, spacing=14):
        super().__init__(parent)
        self.items = []
        self.setSpacing(spacing)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientations()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self.items:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do(self, rect, test):
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h, sp = r.x(), r.y(), 0, self.spacing()
        for it in self.items:
            w = it.sizeHint()
            if x + w.width() > r.right() + 1 and line_h > 0:
                x, y, line_h = r.x(), y + line_h + sp, 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), w))
            x += w.width() + sp
            line_h = max(line_h, w.height())
        return y + line_h - rect.y() + m.bottom()


def clear_layout(layout: QLayout):
    while layout.count():
        it = layout.takeAt(0)
        if w := it.widget():
            w.hide()
            w.deleteLater()


class FadeIn:
    """Плавное появление виджета."""

    def __init__(self, w: QWidget, ms=180):
        from PySide6.QtCore import QPropertyAnimation
        from PySide6.QtWidgets import QGraphicsOpacityEffect
        eff = QGraphicsOpacityEffect(w)
        w.setGraphicsEffect(eff)
        self.anim = QPropertyAnimation(eff, b"opacity", w)
        self.anim.setDuration(ms)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.finished.connect(lambda: w.setGraphicsEffect(None))  # эффект мешает чёткости текста
        self.anim.start()
