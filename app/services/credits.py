"""Ключи сервисов (в Связке ключей macOS) и проверка кредитов.

Ключ уходит только на сервер самого сервиса (api.elevenlabs.io), больше никуда."""
import json
import urllib.error
import urllib.request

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


def fetch_elevenlabs(key: str, timeout: float = 15) -> dict:
    """{'used', 'quota', 'reset_at'} или CreditsError."""
    req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription",
                                 headers={"xi-api-key": key, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            detail = json.load(e).get("detail", {})
        except ValueError:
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
        return {"used": int(data["character_count"]), "quota": int(data["character_limit"]),
                "reset_at": float(data["next_character_count_reset_unix"]) if data.get("next_character_count_reset_unix") else None}
    except (KeyError, TypeError, ValueError):
        raise CreditsError("непонятный ответ сервиса") from None


FETCHERS = {"elevenlabs": fetch_elevenlabs}
