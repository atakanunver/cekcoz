"""Güvenilir Manim sahne şablonu. solution.json'u ÇALIŞMA ANINDA okur (koda gömülmez).
Stil: koyu lacivert zemin, beyaz metin, sarı vurgu.
PARCA=k ortamda verilirse yalnız k. bölüm (1..adım sayısı, son bölüm = cevap) çizilir; öncekiler kare
yazılmadan kurulur. Bölümler ayrı süreçlerde paralel render edilip motor tarafından birleştirilir."""
import json
import os
import re
import shutil
import textwrap
from pathlib import Path

import numpy as np
import sympy as sp
from manim import *  # noqa: F403
from manim_voiceover import VoiceoverScene
from sympy.parsing.sympy_parser import (convert_xor, implicit_multiplication_application, parse_expr,
                                        standard_transformations)
from voice_service import PrecomputedService

PARCA = int(os.environ.get("PARCA", "0"))


def tex_onbellegi_kur() -> None:
    """TEX_ONBELLEK verilmişse formül SVG'leri bölüm süreçleri ve işler arasında paylaşılır. Derleme her süreçte
    kendi tex klasöründe yapılır (aynı anda derleyen süreçler çakışmasın); hazır SVG ortak klasöre atomik
    (os.replace) konur, böylece yarım dosya okunmaz. Anahtar Manim'in kendi tex özeti (şablon değişince geçersiz)."""
    ortak = os.environ.get("TEX_ONBELLEK")
    if not ortak:
        return
    from manim.mobject.text import tex_mobject
    from manim.utils import tex_file_writing as tfw
    asil = tfw.tex_to_svg_file

    def onbellekli(expression, environment=None, tex_template=None):
        sablon = tex_template or config["tex_template"]
        hazir = Path(ortak) / tfw.generate_tex_file(expression, environment, sablon).with_suffix(".svg").name
        if hazir.exists():
            return hazir
        svg = asil(expression, environment, sablon)
        gecici = hazir.with_name(f".{hazir.name}.{os.getpid()}")
        shutil.copyfile(svg, gecici)
        os.replace(gecici, hazir)
        return svg
    tex_mobject.tex_to_svg_file = onbellekli


tex_onbellegi_kur()

BG = "#0A1128"
FG = WHITE
ACCENT = "#FFD60A"
FONT = "DejaVu Sans"
MAX_W = 12.6
FLOOR = -2.3  # alttaki 220 px (1.63 birim) istemci düğmelerine ayrılmış: içerik y < FLOOR'a inmez
SORU_KENAR = 0.3  # soru görseli sağ yarıda; kenar boşluğu (birim)
CX = 0.0  # içerik sütununun merkez x'i; soru görseli varsa sol yarının merkezine kayar, MAX_W daralır
FULL_W = 12.6  # taşma sınırı: tam çerçeve genişliği (kenar boşluklarıyla); soru görseli varsa MAX_W'den geniş
TOP = 0.5  # başlığın üst kenar boşluğu; soru görseli varsa "doğrulanmadı" notuna yer açmak için artar


def place_below(extra, ref):
    """Açıklamayı ref'in hemen altına koyar; FLOOR'u aşarsa küçültür."""
    avail = max(ref.get_bottom()[1] - 0.35 - FLOOR, 0.5)
    fit(extra, max_h=avail)
    return extra.next_to(ref, DOWN, buff=0.35).set_x(CX)  # ref taşıp sola hizalandıysa açıklama yine sol sütunda kalır


def fit(mob, max_w=None, max_h=None):
    max_w = max_w or MAX_W
    if mob.width > max_w:
        mob.scale_to_fit_width(max_w)
    if max_h and mob.height > max_h:
        mob.scale_to_fit_height(max_h)
    return mob


def wrapped(text, size, color=FG, width=46):
    width = int(width * MAX_W / 12.6)  # soru görseli varsa sütun daraldığı için satırlar da kısalır
    return Text(textwrap.fill(text, width), font=FONT, font_size=size, color=color, line_spacing=0.9)


def make_math(tex, size=72):
    try:
        return fit(MathTex(tex, font_size=size, color=FG), max_w=FULL_W, max_h=2.6)
    except Exception:
        return fit(wrapped(tex, 44, width=40), max_h=2.6)


