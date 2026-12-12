"""Ключи сервисов (в Связке ключей macOS) и проверка кредитов.

Ключ уходит только на сервер самого сервиса (api.elevenlabs.io), больше никуда."""
import json
import urllib.error
import urllib.request

from ..models import MAX_INT, MAX_TIME

KEYCHAIN = "ProfileHub"

# Сервисы с автоматической проверкой кредитов. Остальные — просто запись «чем пользуюсь».
KINDS = {"elevenlabs": "ElevenLabs"}


class CreditsError(Exception):
    """Текст для пользователя."""


def _keyring():
    # Бэкенд macOS напрямую: без поиска плагинов, который ломается в собранном .app.
    from keyring.backends.macOS import Keyring
    return Keyring()


def _account(sv) -> str:
    # id профиля (uuid) делает имя уникальным, даже если баз ProfileHub несколько
    return f"{sv.profile_id}/{sv.id}"


def get_key(sv) -> str:
    try:
        return _keyring().get_password(KEYCHAIN, _account(sv)) or ""
    except Exception:
        return ""


def set_key(sv, key: str):
    if key:
        _keyring().set_password(KEYCHAIN, _account(sv), key)
    else:
        delete_key(sv)


def delete_key(sv):
    try:
        _keyring().delete_password(KEYCHAIN, _account(sv))
    except Exception:
        pass  # ключа и не было


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None   # ключ в заголовке не должен уйти по перенаправлению на другой адрес


_opener = urllib.request.build_opener(_NoRedirect)
MAX_BODY = 64 * 1024   # ответ о подписке — пара килобайт


def _read_json(r):
    body = r.read(MAX_BODY + 1)
    if len(body) > MAX_BODY:
        raise ValueError("слишком большой ответ")
    return json.loads(body)


def fetch_elevenlabs(key: str, timeout: float = 15) -> dict:
    """{'used', 'quota', 'reset_at'} или CreditsError."""
    req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription",
                                 headers={"xi-api-key": key, "Accept": "application/json"})
    try:
        with _opener.open(req, timeout=timeout) as r:
            data = _read_json(r)
    except urllib.error.HTTPError as e:
        try:
            detail = _read_json(e).get("detail", {})
        except (ValueError, AttributeError):
            detail = {}
        status = detail.get("status", "") if isinstance(detail, dict) else ""
        if e.code == 401 and "permission" in status:
            raise CreditsError("ключу не хватает права «User: Read»") from None
        if e.code == 401:
            raise CreditsError("ключ не подходит") from None
        if e.code == 429:
            raise CreditsError("слишком много запросов, попробуйте позже") from None
        raise CreditsError(f"ошибка сервиса ({e.code})") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise CreditsError("нет связи с ElevenLabs") from None
    except ValueError:
        raise CreditsError("непонятный ответ сервиса") from None
    try:
        out = {"used": int(data["character_count"]), "quota": int(data["character_limit"]),
               "reset_at": float(data["next_character_count_reset_unix"]) if data.get("next_character_count_reset_unix") else None}
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
        raise CreditsError("непонятный ответ сервиса") from None
    # числа вне границ уронили бы карточку при каждом запуске (QProgressBar, time.localtime)
    if not (0 <= out["used"] <= MAX_INT and 0 <= out["quota"] <= MAX_INT
            and (out["reset_at"] is None or 0 < out["reset_at"] < MAX_TIME)):
        raise CreditsError("непонятный ответ сервиса")
    return out


FETCHERS = {"elevenlabs": fetch_elevenlabs}
