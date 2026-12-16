"""
Engine manga-image-translator (zyddnys)  -  folder manga-image-translator/

Kode aslinya dipakai utuh (GPL-3.0). Adapter menjalankan modul `manga_translator` sebagai
program utamanya sendiri (setara `python -m manga_translator local ...`) langsung dari
Python: parsing argumen, mode local, config JSON, dictionary pre/post, retry, semuanya
logika asli mereka. Logika zyddnys menangkap error sendiri, jadi keberhasilan dinilai
dari file hasil yang ada, bukan dari kode keluar.
"""

from __future__ import annotations

import ast
import json
import os
import runpy
import sys
from pathlib import Path

from konfig import cfg

from . import exit_code, in_directory, missing_modules

NAME = "zyddnys"
TITLE = "manga-image-translator (zyddnys)"

# Translator zyddnys -> env var yang wajib terisi. Translator offline tidak butuh kunci.
TRANSLATOR_KEY_ENV = {
    "chatgpt": "OPENAI_API_KEY",
    "chatgpt_2stage": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "gemini_2stage": "GEMINI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "groq": "GROQ_API_KEY",
    "deepl": "DEEPL_AUTH_KEY",
    "atlascloud": "ATLASCLOUD_API_KEY",
    "api_route": "API_ROUTE_API_KEY",
}
_NEEDS_OTHER_CREDENTIALS = {"baidu", "youdao", "caiyun", "papago"}

_REQUIRED_MODULES = ["torch", "pydantic", "kornia", "pydensecrf"]


def folder() -> Path:
    return Path(cfg.ZYDDNYS_DIR)


# ---- membaca tabel milik zyddnys secara statis (tanpa mengimpor paket berat) ----

def _literal_dict(path: Path, var: str) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == var for t in node.targets):
            return ast.literal_eval(node.value)
    return {}


def valid_languages(root: Path | None = None) -> dict[str, str]:
    """{'IND': 'Indonesian', ...} dari manga_translator/translators/common.py."""
    return _literal_dict((root or folder()) / "manga_translator" / "translators" / "common.py", "VALID_LANGUAGES")


def translator_names(root: Path | None = None) -> list[str]:
    """Nilai enum Translator dari manga_translator/config.py."""
    path = (root or folder()) / "manga_translator" / "config.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Translator":
            out = []
            for stmt in node.body:
                if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant):
                    out.append(stmt.value.value)
            return out
    return []


def lang_code(language: str, root: Path | None = None) -> str | None:
    """Terima nama ('Indonesian') atau kode ('IND'); kembalikan kode zyddnys."""
    langs = valid_languages(root)
    key = language.strip()
    if key.upper() in langs:
        return key.upper()
    for code, label in langs.items():
        if label.lower() == key.lower():
            return code
    return None


def check():
    info, problems, warnings = [], [], []
    root = folder()
    if not (root / "manga_translator" / "__main__.py").exists():
        problems.append(f"manga_translator tidak ditemukan di: {root} (cek ZYDDNYS_DIR)")
        return info, problems, warnings
    info.append(f"manga-image-translator  : {root}")

    if sys.version_info < (3, 12):
        problems.append("manga-image-translator butuh Python 3.12 atau lebih baru.")
    miss = missing_modules(_REQUIRED_MODULES)
    if miss:
        problems.append(
            f"Library zyddnys belum terpasang ({', '.join(miss)}). Pasang PyTorch dulu, lalu: "
            "pip install -r requirements_zyddnys.txt")

    names = translator_names(root)
    tr = cfg.ZYDDNYS_TRANSLATOR
    if tr not in names:
        problems.append(f"ZYDDNYS_TRANSLATOR '{tr}' tidak dikenal. Pilihan: {', '.join(names)}")
    else:
        key_env = TRANSLATOR_KEY_ENV.get(tr)
        info.append(f"Translator              : {tr}")
        if key_env is None:
            if tr in _NEEDS_OTHER_CREDENTIALS:
                warnings.append(f"Translator '{tr}' butuh kredensial khusus; set lewat ZYDDNYS_ENV atau API_KEYS.")
        elif os.environ.get(key_env):
            info.append("API key                 : terisi")
        else:
            problems.append(f"API key kosong. Isi {key_env} di API_KEYS (kunci_api.py) atau set environment variable.")

    code = lang_code(cfg.OUTPUT_LANGUAGE, root)
    if code is None:
        problems.append(f"OUTPUT_LANGUAGE '{cfg.OUTPUT_LANGUAGE}' tidak didukung zyddnys. "
                        f"Pilihan: {', '.join(valid_languages(root).values())}")
    else:
        info.append(f"Bahasa tujuan           : {code} ({valid_languages(root)[code]}), bahasa asli terdeteksi otomatis")

    if cfg.ZYDDNYS_FONT and not Path(cfg.ZYDDNYS_FONT).is_file():
        problems.append(f"ZYDDNYS_FONT tidak ditemukan: {cfg.ZYDDNYS_FONT}")
    if cfg.OUTPUT_FORMAT not in ("jpeg", "png", "auto"):
        problems.append("OUTPUT_FORMAT harus 'jpeg', 'png', atau 'auto'.")
    return info, problems, warnings


