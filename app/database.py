"""SQLite-хранилище профилей и групп. Пароли и cookies здесь не хранятся никогда."""
import sqlite3
from dataclasses import astuple, fields
from pathlib import Path

from .models import Group, Profile, Service

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profiles (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    dir_name      TEXT NOT NULL UNIQUE,
    description   TEXT NOT NULL DEFAULT '',
    color         TEXT NOT NULL,
    icon          TEXT NOT NULL,
    email         TEXT NOT NULL DEFAULT '',
    site          TEXT NOT NULL DEFAULT '',
    group_id      INTEGER REFERENCES groups(id) ON DELETE SET NULL,
    favorite      INTEGER NOT NULL DEFAULT 0,
    created_at    REAL NOT NULL,
    last_launched REAL
);
CREATE TABLE IF NOT EXISTS services (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    name       TEXT NOT NULL,
    note       TEXT NOT NULL DEFAULT '',
    used       INTEGER,
    quota      INTEGER,
    reset_at   REAL,
    checked_at REAL,
    error      TEXT NOT NULL DEFAULT ''
);
"""

PROFILE_COLS = [f.name for f in fields(Profile)]
SERVICE_COLS = [f.name for f in fields(Service)]


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.conn = sqlite3.connect(path)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.migrate()

    def migrate(self):
        """Создаёт недостающие таблицы (в т.ч. после восстановления старой резервной копии)."""
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # --- профили ---
    def profiles(self) -> list[Profile]:
        rows = self.conn.execute(f"SELECT {','.join(PROFILE_COLS)} FROM profiles").fetchall()
        return [self._profile(r) for r in rows]

    def profile(self, pid: str) -> Profile | None:
        r = self.conn.execute(f"SELECT {','.join(PROFILE_COLS)} FROM profiles WHERE id=?", (pid,)).fetchone()
        return self._profile(r) if r else None

    def add_profile(self, p: Profile):
        with self.conn:
            self.conn.execute(
                f"INSERT INTO profiles ({','.join(PROFILE_COLS)}) VALUES ({','.join('?' * len(PROFILE_COLS))})",
                astuple(p))

    def update_profile(self, p: Profile):
        cols = [c for c in PROFILE_COLS if c != "id"]
        with self.conn:
            self.conn.execute(f"UPDATE profiles SET {','.join(c + '=?' for c in cols)} WHERE id=?",
                              [getattr(p, c) for c in cols] + [p.id])

    def delete_profile(self, pid: str):
        with self.conn:
            self.conn.execute("DELETE FROM profiles WHERE id=?", (pid,))

    @staticmethod
    def _profile(row) -> Profile:
        p = Profile(*row)
        p.favorite = bool(p.favorite)
        return p

    # --- группы ---
    def groups(self) -> list[Group]:
        return [Group(*r) for r in self.conn.execute("SELECT id, name FROM groups ORDER BY name COLLATE NOCASE")]

    def add_group(self, name: str) -> int:
        with self.conn:
            return self.conn.execute("INSERT INTO groups (name) VALUES (?)", (name,)).lastrowid

    def rename_group(self, gid: int, name: str):
        with self.conn:
            self.conn.execute("UPDATE groups SET name=? WHERE id=?", (name, gid))

    def delete_group(self, gid: int):
        """Профили группы остаются, просто без группы."""
        with self.conn:
            self.conn.execute("DELETE FROM groups WHERE id=?", (gid,))

    # --- сервисы профилей ---
    def services(self, pid: str | None = None) -> list[Service]:
        q = f"SELECT {','.join(SERVICE_COLS)} FROM services"
        rows = self.conn.execute(q + " WHERE profile_id=? ORDER BY id", (pid,)) if pid \
            else self.conn.execute(q + " ORDER BY id")
        return [Service(*r) for r in rows]

    def service(self, sid: int) -> Service | None:
        r = self.conn.execute(f"SELECT {','.join(SERVICE_COLS)} FROM services WHERE id=?", (sid,)).fetchone()
        return Service(*r) if r else None

    def save_service(self, s: Service) -> int:
        cols = [c for c in SERVICE_COLS if c != "id"]
        vals = [getattr(s, c) for c in cols]
        with self.conn:
            if s.id is None:
                s.id = self.conn.execute(
                    f"INSERT INTO services ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals).lastrowid
            else:
                self.conn.execute(f"UPDATE services SET {','.join(c + '=?' for c in cols)} WHERE id=?", vals + [s.id])
        return s.id

    def delete_service(self, sid: int):
        with self.conn:
            self.conn.execute("DELETE FROM services WHERE id=?", (sid,))
