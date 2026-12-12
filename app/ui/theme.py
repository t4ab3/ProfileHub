"""Тёмная и светлая темы (QSS)."""
from string import Template

PROFILE_COLORS = ["#6E7BFF", "#3DD68C", "#FF6B6B", "#FFB547", "#4CC9F0",
                  "#C77DFF", "#FF8FAB", "#2EC4B6", "#F4A261", "#94A3B8"]
PROFILE_ICONS = ["🌐", "🎙️", "🔍", "💼", "🏠", "⭐", "🎵", "📧", "🛒", "🎮",
                 "📊", "🧪", "🔐", "🚀", "🎨", "📱", "🤖", "💬", "📁", "🦊"]

PALETTES = {
    "dark": dict(bg="#101114", side="#0B0C0E", card="#17181C", card_hover="#1D1F24",
                 border="#25272D", border_hover="#3A3D46", text="#E8E9ED", muted="#8B8F9A",
                 input="#1A1B20", accent="#6E7BFF", accent_hover="#8290FF", chip="#22242A",
                 sel="#1C1E25", danger="#FF6B6B", green="#3DD68C"),
    "light": dict(bg="#F7F7F9", side="#EEEEF2", card="#FFFFFF", card_hover="#FBFBFD",
                  border="#E2E3E8", border_hover="#C9CBD3", text="#16171B", muted="#6B6F7A",
                  input="#FFFFFF", accent="#5865F2", accent_hover="#6E7BFF", chip="#F0F1F4",
                  sel="#E3E5EE", danger="#E5484D", green="#1FA463"),
}

QSS = Template("""
* { color: $text; font-size: 13px; }
QMainWindow, #Content, QDialog, #Page { background: $bg; }
QScrollArea, #Scroll > QWidget > QWidget { background: transparent; border: none; }
#Sidebar { background: $side; border-right: 1px solid $border; }
#Logo { font-size: 17px; font-weight: 700; padding: 18px 16px 10px 16px; }
#SideList { background: transparent; border: none; outline: 0; }
#SideList::item { padding: 7px 10px; margin: 1px 8px; border-radius: 7px; color: $muted; }
#SideList::item:hover { background: $sel; color: $text; }
#SideList::item:selected { background: $sel; color: $text; }
#SideList::item:disabled { color: $muted; font-size: 11px; font-weight: 600; padding-top: 14px; background: transparent; }
#Title { font-size: 20px; font-weight: 700; }
#Muted, QLabel[muted="true"] { color: $muted; }
#Section { font-size: 15px; font-weight: 600; padding-top: 10px; }
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {
    background: $input; border: 1px solid $border; border-radius: 8px; padding: 6px 10px;
    selection-background-color: $accent;
}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border: 1px solid $accent; }
QComboBox::drop-down { border: none; width: 18px; }
QComboBox QAbstractItemView { background: $card; border: 1px solid $border; selection-background-color: $sel; }
QPushButton {
    background: $chip; border: 1px solid $border; border-radius: 8px; padding: 6px 14px;
}
QPushButton:hover { border-color: $border_hover; background: $card_hover; }
QPushButton:disabled { color: $muted; }
QPushButton#Primary { background: $accent; border: 1px solid $accent; color: white; font-weight: 600; }
QPushButton#Primary:hover { background: $accent_hover; }
QPushButton#Danger { color: $danger; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 7px; padding: 4px 8px; }
QToolButton:hover { background: $chip; border-color: $border; }
QToolButton:checked { background: $sel; border-color: $border_hover; }
QToolButton::menu-indicator { image: none; }
#Card { background: $card; border: 1px solid $border; border-radius: 12px; }
#Card:hover { background: $card_hover; border-color: $border_hover; }
#CardName { font-size: 14px; font-weight: 600; }
#Chip { background: $chip; border-radius: 6px; padding: 2px 7px; color: $muted; font-size: 11px; }
#Status { color: $muted; font-size: 12px; }
#StatusOn { color: $green; font-size: 12px; }
#Empty { color: $muted; font-size: 14px; }
#ServiceName { font-size: 12px; font-weight: 600; }
#CreditsOk { color: $green; font-size: 12px; }
#CreditsLow { color: $danger; font-size: 12px; }
QMenu { background: $card; border: 1px solid $border; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 22px 6px 12px; border-radius: 5px; }
QMenu::item:selected { background: $sel; }
QMenu::separator { height: 1px; background: $border; margin: 4px 6px; }
QCheckBox { spacing: 8px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $border; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: $border_hover; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { height: 0; background: none; }
#Swatch { border-radius: 12px; border: 2px solid transparent; }
#Swatch:checked { border: 2px solid $text; }
#IconBtn { font-size: 18px; border-radius: 8px; padding: 0; }
#IconBtn:checked { background: $sel; border: 1px solid $accent; }
""")


def stylesheet(theme: str) -> str:
    return QSS.substitute(PALETTES.get(theme, PALETTES["dark"]))


def palette(theme: str) -> dict:
    return PALETTES.get(theme, PALETTES["dark"])
