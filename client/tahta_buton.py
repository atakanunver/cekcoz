"""Çekçöz tahta düğmesi: dokun -> ekran görüntüsü -> sesli çözüm videosu."""
import logging
import math
import os
import sys
import threading
import time
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PyQt6.QtCore import QLockFile, QPoint, QRect, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen, QPolygon
from PyQt6.QtWidgets import QApplication, QLabel, QMenu, QWidget

import api_client as ac
import durum as dm
import screenshot
from gecmis import GecmisPencere
from menu import SimgeListesi
from secim import SecimEkrani
from video_player import Oynatici

CACHE = Path(os.path.expanduser("~/.cache/cekcoz"))
BOYUT, KENAR, ESIK, UZUN_MS = 64, 24, 10, 1500
RENK = {dm.KIRMIZI: "#D32F2F", dm.SARI: "#F9A825", dm.YESIL: "#2E7D32", dm.TURUNCU: "#EF6C00"}
log = logging.getLogger("cekcoz")


class Is(QThread):
    """Arka planda fn() çalıştırır, sonucu sinyalle döner."""
    sonuc = pyqtSignal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.sonuc.emit(self.fn())
        except ac.ApiHata as e:
            self.sonuc.emit(("hata", e.mesaj))
        except Exception:
            log.exception("iş hatası")
            self.sonuc.emit(("hata", "Beklenmeyen hata"))