def _merge(base: dict, extra: dict) -> dict:
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def build_config(code: str) -> dict:
    """Isi file config JSON zyddnys: translator + bahasa tujuan, lalu ZYDDNYS_CONFIG milikmu."""
    conf = {"translator": {"translator": cfg.ZYDDNYS_TRANSLATOR, "target_lang": code}}
    return _merge(conf, json.loads(json.dumps(cfg.ZYDDNYS_CONFIG)))


def _use_gpu() -> bool:
    if cfg.FORCE_CPU:
        return False
    if cfg.ZYDDNYS_GPU != "auto":
        return bool(cfg.ZYDDNYS_GPU)
    try:
        import torch
        return bool(torch.cuda.is_available() or torch.backends.mps.is_available())
    except Exception:
        return False


def build_argv(staged_dir: Path, out_dir: Path, config_path: Path, use_gpu: bool) -> list[str]:
    """Argumen untuk `python -m manga_translator` (fungsi murni, mudah diuji)."""
    argv = [
        "local",
        "-i", str(Path(staged_dir).resolve()),
        "-o", str(Path(out_dir).resolve()),
        "--config-file", str(Path(config_path).resolve()),
        "--ignore-errors",
        "--attempts", str(int(cfg.ZYDDNYS_PERCOBAAN)),
    ]
    if cfg.OUTPUT_FORMAT == "jpeg":
        argv += ["-f", "jpg", "--save-quality", str(int(cfg.JPEG_QUALITY))]
    elif cfg.OUTPUT_FORMAT == "png":
        argv += ["-f", "png"]
    if use_gpu:
        argv.append("--use-gpu")
    if cfg.ZYDDNYS_FONT:
        argv += ["--font-path", str(Path(cfg.ZYDDNYS_FONT).resolve())]
    if cfg.ZYDDNYS_PRE_DICT:
        argv += ["--pre-dict", str(Path(cfg.ZYDDNYS_PRE_DICT).resolve())]
    if cfg.ZYDDNYS_POST_DICT:
        argv += ["--post-dict", str(Path(cfg.ZYDDNYS_POST_DICT).resolve())]
    return argv + list(cfg.ZYDDNYS_EXTRA_ARGS)


def translate(name: str, staged_dir: Path, out_dir: Path, work_dir: Path) -> int:
    root = folder()
    out_dir, work_dir = Path(out_dir), Path(work_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    # zyddnys membaca env (kunci, nama model, base URL) saat paketnya diimpor, jadi diatur dulu
    for key, value in dict(cfg.ZYDDNYS_ENV).items():
        os.environ[str(key)] = str(value)

    config_path = work_dir / "zyddnys_config.json"
    config_path.write_text(json.dumps(build_config(lang_code(cfg.OUTPUT_LANGUAGE, root)), indent=2), encoding="utf-8")
    argv = build_argv(staged_dir, out_dir, config_path, _use_gpu())

    with in_directory(root):
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        sys.argv = ["manga_translator", *argv]
        try:
            runpy.run_module("manga_translator", run_name="__main__", alter_sys=True)
            return 0
        except SystemExit as exc:  # mereka keluar dengan sys.exit(0) saat dibatalkan
            return exit_code(exc)


def find_output(out_dir: Path, stem: str) -> Path | None:
    hits = [p for p in sorted(Path(out_dir).glob(f"{stem}.*")) if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
    return hits[0] if hits else None
