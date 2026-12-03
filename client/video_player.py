from PyQt6.QtCore import QObject, QProcess, pyqtSignal


class Oynatici(QObject):
    bitti = pyqtSignal(bool)  # True: normal kapandı

    def __init__(self):
        super().__init__()
        self.p = None

    def oynat(self, dosya):
        self.p = QProcess(self)
        self.p.finished.connect(lambda kod, durum: self.bitti.emit(kod == 0 and durum == QProcess.ExitStatus.NormalExit))
        self.p.errorOccurred.connect(lambda e: self.bitti.emit(False) if e == QProcess.ProcessError.FailedToStart else None)
        self.p.start("mpv", ["--fs", "--no-terminal", "--ontop", "--keep-open=no", dosya])
