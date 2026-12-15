"""Kalem yolu motoru: plan → sayısal denetim → kutu hizalama → ses → paralel bölüm render → birleştirme +
MP4 bölümleri.
Her başarısızlıkta KalemYok fırlatılır; çağıran mevcut Manim şablon yoluna düşer."""
import copy
import hashlib
import json
import logging
import shutil
import time
from pathlib import Path

from server import kalem
from server.config import get_settings
from server.engines import paralel
from server.kalem import dogrula, plan as plan_mod, satirlar
from server.schemas import Solution
from server.tts import synthesize
from server.utils import zaman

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
            modeller = kalem.modeller()
            plan = (plan_mod.onar(kalem.gorsel(), plan, hatalar, modeller) if modeller
                    else plan_mod.onar(kalem.gorsel(), plan, hatalar))
        if plan is None or dogrula.sayisal_hatalar(plan):
            raise KalemYok("sayısal hata onarılamadı")
        uyum = dogrula.cevap_uyumu(plan["cevap"], solution.final_answer)
        if uyum is False and solution.verification.verified:
            raise KalemYok("onarılan plan doğrulanan çözümle uyuşmuyor")
    # iki bağımsız çözüm aynı cevabı verdiyse ya da SymPy doğruladıysa "doğrulandı" sayılır; sözel derste
    # karşılaştırılamıyorsa uyarı gösterilmez (SymPy zaten doğrulayamaz), çelişiyorsa gösterilir
    sayisal = solution.subject in ("Matematik", "Fizik", "Kimya")
    plan["_dogrulandi"] = bool(solution.verification.verified or uyum is True or (uyum is None and not sayisal))
    return plan


def _plan_kaydet(jid: str, ham: dict, hizali: dict) -> None:
    """İncelenebilsin diye modelin ham planı ve hizalanmış hali (OUTPUT_DIR/<id>.plan.json; 👍/👎 alınca saklanır)."""
    try:
        (get_settings().OUTPUT_DIR / f"{jid}.plan.json").write_text(
            json.dumps({"ham": ham, "hizali": hizali}, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as e:
        log.warning("kalem planı yazılamadı: %s", e)


def _sesler(plan: dict, workdir: Path) -> None:
    ses = workdir / "ses"
    ses.mkdir(exist_ok=True)
    ogeler = []
    if plan.get("ipucu"):
        ogeler.append((plan, "ipucu", "ipucu_ses"))
    ogeler += [(a, "anlatim", "ses") for a in plan["adimlar"]] + [(plan, "cevap_anlatim", "cevap_ses")]
    with zaman.olc("tts"):
        for oge, alan, hedef in ogeler:
            ad = hashlib.sha1(oge[alan].encode("utf-8")).hexdigest()[:16] + ".wav"
            shutil.copyfile(synthesize(oge[alan]), ses / ad)
            oge[hedef] = f"ses/{ad}"


def render_kalem(solution: Solution, workdir: Path, son: float, jid: str | None = None) -> Path:
    gorsel = kalem.gorsel()
    if gorsel is None or not gorsel.is_file():
        raise KalemYok("soru görseli yok")
    plan = _plan_hazirla(solution, son)
    if not plan.get("ipucu") and solution.ipucu and solution.ipucu.strip():
        plan["ipucu"] = solution.ipucu.strip()[:240].strip()
    kelimeler = kalem.bekle("satirlar", min(5, _kalan(son)))
    ham = copy.deepcopy(plan)
    zaman.RAPOR["kalem_hizalanan"] = satirlar.hizala(plan, kelimeler)
    plan_mod.kutulari_ayikla(plan)
    _plan_kaydet(jid or workdir.name, ham, plan)
    _sesler(plan, workdir)
    shutil.copyfile(gorsel, workdir / f"soru{gorsel.suffix}")
    plan["_gorsel"] = str(workdir / f"soru{gorsel.suffix}")
    plan["_font"] = str(FONT)
    shutil.copyfile(HERE / "sahne.py", workdir / "sahne.py")
    (workdir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    ipucu_var = bool(plan.get("ipucu"))
    n = (1 if ipucu_var else 0) + len(plan["adimlar"]) + 1
    basliklar = (["İpucu"] if ipucu_var else []) + [a["baslik"] or f"Adım {i}" for i, a in enumerate(plan["adimlar"], 1)] + ["Cevap"]
    try:
        with zaman.olc("kalem_render"):
            parcalar = paralel.render_et(workdir / "sahne.py", "KalemSahnesi", workdir, list(range(1, n + 1)), son,
                                         env={"PLAN": str(workdir / "plan.json")})
        with zaman.olc("mux"):
            out = paralel.birlestir(parcalar, basliklar, workdir)
    except paralel.BolumHatasi as e:
        raise KalemYok(str(e)) from e
    zaman.RAPOR["bolum"] = n
    return out
