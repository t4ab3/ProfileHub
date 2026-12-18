"""Быстрые тесты без Chrome: база, профили, группы, резервные копии."""
import json
import sqlite3
import time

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
        monkeypatch.setattr(credits._opener, "open", urlopen)

    fake({"character_count": 2000, "character_limit": 10000, "next_character_count_reset_unix": 1800000000})
    assert credits.fetch_elevenlabs("k") == {"used": 2000, "quota": 10000, "reset_at": 1800000000.0}
    fake(code=401, body={"detail": {"status": "missing_permissions"}})
    with pytest.raises(credits.CreditsError, match="User: Read"):
        credits.fetch_elevenlabs("k")
    fake(code=401, body={"detail": {"status": "invalid_api_key"}})
    with pytest.raises(credits.CreditsError, match="не подходит"):
        credits.fetch_elevenlabs("k")


def test_fetch_elevenlabs_rejects_bad_numbers_and_redirects(monkeypatch):
    import io
    import urllib.request
    from app.services import credits

    def answer(body: bytes):
        monkeypatch.setattr(credits._opener, "open", lambda req, timeout: io.BytesIO(body))

    for body in (b'{"character_count": 1, "character_limit": 3000000000}',          # > int для QProgressBar
                 b'{"character_count": 1, "character_limit": 9, "next_character_count_reset_unix": Infinity}',
                 b'{"character_count": 1e999, "character_limit": 9}',
                 b'{"character_count": -1, "character_limit": 9}',
                 b'[1]',
                 b'{"x": "' + b"a" * 70000 + b'"}'):                               # больше MAX_BODY
        answer(body)
        with pytest.raises(credits.CreditsError):
            credits.fetch_elevenlabs("k")
    req = urllib.request.Request("https://api.elevenlabs.io/x", headers={"xi-api-key": "k"})
    assert credits._NoRedirect().redirect_request(req, None, 302, "", {}, "http://evil.test/") is None


def _crafted_backup(tmp_path, svc, **row):
    """Копия настоящей базы, в которой у одного профиля подменены поля."""
    p = svc.create("Жертва")
    src = create_backup(svc.db.conn, tmp_path / "src")
    c = sqlite3.connect(src)
    for col, val in row.items():
        c.execute(f"UPDATE profiles SET {col}=? WHERE id=?", (val, p.id))
    c.commit()
    c.close()
    return src


@pytest.mark.parametrize("row", [{"dir_name": "../../../../Documents"}, {"dir_name": ""},
                                 {"dir_name": "/Users"}, {"color": "#12"}, {"color": "red"},
                                 {"created_at": float("inf")}, {"description": b"x"}])
def test_restore_rejects_crafted_rows(svc, tmp_path, row):
    src = _crafted_backup(tmp_path, svc, **row)
    before = [p.dir_name for p in svc.db.profiles()]
    with pytest.raises(ValueError):
        restore_backup(svc.db.conn, src, tmp_path / "b")
    assert [p.dir_name for p in svc.db.profiles()] == before   # текущая база не тронута


def test_restore_rejects_crafted_services_and_columns(svc, tmp_path):
    src = _crafted_backup(tmp_path, svc)
    c = sqlite3.connect(src)
    pid = c.execute("SELECT id FROM profiles").fetchone()[0]
    c.execute("INSERT INTO services (profile_id, kind, name, quota) VALUES (?, 'elevenlabs', 'x', ?)",
              (pid, 3_000_000_000))
    c.commit()
    c.close()
    with pytest.raises(ValueError):
        restore_backup(svc.db.conn, src, tmp_path / "b")
    narrow = tmp_path / "narrow.db"
    c = sqlite3.connect(narrow)
    c.executescript("CREATE TABLE groups (id INTEGER PRIMARY KEY, name TEXT);"
                    "CREATE TABLE profiles (id TEXT PRIMARY KEY, name TEXT);")
    c.close()
    with pytest.raises(ValueError):
        restore_backup(svc.db.conn, narrow, tmp_path / "b")


def test_restore_path_with_query_chars(svc, tmp_path):
    svc.create("Первый")
    b = create_backup(svc.db.conn, tmp_path / "b")
    odd = tmp_path / "копия?mode=rwc#x.db"
    odd.write_bytes(b.read_bytes())
    restore_backup(svc.db.conn, odd, tmp_path / "b")
    assert [p.name for p in svc.db.profiles()] == ["Первый"]


def test_bad_dir_name_never_reaches_filesystem(svc, tmp_path):
    from app.services.profiles import ProfileError
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "file").write_text("x")
    p = svc.create("Подмена")
    p.dir_name = str(victim)
    svc.db.conn.execute("UPDATE profiles SET dir_name=? WHERE id=?", (p.dir_name, p.id))
    for action in (lambda: svc.delete(p, with_data=True), lambda: svc.duplicate(p, "копия"),
                   lambda: svc.launch(p)):
        with pytest.raises(ProfileError):
            action()
    assert (victim / "file").exists()


def test_site_cannot_become_chrome_switch():
    from app.services.chrome import normalize_url
    assert normalize_url("elevenlabs.io, x.com") == "https://elevenlabs.io"
    for bad in ("--proxy-server=http://a:8080", "--renderer-cmd-prefix=/bin/sh;x://", "file:///etc/passwd", "http://"):
        assert normalize_url(bad) == ""


def test_idle_chrome_is_quit_after_last_window(tmp_path, monkeypatch):
    from app.services.chrome import ChromeController
    c = ChromeController("/x", tmp_path)
    quits = []
    monkeypatch.setattr(c, "is_running", lambda: True)
    monkeypatch.setattr(c, "quit", lambda: quits.append(1) or True)
    assert not c.quit_if_idle(set())                 # Chrome был пуст с самого начала — не трогаем
    c._launched_at = time.monotonic()
    assert not c.quit_if_idle(set()) and not c.quit_if_idle({"PH-aaaaaaaaaaaa"})
    assert not c.quit_if_idle(set())                 # профиль только что запущен: ждём загрузки
    c._launched_at -= 60
    assert not c.quit_if_idle(set())                 # первый пустой опрос — ещё рано
    assert c.quit_if_idle(set()) and quits == [1]    # второй подряд — закрываем
    assert not c.quit_if_idle(set())                 # и больше не дёргаем


def test_profile_picker_hidden_before_launch(tmp_path):
    from app.services.chrome import ChromeController
    (tmp_path / "Local State").write_text('{"profile": {"info_cache": {}}}')
    ChromeController("/x", tmp_path)._hide_profile_picker()
    state = json.loads((tmp_path / "Local State").read_text())
    assert state["browser"]["show_profile_picker_on_startup"] is False and "profile" in state
