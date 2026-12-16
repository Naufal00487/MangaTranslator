"""
konfig.py  -  memuat pengaturan.py dan kunci_api.py, lalu menerapkan kunci ke environment.

Modul ini hanya perekat; yang kamu isi ada di pengaturan.py, kunci_api.py, dan links.py.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_module(filename: str, required: bool = True):
    """Muat file .py di folder ini berdasarkan path (bukan lewat sys.path)."""
    path = HERE / filename
    if not path.exists():
        if required:
            sys.exit(f"{filename} tidak ditemukan di {HERE}")
        return None
    spec = importlib.util.spec_from_file_location(f"pipeline_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cfg = load_module("pengaturan.py")
_kunci = load_module("kunci_api.py", required=False)


def kunci(name: str) -> str:
    """Satu isian rahasia tunggal dari kunci_api.py ('' kalau kosong/tidak ada)."""
    return str(getattr(_kunci, name, "") or "").strip() if _kunci else ""


def api_keys() -> dict[str, str]:
    """API_KEYS dari kunci_api.py: {NAMA_ENV_VAR: nilai}, hanya yang terisi."""
    raw = getattr(_kunci, "API_KEYS", {}) if _kunci else {}
    return {str(k): str(v).strip() for k, v in raw.items() if str(v or "").strip()}


def apply_secrets() -> None:
    """Pasang kunci ke environment proses ini (dibaca engine lewat os.environ).

    Nilai di kunci_api.py menang atas environment variable lama. Kunci tidak pernah
    dicetak dan tidak masuk ke command line apa pun.
    """
    for name, value in api_keys().items():
        os.environ[name] = value
    if kunci("HF_TOKEN"):
        os.environ["HF_TOKEN"] = kunci("HF_TOKEN")


def clean_env() -> dict[str, str]:
    """Salinan environment tanpa kunci API/token, untuk program luar (gallery-dl)."""
    secret_names = set(api_keys()) | {"HF_TOKEN", "PIXIV_REFRESH_TOKEN", "TELEGRAM_BOT_TOKEN"}
    return {k: v for k, v in os.environ.items() if k not in secret_names}
