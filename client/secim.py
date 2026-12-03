"""Soru seç ekranı: donmuş ekran görüntüsü üzerinde parmakla dikdörtgen çiz, ✓ Çöz."""
from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from simgeler import SimgeDugme

EN_AZ = 60
CERCEVE_RENK = "#FFC107"


def kirp_hesapla(a, b, widget_boyut, resim_boyut, en_az=EN_AZ):
    """Sürükleme (a, b: (x, y) widget koordinatı, her yönde) -> resimdeki fiziksel piksel (x, y, w, h).
    Kenarlar widget içine kırpılır; kısa kenarı en_az (widget pikseli) altındaysa None."""
    ww, wh = widget_boyut
    rw, rh = resim_boyut
    x1, x2 = sorted((max(0, min(a[0], ww)), max(0, min(b[0], ww))))
    y1, y2 = sorted((max(0, min(a[1], wh)), max(0, min(b[1], wh))))
    if x2 - x1 < en_az or y2 - y1 < en_az:
        return None
    sx, sy = rw / ww, rh / wh
    x, y = round(x1 * sx), round(y1 * sy)
    return x, y, min(rw - x, round((x2 - x1) * sx)), min(rh - y, round((y2 - y1) * sy))


def coz_konum(secim, boyut, ekran, alt_pay=0, aralik=14):
    """✓ Çöz düğmesinin sol-üst (x, y): seçimin sağı, solu, altı, üstü sırasıyla ekrana sığan ilk yer;
    hiçbiri sığmazsa seçimin içi (alt sağ). alt_pay: altta boş bırakılacak şerit (Tüm ekran / İptal çubuğu)."""
    w, h = boyut
    alt = ekran.bottom() + 1 - alt_pay
    y_orta = max(ekran.top(), min(secim.center().y() - h // 2, alt - h))
    x_orta = max(ekran.left(), min(secim.right() + 1 - w, ekran.right() + 1 - w))
    adaylar = [(secim.right() + 1 + aralik, y_orta), (secim.left() - aralik - w, y_orta),
               (x_orta, secim.bottom() + 1 + aralik), (x_orta, secim.top() - aralik - h)]
    for x, y in adaylar:
        if ekran.left() <= x and x + w <= ekran.right() + 1 and ekran.top() <= y and y + h <= alt:
            return x, y
    return max(ekran.left(), secim.right() + 1 - w - aralik), max(ekran.top(), min(secim.bottom() + 1 - h - aralik, alt - h))


class SecimEkrani(QWidget):
    secildi = pyqtSignal(object)   # QImage (kırpılmış ya da tam)
    iptal = pyqtSignal()

    def __init__(self, resim):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.resim = resim
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.baslangic = self.bitis = None
        self.cerceve = None  # QRect (widget koordinatı) ya da None
        self.coz = SimgeDugme("tik", "Çöz", renk="#2E7D32", yazi_boyut=34, parent=self)
        self.coz.setFixedSize(230, 110)
        self.coz.clicked.connect(self.coz_tikla)
        self.coz.hide()
        self.tam = SimgeDugme("tam_ekran", "Tüm ekran", renk="#1565C0", yazi_boyut=30, parent=self)
        self.tam.setFixedSize(340, 100)
        self.tam.clicked.connect(self.tam_tikla)
        self.iptal_d = SimgeDugme("carpi", "İptal", renk="#B71C1C", yazi_boyut=30, parent=self)
        self.iptal_d.setFixedSize(260, 100)
        self.iptal_d.clicked.connect(self.iptal_tikla)

    ALT = 140  # alttaki düğme şeridi

    def goster(self, ekran=None):
        g = (ekran or QGuiApplication.primaryScreen()).geometry()
        self.setGeometry(g)
        self.yerlestir()
        self.showFullScreen()
        self.activateWindow()
        self.setFocus()

    def yerlestir(self):
        w, h = self.width(), self.height()
        bosluk = 40
        toplam = self.tam.width() + bosluk + self.iptal_d.width()
        x0 = (w - toplam) // 2
        y = h - self.tam.height() - 20
        self.tam.move(x0, y)
        self.iptal_d.move(x0 + self.tam.width() + bosluk, y)

    def resizeEvent(self, e):
        self.yerlestir()
        super().resizeEvent(e)

    # --- seçim ---
    def secim_resim(self):
        """Mevcut çerçevenin resimdeki fiziksel kırpması (QImage) ya da None."""
        if self.cerceve is None:
            return None
        k = kirp_hesapla(self.baslangic, self.bitis, (self.width(), self.height()),
                         (self.resim.width(), self.resim.height()))
        return None if k is None else self.resim.copy(QRect(*k))

    def mousePressEvent(self, e):
        self.baslangic = self.bitis = (e.position().x(), e.position().y())
        self.cerceve = None
        self.coz.hide()
        self.update()

    def mouseMoveEvent(self, e):
        if self.baslangic is None:
            return
        self.bitis = (e.position().x(), e.position().y())
        self.cerceve = self.cerceve_rect()
        self.update()

    def mouseReleaseEvent(self, e):
        if self.baslangic is None:
            return
        self.bitis = (e.position().x(), e.position().y())
        k = kirp_hesapla(self.baslangic, self.bitis, (self.width(), self.height()), (self.width(), self.height()))
        if k is None:
            self.cerceve = None
            self.coz.hide()
        else:
            self.cerceve = QRect(*k)
            x, y = coz_konum(self.cerceve, (self.coz.width(), self.coz.height()), self.rect(), self.ALT)
            self.coz.move(x, y)
            self.coz.show()
            self.coz.raise_()
        self.update()

    def cerceve_rect(self):
        x1, x2 = sorted((self.baslangic[0], self.bitis[0]))
        y1, y2 = sorted((self.baslangic[1], self.bitis[1]))
        return QRect(QPoint(round(x1), round(y1)), QPoint(round(x2), round(y2))).intersected(self.rect())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.iptal_tikla()
        else:
            super().keyPressEvent(e)

    # --- sonuç ---
    def bitir(self, sinyal, *arg):
        self.close()
        sinyal.emit(*arg)

    def coz_tikla(self):
        img = self.secim_resim()
        if img is not None:
            self.bitir(self.secildi, img)

    def tam_tikla(self):
        self.bitir(self.secildi, self.resim)

    def iptal_tikla(self):
        self.bitir(self.iptal)

    # --- çizim ---
    def paintEvent(self, _):
        p = QPainter(self)
        p.drawImage(self.rect(), self.resim)
        p.fillRect(self.rect(), QColor(0, 0, 0, 130))
        if self.cerceve is not None:
            r = self.cerceve
            sx, sy = self.resim.width() / self.width(), self.resim.height() / self.height()
            kaynak = QRect(round(r.x() * sx), round(r.y() * sy), round(r.width() * sx), round(r.height() * sy))
            p.drawImage(r, self.resim, kaynak)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(CERCEVE_RENK), 8, join=Qt.PenJoinStyle.MiterJoin))
            p.drawRect(r)
        else:
            p.setPen(QColor("white"))
            f = p.font()
            f.setPixelSize(34)
            f.setBold(True)
            p.setFont(f)
            p.drawText(self.rect().adjusted(0, 40, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                       "Çözülecek soruyu parmağınla çerçeveye al")
