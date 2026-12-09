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
    """[en]…[/en] içeren anlatımda İngilizce parçalar Kokoro ile, gerisi seçili TTS ile seslendirilir."""
    from server.tts import karisik
    if karisik.karisik_mi(text):
        return karisik.sentezle(text, get_tts().synthesize)
    return get_tts().synthesize(text)
