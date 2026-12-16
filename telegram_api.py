"""
telegram_api.py  -  klien Telegram Bot API minimal (HTTP biasa lewat requests).

Token bot tidak pernah dicetak: error jaringan diringkas jadi nama kelasnya saja, karena pesan
error bawaan requests memuat URL lengkap (yang berisi token).
"""

from __future__ import annotations

from concurrent.futures import wait
import json
import time

import requests

API_BASE = "https://api.telegram.org"


class TelegramError(Exception):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


class Telegram:
    def __init__(self, token: str):
        self._token = token

    def _call(self, method: str, data: dict | None = None, file: tuple | None = None,
              timeout: float = 60, retries: int = 3):
        """file = (nama_field, path, nama_file_tampil). Mengembalikan 'result' dari Telegram."""
        url = f"{API_BASE}/bot{self._token}/{method}"
        error: TelegramError | None = None
        for attempt in range(retries):
            fh = None
            try:
                files = None
                if file:
                    fh = open(file[1], "rb")
                    files = {file[0]: (file[2], fh)}
                r = requests.post(url, data=data, files=files, timeout=timeout)
            except requests.RequestException as exc:
                error = TelegramError(f"jaringan: {type(exc).__name__}")
                time.sleep(2 * (attempt + 1))
                continue
            finally:
                if fh:
                    fh.close()
            try:
                body = r.json()
            except ValueError:
                body = {}
            if body.get("ok"):
                return body["result"]
            desc = str(body.get("description") or f"HTTP {r.status_code}")
            if r.status_code == 429 and attempt < retries - 1:
                wait = int((body.get("parameters") or {}).get("retry_after", 1))
                time.sleep(min(wait, 60) + 1)
                error = TelegramError(desc, 429)
                continue

            if r.status_code in (500, 502, 503, 504) and attempt < retries - 1:
                error = TelegramError(desc, r.status_code)
                print(
                    f"[telegram] {method}: HTTP {r.status_code}, "
                    f"mencoba ulang ({attempt + 2}/{retries})"
    )
                time.sleep(3 * (attempt + 1))
                continue

            raise TelegramError(desc, r.status_code) from None
        raise error or TelegramError("gagal")

    # ---- metode yang dipakai bot
    def get_me(self) -> dict:
        return self._call("getMe", retries=3, timeout=40)

    def get_updates(self, offset: int | None, timeout: int = 25) -> list:
        data = {"timeout": timeout, "allowed_updates": json.dumps(["message", "callback_query"])}
        if offset is not None:
            data["offset"] = offset
        return self._call("getUpdates", data, timeout=timeout + 15, retries=1)

    def send_message(self, chat_id: int, text: str, reply_markup: dict | None = None) -> dict:
        data = {"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": "true"}
        if reply_markup is not None:
            data["reply_markup"] = json.dumps(reply_markup)
        return self._call("sendMessage", data)

    def edit_message_text(self, chat_id: int, message_id: int, text: str,
                          reply_markup: dict | None = None) -> dict:
        data = {"chat_id": chat_id, "message_id": message_id, "text": text[:4000],
                "disable_web_page_preview": "true"}
        data["reply_markup"] = json.dumps(reply_markup if reply_markup is not None else {"inline_keyboard": []})
        return self._call("editMessageText", data)

    def answer_callback(self, callback_id: str, text: str | None = None) -> None:
        data = {"callback_query_id": callback_id}
        if text:
            data["text"] = text[:190]
        self._call("answerCallbackQuery", data, retries=1, timeout=15)

    def send_document(self, chat_id: int, path, caption: str = "", filename: str | None = None) -> dict:
        data = {"chat_id": chat_id}
        if caption:
            data["caption"] = caption[:1000]
        return self._call("sendDocument", data, file=("document", str(path), filename or path.name),
                          timeout=600)
