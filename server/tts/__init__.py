from pathlib import Path

from server.config import get_settings
from server.tts.base import BaseTTS


def get_tts() -> BaseTTS:
    engine = get_settings().TTS_ENGINE
    if engine == "ema":
        from server.tts.ema import EmaTTS
        return EmaTTS()
    raise ValueError(f"Bilinmeyen TTS_ENGINE: {engine}")


def synthesize(text: str) -> Path:
    """[en]…[/en] içeren anlatımda İngilizce parçalar Kokoro ile, gerisi seçili TTS ile seslendirilir.
    Türkçe parçalar önce okunuşa çevrilir (şık harfleri, Roma rakamı, kesir, kısaltma: okunus.py)."""
    from server.tts import karisik, okunus

    def turkce(t: str) -> Path:
        return get_tts().synthesize(okunus.duzelt(t))
    if karisik.karisik_mi(text):
        return karisik.sentezle(text, turkce)
    return turkce(text)
