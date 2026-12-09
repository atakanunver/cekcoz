import logging
from pathlib import Path

from server.config import get_settings
from server.tts.base import BaseTTS

log = logging.getLogger(__name__)


def get_tts() -> BaseTTS:
    engine = get_settings().TTS_ENGINE
    if engine in ("ema", "google"):  # google seçiliyken EMA yedek motordur (synthesize içinde)
        from server.tts.ema import EmaTTS
        return EmaTTS()
    raise ValueError(f"Bilinmeyen TTS_ENGINE: {engine}")


def synthesize(text: str) -> Path:
    """[en]…[/en] içeren anlatımda İngilizce parçalar Kokoro ile, gerisi seçili TTS ile seslendirilir (google → EMA yedek).
    Türkçe parçalar önce okunuşa çevrilir (şık harfleri, Roma rakamı, kesir, kısaltma: okunus.py)."""
    from server.tts import karisik, okunus

    def turkce(t: str) -> Path:
        t = okunus.duzelt(t)
        if get_settings().TTS_ENGINE == "google":
            from server.tts.google import GoogleTTS
            try:  # kota/hata/ağ: video düşmesin, EMA'ya in
                return GoogleTTS().synthesize(t)
            except Exception as e:  # noqa: BLE001
                log.warning("Google TTS başarısız, EMA'ya düşülüyor: %s", e)
        return get_tts().synthesize(t)
    if karisik.karisik_mi(text):
        return karisik.sentezle(text, turkce)
    return turkce(text)
