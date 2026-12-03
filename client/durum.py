"""Qt'den bağımsız durum makinesi, ayar ve son_is.json yardımcıları."""
import json
import os
import socket
import time
from pathlib import Path

KIRMIZI, SARI, YESIL, TURUNCU, OYNIYOR = "kirmizi", "sari", "yesil", "turuncu", "oynuyor"

AYAR_DIR = Path(os.path.expanduser("~/.config/cekcoz"))
VARSAYILAN = {"sunucu": "http://192.168.23.20:8140", "token": "", "tahta_id": ""}


def ayar_yukle(yol=None):
    yol = Path(yol or AYAR_DIR / "ayar.json")
    ayar = dict(VARSAYILAN, tahta_id=socket.gethostname())
    try:
        ayar.update(json.loads(yol.read_text()))
    except (OSError, ValueError):
        yol.parent.mkdir(parents=True, exist_ok=True)
        yol.write_text(json.dumps(ayar, indent=2))
    return ayar


def ayar_kaydet(ayar, yol=None):
    yol = Path(yol or AYAR_DIR / "ayar.json")
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(ayar, indent=2))


def son_is_yaz(job_id, istek_id, baslangic, yol=None):
    yol = Path(yol or AYAR_DIR / "son_is.json")
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps({"job_id": job_id, "istek_id": istek_id, "baslangic": baslangic}))


def son_is_oku(yol=None):
    try:
        d = json.loads(Path(yol or AYAR_DIR / "son_is.json").read_text())
        return d if d.get("job_id") else None
    except (OSError, ValueError, AttributeError):
        return None


def son_is_sil(yol=None):
    Path(yol or AYAR_DIR / "son_is.json").unlink(missing_ok=True)


class Durum:
    def __init__(self):
        self.durum = KIRMIZI
        self.job_id = None
        self.istek_id = None
        self.baslangic = 0.0
        self.ipucu = ""

    def tikla(self):
        """Dokunma: 'yakala' | 'oynat' | None (TURUNCU -> KIRMIZI dahil)."""
        if self.durum == KIRMIZI:
            return "yakala"
        if self.durum == YESIL:
            self.durum = OYNIYOR
            return "oynat"
        if self.durum == TURUNCU:
            self.durum, self.ipucu = KIRMIZI, ""
        return None

    def gonderildi(self, job_id, istek_id, baslangic=None):
        self.job_id, self.istek_id = job_id, istek_id
        self.baslangic = baslangic if baslangic is not None else time.time()
        self.durum = SARI

    def devam(self, son):
        self.gonderildi(son["job_id"], son.get("istek_id"), son.get("baslangic") or time.time())

    def hata(self, mesaj):
        self.durum, self.ipucu = TURUNCU, mesaj

    def izleme_sonucu(self, sonuc):
        """api_client.izle() çıktısı: ('completed'|'failed'|'zaman_asimi', ayrıntı)."""
        tur, ayrinti = sonuc
        if tur == "completed":
            self.durum = YESIL
        elif tur in ("failed", "zaman_asimi"):
            self.hata(ayrinti)

    def oynatma_bitti(self, tamam):
        if tamam:
            self.durum, self.job_id, self.istek_id = KIRMIZI, None, None
        else:
            self.hata("Video açılamadı")
