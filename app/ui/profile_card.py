"""Карточка профиля (плитка или строка списка) и раскладка плиток с переносом."""
import time
from urllib.parse import urlparse

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLayout, QProgressBar, QPushButton,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ..models import COLOR, Profile, Service
from .icons import icon, pixmap, profile_icon_name
from .theme import color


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
    """(текст справа от названия сервиса, objectName для цвета)."""
    if sv.left is not None:
        text = f"{num(sv.left)} из {num(sv.quota)}"
        if sv.error:
            text += " · устарело"
        return text, "FigureLow" if gauge_level(sv) == "GaugeLow" else "Figure"
    if sv.error:
        return sv.error, "ServiceError"
    if sv.note:
        return sv.note, "ServiceNote"
    return ("проверяю…" if sv.kind != "custom" else ""), "ServiceNote"


def gauge_level(sv: Service) -> str:
    share = sv.left / sv.quota if sv.quota else 0
    return "GaugeLow" if share < 0.1 else "GaugeWarn" if share < 0.25 else "Gauge"


class Tag(QLabel):
    """Бирка профиля: его цвет и линейный знак."""
    def __init__(self, p: Profile, size: int):
        super().__init__()
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignCenter)
        c = p.color if COLOR.fullmatch(p.color or "") else Profile.color   # цвет попадает в SVG и стиль
        r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))   # Qt читает #RRGGBBAA как #AARRGGBB
        self.setStyleSheet(f"background: rgba({r},{g},{b},0.16); border-radius: {size // 4}px;")
        side = size // 2
        self.setPixmap(pixmap(profile_icon_name(p.icon), c, side, 1.75))


class ElidedLabel(QLabel):
    """До lines строк; что не влезло — обрезается многоточием, целиком видно в подсказке."""
    def __init__(self, text: str, lines: int = 1):
        super().__init__(text)
        self.full, self.lines = text, lines
        self.setToolTip(text)
        self.setWordWrap(lines > 1)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)

    def needed_lines(self, width: int) -> int:
        fm = self.fontMetrics()
        r = fm.boundingRect(0, 0, width, 10 ** 4, Qt.TextWordWrap, self.full)
        return max(1, min(self.lines, round(r.height() / fm.lineSpacing())))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        fm, w = self.fontMetrics(), self.width()
        if self.lines == 1:
            self.setText(fm.elidedText(self.full, Qt.ElideRight, w))
            return
        text = self.full
        while text and self.needed_lines_for(text, w) > self.lines:
            text = text[:-1]
        self.setText(text if text == self.full else text.rstrip()[:-1] + "…")

    def needed_lines_for(self, text: str, width: int) -> int:
        fm = self.fontMetrics()
        return round(fm.boundingRect(0, 0, width, 10 ** 4, Qt.TextWordWrap, text).height() / fm.lineSpacing())


class Lamp(QFrame):
    """Лампа состояния: горит, пока профиль открыт в Chrome."""
    def __init__(self):
        super().__init__()
        self.setFixedSize(8, 8)

    def set_on(self, on: bool):
        self.setObjectName("LampOn" if on else "LampOff")
        self.style().polish(self)


