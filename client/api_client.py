"""Sunucu API istemcisi (Qt yok, yalnız requests)."""
import logging
import time
from pathlib import Path

import requests

log = logging.getLogger("cekcoz")
ZAMAN_ASIMI = 20 * 60
KALICI = (400, 401, 404, 413)


class ApiHata(Exception):
    def __init__(self, mesaj, kalici=False):
        super().__init__(mesaj)
        self.mesaj, self.kalici = mesaj, kalici


def bekleme(hata_sayisi):
    """Ardışık ağ hatası sayısına göre bekleme: 2 -> 4 -> 8 -> 15 sn."""
    return (2, 4, 8, 15)[min(max(hata_sayisi, 1) - 1, 3)]


class Api:
    def __init__(self, sunucu, token=""):
        self.url = sunucu.rstrip("/")
        self.basliklar = {"X-Token": token} if token else {}

    def _istek(self, yontem, yol, timeout=(5, 20), **kw):
        try:
            r = requests.request(yontem, self.url + yol, headers=self.basliklar, timeout=timeout, **kw)
        except requests.RequestException as e:
            log.warning("ağ hatası %s %s: %s", yontem, yol, e)
            raise ApiHata("Sunucuya ulaşılamadı") from e
        if r.status_code >= 400:
            mesaj = f"Sunucu hatası ({r.status_code})"
            if r.status_code in KALICI:
                try:
                    d = r.json().get("detail")
                    mesaj = d if isinstance(d, str) else mesaj
                except Exception:
                    pass
            raise ApiHata(mesaj, r.status_code in KALICI)
        return r

    def gonder(self, jpeg, tahta_id, istek_id):
        r = self._istek("POST", "/api/coz", timeout=(5, 60),
                        files={"image": ("ekran.jpg", jpeg, "image/jpeg")},
                        data={"tahta_id": tahta_id, "istek_id": istek_id})
        return r.json()

    def durum(self, job_id):
        return self._istek("GET", f"/api/durum/{job_id}").json()

    def video_indir(self, job_id, cache):
        hedef = Path(cache) / f"{job_id}.mp4"
        if hedef.exists():
            return str(hedef)
        hedef.parent.mkdir(parents=True, exist_ok=True)
        gecici = hedef.with_suffix(".part")
        r = self._istek("GET", f"/api/video/{job_id}", timeout=(5, 60), stream=True)
        try:
            with open(gecici, "wb") as f:
                for parca in r.iter_content(1 << 20):
                    f.write(parca)
        except (OSError, requests.RequestException) as e:
            gecici.unlink(missing_ok=True)
            raise ApiHata("Video indirilemedi") from e
        gecici.replace(hedef)
        return str(hedef)


def gonder_yeniden(api, jpeg, tahta_id, istek_id, deneme=3, sleep=time.sleep):
    """Aynı istek_id ile en fazla `deneme` kez dener; sonuncu hatayı fırlatır."""
    for i in range(deneme):
        try:
            return api.gonder(jpeg, tahta_id, istek_id)
        except ApiHata as e:
            if e.kalici or i == deneme - 1:
                raise
            sleep(2)


def izle(api, job_id, baslangic, cache, durdur, sleep=None, now=time.time):
    """İş bitene kadar sorgular. Dönüş: (completed, yol) | (failed, mesaj) | (zaman_asimi, mesaj) | (durduruldu, '')."""
    sleep = sleep or durdur.wait
    hata = 0
    while not durdur.is_set():
        if now() - baslangic > ZAMAN_ASIMI:
            return "zaman_asimi", "Zaman aşımı"
        try:
            d = api.durum(job_id)
            if d.get("status") == "completed":
                return "completed", api.video_indir(job_id, cache)
            hata = 0
            if d.get("status") in ("failed", "cancelled"):
                return "failed", (d.get("message") or "Çözüm hazırlanamadı")[:80]
            sleep(2)
        except ApiHata as e:
            if e.kalici:
                return "failed", e.mesaj
            hata += 1
            sleep(bekleme(hata))
    return "durduruldu", ""


def onbellek_temizle(cache, gun=7, now=time.time):
    for f in Path(cache).glob("*.mp4"):
        try:
            if now() - f.stat().st_mtime > gun * 86400:
                f.unlink()
        except OSError:
            pass