def yerlestir(mob, y=None):
    """Sütuna sığıyorsa sütun merkezinde; sığmıyorsa sola hizalı (sağa, soru görselinin üstüne taşar) ve
    arkasına koyu yarı saydam kutu döner (yoksa None). y verilmişse dikey merkez."""
    mob.set_z_index(10)
    mob.move_to(RIGHT * CX)
    if y is not None:
        mob.set_y(y)
    if mob.width <= MAX_W + 1e-3:
        return None
    mob.align_to(np.array([CX - MAX_W / 2, 0, 0]), LEFT)
    bg = Rectangle(width=mob.width + 0.3, height=mob.height + 0.2, stroke_width=0, fill_color=BG, fill_opacity=0.85)
    bg.move_to(mob).set_z_index(5)
    return bg


def to_expr(tex):
    """LaTeX -> sympy ifadesi (f(x)); çıkaramazsa None."""
    s = tex.replace("\\left", "").replace("\\right", "").replace("\\cdot", "*").replace("\\times", "*")
    for _ in range(3):
        s = re.sub(r"\\frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", s)
        s = re.sub(r"\\sqrt\{([^{}]*)\}", r"sqrt(\1)", s)
    s = s.replace("{", "(").replace("}", ")").replace("\\", "")
    if not re.fullmatch(r"[0-9a-zA-Z+\-*/^().,=\s]*", s) or "=" not in s and not s.strip():
        return None
    if s.count("=") > 1:
        s = s.split("=")[0] + "=" + s.split("=")[1]
    x = sp.Symbol("x")
    tr = standard_transformations + (implicit_multiplication_application, convert_xor)
    try:
        if "=" in s:
            lhs, rhs = (parse_expr(p, {"x": x}, transformations=tr) for p in s.split("="))
            lname = s.split("=")[0].strip().replace(" ", "")
            f = rhs if lname in ("y", "f(x)") else lhs - rhs
        else:
            f = parse_expr(s, {"x": x}, transformations=tr)
        if f.free_symbols - {x}:
            return None
        return f
    except Exception:
        return None


def items_of(step):
    src = step["math"] or step["explanation"]
    parts = [p.strip() for p in re.split(r"[\n;]+", src) if p.strip()]
    if len(parts) < 2:
        parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", src) if p.strip()]
    return parts


def soru_ekle(scene):
    """workdir/soru.jpg varsa sağ yarıya (üstten FLOOR'a kadar) sığdırır; çözüm sol yarıya daralır."""
    global MAX_W, CX, TOP, FULL_W
    path = Path(__file__).parent / "soru.jpg"
    if not path.is_file():
        return
    half = config.frame_width / 2
    try:
        img = ImageMobject(str(path))
        box_w, box_h = half - 2 * SORU_KENAR, config.frame_height / 2 - SORU_KENAR - FLOOR
        img.scale(min(box_w / img.width, box_h / img.height))
        img.move_to(RIGHT * (half / 2) + UP * (config.frame_height / 2 - SORU_KENAR - img.height / 2))
        frame = SurroundingRectangle(img, color=WHITE, buff=0, stroke_width=2)
    except Exception:
        return
    scene.add(img, frame)
    MAX_W = half - 2 * SORU_KENAR
    FULL_W = config.frame_width - 2 * SORU_KENAR
    CX = -half / 2
    TOP = 0.75


def atla(scene, evet: bool) -> None:
    """evet ise sonraki play/wait kare yazmadan son hâli uygular, ses eklenmez (Manim'in atlama kipi; play her
    çağrıda _original_skipping_status'a döner). Atlamadan çıkarken sahne saati sıfırlanır; yoksa ses atlanan
    süre kadar geç yerleşir (ölçüldü: 1,5 sn video + 6 sn ses)."""
    r = scene.renderer
    if r.skip_animations and not evet:
        r.time = 0
    r._original_skipping_status = evet
    r.skip_animations = evet


