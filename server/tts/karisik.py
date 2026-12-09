"""Karışık dilli anlatım: [en]…[/en] arası İngilizce (Kokoro, Farabi CPU'sunda), gerisi Türkçe (EMA).

EMA Türkçe bir model; İngilizce alıntıları Türkçe harf okunuşuyla bozuyordu (öğretmen geri bildirimi 2026-12-09).
Kokoro (kokoro-onnx, Apache-2.0, ses `am_michael`, hız 0.8) ölçüm: model yükleme 0,7 sn, 10 sn ses ~2,2 sn, ~650 MB RAM.
Model dosyaları repo dışında: `<DB_PATH klasörü>/modeller/kokoro/{kokoro-v1.0.onnx,voices-v1.0.bin}`.
Model yoksa ya da hata verirse anlatım işaretsiz hâliyle EMA'ya gider (video düşmez).
"""
import hashlib
import logging
import re
import threading
import wave
from collections.abc import Callable
from pathlib import Path

import numpy as np

from server.config import get_settings
from server.utils import zaman

log = logging.getLogger(__name__)
EN_RE = re.compile(r"\[en\](.*?)\[/en\]", re.DOTALL | re.IGNORECASE)
SES, HIZ, DIL = "am_michael", 0.8, "en-us"  # Amerikan erkek, lise düzeyi için yavaş (kullanıcı 2026-12-09)
SR = 48000  # EMA ile aynı: mono, 16 bit, 48 kHz
ARA_SN = 0.2
_model = None
_kilit = threading.Lock()


def karisik_mi(metin: str) -> bool:
    return bool(EN_RE.search(metin))


def temizle(metin: str) -> str:
    """İşaretleri kaldırır (yedek yol: tamamı EMA ile)."""
    return " ".join(EN_RE.sub(r"\1", metin).split())


def parcala(metin: str) -> list[tuple[str, str]]:
    """[("tr"|"en", metin)], sırayla; boş ya da yalnız noktalama parçaları atılır."""
    parcalar, son = [], 0
    for m in EN_RE.finditer(metin):
        parcalar += [("tr", metin[son:m.start()]), ("en", m.group(1))]
        son = m.end()
    parcalar.append(("tr", metin[son:]))
    return [(dil, " ".join(p.split())) for dil, p in parcalar if re.search(r"\w", p)]


def _model_dizini() -> Path:
    return get_settings().DB_PATH.parent / "modeller" / "kokoro"


def _kokoro():
    global _model
    with _kilit:
        if _model is None:
            from kokoro_onnx import Kokoro
            d = _model_dizini()
            _model = Kokoro(str(d / "kokoro-v1.0.onnx"), str(d / "voices-v1.0.bin"))
        return _model


def _yaz(yol: Path, ornekler: np.ndarray) -> None:
    gecici = yol.with_suffix(".part")
    with wave.open(str(gecici), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(ornekler, -1, 1) * 32767).astype("<i2").tobytes())
    gecici.replace(yol)


def _oku(yol: Path) -> np.ndarray:
    with wave.open(str(yol)) as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, SR):
            raise ValueError(f"beklenmeyen WAV biçimi: {yol.name} {w.getparams()[:3]}")
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype("float32") / 32767


def ingilizce(metin: str, onbellek: Path) -> Path:
    yol = onbellek / f"en_{hashlib.sha1(f'{SES}|{HIZ}|{metin}'.encode()).hexdigest()}.wav"
    zaman.say("tts_cumle")
    if yol.exists():
        zaman.say("tts_onbellek")
        return yol
    ornek, sr = _kokoro().create(metin, voice=SES, speed=HIZ, lang=DIL)
    ornek = np.asarray(ornek, dtype="float32")
    if sr != SR:  # 24 kHz -> 48 kHz
        ornek = np.interp(np.arange(0, len(ornek), sr / SR), np.arange(len(ornek)), ornek).astype("float32")
    _yaz(yol, ornek)
    return yol


def sentezle(metin: str, turkce: Callable[[str], Path]) -> Path:
    """Parçaları sırayla seslendirip aralarına kısa sessizlik koyarak tek WAV yapar."""
    onbellek = get_settings().TEMP_DIR / "tts_cache"
    onbellek.mkdir(parents=True, exist_ok=True)
    cikti = onbellek / f"k_{hashlib.sha1(f'{SES}|{HIZ}|{metin}'.encode()).hexdigest()}.wav"
    if cikti.exists():
        return cikti
    try:
        yollar = [turkce(p) if dil == "tr" else ingilizce(p, onbellek) for dil, p in parcala(metin)]
        ara = np.zeros(int(SR * ARA_SN), dtype="float32")
        _yaz(cikti, np.concatenate([x for y in yollar for x in (_oku(y), ara)][:-1]))
        return cikti
    except Exception as e:  # noqa: BLE001 — İngilizce ses isteğe bağlı: model yok/bozuk ise tamamı EMA
        log.warning("karışık dilli seslendirme yapılamadı, tamamı Türkçe okunacak: %s", e)
        return turkce(temizle(metin))
