import re
from dataclasses import dataclass
from typing import Optional

# Границы значений из базы и из ответа сервиса (база может прийти из чужой резервной копии)
DIR_NAME = re.compile(r"PH-[0-9a-f]{12}")   # так папки профилей создаёт ProfileService.create
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
MAX_INT = 2**31 - 1                         # больше не примет QProgressBar
MAX_TIME = 32503680000.0                    # 3000 год: дальше time.localtime падает на части систем


@dataclass
class Profile:
    id: str
    name: str
    dir_name: str                     # имя папки профиля внутри данных Chrome
    description: str = ""
    color: str = "#6E7BFF"
    icon: str = "globe"
    email: str = ""
    site: str = ""
    group_id: Optional[int] = None
    favorite: bool = False
    created_at: float = 0.0
    last_launched: Optional[float] = None


@dataclass
class Group:
    id: int
    name: str


@dataclass
class Service:
    """Сервис, которым пользуется профиль. API-ключ хранится в Связке ключей, не здесь."""
    id: Optional[int]
    profile_id: str
    kind: str                         # "elevenlabs" — с проверкой кредитов, "custom" — просто запись
    name: str
    note: str = ""
    used: Optional[int] = None        # потрачено кредитов
    quota: Optional[int] = None       # всего кредитов
    reset_at: Optional[float] = None  # когда обнулится счётчик
    checked_at: Optional[float] = None
    error: str = ""

    @property
    def left(self) -> Optional[int]:
        return None if self.used is None or self.quota is None else max(0, self.quota - self.used)
