"""Manim alt sürecinde kullanılır: önceden üretilmiş sesleri bulur, ağ kullanmaz (alt süreç ağdan yalıtılmış DEĞİLDİR; yalnız temiz env + rlimit vardır)."""
import hashlib
import shutil
from pathlib import Path

from manim_voiceover.helper import remove_bookmarks
from manim_voiceover.services.base import SpeechService


def text_key(text: str) -> str:
    """Seslendirme metninin dosya anahtarı (SpeechService'in yaptığı boşluk normalizasyonu dahil)."""
    return hashlib.sha1(remove_bookmarks(" ".join(text.split())).encode("utf-8")).hexdigest()


class PrecomputedService(SpeechService):
    def __init__(self, voice_dir="voice", **kwargs):
        SpeechService.__init__(self, **kwargs)
        self.voice_dir = Path(voice_dir)

    def generate_from_text(self, text, cache_dir=None, path=None, **kwargs):
        cache_dir = Path(cache_dir if cache_dir is not None else self.cache_dir)
        input_text = remove_bookmarks(text)
        key = text_key(text)
        src = self.voice_dir / f"{key}.wav"
        if not src.is_file():
            raise FileNotFoundError(f"Önceden üretilmiş ses bulunamadı: {src} (metin: {input_text[:80]!r})")
        name = f"{key}.wav"
        shutil.copyfile(src, cache_dir / name)
        return {
            "input_text": text,
            "input_data": {"input_text": input_text, "service": "precomputed"},
            "original_audio": name,
        }
