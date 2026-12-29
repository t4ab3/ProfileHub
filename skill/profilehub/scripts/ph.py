#!/usr/bin/env python3
"""ph — сервисы и кредиты ProfileHub для Claude Code.

Ключи берутся из Связки ключей macOS (там их хранит ProfileHub) и передаются
только в переменную окружения запускаемой команды. На экран ключ не выводится никогда.

  ph.py list [--kind K] [--json]            сервисы, остаток кредитов, когда обновятся
  ph.py refresh [ID ...]                    проверить кредиты сейчас (все или выбранные)
  ph.py pick KIND [--need N] [--refresh]    какой сервис взять под задачу
  ph.py run (ID | --pick KIND [--need N]) [--env NAME] -- команда ...
                                            запустить команду с ключом в окружении
  ph.py profiles [--json]                   профили Chrome и есть ли в них расширение Claude
  ph.py open ПРОФИЛЬ [URL]                  открыть профиль в Chrome (как кнопка «Запустить»)
"""
import argparse
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from pathlib import Path

APP_DIR = Path(os.environ.get("PROFILEHUB_HOME", Path.home() / "Library/Application Support/ProfileHub"))
DB_PATH = APP_DIR / "profilehub.db"
KEYCHAIN = "ProfileHub"
CHECKABLE = {"elevenlabs"}                       # где ProfileHub умеет проверять кредиты
ENV_NAMES = {"elevenlabs": "ELEVENLABS_API_KEY"}
MAX_INT, MAX_TIME, MAX_BODY = 2**31 - 1, 32503680000.0, 64 * 1024


def die(msg: str, code: int = 1):
    print(f"ph: {msg}", file=sys.stderr)
    sys.exit(code)


def db() -> sqlite3.Connection:
    if not DB_PATH.exists():
        die(f"база ProfileHub не найдена: {DB_PATH}. Программа установлена и запускалась?")
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def services(conn, kind: str | None = None) -> list[dict]:
    q = ("SELECT s.id, s.profile_id, s.kind, s.name, s.note, s.used, s.quota, s.reset_at, s.checked_at,"
         " s.error, p.name AS profile, p.email FROM services s JOIN profiles p ON p.id = s.profile_id")
    rows = [dict(r) for r in conn.execute(q + (" WHERE s.kind=?" if kind else "") + " ORDER BY s.id",
                                          (kind,) if kind else ())]
    for r in rows:
        r["left"] = None if r["used"] is None or r["quota"] is None else max(0, r["quota"] - r["used"])
        r["has_key"] = has_key(r)
    return rows


def _account(sv) -> str:
    return f"{sv['profile_id']}/{sv['id']}"      # так же, как в ProfileHub (credits._account)


def has_key(sv) -> bool:
    # без -w: только наличие записи, пароль не читается и macOS не спрашивает доступ
    return subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN, "-a", _account(sv)],
                          capture_output=True).returncode == 0


def read_key(sv) -> str:
    r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN, "-a", _account(sv), "-w"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        die(f"нет ключа для сервиса {sv['id']} ({sv['name']} · {sv['profile']}), "
            "или доступ к Связке ключей не разрешён. Ключ добавляется в ProfileHub: «Изменить профиль» → Сервисы.")
    return r.stdout.strip()


# --- проверка кредитов (та же логика, что в ProfileHub: без перенаправлений, ответ до 64 КБ) ---
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _read_json(r):
    body = r.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise ValueError
    return json.loads(body)


def fetch_elevenlabs(key: str) -> dict:
    req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription",
                                 headers={"xi-api-key": key, "Accept": "application/json"})
    try:
        with _opener.open(req, timeout=15) as r:
            data = _read_json(r)
    except urllib.error.HTTPError as e:
        try:
            detail = _read_json(e).get("detail", {})
        except (ValueError, AttributeError):
            detail = {}
        status = detail.get("status", "") if isinstance(detail, dict) else ""
        if e.code == 401:
            raise RuntimeError("ключу не хватает права «User: Read»" if "permission" in status else "ключ не подходит")
        raise RuntimeError("слишком много запросов" if e.code == 429 else f"ошибка сервиса ({e.code})")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise RuntimeError("нет связи с ElevenLabs")
    except ValueError:
        raise RuntimeError("непонятный ответ сервиса")
    try:
        out = {"used": int(data["character_count"]), "quota": int(data["character_limit"]),
               "reset_at": float(data["next_character_count_reset_unix"])
               if data.get("next_character_count_reset_unix") else None}
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        raise RuntimeError("непонятный ответ сервиса")
    if not (0 <= out["used"] <= MAX_INT and 0 <= out["quota"] <= MAX_INT
            and (out["reset_at"] is None or 0 < out["reset_at"] < MAX_TIME)):
        raise RuntimeError("непонятный ответ сервиса")
    return out


