
import subprocess
import zipfile
import tempfile
import re
from pathlib import Path

URLS = [
    # "https://www.pixiv.net/en/artworks/123456789",
]

OUTPUT = Path("pixiv_zip")
OUTPUT.mkdir(exist_ok=True)

EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".gif"
}

def natural_key(path):
    return [
        int(x) if x.isdigit() else x.lower()
        for x in re.split(r"(\d+)", path.name)
    ]

for index, url in enumerate(URLS, 1):

    print(f"\n===== ARTWORK {index}/{len(URLS)} =====")

    try:
        with tempfile.TemporaryDirectory() as temp:
            download_dir = Path(temp)

            # Download gambar tanpa ZIP bawaan
            subprocess.run(
                [
                    "gallery-dl",
                    "-d", str(download_dir),
                    url
                ],
                check=True
            )

            # Cari semua gambar hasil download
            images = sorted(
                [
                    p for p in download_dir.rglob("*")
                    if p.is_file()
                    and p.suffix.lower() in EXTENSIONS
                ],
                key=natural_key
            )

            if not images:
                print("Tidak ada gambar ditemukan!")
                continue

            # Buat ZIP dengan nama gambar numerik
            zip_path = OUTPUT / f"{index:02d}.zip"

            with zipfile.ZipFile(
                zip_path, "w", zipfile.ZIP_STORED
            ) as archive:

                for page, image in enumerate(images):
                    extension = image.suffix.lower()

                    archive.write(
                        image,
                        f"{page}{extension}"
                    )

            print(f"Berhasil: {len(images)} gambar")
            print(f"ZIP: {zip_path}")

    except subprocess.CalledProcessError:
        print(f"ARTWORK {index} GAGAL. Lanjut ke berikutnya.")

print("\nSEMUA PROSES SELESAI!")
print(f"Hasil tersimpan di: {OUTPUT.resolve()}")
