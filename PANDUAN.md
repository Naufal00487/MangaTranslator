# Manga Pipeline

Link Pixiv/MangaDex -> download gambar -> terjemahan otomatis -> **1 link = 1 PDF**.
Dipakai lewat terminal (`python pipeline.py`) atau lewat bot Telegram (`python bot.py`, lihat bagian *Lewat Telegram*).

Dua mesin terjemahan tersedia, keduanya memakai **kode aslinya utuh** dan dipanggil langsung dari Python
(bukan lewat command line): **MangaTranslator** (grinnch) dan **manga-image-translator** (zyddnys).
Pilih lewat `ENGINE` di `pengaturan.py`, atau `python pipeline.py --engine zyddnys`.

## Cara membuka paket ini

Paketnya dipecah jadi 3 zip (`Manga_Pipeline_bagian1.zip` sampai `bagian3.zip`) karena ada batas ukuran unggahan.
Ekstrak **ketiganya ke folder yang sama** dan pilih "gabungkan/timpa" kalau ditanya; hasilnya satu folder `Manga_Pipeline/`.
Bagian 2 dan 3 hanya berisi font milik zyddnys.

## Isi folder

| File / folder | Fungsi | Kamu ubah? |
|---|---|---|
| `links.py` | Daftar link cadangan, salin dari `links.example.py` (link juga bisa ditempel di terminal) | Opsional |
| `kunci_api.py` | **Data rahasia**: API key terjemahan, token Pixiv | Ya, sekali |
| `telegram_rahasia.py` | **Data rahasia bot**: token bot + ID Telegram (admin/teman) | Ya, sekali |
| `bot.py`, `telegram_api.py` | Bot Telegram | Tidak |
| `pengaturan.py` | Engine, bahasa, font, format, opsi tiap engine | Kadang |
| `pipeline.py`, `konfig.py`, `engines/` | Logika alur dan penyambung ke kedua engine | Tidak |
| `Translator/` | MangaTranslator utuh (grinnch) | Tidak |
| `manga-image-translator/` | manga-image-translator utuh (zyddnys) | Tidak |
| `gabung_pixiv_asli.py` | Skripmu yang lama, isi daftar URL-nya sendiri | - |
| `jalankan.bat`, `jalankan_zyddnys.bat`, `jalankan_bot.bat` | Pintasan Windows | Tidak |
| `hasil_pdf/<engine>/` | PDF jadi (dibuat otomatis) | - |
| `telegram_data.json` | Teman yang disetujui lewat bot + pemakaian harian (dibuat otomatis) | - |
| `glosarium/` | Catatan nama/istilah per link, khusus MangaTranslator | Boleh diedit |
| `CREDITS.md` | Sumber dan lisensi | - |

## Persiapan (sekali saja)

Pakai **Python 3.12 atau lebih baru** (zyddnys mewajibkannya; MangaTranslator cukup 3.11).

**Disarankan satu virtual environment per engine**, karena dependensi keduanya bisa bentrok
(mis. `opencv-python` milik zyddnys vs `opencv-contrib-python` milik MangaTranslator, dan versi yang dipatok ketat):

MangaTranslator:
```
python -m venv venv
venv\Scripts\activate                       (Windows)  |  source venv/bin/activate  (Linux/macOS)
pip install torch torchvision               (atau versi CUDA, lihat https://pytorch.org/get-started/locally/)
pip install -r requirements_mangatranslator.txt
```
zyddnys (butuh `git` dan compiler C/C++ karena `pydensecrf` dibangun dari GitHub):
```
python -m venv venv_zyddnys
venv_zyddnys\Scripts\activate
pip install torch torchvision
pip install -r requirements_zyddnys.txt
```
Cukup pasang engine yang kamu pakai.

Lalu:
1. **Font** (MangaTranslator): taruh satu folder berisi `.ttf`/`.otf` di `Translator/fonts/`, mis.
   `Translator/fonts/Komika Hand/KOMIKA-HAND.ttf`. zyddnys sudah membawa font sendiri di `manga-image-translator/fonts/`.
2. Isi **`kunci_api.py`**. Kuncinya memakai nama environment variable, jadi `GEMINI_API_KEY` dipakai kedua engine.
3. Salin `links.example.py` menjadi **`links.py`**, lalu isi (opsional: link juga bisa ditempel di terminal).
4. Cek isi **`pengaturan.py`**: `ENGINE`, `INPUT_LANGUAGE`/`OUTPUT_LANGUAGE` (hanya nilai bawaan, bisa diganti di terminal), dan bagian engine yang dipilih.
   Untuk zyddnys, isi juga `ZYDDNYS_ENV` dengan nama model Gemini terbaru
   (bawaan zyddnys tampak lama, jadi jangan dibiarkan).

