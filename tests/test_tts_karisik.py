"""Karışık dilli anlatım: parçalama, birleştirme (48 kHz mono), Kokoro yoksa tamamı EMA."""
import math
import struct
import wave
from pathlib import Path

import numpy as np
import pytest

from server.tts import karisik

MODEL = Path(__file__).resolve().parents[1] / "data" / "modeller" / "kokoro"


def _ton(yol: Path, sn: float, sr: int = 48000) -> Path:
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 9))) for i in range(int(sr * sn))))
    return yol


def _sure(yol: Path) -> float:
    with wave.open(str(yol)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 48000)
        return w.getnframes() / w.getframerate()


def test_parcala():
    assert karisik.parcala("C şıkkı [en]However, the misuse[/en] ifadesidir.") == [
        ("tr", "C şıkkı"), ("en", "However, the misuse"), ("tr", "ifadesidir.")]
    assert karisik.parcala("[EN]installation[/EN].") == [("en", "installation")]  # yalnız noktalama atılır
    assert not karisik.karisik_mi("düz Türkçe metin")
    assert karisik.temizle("Cevap [en]installation[/en] olur.") == "Cevap installation olur."


def test_birlestirme_ve_onbellek(env, tmp_path, monkeypatch):
    tr_cagri = []

    def turkce(metin):
        tr_cagri.append(metin)
        return _ton(tmp_path / f"tr{len(tr_cagri)}.wav", 1.0)

    class SahteKokoro:
        def create(self, metin, voice, speed, lang):
            assert (voice, speed, lang) == ("am_michael", 0.8, "en-us")
            return np.sin(np.arange(24000 * 2) / 5).astype("float32") * 0.3, 24000  # 2 sn, 24 kHz

    monkeypatch.setattr(karisik, "_kokoro", lambda: SahteKokoro())
    metin = "C şıkkı [en]However, the misuse[/en] ifadesidir."
    out = karisik.sentezle(metin, turkce)
    assert tr_cagri == ["C şıkkı", "ifadesidir."]
    assert abs(_sure(out) - (1 + 2 + 1 + 2 * karisik.ARA_SN)) < 0.01  # 24 kHz İngilizce 48 kHz'e çıktı
    assert karisik.sentezle(metin, turkce) == out and len(tr_cagri) == 2  # önbellek


def test_kokoro_yoksa_tamami_turkce(env, tmp_path, monkeypatch):
    tr_cagri = []
    monkeypatch.setattr(karisik, "_kokoro", lambda: (_ for _ in ()).throw(FileNotFoundError("model yok")))
    out = karisik.sentezle("Cevap [en]installation[/en] olur.",
                           lambda m: tr_cagri.append(m) or _ton(tmp_path / f"t{len(tr_cagri)}.wav", 0.5))
    assert tr_cagri[-1] == "Cevap installation olur." and out.exists()


@pytest.mark.skipif(not (MODEL / "kokoro-v1.0.onnx").exists(), reason="Kokoro model dosyası yok")
def test_gercek_kokoro(env, tmp_path, monkeypatch):
    monkeypatch.setattr(karisik, "_model_dizini", lambda: MODEL)
    monkeypatch.setattr(karisik, "_model", None)
    out = karisik.sentezle("[en]installation[/en]", lambda m: pytest.fail("Türkçe parça yok"))
    assert 0.5 < _sure(out) < 3
