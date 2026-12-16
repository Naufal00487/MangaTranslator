# Kredit dan lisensi

Folder ini menyatukan dua proyek terjemahan manga dan alur downloadmu. Kode kedua proyek
disertakan **utuh dan tidak diubah**; yang ditambahkan hanya file perekat di folder utama.

| Bagian | Sumber | Lisensi |
|---|---|---|
| `Translator/` | [MangaTranslator](https://github.com/meangrinch/MangaTranslator) oleh grinnch (v1.28.4), persis isi zip yang kamu berikan | Apache-2.0 (`Translator/LICENSE`) |
| `manga-image-translator/` | [manga-image-translator](https://github.com/zyddnys/manga-image-translator) oleh zyddnys, diambil dari GitHub (commit `89d7a8e`, 2026-11-18), tanpa folder `.git` | GPL-3.0 (`manga-image-translator/LICENSE`) |
| `gabung_pixiv_asli.py` | Skripmu sendiri, daftar URL dikosongkan | - |
| `pipeline.py`, `bot.py`, `telegram_api.py`, `konfig.py`, `engines/`, `pengaturan.py`, `kunci_api.py`, `telegram_rahasia.py`, `links.py` | Perekat alurmu ke kedua proyek | - |

README tiap proyek memuat kredit lengkap untuk model dan pustaka pihak ketiga yang mereka pakai
(YOLO, SAM, Manga OCR, FLUX, dan lainnya). Semuanya tetap utuh di foldernya masing-masing.

## Catatan lisensi

manga-image-translator berlisensi **GPL-3.0**. Karena `pipeline.py` memuat kodenya langsung ke proses
yang sama, paket gabungan ini sebaiknya diperlakukan sebagai karya turunan GPL-3.0 kalau kamu
membagikannya ke orang lain: sertakan kedua folder beserta file LICENSE-nya dan sediakan source code-nya.
Untuk pemakaian pribadi tidak ada kewajiban tambahan. Kode MangaTranslator (Apache-2.0) boleh dimasukkan
ke karya GPL-3.0. Ini catatan umum, bukan nasihat hukum.
