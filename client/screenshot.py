from PyQt6.QtCore import QBuffer, QIODevice
from PyQt6.QtGui import QGuiApplication


def jpeg_al(kalite=85):
    """Tüm ekranın JPEG'i (bellekte). Başarısızsa None."""
    img = QGuiApplication.primaryScreen().grabWindow(0).toImage()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if img.isNull() or not img.save(buf, "JPEG", kalite):
        return None
    return bytes(buf.data())
