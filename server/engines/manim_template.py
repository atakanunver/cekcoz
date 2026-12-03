"""Güvenilir Manim sahne şablonu. solution.json'u ÇALIŞMA ANINDA okur (koda gömülmez).
Stil: koyu lacivert zemin, beyaz metin, sarı vurgu."""
import json
import re
import textwrap
from pathlib import Path

import numpy as np
import sympy as sp
from manim import *  # noqa: F403
from manim_voiceover import VoiceoverScene
from sympy.parsing.sympy_parser import (convert_xor, implicit_multiplication_application, parse_expr,
                                        standard_transformations)
from voice_service import PrecomputedService

BG = "#0A1128"
FG = WHITE
ACCENT = "#FFD60A"
FONT = "DejaVu Sans"
MAX_W = 12.6


def fit(mob, max_w=MAX_W, max_h=None):
    if mob.width > max_w:
        mob.scale_to_fit_width(max_w)
    if max_h and mob.height > max_h:
        mob.scale_to_fit_height(max_h)
    return mob


def wrapped(text, size, color=FG, width=46):
    return Text(textwrap.fill(text, width), font=FONT, font_size=size, color=color, line_spacing=0.9)


def make_math(tex, size=72):
    try:
        return fit(MathTex(tex, font_size=size, color=FG), max_h=2.6)
    except Exception:
        return fit(wrapped(tex, 44, width=40), max_h=2.6)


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


class CozumSahnesi(VoiceoverScene):
    def construct(self):
        data = json.loads((Path(__file__).parent / "solution.json").read_text(encoding="utf-8"))
        self.camera.background_color = BG
        self.set_speech_service(PrecomputedService(voice_dir=Path(__file__).parent / "voice"))
        steps = data["steps"]
        n = len(steps)
        notice = None
        if not data["verification"]["verified"]:
            notice = Text("Doğrulanmadı — öğretmen kontrolü önerilir", font=FONT, font_size=24, color="#FFA94D")
            notice.to_edge(DOWN, buff=0.12)
            self.add(notice)
        title = prev = expl = None
        for i, st in enumerate(steps):
            new_title = fit(Text(f"{i + 1}/{n}  {st['title']}", font=FONT, font_size=52, color=ACCENT), max_h=1.0)
            new_title.to_edge(UP, buff=0.35)
            vtype, math = st["visual_type"], st["math"]
            main = extra = graph = None
            if vtype in ("text", "list"):
                if vtype == "list":
                    rows = [Text("• " + textwrap.fill(p, 55), font=FONT, font_size=40, color=FG, line_spacing=0.9)
                            for p in items_of(st)]
                    main = fit(VGroup(*rows).arrange(DOWN, aligned_edge=LEFT, buff=0.35), max_h=4.6)
                else:
                    main = fit(wrapped(math or st["explanation"], 44, width=48), max_h=4.6)
                main.move_to(ORIGIN + DOWN * 0.1)
                if math and vtype == "text":
                    extra = fit(wrapped(st["explanation"], 38, width=58), max_h=1.5).to_edge(DOWN, buff=0.6)
            else:
                f = to_expr(math) if vtype == "graph" and math else None
                if math:
                    main = make_math(math, 64 if f is not None else 72)
                    main.move_to(UP * (2.0 if f is not None else 0.4))
                else:
                    main = fit(wrapped(st["explanation"], 44, width=48), max_h=4.6).move_to(ORIGIN)
                if math:
                    extra = fit(wrapped(st["explanation"], 38, width=58), max_h=1.5).to_edge(DOWN, buff=0.6)
                    if f is not None:
                        graph = self.make_graph(f)
            with self.voiceover(text=st["narration"]) as tracker:
                rt = min(tracker.duration * 0.6, 2)
                transform = (vtype in ("transform", "factorization") and isinstance(prev, MathTex)
                             and isinstance(main, MathTex))
                outs = [FadeOut(m) for m in (title, expl) if m is not None]
                if prev is not None and not transform:
                    outs.append(FadeOut(prev))
                if outs:
                    self.play(*outs, run_time=0.4)
                self.play(Write(new_title), run_time=min(rt, 1))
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
            title, expl = new_title, extra
        outs = [FadeOut(m) for m in (title, expl, prev) if m is not None]
        self.play(*outs, run_time=0.5)
        ans = fit(Text(data["final_answer"], font=FONT, font_size=64, color=ACCENT), max_h=2.5)
        label = Text("Cevap", font=FONT, font_size=44, color=FG).next_to(ans, UP, buff=0.7)
        box = SurroundingRectangle(ans, color=ACCENT, buff=0.35, stroke_width=6)
        VGroup(label, ans, box).move_to(ORIGIN)
        with self.voiceover(text=data["final_narration"]) as tracker:
            self.play(FadeIn(label), Write(ans), run_time=min(tracker.duration * 0.5, 1.5))
            self.play(Create(box), run_time=0.6)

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
            axes = Axes(x_range=[lo, hi, xs_step], y_range=[ylo, yhi, ys_step], x_length=8.5, y_length=3.0,
                        axis_config={"color": FG}, tips=False)
            curve = axes.plot(lambda t: float(fn(t)), x_range=[lo, hi], color=ACCENT, use_smoothing=False)
            VGroup(axes, curve).move_to(DOWN * 0.45)
            pts = VGroup(*[Dot(axes.c2p(r, 0), color=RED, radius=0.12) for r in roots],
                         *[Text(f"{r:g}", font=FONT, font_size=26, color=FG).next_to(axes.c2p(r, 0), DOWN, buff=0.18)
                           for r in roots])
            return (axes, curve), pts
        except Exception:
            return None
