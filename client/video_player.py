import os
import sys
from pathlib import Path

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
        istemci = Path(__file__).resolve().parent
        job = Path(dosya).stem
        self.p.start("mpv", ["--fs", "--no-terminal", "--ontop", "--osc=no", "--keep-open=yes",
                             f"--script={istemci / 'adim.lua'}",
                             f"--script-opts=adim-python={sys.executable},adim-betik={istemci / 'geri_bildirim.py'},adim-job={job}",
                             f"--input-ipc-server={os.path.expanduser('~/.cache/cekcoz/mpv.sock')}", dosya])
