"""Aşama süreleri: worker her iş için ayrı süreç açtığından modül düzeyinde tek bir RAPOR yeterlidir."""
import time
from contextlib import contextmanager

RAPOR: dict = {}  # aşama adı -> sn (olc ile birikir); ek bilgiler (model, render_yolu, ...) doğrudan yazılır


def sifirla() -> None:
    RAPOR.clear()


def say(ad: str, n: int = 1) -> None:
    RAPOR[ad] = RAPOR.get(ad, 0) + n


@contextmanager
def olc(ad: str):
    """Süreyi RAPOR[ad]'a ekler; ilk hata veren aşamayı RAPOR['_hata'] = (ad, sn) olarak işaretler."""
    t = time.monotonic()
    try:
        yield
    except BaseException:
        RAPOR.setdefault("_hata", (ad, time.monotonic() - t))
        raise
    finally:
        RAPOR[ad] = RAPOR.get(ad, 0) + time.monotonic() - t
