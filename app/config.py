"""Пути и настройки ProfileHub. Настройки хранятся в settings.json рядом с базой."""
import json
import os
from pathlib import Path

APP_NAME = "ProfileHub"
APP_VERSION = "1.2.3"

# Можно переопределить для тестов.
APP_DIR = Path(os.environ.get("PROFILEHUB_HOME", Path.home() / "Library/Application Support/ProfileHub"))
DB_PATH = APP_DIR / "profilehub.db"
BACKUP_DIR = APP_DIR / "backups"
SETTINGS_PATH = APP_DIR / "settings.json"

DEFAULTS = {
    "theme": "dark",                 # dark | light
    "chrome_path": "",               # пусто = автопоиск
    "profiles_dir": str(APP_DIR / "ChromeData"),
    "auto_refresh": True,
    "refresh_seconds": 2,
    "confirm_delete": True,
    "auto_backup": True,
    "view_mode": "grid",             # grid | list
    "sort": "name",                  # name | last_launched
    "start_section": "last",         # last | all | favorites
    "last_section": "all",
    "launch_favorites_on_start": False,
    "window_geometry": "",
}


class Settings(dict):
    def __init__(self, path: Path = SETTINGS_PATH):
        super().__init__(DEFAULTS)
        self.path = path
        try:
            self.update(json.loads(path.read_text("utf-8")))
        except (OSError, ValueError):
            pass

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self, ensure_ascii=False, indent=2), "utf-8")
        tmp.replace(self.path)  # атомарно, чтобы не потерять настройки при сбое

    def set(self, key, value):
        self[key] = value
        self.save()


def resource(name: str) -> Path:
    """Файл из app/resources (работает и в собранном .app)."""
    import sys
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
    return base / "app" / "resources" / name