## Menjalankan

Cukup jalankan, lalu jawab pertanyaan di terminal:
```
python pipeline.py
```
1. **Tempel link** Pixiv/MangaDex (satu per baris, baris kosong untuk selesai). Kalau langsung Enter, dipakai isi `links.py`.
2. **Pilih bahasa tujuan** (nomor atau ketik nama, Enter = bawaan dari `OUTPUT_LANGUAGE`).
3. MangaTranslator: **pilih bahasa asal** (Japanese/Korean/dst.; arah baca ikut otomatis: Japanese = kanan-ke-kiri, lainnya kiri-ke-kanan).
   zyddnys mendeteksi bahasa asal sendiri, jadi tidak ditanya.
4. Ringkasan tampil, tekan Enter untuk mulai. Hasil: satu PDF per link di `hasil_pdf/<engine>/<nama>_<bahasa>.pdf`.

Tanpa pertanyaan (untuk skrip/otomatis):
```
python pipeline.py LINK1 LINK2 --bahasa Indonesian --asal Korean --tanpa-tanya
python pipeline.py --tanpa-tanya       # semua link di links.py, pengaturan dari pengaturan.py
python pipeline.py --interaktif        # paksa bertanya walau input bukan terminal
python pipeline.py --cek               # periksa semuanya dulu (tidak memproses apa pun)
python pipeline.py --engine zyddnys
```
Link yang sama dengan bahasa tujuan berbeda menghasilkan PDF terpisah (`..._indonesian.pdf`, `..._english.pdf`),
jadi tidak saling menimpa atau dilewati.
Di Windows: klik dua kali `jalankan.bat` (MangaTranslator) atau `jalankan_zyddnys.bat`.
Peluncuran pertama agak lama karena model diunduh otomatis. Opsi lain: `--no-translate`
(download + PDF saja, hasil di `hasil_pdf/asli/`), `--force` (buat ulang PDF yang sudah ada).
PDF yang sudah ada dilewati, jadi aman dijalankan ulang kalau terhenti. Ctrl+C membatalkan dengan rapi.

## Lewat Telegram (bot.py)

Kirim link ke bot di Telegram, pilih bahasa lewat tombol, PDF dikirim balik (1 link = 1 PDF). Teman bisa ikut memakai bot-mu.

**Persiapan bot (sekali saja)**
1. Pasang tambahan: `pip install -r requirements_bot.txt` (di venv yang sama dengan engine yang kamu pakai).
2. Di Telegram, chat **@BotFather**, kirim `/newbot`, ikuti langkahnya, salin token yang diberikan.
3. Buka **`telegram_rahasia.py`**, tempel token di `BOT_TOKEN`.
4. Jalankan `python bot.py`, lalu kirim `/id` ke bot-mu. Bot membalas angka ID Telegram-mu. Tempel di `ADMIN_IDS = [123456789]`,
   hentikan bot (Ctrl+C) dan jalankan lagi.
5. `python bot.py --cek` memeriksa token, ID, dan engine tanpa menjalankan bot. Di Windows: `jalankan_bot.bat`.

**Memakai bot**
1. Kirim satu atau beberapa link Pixiv (`.../artworks/123456`) atau MangaDex (`.../title/...`, `.../chapter/...`).
2. Pilih bahasa tujuan dari tombol (atau "Ketik sendiri"). Untuk MangaTranslator, kamu juga memilih bahasa asli manganya.
3. Bot mengunduh, menerjemahkan, membuat PDF, lalu mengirimnya ke chat. PDF lebih dari 45 MB otomatis dipecah jadi beberapa bagian.

Perintah: `/status` (antrian), `/batal` (batalkan link-mu yang masih mengantre), `/id`, `/bantuan`.
Link yang sama dengan bahasa yang sama langsung dikirim dari hasil yang sudah ada, tanpa memakai API lagi.

**Teman ikut memakai bot**
- Teman cukup mencari bot-mu di Telegram dan mengirim `/start`. Kamu (admin) menerima pesan dengan tombol **Izinkan / Tolak**.
  Tanpa persetujuanmu, orang lain tidak bisa memakai bot sama sekali.
- Bisa juga langsung: `/izinkan <id>`, `/cabut <id>`, `/daftar` di chat bot, atau isi `TEMAN_IDS` di `telegram_rahasia.py`.
- Teman memakai **API key-mu**, jadi ada batas di bagian *BOT TELEGRAM* di `pengaturan.py`: maksimal link per pesan (3),
  link yang boleh mengantre sekaligus (3), link per hari (10), dan halaman per link (120). Admin tanpa batas.
