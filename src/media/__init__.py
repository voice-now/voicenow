"""Unduhan media masuk Meta (voice note WhatsApp) dengan guard SSRF + batas ukuran.

Media WhatsApp tidak pernah datang sebagai bytes di webhook: payload hanya
memuat ``media.id``. Modul :mod:`src.media.fetch` menukarkannya ke Graph API
lalu mengunduh bytes yang sudah bertanda tangan.

Aturan privasi/keamanan yang dipegang modul ini:

* token akses **hanya** dikirim ke host Graph (unduhan CDN tidak diberi token);
* URL unduhan wajib HTTPS dan host publik (tolak loopback/privat/link-local);
* redirect dimatikan — server tidak bisa mengalihkan ke alamat lain;
* ukuran dibatasi ``max_bytes`` (Content-Length maupun hitungan stream);
* tidak ada token/URL bertanda tangan yang masuk log.
"""

from src.media.fetch import (
    FetchedMedia,
    MediaFetchError,
    fetch_meta_media,
    validate_download_url,
)

__all__ = [
    "FetchedMedia",
    "MediaFetchError",
    "fetch_meta_media",
    "validate_download_url",
]