class CozumSahnesi(VoiceoverScene):
    def construct(self):
        data = json.loads((Path(__file__).parent / "solution.json").read_text(encoding="utf-8"))
        self.camera.background_color = BG
        self.set_speech_service(PrecomputedService(voice_dir=Path(__file__).parent / "voice"))
        steps = data["steps"]
        n = len(steps)
        notice = None
        soru_ekle(self)
        if not data["verification"]["verified"]:
            notice = Text("Doğrulanmadı — öğretmen kontrolü önerilir", font=FONT, font_size=22, color="#FFA94D")
            notice.to_corner(UL, buff=0.3 if TOP > 0.5 else 0.12)
            self.add(notice)
        title = prev = expl = title_bg = prev_bg = None
        chapters = []
        ipucu = (data.get("ipucu") or "").strip()
        ofset = 1 if ipucu else 0
        if ipucu and (not PARCA or PARCA <= 2):
            atla(self, bool(PARCA) and 1 < PARCA)
            ipucu_metin = re.sub(r"\[/?en\]", "", ipucu, flags=re.IGNORECASE).strip()
            new_title = fit(Text("İpucu", font=FONT, font_size=52, color=ACCENT), max_w=FULL_W, max_h=0.9)
            new_title.to_edge(UP, buff=TOP)
            new_title_bg = yerlestir(new_title, new_title.get_y())
            main = fit(wrapped(ipucu_metin, 44, width=48), max_h=4.3).move_to(RIGHT * CX + UP * 0.2)
            chapters.append({"title": "İpucu", "start": round(self.renderer.time, 3)})
            with self.voiceover(text=ipucu) as tracker:
                rt = min(tracker.duration * 0.6, 2.5)
                self.play(Write(new_title), *[FadeIn(b) for b in (new_title_bg,) if b is not None], run_time=min(rt, 1))
                self.play(FadeIn(main), run_time=rt)
            self.wait(1.5)
            title, prev, title_bg = new_title, main, new_title_bg
        for i, st in enumerate(steps):
            bolum = i + 1 + ofset
            if PARCA and bolum > PARCA:
                return
            if PARCA and bolum < PARCA - 1:  # bu bölümün başında görünmez (bir sonraki adım siler): kurma
                continue
            atla(self, bool(PARCA) and bolum < PARCA)
            new_title = fit(Text(f"{i + 1}/{n}  {st['title']}", font=FONT, font_size=52, color=ACCENT),
                            max_w=FULL_W, max_h=0.9)
            new_title.to_edge(UP, buff=TOP)
            new_title_bg = yerlestir(new_title, new_title.get_y())
            main_bg = None
            vtype, math = st["visual_type"], st["math"]
            main = extra = graph = None
            if vtype in ("text", "list"):
                if vtype == "list":
                    rows = [Text("• " + textwrap.fill(p, int(55 * MAX_W / 12.6)), font=FONT, font_size=40, color=FG, line_spacing=0.9)
                            for p in items_of(st)]
                    main = fit(VGroup(*rows).arrange(DOWN, aligned_edge=LEFT, buff=0.35), max_h=4.3)
                else:
                    main = fit(wrapped(math or st["explanation"], 44, width=48), max_h=4.3)
                main.move_to(RIGHT * CX + UP * 0.2)
                if math and vtype == "text":
                    fit(main, max_h=2.2).move_to(RIGHT * CX + UP * 1.2)
                    extra = place_below(wrapped(st["explanation"], 38, width=58), main)
            else:
                f = to_expr(math) if vtype == "graph" and math else None
                if math:
                    main = make_math(math, 64 if f is not None else 72)
                    fit(main, max_w=FULL_W, max_h=1.1 if f is not None else 2.0)
                    main_bg = yerlestir(main, 1.95 if f is not None else 1.2)
                    if f is not None:
                        graph = self.make_graph(f)
                    ref = VGroup(graph[0][0], graph[1]) if graph is not None else main
                    extra = place_below(wrapped(st["explanation"], 38, width=58), ref)
                else:
                    main = fit(wrapped(st["explanation"], 44, width=48), max_h=4.3).move_to(RIGHT * CX + UP * 0.2)
            chapters.append({"title": st["title"], "start": round(self.renderer.time, 3)})
            with self.voiceover(text=st["narration"]) as tracker:
                rt = min(tracker.duration * 0.6, 2.5)
                transform = (vtype in ("transform", "factorization") and isinstance(prev, MathTex)
                             and isinstance(main, MathTex))
                outs = [FadeOut(m) for m in (title, expl, title_bg, prev_bg) if m is not None]
                if prev is not None and not transform:
                    outs.append(FadeOut(prev))
                if outs:
                    self.play(*outs, run_time=0.4)
                self.play(Write(new_title), *[FadeIn(b) for b in (new_title_bg, main_bg) if b is not None],
                          run_time=min(rt, 1))
                if transform:
                    self.play(TransformMatchingTex(prev, main), run_time=rt)
                elif vtype == "list":
                    self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.3) for r in main], lag_ratio=0.4), run_time=rt)
                elif vtype == "text":
                    self.play(FadeIn(main), run_time=rt)
                else:
                    self.play(Write(main), run_time=rt)
                prev = main
                if graph is not None:
                    self.play(Create(graph[0][1]), FadeIn(graph[0][0]), run_time=rt)
                    self.play(FadeIn(graph[1]), run_time=0.5)
                    prev = VGroup(main, graph[0], graph[1])
                if extra is not None:
                    self.play(FadeIn(extra), run_time=0.5)
            self.wait(1.5)
            title, expl, title_bg, prev_bg = new_title, extra, new_title_bg, main_bg
        if PARCA and n + 1 + ofset > PARCA:  # son adımın bölümü cevabı çizmez; cevap ayrı bölüm
            return
        atla(self, False)
        chapters.append({"title": "Cevap", "start": round(self.renderer.time, 3)})
        outs = [FadeOut(m) for m in (title, expl, prev, title_bg, prev_bg) if m is not None]
        self.play(*outs, run_time=0.5)
        ans = fit(Text(data["final_answer"], font=FONT, font_size=64, color=ACCENT), max_w=MAX_W - 0.7, max_h=2.5)
        label = Text("Cevap", font=FONT, font_size=44, color=FG).next_to(ans, UP, buff=0.7)
        box = SurroundingRectangle(ans, color=ACCENT, buff=0.35, stroke_width=6)
        VGroup(label, ans, box).move_to(RIGHT * CX + UP * 0.4)
        with self.voiceover(text=data["final_narration"]) as tracker:
            self.play(FadeIn(label), Write(ans), run_time=min(tracker.duration * 0.5, 1.5))
            self.play(Create(box), run_time=0.6)
        self.wait(1.5)
        if not PARCA:  # paralel modda bölümleri motor parça sürelerinden yazar
            (Path(__file__).parent / "chapters.json").write_text(json.dumps(chapters, ensure_ascii=False), encoding="utf-8")

    def make_graph(self, f):
        """(axes+eğri, kök noktaları) ya da None."""
        try:
            x = sp.Symbol("x")
            roots = []
            try:
                roots = sorted({float(r) for r in sp.solve(f, x) if r.is_real})[:5]
            except Exception:
                pass
            fn = sp.lambdify(x, f, "numpy")
            if roots:
                pad = max(1.5, (roots[-1] - roots[0]) / 2)
                lo, hi = roots[0] - pad, roots[-1] + pad
            else:
                lo, hi = -6.0, 6.0
            for _ in range(6):  # eğri çok dikse x aralığını daralt
                ys = np.array(fn(np.linspace(lo, hi, 200)), dtype=float)
                ys = ys[np.isfinite(ys)]
                ylo, yhi = float(min(ys.min(), -1)), float(max(ys.max(), 1))
                if yhi - ylo <= 40:
                    break
                mid, half = (lo + hi) / 2, (hi - lo) / 4
                lo, hi = mid - half, mid + half
            ylo, yhi = ylo - 0.5, yhi + 0.5
            xs_step = max(1, round((hi - lo) / 8))
            ys_step = max(1, round((yhi - ylo) / 6))
            axes = Axes(x_range=[lo, hi, xs_step], y_range=[ylo, yhi, ys_step], x_length=min(8.0, MAX_W - 1.0), y_length=2.4,
                        axis_config={"color": FG}, tips=False)
            curve = axes.plot(lambda t: float(fn(t)), x_range=[lo, hi], color=ACCENT, use_smoothing=False)
            VGroup(axes, curve).move_to(RIGHT * CX + UP * 0.2)
            pts = VGroup(*[Dot(axes.c2p(r, 0), color=RED, radius=0.12) for r in roots],
                         *[Text(f"{r:g}", font=FONT, font_size=26, color=FG).next_to(axes.c2p(r, 0), DOWN, buff=0.18)
                           for r in roots])
            return (axes, curve), pts
        except Exception:
            return None
