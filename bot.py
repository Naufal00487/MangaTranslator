#!/usr/bin/env python3
"""
bot.py  -  Bot Telegram untuk pipeline: kirim link, pilih bahasa, terima PDF (1 link = 1 PDF).

Alur di Telegram:
    1. Kirim link Pixiv (.../artworks/123456) atau MangaDex (.../title/... atau .../chapter/...)
    2. Bot menanyakan bahasa tujuan (dan bahasa asli untuk MangaTranslator) lewat tombol
    3. Bot mengunduh, menerjemahkan, membuat PDF, lalu mengirim PDF-nya ke chat

Yang kamu isi:
    telegram_rahasia.py   token bot + ID Telegram (rahasia, terpisah dari kunci_api.py)
    kunci_api.py          API key terjemahan (sama seperti pipeline.py)
    pengaturan.py         engine, font, dan batas pemakaian untuk teman (bagian BOT TELEGRAM)

Bot harus tetap berjalan di komputermu selama dipakai:  python bot.py
Pemrosesan dilakukan satu per satu (antrian), memakai logika yang sama dengan pipeline.py.

Pemakaian
    python bot.py             jalankan bot (Ctrl+C untuk berhenti)
    python bot.py --cek       periksa token, ID, dan engine tanpa menjalankan bot
    python bot.py --engine zyddnys
"""

from __future__ import annotations

import argparse
import json
import math
import os
import queue
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import traceback
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from gallery_dl import job

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pipeline  # noqa: E402  (memuat konfig dan engines)
import konfig  # noqa: E402
import telegram_api  # noqa: E402
from konfig import cfg  # noqa: E402
from engines import ENGINE_NAMES, get_engine  # noqa: E402
from telegram_api import Telegram, TelegramError  # noqa: E402

DATA_FILE = HERE / "telegram_data.json"
log = pipeline.log

# ------------------------------------------------------------------ pengaturan


def setting(name: str, default):
    return getattr(cfg, name, default)


def load_secrets() -> tuple[str, set[int], set[int]]:
    mod = konfig.load_module("telegram_rahasia.py", required=False)
    token = str(getattr(mod, "BOT_TOKEN", "") or "").strip() or os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()

    def ids(attr: str) -> set[int]:
        out = set()
        for x in getattr(mod, attr, []) or []:
            try:
                out.add(int(x))
            except (TypeError, ValueError):
                sys.exit(f"{attr} di telegram_rahasia.py harus berisi angka ID Telegram, bukan: {x!r}")
        return out

    return token, ids("ADMIN_IDS"), ids("TEMAN_IDS")


# ----------------------------------------------------------------------- link

