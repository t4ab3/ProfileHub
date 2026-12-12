"""Главное окно ProfileHub."""
import subprocess
import threading

from PySide6.QtCore import QByteArray, QObject, Qt, QTimer, Signal
from PySide6.QtCore import QSize
from PySide6.QtGui import QAction, QColor, QKeySequence
from PySide6.QtWidgets import (QApplication, QButtonGroup, QStyledItemDelegate, QComboBox, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from ..models import Profile
from ..services.credits import FETCHERS, CreditsError
from ..services.profiles import ProfileError, ProfileService
from .dialogs import ProfileDialog, ask_delete, get_text, message
from .icons import icon
from .profile_card import FadeIn, FlowLayout, ProfileCard, clear_layout
from .settings_page import AboutPage, SettingsPage
from .theme import MONO, color, stylesheet

ROLE = Qt.UserRole
COUNT = Qt.UserRole + 1
CREDITS_EVERY_MS = 30 * 60 * 1000


class CreditsWorker(QObject):
    """Проверяет кредиты в фоне, результат приходит сигналом в главный поток (там SQLite)."""
    done = Signal(int, object, str)    # id сервиса, результат или None, текст ошибки

    def check(self, sid: int, kind: str, key: str):
        def run():
            try:
                self.done.emit(sid, FETCHERS[kind](key), "")
            except CreditsError as e:
                self.done.emit(sid, None, str(e))
            except Exception as e:  # чтобы фоновый поток никогда не падал молча
                self.done.emit(sid, None, f"ошибка: {e}")
        threading.Thread(target=run, daemon=True).start()


class NavDelegate(QStyledItemDelegate):
    """Пункт боковой панели: счётчик тихим моноширинным текстом у правого края."""
    def paint(self, painter, opt, index):
        super().paint(painter, opt, index)
        n = index.data(COUNT)
        if n:
            painter.save()
            f = painter.font()
            f.setFamily(MONO)
            f.setPixelSize(12)
            painter.setFont(f)
            painter.setPen(QColor(color("muted")))
            painter.drawText(opt.rect.adjusted(0, 0, -20, 0), Qt.AlignRight | Qt.AlignVCenter, str(n))
            painter.restore()


def side_list() -> QListWidget:
    lst = QListWidget()
    lst.setObjectName("SideList")
    lst.setIconSize(QSize(16, 16))
    lst.setItemDelegate(NavDelegate(lst))
    return lst


TITLES = {"all": "Все профили", "favorites": "Избранное", "recent": "Недавно открытые"}


class MainWindow(QMainWindow):
    def __init__(self, svc: ProfileService):
        super().__init__()
        self.svc = svc
        self.s = svc.settings
        self.running: set[str] = set()
        self.cards: dict[str, ProfileCard] = {}
        self.section = ("all",)
        self.setWindowTitle("ProfileHub")
        self.resize(1180, 760)
        self.setMinimumSize(820, 520)

        # --- боковая панель ---
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(240)
        self.logo_mark = QLabel()
        logo = QLabel("ProfileHub")
        logo.setObjectName("Logo")
        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(20, 20, 16, 12)
        logo_row.setSpacing(8)
        logo_row.addWidget(self.logo_mark)
        logo_row.addWidget(logo)
        logo_row.addStretch()
        self.nav = side_list()
        self.nav.setContextMenuPolicy(Qt.CustomContextMenu)
        self.nav.customContextMenuRequested.connect(self._nav_menu)
        self.nav.currentItemChanged.connect(self._nav_changed)
        self.bottom_nav = side_list()
        self.bottom_nav.setFixedHeight(80)
        for text, key in (("Настройки", "settings"), ("О программе", "about")):
            it = QListWidgetItem(text)
            it.setData(ROLE, (key,))
            self.bottom_nav.addItem(it)
        self.bottom_nav.itemClicked.connect(lambda it: self._select(it.data(ROLE)))
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 12)
        sl.setSpacing(0)
        sl.addLayout(logo_row)
        sl.addWidget(self.nav, 1)
        sl.addWidget(self.bottom_nav)

        # --- верхняя панель ---
        self.title = QLabel()
        self.title.setTextFormat(Qt.PlainText)   # там бывает название группы из базы
        self.title.setObjectName("Title")
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск")
        self.search.setToolTip("⌘F")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(240)
        self.search.textChanged.connect(self.render)
        self.sort = QComboBox()
        self.sort.addItem("По названию", "name")
        self.sort.addItem("По последнему запуску", "last_launched")
        self.sort.setCurrentIndex(max(0, self.sort.findData(self.s["sort"])))
        self.sort.currentIndexChanged.connect(lambda: (self.s.set("sort", self.sort.currentData()), self.render()))
        self.view_btns = QButtonGroup(self)
        vb = QHBoxLayout()
        vb.setSpacing(4)
        for mode, tip in (("grid", "Плитки"), ("list", "Список")):
            b = QToolButton()
            b.setFixedSize(32, 32)
            b.setToolTip(tip + "   ⌘L")
            b.setCheckable(True)
            b.setChecked(self.s["view_mode"] == mode)
            b.clicked.connect(lambda _=False, m=mode: self.set_view(m))
            self.view_btns.addButton(b)
            vb.addWidget(b)
        create = QPushButton("Создать профиль")
        create.setObjectName("Primary")
        create.clicked.connect(self.create_profile)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        top.addWidget(self.title)
        top.addStretch()
        top.addWidget(self.search)
        top.addWidget(self.sort)
        top.addLayout(vb)
        top.addWidget(create)
        self.topbar = QWidget()
        self.topbar.setLayout(top)

        # панель группы
        self.group_bar = QWidget()
        gb = QHBoxLayout(self.group_bar)
        gb.setContentsMargins(0, 0, 0, 0)
        gb.setSpacing(8)
        self.group_info = QLabel()
        self.group_info.setObjectName("Muted")
        run_all = QPushButton("Запустить все")
        run_all.clicked.connect(self.launch_group)
        close_all = QPushButton("Закрыть все")
        close_all.clicked.connect(self.close_group)
        gmore = self.gmore = QToolButton()
        gmore.setFixedSize(32, 32)
        gmore.setToolTip("Действия с группой")
        gmore.clicked.connect(lambda: self._group_menu(self.section[1], gmore.mapToGlobal(gmore.rect().bottomLeft())))
        gb.addWidget(self.group_info)
        gb.addStretch()
        gb.addWidget(run_all)
        gb.addWidget(close_all)
        gb.addWidget(gmore)

        # список карточек
        self.cards_host = QWidget()
        self.cards_host.setObjectName("Page")
        self.flow = FlowLayout(self.cards_host)
        self.flow.setContentsMargins(0, 0, 0, 24)
        self.list_layout = None
        self.scroll = QScrollArea()
        self.scroll.setObjectName("Scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.cards_host)
        self.empty = QLabel()
        self.empty.setObjectName("Empty")
        self.empty.setAlignment(Qt.AlignCenter)

        self.profiles_page = QWidget()
        pl = QVBoxLayout(self.profiles_page)
        pl.setContentsMargins(32, 24, 32, 0)
        pl.setSpacing(16)
        pl.addWidget(self.topbar)
        pl.addWidget(self.group_bar)
        pl.addWidget(self.scroll, 1)
        pl.addWidget(self.empty, 1)

        self.settings_page = SettingsPage(svc)
        self.settings_page.theme_changed.connect(self.apply_theme)
        self.settings_page.data_changed.connect(self.reload)
        self.about_page = AboutPage(svc)
        self.stack = QStackedWidget()
        for w in (self.profiles_page, self.settings_page, self.about_page):
            self.stack.addWidget(w)

        root = QWidget()
        root.setObjectName("Content")
        rl = QHBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        rl.addWidget(side)
        rl.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self._menus()
        self._paint_icons()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(max(1, int(self.s["refresh_seconds"])) * 1000)

        if geo := self.s["window_geometry"]:
            self.restoreGeometry(QByteArray.fromBase64(geo.encode()))
        last = self.s["last_section"]
        last = tuple(last) if isinstance(last, list) else (last,)
        self.section = {"all": ("all",), "favorites": ("favorites",)}.get(self.s["start_section"], last)
        self.running = svc.running_ids()
        self.credits = CreditsWorker(self)
        self.credits.done.connect(self._credits_done)
        self.credits_timer = QTimer(self)
        self.credits_timer.timeout.connect(self.refresh_credits)
        self.credits_timer.start(CREDITS_EVERY_MS)
        self.reload()
        QTimer.singleShot(500, self.refresh_credits)

    # ---------- меню и горячие клавиши ----------
    def _menus(self):
        mb = self.menuBar()

        def act(menu, text, key, fn):
            a = QAction(text, self)
            if key:
                a.setShortcut(QKeySequence(key))
            a.triggered.connect(fn)
            menu.addAction(a)
            return a

        f = mb.addMenu("Файл")
        act(f, "Новый профиль", "Ctrl+N", self.create_profile)
        act(f, "Новая группа", "Ctrl+Shift+N", self.create_group)
        act(f, "Настройки", "Ctrl+,", lambda: self._select(("settings",))).setMenuRole(QAction.PreferencesRole)
        v = mb.addMenu("Вид")
        act(v, "Поиск", "Ctrl+F", lambda: (self._select_profiles_if_needed(), self.search.setFocus(), self.search.selectAll()))
        act(v, "Плитки / список", "Ctrl+L", lambda: self.set_view("list" if self.s["view_mode"] == "grid" else "grid"))
        act(v, "Все профили", "Ctrl+1", lambda: self._select(("all",)))
        act(v, "Избранное", "Ctrl+2", lambda: self._select(("favorites",)))
        act(v, "Недавно открытые", "Ctrl+3", lambda: self._select(("recent",)))
        act(v, "Обновить статусы", "Ctrl+R", self._tick)
        act(v, "Обновить кредиты", "Ctrl+Shift+R", self.refresh_credits)
        clear = QAction(self)
        clear.setShortcut(QKeySequence(Qt.Key_Escape))
        clear.triggered.connect(self.search.clear)
        self.addAction(clear)

    def _select_profiles_if_needed(self):
        if self.section[0] in ("settings", "about"):
            self._select(("all",))

    # ---------- данные ----------
    def reload(self):
        """Перечитать группы/профили из базы и перерисовать всё."""
        self.groups = self.svc.db.groups()
        if self.section[0] == "group" and self.section[1] not in {g.id for g in self.groups}:
            self.section = ("all",)
        self._fill_nav()
        self._select(self.section)

    def _fill_nav(self):
        profiles = self.svc.db.profiles()
        self.nav.blockSignals(True)
        self.nav.clear()

        def add(text, data, name, count=None):
            it = QListWidgetItem(icon(name, color("muted")), text)
            it.setData(ROLE, data)
            it.setData(COUNT, count)
            self.nav.addItem(it)
            return it

        add("Все профили", ("all",), "layers", len(profiles))
        add("Избранное", ("favorites",), "star", sum(p.favorite for p in profiles))
        add("Недавно открытые", ("recent",), "clock")
        head = QListWidgetItem("Группы")
        head.setFlags(Qt.NoItemFlags)
        self.nav.addItem(head)
        for g in self.groups:
            add(g.name, ("group", g.id), "folder", sum(p.group_id == g.id for p in profiles))
        add("Новая группа", ("new_group",), "plus")
        self.nav.blockSignals(False)

    def visible_profiles(self) -> list[Profile]:
        ps = self.svc.db.profiles()
        kind = self.section[0]
        if kind == "favorites":
            ps = [p for p in ps if p.favorite]
        elif kind == "recent":
            ps = sorted([p for p in ps if p.last_launched], key=lambda p: -p.last_launched)[:12]
        elif kind == "group":
            ps = [p for p in ps if p.group_id == self.section[1]]
        q = self.search.text().strip().casefold()
        if q:
            ps = [p for p in ps if q in " ".join((p.name, p.email, p.site, p.description)).casefold()]
        if kind != "recent":
            if self.s["sort"] == "last_launched":
                ps.sort(key=lambda p: -(p.last_launched or 0))
            else:
                ps.sort(key=lambda p: p.name.casefold())
        return ps

    # ---------- навигация ----------
    def _nav_changed(self, cur, _prev):
        if cur and cur.data(ROLE):
            self._select(cur.data(ROLE))

    def _select(self, section):
        section = tuple(section)
        if section[0] == "new_group":
            self.create_group()
            return
        self.section = section
        self.s.set("last_section", list(section))
        # подсветка в боковой панели
        for lst in (self.nav, self.bottom_nav):
            lst.blockSignals(True)
            lst.clearSelection()
            lst.setCurrentItem(None)
            for i in range(lst.count()):
                if lst.item(i).data(ROLE) == section:
                    lst.setCurrentItem(lst.item(i))
            lst.blockSignals(False)
        if section[0] == "settings":
            self.settings_page.refresh()
            self.stack.setCurrentWidget(self.settings_page)
        elif section[0] == "about":
            self.stack.setCurrentWidget(self.about_page)
        else:
            self.stack.setCurrentWidget(self.profiles_page)
            if section[0] == "group":
                g = next(g for g in self.groups if g.id == section[1])
                self.title.setText(g.name)
            else:
                self.title.setText(TITLES[section[0]])
            self.group_bar.setVisible(section[0] == "group")
            self.render()
        FadeIn(self.stack.currentWidget())

    def set_view(self, mode):
        self.s.set("view_mode", mode)
        for b, m in zip(self.view_btns.buttons(), ("grid", "list")):
            b.setChecked(m == mode)
        self.render()

    # ---------- отрисовка карточек ----------
    def render(self):
        if self.stack.currentWidget() is not self.profiles_page:
            return
        ps = self.visible_profiles()
        clear_layout(self.flow)
        self.cards = {}
        mode = self.s["view_mode"]
        by_profile = {}
        for sv in self.svc.db.services():
            by_profile.setdefault(sv.profile_id, []).append(sv)
        for p in ps:
            card = ProfileCard(p, p.id in self.running, mode, by_profile.get(p.id, []))
            card.launch.connect(self.launch)
            card.edit.connect(self.edit_profile)
            card.stop.connect(self.stop)
            card.menu_requested.connect(self._profile_menu)
            if mode == "list":
                card.setFixedWidth(max(400, self.scroll.viewport().width() - 4))
            self.flow.addWidget(card)
            self.cards[p.id] = card
        if self.section[0] == "group":
            n_run = sum(p.id in self.running for p in ps)
            self.group_info.setText(f"Профилей: {len(ps)} · запущено: {n_run}")
        has = bool(ps)
        self.scroll.setVisible(has)
        self.empty.setVisible(not has)
        if not has:
            self.empty.setText(self._empty_text())

    def _empty_text(self):
        if self.search.text().strip():
            return "Ничего не найдено"
        return {"favorites": "В избранном пока пусто\nДобавьте профиль через меню «⋯» на карточке",
                "recent": "Здесь появятся профили, которые вы запускали",
                "group": "В группе пока нет профилей\nПереместите профиль через меню «⋯» на карточке"
                }.get(self.section[0], "Профилей пока нет\nНажмите «Создать профиль» или ⌘N")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.s["view_mode"] == "list":
            w = max(400, self.scroll.viewport().width() - 4)
            for c in self.cards.values():
                c.setFixedWidth(w)

    def _tick(self):
        if not self.s["auto_refresh"] and self.sender() is self.timer:
            return
        running = self.svc.running_ids()
        if running != self.running:
            self.running = running
            for pid, card in self.cards.items():
                card.set_running(pid in running)
            if self.section[0] == "group":
                self.render()

    # ---------- действия с профилями ----------
    def _fresh(self, p: Profile) -> Profile | None:
        return self.svc.db.profile(p.id)

    def _error(self, e):
        message(self, QMessageBox.Warning, "ProfileHub", str(e), QMessageBox.Ok)   # в тексте бывает название профиля

    def launch(self, p: Profile, url: str = ""):
        try:
            self.svc.launch(self._fresh(p) or p, url)
        except (ProfileError, OSError) as e:
            self._error(e)
            return
        self.running.add(p.id)
        if card := self.cards.get(p.id):
            card.profile = self._fresh(p)
            card.set_running(True)
        QTimer.singleShot(1500, self._tick)

    def launch_with_url(self, p: Profile):
        url, ok = get_text(self, "Запуск с сайтом", f"Какой сайт открыть в «{p.name}»?",
                           p.site.split(",")[0].strip())
        if ok and url.strip():
            self.launch(p, url.strip())

    def stop(self, p: Profile):
        self._close([self._fresh(p) or p], f"«{p.name}»")

    def _close(self, profiles, what):
        if self.svc.close(profiles):
            QTimer.singleShot(1500, self._tick)
            return
        others = len(self.running - {p.id for p in profiles})
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("Закрыть профиль")
        box.setText(f"Сейчас открыты и другие профили ({others}).")
        box.setInformativeText(
            f"Закрыть только {what} программа не может: для этого нужно управлять Chrome "
            "через служебный порт, а с ним Google блокирует вход в аккаунт.\n\n"
            "Закройте окно профиля в Chrome: ⌘⇧W.\n"
            "Или закройте Chrome целиком: все профили закроются как по ⌘Q, вход сохранится.")
        quit_all = box.addButton("Закрыть весь Chrome", QMessageBox.DestructiveRole)
        box.addButton("Понятно", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is quit_all and self.svc.chrome:
            self.svc.chrome.quit()
            QTimer.singleShot(1500, self._tick)

    def create_profile(self):
        self._select_profiles_if_needed()
        gid = self.section[1] if self.section[0] == "group" else None
        d = ProfileDialog(self, self.groups, group_id=gid)
        if d.exec():
            v = d.values()
            try:
                p = self.svc.create(v.pop("name"), **v)
            except (ProfileError, OSError) as e:
                self._error(e)
            else:
                self._save_services(p, d)
            self.reload()

    def edit_profile(self, p: Profile):
        p = self._fresh(p)
        d = ProfileDialog(self, self.groups, p, services=self.svc.db.services(p.id))
        if d.exec():
            for k, val in d.values().items():
                setattr(p, k, val)
            self._save_services(p, d)
            self._save(p)

    def _save_services(self, p: Profile, d: ProfileDialog):
        try:
            self.svc.save_services(p.id, d.services.values())
        except Exception as e:   # Связка ключей может отказать (например, пользователь нажал «Запретить»)
            self._error(f"Не удалось сохранить API-ключ в Связке ключей: {e}")
        self.refresh_credits(p.id)

    # ---------- кредиты сервисов ----------
    def refresh_credits(self, profile_id: str | None = None):
        if not isinstance(profile_id, str):   # из меню/таймера приходит bool или ничего
            profile_id = None
        for sv, key in self.svc.checkable():
            if profile_id is None or sv.profile_id == profile_id:
                self.credits.check(sv.id, sv.kind, key)

    def _credits_done(self, sid: int, result, error: str):
        self.svc.apply_credits(sid, result, error)
        # несколько ответов подряд — одна перерисовка
        if not getattr(self, "_render_pending", False):
            self._render_pending = True
            QTimer.singleShot(150, self._render_later)

    def _render_later(self):
        self._render_pending = False
        self.render()

    def rename(self, p: Profile):
        p = self._fresh(p)
        name, ok = QInputDialog.getText(self, "Переименовать", "Новое название:", text=p.name)
        if ok and name.strip():
            p.name = name
            self._save(p)

    def _save(self, p: Profile):
        try:
            self.svc.update(p)
        except ProfileError as e:
            self._error(e)
        self.reload()

    def toggle_favorite(self, p: Profile):
        p = self._fresh(p)
        p.favorite = not p.favorite
        self._save(p)

    def move_to_group(self, p: Profile, gid):
        p = self._fresh(p)
        if gid == "new":
            gid = self.create_group(select=False)
            if gid is None:
                return
        p.group_id = gid
        self._save(p)

    def duplicate(self, p: Profile):
        name, ok = get_text(
            self, "Дублировать профиль",
            f"Будет создана полная копия «{p.name}»: вход в аккаунты, cookies, история, расширения.\n"
            "Учтите: Google иногда разлогинивает одну из копий одной сессии.\n\nНазвание копии:",
            f"{p.name} (копия)")
        if not (ok and name.strip()):
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.svc.duplicate(self._fresh(p), name)
        except (ProfileError, OSError) as e:
            QApplication.restoreOverrideCursor()
            self._error(e)
        else:
            QApplication.restoreOverrideCursor()
        self.reload()

    def delete(self, p: Profile):
        p = self._fresh(p)
        if self.svc.is_running(p):
            self._error(f"Профиль «{p.name}» открыт в Chrome. Сначала закройте его.")
            return
        choice = ask_delete(self, p, self.s["confirm_delete"])
        if choice:
            try:
                self.svc.delete(p, with_data=choice == "data")
            except (ProfileError, OSError) as e:
                self._error(e)
            self.reload()

    def reveal(self, p: Profile):
        path = self.svc.profile_path(p)
        path.mkdir(parents=True, exist_ok=True)
        subprocess.run(["open", "-R", str(path)])

    def _profile_menu(self, p: Profile, pos):
        p = self._fresh(p)
        if not p:
            return
        m = QMenu(self)
        running = p.id in self.running
        m.addAction("Открыть ещё окно" if running else "Запустить", lambda: self.launch(p))
        m.addAction("Запустить с сайтом…", lambda: self.launch_with_url(p))
        if running:
            m.addAction("Закрыть", lambda: self.stop(p))
        m.addSeparator()
        m.addAction("Убрать из избранного" if p.favorite else "В избранное", lambda: self.toggle_favorite(p))
        m.addAction("Изменить…", lambda: self.edit_profile(p))
        if self.svc.db.services(p.id):
            m.addAction("Обновить кредиты", lambda: self.refresh_credits(p.id))
        m.addAction("Переименовать…", lambda: self.rename(p))
        gm = m.addMenu("Переместить в группу")
        a = gm.addAction("Без группы", lambda: self.move_to_group(p, None))
        a.setCheckable(True)
        a.setChecked(p.group_id is None)
        for g in self.groups:
            a = gm.addAction(g.name, lambda gid=g.id: self.move_to_group(p, gid))
            a.setCheckable(True)
            a.setChecked(p.group_id == g.id)
        gm.addSeparator()
        gm.addAction("Новая группа…", lambda: self.move_to_group(p, "new"))
        m.addAction("Дублировать…", lambda: self.duplicate(p))
        m.addAction("Показать папку в Finder", lambda: self.reveal(p))
        m.addSeparator()
        m.addAction("Удалить…", lambda: self.delete(p))
        m.exec(pos)

    # ---------- группы ----------
    def create_group(self, select=True):
        name, ok = QInputDialog.getText(self, "Новая группа", "Название группы:")
        if not (ok and name.strip()):
            self._select(self.section)
            return None
        gid = self.svc.db.add_group(name.strip())
        if select:
            self.section = ("group", gid)
        self.reload()
        return gid

    def _nav_menu(self, pos):
        it = self.nav.itemAt(pos)
        if it and it.data(ROLE) and it.data(ROLE)[0] == "group":
            self._group_menu(it.data(ROLE)[1], self.nav.mapToGlobal(pos))

    def _group_menu(self, gid, pos):
        g = next(g for g in self.groups if g.id == gid)
        m = QMenu(self)
        m.addAction("Запустить все", lambda: self.launch_group(gid))
        m.addAction("Закрыть все", lambda: self.close_group(gid))
        m.addSeparator()
        m.addAction("Переименовать…", lambda: self._rename_group(g))
        m.addAction("Удалить группу…", lambda: self._delete_group(g))
        m.exec(pos)

    def _rename_group(self, g):
        name, ok = QInputDialog.getText(self, "Переименовать группу", "Название:", text=g.name)
        if ok and name.strip():
            self.svc.db.rename_group(g.id, name.strip())
            self.reload()

    def _delete_group(self, g):
        if message(self, QMessageBox.Question, "Удалить группу?",
                   f"Удалить группу «{g.name}»?\nПрофили останутся, просто без группы.") == QMessageBox.Yes:
            self.svc.db.delete_group(g.id)
            self.reload()

    def _group_profiles(self, gid):
        return [p for p in self.svc.db.profiles() if p.group_id == gid]

    def launch_group(self, gid=None):
        gid = gid if isinstance(gid, int) else self.section[1]
        queue = [p for p in self._group_profiles(gid) if p.id not in self.running]
        if not queue:
            return
        if not self.svc.chrome:
            self._error("Google Chrome не найден. Укажите путь к нему в настройках.")
            return
        chrome_was_running = bool(self.svc.chrome and self.svc.chrome.is_running())
        self.launch(queue.pop(0))

        def next_one(wait_left=40):
            if not queue:
                return
            # Пока Chrome стартует впервые, ждём его, иначе запуски могут столкнуться.
            if not chrome_was_running and wait_left and not self.svc.chrome.is_running():
                QTimer.singleShot(250, lambda: next_one(wait_left - 1))
                return
            self.launch(queue.pop(0))
            QTimer.singleShot(400, next_one)

        QTimer.singleShot(400, next_one)

    def close_group(self, gid=None):
        gid = gid if isinstance(gid, int) else self.section[1]
        targets = [p for p in self._group_profiles(gid) if p.id in self.running]
        if not targets:
            return
        if QMessageBox.question(self, "Закрыть профили?",
                                f"Закрыть {len(targets)} профилей группы? "
                                "Вход в аккаунты и вкладки сохранятся.") != QMessageBox.Yes:
            return
        self._close(targets, f"профили группы ({len(targets)})")

    # ---------- прочее ----------
    def _paint_icons(self):
        """Иконки вне карточек; перерисовываются при смене темы."""
        self.logo_mark.setPixmap(icon("key-round", color("accent"), 18).pixmap(18, 18))
        for i, name in enumerate(("settings", "info")):
            self.bottom_nav.item(i).setIcon(icon(name, color("muted")))
        for b, name in zip(self.view_btns.buttons(), ("layout-grid", "list")):
            b.setIcon(icon(name, color("secondary")))
        self.gmore.setIcon(icon("ellipsis", color("secondary")))

    def apply_theme(self, theme):
        QApplication.instance().setStyleSheet(stylesheet(theme))
        self._paint_icons()
        self.reload()

    def closeEvent(self, e):
        self.s.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode())
        super().closeEvent(e)
