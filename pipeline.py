#!/usr/bin/env python3
"""
pipeline.py  -  Link Pixiv/MangaDex  ->  download  ->  terjemahan  ->  1 PDF per link

Alur milikmu (download gallery-dl, urut natural, satu link satu hasil) disambung ke logika asli
dua proyek terjemahan: MangaTranslator (grinnch) dan manga-image-translator (zyddnys).
Pilih mesinnya lewat ENGINE di pengaturan.py atau --engine.

Yang kamu isi:
    links.py        daftar link
    kunci_api.py    data rahasia (API key, token)
    pengaturan.py   pengaturan biasa (engine, bahasa, font, dll.)

Pemakaian
    python pipeline.py                   ditanya di terminal: link, bahasa tujuan, bahasa asli;
                                         lalu otomatis download -> terjemah -> PDF
    python pipeline.py LINK --bahasa Indonesian   langsung jalan tanpa tanya
    python pipeline.py --tanpa-tanya     pakai links.py dan pengaturan.py saja
    python pipeline.py --cek             cek kelengkapan pengaturan tanpa memproses apa pun
    python pipeline.py --engine zyddnys  pakai mesin lain untuk run ini
    python pipeline.py --no-translate    download + PDF saja
    python pipeline.py --force           buat ulang PDF yang sudah ada
    python bot.py                        versi Telegram: kirim link ke bot, PDF dikirim balik

PDF yang sudah ada otomatis dilewati, jadi kalau skrip terhenti tinggal dijalankan lagi.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Callable, NamedTuple

try:
    import img2pdf
    from PIL import Image
except ImportError:
    sys.exit("Library belum lengkap. Jalankan: pip install -r requirements.txt")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # supaya konfig dan engines selalu ketemu, dari folder mana pun dijalankan

import konfig  # noqa: E402
from konfig import cfg  # noqa: E402
from engines import ENGINE_NAMES, get_engine  # noqa: E402

DOWNLOAD_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
TRANSLATOR_EXTS = {".jpg", ".jpeg", ".png", ".webp"}  # yang dibaca kedua mesin

CANCELLED = False  # zyddnys menelan Ctrl+C (sys.exit(0)), jadi pembatalan dicatat sendiri


def _on_sigint(signum, frame):
    global CANCELLED
    CANCELLED = True
    raise KeyboardInterrupt


def log(msg: str = "") -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------- links

def sanitize(text: str) -> str:
    return re.sub(r"[^\w.-]+", "_", text).strip("._") or "untitled"


def make_name(url: str, custom: str | None = None) -> str:
    """Nama PDF yang stabil (diambil dari id link), supaya urutan link boleh berubah."""
    if custom:
        return sanitize(custom)
    m = re.search(r"pixiv\.net/(?:\w+/)?artworks/(\d+)", url)
    if m:
        return f"pixiv_{m.group(1)}"
    m = re.search(r"pixiv\.net/(?:\w+/)?users/(\d+)", url)
    if m:
        return f"pixiv_user_{m.group(1)}"
    m = re.search(r"mangadex\.org/(title|manga|chapter)/([0-9a-fA-F-]{36})", url)
    if m:
        kind = "chapter" if m.group(1) == "chapter" else "title"
        return f"mangadex_{kind}_{m.group(2)[:8]}"
    return sanitize(re.sub(r"^https?://", "", url))[:60]


def to_entries(items) -> list[tuple[str, str]]:
    """Daftar link (string atau (link, nama)) -> [(link, nama PDF)], tanpa duplikat."""
    entries: list[tuple[str, str]] = []
    seen: set[str] = set()
    for item in items:
        url, custom = (item, None) if isinstance(item, str) else (item[0], item[1])
        url = url.strip()
        if not url:
            continue
        name = make_name(url, custom)
        if name in seen:
            log(f"[!] Dilewati (link/nama ganda): {url}")
            continue
        seen.add(name)
        entries.append((url, name))
    return entries


def load_links() -> list[tuple[str, str]]:
    links_mod = konfig.load_module("links.py", required=False)
    return to_entries(getattr(links_mod, "LINKS", []))


# ------------------------------------------------------ mode interaktif

COMMON_LANGUAGES = ["Indonesian", "English", "Japanese", "Korean", "Chinese (Simplified)",
                    "Spanish", "Vietnamese", "Thai"]
SOURCE_LANGUAGES = ["Japanese", "Korean", "Chinese (Simplified)", "English"]


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip()
    except EOFError:
        return ""


def ask_links() -> list[str]:
    log("Tempel link Pixiv/MangaDex, satu per baris. Tekan Enter di baris kosong kalau sudah selesai.")
    log("(Kalau langsung Enter tanpa mengisi apa pun, dipakai daftar link di links.py.)")
    urls: list[str] = []
    while True:
        line = ask("  link> " if not urls else "  link berikutnya (kosong = selesai)> ")
        if not line:
            return urls
        if not re.match(r"https?://", line):
            log("  [!] Bukan link (harus diawali http:// atau https://), diabaikan.")
            continue
        urls.append(line)


def pick_language(title: str, default: str, options: list[str], is_valid=None) -> str:
    log(f"\n{title} (Enter = {default}):")
    for i, option in enumerate(options, 1):
        log(f"  {i}. {option}")
    while True:
        s = ask("  pilih nomor atau ketik nama bahasa> ")
        if not s:
            return default
        if s.isdigit() and 1 <= int(s) <= len(options):
            return options[int(s) - 1]
        for option in options:
            if option.lower() == s.lower():
                return option
        if is_valid is None or is_valid(s):
            return s
        log("  [!] Bahasa itu tidak didukung engine ini, coba lagi.")


def language_options(engine) -> tuple[list[str], Callable[[str], bool] | None]:
    """Daftar bahasa tujuan yang ditawarkan + pemeriksa bahasa ketikan sendiri (None = bebas)."""
    if engine is not None and engine.NAME == "zyddnys":
        from engines import zyddnys as _zy
        return ([x for x in COMMON_LANGUAGES if _zy.lang_code(x)],
                lambda s: _zy.lang_code(s) is not None)
    return list(COMMON_LANGUAGES), None


def reading_direction_for(source_language: str) -> str:
    return "rtl" if source_language.strip().lower() == "japanese" else "ltr"


def confirm_start(n_links: int, engine) -> bool:
    log("\n----- Ringkasan -----")
    log(f"  Link   : {n_links}")
    log(f"  Engine : {engine.TITLE if engine else 'tanpa terjemahan'}")
    if engine:
        src = (f"{cfg.INPUT_LANGUAGE} (arah baca {cfg.READING_DIRECTION})"
               if engine.NAME == "mangatranslator" else "terdeteksi otomatis")
        log(f"  Bahasa : {src} -> {cfg.OUTPUT_LANGUAGE}")
    return ask("Mulai? [Enter = ya, n = batal] ").lower() not in ("n", "no", "t", "tidak")


# ------------------------------------------------------------- download

def gallery_dl_cmd() -> list[str] | None:
    exe = shutil.which("gallery-dl")
    if exe:
        return [exe]
    import importlib.util
    if importlib.util.find_spec("gallery_dl"):
        return [sys.executable, "-m", "gallery_dl"]
    return None


def natural_key(path: Path):
    return [
        [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", part)]
        for part in path.parts
    ]


def download(url: str, raw_dir: Path) -> list[Path]:
    """Download dengan gallery-dl (logika lamamu), hasilnya diurutkan natural."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    cmd = [*gallery_dl_cmd(), "-d", str(raw_dir)]
    temp_cfg: str | None = None
    token = konfig.kunci("PIXIV_REFRESH_TOKEN")
    try:
        if token:  # config sementara (0600), dihapus setelah download
            fd, temp_cfg = tempfile.mkstemp(prefix="gdl_", suffix=".json", dir=str(raw_dir.parent))
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"extractor": {"pixiv": {"refresh-token": token}}}, fh)
            cmd += ["-c", temp_cfg]
        subprocess.run([*cmd, url], check=True, env=konfig.clean_env())
    finally:
        if temp_cfg:
            Path(temp_cfg).unlink(missing_ok=True)
    images = [p for p in raw_dir.rglob("*") if p.is_file() and p.suffix.lower() in DOWNLOAD_EXTS]
    images.sort(key=lambda p: natural_key(p.relative_to(raw_dir)))
    return images


