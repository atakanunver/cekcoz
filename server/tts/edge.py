"""Edge TTS (Microsoft Edge "Sesli oku" uç noktası, `edge-tts` paketi): tr-TR-AhmetNeural. Ücretsiz ama resmî ürün değil.

Kapanma/engel/ağ hatasında `JobError`; çağıran (`server.tts.synthesize`) EMA'ya düşer. Yalnız anlatım metni dışarı gider.
MEB TLS denetimi: MEB CA paketi edge-tts'in TLS bağlamına eklenir, doğrulama kapatılmaz.
"""
import asyncio
import hashlib
import logging
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import edge_tts

from server.config import get_settings
from server.tts.base import BaseTTS
from server.tts.ema import GAP_SEC, TTS_MSG, split_text
from server.utils import ffmpeg, zaman
from server.worker.processor import JobError

log = logging.getLogger(__name__)
SES, SR = "tr-TR-AhmetNeural", 48000  # kullanıcı seçimi 2026-12-09
PARALEL = 4  # eşzamanlı Edge bağlantısı (cümleler ayrı WebSocket; Microsoft kısıtlarsa düşür)
MEB_CA = Path("/etc/ssl/meb-ca-bundle.pem")  # okul hattı TLS denetimi; edge-tts'in certifi bağlamına eklenir
_ca_eklendi = False


async def _uret(metin: str, hiz: str, hedef: Path) -> None:
    global _ca_eklendi
    if not _ca_eklendi and MEB_CA.exists():  # doğrulama kapatılmaz, yalnız MEB CA güvene eklenir
        edge_tts.communicate.SSL_CTX.load_verify_locations(cafile=str(MEB_CA))
        _ca_eklendi = True
    await edge_tts.Communicate(metin, SES, rate=hiz, receive_timeout=30).save(str(hedef))


class EdgeTTS(BaseTTS):
    name = "edge"

    def __init__(self):
        s = get_settings()
        self.hiz = s.EDGE_TTS_HIZ
        self.cache = s.TEMP_DIR / "tts_cache"
        self.cache.mkdir(parents=True, exist_ok=True)

    def _parca(self, metin: str, hedef: Path) -> None:
        ham = hedef.with_suffix(".mp3")
        try:
            asyncio.run(_uret(metin, self.hiz, ham))
            ffmpeg.run(["ffmpeg", "-y", "-v", "error", "-i", str(ham), "-ar", str(SR), "-ac", "1",
                        "-c:a", "pcm_s16le", "-f", "wav", str(hedef.with_suffix(".part"))], timeout=60)
            hedef.with_suffix(".part").replace(hedef)
        except JobError:
            raise
        except Exception as e:  # noqa: BLE001 — ağ, TLS, edge-tts protokol değişikliği
            raise JobError(TTS_MSG, f"Edge TTS hata: {type(e).__name__}: {e}")
        finally:
            ham.unlink(missing_ok=True)

    def synthesize(self, text: str) -> Path:
        parcalar = split_text(text)
        if not parcalar:
            raise JobError(TTS_MSG, "boş metin")
        anahtar = f"{SES}|{self.hiz}"
        cikti = self.cache / f"ed_{hashlib.sha1(f'{anahtar}|{text}'.encode()).hexdigest()}.wav"
        zaman.say("tts_cumle", len(parcalar))
        if cikti.exists():
            zaman.say("tts_onbellek", len(parcalar))
            return cikti
        yollar, eksik = [], {}
        for p in parcalar:
            y = self.cache / f"ed_{hashlib.sha1(f'{anahtar}|{p}'.encode()).hexdigest()}.wav"
            if y.exists():
                zaman.say("tts_onbellek")
            else:
                eksik.setdefault(y, p)  # aynı cümle iki kez geçerse bir kez üretilir
            yollar.append(y)
        if eksik:
            with ThreadPoolExecutor(max_workers=min(PARALEL, len(eksik))) as ex:
                for _ in ex.map(lambda yp: self._parca(yp[1], yp[0]), eksik.items()):
                    pass  # ilk hata JobError olarak buradan yükselir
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