class Dugme(QWidget):
    def __init__(self, ayar):
        super().__init__(None, Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedSize(BOYUT, BOYUT)
        self.ayar, self.api = ayar, ac.Api(ayar["sunucu"], ayar["token"])
        self.d, self.aci, self.isler = dm.Durum(), 0, []
        self.durdur = threading.Event()
        self.oynatici = Oynatici()
        self.oynatici.bitti.connect(self.oynatma_bitti)
        self.anim = QTimer(self, interval=33)
        self.anim.timeout.connect(self.animasyon)
        self.uzun = QTimer(self, singleShot=True, interval=UZUN_MS)
        self.uzun.timeout.connect(self.menu)
        self.etiket = QLabel()
        self.etiket.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.WindowStaysOnTopHint)
        self.etiket.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.etiket.setStyleSheet("background:#333;color:white;padding:8px 12px;border-radius:6px;font-size:16px")
        self.etiket_zaman = QTimer(self, singleShot=True, interval=4000)
        self.etiket_zaman.timeout.connect(self.etiket.hide)
        self.bas = self.pos0 = None
        self.t_tap = self.t_gonder = self.t_goruntu = None
        self.surukleme = self.uzun_oldu = False
        self.liste = self.secim = self.gecmis = None
        ekran = QGuiApplication.primaryScreen()
        ekran.geometryChanged.connect(self.klemp)
        ekran.availableGeometryChanged.connect(self.klemp)
        if "x" in ayar and "y" in ayar:
            self.move(ayar["x"], ayar["y"])
        else:
            self.sifirla(kaydet=False)
        self.klemp()
        self.show()
        son = dm.son_is_oku()
        if son:
            self.d.devam(son)
            self.izle_baslat()
            self.durum_degisti()

    # --- konum ---
    def klemp(self, *_):
        g = QGuiApplication.primaryScreen().availableGeometry()
        self.move(max(g.left(), min(self.x(), g.right() - BOYUT + 1)), max(g.top(), min(self.y(), g.bottom() - BOYUT + 1)))

    def sifirla(self, kaydet=True):
        g = QGuiApplication.primaryScreen().availableGeometry()
        self.move(g.right() - BOYUT - KENAR + 1, g.bottom() - BOYUT - KENAR + 1)
        if kaydet:
            self.konum_kaydet()

    def konum_kaydet(self):
        self.ayar.update(x=self.x(), y=self.y())
        dm.ayar_kaydet(self.ayar)

    # --- çizim ---
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRect(3, 3, BOYUT - 6, BOYUT - 6)
        p.setPen(QPen(QColor("white"), 3))
        p.setBrush(QColor(RENK.get(self.d.durum, "#D32F2F")))
        p.drawEllipse(r)
        if self.d.durum == dm.SARI:
            p.setPen(QPen(QColor("white"), 5, cap=Qt.PenCapStyle.RoundCap))
            p.drawArc(QRect(15, 15, BOYUT - 30, BOYUT - 30), -self.aci * 16, 100 * 16)
        elif self.d.durum == dm.YESIL:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("white"))
            p.drawPolygon(QPolygon([QPoint(25, 18), QPoint(25, 46), QPoint(47, 32)]))
        else:
            p.setPen(QColor("white"))
            p.setFont(QFont("Sans", 26, QFont.Weight.Bold))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, "!" if self.d.durum == dm.TURUNCU else "?")

    def animasyon(self):
        self.aci = (self.aci + 12) % 360
        self.update()

    def durum_degisti(self):
        if self.d.durum == dm.SARI:
            self.anim.start()
        else:
            self.anim.stop()
        if self.d.durum == dm.TURUNCU:
            self.ipucu_goster(self.d.ipucu)
        else:
            self.etiket.hide()
        self.update()

    def ipucu_goster(self, metin):
        self.etiket.setText(metin)
        self.etiket.adjustSize()
        g = QGuiApplication.primaryScreen().availableGeometry()
        x = max(g.left(), self.x() - self.etiket.width() - 8)
        y = max(g.top(), min(self.y() + (BOYUT - self.etiket.height()) // 2, g.bottom() - self.etiket.height()))
        self.etiket.move(x, y)
        self.etiket.show()
        self.etiket_zaman.start()

    # --- girdi ---
    def mousePressEvent(self, e):
        self.bas, self.pos0 = e.globalPosition().toPoint(), self.pos()
        self.surukleme = self.uzun_oldu = False
        self.uzun.start()

    def mouseMoveEvent(self, e):
        if self.bas is None:
            return
        fark = e.globalPosition().toPoint() - self.bas
        if self.surukleme or math.hypot(fark.x(), fark.y()) > ESIK:
            self.surukleme = True
            self.uzun.stop()
            self.move(self.pos0 + fark)
            self.klemp()

    def mouseReleaseEvent(self, _):
        self.uzun.stop()
        if self.bas is None:
            return
        self.bas = None
        if self.surukleme:
            self.konum_kaydet()
        elif not self.uzun_oldu:
            self.dokun()

    def menu(self):
        self.uzun_oldu = True
        m = QMenu()
        m.setStyleSheet("QMenu{font-size:20px} QMenu::item{padding:12px 28px}")
        m.addAction("Konumu sıfırla", self.sifirla)
        m.addAction("Kapat", QApplication.quit)
        m.exec(self.mapToGlobal(QPoint(-170, -90)))
        self.bas = None

    # --- iş akışı ---
    def dokun(self):
        if self.d.durum == dm.TURUNCU:
            self.d.tikla()  # turuncu -> kırmızı
            self.durum_degisti()
        self.liste_ac()

    def liste_ac(self):
        sari = self.d.durum == dm.SARI
        ogeler = [("sec", "cerceve", "Soru seç", not sari, "#1565C0"),
                  ("gecmis", "saat", "Geçmiş", True, "#455A64"),
                  ("kapat", "carpi", "Kapat", True, "#B71C1C")]
        if self.d.durum == dm.YESIL:
            ogeler.insert(0, ("oynat", "oynat", "Son video", True, "#2E7D32"))
        self.liste = SimgeListesi(ogeler)
        self.liste.secildi.connect(self.liste_komut)
        self.liste.goster(self.frameGeometry(), QGuiApplication.primaryScreen().availableGeometry())

    def liste_komut(self, ad):
        if ad == "oynat":
            self.oynat()
        elif ad == "sec":
            self.t_tap = time.time()
            self.hide()
            QTimer.singleShot(250, self.sec_yakala)
        elif ad == "gecmis":
            self.hide()
            if self.gecmis is None:
                self.gecmis = GecmisPencere(self.api, self.ayar["tahta_id"], CACHE, self.calistir)
                self.gecmis.kapandi.connect(self.show)
            self.gecmis.ac()

    def oynat(self):
        if self.d.tikla() == "oynat":
            self.hide()
            self.oynatici.oynat(str(CACHE / f"{self.d.job_id}.mp4"))
            if self.t_tap:
                log.info("iş %s aşama=oynatma_baslangici dokunmadan_oynatmaya_süre=%.1f", self.d.job_id[:8], time.time() - self.t_tap)
                self.t_tap = None

    def sec_yakala(self):
        img = screenshot.goruntu_al()
        self.t_goruntu = time.time()
        if img is None:
            log.warning("aşama=ekran_goruntusu hata süre=%.1f", self.t_goruntu - self.t_tap)
            self.show()
            self.d.hata("Ekran görüntüsü alınamadı")
            return self.durum_degisti()
        self.secim = SecimEkrani(img)
        self.secim.secildi.connect(self.secildi)
        self.secim.iptal.connect(self.show)
        self.secim.goster()

    def secildi(self, img):
        self.show()
        jpeg = screenshot.jpeg_kodla(img)
        if not jpeg:
            self.d.hata("Ekran görüntüsü alınamadı")
            return self.durum_degisti()
        istek_id = str(uuid.uuid4())
        self.t_gonder = time.time()
        self.calistir(lambda: ac.gonder_yeniden(self.api, jpeg, self.ayar["tahta_id"], istek_id),
                      lambda s: self.gonderildi(s, istek_id))

    def gonderildi(self, s, istek_id):
        if isinstance(s, tuple):
            log.warning("aşama=yukleme hata=%s süre=%.1f", s[1], time.time() - self.t_gonder)
            self.d.hata(s[1] if s[0] == "hata" else "Gönderilemedi")
        else:
            self.d.gonderildi(s["job_id"], istek_id)
            j8 = s["job_id"][:8]
            log.info("iş %s aşama=ekran_goruntusu süre=%.1f", j8, self.t_goruntu - self.t_tap)
            log.info("iş %s aşama=yukleme süre=%.1f", j8, self.d.baslangic - self.t_gonder)
            dm.son_is_yaz(s["job_id"], istek_id, self.d.baslangic)
            self.izle_baslat()
        self.durum_degisti()

    def izle_baslat(self):
        d = self.d
        self.calistir(lambda: ac.izle(self.api, d.job_id, d.baslangic, CACHE, self.durdur), self.izlendi)

    def izlendi(self, s):
        if s[0] == "durduruldu":
            return
        if s[0] == "completed" and self.t_tap:
            log.info("iş %s aşama=toplam_hazir süre=%.1f", self.d.job_id[:8], time.time() - self.t_tap)
        self.d.izleme_sonucu(("failed", s[1]) if s[0] == "hata" else s)
        if self.d.durum == dm.TURUNCU:
            dm.son_is_sil()
        self.durum_degisti()

    def oynatma_bitti(self, tamam):
        self.show()
        self.d.oynatma_bitti(tamam)
        dm.son_is_sil()
        self.durum_degisti()

    def calistir(self, fn, geri):
        t = Is(fn)
        t.sonuc.connect(geri)
        t.finished.connect(lambda: self.isler.remove(t))
        self.isler.append(t)
        t.start()

    def kapanirken(self):
        self.durdur.set()
        for t in list(self.isler):
            t.wait(3000)


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    h = RotatingFileHandler(CACHE / "istemci.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[h])
    ac.onbellek_temizle(CACHE)
    app = QApplication(sys.argv)
    kilit = QLockFile(str(CACHE / "istemci.lock"))
    if not kilit.tryLock(100):
        log.info("zaten çalışıyor")
        return 0
    d = Dugme(dm.ayar_yukle())
    app.aboutToQuit.connect(d.kapanirken)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
