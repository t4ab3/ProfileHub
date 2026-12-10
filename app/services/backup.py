"""Резервные копии базы ProfileHub (только база: данные Chrome хранятся отдельно)."""
import sqlite3
import time
from pathlib import Path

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
    check = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"profiles", "groups"} <= tables:
            raise ValueError("Файл не похож на резервную копию ProfileHub.")
        safety = create_backup(conn, backup_dir, keep=10**6)  # без чистки: не удалить src
        check.backup(conn)
    finally:
        check.close()
    return safety
