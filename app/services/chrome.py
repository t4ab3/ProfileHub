"""Работа с настоящим Google Chrome.

Схема: все профили ProfileHub живут в ОДНОМ экземпляре Chrome с отдельной папкой данных
(--user-data-dir), каждый профиль — встроенный профиль Chrome (--profile-directory).
Так в Dock одна иконка Chrome, а cookies/вход/история/расширения у профилей раздельные.

Chrome запускается как обычный браузер: БЕЗ управляющего порта и автоматизации —
иначе Google отказывает во входе («браузер или приложение могут быть небезопасны»).

- Запущен ли профиль: Chrome держит открытыми файлы профиля (History), пока профиль загружен;
  смотрим через lsof главного процесса (pid берём из SingletonLock).
- Закрыть: штатное «Завершить», как в Dock — закрывает весь наш Chrome, всё сохраняется.
- Закрыли окно последнего профиля: Chrome на macOS остаётся работать и показывает окно
  выбора профилей. Такой «пустой» Chrome ProfileHub закрывает сам (quit_if_idle).
"""
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def find_chrome(custom: str = "") -> str | None:
    """Путь к исполняемому файлу Chrome или None."""
    candidates = []
    if custom:
        candidates.append(custom)
    candidates += [DEFAULT_CHROME, str(Path.home() / "Applications/Google Chrome.app")]
    try:
        out = subprocess.run(["mdfind", "kMDItemCFBundleIdentifier == 'com.google.Chrome'"],
                             capture_output=True, text=True, timeout=5).stdout
        candidates += out.splitlines()
    except (OSError, subprocess.SubprocessError):
        pass
    for c in candidates:
        p = Path(c)
        if p.suffix == ".app":
            p = p / "Contents/MacOS/Google Chrome"
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


class ChromeController:
    def __init__(self, chrome_path: str, data_dir: Path):
        self.chrome_path = chrome_path
        self.data_dir = Path(data_dir)
        self._launched_at = 0.0   # time.monotonic() последнего запуска из ProfileHub
        self._seen_open = False   # видели открытый профиль в этом Chrome
        self._idle_polls = 0

    # --- состояние ---
    def pid(self) -> int | None:
        """PID главного процесса нашего Chrome или None."""
        try:
            target = os.readlink(self.data_dir / "SingletonLock")   # "имя-хоста-PID"
            pid = int(target.rsplit("-", 1)[1])
        except (OSError, ValueError, IndexError):
            return None
        try:
            comm = subprocess.run(["ps", "-p", str(pid), "-o", "comm="],
                                  capture_output=True, text=True, timeout=3).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        return pid if "Google Chrome" in comm and "Helper" not in comm else None

    def is_running(self) -> bool:
        return self.pid() is not None

    def running_dirs(self) -> set[str]:
        """Имена папок профилей, загруженных сейчас в Chrome."""
        pid = self.pid()
        if not pid:
            return set()
        try:
            out = subprocess.run(["lsof", "-p", str(pid), "-Fn"], capture_output=True,
                                 text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return set()
        root = str(self.data_dir.resolve()) + "/"
        dirs = set()
        for line in out.splitlines():
            if line.startswith("n") and line.endswith("/History"):
                path = line[1:]
                # lsof отдаёт реальный путь (/private/var...), поэтому сравниваем с resolve()
                if path.startswith(root):
                    dirs.add(path[len(root):].split("/", 1)[0])
        return dirs

    # --- запуск ---
    def launch(self, dir_name: str, window_name: str, url: str = "") -> subprocess.Popen:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._launched_at = time.monotonic()
        if not self.is_running():   # пока Chrome работает, он перезапишет файл при выходе
            self._hide_profile_picker()
        args = [
            self.chrome_path,
            f"--user-data-dir={self.data_dir}",
            f"--profile-directory={dir_name}",
            "--no-first-run",
            "--no-default-browser-check",
            f"--window-name={window_name}",
        ]
        if url := normalize_url(url):
            args += ["--", url]   # после «--» Chrome не читает флаги: адрес не станет ключом запуска
        # start_new_session: Chrome не закроется вместе с ProfileHub
        return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)

    def _hide_profile_picker(self):
        """Профили выбирают в ProfileHub, окно выбора профилей Chrome не нужно."""
        ls = self.data_dir / "Local State"
        try:
            state = json.loads(ls.read_text("utf-8")) if ls.exists() else {}
            browser = state.setdefault("browser", {})
            if browser.get("show_profile_picker_on_startup") is not False:
                browser["show_profile_picker_on_startup"] = False
                ls.write_text(json.dumps(state), "utf-8")
        except (OSError, ValueError, AttributeError):
            pass   # не вышло — покажется окно выбора, это не страшно

    # --- закрытие ---
    def quit_if_idle(self, dirs: set[str]) -> bool:
        """Вызывается при каждом опросе с текущими открытыми профилями. Если профили были
        открыты, а теперь Chrome работает без них два опроса подряд — закрываем его штатно."""
        if dirs or time.monotonic() - self._launched_at < 15:   # только что запустили: профиль ещё грузится
            self._seen_open = self._seen_open or bool(dirs)
            self._idle_polls = 0
            return False
        if not self._seen_open:
            return False
        if not self.is_running():
            self._seen_open = False
            return False
        self._idle_polls += 1
        if self._idle_polls < 2:
            return False
        self._seen_open, self._idle_polls = False, 0
        return self.quit()

    def close_profiles(self, dir_names: set[str]) -> bool:
        """Закрывает профили, если кроме них в Chrome ничего не открыто (тогда это просто
        штатное закрытие Chrome). Иначе False: закрыть часть профилей без автоматизации
        Chrome нельзя, а автоматизация ломает вход в Google."""
        running = self.running_dirs()
        if not running or not running <= set(dir_names):
            return False
        return self.quit()

    def quit(self) -> bool:
        """Штатно закрывает весь наш Chrome (как ⌘Q): сессии и cookies сохраняются."""
        pid = self.pid()
        if not pid:
            return False
        # В JXA метод без аргументов вызывается как свойство: a.terminate.
        # Как «Завершить» в Dock: Chrome сохраняет cookies и вкладки. SIGTERM для Chrome —
        # аварийный «конец сеанса», при нём теряются свежие cookies (проверено).
        js = (f"ObjC.import('AppKit');"
              f"var a=$.NSRunningApplication.runningApplicationWithProcessIdentifier({pid});"
              f"a.isNil() ? 'gone' : (a.terminate ? 'ok' : 'fail')")
        try:
            r = subprocess.run(["osascript", "-l", "JavaScript", "-e", js],
                               capture_output=True, text=True, timeout=10)
            out = r.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            out = ""
        return out in ("ok", "gone")


def normalize_url(url: str) -> str:
    """Первый сайт из списка как http(s)-адрес; всё остальное (флаги, file:, javascript:) — пусто."""
    url = (url or "").split(",")[0].strip()   # из списка сайтов открываем первый
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    return url if parts.scheme.lower() in ("http", "https") and parts.netloc else ""
