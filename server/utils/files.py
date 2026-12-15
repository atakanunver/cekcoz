import io
import logging
import shutil
import time
from pathlib import Path

from PIL import Image

from server import database as db
from server.config import get_settings

log = logging.getLogger(__name__)
DHASH_ESIK = 12  # 64-bit fark özeti Hamming eşiği: aynı soru hafif kırpma 0-10, farklı soru 22-26 (ölçüldü 2026-12-11)


def dhash(src: Path) -> str:
    """Beyaz kenarlığı kırpılmış 64-bit fark özeti (16 hex karakter): aynı sorunun farklı kırpmalarını tanır."""
    with Image.open(src) as im:
        g = im.convert("L")
    box = g.point(lambda p: 255 if p < 235 else 0).getbbox()
    if box:
        g = g.crop(box)
    px = g.resize((9, 8), Image.LANCZOS).tobytes()
    bits = 0
    for y in range(8):
        r = y * 9
        for x in range(8):
            bits = (bits << 1) | (1 if px[r + x] > px[r + x + 1] else 0)
    return f"{bits:016x}"


def dhash_mesafe(a: str, b: str) -> int:
    return (int(a, 16) ^ int(b, 16)).bit_count()


def jpeg_bytes(src: Path, max_side: int) -> bytes:
    """Görseli en uzun kenarı ≤ max_side olacak şekilde JPEG'e çevirir (şeffaflık beyaza yayılır)."""
    with Image.open(src) as im:
        im.load()
        im = im.convert("RGBA")
    zemin = Image.new("RGB", im.size, "white")
    zemin.paste(im, mask=im.getchannel("A"))
    zemin.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    zemin.save(buf, "JPEG", quality=88)
    return buf.getvalue()


def cleanup_old() -> int:
    """Saklama: geri bildirim almış işler (👍 begen ve 👎 begenme) hiç silinmez — 👎 videolar neyin yanlış
    yapıldığını incelemek için kalır (kullanıcı kararı 2026-12-09); işaretsizler RETENTION_DAYS'ten eski olunca silinir.
    Yüklenen ekran görüntüleri (`TEMP_DIR/uploads`) HİÇ silinmez (kullanıcı kararı 2026-12-09, test/inceleme için)."""
    s = get_settings()
    cutoff = time.time() - s.RETENTION_DAYS * 86400
    gb = db.feedback_map()
    removed = 0
    for base in (s.OUTPUT_DIR, s.TEMP_DIR):
        for p in Path(base).iterdir():
            if p == s.TEMP_DIR / "uploads":
                continue
            try:
                if p.is_file() and p.name.split(".")[0] in gb:
                    continue
                if p.stat().st_mtime >= cutoff:
                    continue
                shutil.rmtree(p) if p.is_dir() else p.unlink()
                removed += 1
            except OSError as e:
                log.warning("temizlik hatası %s: %s", p, e)
    return removed
