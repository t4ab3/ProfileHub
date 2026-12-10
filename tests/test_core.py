"""Быстрые тесты без Chrome: база, профили, группы, резервные копии."""
import sqlite3

import pytest

from app.config import Settings
from app.database import Database
from app.services.backup import create_backup, list_backups, restore_backup
from app.services.profiles import ProfileError, ProfileService


@pytest.fixture
def svc(tmp_path):
    s = Settings(tmp_path / "settings.json")
    s["profiles_dir"] = str(tmp_path / "ChromeData")
    db = Database(tmp_path / "test.db")
    yield ProfileService(db, s)
    db.close()


def test_create_and_persist(svc, tmp_path):
    p = svc.create("ElevenLabs 1", email="a@b.c", color="#FF0000", icon="🎙️")
    assert svc.profile_path(p).is_dir()
    with pytest.raises(ProfileError):
        svc.create("   ")
    svc.db.close()
    db2 = Database(tmp_path / "test.db")   # «перезапуск программы»
    got = db2.profiles()
    assert [x.name for x in got] == ["ElevenLabs 1"] and got[0].email == "a@b.c"
    svc.db = db2


def test_rename_favorite_groups(svc):
    p = svc.create("Google Work")
    gid = svc.db.add_group("Google")
    p.name, p.favorite, p.group_id = "Google Work 2", True, gid
    svc.update(p)
    got = svc.db.profile(p.id)
    assert got.name == "Google Work 2" and got.favorite and got.group_id == gid
    svc.db.delete_group(gid)
    assert svc.db.profile(p.id).group_id is None  # профиль остаётся без группы


def test_delete_keep_and_with_data(svc):
    a, b = svc.create("A"), svc.create("B")
    (svc.profile_path(a) / "Cookies").write_text("x")
    svc.delete(a, with_data=False)
    assert svc.profile_path(a).exists() and svc.db.profile(a.id) is None
    svc.delete(b, with_data=True)
    assert not svc.profile_path(b).exists()


def test_duplicate_copies_data(svc):
    a = svc.create("A", site="elevenlabs.io")
    (svc.profile_path(a) / "Default-data").write_text("login")
    c = svc.duplicate(a, "A копия")
    assert c.dir_name != a.dir_name and c.site == "elevenlabs.io"
    assert (svc.profile_path(c) / "Default-data").read_text() == "login"


def test_backup_restore(svc, tmp_path):
    svc.create("Первый")
    bdir = tmp_path / "backups"
    b = create_backup(svc.db.conn, bdir)
    svc.create("Второй")
    restore_backup(svc.db.conn, b, bdir)
    assert [p.name for p in svc.db.profiles()] == ["Первый"]
    assert len(list_backups(bdir)) == 2  # исходная + страховочная
    bad = tmp_path / "bad.db"
    sqlite3.connect(bad).execute("CREATE TABLE t(x)")
    with pytest.raises(ValueError):
        restore_backup(svc.db.conn, bad, bdir)


def test_backup_rotation(svc, tmp_path):
    for _ in range(5):
        create_backup(svc.db.conn, tmp_path / "b", keep=3)
    assert len(list_backups(tmp_path / "b")) == 3
