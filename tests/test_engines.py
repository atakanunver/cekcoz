"""Motor testleri: ağsız (TTS ve LLM mock). Yavaş olanlar: -m "not slow" ile atlanabilir."""
import io
import json
import math
import struct
import subprocess
import time
import wave
from pathlib import Path

import pytest

from server.engines import codegen, manim_engine, sandbox, slide_engine
from server.engines.sandbox import SandboxResult
from server.schemas import Solution
from server.utils.ffmpeg import validate_mp4
from server.worker.processor import JobError

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> Solution:
    return Solution(**json.loads((FIX / f"engine_{name}.json").read_text(encoding="utf-8")))


def tone_wav_bytes(sec: float = 1.5) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        n = int(48000 * sec)
        w.writeframes(b"".join(struct.pack("<h", int(3000 * math.sin(i / 20))) for i in range(n)))
    return buf.getvalue()


@pytest.fixture
def fake_tts(env, tmp_path, monkeypatch):
    wav = tmp_path / "ton.wav"
    wav.write_bytes(tone_wav_bytes())
    monkeypatch.setattr(manim_engine, "synthesize", lambda text: wav)
    monkeypatch.setattr(slide_engine, "synthesize", lambda text: wav)
    return wav


def _ses_baslangiclari(mp4) -> list[float]:
    import re
    r = subprocess.run(["ffmpeg", "-i", str(mp4), "-af", "silencedetect=n=-40dB:d=0.3", "-f", "null", "-"],
                       capture_output=True, text=True)
    sure = float(re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr).group(3)) + \
        60 * float(re.search(r"Duration: (\d+):(\d+)", r.stderr).group(2))
    # dosya sonundaki sessizliğin "bitişi" ses başlangıcı değildir
    return [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r.stderr) if float(x) < sure - 0.2]


def assert_ses_senkron(paralel_mp4, tek_mp4) -> None:
    """Paralel birleştirilen videonun sesi, aynı sahnenin tek süreçte render edilmiş hâliyle aynı anlarda
    başlamalı (sahte TTS sürekli ton: sessizliğin bittiği anlar karşılaştırılır) ve görüntüyle aynı uzunlukta olmalı."""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json",
                        str(paralel_mp4)], capture_output=True, text=True)
    sure = {s["codec_type"]: float(s["duration"]) for s in json.loads(r.stdout)["streams"] if "duration" in s}
    assert abs(sure["audio"] - sure["video"]) < 0.15, sure
    p, t = _ses_baslangiclari(paralel_mp4), _ses_baslangiclari(tek_mp4)
    assert len(p) == len(t) and all(abs(a - b) < 0.12 for a, b in zip(p, t)), f"paralel {p} / tek süreç {t}"


def _chapters(path) -> list[float]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(path)],
                       capture_output=True, text=True)
    return [float(c["start_time"]) for c in json.loads(r.stdout)["chapters"]]


def test_slayt_tarih(fake_tts, tmp_path):
    out = slide_engine.render_slides(load("tarih"), tmp_path / "w")
    assert validate_mp4(out)["duration"] > 4
    ch = _chapters(out)
    assert len(ch) == len(load("tarih").steps) + 1 and ch == sorted(ch) and ch[0] == 0
    assert abs(ch[1] - (1.5 + 1.5)) < 0.05  # ses 1,5 sn + 1,5 sn bekleme


def test_slayt_soru_gorseli_sag_yarida(fake_tts, tmp_path):
    from PIL import Image
    w = tmp_path / "w"
    w.mkdir()
    Image.new("RGB", (700, 1000), "#FF0000").save(w / "soru.jpg")  # dikey: yükseklik SAFE_H ile sınırlı
    slide_engine.render_slides(load("tarih"), w)
    kart = Image.open(w / "cards" / "card_0.png")
    kirmizi = [y for y in range(slide_engine.H) if kart.getpixel((1400, y))[0] > 240 and kart.getpixel((1400, y))[1] < 15]
    assert kirmizi and min(kirmizi) < 60 and max(kirmizi) < slide_engine.SAFE_H  # üstten başlar, alt bant boş
    assert max(kirmizi) - min(kirmizi) > slide_engine.SAFE_H * 0.85  # sağ yarıda büyük
    assert not any(kart.getpixel((x, 300))[0] > 240 and kart.getpixel((x, 300))[1] < 15 for x in range(960))  # sol yarıda yok


