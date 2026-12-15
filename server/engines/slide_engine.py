"""Slayt motoru: Pillow ile 1920x1080 kartlar + ffmpeg ile seslendirmeli MP4."""
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from server.engines.manim_engine import final_narration
from server.schemas import Solution
from server.tts import synthesize
from server.utils import zaman
from server.utils.ffmpeg import add_chapters, audio_duration, run

W, H = 1920, 1080
BG, FG, ACCENT, WARN, MUTED = "#0A1128", "#FFFFFF", "#FFD60A", "#FFA94D", "#9FB3D9"
FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
PAD = 1.5
MARGIN = 120
SAFE_H = H - 220  # alttaki 220 px istemci düğmelerine ayrılmış: içerik burayı aşmaz
SORU_KENAR = 40  # soru görseli sağ yarıda; kenar boşluğu
SORU_BOX = (W // 2 - 2 * SORU_KENAR, SAFE_H - 2 * SORU_KENAR)  # sağ yarı, üstten SAFE_H'ye kadar

_MATH_SUBS = [(r"\\left|\\right|\\,|\;|\\!", ""), (r"\\quad|\\qquad", "  "), (r"\\cdot", "·"), (r"\\times", "×"),
              (r"\\pm", "±"), (r"\\neq", "≠"), (r"\\leq?", "≤"), (r"\\geq?", "≥"), (r"\\Rightarrow", "⇒"),
              (r"\\rightarrow|\\to", "→"), (r"\\circ", "°"), (r"\\approx", "≈"), (r"\\pi", "π"),
              (r"\^\{?2\}?", "²"), (r"\^\{?3\}?", "³"), (r"\\sqrt\{([^{}]*)\}", r"√(\1)"),
              (r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"(\1)/(\2)")]


def plain_math(tex: str) -> str:
    for pat, rep in _MATH_SUBS:
        tex = re.sub(pat, rep, tex)
    return tex.replace("{", "").replace("}", "").replace("\\", "")


def _font(bold: bool, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / ("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")), size)


