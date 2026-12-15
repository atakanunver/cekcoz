"""Kalem yolu: soru görselinin üzerinde sanal kalemle işaretleyerek çözüm videosu.

Analiz başlarken `baslat` kalem planını (ayrı vision çağrısı) ve OCR satır kutularını arka planda ister;
böylece süre çözüm çağrısına eklenmez, en uzun süren kadar olur. Render aşaması `bekle` ile sonuçları alır.
Worker her iş için ayrı süreç açtığından modül düzeyinde tek bir iş kaydı yeterlidir (zaman.RAPOR gibi).
İş parçacıkları daemon: ders kalem yoluna uygun değilse beklenmez, süreç çıkarken asılı kalmaz.
"""
import logging
import threading
from pathlib import Path
from typing import get_args

from server.schemas import Subject

log = logging.getLogger(__name__)
KALEM_DERSLERI = set(get_args(Subject))  # 2026-12-09: her branş kendi kalem dinamiğiyle (plan.PROMPT)

_is: dict = {}


class _Gorev:
    def __init__(self, ad: str, fn, *args):
        self.ad, self.sonuc, self.hata = ad, None, None
        self.bitti = threading.Event()
        threading.Thread(target=self._calis, args=(fn, *args), daemon=True, name=f"kalem-{ad}").start()

    def _calis(self, fn, *args):
        try:
            self.sonuc = fn(*args)
        except Exception as e:  # noqa: BLE001 — kalem yolu isteğe bağlı; hata bekleyene bildirilir
            self.hata = e
        finally:
            self.bitti.set()


def baslat(image_path: Path, modeller: list[str] | None = None) -> None:
    from server.kalem import plan, satirlar
    _is.clear()
    _is["gorsel"] = Path(image_path)
    _is["modeller"] = modeller
    _is["plan"] = _Gorev("plan", plan.plan_al, Path(image_path), modeller)
    _is["satirlar"] = _Gorev("satirlar", satirlar.oku, Path(image_path))


def gorsel() -> Path | None:
    return _is.get("gorsel")


def modeller() -> list[str] | None:
    return _is.get("modeller")


def bekle(ad: str, zaman_asimi: float):
    """Görevin sonucu; başlatılmadıysa, zaman aşımında ya da hatada None."""
    g = _is.get(ad)
    if g is None:
        return None
    if not g.bitti.wait(max(zaman_asimi, 0)):
        log.warning("kalem %s %.0f sn'de bitmedi", ad, zaman_asimi)
        return None
    if g.hata is not None:
        log.warning("kalem %s hata: %s", ad, g.hata)
        return None
    return g.sonuc
