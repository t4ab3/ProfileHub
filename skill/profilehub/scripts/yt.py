#!/usr/bin/env python3
"""yt — публикация роликов на YouTube от имени профилей ProfileHub (официальный YouTube Data API).

Разрешения Google хранятся в Связке ключей macOS и на экран не выводятся.

  yt.py setup client_secret.json         один раз: OAuth-клиент из Google Cloud (тип «Desktop app»)
  yt.py connect ПРОФИЛЬ                  один раз на канал: окно разрешения откроется в этом профиле
  yt.py status                           какие каналы подключены
  yt.py upload ПРОФИЛЬ ФАЙЛ --title T [--description D | --description-file F] [--tags a,b]
        [--privacy private|unlisted|public] [--publish-at 2027-01-15T18:00:00+02:00]
        [--thumbnail F] [--category N] [--kids]
"""
import argparse
import base64
import hashlib
import http.server
import json
import mimetypes
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import ph

KEYCHAIN = "ProfileHub YouTube"
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com"
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
CHUNK = 8 * 1024 * 1024   # кратно 256 КБ — требование YouTube
RETRY = {500, 502, 503, 504}


# --- Связка ключей ---
def store(account: str, data: dict):
    # через stdin и в hex: секрет не виден в списке процессов и не ломает кавычки
    line = f'add-generic-password -U -s "{KEYCHAIN}" -a "{account}" -X {json.dumps(data).encode().hex()}\n'
    r = subprocess.run(["security", "-i"], input=line, capture_output=True, text=True)
    if r.returncode or load(account) != data:
        ph.die("не удалось сохранить разрешение в Связку ключей")


def load(account: str) -> dict | None:
    r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN, "-a", account, "-w"],
                       capture_output=True, text=True)
    try:
        return json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        return None


# --- запросы ---
class ApiError(Exception):
    def __init__(self, code: int, text: str):
        super().__init__(text)
        self.code = code


def request(url: str, method="GET", data: bytes | None = None, headers=None, timeout=120):
    """(код, заголовки, тело). 308 — обычный ответ докачки, а не перенаправление."""
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with ph._opener.open(req, timeout=timeout) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        body = e.read()
        if e.code == 308:
            return e.code, e.headers, body
        try:
            err = json.loads(body)
            err = err.get("error_description") or err["error"]
            text = err if isinstance(err, str) else err.get("message", "")
        except (ValueError, KeyError, AttributeError, TypeError):
            text = ""
        raise ApiError(e.code, f"{text or 'ошибка сервера'} ({e.code})") from None


def client() -> dict:
    return load("client") or ph.die("YouTube не настроен: нужен файл client_secret.json, команда yt.py setup")


def token_request(**fields) -> dict:
    c = client()
    return json.loads(request(TOKEN, "POST", urlencode(
        {"client_id": c["client_id"], "client_secret": c["client_secret"], **fields}).encode())[2])


def access_token(profile: dict) -> str:
    saved = load(profile["id"]) or ph.die(f"YouTube не подключён к профилю «{profile['name']}»: yt.py connect")
    try:
        return token_request(grant_type="refresh_token", refresh_token=saved["refresh_token"])["access_token"]
    except ApiError as e:
        ph.die(f"Google не принял разрешение профиля «{profile['name']}»: {e}. Подключите заново: yt.py connect")


def channel(token: str) -> dict:
    items = json.loads(request(f"{API}/youtube/v3/channels?part=snippet&mine=true",
                               headers={"Authorization": f"Bearer {token}"})[2]).get("items")
    if not items:
        ph.die("в этом аккаунте Google нет канала YouTube")
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"]}


# --- команды ---
def setup(path: str):
    try:
        c = json.loads(Path(path).expanduser().read_text("utf-8"))["installed"]
        data = {"client_id": c["client_id"], "client_secret": c["client_secret"]}
    except (OSError, ValueError, KeyError, TypeError):
        ph.die("нужен client_secret.json от OAuth-клиента типа «Desktop app»")
    store("client", data)
    print("OAuth-клиент сохранён в Связке ключей. Файл client_secret.json можно удалить.")


def connect(conn, profile: dict):
    cid = client()["client_id"]
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    got = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            ok = q.get("state") == state and ("code" in q or "error" in q)   # чужие запросы не принимаем
            if ok:
                got.update(q)
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Готово, вкладку можно закрыть.".encode() if ok else b"")

        def log_message(self, *a):
            pass   # в адресе код доступа

    srv = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    srv.timeout = 5
    redirect = f"http://127.0.0.1:{srv.server_port}"
    ph.open_profile(conn, profile, AUTH + "?" + urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
        "access_type": "offline", "prompt": "consent", "login_hint": profile["email"]}))
    print("Подтвердите доступ в открывшемся окне Google (жду до 9 минут)…", flush=True)
    end = time.monotonic() + 540
    while not got and time.monotonic() < end:
        srv.handle_request()
    srv.server_close()
    if "code" not in got:
        ph.die("доступ не выдан: " + got.get("error", "время вышло"))
    t = token_request(grant_type="authorization_code", code=got["code"], redirect_uri=redirect, code_verifier=verifier)
    if "refresh_token" not in t:
        ph.die("Google не дал постоянное разрешение, повторите connect")
    ch = channel(t["access_token"])
    store(profile["id"], {"refresh_token": t["refresh_token"], "channel": ch})
    print(f"подключено: профиль «{profile['name']}» → канал «{ch['title']}»")


def status(rows: list[dict]):
    print("OAuth-клиент:", "есть" if load("client") else "НЕТ (yt.py setup)")
    for p in rows:
        saved = load(p["id"])
        print(f"{p['name']} · " + (f"канал «{saved['channel']['title']}»" if saved else "YouTube не подключён"))