def _sari_x(kart, y0, y1):
    """Kartta (y0..y1 bandında) sarı (ACCENT) piksellerin x'leri."""
    return [x for y in range(y0, y1, 2) for x in range(0, kart.width, 2) if kart.getpixel((x, y)) == (255, 214, 10)]


def test_slayt_uzun_baslik_sol_sutunda_kalir_soruya_tasmaz(fake_tts, tmp_path):
    """Öğretmen geri bildirimi (2026-12-09): "1/4 Şıkların Değerlendirilmesi" soru görselinin üstüne taşıyordu."""
    from PIL import Image
    w = tmp_path / "w"
    w.mkdir()
    Image.new("RGB", (700, 1000), "#FF0000").save(w / "soru.jpg")  # dikey görsel: sağ yarı
    sol = load("tarih")
    sol.steps[0].title = "Şıkların Değerlendirilmesi ve Doğru Seçeneğin Belirlenmesi"
    slide_engine.render_slides(sol, w)
    kart = Image.open(w / "cards" / "card_0.png")
    sari = _sari_x(kart, 120, 400)
    assert sari and max(sari) < slide_engine.W // 2  # başlık sol yarıda
    assert kart.getpixel((1400, 200))[0] > 240 and kart.getpixel((1400, 200))[1] < 15  # soru görseli örtülmedi


def test_slayt_siklar_alt_alta(fake_tts, tmp_path):
    """" | " ile birleştirilmiş şıklar her biri ayrı satıra yazılır."""
    from PIL import Image, ImageDraw
    sol = load("tarih")
    sol.steps[1].explanation = "A) competition: rekabet | B) approximation: yaklaşık değer | C) installation: kurulum"
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    satirlar = slide_engine.wrap(d, slide_engine.satirlara_bol(sol.steps[1].explanation), slide_engine._font(False, 50), 1600)
    assert satirlar == ["A) competition: rekabet", "B) approximation: yaklaşık değer", "C) installation: kurulum"]


def test_slayt_genis_soru_ustte_tam_genislikte(fake_tts, tmp_path):
    """Geniş/kısa soru görseli (İngilizce kelime sorusu) sağ yarıda küçük kalmaz: üstte tam genişlik, çözüm altta."""
    from PIL import Image
    w = tmp_path / "w"
    w.mkdir()
    Image.new("RGB", (1200, 300), "#FF0000").save(w / "soru.jpg")
    slide_engine.render_slides(load("tarih"), w)
    kart = Image.open(w / "cards" / "card_0.png")
    kirmizi_x = [x for x in range(0, kart.width, 4) if kart.getpixel((x, 250))[0] > 240 and kart.getpixel((x, 250))[1] < 15]
    assert kirmizi_x and min(kirmizi_x) < 400 and max(kirmizi_x) > 1500  # tam genişliğe yakın
    sari = [y for y in range(0, slide_engine.SAFE_H, 2) for x in range(100, 900, 4) if kart.getpixel((x, y)) == (255, 214, 10)]
    assert sari and min(sari) > 400  # başlık görselin altında


def test_slayt_soru_gorseli_yoksa_eski_duzen(fake_tts, tmp_path):
    slide_engine.render_slides(load("tarih"), tmp_path / "w")
    from PIL import Image
    assert Image.open(tmp_path / "w" / "cards" / "card_0.png").getpixel((1850, 100)) == (10, 17, 40)


@pytest.mark.slow
def test_manim_sablon_soru_gorselli(fake_tts, tmp_path):
    import shutil
    from server.engines import render
    w = tmp_path / "w"
    w.mkdir()
    shutil.copyfile(FIX / "denklem.png", w / "soru.jpg")  # uzantı önemsiz; Pillow içeriğe bakar
    out = render(load("matematik"), w)
    assert validate_mp4(out)["duration"] > 5