def refresh_one(conn, sv: dict) -> dict:
    """Проверяет кредиты и записывает их в базу ProfileHub (программа покажет их при следующем обновлении)."""
    if sv["kind"] not in CHECKABLE or not sv["has_key"]:
        return sv
    error = ""
    try:
        res = fetch_elevenlabs(read_key(sv))
        sv.update(res)
        sv["left"] = max(0, res["quota"] - res["used"])
    except RuntimeError as e:
        error = str(e)
    sv["error"], sv["checked_at"] = error, time.time()
    with conn:
        conn.execute("UPDATE services SET used=?, quota=?, reset_at=?, checked_at=?, error=? WHERE id=?",
                     (sv["used"], sv["quota"], sv["reset_at"], sv["checked_at"], error, sv["id"]))
    return sv


# --- вывод ---
def when(ts) -> str:
    if not ts:
        return "—"
    days = (ts - time.time()) / 86400
    rel = "сегодня" if abs(days) < 1 else (f"через {round(days)} дн." if days > 0 else f"{round(-days)} дн. назад")
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(ts)) + f" ({rel})"


def show(rows: list[dict], as_json: bool):
    if as_json:
        keep = ("id", "kind", "name", "profile", "email", "note", "used", "quota", "left",
                "reset_at", "checked_at", "error", "has_key")
        print(json.dumps([{k: r[k] for k in keep} for r in rows], ensure_ascii=False, indent=2))
        return
    if not rows:
        print("Сервисов нет. Добавьте их в ProfileHub: «Изменить профиль» → Сервисы.")
        return
    for r in rows:
        credits = f"{r['left']} из {r['quota']}" if r["left"] is not None else "не проверено"
        line = f"[{r['id']}] {r['name']} · профиль «{r['profile']}» · осталось {credits}"
        line += f" · обновятся {when(r['reset_at'])}" if r["reset_at"] else ""
        line += f" · проверено {when(r['checked_at'])}" if r["checked_at"] else ""
        line += "" if r["has_key"] else " · КЛЮЧА НЕТ"
        line += f" · ошибка: {r['error']}" if r["error"] else ""
        print(line)


def pick(conn, kind: str, need: int, refresh: bool) -> dict:
    rows = [r for r in services(conn, kind) if r["has_key"]]
    if not rows:
        die(f"нет сервисов «{kind}» с ключом. Добавьте ключ в ProfileHub.")
    if refresh:
        rows = [refresh_one(conn, r) for r in rows]
    ok = [r for r in rows if not r["error"] and r["left"] is not None and r["left"] >= need]
    if not ok:
        best = max((r["left"] or 0 for r in rows), default=0)
        die(f"ни в одном сервисе «{kind}» нет {need} кредитов (больше всего — {best}). "
            "Ближайшее обновление: " + when(min((r["reset_at"] for r in rows if r["reset_at"]), default=None)), 2)
    # сначала тот, где кредиты обновятся раньше: их всё равно сгорит, остальные сбережём
    ok.sort(key=lambda r: (r["reset_at"] or float("inf"), -r["left"]))
    return ok[0]


