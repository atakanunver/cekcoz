import logging
import shutil
import time
from pathlib import Path

from server import database as db
from server.config import get_settings

log = logging.getLogger(__name__)


def cleanup_old() -> int:
    """RETENTION_DAYS'ten eski video/upload/temp öğelerini siler."""
    s = get_settings()
    cutoff = time.time() - s.RETENTION_DAYS * 86400
    korunan = db.feedback_job_ids()  # geri bildirim almış işlerin görseli/json/mp4'ü incelenmek üzere kalır
    removed = 0
    for base in (s.OUTPUT_DIR, s.TEMP_DIR / "uploads", s.TEMP_DIR):
        for p in Path(base).iterdir():
            if p == s.TEMP_DIR / "uploads":
                continue
            try:
                if p.is_file() and p.name.split(".")[0] in korunan:
                    continue
                if p.stat().st_mtime >= cutoff:
                    continue
                shutil.rmtree(p) if p.is_dir() else p.unlink()
                removed += 1
            except OSError as e:
                log.warning("temizlik hatası %s: %s", p, e)
    return removed
