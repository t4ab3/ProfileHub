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


# --- сервисы и кредиты ---
class FakeKeyring:
    """Вместо настоящей Связки ключей — словарь, чтобы тесты её не трогали."""
    def __init__(self):
        self.d = {}

    def get_password(self, s, a):
        return self.d.get((s, a))

    def set_password(self, s, a, v):
        self.d[(s, a)] = v

    def delete_password(self, s, a):
        del self.d[(s, a)]


@pytest.fixture
def keys(monkeypatch):
    from app.services import credits
    kr = FakeKeyring()
    monkeypatch.setattr(credits, "_keyring", lambda: kr)
    return kr


def test_services_keys_lifecycle(svc, keys):
    from app.services.credits import get_key
    p = svc.create("ElevenLabs 1")
    svc.save_services(p.id, [dict(id=None, kind="elevenlabs", name="ElevenLabs", note="API", key="sk-1"),
                             dict(id=None, kind="custom", name="Suno", note="сайт", key=None)])
    el, suno = svc.db.services(p.id)
    assert (el.name, suno.name, get_key(el), get_key(suno)) == ("ElevenLabs", "Suno", "sk-1", "")
    assert [s.id for s, _ in svc.checkable()] == [el.id]           # проверять кредиты можно только у ElevenLabs

    svc.apply_credits(el.id, {"used": 1500, "quota": 10000, "reset_at": None})
    assert svc.db.service(el.id).left == 8500
    svc.save_services(p.id, [dict(id=el.id, kind="elevenlabs", name="ElevenLabs", note="API", key=None)])
    assert get_key(el) == "sk-1" and svc.db.service(el.id).left == 8500   # ключ не трогали — всё на месте
    assert svc.db.service(suno.id) is None                                    # убранный сервис удалён
    svc.save_services(p.id, [dict(id=el.id, kind="elevenlabs", name="ElevenLabs", key="sk-2")])
    assert get_key(el) == "sk-2" and svc.db.service(el.id).left is None    # новый ключ — старый остаток сброшен

    copy = svc.duplicate(p, "копия")
    (csv,) = svc.db.services(copy.id)
    assert get_key(csv) == "sk-2" and csv.id != el.id                     # копия — с тем же ключом

    svc.delete(p, with_data=False)
    assert get_key(el) == "" and svc.db.services(p.id) == []              # ключ ушёл вместе с профилем
    assert get_key(csv) == "sk-2"


def test_restore_old_backup_adds_new_tables(svc, tmp_path, keys):
    old = tmp_path / "old.db"
    c = sqlite3.connect(old)
    c.executescript("CREATE TABLE groups (id INTEGER PRIMARY KEY, name TEXT);"
                    "CREATE TABLE profiles (id TEXT PRIMARY KEY, name TEXT, dir_name TEXT, description TEXT,"
                    " color TEXT, icon TEXT, email TEXT, site TEXT, group_id INTEGER, favorite INTEGER,"
                    " created_at REAL, last_launched REAL);")
    c.close()
    restore_backup(svc.db.conn, old, tmp_path / "b")
    svc.db.migrate()
    assert svc.db.services() == []


def test_fetch_elevenlabs(monkeypatch):
    import io
    import json
    import urllib.error
    from app.services import credits

    def fake(resp=None, code=None, body=None):
        def urlopen(req, timeout):
            assert req.full_url == "https://api.elevenlabs.io/v1/user/subscription"
            assert req.get_header("Xi-api-key") == "k"
            if code:
                raise urllib.error.HTTPError(req.full_url, code, "", {}, io.BytesIO(json.dumps(body).encode()))
            return io.BytesIO(json.dumps(resp).encode())
        monkeypatch.setattr(credits.urllib.request, "urlopen", urlopen)

    fake({"character_count": 2000, "character_limit": 10000, "next_character_count_reset_unix": 1800000000})
    assert credits.fetch_elevenlabs("k") == {"used": 2000, "quota": 10000, "reset_at": 1800000000.0}
    fake(code=401, body={"detail": {"status": "missing_permissions"}})
    with pytest.raises(credits.CreditsError, match="User: Read"):
        credits.fetch_elevenlabs("k")
    fake(code=401, body={"detail": {"status": "invalid_api_key"}})
    with pytest.raises(credits.CreditsError, match="не подходит"):
        credits.fetch_elevenlabs("k")
