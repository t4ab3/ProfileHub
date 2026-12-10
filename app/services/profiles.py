"""Создание, удаление, дублирование и запуск профилей."""
import json
import shutil
import time
import uuid
from pathlib import Path

from ..config import Settings
from ..database import Database
from ..models import Profile
from .chrome import ChromeController, find_chrome


class ProfileError(Exception):
    """Ошибка с текстом для пользователя."""


class ProfileService:
    def __init__(self, db: Database, settings: Settings):
        self.db = db
        self.settings = settings
        self.chrome: ChromeController | None = None
        self.reload_chrome()

    def reload_chrome(self):
        path = find_chrome(self.settings["chrome_path"])
        self.chrome = ChromeController(path, Path(self.settings["profiles_dir"])) if path else None

    @property
    def data_dir(self) -> Path:
        return Path(self.settings["profiles_dir"])

    def profile_path(self, p: Profile) -> Path:
        return self.data_dir / p.dir_name

    def running_ids(self) -> set[str]:
        if not self.chrome:
            return set()
        dirs = self.chrome.running_dirs()
        return {p.id for p in self.db.profiles() if p.dir_name in dirs}

    def is_running(self, p: Profile) -> bool:
        return bool(self.chrome) and p.dir_name in self.chrome.running_dirs()

    # --- CRUD ---
    def create(self, name: str, **fields) -> Profile:
        name = name.strip()
        if not name:
            raise ProfileError("Введите название профиля.")
        pid = uuid.uuid4().hex
        p = Profile(id=pid, name=name, dir_name=f"PH-{pid[:12]}", created_at=time.time(), **fields)
        path = self.profile_path(p)
        if path.exists():  # не перезаписываем чужие данные
            raise ProfileError("Папка профиля уже существует.")
        path.mkdir(parents=True)
        self.db.add_profile(p)
        return p

    def update(self, p: Profile):
        p.name = p.name.strip()
        if not p.name:
            raise ProfileError("Название профиля не может быть пустым.")
        self.db.update_profile(p)

    def delete(self, p: Profile, with_data: bool):
        if self.is_running(p):
            raise ProfileError("Профиль открыт в Chrome. Сначала закройте его.")
        self.db.delete_profile(p.id)
        if with_data:
            shutil.rmtree(self.profile_path(p), ignore_errors=True)
            self._forget_in_chrome(p.dir_name)

    def _forget_in_chrome(self, dir_name: str):
        """Убираем удалённый профиль из списка профилей Chrome (только если Chrome закрыт,
        иначе Chrome перезапишет файл при выходе — тогда запись просто останется, это безвредно)."""
        if self.chrome and self.chrome.is_running():
            return
        ls = self.data_dir / "Local State"
        try:
            state = json.loads(ls.read_text("utf-8"))
            if state.get("profile", {}).get("info_cache", {}).pop(dir_name, None) is not None:
                ls.write_text(json.dumps(state), "utf-8")
        except (OSError, ValueError):
            pass

    def duplicate(self, p: Profile, new_name: str) -> Profile:
        if self.is_running(p):
            raise ProfileError("Закройте профиль в Chrome перед копированием — "
                               "иначе копия данных может получиться повреждённой.")
        fields = dict(description=p.description, color=p.color, icon=p.icon, email=p.email,
                      site=p.site, group_id=p.group_id)
        copy = self.create(new_name, **fields)
        src = self.profile_path(p)
        if src.exists():
            dst = self.profile_path(copy)
            dst.rmdir()
            shutil.copytree(src, dst, symlinks=True)
        return copy

    # --- запуск ---
    def launch(self, p: Profile, url: str = ""):
        if not self.chrome:
            raise ProfileError("Google Chrome не найден. Укажите путь к нему в настройках.")
        self.chrome.launch(p.dir_name, p.name, url or p.site)
        p.last_launched = time.time()
        self.db.update_profile(p)

    def close(self, profiles: list[Profile]) -> bool:
        """False — если в Chrome открыты и другие профили (см. ChromeController.close_profiles)."""
        return bool(self.chrome) and self.chrome.close_profiles({p.dir_name for p in profiles})

    # --- папка данных ---
    def move_data_dir(self, new_dir: Path):
        new_dir = Path(new_dir)
        if self.chrome and self.chrome.is_running():
            raise ProfileError("Закройте все профили Chrome перед переносом папки.")
        if new_dir.exists() and any(new_dir.iterdir()):
            raise ProfileError("Выберите пустую папку.")
        if self.data_dir.exists():
            new_dir.parent.mkdir(parents=True, exist_ok=True)
            if new_dir.exists():
                new_dir.rmdir()
            shutil.move(str(self.data_dir), str(new_dir))
        else:
            new_dir.mkdir(parents=True, exist_ok=True)
        self.settings.set("profiles_dir", str(new_dir))
        self.reload_chrome()