def save_zip(images: list[Path], zip_path: Path) -> None:
    """ZIP bernomor 0.jpg, 1.png, ... seperti di gabung_pixiv.py lamamu."""
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED) as archive:
        for page, image in enumerate(images):
            archive.write(image, f"{page}{image.suffix.lower()}")


def stage_pages(images: list[Path], staged_dir: Path) -> list[Path]:
    """Salin semua halaman ke satu folder datar bernomor urut (0001.jpg, 0002.png, ...)."""
    shutil.rmtree(staged_dir, ignore_errors=True)
    staged_dir.mkdir(parents=True)
    width = max(4, len(str(len(images))))
    staged = []
    for i, src in enumerate(images, 1):
        stem = f"{i:0{width}d}"
        ext = src.suffix.lower()
        if ext in TRANSLATOR_EXTS:
            dst = staged_dir / f"{stem}{ext}"
            shutil.copy2(src, dst)
        else:  # gif/bmp -> png supaya terbaca mesin
            dst = staged_dir / f"{stem}.png"
            with Image.open(src) as im:
                im.convert("RGB").save(dst)
        staged.append(dst)
    return staged


def collect_pages(engine, staged: list[Path], out_dir: Path) -> tuple[list[Path], list[str]]:
    """Pakai halaman hasil terjemahan; kalau ada yang gagal, pakai halaman aslinya."""
    pages, missing = [], []
    for src in staged:
        hit = engine.find_output(out_dir, src.stem)
        if hit:
            pages.append(hit)
        else:
            pages.append(src)
            missing.append(src.stem)
    return pages, missing


