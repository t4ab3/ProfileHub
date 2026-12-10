"""Проверка на НАСТОЯЩЕМ Google Chrome (откроет окна примерно на полминуты).
Запуск: .venv/bin/pytest tests/test_chrome_real.py
Ваш обычный Chrome и его данные не затрагиваются: используется временная папка.

«Вход в аккаунт» имитирует локальный сайт: /login ставит постоянную cookie (как сайты после
входа), /check запоминает, какую cookie прислал браузер. Chrome при этом ничем не управляется."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.config import Settings
from app.database import Database
from app.services.chrome import find_chrome
from app.services.profiles import ProfileError, ProfileService

pytestmark = pytest.mark.skipif(not find_chrome(), reason="Google Chrome не установлен")
seen = {}   # имя профиля из адреса -> cookie, которую прислал браузер


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        path, _, who = self.path.partition("?")
        self.send_response(200)
        if path == "/login":
            self.send_header("Set-Cookie", f"session={who}; Max-Age=2592000; Path=/")
        else:
            seen[who] = self.headers.get("Cookie", "")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"<title>ok</title>ok")

    def log_message(self, *a):
        pass


def wait(cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.5)
    return False


@pytest.fixture
def site():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


@pytest.fixture
def svc(tmp_path):
    s = Settings(tmp_path / "settings.json")
    s["profiles_dir"] = str(tmp_path / "ChromeData")
    db = Database(tmp_path / "t.db")
    service = ProfileService(db, s)
    yield service
    if service.chrome.is_running():
        service.chrome.quit()
        wait(lambda: not service.chrome.is_running())
    db.close()


def test_full_cycle(svc, site):
    a = svc.create("Тест A")
    b = svc.create("Тест B")

    # 1. Вход в A, затем B — оба одновременно, в одном процессе Chrome
    svc.launch(a, f"{site}/login?A")
    assert wait(lambda: a.id in svc.running_ids()), "профиль A не запустился"
    pid = svc.chrome.pid()
    svc.launch(b, f"{site}/check?B-first")
    assert wait(lambda: svc.running_ids() == {a.id, b.id}), "профиль B не запустился"
    assert svc.chrome.pid() == pid, "должен быть один экземпляр Chrome"
    assert wait(lambda: "B-first" in seen)
    assert "session" not in seen["B-first"], "профили не должны видеть cookies друг друга"
    assert svc.db.profile(a.id).last_launched

    # 2. Закрыть один A нельзя, пока открыт B (программа предложит закрыть весь Chrome)
    assert not svc.close([a])
    assert svc.running_ids() == {a.id, b.id}

    # 3. Полное закрытие Chrome и новый запуск — вход в A сохранился
    assert svc.close([a, b])
    assert wait(lambda: not svc.chrome.is_running()), "Chrome не закрылся штатно"
    assert svc.running_ids() == set()
    svc.launch(a, f"{site}/check?A-after")
    assert wait(lambda: "A-after" in seen), "профиль A не открыл сайт"
    assert seen["A-after"] == "session=A", "вход потерялся после перезапуска Chrome"

    # 4. Удалить запущенный профиль нельзя
    with pytest.raises(ProfileError):
        svc.delete(a, with_data=True)

    # 5. Если открыт только этот профиль — «Закрыть» закрывает его
    assert svc.close([a])
    assert wait(lambda: not svc.chrome.is_running())
