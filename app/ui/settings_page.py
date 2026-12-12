"""Страница настроек и «О программе». Изменения сохраняются сразу."""
import subprocess
import time
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from .. import config
from ..services.backup import create_backup, list_backups, restore_backup
from ..services.chrome import find_chrome
from ..services.profiles import ProfileError, ProfileService


def section(text):
    l = QLabel(text)
    l.setObjectName("Section")
    return l


def reveal(path):
    subprocess.run(["open", str(path)])


def chrome_version(binary: str | None) -> str:
    if not binary:
        return "не найден"
    plist = Path(binary).parents[1] / "Info.plist"
    try:
        v = subprocess.run(["defaults", "read", str(plist), "CFBundleShortVersionString"],
                           capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        v = ""
    return f"найден, версия {v}" if v else "найден"


class SettingsPage(QScrollArea):
    theme_changed = Signal(str)
    data_changed = Signal()      # база восстановлена / папка перенесена

    def __init__(self, svc: ProfileService):
        super().__init__()
        self.svc = svc
        s = svc.settings
        self.setWidgetResizable(True)
        body = QWidget()
        body.setObjectName("Page")
        self.setWidget(body)

        title = QLabel("Настройки")
        title.setObjectName("Title")

        theme = QComboBox()
        theme.addItem("Тёмная", "dark")
        theme.addItem("Светлая", "light")
        theme.setCurrentIndex(theme.findData(s["theme"]))
        theme.setFixedWidth(260)
        theme.currentIndexChanged.connect(lambda: (s.set("theme", theme.currentData()),
                                                   self.theme_changed.emit(theme.currentData())))

        # Chrome
        self.chrome_edit = QLineEdit(s["chrome_path"])
        self.chrome_edit.setPlaceholderText("Автоматически")
        self.chrome_edit.editingFinished.connect(self._chrome_changed)
        browse = QPushButton("Выбрать…")
        browse.clicked.connect(self._browse_chrome)
        auto = QPushButton("Найти автоматически")
        auto.clicked.connect(lambda: (self.chrome_edit.setText(""), self._chrome_changed()))
        self.chrome_status = QLabel()
        self.chrome_status.setObjectName("Muted")
        crow = QHBoxLayout()
        crow.addWidget(self.chrome_edit, 1)
        crow.addWidget(browse)
        crow.addWidget(auto)

        # папка профилей
        self.dir_label = QLabel(s["profiles_dir"])
        self.dir_label.setWordWrap(True)
        self.dir_label.setObjectName("Muted")
        move = QPushButton("Перенести…")
        move.clicked.connect(self._move_dir)
        openf = QPushButton("Открыть в Finder")
        openf.clicked.connect(lambda: reveal(svc.data_dir))
        drow = QHBoxLayout()
        drow.addWidget(move)
        drow.addWidget(openf)
        drow.addStretch()

        # поведение
        start = QComboBox()
        for text, val in (("Последний открытый раздел", "last"), ("Все профили", "all"),
                          ("Избранное", "favorites")):
            start.addItem(text, val)
        start.setCurrentIndex(start.findData(s["start_section"]))
        start.setFixedWidth(260)
        start.currentIndexChanged.connect(lambda: s.set("start_section", start.currentData()))

        def check(text, key, extra=None):
            cb = QCheckBox(text)
            cb.setChecked(bool(s[key]))
            cb.toggled.connect(lambda v: (s.set(key, v), extra and extra()))
            return cb

        fav = check("Открывать избранные профили при запуске ProfileHub", "launch_favorites_on_start")
        self.auto_refresh = check("Автоматически обновлять статусы профилей", "auto_refresh")
        confirm = check("Дополнительно подтверждать удаление данных профиля", "confirm_delete")

        # резервные копии
        auto_b = check("Делать резервную копию базы при запуске (не чаще раза в сутки)", "auto_backup")
        self.backup_label = QLabel()
        self.backup_label.setObjectName("Muted")
        mk = QPushButton("Создать копию сейчас")
        mk.clicked.connect(self._backup)
        rs = QPushButton("Восстановить…")
        rs.clicked.connect(self._restore)
        ob = QPushButton("Открыть папку")
        ob.clicked.connect(lambda: (config.BACKUP_DIR.mkdir(parents=True, exist_ok=True),
                                    reveal(config.BACKUP_DIR)))
        brow = QHBoxLayout()
        for b in (mk, rs, ob):
            brow.addWidget(b)
        brow.addStretch()

        form = QFormLayout()
        form.setVerticalSpacing(10)
        form.addRow("При запуске открывать", start)

        lay = QVBoxLayout(body)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(10)
        for w in (title, section("Оформление")):
            lay.addWidget(w)
        tf = QFormLayout()
        tf.addRow("Тема", theme)
        lay.addLayout(tf)
        lay.addWidget(section("Google Chrome"))
        lay.addLayout(crow)
        lay.addWidget(self.chrome_status)
        lay.addWidget(section("Папка профилей"))
        lay.addWidget(self.dir_label)
        lay.addLayout(drow)
        lay.addWidget(section("Поведение"))
        lay.addLayout(form)
        for w in (fav, self.auto_refresh, confirm):
            lay.addWidget(w)
        lay.addWidget(section("Резервные копии"))
        hint = QLabel("Копируется только база ProfileHub (список профилей, группы, настройки "
                      "карточек). Данные Chrome хранятся отдельно в папке профилей.")
        hint.setWordWrap(True)
        hint.setObjectName("Muted")
        lay.addWidget(hint)
        lay.addWidget(auto_b)
        lay.addLayout(brow)
        lay.addWidget(self.backup_label)
        lay.addStretch()
        self.refresh()

    def refresh(self):
        self.chrome_status.setText("Chrome: " + chrome_version(self.svc.chrome and self.svc.chrome.chrome_path)
                                   + (f" — {self.svc.chrome.chrome_path}" if self.svc.chrome else ""))
        self.dir_label.setText(self.svc.settings["profiles_dir"])
        b = list_backups(config.BACKUP_DIR)
        self.backup_label.setText(
            f"Копий: {len(b)}. Последняя: {time.strftime('%d.%m.%Y %H:%M', time.localtime(b[0].stat().st_mtime))}"
            if b else "Копий пока нет")

    def _chrome_changed(self):
        path = self.chrome_edit.text().strip()
        if path and not find_chrome(path):
            QMessageBox.warning(self, "Chrome не найден", "По этому пути Google Chrome не найден.")
        self.svc.settings.set("chrome_path", path)
        self.svc.reload_chrome()
        self.refresh()

    def _browse_chrome(self):
        path, _ = QFileDialog.getOpenFileName(self, "Где находится Google Chrome", "/Applications",
                                              "Приложения (*.app)")
        if path:
            self.chrome_edit.setText(path)
            self._chrome_changed()

    def _move_dir(self):
        new = QFileDialog.getExistingDirectory(self, "Новая папка для профилей")
        if not new:
            return
        target = Path(new) / "ChromeData"
        if QMessageBox.question(self, "Перенести данные?",
                                f"Все данные профилей будут перенесены в\n{target}\n\nПродолжить?") \
                != QMessageBox.Yes:
            return
        try:
            self.svc.move_data_dir(target)
        except (ProfileError, OSError) as e:
            QMessageBox.warning(self, "Не удалось перенести", str(e))
        self.refresh()
        self.data_changed.emit()

    def _backup(self):
        path = create_backup(self.svc.db.conn, config.BACKUP_DIR)
        self.refresh()
        QMessageBox.information(self, "Готово", f"Резервная копия сохранена:\n{path.name}")

    def _restore(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите резервную копию", str(config.BACKUP_DIR),
                                              "База ProfileHub (*.db)")
        if not path:
            return
        if QMessageBox.question(self, "Восстановить базу?",
                                "Текущий список профилей будет заменён копией. Перед этим текущая "
                                "база будет сохранена отдельно.") != QMessageBox.Yes:
            return
        try:
            restore_backup(self.svc.db.conn, Path(path), config.BACKUP_DIR)
            self.svc.db.migrate()   # в старой копии может не быть новых таблиц
        except Exception as e:
            QMessageBox.warning(self, "Ошибка", str(e))
            return
        self.refresh()
        self.data_changed.emit()


class AboutPage(QWidget):
    def __init__(self, svc: ProfileService):
        super().__init__()
        self.setObjectName("Page")
        t = QLabel(f"ProfileHub {config.APP_VERSION}")
        t.setObjectName("Title")
        text = QLabel(
            "Менеджер обычных профилей Google Chrome.\n\n"
            "Каждый профиль — отдельный профиль настоящего Chrome со своими cookies, входом "
            "в аккаунты, историей, расширениями и настройками. Все профили открываются в одном "
            "экземпляре Chrome, поэтому в Dock одна иконка. Chrome запускается как обычный "
            "браузер, без автоматизации — вход в Google работает как обычно.\n\n"
            "Всё хранится только на этом Mac. ProfileHub ничего не отправляет в интернет, "
            "не хранит пароли и не читает cookies.\n\n"
            "Горячие клавиши:\n"
            "⌘N — новый профиль   ⌘F — поиск   ⌘L — плитки/список\n"
            "⌘1 / ⌘2 / ⌘3 — все / избранное / недавние   ⌘, — настройки   ⌘R — обновить статусы   ⌘⇧R — обновить кредиты")
        text.setWordWrap(True)
        paths = QLabel(f"База: {config.DB_PATH}\nПрофили Chrome: {svc.data_dir}")
        paths.setObjectName("Muted")
        paths.setWordWrap(True)
        paths.setTextInteractionFlags(Qt.TextSelectableByMouse)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(14)
        lay.addWidget(t)
        lay.addWidget(text)
        lay.addWidget(paths)
        lay.addStretch()

