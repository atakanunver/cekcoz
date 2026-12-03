"""Geçmiş penceresi: hazır videolar, büyük satırlar, dokunmatik kaydırma, beğen / beğenme."""
import logging
import os
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScroller, QScrollArea, QVBoxLayout, QWidget

import api_client as ac
from simgeler import SimgeDugme
from video_player import Oynatici

log = logging.getLogger("cekcoz")
SORU_DIR = Path(os.path.expanduser("~/.cache/cekcoz/soru"))
SATIR_Y, KUCUK = 130, (200, 110)
STIL = "background:#121212;color:#ECEFF1"


def kisalt(metin, n=110):
    metin = " ".join((metin or "").split())
    return metin if len(metin) <= n else metin[: n - 1].rstrip() + "…"


def zaman_yaz(v):
    """ISO metin ya da epoch -> 'gg.aa ss:dd' (yerel saat); çözülemezse boş."""
    try:
        if isinstance(v, (int, float)):
            t = datetime.fromtimestamp(v)
        else:
            t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            if t.tzinfo:
                t = t.astimezone()
        return t.strftime("%d.%m %H:%M")
    except (ValueError, TypeError, OSError):
        return ""


class Satir(QFrame):
    tiklandi = pyqtSignal(str)
    tepki = pyqtSignal(str, str)  # job_id, tur

    def __init__(self, oge):
        super().__init__()
        self.job_id = oge["job_id"]
        self.setFixedHeight(SATIR_Y)
        self.setStyleSheet("Satir{background:#1E252B;border-radius:14px} QLabel{background:transparent}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 10, 14, 10)
        lay.setSpacing(16)
        self.kucuk = QLabel("…")
        self.kucuk.setFixedSize(*KUCUK)
        self.kucuk.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.kucuk.setStyleSheet("background:#000;color:#78909C;font-size:20px;border-radius:8px")
        lay.addWidget(self.kucuk)
        orta = QVBoxLayout()
        orta.setSpacing(4)
        ders = " · ".join(x for x in (oge.get("subject"), oge.get("topic")) if x) or "Soru"
        ust = QLabel(f"<b>{kisalt(ders, 40)}</b>  <span style='color:#90A4AE'>{zaman_yaz(oge.get('created_at'))}</span>")
        ust.setStyleSheet("font-size:24px")
        cevap = QLabel(kisalt(oge.get("final_answer")) or "Cevap yok")
        cevap.setWordWrap(True)
        cevap.setStyleSheet("font-size:22px;color:#B0BEC5")
        cevap.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        orta.addWidget(ust)
        orta.addWidget(cevap, 1)
        lay.addLayout(orta, 1)
        self.begen = SimgeDugme("begen", renk="#37474F", vurgu="#2E7D32")
        self.begenme = SimgeDugme("begenme", renk="#37474F", vurgu="#C62828")
        for d, tur in ((self.begen, "begen"), (self.begenme, "begenme")):
            d.setFixedSize(100, 100)
            d.clicked.connect(lambda _=False, t=tur: self.tepki.emit(self.job_id, t))
            lay.addWidget(d)
        self.tepki_yap(oge.get("geri_bildirim"))

    def tepki_yap(self, tur):
        self.begen.secili_yap(tur == "begen")
        self.begenme.secili_yap(tur == "begenme")

    def resim_koy(self, yol):
        pm = QPixmap(yol)
        if pm.isNull():
            return self.kucuk.setText("Resim yok")
        self.kucuk.setPixmap(pm.scaled(*KUCUK, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def mouseReleaseEvent(self, e):
        self.tiklandi.emit(self.job_id)
        super().mouseReleaseEvent(e)


class GecmisPencere(QWidget):
    kapandi = pyqtSignal()

    def __init__(self, api, tahta_id, cache, calistir):
        """calistir(fn, geri): arka plan iş başlatıcı (Dugme.calistir)."""
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.api, self.tahta_id, self.cache, self.calistir = api, tahta_id, Path(cache), calistir
        self.satirlar, self.nesil, self.oynuyor = {}, 0, False
        self.setStyleSheet(STIL)
        kok = QVBoxLayout(self)
        kok.setContentsMargins(24, 20, 24, 20)
        kok.setSpacing(14)
        ust = QHBoxLayout()
        baslik = QLabel("Geçmiş videolar")
        baslik.setStyleSheet("font-size:38px;font-weight:bold")
        ust.addWidget(baslik, 1)
        self.yenile_d = SimgeDugme("yenile", "Yenile", renk="#1565C0", yazi_boyut=30)
        self.kapat_d = SimgeDugme("carpi", "Kapat", renk="#B71C1C", yazi_boyut=30)
        for d in (self.yenile_d, self.kapat_d):
            d.setFixedSize(250, 100)
            ust.addWidget(d)
        self.yenile_d.clicked.connect(self.yenile)
        self.kapat_d.clicked.connect(self.kapat)
        kok.addLayout(ust)
        self.mesaj = QLabel("")
        self.mesaj.setStyleSheet("font-size:26px;color:#FFC107")
        self.mesaj.setWordWrap(True)
        kok.addWidget(self.mesaj)
        self.kaydirma = QScrollArea()
        self.kaydirma.setWidgetResizable(True)
        self.kaydirma.setFrameShape(QFrame.Shape.NoFrame)
        self.kaydirma.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.kaydirma.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.icerik = QWidget()
        self.liste = QVBoxLayout(self.icerik)
        self.liste.setContentsMargins(0, 0, 0, 0)
        self.liste.setSpacing(12)
        self.liste.addStretch(1)
        self.kaydirma.setWidget(self.icerik)
        QScroller.grabGesture(self.kaydirma.viewport(), QScroller.ScrollerGestureType.LeftMouseButtonGesture)
        kok.addWidget(self.kaydirma, 1)
        self.oynatici = Oynatici()
        self.oynatici.bitti.connect(self.oynatma_bitti)
        self.mesaj_zaman = QTimer(self, singleShot=True, interval=5000)
        self.mesaj_zaman.timeout.connect(lambda: self.mesaj.setText(""))

    def ac(self):
        self.showFullScreen()
        self.yenile()

    def kapat(self):
        self.hide()
        self.kapandi.emit()

    def bildir(self, metin, kalici=False):
        self.mesaj.setText(metin)
        if not kalici:
            self.mesaj_zaman.start()

    # --- liste ---
    def yenile(self):
        self.nesil += 1
        n = self.nesil
        self.bildir("Yükleniyor…", kalici=True)
        self.calistir(lambda: ac.video_olanlar(self.api.gecmis(self.tahta_id, 50)), lambda s: self.liste_geldi(n, s))

    def temizle(self):
        for s in self.satirlar.values():
            s.setParent(None)
            s.deleteLater()
        self.satirlar = {}

    def liste_geldi(self, nesil, s):
        if nesil != self.nesil:
            return
        if isinstance(s, tuple):
            return self.bildir(s[1] if s[0] == "hata" else "Geçmiş alınamadı", kalici=True)
        self.temizle()
        if not s:
            self.bildir("Henüz hazır video yok", kalici=True)
        elif self.mesaj.text() == "Yükleniyor…":
            self.bildir("")
        for oge in s:
            if not oge.get("job_id"):
                continue
            sat = Satir(oge)
            sat.tiklandi.connect(self.oynat)
            sat.tepki.connect(self.tepki_gonder)
            self.liste.insertWidget(self.liste.count() - 1, sat)
            self.satirlar[oge["job_id"]] = sat
            if oge.get("soru_url"):
                self.calistir(lambda j=oge["job_id"]: self.api.soru_resmi(j, SORU_DIR / f"{j}.jpg"),
                              lambda r, j=oge["job_id"], n=nesil: self.resim_geldi(n, j, r))
            else:
                sat.kucuk.setText("Resim yok")

    def resim_geldi(self, nesil, job_id, r):
        sat = self.satirlar.get(job_id)
        if nesil != self.nesil or sat is None:
            return
        if isinstance(r, tuple):
            sat.kucuk.setText("Resim yok")
        else:
            sat.resim_koy(r)

    # --- beğen / beğenme ---
    def tepki_gonder(self, job_id, tur):
        sat = self.satirlar.get(job_id)
        if sat is None:
            return
        onceki = ("begen" if sat.begen.secili else "begenme" if sat.begenme.secili else None)
        if onceki == tur:
            return
        sat.tepki_yap(tur)
        self.calistir(lambda: self.api.geri_bildirim(job_id, tur), lambda r: self.tepki_sonuc(job_id, onceki, r))

    def tepki_sonuc(self, job_id, onceki, r):
        if isinstance(r, tuple):
            sat = self.satirlar.get(job_id)
            if sat is not None:
                sat.tepki_yap(onceki)
            self.bildir("Kaydedilemedi: " + (r[1] if r[0] == "hata" else "hata"))
        else:
            self.bildir("Kaydedildi, teşekkürler")

    # --- oynat ---
    def oynat(self, job_id):
        if self.oynuyor:
            return
        self.oynuyor = True
        self.bildir("Video hazırlanıyor…", kalici=True)
        self.calistir(lambda: self.api.video_indir(job_id, self.cache), self.indi)

    def indi(self, s):
        if isinstance(s, tuple):
            self.oynuyor = False
            return self.bildir(s[1] if s[0] == "hata" else "Video indirilemedi", kalici=True)
        self.bildir("")
        self.hide()
        self.oynatici.oynat(s)

    def oynatma_bitti(self, tamam):
        self.oynuyor = False
        self.showFullScreen()
        self.yenile()
        if not tamam:
            self.bildir("Video açılamadı", kalici=True)
