"""Bölüm başına paralel Manim render'ı ve birleştirme (şablon ve kalem yolu ortak).

Sahne PARCA=k ortam değişkeniyle yalnız k. bölümü çizer; önceki bölümleri animasyonsuz kurar. Her bölüm ayrı
süreçte (kendi alt klasöründe) render edilir, ffmpeg concat ile eklenir ve bölüm başlangıçları MP4 CHAPTER olur.
"""
import json
import logging
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from server.engines import sandbox
from server.utils.ffmpeg import add_chapters, run

log = logging.getLogger(__name__)


class BolumHatasi(Exception):
    """En az bir bölüm render edilemedi ya da birleşik çıktı bozuk."""


def render_et(sahne: Path, sinif: str, workdir: Path, bolumler: list[int], son: float,
              env: dict[str, str] | None = None) -> dict[int, Path]:
    """Verilen bölümleri paralel render eder; {k: mp4}. son: time.monotonic() bitiş sınırı."""
    def tek(k: int):
        d = workdir / f"p{k}"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        return k, sandbox.run_manim(sahne, sinif, d, max(1, int(son - time.monotonic())),
                                    extra_env={**(env or {}), "PARCA": str(k)})
    with ThreadPoolExecutor(max_workers=len(bolumler)) as havuz:
        sonuclar = dict(havuz.map(tek, bolumler))
    bozuk = [k for k, r in sonuclar.items() if not r.ok]
    if bozuk:
        raise BolumHatasi(f"bölüm {bozuk} render edilemedi: {sonuclar[bozuk[0]].stderr[-400:]}")
    return {k: r.mp4 for k, r in sonuclar.items()}


def _sure(mp4: Path, tur: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(mp4)],
                       capture_output=True, text=True, timeout=30)
    try:
        s = next(x for x in json.loads(r.stdout)["streams"] if x["codec_type"] == tur)
        return float(s["duration"])
    except (StopIteration, KeyError, ValueError) as e:
        raise BolumHatasi(f"{mp4}: {tur} akışı/süresi yok") from e


def birlestir(parcalar: dict[int, Path], basliklar: list[str], workdir: Path) -> Path:
    """1..n bölümleri sırayla ekler; bölüm başlıklarını CHAPTER olarak yazar.

    Manim bir bölümün sesini son sesin bittiği yerde keser; görüntü (bekleme, son animasyon) daha uzun sürer.
    Doğrudan concat edilirse sonraki bölümlerin sesi giderek erkene kayar (ölçüldü: 5 bölümde 2,7 sn). Bu yüzden
    her bölümün sesi görüntü süresine kadar sessizlikle doldurulup ayrı birleştirilir, sonra tek seferde paketlenir.
    """
    n = len(parcalar)
    sureler = [_sure(parcalar[k], "video") for k in range(1, n + 1)]
    sesler = []
    for k, sure in zip(range(1, n + 1), sureler):
        _sure(parcalar[k], "audio")  # sessiz bölüm bozuk sayılır
        wav = workdir / f"ses{k}.wav"
        run(["ffmpeg", "-v", "error", "-y", "-i", str(parcalar[k]), "-vn", "-ac", "2", "-ar", "48000",
             "-af", f"apad=whole_dur={sure:.6f},atrim=0:{sure:.6f}", "-c:a", "pcm_s16le", str(wav)])
        sesler.append(wav)
    vliste, sliste = workdir / "goruntu.txt", workdir / "ses.txt"
    vliste.write_text("".join(f"file '{parcalar[k]}'\n" for k in range(1, n + 1)), encoding="utf-8")
    sliste.write_text("".join(f"file '{w}'\n" for w in sesler), encoding="utf-8")
    out = workdir / "cozum.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(vliste),
         "-f", "concat", "-safe", "0", "-i", str(sliste), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
         "-c:a", "aac", "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", str(out)])
    bolumler, t = [], 0.0
    for k in range(1, n + 1):
        bolumler.append({"title": basliklar[k - 1], "start": round(t, 3)})
        t += sureler[k - 1]
    add_chapters(out, bolumler)
    return out
