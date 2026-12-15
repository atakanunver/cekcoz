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

    def geri_bildirim(self, job_id, tur="yanlis"):
        return self._istek("POST", f"/api/geri-bildirim/{job_id}", json={"tur": tur}).json()

    def yayin_bilgi(self, job_id):
        try:
            d = self._istek("GET", f"/api/yayin/{job_id}").json()
            return d if isinstance(d, dict) else None
        except (ApiHata, ValueError):
            return None

    def gecmis(self, tahta_id, limit=50):
        d = self._istek("GET", "/api/gecmis", params={"tahta_id": tahta_id, "limit": limit}).json()
        return d if isinstance(d, list) else []

    def soru_resmi(self, job_id, hedef):
        """Soru küçük resmini hedef yoluna indirir (varsa indirmez); yolu döner."""
        hedef = Path(hedef)
        if hedef.exists():
            return str(hedef)
        hedef.parent.mkdir(parents=True, exist_ok=True)
        r = self._istek("GET", f"/api/is/{job_id}/soru")
        gecici = hedef.with_suffix(".part")
        try:
            with open(gecici, "wb") as f:
                for parca in r.iter_content(1 << 16):
                    f.write(parca)
            gecici.replace(hedef)
        except OSError as e:
            gecici.unlink(missing_ok=True)
            raise ApiHata("Resim kaydedilemedi") from e
        return str(hedef)

    def video_indir(self, job_id, cache):
        hedef = Path(cache) / f"{job_id}.mp4"
        if hedef.exists():
            return str(hedef)
        hedef.parent.mkdir(parents=True, exist_ok=True)
        gecici = hedef.with_suffix(".part")
        t0 = time.time()
        try:
            r = self._istek("GET", f"/api/video/{job_id}", timeout=(5, 60), stream=True)
            with open(gecici, "wb") as f:
                for parca in r.iter_content(1 << 20):
                    f.write(parca)
        except ApiHata:
            log.warning("iş %s aşama=indirme hata süre=%.1f", job_id[:8], time.time() - t0)
            raise
        except (OSError, requests.RequestException) as e:
            gecici.unlink(missing_ok=True)
            log.warning("iş %s aşama=indirme hata süre=%.1f", job_id[:8], time.time() - t0)
            raise ApiHata("Video indirilemedi") from e
        gecici.replace(hedef)
        log.info("iş %s aşama=indirme süre=%.1f mb=%.2f", job_id[:8], time.time() - t0, hedef.stat().st_size / 1048576)
        return str(hedef)


def video_olanlar(liste):
    """Geçmişten yalnız videosu hazır olanlar (sunucu sırası korunur)."""
    return [i for i in liste if isinstance(i, dict) and i.get("video_var") is True]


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
    son_asama = None
    while not durdur.is_set():
        if now() - baslangic > ZAMAN_ASIMI:
            log.warning("iş %s aşama=sunucu hata=zaman_asimi süre=%.1f", job_id[:8], now() - baslangic)
            return "zaman_asimi", "Zaman aşımı"
        try:
            d = api.durum(job_id)
            asama = (d.get("status"), d.get("stage") or d.get("asama"))
            if asama != son_asama:
                son_asama = asama
                log.info("iş %s aşama=sunucu_%s süre=%.1f", job_id[:8], "/".join(str(a) for a in asama if a), now() - baslangic)
            if d.get("status") == "completed":
                log.info("iş %s aşama=sunucu süre=%.1f", job_id[:8], now() - baslangic)
                return "completed", api.video_indir(job_id, cache)
            hata = 0
            if d.get("status") in ("failed", "cancelled"):
                log.warning("iş %s aşama=sunucu hata=%s süre=%.1f", job_id[:8], d.get("status"), now() - baslangic)
                return "failed", (d.get("message") or "Çözüm hazırlanamadı")[:80]
            sleep(2)
        except ApiHata as e:
            if e.kalici:
                return "failed", e.mesaj
            hata += 1
            sleep(bekleme(hata))
    return "durduruldu", ""


def onbellek_temizle(cache, gun=7, now=time.time):
    for f in [*Path(cache).glob("*.mp4"), *Path(cache).glob("soru/*.jpg")]:
        try:
            if now() - f.stat().st_mtime > gun * 86400:
                f.unlink()
        except OSError:
            pass