class ProfileCard(QFrame):
    launch = Signal(object)      # Profile
    stop = Signal(object)
    menu_requested = Signal(object, QPoint)
    edit = Signal(object)        # клик по карточке мимо кнопок

    def __init__(self, p: Profile, running: bool, mode: str = "grid", services: list[Service] = ()):
        super().__init__()
        self.profile = p
        self.setObjectName("Card")
        self.setCursor(Qt.PointingHandCursor)
        self.lamp = Lamp()
        self.status = QLabel()
        self.status.setObjectName("Status")
        status = QHBoxLayout()
        status.setSpacing(8)
        status.addWidget(self.lamp, 0, Qt.AlignVCenter)
        status.addWidget(self.status, 1)
        self.button = QPushButton()
        self.button.setFixedHeight(32)
        self.button.setIconSize(QSize(14, 14))
        self.button.clicked.connect(self._on_button)
        more = QToolButton()
        more.setFixedSize(32, 32)
        more.setIcon(icon("ellipsis", color("secondary")))
        more.setToolTip("Действия")
        more.clicked.connect(lambda: self.menu_requested.emit(p, more.mapToGlobal(more.rect().bottomLeft())))

        name = QLabel(p.name)
        name.setObjectName("CardName")
        title = QHBoxLayout()
        title.setSpacing(4)
        title.addWidget(name)
        if p.favorite:
            star = QLabel()
            star.setPixmap(pixmap("star", color("accent"), 12))
            star.setToolTip("В избранном")
            title.addWidget(star)
        title.addStretch()
        email = QLabel(p.email or "без почты")
        email.setObjectName("Email" if p.email else "Status")
        desc = ElidedLabel(" ".join(p.description.split()), 2 if mode == "grid" else 1) \
            if p.description.strip() else None
        desc_h = 0
        if desc:
            desc.setObjectName("Description")
            if mode == "grid":   # ширина текста в плитке: 280 − поля 20 и 16
                desc_h = desc.needed_lines(244) * desc.fontMetrics().lineSpacing()
                desc.setFixedHeight(desc_h)
        chips = QHBoxLayout()
        chips.setSpacing(4)
        for s in sites(p)[:3]:
            c = QLabel(domain(s))
            c.setObjectName("Chip")
            c.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            chips.addWidget(c, 0, Qt.AlignVCenter)
        chips.addStretch()

        svc_rows = []    # (название, значение, шкала или None)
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
            bar = None
            if sv.left is not None and sv.quota:
                bar = QProgressBar()
                bar.setObjectName(gauge_level(sv))
                bar.setTextVisible(False)
                bar.setRange(0, sv.quota)
                bar.setValue(max(0, min(sv.left, sv.quota)))
            svc_rows.append((n, v, bar))

        if mode == "grid":
            # Высота по содержимому, чтобы не было пустой полосы: 20 + бирка 40 + 16 + статус 16
            # + сервисы + 16 + кнопка 32 + 16; сайты +28.
            h = 156 + (28 if sites(p) else 0) + (12 + desc_h if desc else 0)
            h += sum(16 + (12 if bar else 0) + 12 for _, _, bar in svc_rows)
            self.setFixedSize(280, h)
            top = QHBoxLayout()
            top.setSpacing(12)
            top.addWidget(Tag(p, 40))
            col = QVBoxLayout()
            col.setSpacing(4)
            col.addLayout(title)
            col.addWidget(email)
            top.addLayout(col, 1)
            bottom = QHBoxLayout()
            bottom.setSpacing(8)
            bottom.addWidget(self.button)
            bottom.addStretch()
            bottom.addWidget(more)
            lay = QVBoxLayout(self)
            lay.setContentsMargins(20, 20, 16, 16)
            lay.setSpacing(0)
            lay.addLayout(top)
            if desc:
                lay.addSpacing(12)
                lay.addWidget(desc)
            if sites(p):
                lay.addSpacing(12)
                lay.addLayout(chips)
            lay.addSpacing(16)
            lay.addLayout(status)
            for n, v, bar in svc_rows:
                lay.addSpacing(12)
                row = QHBoxLayout()
                row.setSpacing(8)
                row.addWidget(n)
                row.addStretch()
                row.addWidget(v)
                v.setMaximumWidth(168)
                lay.addLayout(row)
                if bar:
                    lay.addSpacing(8)
                    lay.addWidget(bar)
            lay.addStretch()
            lay.addLayout(bottom)
            for w in (name, email):
                w.setMaximumWidth(176)
        else:
            self.setFixedHeight(64)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            lay = QHBoxLayout(self)
            lay.setContentsMargins(12, 12, 12, 12)
            lay.setSpacing(12)
            lay.addWidget(Tag(p, 40))
            col = QVBoxLayout()
            col.setSpacing(2)
            col.addLayout(title)
            col.addWidget(email)
            lay.addLayout(col, 3)
            if desc:
                lay.addWidget(desc, 3)
            lay.addLayout(chips, 3)
            if svc_rows:
                col2 = QVBoxLayout()
                col2.setSpacing(2)
                for n, v, _ in svc_rows[:2]:   # в строке списка помещаются два сервиса
                    r = QHBoxLayout()
                    r.setSpacing(8)
                    r.addWidget(n)
                    r.addWidget(v)
                    r.addStretch()
                    col2.addLayout(r)
                lay.addLayout(col2, 3)
            lay.addLayout(status, 2)
            lay.addWidget(self.button)
            lay.addWidget(more)
        for w in self.findChildren(QLabel):   # текст из базы показываем как есть, без разбора HTML
            w.setTextFormat(Qt.PlainText)
        self.set_running(running)

    def set_running(self, running: bool):
        self.running = running
        when = ago(self.profile.last_launched)
        self.lamp.set_on(running)
        self.status.setText(f"Открыт · {when}" if running else when[:1].upper() + when[1:])
        self.button.setText("Закрыть" if running else "Запустить")
        self.button.setIcon(icon("square" if running else "play", color("secondary"), 14))

    def _on_button(self):
        (self.stop if self.running else self.launch).emit(self.profile)

    def mouseReleaseEvent(self, e):
        # кнопки забирают клик себе, сюда доходит только клик по самой карточке
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.edit.emit(self.profile)

    def contextMenuEvent(self, e):
        self.menu_requested.emit(self.profile, e.globalPos())


class FlowLayout(QLayout):
    """Плитки по строкам с переносом (классический пример из документации Qt)."""

    def __init__(self, parent=None, spacing=16):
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