ALLOWED_HOSTS = {"pixiv.net", "www.pixiv.net", "mangadex.org", "www.mangadex.org"}
HOST_PREFIXES = tuple(f"{h}/" for h in ALLOWED_HOSTS)
PIXIV_PATH = re.compile(r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?artworks/\d+/?$")
MANGADEX_PATH = re.compile(r"^/(?:title|manga|chapter)/[0-9a-fA-F-]{36}(?:/[^\s]*)?$")


def extract_links(text: str) -> tuple[list[str], list[str]]:
    """Ambil link yang didukung dari teks pesan. Mengembalikan (link_valid, link_ditolak).

    Hanya host pixiv.net dan mangadex.org dengan jenis halaman yang dikenal; link lain diabaikan,
    supaya bot tidak bisa dipakai untuk mengunduh dari situs sembarangan.
    """
    ok: list[str] = []
    rejected: list[str] = []
    for token in text.split():
        token = token.strip("<>()[]{},;\"'").rstrip(".")
        low = token.lower()
        if low.startswith(HOST_PREFIXES):
            token = "https://" + token
        elif not low.startswith(("http://", "https://")):
            continue
        try:
            u = urlparse(token)
            host, port = (u.hostname or "").lower(), u.port
        except ValueError:
            continue
        if host not in ALLOWED_HOSTS or u.username or u.password or port:
            continue
        if (("pixiv" in host and PIXIV_PATH.match(u.path))
                or ("mangadex" in host and MANGADEX_PATH.match(u.path))):
            ok.append(f"https://{host}{u.path}")
        else:
            rejected.append(f"{host}{u.path}"[:80])
    return ok, rejected


LANG_TYPED = re.compile(r"^[A-Za-z][A-Za-z ()\-]{1,39}$")

# ---------------------------------------------------------------- penyimpanan


class Store:
    """Izin teman yang disetujui lewat bot + pemakaian harian. Disimpan di telegram_data.json."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self.data = {"izin": [], "tanggal": "", "pakai": {}}
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def _roll(self) -> None:
        today = date.today().isoformat()
        if self.data.get("tanggal") != today:
            self.data["tanggal"], self.data["pakai"] = today, {}

    def allowed(self) -> set[int]:
        with self.lock:
            return {int(x) for x in self.data.get("izin", [])}

    def allow(self, uid: int) -> None:
        with self.lock:
            if uid not in self.data["izin"]:
                self.data["izin"].append(uid)
                self._save()

    def revoke(self, uid: int) -> bool:
        with self.lock:
            if uid in self.data["izin"]:
                self.data["izin"].remove(uid)
                self._save()
                return True
            return False

    def used_today(self, uid: int) -> int:
        with self.lock:
            self._roll()
            return int(self.data["pakai"].get(str(uid), 0))

    def add_use(self, uid: int, n: int) -> None:
        with self.lock:
            self._roll()
            self.data["pakai"][str(uid)] = max(0, int(self.data["pakai"].get(str(uid), 0)) + n)
            self._save()


# ------------------------------------------------------------------- pdf besar


def split_pdf(pdf: Path, limit: int, out_dir: Path) -> list[Path]:
    """PDF yang melebihi batas unggah dipecah per kelompok halaman. Kalau muat, dikembalikan apa adanya."""
    if pdf.stat().st_size <= limit:
        return [pdf]
    from pypdf import PdfReader, PdfWriter

    reader = PdfReader(str(pdf))
    total = len(reader.pages)
    out_dir.mkdir(parents=True, exist_ok=True)
    pieces: list[tuple[int, Path]] = []

    def emit(lo: int, hi: int) -> None:  # halaman lo .. hi-1
        writer = PdfWriter()
        for i in range(lo, hi):
            writer.add_page(reader.pages[i])
        target = out_dir / f"{pdf.stem}_{lo:05d}.pdf"
        with open(target, "wb") as fh:
            writer.write(fh)
        if target.stat().st_size > limit and hi - lo > 1:
            target.unlink()
            mid = (lo + hi) // 2
            emit(lo, mid)
            emit(mid, hi)
        else:
            pieces.append((lo, target))

    n_parts = max(2, math.ceil(pdf.stat().st_size / limit * 1.15))
    step = math.ceil(total / n_parts)
    for lo in range(0, total, step):
        emit(lo, min(total, lo + step))
    pieces.sort()
    final = []
    for k, (_, tmp) in enumerate(pieces, 1):
        dst = out_dir / f"{pdf.stem}_bagian{k}.pdf"
        os.replace(tmp, dst)
        final.append(dst)
    return final


# ------------------------------------------------------------------------ bot

HELP = (
    "Kirim link Pixiv (contoh: https://www.pixiv.net/en/artworks/123456) atau MangaDex "
    "(.../title/... atau .../chapter/...). Aku tanya bahasa tujuan lewat tombol, lalu mengirim "
    "PDF terjemahannya (1 link = 1 PDF).\n\n"
    "/status  lihat antrian\n/batal  batalkan link-mu yang masih mengantre\n/id  lihat ID Telegram-mu"
)
HELP_ADMIN = "\n\nAdmin:\n/izinkan <id>  beri akses\n/cabut <id>  cabut akses\n/daftar  daftar pengguna"


@dataclass
class Job:
    chat_id: int
    uid: int
    name: str
    url: str
    target: str
    source: str | None
    admin: bool
    cancelled: bool = False


class Bot:
    def __init__(self, tg: Telegram, engine, admins: set[int], friends: set[int], store: Store):
        self.tg, self.engine, self.admins, self.friends, self.store = tg, engine, admins, friends, store
        self.default_source = cfg.INPUT_LANGUAGE
        self.lock = threading.RLock()
        self.jobs: queue.Queue[Job] = queue.Queue()
        self.waiting: list[Job] = []        # job yang menunggu (untuk /status dan /batal)
        self.running: Job | None = None
        self.queued: dict[int, int] = {}    # uid -> link yang menunggu atau sedang diproses
        self.pending: dict[int, dict] = {}  # chat_id -> pilihan bahasa yang sedang berlangsung
        self.notified: set[int] = set()     # pengguna asing yang sudah diberitahukan ke admin
        self.stop = threading.Event()

    # ---------------------------------------------------------- util
    def say(self, chat_id: int, text: str, markup: dict | None = None) -> dict | None:
        try:
            return self.tg.send_message(chat_id, text, markup)
        except TelegramError as exc:
            log(f"[telegram] gagal kirim pesan ke {chat_id}: {exc}")
            return None

    def edit(self, chat_id: int, message_id: int | None, text: str, markup: dict | None = None) -> None:
        if message_id is None:
            return
        try:
            self.tg.edit_message_text(chat_id, message_id, text, markup)
        except TelegramError as exc:
            if "not modified" not in str(exc):
                log(f"[telegram] gagal edit pesan: {exc}")

    def role(self, uid: int) -> str | None:
        if uid in self.admins:
            return "admin"
        if uid in self.friends or uid in self.store.allowed():
            return "teman"
        return None

    # ------------------------------------------------------- pesan masuk
    def handle_update(self, update: dict) -> None:
        if "message" in update:
            self.on_message(update["message"])
        elif "callback_query" in update:
            self.on_callback(update["callback_query"])

    def on_message(self, m: dict) -> None:
        chat, user = m.get("chat") or {}, m.get("from") or {}
        if chat.get("type") != "private" or not user or user.get("is_bot"):
            return  # hanya chat pribadi
        chat_id, uid = chat["id"], user["id"]
        text = (m.get("text") or "").strip()
        if not text:
            return
        cmd, _, arg = text.partition(" ")
        cmd = cmd.split("@")[0].lower() if cmd.startswith("/") else ""

        if cmd == "/id":
            self.say(chat_id, f"ID Telegram-mu: {uid}")
            return
        role = self.role(uid)
        if role is None:
            self.unknown_user(chat_id, user)
            return
        log(f"[pesan] {uid} ({role}): {text[:60]}")

        if cmd in ("/start", "/bantuan", "/help"):
            self.say(chat_id, HELP + (HELP_ADMIN if role == "admin" else ""))
        elif cmd == "/status":
            self.cmd_status(chat_id, uid)
        elif cmd == "/batal":
            self.cmd_cancel(chat_id, uid)
        elif cmd in ("/izinkan", "/cabut", "/daftar"):
            if role != "admin":
                self.say(chat_id, "Perintah ini khusus admin.")
            else:
                self.cmd_admin(chat_id, cmd, arg.strip())
        elif cmd:
            self.say(chat_id, "Perintah tidak dikenal. Ketik /bantuan.")
        else:
            pend = self.pending.get(chat_id)
            if pend and pend["uid"] == uid and pend["stage"] in ("typing_target", "typing_source"):
                if not extract_links(text)[0]:
                    self.typed_language(chat_id, pend, text)
                    return
            self.start_request(chat_id, uid, text, role)

    def unknown_user(self, chat_id: int, user: dict) -> None:
        uid = user["id"]
        self.say(chat_id, "Halo! Bot ini privat. Permintaan aksesmu sudah diteruskan ke admin; "
                          f"kalau belum dibalas, kirim ID-mu ke admin: {uid}")
        with self.lock:
            first = uid not in self.notified and len(self.notified) < 50
            if first:
                self.notified.add(uid)
        if first:
            who = " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x) or "(tanpa nama)"
            if user.get("username"):
                who += f" @{user['username']}"
            markup = {"inline_keyboard": [[
                {"text": "✅ Izinkan", "callback_data": f"a|{uid}"},
                {"text": "🚫 Tolak", "callback_data": f"d|{uid}"},
            ]]}
            for admin in self.admins:
                self.say(admin, f"Ada yang minta akses bot:\n{who}\nID: {uid}", markup)
        log(f"[akses] ditolak: {uid}")

    # ------------------------------------------------------ perintah
    def cmd_status(self, chat_id: int, uid: int) -> None:
        with self.lock:
            run, waiting = self.running, [j for j in self.waiting if not j.cancelled]
            mine = sum(1 for j in waiting if j.uid == uid)
        lines = [f"Sedang diproses: {run.name} ({run.target})" if run else "Sedang diproses: tidak ada",
                 f"Mengantre: {len(waiting)} link (milikmu: {mine})"]
        self.say(chat_id, "\n".join(lines))

    def cmd_cancel(self, chat_id: int, uid: int) -> None:
        self.pending.pop(chat_id, None)
        n = 0
        with self.lock:
            for job in list(self.waiting):
                if job.uid == uid and not job.cancelled:
                    job.cancelled = True
                    self.waiting.remove(job)
                    self.queued[uid] = max(0, self.queued.get(uid, 0) - 1)
                    if not job.admin:
                        self.store.add_use(uid, -1)
                    n += 1
        self.say(chat_id, f"{n} link dibatalkan." if n else "Tidak ada link-mu yang sedang mengantre.")
        if self.running and self.running.uid == uid:
            self.say(chat_id, "Link yang sedang diproses tidak bisa dihentikan, tunggu sampai selesai.")

    def cmd_admin(self, chat_id: int, cmd: str, arg: str) -> None:
        if cmd == "/daftar":
            dyn = sorted(self.store.allowed() - self.friends - self.admins)
            self.say(chat_id, "Admin: " + (", ".join(map(str, sorted(self.admins))) or "-")
                     + "\nTeman (telegram_rahasia.py): " + (", ".join(map(str, sorted(self.friends))) or "-")
                     + "\nTeman (via bot): " + (", ".join(map(str, dyn)) or "-"))
            return
        if not arg.lstrip("-").isdigit():
            self.say(chat_id, f"Pemakaian: {cmd} <id angka>")
            return
        target = int(arg)
        if cmd == "/izinkan":
            self.store.allow(target)
            self.say(chat_id, f"{target} sekarang boleh memakai bot.")
            self.say(target, "Kamu sudah diizinkan memakai bot ini. Kirim link Pixiv/MangaDex untuk mulai.")
        else:
            if target in self.friends or target in self.admins:
                self.say(chat_id, "ID itu tercantum di telegram_rahasia.py; hapus dari sana untuk mencabutnya.")
            else:
                self.say(chat_id, f"Akses {target} dicabut." if self.store.revoke(target) else "ID itu tidak ada di daftar.")

    # ---------------------------------------------------- permintaan baru
    def limits(self, role: str, uid: int) -> tuple[int, int, int]:
        """(maks_link_per_pesan, sisa_antrian, sisa_hari) untuk pengguna ini; admin tanpa batas."""
        if role == "admin":
            return 10**6, 10**6, 10**6
        per_msg = int(setting("TG_MAKS_LINK_PER_PESAN", 3))
        queue_room = int(setting("TG_MAKS_ANTRIAN_PER_USER", 3)) - self.queued.get(uid, 0)
        day = int(setting("TG_LIMIT_LINK_PER_HARI", 10))
        day_room = (day - self.store.used_today(uid)) if day > 0 else 10**6
        return per_msg, queue_room, day_room

    def start_request(self, chat_id: int, uid: int, text: str, role: str) -> None:
        urls, rejected = extract_links(text)
        if not urls:
            self.say(chat_id, ("Link itu belum didukung: " + ", ".join(rejected[:3]) + "\n\n" if rejected else "") + HELP)
            return
        entries = pipeline.to_entries(urls)
        per_msg, queue_room, day_room = self.limits(role, uid)
        notes = []
        if len(entries) > per_msg:
            entries = entries[:per_msg]
            notes.append(f"Maksimal {per_msg} link per pesan, sisanya diabaikan.")
        if queue_room <= 0:
            self.say(chat_id, "Link-mu yang sebelumnya masih mengantre/diproses. Tunggu selesai dulu, atau /batal.")
            return
        if day_room <= 0:
            self.say(chat_id, "Batas link harian sudah habis. Coba lagi besok.")
            return
        if min(queue_room, day_room) < len(entries):
            entries = entries[:min(queue_room, day_room)]
            notes.append(f"Hanya {len(entries)} link yang bisa diterima sekarang (batas antrian/harian).")

        sid = secrets.token_hex(3)
        options, _ = pipeline.language_options(self.engine)
        pend = {"sid": sid, "uid": uid, "role": role, "entries": entries, "options": options,
                "stage": "target", "target": None, "msg": None}
        self.pending[chat_id] = pend
        head = f"Ketemu {len(entries)} link." + ("".join("\n" + n for n in notes))
        sent = self.say(chat_id, f"{head}\nPilih bahasa tujuan terjemahan:", self.keyboard("t", sid, options))
        pend["msg"] = sent["message_id"] if sent else None

    @staticmethod
    def keyboard(kind: str, sid: str, options: list[str]) -> dict:
        rows = []
        for i in range(0, len(options), 2):
            rows.append([{"text": o, "callback_data": f"{kind}|{sid}|{i + j}"}
                         for j, o in enumerate(options[i:i + 2])])
        rows.append([{"text": "✍️ Ketik sendiri", "callback_data": f"{kind}|{sid}|x"},
                     {"text": "❌ Batal", "callback_data": f"c|{sid}"}])
        return {"inline_keyboard": rows}

    # ------------------------------------------------------- tombol
    def on_callback(self, cq: dict) -> None:
        uid = (cq.get("from") or {}).get("id")
        msg = cq.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        data = str(cq.get("data") or "")
        parts = data.split("|")

        def answer(text: str | None = None) -> None:
            try:
                self.tg.answer_callback(cq["id"], text)
            except TelegramError:
                pass

        if uid is None or chat_id is None or (msg.get("chat") or {}).get("type") != "private":
            answer()
            return
        if parts[0] in ("a", "d") and len(parts) == 2 and parts[1].lstrip("-").isdigit():
            if uid not in self.admins:
                answer("Khusus admin.")
                return
            target = int(parts[1])
            if parts[0] == "a":
                self.store.allow(target)
                self.say(target, "Kamu sudah diizinkan memakai bot ini. Kirim link Pixiv/MangaDex untuk mulai.")
                self.edit(chat_id, msg.get("message_id"), f"✅ {target} diizinkan.")
            else:
                self.edit(chat_id, msg.get("message_id"), f"🚫 {target} ditolak.")
            answer()
            return
        if self.role(uid) is None:
            answer("Kamu belum diizinkan.")
            return
        pend = self.pending.get(chat_id)
        if len(parts) < 2 or not pend or pend["sid"] != parts[1] or pend["uid"] != uid:
            answer("Pilihan ini sudah kedaluwarsa. Kirim link lagi.")
            return
        answer()
        mid = msg.get("message_id")
        kind = parts[0]
        if kind == "c":
            self.pending.pop(chat_id, None)
            self.edit(chat_id, mid, "Dibatalkan.")
            return
        if kind not in ("t", "s") or len(parts) != 3 or kind != ("t" if pend["stage"] == "target" else "s"):
            return
        if parts[2] == "x":
            pend["stage"] = "typing_target" if kind == "t" else "typing_source"
            self.edit(chat_id, mid, "Ketik nama bahasanya (bahasa Inggris), mis. Indonesian, English, Korean.")
            return
        if not parts[2].isdigit() or int(parts[2]) >= len(pend["options"]):
            return
        self.choose(chat_id, pend, kind, pend["options"][int(parts[2])])

    def typed_language(self, chat_id: int, pend: dict, text: str) -> None:
        kind = "t" if pend["stage"] == "typing_target" else "s"
        text = " ".join(text.split())
        if not LANG_TYPED.match(text):
            self.say(chat_id, "Tulis nama bahasa dalam huruf latin (bahasa Inggris), mis. Indonesian atau Korean.")
            return
        for option in pend["options"]:
            if option.lower() == text.lower():
                text = option
        if kind == "t":
            _, valid = pipeline.language_options(self.engine)
            if valid and not valid(text):
                self.say(chat_id, "Bahasa itu tidak didukung engine ini. Coba nama lain atau pilih dari tombol.")
                return
        self.choose(chat_id, pend, kind, text)

    def choose(self, chat_id: int, pend: dict, kind: str, language: str) -> None:
        if kind == "t":
            pend["target"] = language
            if self.engine and self.engine.NAME == "mangatranslator" and setting("TG_BAHASA_ASAL_DITANYA", True):
                pend["stage"], pend["options"] = "source", list(pipeline.SOURCE_LANGUAGES)
                text = f"Bahasa tujuan: {language}\nSekarang pilih bahasa ASLI manganya:"
                markup = self.keyboard("s", pend["sid"], pend["options"])
                if pend["stage"] == "source" and pend.get("msg"):
                    self.edit(chat_id, pend["msg"], text, markup)
                else:
                    sent = self.say(chat_id, text, markup)
                    pend["msg"] = sent["message_id"] if sent else None
                return
            pend["source"] = self.default_source
        else:
            pend["source"] = language
        self.pending.pop(chat_id, None)
        self.enqueue(chat_id, pend)

    def enqueue(self, chat_id: int, pend: dict) -> None:
        uid, role, entries = pend["uid"], pend["role"], pend["entries"]
        admin = role == "admin"
        with self.lock:
            _, queue_room, day_room = self.limits(role, uid)
            entries = entries[:max(0, min(queue_room, day_room))]
            if not entries:
                self.say(chat_id, "Batas antrian/harian tercapai, link tidak diproses.")
                return
            ahead = len([j for j in self.waiting if not j.cancelled]) + (1 if self.running else 0)
            source = pend.get("source") if self.engine and self.engine.NAME == "mangatranslator" else None
            for url, name in entries:
                job = Job(chat_id, uid, name, url, pend["target"], source, admin)
                self.waiting.append(job)
                self.jobs.put(job)
            self.queued[uid] = self.queued.get(uid, 0) + len(entries)
            if not admin:
                self.store.add_use(uid, len(entries))
        desc = f"Bahasa tujuan: {pend['target']}" + (f", asli: {source}" if source else "")
        where = f"Di depanmu ada {ahead} link." if ahead else "Langsung diproses."
        self.edit(chat_id, pend.get("msg"), f"✅ {len(entries)} link masuk antrian.\n{desc}\n{where}")
        log(f"[antrian] {uid}: {len(entries)} link -> {pend['target']}")

    # --------------------------------------------------------- polling
    def poll_loop(self) -> None:
        offset, backoff = None, 1
        while not self.stop.is_set():
            try:
                updates = self.tg.get_updates(offset)
                backoff = 1
            except TelegramError as exc:
                if exc.code == 409:
                    log("[telegram] ada bot lain yang memakai token yang sama sedang berjalan; tutup salah satunya.")
                else:
                    log(f"[telegram] {exc}")
                self.stop.wait(backoff)
                backoff = min(backoff * 2, 60)
                continue
            for update in updates:
                offset = update["update_id"] + 1
                try:
                    self.handle_update(update)
                except Exception:  # satu pesan bermasalah tidak boleh mematikan bot
                    log("[bot] error saat menangani pesan:\n" + traceback.format_exc(limit=4))

    # ----------------------------------------------------------- worker
    def work_loop(self) -> None:
        """Dijalankan di thread utama (engine terjemahan butuh thread utama untuk sinyal)."""
        while not self.stop.is_set():
            try:
                job = self.jobs.get(timeout=1)
            except queue.Empty:
                continue
            with self.lock:
                if job.cancelled:
                    continue
                self.waiting.remove(job)
                self.running = job
            try:
                self.run_job(job)
            finally:
                with self.lock:
                    self.running = None
                    self.queued[job.uid] = max(0, self.queued.get(job.uid, 0) - 1)

    def run_job(self, job: Job) -> None:
        log(f"\n===== [bot] {job.name} -> {job.target} (user {job.uid}) =====")
        cfg.OUTPUT_LANGUAGE = job.target
        if job.source:
            cfg.INPUT_LANGUAGE = job.source
            cfg.READING_DIRECTION = pipeline.reading_direction_for(job.source)
        status = self.say(job.chat_id, f"⏳ {job.name}: memulai...")
        mid = status["message_id"] if status else None

        def step(kind: str, n: int = 0) -> None:
            text = {"download": "⬇️ Mengunduh gambar...",
                    "translate": f"🔤 Menerjemahkan {n} halaman... (bisa beberapa menit)",
                    "pdf": "📄 Membuat PDF..."}[kind]
            self.edit(job.chat_id, mid, f"{job.name}: {text}")

        try:
            max_pages = 0 if job.admin else int(setting("TG_MAKS_HALAMAN", 120))
            result = pipeline.run_link(self.engine, job.url, job.name, False, max_pages, step)
            self.deliver(job, result, mid)
        except KeyboardInterrupt:
            self.say(job.chat_id, f"Bot dihentikan sebelum {job.name} selesai. Kirim ulang linknya nanti.")
            raise
        except Exception as exc:
            import traceback
            traceback.print_exc()
            log(f"[bot] GAGAL {job.name}: {exc!r}")

    def deliver(self, job: Job, result: pipeline.Result, mid: int | None) -> None:
        limit = int(float(setting("TG_UKURAN_MAKS_MB", 45)) * 1024 * 1024)
        caption = f"{job.name} -> {job.target}"
        if result.skipped:
            caption += " (hasil yang sudah ada)"
        if result.missing:
            caption += f"\n⚠️ {len(result.missing)} halaman gagal diterjemahkan, dipakai versi asli."
        tmp = Path(cfg.WORK_DIR) / f"kirim_{job.uid}"
        try:
            parts = split_pdf(result.pdf, limit, tmp)
            for k, part in enumerate(parts, 1):
                cap = caption + (f"\nBagian {k}/{len(parts)}" if len(parts) > 1 else "")
                self.tg.send_document(job.chat_id, part, cap)
            self.edit(job.chat_id, mid, f"✅ {job.name}: selesai.")
            log(f"[bot] terkirim: {result.pdf.name} ({len(parts)} file)")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def friendly_error(exc: Exception, admin: bool) -> str:
    """Pesan error untuk pengguna. Teman tidak diberi detail teknis (path, perintah, dsb.)."""
    if isinstance(exc, subprocess.CalledProcessError):
        return "download gagal (link salah, sudah dihapus, atau butuh login Pixiv di sisi admin)."
    if isinstance(exc, TelegramError):
        return f"PDF sudah jadi tapi gagal dikirim ke Telegram ({exc})."
    msg = str(exc)
    if admin:
        return msg[:300]
    if isinstance(exc, RuntimeError):
        if "terlalu banyak halaman" in msg or "tidak ada gambar" in msg:
            return msg
        if "terjemahan gagal total" in msg:
            return "terjemahan gagal total. Coba lagi nanti atau kabari admin."
    return "terjadi kesalahan saat memproses. Coba lagi nanti atau kabari admin."


# ----------------------------------------------------------------------- main


def main() -> None:
    ap = argparse.ArgumentParser(description="Bot Telegram: link Pixiv/MangaDex -> PDF terjemahan")
    ap.add_argument("--cek", action="store_true", help="periksa token, ID, dan engine, lalu keluar")
    ap.add_argument("--engine", choices=ENGINE_NAMES, help="pakai mesin ini (menimpa ENGINE di pengaturan.py)")
    args = ap.parse_args()

    konfig.apply_secrets()
    try:
        engine = get_engine(args.engine or cfg.ENGINE)
    except ValueError as exc:
        sys.exit(f"{exc} (cek ENGINE di pengaturan.py)")
    token, admins, friends = load_secrets()
    store = Store(DATA_FILE)

    info, problems, warnings = pipeline.check_setup(engine, 0)
    info = [i for i in info if not i.startswith("Link di links.py")]
    if not token:
        problems.append("BOT_TOKEN kosong. Isi di telegram_rahasia.py (token dari @BotFather).")
    if not admins:
        warnings.append("ADMIN_IDS kosong: bot hanya menjawab /id sampai kamu mengisinya di telegram_rahasia.py.")
    info.append(f"Admin / teman           : {len(admins)} / {len(friends | store.allowed())}")

    tg = Telegram(token)
    me = None
    if token:
        try:
            me = tg.get_me()
            info.append(f"Bot Telegram            : @{me.get('username')}")
        except TelegramError as exc:
            problems.append("Token ditolak/tidak bisa dihubungi: " + str(exc))

    if args.cek:
        log("===== CEK BOT =====")
        for line in info:
            log(f"  {line}")
        for w in warnings:
            log(f"  [!] {w}")
        for p in problems:
            log(f"  [XX] {p}")
        log("\nSiap dijalankan." if not problems else "\nAda masalah yang harus diperbaiki dulu.")
        sys.exit(1 if problems else 0)

    for w in warnings:
        log(f"[!] {w}")
    if problems:
        log("Tidak bisa mulai:")
        for p in problems:
            log(f"  - {p}")
        sys.exit(1)

    bot = Bot(tg, engine, admins, friends, store)
    log(f"Bot aktif: @{me.get('username')}  |  engine: {engine.TITLE}  |  admin: {len(admins)}")
    log("Kirim link ke bot di Telegram. Tekan Ctrl+C untuk berhenti.\n")
    signal.signal(signal.SIGINT, pipeline._on_sigint)
    poller = threading.Thread(target=bot.poll_loop, daemon=True)
    poller.start()
    try:
        bot.work_loop()
    except KeyboardInterrupt:
        pass
    finally:
        bot.stop.set()
        log("\nBot dihentikan.")


if __name__ == "__main__":
    main()
