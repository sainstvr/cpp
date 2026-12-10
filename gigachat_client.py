"""Small, dependency-free GigaChat REST client for Coffee Control."""
from __future__ import annotations

import ctypes
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path


class GigaChatError(RuntimeError):
    pass


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    """Protect/unprotect bytes for the current Windows user with DPAPI."""
    if os.name != "nt":
        raise GigaChatError("Безопасное сохранение ключа доступно только в Windows.")
    source = ctypes.create_string_buffer(data)
    source_blob = _DataBlob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_ubyte)))
    result_blob = _DataBlob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_DataBlob), ctypes.c_wchar_p, ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_DataBlob)]
    crypt32.CryptProtectData.restype = ctypes.c_int
    crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_DataBlob), ctypes.POINTER(ctypes.c_wchar_p), ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_DataBlob)]
    crypt32.CryptUnprotectData.restype = ctypes.c_int
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if protect:
        ok = crypt32.CryptProtectData(
            ctypes.byref(source_blob), None, None, None, None, 0x1, ctypes.byref(result_blob)
        )
    else:
        description = ctypes.c_wchar_p()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(source_blob), ctypes.byref(description), None, None, None, 0x1,
            ctypes.byref(result_blob)
        )
    if not ok:
        raise OSError(ctypes.get_last_error(), "Windows could not protect the GigaChat key")
    try:
        return ctypes.string_at(result_blob.pbData, result_blob.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(result_blob.pbData, ctypes.c_void_p))


