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
    return get_tts().synthesize(text)