# ------------------------------------------------------------------ pdf

def pdf_ready(path: Path, tmp_dir: Path, idx: int) -> Path:
    """Kembalikan path yang aman untuk img2pdf (tanpa alpha, format didukung)."""
    ext = path.suffix.lower()
    with Image.open(path) as im:
        has_alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
        if ext in (".jpg", ".jpeg") and im.mode in ("RGB", "L", "CMYK"):
            return path
        if ext == ".png" and not has_alpha and im.mode in ("RGB", "L"):
            return path
        if has_alpha:
            rgba = im.convert("RGBA")
            out = Image.new("RGB", rgba.size, "white")
            out.paste(rgba, mask=rgba.split()[3])
        else:
            out = im.convert("RGB")
    if ext == ".png":
        dst = tmp_dir / f"{idx:05d}.png"
        out.save(dst)
    else:
        dst = tmp_dir / f"{idx:05d}.jpg"
        out.save(dst, quality=95)
    return dst


def build_pdf(pages: list[Path], pdf_path: Path) -> None:
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    part = pdf_path.with_name(pdf_path.name + ".part")
    try:
        with tempfile.TemporaryDirectory() as td:
            ready = [str(pdf_ready(p, Path(td), i)) for i, p in enumerate(pages)]
            dpi = float(cfg.PDF_DPI)
            layout = img2pdf.get_fixed_dpi_layout_fun((dpi, dpi))
            with open(part, "wb") as fh:
                img2pdf.convert(ready, layout_fun=layout, outputstream=fh)
        os.replace(part, pdf_path)
    finally:
        part.unlink(missing_ok=True)


# ----------------------------------------------------------------- main

class Result(NamedTuple):
    pdf: Path
    pages: int           # 0 kalau dilewati (PDF sudah ada)
    missing: list        # halaman yang gagal diterjemahkan (dipakai versi aslinya)
    skipped: bool


