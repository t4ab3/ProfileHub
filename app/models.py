from dataclasses import dataclass
from typing import Optional


@dataclass
class Profile:
    id: str
    name: str
    dir_name: str                     # имя папки профиля внутри данных Chrome
    description: str = ""
    color: str = "#6E7BFF"
    icon: str = "🌐"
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