# --- профили Chrome ---
CLAUDE_EXT = "fcoeoabgfenejglbffodgkkbkcdhcgfn"   # Claude in Chrome
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def settings() -> dict:
    try:
        return json.loads((APP_DIR / "settings.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def profiles(conn) -> list[dict]:
    root = Path(settings().get("profiles_dir") or APP_DIR / "ChromeData")
    rows = [dict(r) for r in conn.execute("SELECT id, name, dir_name, description, email, site FROM profiles ORDER BY name")]
    for r in rows:
        r["claude"] = (root / r["dir_name"] / "Extensions" / CLAUDE_EXT).is_dir()
    return rows


def find_profile(rows: list[dict], query: str) -> dict:
    """Точное имя или почта, иначе единственное совпадение по части: чужой аккаунт открыть нельзя."""
    q = query.casefold()
    hits = [r for r in rows if q in (r["name"].casefold(), r["email"].casefold())] \
        or [r for r in rows if q in r["name"].casefold() or q in r["email"].casefold()]
    if len(hits) != 1:
        die((f"под «{query}» подходит несколько профилей: " if hits else f"профиля «{query}» нет. Есть: ")
            + ", ".join(r["name"] for r in hits or rows))
    return hits[0]


def open_profile(conn, p: dict, url: str):
    if not re.fullmatch(r"PH-[0-9a-f]{12}", p["dir_name"]):
        die("у профиля неверное имя папки")
    if url:
        url = url if "://" in url else "https://" + url
        if urlsplit(url).scheme.lower() not in ("http", "https") or not urlsplit(url).netloc:
            die("открыть можно только адрес сайта (http или https)")
    s = settings()
    chrome = s.get("chrome_path") or CHROME
    if chrome.endswith(".app"):
        chrome += "/Contents/MacOS/Google Chrome"
    if not os.access(chrome, os.X_OK):
        die(f"Google Chrome не найден: {chrome}")
    # те же аргументы, что в ProfileHub: без управляющего порта, иначе Google блокирует вход
    subprocess.Popen([chrome, f"--user-data-dir={s.get('profiles_dir') or APP_DIR / 'ChromeData'}",
                      f"--profile-directory={p['dir_name']}", "--no-first-run", "--no-default-browser-check",
                      f"--window-name={p['name']}", *(["--", url] if url else [])],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    with conn:
        conn.execute("UPDATE profiles SET last_launched=? WHERE id=?", (time.time(), p["id"]))
    print(f"открываю «{p['name']}» · {p['email'] or 'без почты'} · расширение Claude: "
          + ("есть" if p["claude"] else "НЕТ, управлять страницами не получится"))


def main():
    ap = argparse.ArgumentParser(prog="ph.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("--kind"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("refresh"); p.add_argument("ids", nargs="*", type=int); p.add_argument("--json", action="store_true")
    p = sub.add_parser("pick"); p.add_argument("kind"); p.add_argument("--need", type=int, default=1)
    p.add_argument("--refresh", action="store_true"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("run"); p.add_argument("id", nargs="?", type=int); p.add_argument("--pick")
    p.add_argument("--need", type=int, default=1); p.add_argument("--env")
    p = sub.add_parser("profiles"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("open"); p.add_argument("profile"); p.add_argument("url", nargs="?", default="")
    argv = sys.argv[1:]
    cmd = argv[argv.index("--") + 1:] if "--" in argv else []   # всё после «--» — команда, её не разбираем
    a = ap.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    conn = db()

    if a.cmd == "profiles":
        rows = profiles(conn)
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            for r in rows:
                print(f"{r['name']} · {r['email'] or 'без почты'} · {r['site'] or 'без сайта'} · расширение Claude: "
                      + ("есть" if r["claude"] else "нет"))
    elif a.cmd == "open":
        open_profile(conn, find_profile(profiles(conn), a.profile), a.url)
    elif a.cmd == "list":
        show(services(conn, a.kind), a.json)
    elif a.cmd == "refresh":
        rows = [r for r in services(conn) if not a.ids or r["id"] in a.ids]
        show([refresh_one(conn, r) for r in rows], a.json)
    elif a.cmd == "pick":
        show([pick(conn, a.kind, a.need, a.refresh)], a.json)
    elif a.cmd == "run":
        if not cmd:
            die("после -- нужна команда, например: ph.py run 2 -- python3 tts.py")
        if a.id is None and not a.pick:
            die("укажите номер сервиса или --pick KIND")
        if a.pick:
            sv = pick(conn, a.pick, a.need, refresh=True)
        else:
            sv = next((r for r in services(conn) if r["id"] == a.id), None) or die(f"нет сервиса с номером {a.id}")
        env = dict(os.environ)
        key = read_key(sv)
        env["PROFILEHUB_API_KEY"] = key
        env[a.env or ENV_NAMES.get(sv["kind"], "API_KEY")] = key
        print(f"ph: ключ сервиса [{sv['id']}] {sv['name']} · профиль «{sv['profile']}», "
              f"осталось {sv['left'] if sv['left'] is not None else '?'}", file=sys.stderr)
        code = subprocess.run(cmd, env=env).returncode
        sv = refresh_one(conn, sv)
        if sv["kind"] in CHECKABLE:
            print(f"ph: после запуска осталось {sv['left']} из {sv['quota']}"
                  + (f", ошибка проверки: {sv['error']}" if sv["error"] else ""), file=sys.stderr)
        sys.exit(code)


if __name__ == "__main__":
    main()