@pytest.mark.slow
def test_manim_sablon_matematik(fake_tts, tmp_path):
    from server.engines import render
    out = render(load("matematik"), tmp_path / "w")
    assert validate_mp4(out)["duration"] > 5
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height,codec_name",
                        "-of", "csv=p=0", str(out)], capture_output=True, text=True)
    assert r.stdout.strip() == "h264,1280,720"
    ch = _chapters(out)
    assert len(ch) == len(load("matematik").steps) + 1 and ch == sorted(ch)


@pytest.mark.slow
def test_manim_sablon_paralel_bolumler_dikissiz_ve_ses_senkron(fake_tts, tmp_path, monkeypatch):
    """Her bölüm ayrı süreçte çizilir; ses görüntüyle hizalı, bölüm geçişinde kare sıçramaz."""
    import numpy as np
    from PIL import Image
    calisan = []
    gercek = sandbox.run_manim
    monkeypatch.setattr(sandbox, "run_manim",
                        lambda *a, **k: calisan.append((k.get("extra_env") or {}).get("PARCA")) or gercek(*a, **k))
    sol = load("matematik")
    out = manim_engine.render_manim(sol, tmp_path / "w")
    n = len(sol.steps) + 1
    assert sorted(calisan, key=int) == [str(k) for k in range(1, n + 1)]
    ref = gercek(tmp_path / "w" / "manim_template.py", "CozumSahnesi", tmp_path / "w", 200)
    assert ref.ok
    assert_ses_senkron(out, ref.mp4)
    for k in range(1, n):
        a = next((tmp_path / "w" / f"p{k}").rglob("out.mp4"))
        b = next((tmp_path / "w" / f"p{k + 1}").rglob("out.mp4"))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-sseof", "-0.05", "-i", str(a), "-frames:v", "1", str(tmp_path / "s.png")])
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(b), "-frames:v", "1", str(tmp_path / "i.png")])
        x = np.asarray(Image.open(tmp_path / "s.png").convert("L"), dtype=int)
        y = np.asarray(Image.open(tmp_path / "i.png").convert("L"), dtype=int)
        assert (np.abs(x - y) > 40).mean() < 0.01, f"bölüm {k}->{k + 1} geçişinde kare farkı"
    assert validate_mp4(out)["duration"] > 5


@pytest.mark.parametrize("src", [
    "import os\nclass CozumSahnesi: pass",
    "open('x')\nclass CozumSahnesi: pass",
    "__import__('os')\nclass CozumSahnesi: pass",
    "x = ().__class__\nclass CozumSahnesi: pass",
    "from subprocess import run\nclass CozumSahnesi: pass",
    "getattr(1, 'a')\nclass CozumSahnesi: pass",
])
def test_check_code_reddeder(src):
    assert codegen.check_code(src)


GOOD = """from manim import *
from manim_voiceover import VoiceoverScene
from voice_service import PrecomputedService
import math


class CozumSahnesi(VoiceoverScene):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)

    def construct(self):
        self.set_speech_service(PrecomputedService(voice_dir='voice'))
        with self.voiceover(text=%(t)r) as tracker:
            self.play(Write(Text(%(t)r, font='DejaVu Sans', font_size=30)), run_time=1)
"""


def test_check_code_kabul():
    assert codegen.check_code(GOOD % {"t": "Merhaba."}) == []


def test_sandbox_timeout(tmp_path):
    scene = tmp_path / "loop.py"
    scene.write_text("from manim import *\nclass S(Scene):\n    def construct(self):\n        while True:\n            pass\n")
    res = sandbox.run_manim(scene, "S", tmp_path, timeout=15)
    assert res.timed_out and not res.ok
    assert subprocess.run(["pgrep", "-f", str(tmp_path)], capture_output=True).returncode == 1


def _fail(*a, **k):
    return SandboxResult(False, None, "", "NameError: boom")