def wrap(draw, text: str, font, max_w: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        cur = ""
        for word in para.split():
            trial = f"{cur} {word}".strip()
            if draw.textlength(trial, font=font) <= max_w:
                cur = trial
                continue
            if cur:
                lines.append(cur)
            cur = word
            while draw.textlength(cur, font=font) > max_w and len(cur) > 1:  # boşluksuz uzun söz: karakterden kır
                k = len(cur) - 1
                while k > 1 and draw.textlength(cur[:k], font=font) > max_w:
                    k -= 1
                lines.append(cur[:k])
                cur = cur[k:]
        lines.append(cur)
    return lines


SAYISAL = {"Matematik", "Fizik", "Kimya"}  # SymPy yalnız bunlarda doğrulayabilir; sözelde uyarı gösterilmez
GENIS_ORAN = 1.6  # en/boy bundan büyük soru görseli üstte tam genişlikte, çözüm altında
UST_GORSEL_H = int(SAFE_H * 0.34)  # kalan yükseklikte 5 şık ~42 puntoyla sığsın


def soru_gorseli(path: Path) -> Image.Image | None:
    """workdir/soru.jpg (ham RGB) ya da yoksa/okunamazsa None."""
    try:
        with Image.open(path) as im:
            return im.convert("RGB")
    except (OSError, ValueError):
        return None


def _olcekle(im: Image.Image, kutu_w: int, kutu_h: int) -> Image.Image:
    k = min((kutu_w - 6) / im.width, (kutu_h - 6) / im.height)
    im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
    return ImageOps.expand(im, border=3, fill="white")


def satirlara_bol(metin: str) -> str:
    """" | " ile tek satıra dizilmiş öğeleri (şıklar, maddeler) alt alta yazılacak satırlara böler."""
    return "\n".join(p.strip() for p in re.split(r"\s*\|\s*|\n", metin) if p.strip())


def fit_block(draw, text: str, bold: bool, size: int, min_size: int, max_w: int, max_h: int, single: bool = False):
    """Sığana kadar punto küçültür; (satırlar, font, satır_yüksekliği). single: tek satır sığana kadar küçült."""
    while True:
        font = _font(bold, size)
        lines = wrap(draw, text, font, max_w)
        lh = int(size * 1.3)
        if (len(lines) * lh <= max_h and (not single or len(lines) == 1)) or size <= min_size:
            if len(lines) * lh > max_h:  # son çare: kes
                lines = lines[:max(1, max_h // lh)]
                lines[-1] = lines[-1].rstrip() + " …"
            return lines, font, lh
        size -= 2


def draw_block(draw, y: int, text: str, color: str, bold: bool, size: int, min_size: int, max_h: int,
               center: bool = False, right: int = W - MARGIN, left: int = MARGIN, single: bool = False) -> int:
    """left/right: metin sütununun sınırları (soru görseli varsa sol yarıya iner)."""
    lines, font, lh = fit_block(draw, text, bold, size, min_size, right - left, max_h, single)
    for line in lines:
        x = left + (right - left - draw.textlength(line, font=font)) / 2 if center else left
        draw.text((x, y), line, font=font, fill=color)
        y += lh
    return y


def make_card(path: Path, solution: Solution, idx: int | str | None, verified: bool, soru: Image.Image | None = None) -> None:
    """idx None -> son cevap kartı, "ipucu" -> ipucu kartı. Yerleşim: soru yoksa tam genişlik; geniş/kısa soru üstte
    tam genişlik + çözüm altında; diğerleri soru sağ yarıda, çözüm sol yarıda. Hiçbir metin soru görselinin üstüne taşmaz."""
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    n = len(solution.steps)
    left, right, ust = MARGIN, W - MARGIN, 110
    if soru is not None and soru.width / soru.height >= GENIS_ORAN:
        g = _olcekle(soru, W - 2 * MARGIN, UST_GORSEL_H)
        img.paste(g, ((W - g.width) // 2, 110))
        ust = 110 + g.height + 30
    elif soru is not None:
        g = _olcekle(soru, *SORU_BOX)
        img.paste(g, (W // 2 + (W // 2 - g.width) // 2, SORU_KENAR))
        left, right = SORU_KENAR + 20, W // 2 - SORU_KENAR
    draw_block(d, 40, f"{solution.subject} · {solution.topic}", MUTED, False, 34, 24, 50, right=right, left=left)
    d.line([(left, 100), (right, 100)], fill=MUTED, width=2)
    if not verified and solution.subject in SAYISAL:
        d.text((left, 108), "Doğrulanmadı — öğretmen kontrolü önerilir", font=_font(False, 26), fill=WARN)
        ust = max(ust, 150)
    else:
        ust = max(ust, 130)
    if idx is None:
        y = draw_block(d, ust + 40, "Cevap", FG, True, 56, 40, 80, center=True, right=right, left=left)
        draw_block(d, y + 30, satirlara_bol(solution.final_answer), ACCENT, True, 80, 36, SAFE_H - y - 50,
                   center=True, right=right, left=left)
    elif idx == "ipucu":
        ipucu_metin = re.sub(r"\[/?en\]", "", solution.ipucu or "", flags=re.IGNORECASE).strip()
        y = draw_block(d, ust, "İpucu", ACCENT, True, 56, 36, 90, right=right, left=left) + 28
        draw_block(d, y, satirlara_bol(ipucu_metin), FG, False, 48, 28, SAFE_H - y - 20, right=right, left=left)
    else:
        st = solution.steps[idx]
        y = draw_block(d, ust, f"Adım {idx + 1}/{n}", MUTED, False, 30, 30, 40, right=right, left=left)
        y = draw_block(d, y + 4, st.title, ACCENT, True, 50, 32, 140, right=right, left=left) + 24
        if st.math:
            y = draw_block(d, y, plain_math(st.math), FG, True, 64, 30, 220, right=right, left=left) + 24
        draw_block(d, y, satirlara_bol(st.explanation), FG, False, 46, 26, SAFE_H - y - 20, right=right, left=left)
    img.save(path)


def render_slides(solution: Solution, workdir: Path) -> Path:
    workdir = Path(workdir)
    cards = workdir / "cards"
    cards.mkdir(parents=True, exist_ok=True)
    ipucu = (solution.ipucu or "").strip() or None
    texts = ([ipucu] if ipucu else []) + [s.narration for s in solution.steps] + [final_narration(solution)]
    kartlar: list[int | str | None] = (["ipucu"] if ipucu else []) + list(range(len(solution.steps))) + [None]
    with zaman.olc("tts"):
        wavs = [synthesize(t) for t in texts]
    durs = [audio_duration(w) + PAD for w in wavs]
    soru = soru_gorseli(workdir / "soru.jpg")
    lines = []
    for i, (dur, tur) in enumerate(zip(durs, kartlar)):
        png = cards / f"card_{i}.png"
        make_card(png, solution, tur, solution.verification.verified, soru)
        lines += [f"file '{png}'", f"duration {dur:.3f}"]
    lines.append(f"file '{cards / f'card_{len(durs) - 1}.png'}'")  # concat demuxer: son kare
    listfile = workdir / "cards.txt"
    listfile.write_text("\n".join(lines) + "\n")
    n = len(wavs)
    inputs = [x for w in wavs for x in ("-i", str(w))]
    fc = "".join(f"[{i + 1}:a]aresample=48000,aformat=channel_layouts=mono,apad=pad_dur={PAD}[a{i}];" for i in range(n))
    fc += "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[aout]"
    out = workdir / "cozum.mp4"
    zaman.RAPOR["render_yolu"] = "slayt"
    with zaman.olc("mux"):
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listfile), *inputs,
             "-filter_complex", fc, "-map", "0:v", "-map", "[aout]",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30", "-preset", "veryfast", "-tune", "stillimage",
             "-c:a", "aac", "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", str(out)])
        titles = (["İpucu"] if ipucu else []) + [st.title for st in solution.steps] + ["Cevap"]
        starts = [sum(durs[:i]) for i in range(len(durs))]
        add_chapters(out, [{"title": t, "start": st} for t, st in zip(titles, starts)])
    zaman.RAPOR["bolum"] = len(durs)
    return out