def run_link(engine, url: str, name: str, force: bool = False, max_pages: int = 0,
             step: Callable[..., None] | None = None) -> Result:
    """Proses satu link sampai jadi PDF. Melempar error kalau gagal.

    max_pages > 0 membatasi jumlah halaman (dipakai bot Telegram); step(kind, n) dipanggil di
    tiap tahap: "download", "translate" (n = jumlah halaman), "pdf".
    """
    def notify(kind: str, n: int = 0) -> None:
        if step:
            step(kind, n)

    label = engine.NAME if engine else "asli"
    # Hasil terjemahan memuat bahasa di namanya, supaya link yang sama bisa diterjemahkan ke bahasa lain
    stem = f"{name}_{sanitize(cfg.OUTPUT_LANGUAGE).lower()}" if engine else name
    pdf_path = Path(cfg.OUTPUT_DIR) / label / f"{stem}.pdf"
    zip_path = Path(cfg.ZIP_DIR) / f"{name}.zip"
    zip_wanted = bool(cfg.SIMPAN_ZIP_ASLI)
    if pdf_path.exists() and (not zip_wanted or zip_path.exists()) and not force:
        return Result(pdf_path, 0, [], True)

    work = Path(cfg.WORK_DIR) / label / stem
    log("-> Download...")
    notify("download")
    images = download(url, work / "raw")
    if not images:
        raise RuntimeError("tidak ada gambar yang terunduh")
    log(f"   {len(images)} halaman")
    if max_pages and len(images) > max_pages:
        shutil.rmtree(work, ignore_errors=True)
        raise RuntimeError(f"terlalu banyak halaman ({len(images)}; batasnya {max_pages})")

    if zip_wanted:
        save_zip(images, zip_path)
        log(f"   ZIP asli: {zip_path}")

    missing: list[str] = []
    if engine:
        staged = stage_pages(images, work / "staged")
        log(f"-> Terjemahan ({engine.TITLE})...")
        notify("translate", len(staged))
        out_dir = work / "translated"
        shutil.rmtree(out_dir, ignore_errors=True)
        code = engine.translate(stem, work / "staged", out_dir, work)
        if CANCELLED:
            raise KeyboardInterrupt
        pages, missing = collect_pages(engine, staged, out_dir)
        if len(missing) == len(staged):
            raise RuntimeError(
                f"terjemahan gagal total (kode {code}); PDF tidak dibuat. "
                f"File sementara disimpan di {work}"
            )
    else:
        pages = images

    log("-> Membuat PDF...")
    notify("pdf")
    build_pdf(pages, pdf_path)
    if bool(cfg.CLEANUP):
        shutil.rmtree(work, ignore_errors=True)
    return Result(pdf_path, len(pages), missing, False)


def process(engine, url: str, name: str, force: bool) -> str:
    """Proses satu link. Mengembalikan keterangan hasil; melempar error kalau gagal."""
    r = run_link(engine, url, name, force)
    if r.skipped:
        return f"dilewati (PDF sudah ada): {r.pdf.name}"
    note = (f" | {len(r.missing)} halaman gagal diterjemahkan, "
            f"dipakai versi asli: {', '.join(r.missing)}") if r.missing else ""
    return f"OK: {r.pdf} ({r.pages} halaman){note}"


def check_setup(engine, n_links: int):
    info = [f"Link di links.py        : {n_links}"]
    problems: list[str] = []
    warnings: list[str] = []
    if gallery_dl_cmd() is None:
        problems.append("gallery-dl tidak ditemukan. Jalankan: pip install gallery-dl")
    else:
        info.append("gallery-dl             : ditemukan")
    info.append("Token Pixiv (kunci_api) : "
                + ("terisi" if konfig.kunci("PIXIV_REFRESH_TOKEN") else "kosong (pakai config gallery-dl)"))
    if engine:
        info.append(f"Engine                  : {engine.TITLE}")
        i, p, w = engine.check()
        info += i
        problems += p
        warnings += w
    else:
        info.append("Engine                  : tanpa terjemahan")
    return info, problems, warnings


