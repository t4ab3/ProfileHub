"""Темы ProfileHub: графит и латунь (QSS).

Направление: связка ключей с бирками. Поверхности нейтральные, цвет несут бирки профилей,
шкала кредитов и лампа запущенного профиля. Акцент — латунь, только для главного действия."""
from string import Template

# Цвета бирок — содержимое профилей, хранятся в базе, поэтому значения прежние.
PROFILE_COLORS = ["#6E7BFF", "#3DD68C", "#FF6B6B", "#FFB547", "#4CC9F0",
                  "#C77DFF", "#FF8FAB", "#2EC4B6", "#F4A261", "#94A3B8"]

PALETTES = {
    "dark": dict(side="#0f0f10", bg="#141415", card="#19191b", raised="#232325",
                 line="rgba(237,237,237,0.08)", line_hover="rgba(237,237,237,0.16)",
                 text="#ededed", secondary="#a1a1a6", muted="#85858b",
                 accent="#d4a24c", accent_hover="#deb062", on_accent="#1a1407",
                 green="#4cc38a", danger="#e5484d", warn="#d4a24c"),
    "light": dict(side="#f4f4f5", bg="#fafafa", card="#ffffff", raised="#ececee",
                  line="rgba(23,23,23,0.08)", line_hover="rgba(23,23,23,0.18)",
                  text="#171717", secondary="#525252", muted="#737373",
                  accent="#d4a24c", accent_hover="#c8963f", on_accent="#1a1407",
                  green="#16a34a", danger="#dc2626", warn="#a16207"),
}

MONO = "Menlo"

QSS = Template("""
* { color: $text; font-size: 13px; }
QMainWindow, #Content, QDialog, #Page { background: $bg; }
QScrollArea, #Scroll > QWidget > QWidget { background: transparent; border: none; }
QToolTip { background: $raised; color: $text; border: 1px solid $line; padding: 4px 8px; }

/* боковая панель */
#Sidebar { background: $side; border-right: 1px solid $line; }
#Logo { font-size: 16px; font-weight: 600; }
#SideList { background: transparent; border: none; outline: 0; }
#SideList::item { height: 32px; padding: 0 8px; margin: 2px 8px; border-radius: 8px; color: $secondary; }
#SideList::item:hover { background: $raised; color: $text; }
#SideList::item:selected { background: $raised; color: $text; }
#SideList::item:disabled { height: 20px; padding: 20px 8px 4px 8px; color: $muted; font-size: 12px;
                           background: transparent; }

/* заголовки и текст */
#Title { font-size: 24px; font-weight: 500; }
#Section { font-size: 15px; font-weight: 500; padding-top: 16px; }
#Muted { color: $muted; }
#Empty { color: $muted; font-size: 14px; }

/* поля и кнопки */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background: $raised; border: 1px solid $line; border-radius: 8px; padding: 6px 12px;
    selection-background-color: $accent; selection-color: $on_accent;
}
QLineEdit:focus, QComboBox:focus { border: 1px solid $accent; }
QComboBox::drop-down { border: none; width: 20px; }
QComboBox QAbstractItemView { background: $card; border: 1px solid $line; selection-background-color: $raised; }
QPushButton { background: $raised; border: 1px solid $line; border-radius: 8px; padding: 6px 12px; }
QPushButton:hover { border-color: $line_hover; }
QPushButton:pressed { background: $card; }
QPushButton:focus { border-color: $accent; }
QPushButton:disabled { color: $muted; }
QPushButton#Primary { background: $accent; border: 1px solid $accent; color: $on_accent; font-weight: 500; }
QPushButton#Primary:hover { background: $accent_hover; border-color: $accent_hover; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 4px; }
QToolButton:hover { background: $raised; }
QToolButton:checked { background: $raised; border-color: $line; }
QToolButton::menu-indicator { image: none; }
QCheckBox { spacing: 8px; }

/* карточка профиля */
#Card { background: $card; border: 1px solid $line; border-radius: 12px; }
#Card:hover { border-color: $line_hover; }
#CardName { font-size: 14px; font-weight: 500; }
#Email { color: $secondary; }
#Description { color: $secondary; }
#Chip { background: $raised; border-radius: 4px; padding: 2px 6px; color: $secondary; font-size: 12px; }
#Status { color: $muted; font-size: 12px; }
#LampOff { background: transparent; border: 1px solid $muted; border-radius: 4px; }
#LampOn { background: $green; border: 1px solid $green; border-radius: 4px; }
#ServiceName { color: $secondary; font-size: 12px; }
#Figure { font-size: 12px; font-weight: 500; color: $text; }
#FigureLow { font-size: 12px; font-weight: 500; color: $danger; }
#ServiceNote { color: $muted; font-size: 12px; }
#ServiceError { color: $danger; font-size: 12px; }
QProgressBar { background: $raised; border: none; border-radius: 2px; max-height: 4px; min-height: 4px; }
QProgressBar#Gauge::chunk { background: $green; border-radius: 2px; }
QProgressBar#GaugeWarn::chunk { background: $warn; border-radius: 2px; }
QProgressBar#GaugeLow::chunk { background: $danger; border-radius: 2px; }

/* меню и прокрутка */
QMenu { background: $card; border: 1px solid $line; border-radius: 10px; padding: 4px; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 6px; }
QMenu::item:selected { background: $raised; }
QMenu::separator { height: 1px; background: $line; margin: 4px 8px; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; }
QScrollBar::handle:vertical { background: $raised; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { height: 0; background: none; }

/* окно профиля */
#Swatch { border-radius: 12px; border: 2px solid transparent; }
#Swatch:checked { border: 2px solid $text; }
#IconBtn { border-radius: 8px; padding: 0; }
#IconBtn:checked { background: $raised; border: 1px solid $accent; }
""")


_current = {"theme": "dark"}


def palette(theme: str | None = None) -> dict:
    return PALETTES.get(theme or _current["theme"], PALETTES["dark"])


def color(role: str) -> str:
    """Цвет роли текущей темы — для иконок, которые рисуются не через QSS."""
    return palette()[role]


def stylesheet(theme: str) -> str:
    _current["theme"] = theme
    return QSS.substitute(palette(theme), mono=MONO)
