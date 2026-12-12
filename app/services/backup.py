"""Резервные копии базы ProfileHub (только база: данные Chrome хранятся отдельно)."""
import sqlite3
import time
from pathlib import Path

from ..database import PROFILE_COLS, SERVICE_COLS
from ..models import COLOR, DIR_NAME, MAX_INT, MAX_TIME

KEEP = 20


def create_backup(conn: sqlite3.Connection, backup_dir: Path, keep: int = KEEP) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    path = backup_dir / f"profilehub_{stamp}.db"
    n = 1
    while path.exists():
        path = backup_dir / f"profilehub_{stamp}_{n}.db"
        n += 1
    dst = sqlite3.connect(path)
    with dst:
        conn.backup(dst)   # штатный механизм SQLite, безопасен для открытой базы
    dst.close()
    for old in list_backups(backup_dir)[keep:]:
        old.unlink(missing_ok=True)
    return path


def list_backups(backup_dir: Path) -> list[Path]:
    """Новые сверху."""
    return sorted(backup_dir.glob("profilehub_*.db"), key=lambda p: p.stat().st_mtime, reverse=True)


def restore_backup(conn: sqlite3.Connection, src: Path, backup_dir: Path) -> Path:
    """Перед восстановлением сохраняем текущую базу. Возвращает путь к этой страховочной копии."""
    check = sqlite3.connect(Path(src).resolve().as_uri() + "?mode=ro", uri=True)  # as_uri экранирует ? и #
    try:
        tables = {r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"profiles", "groups"} <= tables:
            raise ValueError("Файл не похож на резервную копию ProfileHub.")
        if not _valid(check, "services" in tables):
            raise ValueError("Файл повреждён или изменён: восстановление отменено, текущая база не тронута.")
        safety = create_backup(conn, backup_dir, keep=10**6)  # без чистки: не удалить src
        check.backup(conn)
    finally:
        check.close()
    return safety


def _int(v, optional=False) -> bool:
    return (optional and v is None) or (isinstance(v, int) and 0 <= v <= MAX_INT)


def _time(v, optional=False) -> bool:
    return (optional and v is None) or (isinstance(v, (int, float)) and 0 <= v < MAX_TIME)  # NaN не пройдёт


def _valid(db: sqlite3.Connection, has_services: bool) -> bool:
    """Строки чужой копии попадают в рабочую базу как есть, поэтому проверяем каждую:
    имя папки уходит в rmtree/copytree, числа — в Qt и time.localtime."""
    cols = lambda t: {r[1] for r in db.execute(f"PRAGMA table_info({t})")}
    if not set(PROFILE_COLS) <= cols("profiles") or not {"id", "name"} <= cols("groups"):
        return False
    if has_services and not set(SERVICE_COLS) <= cols("services"):
        return False
    for id_, name in db.execute("SELECT id, name FROM groups"):
        if not (_int(id_) and isinstance(name, str)):
            return False
    for row in db.execute(f"SELECT {','.join(PROFILE_COLS)} FROM profiles"):
        p = dict(zip(PROFILE_COLS, row))
        if not (all(isinstance(p[c], str) for c in
                    ("id", "name", "dir_name", "description", "color", "icon", "email", "site"))
                and DIR_NAME.fullmatch(p["dir_name"]) and COLOR.fullmatch(p["color"])
                and _int(p["group_id"], True) and _int(p["favorite"])
                and _time(p["created_at"]) and _time(p["last_launched"], True)):
            return False
    if has_services:
        for row in db.execute(f"SELECT {','.join(SERVICE_COLS)} FROM services"):
            s = dict(zip(SERVICE_COLS, row))
            if not (_int(s["id"]) and all(isinstance(s[c], str) for c in
                                          ("profile_id", "kind", "name", "note", "error"))
                    and _int(s["used"], True) and _int(s["quota"], True)
                    and _time(s["reset_at"], True) and _time(s["checked_at"], True)):
                return False
    return True
