import io
import logging
import shutil
import time
from datetime import datetime
from pathlib import Path

from PIL import Image

from server import database as db
from server.config import get_settings

log = logging.getLogger(__name__)
BEGENME_SAKLAMA_SAAT = 24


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
    """Saklama: 👍 (begen) hiç silinmez; 👎 (begenme) geri bildirimden 24 saat sonra silinir;
    işaretsizler RETENTION_DAYS'ten eski olunca silinir."""
    s = get_settings()
    simdi = time.time()
    cutoff = simdi - s.RETENTION_DAYS * 86400
    gb = db.feedback_map()
    removed = 0
    for base in (s.OUTPUT_DIR, s.TEMP_DIR / "uploads", s.TEMP_DIR):
        for p in Path(base).iterdir():
            if p == s.TEMP_DIR / "uploads":
                continue
            try:
                tur_zaman = gb.get(p.name.split(".")[0]) if p.is_file() else None
                if tur_zaman and tur_zaman[0] == "begen":
                    continue
                if tur_zaman:  # begenme: yaş dosya zamanına değil geri bildirim anına bağlı
                    gec = simdi - datetime.fromisoformat(tur_zaman[1]).timestamp()
                    if gec < BEGENME_SAKLAMA_SAAT * 3600:
                        continue
                elif p.stat().st_mtime >= cutoff:
                    continue
                shutil.rmtree(p) if p.is_dir() else p.unlink()
                removed += 1
            except (OSError, ValueError) as e:
                log.warning("temizlik hatası %s: %s", p, e)
    return removed
