# ============================================================
#  links.py  -  TARO LINK DI SINI
#  (salin links.example.py menjadi links.py, lalu isi)
# ============================================================
# Satu link = satu PDF.
#
# - Link Pixiv   : https://www.pixiv.net/en/artworks/<id>
# - Link MangaDex: https://mangadex.org/title/<uuid>/...   (semua chapter jadi 1 PDF)
#                  https://mangadex.org/chapter/<uuid>     (1 chapter jadi 1 PDF)
#
# Baris yang diawali # diabaikan.
# Mau nama PDF sendiri? Pakai tuple:  ("https://...", "judul-bebas")
# Tanpa nama, PDF dinamai dari id link (mis. pixiv_123456789.pdf).

LINKS = [
    # "https://www.pixiv.net/en/artworks/123456789",
    # "https://mangadex.org/title/xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx/judul",
    # ("https://www.pixiv.net/en/artworks/123456789", "judul-bebas"),
]
