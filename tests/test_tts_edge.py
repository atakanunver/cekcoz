"""Edge TTS: parça birleştirme/önbellek ve hata olunca EMA'ya düşme (ağsız)."""
import io
import wave
from pathlib import Path

import pytest

from server import tts
from server.config import get_settings
from server.tts import edge
from server.worker.processor import JobError


def _wav(yol: Path, sn=0.5) -> Path:
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"\x01\x00" * int(48000 * sn))
    return yol


@pytest.fixture
def edge_ac(env, monkeypatch):
    monkeypatch.setenv("TTS_ENGINE", "edge")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_edge_birlestirme_ve_onbellek(edge_ac, monkeypatch):
    cagri = []
    monkeypatch.setattr(edge.EdgeTTS, "_parca", lambda self, m, h: cagri.append(m) or _wav(h))
    yol = tts.synthesize("Birinci cümle. İkinci cümle.")
    assert yol.name.startswith("ed_") and len(cagri) == 2
    with wave.open(str(yol)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 48000)
    assert tts.synthesize("Birinci cümle. İkinci cümle.") == yol and len(cagri) == 2


def test_edge_hata_ema_yedegi(edge_ac, monkeypatch, tmp_path):
    from server.tts.ema import EmaTTS

    def hata(self, m, h):
        raise JobError("x", "Edge TTS hata: engellendi")
    monkeypatch.setattr(edge.EdgeTTS, "_parca", hata)
    ema = _wav(tmp_path / "ema.wav")
    monkeypatch.setattr(EmaTTS, "synthesize", lambda self, t: ema)
    assert tts.synthesize("Cevap B şıkkıdır.") == ema


def test_edge_parcalar_paralel_ve_ayni_cumle_bir_kez(edge_ac, monkeypatch):
    import threading
    import time
    cagri, esz, en_cok = [], [0], [0]
    kilit = threading.Lock()

    def sahte(self, m, h):
        with kilit:
            esz[0] += 1
            en_cok[0] = max(en_cok[0], esz[0])
        time.sleep(0.2)
        with kilit:
            esz[0] -= 1
            cagri.append(m)
        return _wav(h)
    monkeypatch.setattr(edge.EdgeTTS, "_parca", sahte)
    yol = tts.synthesize("Bir. İki. Üç. Dört. Bir.")
    assert en_cok[0] > 1 and sorted(cagri) == ["Bir.", "Dört.", "Üç.", "İki."]
    with wave.open(str(yol)) as w:
        assert w.getnframes() > 4 * 24000  # 5 parça birleşti (tekrarlanan cümle dahil)


def test_edge_paralelde_hata_yukselir(edge_ac, monkeypatch):
    def sahte(self, m, h):
        if m == "İki.":
            raise JobError("x", "kasıtlı")
        return _wav(h)
    monkeypatch.setattr(edge.EdgeTTS, "_parca", sahte)
    with pytest.raises(JobError):
        edge.EdgeTTS().synthesize("Bir. İki. Üç.")
