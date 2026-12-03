"""QPainter ile çizilen simgeler (emoji yazı tipine güvenilmez) ve büyük dokunmatik düğme."""
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QPushButton


def _nokta(*c):
    return QPolygonF([QPointF(c[i], c[i + 1]) for i in range(0, len(c), 2)])


def _kalem(renk, kalinlik=9):
    return QPen(QColor(renk), kalinlik, cap=Qt.PenCapStyle.RoundCap, join=Qt.PenJoinStyle.RoundJoin)


def _oynat(p, renk):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(renk))
    p.drawPolygon(_nokta(22, 10, 22, 90, 90, 50))


def _cerceve(p, renk):
    """Seçim çerçevesi: dört köşe işareti + ortada küçük artı."""
    p.setPen(_kalem(renk, 10))
    for x, y, dx, dy in ((10, 10, 1, 1), (90, 10, -1, 1), (10, 90, 1, -1), (90, 90, -1, -1)):
        p.drawPolyline(_nokta(x + dx * 28, y, x, y, x, y + dy * 28))


def _saat(p, renk):
    p.setPen(_kalem(renk, 9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QRectF(10, 10, 80, 80))
    p.drawPolyline(_nokta(50, 24, 50, 50, 68, 62))


def _carpi(p, renk):
    p.setPen(_kalem(renk, 12))
    p.drawLine(QPointF(20, 20), QPointF(80, 80))
    p.drawLine(QPointF(80, 20), QPointF(20, 80))


def _tik(p, renk):
    p.setPen(_kalem(renk, 13))
    p.drawPolyline(_nokta(14, 54, 38, 78, 86, 24))


def _tam_ekran(p, renk):
    p.setPen(_kalem(renk, 9))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(12, 18, 76, 64), 8, 8)


def _yenile(p, renk):
    p.setPen(_kalem(renk, 10))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(16, 16, 68, 68), 40 * 16, 280 * 16)
    a = math.radians(40)
    x, y = 50 + 34 * math.cos(a), 50 - 34 * math.sin(a)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(renk))
    p.drawPolygon(_nokta(x + 16, y - 6, x - 6, y - 14, x - 8, y + 12))


def _baspamak(p, renk, yukari):
    """Başparmak: yukarı ya da (dikey çevrilmiş) aşağı."""
    if not yukari:
        p.translate(0, 100)
        p.scale(1, -1)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(renk))
    p.drawRoundedRect(QRectF(6, 44, 20, 46), 4, 4)
    p.drawPolygon(_nokta(33, 46, 48, 14, 54, 8, 62, 10, 66, 18, 58, 38, 86, 38, 93, 46, 91, 56, 86, 82,
                         80, 90, 33, 90))


def _begen(p, renk):
    _baspamak(p, renk, True)


def _begenme(p, renk):
    _baspamak(p, renk, False)


SIMGELER = {"oynat": _oynat, "cerceve": _cerceve, "saat": _saat, "carpi": _carpi, "tik": _tik,
            "tam_ekran": _tam_ekran, "yenile": _yenile, "begen": _begen, "begenme": _begenme}


def simge_ciz(p, ad, rect, renk="white"):
    """`ad` simgesini rect (QRectF) içine çizer (100x100 birim uzayından ölçeklenir)."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(rect.x(), rect.y())
    p.scale(rect.width() / 100, rect.height() / 100)
    SIMGELER[ad](p, renk)
    p.restore()


class SimgeDugme(QPushButton):
    """Simge (+ kısa yazı) içeren büyük düğme. `secili` ise vurgu rengiyle dolar."""

    def __init__(self, simge, yazi="", renk="#37474F", vurgu="#2E7D32", yazi_boyut=26, parent=None):
        super().__init__(parent)
        self.simge, self.yazi, self.renk, self.vurgu, self.yazi_boyut = simge, yazi, renk, vurgu, yazi_boyut
        self.secili = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def secili_yap(self, v):
        self.secili = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(1.0 if self.isEnabled() else 0.35)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(QPen(QColor("white" if self.secili else "#90A4AE"), 3 if self.secili else 1.5))
        p.setBrush(QColor(self.vurgu if self.secili else self.renk))
        p.drawRoundedRect(r, 14, 14)
        k = min(r.height() - 28, 64)
        if self.yazi:
            simge_r = QRectF(r.x() + 22, r.center().y() - k / 2, k, k)
            p.setPen(QColor("white"))
            f = QFont("Sans", 1)
            f.setPixelSize(self.yazi_boyut)
            f.setBold(True)
            p.setFont(f)
            yazi_r = QRectF(simge_r.right() + 18, r.y(), r.right() - simge_r.right() - 24, r.height())
            p.drawText(yazi_r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.yazi)
        else:
            simge_r = QRectF(r.center().x() - k / 2, r.center().y() - k / 2, k, k)
        simge_ciz(p, self.simge, simge_r)
