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
from server.utils import zaman
from server.utils.files import DHASH_ESIK, dhash, dhash_mesafe, jpeg_bytes

log = logging.getLogger(__name__)

UNREADABLE_MSG = "Soru okunamadı, lütfen soruyu ekranda büyütüp tekrar deneyin."
NOT_READY_MSG = "Çözüm servisi hazır değil."
GENERIC_MSG = "Çözüm hazırlanırken bir sorun oluştu, lütfen tekrar deneyin."
MIN_CONFIDENCE = 0.6
TEKRAR_PENCERE_SN = 30 * 60  # aynı tahtada bu süre içinde aynı soru tekrar gelirse sıradaki model denenir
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


def fake_analyze(image_path: Path, models: list[str] | None = None) -> Solution:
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


def _rapor(jid: str, toplam: float, hata_ad: str | None = None) -> dict:
    """Aşama satırlarını loglar; sureler sözlüğünü döndürür. hata_ad: HATA satırı ayrıca basılan aşama."""
    r = zaman.RAPOR
    sureler = {k: round(r[k], 1) for k in ("vision", "dogrulama", "tts", "render", "mux") if k in r}
    ek = {
        "vision": f" model={r.get('model')}",
        "dogrulama": f" verified={r.get('verified')} yöntem=sympy",
        "tts": f" cümle={r.get('tts_cumle', 0)} önbellek={r.get('tts_onbellek', 0)}",
        "render": f" yol={r.get('render_yolu', '?')} onarım={r.get('onarim', 0)}"
                  + (f" kalem_plan_bekleme={r['kalem_plan']:.1f} uyum={r.get('kalem_uyum')}" if "kalem_plan" in r else ""),
        "mux": f" bölüm={r.get('bolum', 0)}",
    }
    for ad, sn in sureler.items():
        if ad != hata_ad:
            log.info("job %s aşama=%s süre=%.1f%s", jid[:8], ad, sn, ek.get(ad, ""))
    sureler["toplam"] = round(toplam, 1)
    return sureler


def _tekrar_modelleri(job: dict) -> list[str] | None:
    """Son 30 dk'da aynı tahtadan benzer görselle gelen işler varsa kullanılmamış modelleri öne alan sıra döner."""
    img = Path(job["image_path"])
    try:
        h = job.get("gorsel_hash") or (dhash(img) if img.is_file() else None)
    except (OSError, ValueError):
        return None
    if not h:
        return None
    oncekiler = db.list_recent_tahta(job.get("tahta_id"), db.now_iso(-TEKRAR_PENCERE_SN), job["id"])
    eslesen = [r for r in oncekiler if r.get("gorsel_hash") and dhash_mesafe(h, r["gorsel_hash"]) <= DHASH_ESIK]
    if not eslesen:
        return None
    kullanilan = []
    for r in eslesen:
        try:
            m = json.loads(r.get("meta_json") or "{}").get("model")
        except ValueError:
            m = None
        if m:
            kullanilan.append(m)
    from server.ai.vision import model_sirala
    modeller = [m.strip() for m in get_settings().VISION_MODELS.split(",") if m.strip()]
    sirali = model_sirala(modeller, kullanilan, len(eslesen))
    if sirali:
        log.info("job %s aynı soru (%d. tekrar, önceki=%s) -> ilk model=%s",
                 job["id"][:8], len(eslesen) + 1, kullanilan, sirali[0])
    return sirali or None


