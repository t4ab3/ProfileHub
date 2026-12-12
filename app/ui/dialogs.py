"""Окно создания/редактирования профиля и диалог удаления."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QFormLayout, QGridLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QToolButton, QVBoxLayout, QWidget)

from ..models import Group, Profile, Service
from ..services.credits import KINDS, get_key
from .icons import PROFILE_ICONS, icon, profile_icon_name
from .theme import PROFILE_COLORS, color


class ProfileDialog(QDialog):
    def __init__(self, parent, groups: list[Group], profile: Profile | None = None, group_id=None,
                 services: list[Service] = ()):
        super().__init__(parent)
        edit = profile is not None
        self.setWindowTitle("Изменить профиль" if edit else "Новый профиль")
        self.setMinimumWidth(620)
        p = profile or Profile(id="", name="", dir_name="", group_id=group_id)

        title = QLabel(self.windowTitle())
        title.setObjectName("Title")
        self.name = QLineEdit(p.name)
        self.name.setPlaceholderText("Например: ElevenLabs 1")
        self.desc = QLineEdit(p.description)
        self.desc.setPlaceholderText("Необязательно")
        self.email = QLineEdit(p.email)
        self.email.setPlaceholderText("Необязательно, только для отображения")
        self.site = QLineEdit(p.site)
        self.site.setPlaceholderText("elevenlabs.io — откроется при запуске")
        self.group = QComboBox()
        self.group.addItem("Без группы", None)
        for g in groups:
            self.group.addItem(g.name, g.id)
        self.group.setCurrentIndex(max(0, self.group.findData(p.group_id)))

        # цвет
        self.colors = QButtonGroup(self)
        crow = QHBoxLayout()
        crow.setSpacing(6)
        for c in PROFILE_COLORS:
            b = QToolButton()
            b.setObjectName("Swatch")
            b.setCheckable(True)
            b.setFixedSize(26, 26)
            b.setStyleSheet(f"#Swatch {{ background: {c}; }}")
            b.setProperty("color", c)
            b.setChecked(c.lower() == p.color.lower())
            self.colors.addButton(b)
            crow.addWidget(b)
        crow.addStretch()
        if not self.colors.checkedButton():
            self.colors.buttons()[0].setChecked(True)

        # иконка
        self.icons = QButtonGroup(self)
        igrid = QGridLayout()
        igrid.setSpacing(4)
        for i, ic in enumerate(PROFILE_ICONS):
            b = QToolButton()
            b.setObjectName("IconBtn")
            b.setIcon(icon(ic, color("secondary"), 18))
            b.setProperty("icon_name", ic)
            b.setToolTip(ic)
            b.setCheckable(True)
            b.setFixedSize(36, 36)
            b.setChecked(ic == profile_icon_name(p.icon))
            self.icons.addButton(b)
            igrid.addWidget(b, i // 10, i % 10)
        if not self.icons.checkedButton():
            self.icons.buttons()[0].setChecked(True)
        iw = QWidget()
        iw.setLayout(igrid)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)   # на macOS поля иначе узкие
        form.setVerticalSpacing(12)
        form.setHorizontalSpacing(16)
        form.addRow("Название *", self.name)
        form.addRow("Описание", self.desc)
        form.addRow("Email", self.email)
        form.addRow("Сайт", self.site)
        form.addRow("Группа", self.group)
        form.addRow("Цвет", crow)
        form.addRow("Иконка", iw)
        self.services = ServicesEditor(services)
        form.addRow("Сервисы", self.services)

        self.error = QLabel()
        self.error.setStyleSheet("color: #FF6B6B;")
        ok = QPushButton("Сохранить" if edit else "Создать профиль")
        ok.setObjectName("Primary")
        ok.setDefault(True)
        ok.clicked.connect(self._accept)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        btns = QHBoxLayout()
        btns.addWidget(self.error, 1)
        btns.addWidget(cancel)
        btns.addWidget(ok)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(14)
        lay.addWidget(title)
        lay.addLayout(form)
        lay.addLayout(btns)

    def _accept(self):
        if not self.name.text().strip():
            self.error.setText("Введите название профиля")
            self.name.setFocus()
            return
        self.accept()

    def values(self) -> dict:
        return dict(
            name=self.name.text().strip(),
            description=self.desc.text().strip(),
            email=self.email.text().strip(),
            site=self.site.text().strip(),
            group_id=self.group.currentData(),
            color=self.colors.checkedButton().property("color"),
            icon=self.icons.checkedButton().property("icon_name"),
        )


class ServicesEditor(QWidget):
    """Список сервисов профиля: ElevenLabs (с API-ключом и проверкой кредитов) или любой другой."""

    def __init__(self, services):
        super().__init__()
        self.rows = []
        self.box = QVBoxLayout()
        self.box.setSpacing(8)
        self.box.setContentsMargins(0, 0, 0, 0)
        add = QPushButton("Добавить сервис")
        add.setIcon(icon("plus", color("secondary"), 14))
        add.clicked.connect(lambda: self.add_row())
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(self.box)
        lay.addWidget(add, 0, Qt.AlignLeft)
        for sv in services:
            self.add_row(sv)

    def add_row(self, sv: Service | None = None):
        kind = QComboBox()
        for k, title in KINDS.items():
            kind.addItem(title, k)
        kind.addItem("Другой сервис", "custom")
        kind.setCurrentIndex(max(0, kind.findData(sv.kind if sv else "elevenlabs")))
        name = QLineEdit(sv.name if sv and sv.kind == "custom" else "")
        name.setPlaceholderText("Название сервиса")
        key = QLineEdit()
        key.setEchoMode(QLineEdit.Password)
        key.setToolTip("Хранится в Связке ключей macOS. Чтобы заменить — введите новый.")
        has_key = bool(sv and sv.id and get_key(sv))
        key.setPlaceholderText("Ключ сохранён" if has_key else "API-ключ, необязательно")
        note = QLineEdit(sv.note if sv else "")
        note.setPlaceholderText("Как пользуетесь: API, сайт, бесплатный тариф")
        remove = QToolButton()
        remove.setIcon(icon("x", color("muted")))
        remove.setFixedSize(32, 32)
        remove.setToolTip("Убрать сервис (ключ тоже удалится)")
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(kind)
        top.addWidget(name, 1)
        top.addWidget(key, 2)
        top.addWidget(remove)
        w = QWidget()
        wl = QVBoxLayout(w)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(4)
        wl.addLayout(top)
        wl.addWidget(note)
        row = dict(id=sv.id if sv else None, kind=kind, name=name, key=key, note=note, widget=w)
        kind.currentIndexChanged.connect(lambda: name.setVisible(kind.currentData() == "custom"))
        name.setVisible(kind.currentData() == "custom")
        remove.clicked.connect(lambda: (self.rows.remove(row), w.hide(), w.deleteLater(), self.window().adjustSize()))
        self.rows.append(row)
        self.box.addWidget(w)
        if self.isVisible():
            self.window().adjustSize()   # окно растёт под новую строку

    def values(self) -> list[dict]:
        out = []
        for r in self.rows:
            k = r["kind"].currentData()
            out.append(dict(id=r["id"], kind=k,
                            name=r["name"].text().strip() if k == "custom" else KINDS[k],
                            note=r["note"].text().strip(),
                            key=r["key"].text().strip() or None))   # пусто — оставить прежний ключ
        return out


# Названия и описания приходят из базы (в том числе из чужой резервной копии). В подписях Qt
# по умолчанию сам решает, HTML это или нет, — тогда «<a href=…>» стал бы ссылкой. Поэтому только текст.
def message(parent, icon, title: str, text: str, buttons=QMessageBox.Yes | QMessageBox.No,
            default=QMessageBox.NoButton):
    box = QMessageBox(icon, title, text, buttons, parent)
    box.setTextFormat(Qt.PlainText)
    box.setDefaultButton(default)
    return box.exec()


def get_text(parent, title: str, label: str, text: str = "") -> tuple[str, bool]:
    d = QInputDialog(parent)
    d.setWindowTitle(title)
    d.setLabelText(label)
    d.setTextValue(text)
    for w in d.findChildren(QLabel):
        w.setTextFormat(Qt.PlainText)
    ok = d.exec() == QDialog.Accepted
    return d.textValue(), ok


def ask_delete(parent, p: Profile, confirm_data: bool) -> str | None:
    """'keep' — убрать из списка, 'data' — удалить вместе с данными, None — отмена."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Warning)
    box.setWindowTitle("Удаление профиля")
    box.setTextFormat(Qt.PlainText)
    box.setText(f"Удалить профиль «{p.name}»?")
    box.setInformativeText("Можно убрать профиль только из ProfileHub — данные Chrome "
                           "(вход в аккаунты, cookies, история) останутся на диске.\n\n"
                           "Или удалить его полностью вместе со всеми локальными данными.")
    keep = box.addButton("Убрать из списка", QMessageBox.AcceptRole)
    data = box.addButton("Удалить с данными", QMessageBox.DestructiveRole)
    box.addButton("Отмена", QMessageBox.RejectRole)
    box.setDefaultButton(keep)
    box.exec()
    if box.clickedButton() is keep:
        return "keep"
    if box.clickedButton() is data:
        if confirm_data and message(
                parent, QMessageBox.Warning, "Удалить безвозвратно?",
                f"Все данные профиля «{p.name}» будут удалены с диска. Это нельзя отменить.",
                QMessageBox.Yes | QMessageBox.Cancel, QMessageBox.Cancel) != QMessageBox.Yes:
            return None
        return "data"
    return None
