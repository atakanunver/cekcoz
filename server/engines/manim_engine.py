"""Manim motoru: şablon önce, LLM yedek, o da olmazsa slayt."""
import hashlib
import json
import logging
import shutil
import time
from pathlib import Path

from server.config import get_settings
from server.engines import codegen, paralel
from server.schemas import Solution
from server.tts import synthesize
from server.utils import zaman
from server.utils.ffmpeg import add_chapters, finalize_mp4, has_audio
from server.worker.processor import JobError

log = logging.getLogger(__name__)
HERE = Path(__file__).parent
ANALYSIS_RESERVE = 60  # sn; worker JOB_TIMEOUT'ta öldürür, analiz için pay


def final_narration(solution: Solution) -> str:
    return f"Sonuç olarak cevap: {solution.final_answer}."


def voice_key(text: str) -> str:
    """voice_service.text_key ile aynı (orada manim gerektiği için burada tekrarlandı)."""
    return hashlib.sha1(" ".join(text.split()).encode("utf-8")).hexdigest()


def prepare(solution: Solution, workdir: Path) -> dict:
    """Sesleri üretir (güvenilir süreç), solution.json + güvenilir şablonu workdir'e koyar."""
    voice = workdir / "voice"
    voice.mkdir(parents=True, exist_ok=True)
    data = solution.model_dump()
    ipucu = (solution.ipucu or "").strip() or None
    data["ipucu"] = ipucu
    data["final_narration"] = final_narration(solution)
    texts = ([ipucu] if ipucu else []) + [s["narration"] for s in data["steps"]] + [data["final_narration"]]
    with zaman.olc("tts"):
        for text in texts:
            shutil.copyfile(synthesize(text), voice / f"{voice_key(text)}.wav")
    (workdir / "solution.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    for name in ("manim_template.py", "voice_service.py"):
        shutil.copyfile(HERE / name, workdir / name)
    return data


def _finish(mp4: Path, workdir: Path) -> Path:
    if not has_audio(mp4):
        raise JobError("Video üretilemedi, lütfen tekrar deneyin.", "manim çıktısında ses akışı yok")
    with zaman.olc("mux"):
        out = finalize_mp4(mp4, workdir / "cozum.mp4")
        chap = workdir / "chapters.json"
        if chap.is_file():
            chapters = json.loads(chap.read_text(encoding="utf-8"))
            add_chapters(out, chapters)
            zaman.RAPOR["bolum"] = len(chapters)
    if not chap.is_file():
        log.info("chapters.json yok: bölümsüz MP4 (istemci düz oynatır)")
    return out


def render_manim(solution: Solution, workdir: Path, budget: float | None = None) -> Path:
    """budget: toplam süre (sn); varsayılan JOB_TIMEOUT - 60. Şablon, codegen ve onarımlar aynı bütçeyi paylaşır."""
    workdir = Path(workdir)
    if budget is None:
        budget = get_settings().JOB_TIMEOUT - ANALYSIS_RESERVE
    deadline = time.monotonic() + budget
    data = prepare(solution, workdir)
    ipucu_var = bool(data.get("ipucu"))
    n = (1 if ipucu_var else 0) + len(data["steps"]) + 1  # (ipucu +) adımlar + cevap; her biri ayrı süreçte paralel render edilir
    basliklar = (["İpucu"] if ipucu_var else []) + [s["title"] for s in data["steps"]] + ["Cevap"]
    try:
        tex = get_settings().DB_PATH.parent / "tex_onbellek"  # TEMP_DIR değil: temizlik orayı siler
        tex.mkdir(exist_ok=True)
        parcalar = paralel.render_et(workdir / "manim_template.py", "CozumSahnesi", workdir,
                                     list(range(1, n + 1)), deadline, env={"TEX_ONBELLEK": str(tex)})
        with zaman.olc("mux"):
            out = paralel.birlestir(parcalar, basliklar, workdir)
            zaman.RAPOR["bolum"] = n
        zaman.RAPOR["render_yolu"] = "sablon"
        return out
    except paralel.BolumHatasi as e:
        log.warning("şablon render başarısız, LLM yedeğine geçiliyor: %s", str(e)[-500:])
    (workdir / "chapters.json").unlink(missing_ok=True)  # şablondan kalan bölümler LLM videosuna uymaz
    try:
        mp4 = codegen.build_with_llm(data, workdir, deadline)
        if mp4 is not None and has_audio(mp4):
            zaman.RAPOR["render_yolu"] = "llm"
            return _finish(mp4, workdir)
    except Exception as e:  # LLM servisi erişilemez vb.
        log.warning("codegen yolu hata verdi: %s", e)
    log.warning("UYARI: Manim render edilemedi, slayt motoruna düşülüyor")
    from server.engines.slide_engine import render_slides
    return render_slides(solution, workdir)
