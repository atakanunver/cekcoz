"""Google TTS: başarılı yol, süre sayacı, sınır dolunca ve hata olunca EMA'ya düşme (ağsız)."""
import base64
import io
import json
import wave
from pathlib import Path

import pytest

from server import tts
from server.config import get_settings
from server.tts import google


def _wav_bytes(sn: float) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"\x01\x00" * int(48000 * sn))
    return b.getvalue()


class Yanit:
    def __init__(self, kod=200, sn=1.0):
        self.status_code, self.text, self._sn = kod, "hata gövdesi", sn

    def json(self):
        return {"audioContent": base64.b64encode(_wav_bytes(self._sn)).decode()}


@pytest.fixture
def google_ac(env, monkeypatch):
    monkeypatch.setenv("TTS_ENGINE", "google")
    monkeypatch.setenv("GOOGLE_TTS_KEY", "sahte")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _sayac():
    return json.loads((get_settings().DB_PATH.parent / "google_tts_sayac.json").read_text())["saniye"]


def test_google_sayac_ve_onbellek(google_ac, monkeypatch):
    cagri = []
    monkeypatch.setattr(google.httpx, "post", lambda *a, **k: cagri.append(k["json"]) or Yanit(sn=2.0))
    yol = tts.synthesize("Birinci cümle. İkinci cümle.")
    assert yol.name.startswith("gg_") and len(cagri) == 2
    assert cagri[0]["voice"]["name"] == "tr-TR-Chirp3-HD-Achernar" and cagri[0]["audioConfig"]["sampleRateHertz"] == 48000
    assert _sayac() == pytest.approx(4.0)
    assert tts.synthesize("Birinci cümle. İkinci cümle.") == yol and len(cagri) == 2 and _sayac() == pytest.approx(4.0)


@pytest.mark.parametrize("neden", ["limit", "http"])
def test_google_ema_yedegi(google_ac, monkeypatch, tmp_path, neden):
    from server.tts.ema import EmaTTS
    if neden == "limit":
        monkeypatch.setenv("GOOGLE_TTS_LIMIT_DK", "1")
        get_settings.cache_clear()
        sayac = get_settings().DB_PATH.parent / "google_tts_sayac.json"
        sayac.parent.mkdir(parents=True, exist_ok=True)
        sayac.write_text('{"saniye": 60}')
        monkeypatch.setattr(google.httpx, "post", lambda *a, **k: pytest.fail("sınır dolunca istek atılmamalı"))
    else:
        monkeypatch.setattr(google.httpx, "post", lambda *a, **k: Yanit(kod=403))
    ema = tmp_path / "ema.wav"
    ema.write_bytes(_wav_bytes(0.1))
    monkeypatch.setattr(EmaTTS, "synthesize", lambda self, t: ema)
    assert tts.synthesize("Cevap B şıkkıdır.") == ema
