"""Публикация на YouTube (skill/profilehub/scripts/yt.py) на поддельном сервере: сеть и Связка ключей не нужны."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "skill/profilehub/scripts"))
import yt  # noqa: E402

PROFILE = {"id": "p1", "name": "Канал", "email": ""}


@pytest.fixture
def google(monkeypatch):
    class G(BaseHTTPRequestHandler):
        got, meta, inserts, fail, channel_id = b"", None, 0, 1, "UC1"

        def reply(self, code, body=None, **headers):
            data = json.dumps(body or {}).encode()
            self.send_response(code)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def read(self):
            return self.rfile.read(int(self.headers.get("Content-Length") or 0))

        def do_GET(self):
            self.reply(200, {"items": [{"id": G.channel_id, "snippet": {"title": "Спорт"}}]})

        def do_POST(self):
            body = self.read()
            if self.path == "/token":
                return self.reply(200, {"access_token": "a"})
            G.meta, G.inserts = json.loads(body), G.inserts + 1
            self.reply(200, Location=yt.API + "/session")

        def do_PUT(self):
            data, rng = self.read(), self.headers["Content-Range"]
            if data and G.got and G.fail:            # обрыв на втором куске: дошла только половина
                G.fail -= 1
                G.got += data[:len(data) // 2]
                return self.reply(503)
            if data:
                assert int(rng.split()[1].split("-")[0]) == len(G.got)
                G.got += data
            if len(G.got) == int(rng.split("/")[1]):
                return self.reply(200, {"id": "vid", "status": G.meta["status"]})
            self.reply(308, Range=f"bytes=0-{len(G.got) - 1}")

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), G)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setattr(yt, "API", base)
    monkeypatch.setattr(yt, "TOKEN", base + "/token")
    monkeypatch.setattr(yt, "CHUNK", 1000)
    monkeypatch.setattr(yt.time, "sleep", lambda s: None)
    keys = {"client": {"client_id": "c", "client_secret": "s"},
            "p1": {"refresh_token": "r", "channel": {"id": "UC1", "title": "Спорт"}}}
    monkeypatch.setattr(yt, "load", keys.get)
    monkeypatch.setattr(yt.ph, "db", lambda: None)
    monkeypatch.setattr(yt.ph, "profiles", lambda conn: [PROFILE])
    yield G
    srv.shutdown()


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["yt.py", "upload", "Канал", *map(str, args)])
    yt.main()


def test_upload_resumes_after_failure_without_duplicate(google, tmp_path, monkeypatch, capsys):
    video = tmp_path / "гол.mp4"
    video.write_bytes(bytes(range(256)) * 14)
    run(monkeypatch, video, "--title", "Гол", "--tags", "a, b", "--privacy", "public")
    assert google.got == video.read_bytes() and google.inserts == 1 and google.fail == 0
    assert google.meta["snippet"]["tags"] == ["a", "b"] and google.meta["status"]["privacyStatus"] == "public"
    assert json.loads(capsys.readouterr().out)["url"] == "https://youtu.be/vid"


def test_upload_refuses_before_sending(google, tmp_path, monkeypatch):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    (tmp_path / "secret.txt").write_text("x")
    for args in ((tmp_path / "нет.mp4", "--title", "a"), (tmp_path / "secret.txt", "--title", "a"),
                 (video, "--title", "a" * 101), (video, "--title", "a", "--publish-at", "2020-01-01T00:00:00+00:00")):
        with pytest.raises(SystemExit):
            run(monkeypatch, *args)
    google.channel_id = "UC2"                        # в аккаунте теперь другой канал
    with pytest.raises(SystemExit):
        run(monkeypatch, video, "--title", "a")
    assert google.inserts == 0
