import logging
import sys
from logging.handlers import RotatingFileHandler

from server.config import get_settings


def setup_logging(name: str) -> logging.Logger:
    """LOG_DIR/<name>.log (dönen dosya) + stdout. Tekrar çağrılırsa çift handler eklemez."""
    s = get_settings()
    root = logging.getLogger()
    root.setLevel(s.LOG_LEVEL.upper())
    if not getattr(root, "_cekcoz", False):
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
        fh = RotatingFileHandler(s.LOG_DIR / f"{name}.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8")
        sh = logging.StreamHandler(sys.stdout)
        for h in (fh, sh):
            h.setFormatter(fmt)
            root.addHandler(h)
        for gurultu in ("httpx", "httpcore"):  # her istek için INFO basar; yalnız aşama logları kalsın
            logging.getLogger(gurultu).setLevel(logging.WARNING)
        root._cekcoz = True  # type: ignore[attr-defined]
    return logging.getLogger(name)
