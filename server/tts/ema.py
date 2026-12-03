"""EMA Lightning TTS istemcisi. Sunucu paylaşımlı: cümle cümle, seri, önbellekli."""
import fcntl
import hashlib
import logging
import re
import time
import wave
from pathlib import Path

import httpx

from server.config import get_settings
from server.tts.base import BaseTTS
from server.utils import zaman
from server.worker.processor import JobError

log = logging.getLogger(__name__)

TTS_MSG = "Seslendirme şu an yapılamıyor, biraz sonra tekrar deneyin."
MAX_CHUNK = 200
GAP_SEC = 0.25
REQUEST_TIMEOUT = 30


def split_text(text: str) -> list[str]:
    """Cümlelere böler; ≤ MAX_CHUNK karakterlik parçalar döner."""
    parts: list[str] = []
    for sent in re.split(r"(?<=[.!?…])\s+|\n+", text.strip()):
        sent = " ".join(sent.split())
        while len(sent) > MAX_CHUNK:
            cut = sent.rfind(", ", 0, MAX_CHUNK)
            if cut < 40:
                cut = sent.rfind(" ", 0, MAX_CHUNK)
            if cut < 1:
                cut = MAX_CHUNK
            parts.append(sent[:cut + 1].strip())
            sent = sent[cut + 1:].strip()
        if sent:
            parts.append(sent)
    return parts


def _sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8")).hexdigest()


class EmaTTS(BaseTTS):
    name = "ema"

    def __init__(self):
        s = get_settings()
        self.url = s.TTS_URL.rstrip("/")
        self.speed = s.TTS_SPEED
        self.cache = s.TEMP_DIR / "tts_cache"
        self.lock_path = s.TEMP_DIR / "tts.lock"
        self.cache.mkdir(parents=True, exist_ok=True)

    def _request(self, chunk: str) -> bytes:
        last = ""
        for attempt in range(2):
            try:
                r = httpx.post(f"{self.url}/tts", json={"metin": chunk, "hiz": self.speed}, timeout=REQUEST_TIMEOUT)
                if r.status_code == 200 and r.content[:4] == b"RIFF":
                    return r.content
                last = f"HTTP {r.status_code} {r.content[:120]!r}"
            except httpx.HTTPError as e:
                last = f"{type(e).__name__}: {e}"
            log.warning("EMA TTS deneme %d başarısız: %s", attempt + 1, last)
            time.sleep(1)
        raise JobError(TTS_MSG, f"EMA TTS hata: {last} | metin={chunk[:60]!r}")

    def _chunk_wav(self, chunk: str) -> Path:
        path = self.cache / f"{_sha1(f'{self.speed}|{chunk}')}.wav"
        zaman.say("tts_cumle")
        if path.exists():
            zaman.say("tts_onbellek")
        else:
            tmp = path.with_suffix(".part")
            tmp.write_bytes(self._request(chunk))
            tmp.replace(path)
        return path

    def synthesize(self, text: str) -> Path:
        chunks = split_text(text)
        if not chunks:
            raise JobError(TTS_MSG, "boş metin")
        out = self.cache / f"m_{_sha1(f'{self.speed}|{text}')}.wav"
        if out.exists():
            zaman.say("tts_cumle", len(chunks))
            zaman.say("tts_onbellek", len(chunks))
            return out
        with open(self.lock_path, "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                wavs = [self._chunk_wav(c) for c in chunks]
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)
        self._merge(wavs, out)
        return out

    @staticmethod
    def _merge(wavs: list[Path], out: Path) -> None:
        tmp = out.with_suffix(".part")
        try:
            with wave.open(str(tmp), "wb") as w:
                for i, p in enumerate(wavs):
                    with wave.open(str(p), "rb") as r:
                        if i == 0:
                            w.setparams(r.getparams())
                            silence = b"\x00" * (int(r.getframerate() * GAP_SEC) * r.getnchannels() * r.getsampwidth())
                        elif r.getparams()[:3] != w.getparams()[:3]:
                            raise JobError(TTS_MSG, f"WAV biçimleri uyuşmuyor: {p.name}")
                        else:
                            w.writeframes(silence)
                        w.writeframes(r.readframes(r.getnframes()))
        except (wave.Error, EOFError) as e:
            raise JobError(TTS_MSG, f"WAV birleştirme hatası: {e}")
        tmp.replace(out)