def send_file(url: str, path: Path, size: int) -> dict:
    """Загрузка с докачкой: после сбоя спрашиваем, сколько байт дошло, и продолжаем тот же ролик."""
    offset, fails, ask = 0, 0, False
    with path.open("rb") as f:
        while True:
            try:
                if ask:
                    data, rng = b"", f"bytes */{size}"
                else:
                    f.seek(offset)
                    data = f.read(CHUNK)
                    rng = f"bytes {offset}-{offset + len(data) - 1}/{size}"
                code, headers, body = request(url, "PUT", data, {"Content-Range": rng}, 300)
            except (ApiError, OSError) as e:
                if isinstance(e, ApiError) and e.code not in RETRY:
                    raise
                fails += 1
                if fails > 6:
                    ph.die("связь с YouTube прервалась. Ролик мог загрузиться не полностью: "
                           "проверьте YouTube Studio, прежде чем повторять")
                time.sleep(2 ** fails)
                ask = True
                continue
            if code in (200, 201):
                return json.loads(body)
            new = int(headers["Range"].rsplit("-", 1)[1]) + 1 if headers.get("Range") else 0
            if new > offset:
                fails = 0
            offset, ask = new, False
            print(f"загружено {offset * 100 // size}%", file=sys.stderr, flush=True)


def upload(profile: dict, a):
    path = Path(a.file).expanduser()
    if not path.is_file() or not path.stat().st_size:
        ph.die(f"файл не найден или пуст: {path}")
    if not (mimetypes.guess_type(path.name)[0] or "").startswith("video/"):
        ph.die(f"это не видео: {path.name}")
    thumb = Path(a.thumbnail).expanduser() if a.thumbnail else None
    if thumb and not (thumb.is_file() and thumb.stat().st_size <= 2 * 1024 * 1024):
        ph.die("обложка не найдена или больше 2 МБ")
    desc = Path(a.description_file).expanduser().read_text("utf-8") if a.description_file else a.description
    title = a.title.strip()
    if not title or len(title) > 100 or len(desc.encode()) > 5000 or set("<>") & set(title + desc):
        ph.die("название — от 1 до 100 символов, описание — до 5000 байт, без знаков < и >")
    st = {"privacyStatus": a.privacy, "selfDeclaredMadeForKids": a.kids}
    if a.publish_at:
        try:
            at = datetime.fromisoformat(a.publish_at)
        except ValueError:
            ph.die("дата нужна в виде 2027-01-15T18:00:00+02:00")
        if at.tzinfo is None or at <= datetime.now(timezone.utc):
            ph.die("у даты должен быть часовой пояс, и она должна быть в будущем")
        st.update(privacyStatus="private", publishAt=at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))

    token = access_token(profile)
    saved, now = load(profile["id"])["channel"], channel(token)
    if saved["id"] != now["id"]:
        ph.die(f"канал сменился: был «{saved['title']}», стал «{now['title']}». Подключите заново: yt.py connect")
    print(f"канал «{now['title']}» · {path.name} · {path.stat().st_size / 1048576:.1f} МБ", file=sys.stderr, flush=True)
    auth = {"Authorization": f"Bearer {token}"}
    meta = {"snippet": {"title": title, "description": desc, "categoryId": a.category,
                        "tags": [t.strip() for t in a.tags.split(",") if t.strip()]}, "status": st}
    size = path.stat().st_size
    _, headers, _ = request(f"{API}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", "POST",
                            json.dumps(meta).encode(),
                            {**auth, "Content-Type": "application/json; charset=UTF-8",
                             "X-Upload-Content-Length": str(size),
                             "X-Upload-Content-Type": mimetypes.guess_type(path.name)[0]})
    v = send_file(headers["Location"], path, size)
    result = {"url": f"https://youtu.be/{v['id']}", "channel": now["title"], "title": title,
              "privacy": v.get("status", {}).get("privacyStatus"), "publish_at": st.get("publishAt")}
    if thumb:
        try:
            request(f"{API}/upload/youtube/v3/thumbnails/set?videoId={v['id']}", "POST", thumb.read_bytes(),
                    {**auth, "Content-Type": mimetypes.guess_type(thumb.name)[0] or "image/jpeg"})
        except (ApiError, OSError) as e:   # ролик уже загружен: не выдаём это за провал загрузки
            result["thumbnail_error"] = str(e)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(prog="yt.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup").add_argument("file")
    sub.add_parser("connect").add_argument("profile")
    sub.add_parser("status")
    p = sub.add_parser("upload")
    p.add_argument("profile"); p.add_argument("file"); p.add_argument("--title", required=True)
    p.add_argument("--description", default=""); p.add_argument("--description-file"); p.add_argument("--tags", default="")
    p.add_argument("--privacy", choices=("private", "unlisted", "public"), default="private")
    p.add_argument("--publish-at"); p.add_argument("--thumbnail"); p.add_argument("--category", default="22")
    p.add_argument("--kids", action="store_true")
    a = ap.parse_args()
    try:
        if a.cmd == "setup":
            return setup(a.file)
        conn = ph.db()
        rows = ph.profiles(conn)
        if a.cmd == "status":
            return status(rows)
        profile = ph.find_profile(rows, a.profile)
        connect(conn, profile) if a.cmd == "connect" else upload(profile, a)
    except ApiError as e:
        ph.die(f"YouTube: {e}")
    except OSError as e:
        ph.die(f"нет связи или файл недоступен: {e}")


if __name__ == "__main__":
    main()
