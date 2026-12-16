# ============================================================
#  pengaturan.py  -  PENGATURAN BIASA (tidak ada data rahasia)
# ============================================================
# Data rahasia (API key, token) ada di kunci_api.py.
# Yang paling sering diubah: ENGINE, INPUT_LANGUAGE, OUTPUT_LANGUAGE, dan bagian provider
# engine yang kamu pakai.

from pathlib import Path

HERE = Path(__file__).resolve().parent

# ============================================================ UMUM

# Mesin terjemahan:
#   "mangatranslator" = MangaTranslator (grinnch), folder Translator/
#   "zyddnys"         = manga-image-translator (zyddnys), folder manga-image-translator/
# Bisa ditimpa dari command line: python pipeline.py --engine zyddnys
ENGINE = "mangatranslator"

# Lokasi proyek kedua mesin (default: folder di sebelah skrip ini)
MANGATRANSLATOR_DIR = HERE / "Translator"
ZYDDNYS_DIR = HERE / "manga-image-translator"

OUTPUT_DIR = HERE / "hasil_pdf"      # PDF jadi, dipisah per engine: hasil_pdf/<engine>/
WORK_DIR = HERE / "work"             # file sementara per link
GLOSSARY_DIR = HERE / "glosarium"    # catatan nama/istilah per link (MangaTranslator)
CLEANUP = False                       # hapus file sementara setelah PDF berhasil dibuat

# Logika lamamu (gabung_pixiv.py): simpan juga gambar asli per link sebagai ZIP bernomor
# 0.jpg, 1.jpg, ... Dibuat dari gambar hasil download, sebelum diterjemahkan.
SIMPAN_ZIP_ASLI = False
ZIP_DIR = HERE / "hasil_zip"

# Bahasa. Nama bahasa dalam bahasa Inggris, mis. "Indonesian", "English", "Japanese", "Korean".
INPUT_LANGUAGE = "Japanese"          # bawaan; ditanya ulang di terminal. Hanya MangaTranslator (zyddnys deteksi otomatis)
OUTPUT_LANGUAGE = "Indonesian"       # bawaan; ditanya ulang di terminal (atau --bahasa)
READING_DIRECTION = "rtl"            # hanya MangaTranslator: "rtl" manga Jepang, "ltr" manhwa/komik barat

# Gambar dan PDF
OUTPUT_FORMAT = "jpeg"               # "jpeg" (PDF lebih kecil), "png" (lossless, PDF besar), "auto"
JPEG_QUALITY = 95                    # 1-100, hanya untuk OUTPUT_FORMAT = "jpeg"
PDF_DPI = 150                        # hanya memengaruhi ukuran halaman PDF, bukan kualitas gambar

FORCE_CPU = False                    # True = paksa CPU (kalau tidak punya GPU dan muncul error CUDA)

# ============================================== MANGATRANSLATOR (grinnch)

# Pilihan: Google, OpenAI, Anthropic, SpaceXAI, Meta Model, DeepSeek, Z.ai, Moonshot AI,
#          Xiaomi MiMo, QwenCloud, OpenCode, OpenRouter, OpenAI-Compatible
MT_PROVIDER = "OpenAI-Compatible"
MT_MODEL_NAME = "auto:smart"               # None = model default MangaTranslator untuk provider tsb
MT_PARALLEL_REQUESTS = 1             # 1-20. Lebih besar = lebih cepat, tapi rawan kena rate limit API

# Folder font pack (berisi .ttf/.otf langsung di dalamnya), relatif terhadap folder Translator,
# mis. "fonts/Komika Hand". None = otomatis pakai folder pertama di Translator/fonts yang berisi font.
MT_FONT_PACK = None

# Teks di luar speech bubble (butuh GPU kuat + HF_TOKEN di kunci_api.py, lihat README Translator)
MT_OSB_ENABLE = False
MT_OSB_FONT_PACK = None              # None = pakai font yang sama dengan MT_FONT_PACK

# Argumen tambahan untuk main.py MangaTranslator, mis. ["--translation-mode", "two-step"].
# Untuk MT_PROVIDER = "OpenAI-Compatible" (model lokal):
#   MT_EXTRA_ARGS = ["--openai-compatible-url", "http://localhost:8080/v1"]
MT_EXTRA_ARGS = ["--openai-compatible-url", "http://127.0.0.1:3001/v1"]

# ======================================== MANGA-IMAGE-TRANSLATOR (zyddnys)

# Pilihan: gemini, gemini_2stage, chatgpt, chatgpt_2stage, deepseek, groq, deepl, atlascloud,
# api_route, custom_openai, sakura, dan yang offline (sugoi, nllb, m2m100, qwen2, ...).
# Daftar lengkap ada di Translator enum manga-image-translator/manga_translator/config.py.
ZYDDNYS_TRANSLATOR = "gemini"

# Variabel environment untuk zyddnys (bukan rahasia): nama model, base URL, dsb. Diatur sebelum
# zyddnys dimuat. Model bawaan Gemini zyddnys tampak lama, jadi sebaiknya isi model terbarumu, mis.:
#   ZYDDNYS_ENV = {"GEMINI_MODEL": "nama-model-gemini-terbaru"}
#   ZYDDNYS_ENV = {"CUSTOM_OPENAI_API_BASE": "http://localhost:11434/v1", "CUSTOM_OPENAI_MODEL": "qwen2.5:7b"}
ZYDDNYS_ENV = {}

# Isi config zyddnys (skema lengkap: python -m manga_translator config-help). Digabung di atas
# pengaturan translator + bahasa dari file ini. Contoh:
#   ZYDDNYS_CONFIG = {"detector": {"detector": "ctd"}, "render": {"font_size_offset": 2}}
ZYDDNYS_CONFIG = {}

ZYDDNYS_GPU = "auto"                 # "auto", True, atau False (FORCE_CPU = True menimpa ini)
ZYDDNYS_PERCOBAAN = 1                # ulangi halaman yang error sebanyak ini sebelum dilewati
ZYDDNYS_FONT = None                  # path file font .ttf, None = font bawaan zyddnys
ZYDDNYS_PRE_DICT = None              # file dictionary sebelum terjemahan (fitur zyddnys)
ZYDDNYS_POST_DICT = None             # file dictionary sesudah terjemahan (fitur zyddnys)
ZYDDNYS_EXTRA_ARGS = []              # argumen tambahan, mis. ["--kernel-size", "5"]

# ============================================================ BOT TELEGRAM (bot.py)

# Token bot dan ID Telegram ada di telegram_rahasia.py (file terpisah, rahasia).
# Batas di bawah ini melindungi kuota API-mu kalau temanmu ikut memakai bot.
# Admin (ID di ADMIN_IDS) tidak kena batas apa pun.
TG_BAHASA_ASAL_DITANYA = True        # MangaTranslator: tanya bahasa asli (Jepang/Korea/...); False = pakai INPUT_LANGUAGE
TG_MAKS_LINK_PER_PESAN = 3           # teman: maksimal link yang diterima dalam satu pesan
TG_MAKS_ANTRIAN_PER_USER = 3         # teman: maksimal link yang boleh menunggu/diproses sekaligus
TG_LIMIT_LINK_PER_HARI = 10          # teman: maksimal link per hari (0 = tanpa batas)
TG_MAKS_HALAMAN = 120                # teman: link dengan halaman lebih banyak ditolak (0 = tanpa batas)
TG_UKURAN_MAKS_MB = 45               # batas unggah bot Telegram 50 MB; PDF lebih besar dipecah jadi beberapa bagian