def main() -> None:
    ap = argparse.ArgumentParser(description="Pixiv/MangaDex -> terjemah -> 1 PDF per link")
    ap.add_argument("links", nargs="*", help="link yang diproses (kalau kosong: ditanya di terminal / dari links.py)")
    ap.add_argument("--bahasa", help="bahasa tujuan, mis. Indonesian (menimpa OUTPUT_LANGUAGE)")
    ap.add_argument("--asal", help="bahasa asli, mis. Korean (MangaTranslator; menimpa INPUT_LANGUAGE)")
    ap.add_argument("--cek", action="store_true", help="cek pengaturan lalu keluar")
    ap.add_argument("--engine", choices=ENGINE_NAMES, help="pakai mesin ini (menimpa ENGINE di pengaturan.py)")
    ap.add_argument("--no-translate", action="store_true", help="lewati terjemahan")
    ap.add_argument("--force", action="store_true", help="buat ulang PDF yang sudah ada")
    ap.add_argument("--tanpa-tanya", action="store_true", help="jangan tanya apa pun, pakai links.py dan pengaturan.py")
    ap.add_argument("--interaktif", action="store_true", help="paksa bertanya di terminal (walau bukan terminal asli)")
    args = ap.parse_args()

    konfig.apply_secrets()  # kunci masuk environment proses ini, sebelum engine apa pun dimuat
    try:
        engine = None if args.no_translate else get_engine(args.engine or cfg.ENGINE)
    except ValueError as exc:
        sys.exit(f"{exc} (cek ENGINE di pengaturan.py)")

    # Bertanya di terminal kalau dijalankan manual (atau dipaksa), kecuali --cek / --tanpa-tanya
    prompting = (args.interaktif or (sys.stdin.isatty() and not args.tanpa_tanya)) and not args.cek

    if args.bahasa:
        cfg.OUTPUT_LANGUAGE = args.bahasa
    if args.asal:
        cfg.INPUT_LANGUAGE = args.asal
        cfg.READING_DIRECTION = reading_direction_for(args.asal)

    if args.links:
        entries = to_entries(args.links)
    else:
        entries = []
        if prompting:
            log("\n===== MANGA PIPELINE =====")
            entries = to_entries(ask_links())
        if not entries:
            entries = load_links()
            if prompting and entries:
                log(f"Memakai {len(entries)} link dari links.py.")

    if prompting and engine:
        if not args.bahasa:
            options, valid = language_options(engine)
            cfg.OUTPUT_LANGUAGE = pick_language("Bahasa tujuan", cfg.OUTPUT_LANGUAGE, options, valid)
        if engine.NAME == "mangatranslator" and not args.asal:
            chosen = pick_language("Bahasa asli manga", cfg.INPUT_LANGUAGE, SOURCE_LANGUAGES)
            if chosen != cfg.INPUT_LANGUAGE:
                cfg.INPUT_LANGUAGE = chosen
                cfg.READING_DIRECTION = reading_direction_for(chosen)
        elif engine.NAME == "zyddnys":
            log("\nBahasa asli terdeteksi otomatis oleh zyddnys.")

    info, problems, warnings = check_setup(engine, len(entries))

    if args.cek:
        log("===== CEK PENGATURAN =====")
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
    if not entries:
        sys.exit("Tidak ada link. Tempel link saat ditanya, atau isi daftar LINKS di links.py.")
    if prompting and not confirm_start(len(entries), engine):
        sys.exit("Dibatalkan.")

    signal.signal(signal.SIGINT, _on_sigint)
    results: list[tuple[str, bool, str]] = []
    cancelled = False
    for i, (url, name) in enumerate(entries, 1):
        log(f"\n===== [{i}/{len(entries)}] {name} =====\n{url}")
        try:
            msg = process(engine, url, name, args.force)
            results.append((name, True, msg))
        except KeyboardInterrupt:
            cancelled = True
            log("Dibatalkan oleh pengguna.")
            break
        except Exception as exc:  # satu link gagal tidak menghentikan yang lain
            msg = f"GAGAL: {exc}"
            results.append((name, False, msg))
        log(msg)

    failed = [r for r in results if not r[1]]
    log("\n===== RINGKASAN =====")
    for name, ok, msg in results:
        log(f"[{'OK' if ok else 'XX'}] {name}: {msg}")
    log(f"\nSelesai: {len(results) - len(failed)} berhasil, {len(failed)} gagal"
        + (f", {len(entries) - len(results)} belum diproses (dibatalkan)." if cancelled else "."))
    log(f"PDF ada di: {Path(cfg.OUTPUT_DIR) / (engine.NAME if engine else 'asli')}")
    sys.exit(130 if cancelled else (1 if failed else 0))


if __name__ == "__main__":
    main()