class GigaChatClient:
    OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    API_ROOT = "https://api.giga.chat/v1"
    AUTH_FILE = ".gigachat_auth.dpapi"
    OPTIONS_FILE = "gigachat_options.json"

    def __init__(self, app_dir: Path):
        self.app_dir = Path(app_dir)
        self.auth_path = self.app_dir / self.AUTH_FILE
        self.options_path = self.app_dir / self.OPTIONS_FILE
        self.authorization_key = os.environ.get("GIGACHAT_AUTH_KEY", "").strip()
        self.token = None
        self.token_expiry = 0.0
        self.token_scope = None
        self.credential_error = ""
        self.options = {"scope": "GIGACHAT_API_PERS", "model": "GigaChat-2-Lite"}
        self._load_options()
        self._load_saved_key()

    @property
    def configured(self) -> bool:
        return bool(self.authorization_key)

    @property
    def key_is_saved(self) -> bool:
        return self.auth_path.exists()

    def _load_options(self):
        try:
            saved = json.loads(self.options_path.read_text(encoding="utf-8"))
            if saved.get("scope") in {"GIGACHAT_API_PERS", "GIGACHAT_API_B2B", "GIGACHAT_API_CORP"}:
                self.options["scope"] = saved["scope"]
            if saved.get("model") in {"GigaChat-2-Lite", "GigaChat-2", "GigaChat-2-Pro", "GigaChat-2-Max"}:
                self.options["model"] = saved["model"]
        except (OSError, ValueError, TypeError):
            pass

    def save_options(self, scope: str, model: str):
        if scope not in {"GIGACHAT_API_PERS", "GIGACHAT_API_B2B", "GIGACHAT_API_CORP"}:
            raise GigaChatError("Неизвестный тип доступа GigaChat API.")
        if model not in {"GigaChat-2-Lite", "GigaChat-2", "GigaChat-2-Pro", "GigaChat-2-Max"}:
            raise GigaChatError("Неизвестная модель GigaChat.")
        self.options = {"scope": scope, "model": model}
        self.options_path.write_text(json.dumps(self.options, ensure_ascii=False, indent=2), encoding="utf-8")

    def _load_saved_key(self):
        if not self.authorization_key and self.auth_path.exists():
            try:
                self.authorization_key = _dpapi(self.auth_path.read_bytes(), protect=False).decode("utf-8")
            except (OSError, UnicodeError, GigaChatError) as exc:
                self.credential_error = "Не удалось расшифровать сохранённый ключ. Введите его заново в Настройках."
                self.authorization_key = ""

    def save_key(self, key: str):
        key = key.strip()
        if len(key) < 20:
            raise GigaChatError("Вставьте Authorization key из проекта GigaChat API.")
        protected = _dpapi(key.encode("utf-8"), protect=True)
        self.auth_path.write_bytes(protected)
        self.authorization_key = key
        self.token = None
        self.token_expiry = 0.0

    def clear_key(self):
        try:
            self.auth_path.unlink(missing_ok=True)
        finally:
            self.authorization_key = ""
            self.token = None
            self.token_expiry = 0.0

    def _ssl_context(self):
        context = ssl.create_default_context()
        # GigaChat documents the Russian Trusted Root CA for installations
        # whose default trust store does not contain it. Keep normal TLS checks.
        root_ca = self.app_dir / "russian_trusted_root_ca_pem.crt"
        if root_ca.exists():
            context.load_verify_locations(cafile=str(root_ca))
        return context

    def _request_json(self, url: str, *, method="GET", headers=None, body=None, timeout=45):
        request = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(request, context=self._ssl_context(), timeout=timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            detail = exc.read(2048).decode("utf-8", errors="replace")
            try:
                parsed = json.loads(detail)
                detail = parsed.get("message") or parsed.get("error_description") or parsed.get("error") or detail
            except (ValueError, AttributeError):
                pass
            if exc.code in (401, 403):
                raise GigaChatError("GigaChat отклонил ключ или выбранный тип доступа. Проверьте ключ и scope.") from exc
            if exc.code == 429:
                raise GigaChatError("GigaChat ограничил частоту запросов. Подождите и попробуйте снова.") from exc
            raise GigaChatError(f"GigaChat API вернул HTTP {exc.code}: {detail[:400]}") from exc
        except ssl.SSLCertVerificationError as exc:
            raise GigaChatError(
                "Windows не доверяет сертификату GigaChat. Установите корневой сертификат НУЦ Минцифры "
                "по официальной инструкции или поместите russian_trusted_root_ca_pem.crt рядом с app.py."
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise GigaChatError(f"Не удалось подключиться к GigaChat: {exc}") from exc
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise GigaChatError("GigaChat вернул ответ в неизвестном формате.") from exc

    def _access_token(self, key: str, scope: str) -> str:
        now = time.time()
        if self.token and self.token_scope == scope and now < self.token_expiry - 45:
            return self.token
        form = urllib.parse.urlencode({"scope": scope}).encode("ascii")
        result = self._request_json(
            self.OAUTH_URL,
            method="POST",
            headers={
                "Authorization": f"Basic {key}",
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "RqUID": str(uuid.uuid4()),
            },
            body=form,
            timeout=25,
        )
        token = result.get("access_token")
        if not token:
            raise GigaChatError("GigaChat не выдал токен доступа. Проверьте Authorization key и scope.")
        expiry = result.get("expires_at")
        if expiry:
            expiry = float(expiry)
            if expiry > 10**12:  # tolerate millisecond timestamps
                expiry /= 1000
        else:
            expiry = now + 30 * 60
        self.token, self.token_expiry, self.token_scope = token, expiry, scope
        return token

    def test_connection(self, key: str, scope: str) -> str:
        token = self._access_token(key.strip(), scope)
        response = self._request_json(
            f"{self.API_ROOT}/models",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        models = response.get("data", [])
        return f"Связь с GigaChat работает. Доступно моделей: {len(models)}."

    def ask(self, question: str, data_json: str, *, scope: str, model: str) -> str:
        key = self.authorization_key.strip()
        if not key:
            raise GigaChatError("Сначала добавьте Authorization key в разделе Настройки.")
        token = self._access_token(key, scope)
        payload = {
            "model": model,
            "temperature": 0.2,
            "max_tokens": 500,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Ты — помощник владельца одной кофейни. Отвечай только по-русски и только по данным DATA. "
                        "Все числа бери из DATA; не вычисляй новые значения и не выдумывай факты. "
                        "Если данных не хватает, прямо укажи, каких именно. Не называй причину корреляции установленным фактом. "
                        "На вопросы вне аналитики продаж и управления кофейней вежливо откажись отвечать. "
                        "Всегда используй ровно три раздела: Вывод, Основание, Что сделать. Будь кратким. "
                        "В конце добавь: «Ответ сгенерирован GigaChat по демонстрационным данным продаж»"
                    ),
                },
                {
                    "role": "user",
                    "content": f"ВОПРОС:\n{question}\n\nDATA (агрегаты по выбранным фильтрам):\n{data_json}",
                },
            ],
        }
        response = self._request_json(
            f"{self.API_ROOT}/chat/completions",
            method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json"},
            body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            timeout=75,
        )
        try:
            content = response["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise GigaChatError("GigaChat вернул ответ без текста.") from exc
        if isinstance(content, list):
            content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
        content = str(content).strip()
        if not content:
            raise GigaChatError("GigaChat вернул пустой ответ.")
        return content
