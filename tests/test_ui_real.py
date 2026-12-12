"""Сквозная проверка интерфейса с настоящим Chrome: кнопки окна вызывают реальные действия.
Диалоги подтверждения автоматически отвечают «Да»."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox  # noqa: E402

from app.config import Settings  # noqa: E402
from app.database import Database  # noqa: E402
from app.services.chrome import find_chrome  # noqa: E402
from app.services.profiles import ProfileService  # noqa: E402
from app.ui import dialogs, main_window  # noqa: E402

pytestmark = pytest.mark.skipif(not find_chrome(), reason="Google Chrome не установлен")


def wait(cond, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        QTest.qWait(300)
        if cond():
            return True
    return False


def test_window_flows(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: QMessageBox.Ok)
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: shown.append(box.text()) or 0)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Копия", True))
    monkeypatch.setattr(main_window, "get_text", lambda *a, **k: ("Копия", True))
    s = Settings(tmp_path / "s.json")
    s["profiles_dir"] = str(tmp_path / "ChromeData")
    db = Database(tmp_path / "t.db")
    svc = ProfileService(db, s)
    gid = db.add_group("ElevenLabs")
    a = svc.create("EL 1", group_id=gid)
    b = svc.create("EL 2", group_id=gid)
    c = svc.create("Другой")
    w = main_window.MainWindow(svc)
    w.show()
    try:
        w._select(("group", gid))
        assert set(w.cards) == {a.id, b.id}

        w.launch_group()                                   # «Запустить все»
        assert wait(lambda: w.running == {a.id, b.id}), w.running
        assert w.cards[a.id].button.text() == "Закрыть"

        w._select(("all",))
        w.cards[c.id].button.click()                       # «Запустить» на карточке
        assert wait(lambda: c.id in w.running)

        w._select(("group", gid))
        w.close_group()      # открыт и «Другой» → только объяснение, ничего не закрыто
        QTest.qWait(1500)
        assert w.running == {a.id, b.id, c.id}
        assert shown and "другие профили" in shown[-1]

        w.cards[a.id].button.click()                       # «Закрыть» → тоже объяснение
        assert w.running == {a.id, b.id, c.id}

        svc.chrome.quit()                                  # «Закрыть весь Chrome»
        assert wait(lambda: w.running == set()), w.running

        w._select(("recent",))
        assert set(w.cards) == {a.id, b.id, c.id}

        w.duplicate(a)                                     # «Дублировать»
        copy = next(p for p in db.profiles() if p.name == "Копия")

        monkeypatch.setattr(main_window, "ask_delete", lambda *x: "data")
        w.delete(copy)                                     # «Удалить с данными»
        assert db.profile(copy.id) is None and not svc.profile_path(copy).exists()
        w.launch(c)
        assert wait(lambda: c.id in w.running)
        w.delete(svc.db.profile(c.id))                     # запущенный удалить нельзя
        assert db.profile(c.id) is not None
    finally:
        w.close()
        svc.chrome.quit()
        wait(lambda: not svc.chrome.is_running())
        db.close()