def process(job: dict, ctx: Context) -> tuple[Path, dict]:
    """Aşamaları çalıştırır; (OUTPUT_DIR/<id>.mp4, meta) döner. Hata: JobError, iptal: Cancelled."""
    s = get_settings()
    jid, started = job["id"], time.time()
    workdir = s.TEMP_DIR / jid
    workdir.mkdir(parents=True, exist_ok=True)
    zaman.sifirla()
    son = "vision"
    try:
        _stage(jid, "image_analysis")
        t0 = time.monotonic()
        modeller = _tekrar_modelleri(job)
        with zaman.olc("analiz"):
            solution = ctx.analyze(Path(job["image_path"]), models=modeller) if modeller else ctx.analyze(Path(job["image_path"]))
        if "vision" not in zaman.RAPOR:  # sahte/özel analyze alt süre bildirmedi
            zaman.RAPOR["vision"] = time.monotonic() - t0
        zaman.RAPOR["verified"] = solution.verification.verified
        son = "kontrol"
        _stage(jid, "classification", solution.subject)
        _stage(jid, "solution_planning")
        _stage(jid, "validation")
        _kaydet_json(jid, solution)
        if not solution.readable or solution.confidence < MIN_CONFIDENCE:
            raise JobError(UNREADABLE_MSG, f"readable={solution.readable} confidence={solution.confidence}")
        _stage(jid, "voice_generation")
        _stage(jid, "video_render")
        son = "render"
        try:  # videoda sağ üstte görünecek soru görseli; yoksa/okunamazsa eski düzen
            (workdir / "soru.jpg").write_bytes(jpeg_bytes(Path(job["image_path"]), 800))
        except (OSError, ValueError, TypeError) as e:
            log.info("job %s soru görseli videoya eklenmeyecek: %s", jid[:8], e)
        t1 = time.monotonic()
        with zaman.olc("render_toplam"):
            tmp = ctx.render(solution, workdir)
        zaman.RAPOR["render"] = max(time.monotonic() - t1 - zaman.RAPOR.get("tts", 0) - zaman.RAPOR.get("mux", 0), 0)
        _stage(jid, "final_validation")
        if tmp is None or not Path(tmp).is_file() or Path(tmp).stat().st_size == 0:
            raise JobError(GENERIC_MSG, "render çıktısı yok ya da boş")
        son = "probe"
        with zaman.olc("probe"):
            info = probe(Path(tmp))
        out = s.OUTPUT_DIR / f"{jid}.mp4"
        shutil.move(str(tmp), out)
        sureler = _rapor(jid, time.time() - started)
        log.info("job %s aşama=toplam süre=%.1f", jid[:8], sureler["toplam"])
        meta = {
            "subject": solution.subject, "topic": solution.topic, "final_answer": solution.final_answer,
            "verified": solution.verification.verified, "duration_sec": info["duration"],
            "resolution": info["resolution"], "tts_engine": ctx.tts_engine,
            "generation_sec": round(time.time() - started, 1), "sureler": sureler,
        }
        if solution.ipucu:
            meta["ipucu"] = solution.ipucu
        if zaman.RAPOR.get("model"):
            meta["model"] = zaman.RAPOR["model"]
        if zaman.RAPOR.get("render_yolu"):
            meta["render_yolu"] = zaman.RAPOR["render_yolu"]
        return out, meta
    except Cancelled:
        raise
    except Exception as e:
        hata_ad, hata_sn = zaman.RAPOR.get("_hata", (son, time.time() - started))
        if hata_ad in ("analiz", "render_toplam"):  # alt aşama bildirmediyse genel ad
            hata_ad = {"analiz": "vision", "render_toplam": "render"}[hata_ad]
        _rapor(jid, time.time() - started, hata_ad)
        detay = (getattr(e, "detail", "") or str(e) or type(e).__name__)[:300]
        log.warning("job %s HATA aşama=%s süre=%.1f : %s", jid[:8], hata_ad, hata_sn, detay)
        raise
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _kaydet_json(jid: str, solution: Solution) -> None:
    """İncelenebilsin diye çözümün tam JSON'u (vision modeli dahil)."""
    try:
        data = solution.model_dump()
        data["model"] = zaman.RAPOR.get("model")
        (get_settings().OUTPUT_DIR / f"{jid}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:
        log.warning("job %s çözüm json'u yazılamadı: %s", jid[:8], e)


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