- Hanya chat pribadi yang dilayani, dan hanya link `pixiv.net/artworks/...` dan `mangadex.org` yang diterima.
- Teman hanya melihat pesan error singkat; detail teknis (path, perintah) tidak dikirim ke mereka.

**Yang perlu diingat**
- Bot hanya jalan selama `python bot.py` aktif di komputermu, dan komputernya harus menyala dan online.
- Link diproses **satu per satu** (antrian bersama untuk semua pengguna). Satu link manga bisa makan beberapa menit sampai lebih,
  jadi kalau ramai, yang lain menunggu.
- Link yang sedang diproses tidak bisa dibatalkan dari Telegram; hentikan dengan Ctrl+C di komputermu.
- Token bot bersifat rahasia: siapa pun yang memegangnya bisa mengendalikan bot-mu. Kalau bocor, buat token baru lewat @BotFather (`/revoke`).

## Perbedaan kedua engine

- **MangaTranslator**: terjemahan lewat LLM/VLM pilihanmu (Google, OpenAI, Anthropic, DeepSeek, OpenRouter, atau model lokal).
  Ada glosarium nama/istilah per link dan bahasa, bahasa asal ditanya di terminal (atau `INPUT_LANGUAGE`).
- **zyddnys**: pipeline deteksi + OCR + penerjemah sendiri. Bahasa asal terdeteksi otomatis, penerjemahnya dipilih lewat
  `ZYDDNYS_TRANSLATOR` (Gemini, ChatGPT, DeepSeek, DeepL, atau model offline seperti sugoi). Isi config lengkapnya bisa
  diatur lewat `ZYDDNYS_CONFIG`, dan ada fitur dictionary pre/post.
- Hasilnya disimpan terpisah (`hasil_pdf/mangatranslator/` dan `hasil_pdf/zyddnys/`), jadi kamu bisa membandingkan keduanya
  untuk link yang sama.

## Logika downloadmu (gabung_pixiv.py)

Tetap dipakai: gallery-dl per link, gambar diurut natural, satu link satu hasil, link yang gagal dilewati. Dua hal baru:
link tidak lagi ditulis di dalam skrip, dan hasil akhirnya PDF. Kalau masih mau ZIP bernomor seperti dulu
(`0.jpg`, `1.jpg`, ...), set `SIMPAN_ZIP_ASLI = True` di `pengaturan.py`; hasilnya di `hasil_zip/`.

## Keamanan data rahasia

- Semua isian rahasia hanya ada di `kunci_api.py` (API key, token Pixiv) dan `telegram_rahasia.py` (token bot, ID Telegram);
  keduanya tercantum di `.gitignore`.
- Kunci dipasang ke environment proses dan dibaca langsung oleh engine: tidak lewat command line, tidak dicetak,
  dan tidak diteruskan ke gallery-dl.
- Token Pixiv (opsional) ditulis ke file config sementara selama download, lalu dihapus.
- - Token bot tidak dicetak di log dan tidak diteruskan ke gallery-dl.
- **Kosongkan isian di `kunci_api.py` dan `telegram_rahasia.py` sebelum membagikan folder ini ke siapa pun.**

## Hal yang perlu diketahui

- **Halaman gagal diterjemahkan** diganti versi aslinya supaya PDF tetap lengkap, dan dilaporkan di ringkasan.
  Kalau semua halaman gagal, PDF tidak dibuat dan file sementara disimpan di `work/`.
- **MangaDex**: link `title/...` menjadi satu PDF berisi semua chapter (bisa besar dan lama); `chapter/...` satu chapter.
- **Pixiv** biasanya butuh login di gallery-dl: atur di config gallery-dl atau isi `PIXIV_REFRESH_TOKEN`.
- **Manhwa Korea**: `INPUT_LANGUAGE = "Korean"` dan `READING_DIRECTION = "ltr"` (MangaTranslator); di zyddnys cukup `OUTPUT_LANGUAGE`.
- **PDF terlalu besar?** Pastikan `OUTPUT_FORMAT = "jpeg"` (bawaan).
- Terjemahan LLM memakai API berbayar/berkuota: cek biaya dan limit provider-mu sebelum memproses banyak link.
- Folder `Translator/` membawa `.git`-nya sendiri persis seperti zip yang kamu berikan; `manga-image-translator/` tidak
  (diambil dari clone dangkal, tanpa riwayat).
