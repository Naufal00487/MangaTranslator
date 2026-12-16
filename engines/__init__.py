"""
engines  -  adapter ke dua mesin terjemahan. Kode kedua proyek dipakai UTUH, tidak diubah;
adapter hanya memanggil titik masuk aslinya langsung dari Python (tanpa subprocess).

Tiap engine menyediakan:
    NAME, TITLE
    check()                                    -> (info, masalah, peringatan)
    translate(name, staged_dir, out_dir, work_dir) -> int   (0 = selesai tanpa error)
    find_output(out_dir, stem)                 -> Path | None  (hasil satu halaman)
"""

from __future__ import annotations

import contextlib
import importlib
import importlib.util
import os
import sys
from pathlib import Path

ENGINE_NAMES = ("mangatranslator", "zyddnys")


def get_engine(name: str):
    if name not in ENGINE_NAMES:
        raise ValueError(f"Engine '{name}' tidak dikenal. Pilihan: {', '.join(ENGINE_NAMES)}")
    return importlib.import_module(f"engines.{name}")


def missing_modules(modules: list[str]) -> list[str]:
    """Modul Python yang belum terpasang (tanpa mengimpornya)."""
    return [m for m in modules if importlib.util.find_spec(m) is None]


@contextlib.contextmanager
def in_directory(root: Path):
    """Pindah ke folder proyek mesin selama berjalan: kode mereka memakai path relatif
    (./models, ./fonts, ./dict). Dikembalikan lagi setelahnya, juga saat error."""
    old_cwd, old_argv = os.getcwd(), list(sys.argv)
    os.chdir(root)
    try:
        yield
    finally:
        sys.argv = old_argv
        os.chdir(old_cwd)


def exit_code(exc: SystemExit) -> int:
    code = exc.code
    if code is None:
        return 0
    return code if isinstance(code, int) else 1