def test_codegen_en_fazla_iki_onarim(env, tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(codegen, "_chat", lambda m, t=0: calls.append(m) or "```python\n" + GOOD % {"t": "x"} + "```")
    monkeypatch.setattr(sandbox, "run_manim", _fail)
    assert codegen.build_with_llm({"steps": []}, tmp_path, deadline=time.monotonic() + 600) is None
    assert len(calls) == 3  # ilk üretim + 2 onarım
    assert "NameError: boom" in calls[1][0]["content"] and "0.22.1" in calls[1][0]["content"]


def test_codegen_ilk_model_429_ikinciye_gecer(env, monkeypatch):
    sent = []

    class R:
        def __init__(self, code, text=""):
            self.status_code, self._t = code, text

        def json(self):
            return {"choices": [{"message": {"content": self._t}}]}

    def post(url, headers, timeout, json):
        sent.append((url, headers, timeout, json))
        return R(429) if len(sent) == 1 else R(200, "kod")

    monkeypatch.setattr(codegen.httpx, "post", post)
    monkeypatch.setenv("LLM_BASE_URL", "http://proxy.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "gizli")
    from server.config import get_settings
    get_settings.cache_clear()
    assert codegen._chat([{"role": "user", "content": "a"}], timeout=30) == "kod"
    assert [x[3]["model"] for x in sent] == ["claude-sonnet-5-5", "gpt-6-luna"]
    assert sent[0][0] == "http://proxy.test/v1/chat/completions"
    assert sent[0][1] == {"Authorization": "Bearer gizli"} and sent[0][2] == 30
    assert sent[0][3]["temperature"] == 0.2 and sent[0][3]["max_tokens"] == 8000
    assert codegen.LAST_MODEL == "gpt-6-luna"


def test_codegen_tum_modeller_duserse_hata(env, monkeypatch):
    class R:
        status_code = 503

    monkeypatch.setattr(codegen.httpx, "post", lambda *a, **k: R())
    with pytest.raises(RuntimeError):
        codegen._chat([{"role": "user", "content": "a"}])


@pytest.mark.slow
def test_sablon_bozuk_codegen_onarir(fake_tts, tmp_path, monkeypatch):
    sol = load("matematik")
    real = sandbox.run_manim
    n = {"run": 0}

    def run(scene, name, workdir, timeout, extra_env=None):
        if extra_env and "PARCA" in extra_env:  # şablonun paralel bölümleri: hepsi bozuk
            return _fail()
        n["run"] += 1
        return real(scene, name, workdir, timeout)

    text = sol.steps[0].narration
    answers = iter(["```python\n" + GOOD % {"t": text} + "\nundefined_name\n```", "```python\n" + GOOD % {"t": text} + "```"])
    # 1. yanıt: construct içinde değil, modül sonunda NameError -> render başarısız; 2. yanıt düzgün
    monkeypatch.setattr(sandbox, "run_manim", run)
    monkeypatch.setattr(codegen, "_chat", lambda m, t=0: next(answers))
    out = manim_engine.render_manim(sol, tmp_path / "w")
    assert validate_mp4(out)["duration"] > 1
    assert n["run"] == 2  # bozuk kod + onarılmış kod


def test_hepsi_basarisiz_slayta_duser(fake_tts, tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "run_manim", _fail)
    monkeypatch.setattr(codegen, "_chat", lambda m, t=0: (_ for _ in ()).throw(RuntimeError("llm yok")))
    out = manim_engine.render_manim(load("matematik"), tmp_path / "w")
    assert validate_mp4(out)


def test_tts_onbellek_ve_kilit(env, monkeypatch):
    from server.tts import ema, get_tts
    calls = []

    class R:
        status_code = 200
        content = tone_wav_bytes(0.5)

    monkeypatch.setattr(ema.httpx, "post", lambda url, json, timeout: calls.append((url, json, timeout)) or R())
    tts = get_tts()
    text = "Birinci cümle. İkinci cümle burada! Üçüncü?"
    p1 = tts.synthesize(text)
    assert len(calls) == 3 and calls[0][1] == {"metin": "Birinci cümle.", "hiz": 0.85} and calls[0][2] == 30
    assert calls[0][0].endswith("/tts")
    p2 = tts.synthesize(text)
    tts.synthesize("Birinci cümle.")
    assert len(calls) == 3 and p1 == p2  # tekrar istenmedi
    assert (tts.cache.parent / "tts.lock").exists()
    with wave.open(str(p1)) as w:
        assert abs(w.getnframes() / w.getframerate() - (3 * 0.5 + 2 * 0.25)) < 0.01


def test_tts_hata_ve_bilinmeyen_motor(env, monkeypatch):
    from server.tts import ema, get_tts
    monkeypatch.setattr(ema.time, "sleep", lambda s: None)
    n = []

    class R:
        status_code = 500
        content = b"hata"

    monkeypatch.setattr(ema.httpx, "post", lambda *a, **k: n.append(1) or R())
    with pytest.raises(JobError) as e:
        get_tts().synthesize("Merhaba dünya.")
    assert e.value.message.startswith("Seslendirme") and len(n) == 2  # 1 deneme + 1 yeniden
    monkeypatch.setenv("TTS_ENGINE", "yok")
    from server.config import get_settings
    get_settings.cache_clear()
    with pytest.raises(ValueError):
        get_tts()


def test_split_text_uzun_cumle():
    from server.tts.ema import split_text
    parts = split_text("kelime " * 100 + "bitti.")
    assert all(len(p) <= 200 for p in parts) and len(parts) >= 3


def test_butce_dusukse_codegen_atlanir(fake_tts, tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(sandbox, "run_manim", lambda *a, **k: seen.append(a[3]) or _fail())
    monkeypatch.setattr(codegen, "_chat", lambda *a, **k: pytest.fail("codegen çağrılmamalıydı"))
    out = manim_engine.render_manim(load("matematik"), tmp_path / "w", budget=10)
    # yalnız şablonun paralel bölümleri denendi (bütçe içinde), sonra slayt
    assert validate_mp4(out) and len(seen) == len(load("matematik").steps) + 1 and max(seen) <= 10


def test_tts_onbellek_anahtari_hizi_icerir(env, monkeypatch):
    from server.config import get_settings
    from server.tts import ema, get_tts
    calls = []

    class R:
        status_code = 200
        content = tone_wav_bytes(0.3)

    monkeypatch.setattr(ema.httpx, "post", lambda url, json, timeout: calls.append(json["hiz"]) or R())
    get_tts().synthesize("Aynı metin.")
    monkeypatch.setenv("TTS_SPEED", "1.0")
    get_settings.cache_clear()
    get_tts().synthesize("Aynı metin.")
    assert calls == [0.85, 1.0]  # hız değişince eski sesler yeniden kullanılmaz


def _lavfi_mp4(path, size):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={size}:r=25:d=2",
                    "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True, capture_output=True)


@pytest.mark.parametrize("size", ["1280x720", "1920x1080"])
def test_validate_mp4_720p_ve_1080p(tmp_path, size):
    p = tmp_path / "v.mp4"
    _lavfi_mp4(p, size)
    assert validate_mp4(p)["duration"] > 1


def test_validate_mp4_baska_cozunurluk_reddedilir(tmp_path):
    p = tmp_path / "v.mp4"
    _lavfi_mp4(p, "640x360")
    with pytest.raises(JobError):
        validate_mp4(p)


@pytest.mark.slow
def test_formul_onbellegi_paylasilir(fake_tts, tmp_path, monkeypatch):
    """İlk iş formül SVG'lerini ortak önbelleğe koyar; ikinci iş LaTeX derlemeden onları kullanır."""
    from server.config import get_settings
    tex = get_settings().DB_PATH.parent / "tex_onbellek"
    manim_engine.render_manim(load("matematik"), tmp_path / "w1")
    svgler = sorted(p.name for p in tex.glob("*.svg"))
    assert svgler and not list(tex.glob(".*"))  # yarım (geçici) dosya kalmadı
    derlenen = []
    gercek = sandbox.run_manim
    monkeypatch.setattr(sandbox, "run_manim", lambda *a, **k: derlenen.append(a[2]) or gercek(*a, **k))
    out = manim_engine.render_manim(load("matematik"), tmp_path / "w2")
    assert sorted(p.name for p in tex.glob("*.svg")) == svgler
    assert not any(list(Path(d).rglob("*.dvi")) + list(Path(d).rglob("Tex/*.svg")) for d in derlenen)  # hiç derleme yok
    assert validate_mp4(out)["duration"] > 5
