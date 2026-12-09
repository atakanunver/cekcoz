"""Google Cloud TTS (Chirp 3 HD, tr-TR kadın). Ücretli/kotalı: toplam üretilen ses süresi kalıcı sayaçta tutulur.

Sayaç `GOOGLE_TTS_LIMIT_DK` dakikaya varınca (ya da istek/ağ hatasında) `JobError` atılır; çağıran EMA'ya düşer.
Önbellekten gelen parçalar sayılmaz. Sayacı sıfırlamak: `<DB_PATH klasörü>/google_tts_sayac.json` dosyasını sil.
"""
import base64
import fcntl
import hashlib
import json
import logging
import wave
from pathlib import Path

import httpx

from server.config import get_settings
from server.tts.base import BaseTTS
from server.tts.ema import GAP_SEC, TTS_MSG, split_text
from server.utils import zaman
from server.worker.processor import JobError

log = logging.getLogger(__name__)
URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
SES, DIL, SR = "tr-TR-Chirp3-HD-Achernar", "tr-TR", 48000  # kullanıcı seçimi 2026-12-09
REQUEST_TIMEOUT = 40


class GoogleTTS(BaseTTS):
    name = "google"

    def __init__(self):
        s = get_settings()
        if not s.GOOGLE_TTS_KEY:
            raise JobError(TTS_MSG, "GOOGLE_TTS_KEY tanımlı değil")
        self.key, self.hiz = s.GOOGLE_TTS_KEY, s.TTS_SPEED
        self.limit_sn = s.GOOGLE_TTS_LIMIT_DK * 60
        self.cache = s.TEMP_DIR / "tts_cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.sayac = s.DB_PATH.parent / "google_tts_sayac.json"
        self.sayac.parent.mkdir(parents=True, exist_ok=True)

    def _sayac(self, ekle: float | None = None) -> float:
        """Kilitli okuma/ekleme; toplam saniyeyi döner."""
        with open(self.sayac.with_suffix(".lock"), "w") as kilit:
            fcntl.flock(kilit, fcntl.LOCK_EX)
            try:
                toplam = json.loads(self.sayac.read_text())["saniye"] if self.sayac.exists() else 0.0
            except (ValueError, KeyError):
                toplam = self.limit_sn  # bozuk sayaç: güvenli tarafta kal (Google'ı kullanma)
            if ekle:
                toplam += ekle
                self.sayac.write_text(json.dumps({"saniye": round(toplam, 2)}))
            return toplam

    def _istek(self, parca: str, hedef: Path) -> None:
        if self._sayac() >= self.limit_sn:
            raise JobError(TTS_MSG, f"Google TTS süre sınırı doldu ({self.limit_sn // 60} dk)")
        gövde = {"input": {"text": parca}, "voice": {"languageCode": DIL, "name": SES},
                 "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": SR, "speakingRate": self.hiz}}
        try:
            r = httpx.post(URL, headers={"x-goog-api-key": self.key}, json=gövde, timeout=REQUEST_TIMEOUT)
            if r.status_code != 200:
                raise JobError(TTS_MSG, f"Google TTS HTTP {r.status_code}: {r.text[:200]}")
            ses = base64.b64decode(r.json()["audioContent"])
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise JobError(TTS_MSG, f"Google TTS hata: {type(e).__name__}: {e}")
        tmp = hedef.with_suffix(".part")
        tmp.write_bytes(ses)
        with wave.open(str(tmp)) as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, SR):
                raise JobError(TTS_MSG, f"Google TTS beklenmeyen WAV biçimi: {w.getparams()[:3]}")
            sure = w.getnframes() / w.getframerate()
        tmp.replace(hedef)
        self._sayac(sure)

    def synthesize(self, text: str) -> Path:
        parcalar = split_text(text)
        if not parcalar:
            raise JobError(TTS_MSG, "boş metin")
        anahtar = f"{SES}|{self.hiz}"
        cikti = self.cache / f"gg_{hashlib.sha1(f'{anahtar}|{text}'.encode()).hexdigest()}.wav"
        zaman.say("tts_cumle", len(parcalar))
        if cikti.exists():
            zaman.say("tts_onbellek", len(parcalar))
            return cikti
        yollar = []
        for p in parcalar:
            y = self.cache / f"gg_{hashlib.sha1(f'{anahtar}|{p}'.encode()).hexdigest()}.wav"
            if y.exists():
                zaman.say("tts_onbellek")
            else:
                self._istek(p, y)
            yollar.append(y)
        tmp = cikti.with_suffix(".part")
        with wave.open(str(tmp), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            ara = b"\x00" * (int(SR * GAP_SEC) * 2)
            for i, y in enumerate(yollar):
                if i:
                    w.writeframes(ara)
                with wave.open(str(y), "rb") as r:
                    w.writeframes(r.readframes(r.getnframes()))
        tmp.replace(cikti)
        return cikti
