"""Kalem yolu motoru: plan → sayısal denetim → kutu hizalama → ses → paralel bölüm render → birleştirme +
MP4 bölümleri.
Her başarısızlıkta KalemYok fırlatılır; çağıran mevcut Manim şablon yoluna düşer."""
import hashlib
import json
import logging
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from server import kalem
from server.engines import sandbox
from server.kalem import dogrula, plan as plan_mod, satirlar
from server.schemas import Solution
from server.tts import synthesize
from server.utils import zaman
from server.utils.ffmpeg import add_chapters, audio_duration, finalize_mp4, has_audio, run

log = logging.getLogger(__name__)
HERE = Path(__file__).parent
FONT = HERE / "fonts" / "Caveat.ttf"
RENDER_PAYI = 45     # sn; bir tam paralel render için ayrılan süre


class KalemYok(Exception):
    """Kalem yolu bu iş için kullanılamaz (sebep mesajda); şablon yoluna düşülür."""


def _kalan(son: float) -> float:
    return son - time.monotonic()


def _plan_hazirla(solution: Solution, son: float) -> dict:
    with zaman.olc("kalem_plan"):
        plan = kalem.bekle("plan", _kalan(son) - RENDER_PAYI - 30)
    if plan is None:
        raise KalemYok("plan yok/uygun değil")
    uyum = dogrula.cevap_uyumu(plan["cevap"], solution.final_answer)
    zaman.RAPOR["kalem_uyum"] = uyum
    if uyum is False and solution.verification.verified:
        raise KalemYok(f"cevap SymPy ile doğrulanan çözümle uyuşmuyor: {plan['cevap']!r} / {solution.final_answer!r}")
    hatalar = dogrula.sayisal_hatalar(plan)
    if hatalar:
        log.warning("kalem planında sayısal hata: %s", hatalar)
        if _kalan(son) < RENDER_PAYI + 60:
            raise KalemYok("sayısal hata, onarıma süre yok")
        with zaman.olc("kalem_onarim"):
            plan = plan_mod.onar(kalem.gorsel(), plan, hatalar)
        if plan is None or dogrula.sayisal_hatalar(plan):
            raise KalemYok("sayısal hata onarılamadı")
        uyum = dogrula.cevap_uyumu(plan["cevap"], solution.final_answer)
        if uyum is False and solution.verification.verified:
            raise KalemYok("onarılan plan doğrulanan çözümle uyuşmuyor")
    # iki bağımsız çözüm aynı cevabı verdiyse ya da SymPy doğruladıysa "doğrulandı" sayılır
    plan["_dogrulandi"] = bool(solution.verification.verified or uyum is True)
    return plan


def _sesler(plan: dict, workdir: Path) -> None:
    ses = workdir / "ses"
    ses.mkdir(exist_ok=True)
    with zaman.olc("tts"):
        for oge, alan in [(a, "anlatim") for a in plan["adimlar"]] + [(plan, "cevap_anlatim")]:
            ad = hashlib.sha1(oge[alan].encode("utf-8")).hexdigest()[:16] + ".wav"
            shutil.copyfile(synthesize(oge[alan]), ses / ad)
            oge["ses" if alan == "anlatim" else "cevap_ses"] = f"ses/{ad}"


def _render(workdir: Path, n: int, bolumler: list[int], son: float) -> dict[int, Path]:
    """Verilen bölümleri paralel render eder; {k: mp4}. Biri bile başarısızsa KalemYok."""
    def tek(k: int):
        d = workdir / f"p{k}"
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir()
        return k, sandbox.run_manim(workdir / "sahne.py", "KalemSahnesi", d, max(1, int(_kalan(son))),
                                    extra_env={"PLAN": str(workdir / "plan.json"), "PARCA": str(k)})
    with ThreadPoolExecutor(max_workers=n) as havuz:
        sonuclar = dict(havuz.map(tek, bolumler))
    bozuk = [k for k, r in sonuclar.items() if not r.ok]
    if bozuk:
        raise KalemYok(f"bölüm {bozuk} render edilemedi: {sonuclar[bozuk[0]].stderr[-300:]}")
    return {k: r.mp4 for k, r in sonuclar.items()}


def render_kalem(solution: Solution, workdir: Path, son: float) -> Path:
    gorsel = kalem.gorsel()
    if gorsel is None or not gorsel.is_file():
        raise KalemYok("soru görseli yok")
    plan = _plan_hazirla(solution, son)
    kelimeler = kalem.bekle("satirlar", min(5, _kalan(son)))
    zaman.RAPOR["kalem_hizalanan"] = satirlar.hizala(plan, kelimeler)
    _sesler(plan, workdir)
    shutil.copyfile(gorsel, workdir / f"soru{gorsel.suffix}")
    plan["_gorsel"] = str(workdir / f"soru{gorsel.suffix}")
    plan["_font"] = str(FONT)
    shutil.copyfile(HERE / "sahne.py", workdir / "sahne.py")
    (workdir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    n = len(plan["adimlar"]) + 1
    with zaman.olc("kalem_render"):
        parcalar = _render(workdir, n, list(range(1, n + 1)), son)
    return _birlestir(plan, parcalar, n, workdir)


def _birlestir(plan: dict, parcalar: dict[int, Path], n: int, workdir: Path) -> Path:
    with zaman.olc("mux"):
        liste = workdir / "parcalar.txt"
        liste.write_text("".join(f"file '{parcalar[k]}'\n" for k in range(1, n + 1)), encoding="utf-8")
        ham = workdir / "kalem_ham.mp4"
        run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(liste), "-c", "copy", str(ham)])
        if not has_audio(ham):
            raise KalemYok("birleşik videoda ses yok")
        out = finalize_mp4(ham, workdir / "cozum.mp4")
        basliklar = [a["baslik"] or f"Adım {i}" for i, a in enumerate(plan["adimlar"], 1)] + ["Cevap"]
        bolumler, t = [], 0.0
        for k in range(1, n + 1):
            bolumler.append({"title": basliklar[k - 1], "start": round(t, 3)})
            t += audio_duration(parcalar[k])
        add_chapters(out, bolumler)
        zaman.RAPOR["bolum"] = n
    return out

