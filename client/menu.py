"""Yuvarlak butonun yanında açılan dikey büyük simge listesi."""
from PyQt6.QtCore import QPoint, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QVBoxLayout, QWidget

from simgeler import SimgeDugme

SATIR_Y, BOSLUK, GENISLIK, HAREKETSIZ_MS = 96, 10, 320, 8000


def liste_konum(buton, boyut, ekran, aralik=8):
    """Liste (w, h) için sol-üst (x, y): butonun yukarı/aşağı tarafı, ekran kenarına göre; ekrana sığdırılır.
    buton, ekran: QRect. Döner: (x, y)."""
    w, h = boyut
    sagda = buton.center().x() > ekran.center().x()
    altta = buton.center().y() > ekran.center().y()
    x = buton.right() + 1 - w if sagda else buton.left()
    y = buton.top() - aralik - h if altta else buton.bottom() + 1 + aralik
    x = max(ekran.left(), min(x, ekran.right() + 1 - w))
    y = max(ekran.top(), min(y, ekran.bottom() + 1 - h))
    return x, y


class SimgeListesi(QWidget):
    secildi = pyqtSignal(str)

    def __init__(self, ogeler):
        """ogeler: [(ad, simge, yazı, etkin_mi, renk)]"""
        super().__init__(None, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("SimgeListesi{background:#1B1F23;border:2px solid #90A4AE;border-radius:18px}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(BOSLUK, BOSLUK, BOSLUK, BOSLUK)
        lay.setSpacing(BOSLUK)
        self.dugmeler = {}
        for ad, simge, yazi, etkin, renk in ogeler:
            d = SimgeDugme(simge, yazi, renk=renk, yazi_boyut=30)
            d.setFixedSize(GENISLIK - 2 * BOSLUK, SATIR_Y)
            d.setEnabled(etkin)
            d.clicked.connect(lambda _=False, a=ad: self.sec(a))
            lay.addWidget(d)
            self.dugmeler[ad] = d
        self.setFixedSize(GENISLIK, len(ogeler) * (SATIR_Y + BOSLUK) + BOSLUK)
        self.zaman = QTimer(self, singleShot=True, interval=HAREKETSIZ_MS)
        self.zaman.timeout.connect(self.close)

    def sec(self, ad):
        self.close()
        self.secildi.emit(ad)

    def goster(self, buton_rect, ekran_rect):
        x, y = liste_konum(buton_rect, (self.width(), self.height()), ekran_rect)
        self.move(QPoint(x, y))
        self.show()
        self.zaman.start()

    def hideEvent(self, e):
        self.zaman.stop()
        super().hideEvent(e)
