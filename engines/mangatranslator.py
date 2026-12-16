"""
Engine MangaTranslator (grinnch)  -  folder Translator/

Kode aslinya dipakai utuh. Adapter memanggil main() milik MangaTranslator langsung dari
Python: seluruh logikanya (konfigurasi, validasi, deteksi, OCR/terjemahan, cleaning,
rendering, glosarium, retry halaman gagal) berjalan persis seperti dari command line.
Keuntungan dibanding subprocess: model cukup dimuat sekali untuk semua link.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

from konfig import cfg

from . import exit_code, in_directory, missing_modules

NAME = "mangatranslator"
TITLE = "MangaTranslator (grinnch)"

# Env var API key tiap provider (sesuai core/config.py MangaTranslator)
PROVIDER_KEY_ENV = {
    "Google": ("GOOGLE_API_KEY", "GEMINI_API_KEY"),
    "OpenAI": ("OPENAI_API_KEY",),
    "Anthropic": ("ANTHROPIC_API_KEY",),
    "SpaceXAI": ("SPACEXAI_API_KEY", "XAI_API_KEY"),
    "Meta Model": ("META_MODEL_API_KEY", "META_API_KEY"),
    "DeepSeek": ("DEEPSEEK_API_KEY",),
    "Z.ai": ("ZAI_API_KEY",),
    "Moonshot AI": ("MOONSHOT_API_KEY",),
    "Xiaomi MiMo": ("MIMO_API_KEY",),
    "QwenCloud": ("QWENCLOUD_API_KEY", "QWEN_API_KEY"),
    "OpenCode": ("OPENCODE_API_KEY", "OPENCODE_ZEN_API_KEY", "OPENCODE_GO_API_KEY"),
    "OpenRouter": ("OPENROUTER_API_KEY",),
    "OpenAI-Compatible": ("OPENAI_COMPATIBLE_API_KEY",),
}

_REQUIRED_MODULES = ["torch", "ultralytics", "cv2", "skia", "uharfbuzz"]
_main_module = None  # main.py dimuat sekali, dipakai ulang untuk semua link


def folder() -> Path:
    return Path(cfg.MANGATRANSLATOR_DIR)


def has_fonts(d: Path) -> bool:
    return d.is_dir() and (any(d.glob("*.ttf")) or any(d.glob("*.otf")))


def find_font_pack(setting, base: Path) -> Path | None:
    """MangaTranslator butuh folder yang LANGSUNG berisi .ttf/.otf."""
    if setting:
        p = Path(setting)
        p = p if p.is_absolute() else base / p
        return p.resolve() if has_fonts(p) else None
    root = base / "fonts"
    if not root.is_dir():
        return None
    for cand in [root, *sorted(x for x in root.iterdir() if x.is_dir())]:
        if has_fonts(cand):
            return cand.resolve()
    return None


def check():
    """Kembalikan (info, masalah, peringatan). Tidak pernah memuat nilai rahasia."""
    info, problems, warnings = [], [], []
    root = folder()
    if not (root / "main.py").exists():
        problems.append(f"main.py MangaTranslator tidak ditemukan di: {root} (cek MANGATRANSLATOR_DIR)")
        return info, problems, warnings
    info.append(f"MangaTranslator         : {root}")

    if sys.version_info < (3, 11):
        problems.append("MangaTranslator butuh Python 3.11 atau lebih baru.")
    miss = missing_modules(_REQUIRED_MODULES)
    if miss:
        problems.append(
            f"Library MangaTranslator belum terpasang ({', '.join(miss)}). Pasang PyTorch dulu, lalu: "
            "pip install -r requirements_mangatranslator.txt")

    if cfg.MT_PROVIDER not in PROVIDER_KEY_ENV:
        problems.append(f"MT_PROVIDER '{cfg.MT_PROVIDER}' tidak dikenal. Pilihan: {', '.join(PROVIDER_KEY_ENV)}")
    else:
        info.append(f"Provider / bahasa       : {cfg.MT_PROVIDER} / {cfg.INPUT_LANGUAGE} -> {cfg.OUTPUT_LANGUAGE}")
        names = PROVIDER_KEY_ENV[cfg.MT_PROVIDER]
        if any(os.environ.get(n) for n in names):
            info.append("API key                 : terisi")
        elif cfg.MT_PROVIDER == "OpenAI-Compatible":
            warnings.append("API key kosong (tidak apa-apa kalau endpoint lokalmu tidak memakainya).")
        else:
            problems.append(f"API key kosong. Isi {names[0]} di API_KEYS (kunci_api.py) atau set environment variable.")

    font = find_font_pack(cfg.MT_FONT_PACK, root)
    if font:
        info.append(f"Font pack               : {font}")
    else:
        problems.append(
            "Font pack tidak ditemukan. Taruh satu folder berisi file .ttf/.otf di "
            f"{root / 'fonts'} (mis. fonts/Komika Hand/KOMIKA-HAND.ttf), atau isi MT_FONT_PACK di pengaturan.py.")

    if cfg.OUTPUT_FORMAT not in ("jpeg", "png", "auto"):
        problems.append("OUTPUT_FORMAT harus 'jpeg', 'png', atau 'auto'.")
    if cfg.MT_OSB_ENABLE and not os.environ.get("HF_TOKEN"):
        warnings.append("MT_OSB_ENABLE aktif tapi HF_TOKEN kosong (isi di API_KEYS kunci_api.py).")
    return info, problems, warnings


def build_argv(staged_dir: Path, out_dir: Path, glossary: Path, font: Path | None) -> list[str]:
    """Argumen untuk main.py MangaTranslator (fungsi murni, mudah diuji)."""
    argv = [
        "--input", str(Path(staged_dir).resolve()),
        "--batch",
        "--output", str(Path(out_dir).resolve()),
        "--provider", cfg.MT_PROVIDER,
        "--input-language", cfg.INPUT_LANGUAGE,
        "--output-language", cfg.OUTPUT_LANGUAGE,
        "--reading-direction", cfg.READING_DIRECTION,
        "--output-format", cfg.OUTPUT_FORMAT,
        "--jpeg-quality", str(int(cfg.JPEG_QUALITY)),
        "--parallel-requests", str(int(cfg.MT_PARALLEL_REQUESTS)),
        "--batch-glossary-file", str(Path(glossary).resolve()),
    ]
    if font:
        argv += ["--font-dir", str(font)]
    if cfg.MT_MODEL_NAME:
        argv += ["--model-name", cfg.MT_MODEL_NAME]
    if cfg.FORCE_CPU:
        argv.append("--cpu")
    if cfg.MT_OSB_ENABLE:
        argv.append("--osb-enable")
        osb_font = find_font_pack(cfg.MT_OSB_FONT_PACK, folder()) if cfg.MT_OSB_FONT_PACK else None
        if osb_font:
            argv += ["--osb-font-dir", str(osb_font)]
    return argv + list(cfg.MT_EXTRA_ARGS)


def _load_main(root: Path):
    global _main_module
    if _main_module is None:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        spec = importlib.util.spec_from_file_location("mangatranslator_main", root / "main.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _main_module = module
    return _main_module


def translate(name: str, staged_dir: Path, out_dir: Path, work_dir: Path) -> int:
    root = folder()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    glossary = Path(cfg.GLOSSARY_DIR) / f"{name}.txt"  # satu glosarium per link, tidak tercampur
    glossary.parent.mkdir(parents=True, exist_ok=True)
    argv = build_argv(staged_dir, out_dir, glossary, find_font_pack(cfg.MT_FONT_PACK, root))
    with in_directory(root):
        sys.argv = ["main.py", *argv]
        try:
            _load_main(root).main()
            return 0
        except SystemExit as exc:  # main() keluar dengan kode 1 kalau ada halaman gagal
            return exit_code(exc)


def find_output(out_dir: Path, stem: str) -> Path | None:
    hits = sorted(Path(out_dir).glob(f"{stem}_translated.*"))
    return hits[0] if hits else None
