"""Bir işi aşama aşama işler. analyze/render enjekte edilebilir (P2/P3 gerçekleri ya da sahteler)."""
import json
import logging
import shutil
import subprocess
import time
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from server import database as db
from server.config import get_settings
from server.schemas import Solution

log = logging.getLogger(__name__)

UNREADABLE_MSG = "Soru okunamadı, lütfen soruyu ekranda büyütüp tekrar deneyin."
NOT_READY_MSG = "Çözüm servisi hazır değil."
GENERIC_MSG = "Çözüm hazırlanırken bir sorun oluştu, lütfen tekrar deneyin."
MIN_CONFIDENCE = 0.6
PROGRESS = {
    "image_analysis": 10, "classification": 25, "solution_planning": 35, "validation": 45,
    "voice_generation": 60, "video_render": 75, "final_validation": 95,
}


class JobError(Exception):
    """Öğretmene gösterilecek kısa mesaj + log/DB için teknik ayrıntı."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.message, self.detail = message, detail


class Cancelled(Exception):
    pass


@dataclass
class Context:
    analyze: Callable[[Path], Solution]
    render: Callable[[Solution, Path], Path]
    tts_engine: str


def fake_analyze(image_path: Path) -> Solution:
    return Solution(
        subject="Matematik", topic="İkinci dereceden denklem", question="x^2 - 5x + 6 = 0",
        readable=True, confidence=0.95,
        steps=[{"title": "Çarpanlara ayır", "explanation": "(x-2)(x-3)=0", "visual_type": "factorization",
                "math": "(x-2)(x-3)=0", "narration": "Denklemi çarpanlarına ayırıyoruz."}],
        final_answer="x = 2 veya x = 3",
        sympy_check={"expr": "x**2-5*x+6", "variable": "x", "expected": ["2", "3"]},
        verification={"verified": True, "method": "sympy"},
    )


def fake_render(solution: Solution, workdir: Path) -> Path:
    out = workdir / "fake.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=1920x1080:r=25:d=2",
         "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)],
        check=True, capture_output=True, timeout=60)
    return out


def _not_ready(*_a, **_k):
    raise JobError(NOT_READY_MSG, "server.ai/server.engines import edilemedi")


def build_context() -> Context:
    """Sahte uygulamalar YALNIZ CEKCOZ_FAKE=1 iken; gerçekler yoksa işler failed olur."""
    s = get_settings()
    if s.CEKCOZ_FAKE:
        return Context(fake_analyze, fake_render, "fake")
    try:
        from server.ai import analyze
        from server.engines import render
    except ImportError as e:
        log.error("server.ai/server.engines import edilemedi: %s", e)
        return Context(_not_ready, _not_ready, s.TTS_ENGINE)
    return Context(analyze, render, s.TTS_ENGINE)


def probe(path: Path) -> dict:
    """ffprobe ile süre, çözünürlük ve akış türleri."""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
         "-of", "json", str(path)], capture_output=True, text=True, timeout=30, check=True)
    data = json.loads(r.stdout)
    video = next((x for x in data["streams"] if x["codec_type"] == "video"), None)
    if video is None:
        raise JobError(GENERIC_MSG, "çıktıda video akışı yok")
    return {"duration": round(float(data["format"]["duration"]), 2),
            "resolution": f"{video['width']}x{video['height']}"}


def _stage(job_id: str, stage: str, subject: str | None = None) -> None:
    if not db.update_progress(job_id, stage, PROGRESS[stage], subject):
        raise Cancelled()


def process(job: dict, ctx: Context) -> tuple[Path, dict]:
    """Aşamaları çalıştırır; (OUTPUT_DIR/<id>.mp4, meta) döner. Hata: JobError, iptal: Cancelled."""
    s = get_settings()
    jid, started = job["id"], time.time()
    workdir = s.TEMP_DIR / jid
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        _stage(jid, "image_analysis")
        solution = ctx.analyze(Path(job["image_path"]))
        _stage(jid, "classification", solution.subject)
        _stage(jid, "solution_planning")
        _stage(jid, "validation")
        if not solution.readable or solution.confidence < MIN_CONFIDENCE:
            raise JobError(UNREADABLE_MSG, f"readable={solution.readable} confidence={solution.confidence}")
        _stage(jid, "voice_generation")
        _stage(jid, "video_render")
        tmp = ctx.render(solution, workdir)
        _stage(jid, "final_validation")
        if tmp is None or not Path(tmp).is_file() or Path(tmp).stat().st_size == 0:
            raise JobError(GENERIC_MSG, "render çıktısı yok ya da boş")
        info = probe(Path(tmp))
        out = s.OUTPUT_DIR / f"{jid}.mp4"
        shutil.move(str(tmp), out)
        meta = {
            "subject": solution.subject, "topic": solution.topic, "final_answer": solution.final_answer,
            "verified": solution.verification.verified, "duration_sec": info["duration"],
            "resolution": info["resolution"], "tts_engine": ctx.tts_engine,
            "generation_sec": round(time.time() - started, 1),
        }
        return out, meta
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def run_job(job: dict, ctx: Context) -> None:
    """process + sonucu DB'ye yazma. Asla fırlatmaz."""
    jid = job["id"]
    out: Path | None = None
    try:
        out, meta = process(job, ctx)
        if out.stat().st_size == 0:
            raise JobError(GENERIC_MSG, "çıktı boş")
        if not db.complete_job(jid, str(out), meta):
            out.unlink(missing_ok=True)  # iş bu arada iptal edilmiş
        else:
            log.info("job %s tamamlandı", jid)
    except Cancelled:
        log.info("job %s iptal edildi", jid)
    except JobError as e:
        log.warning("job %s başarısız: %s | %s", jid, e.message, e.detail)
        db.fail_job(jid, e.message, e.detail)
    except Exception:
        log.exception("job %s beklenmeyen hata", jid)
        db.fail_job(jid, GENERIC_MSG, traceback.format_exc()[-2000:])
