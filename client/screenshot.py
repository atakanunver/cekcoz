from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtGui import QGuiApplication


def goruntu_al():
    """Tüm ekranın QImage'i (fiziksel piksel). Başarısızsa None."""
    img = QGuiApplication.primaryScreen().grabWindow(0).toImage()
    return None if img.isNull() else img


def jpeg_kodla(img, kalite=85):
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if img is None or img.isNull() or not img.save(buf, "JPEG", kalite):
        return None
    return bytes(buf.data())


def jpeg_al(kalite=85):
    """Tüm ekranın JPEG'i (bellekte). Başarısızsa None."""
    return jpeg_kodla(goruntu_al(), kalite)
