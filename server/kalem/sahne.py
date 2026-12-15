"""Sanal kalemle soru üzerinde çözüm sahnesi. Güvenilir şablon: plan.json'u ÇALIŞMA ANINDA okur.

Ortam: PLAN = plan.json yolu. PARCA=k verilirse yalnız k. bölüm (1..adım sayısı, son bölüm = cevap)
canlandırılır; öncekiler anında (sessiz, animasyonsuz) kurulur. Böylece her bölüm ayrı süreçte paralel
render edilip ffmpeg ile uç uca eklenir. Rastgelelik sabit tohumlu ve aynı sırayla tüketildiği için her
süreç önceki bölümleri birebir aynı kurar.
Yerleşim: soru görseli solda (soru_kutusu'na kırpılmış), sağ taraf el yazısı kâğıdı; alt bant istemci
düğmelerine ayrılmış (FLOOR).
"""
import json
import os
import re
import wave
from pathlib import Path

import numpy as np
from manim import *  # noqa: F403
from PIL import Image

PLAN = Path(os.environ["PLAN"])
PARCA = int(os.environ.get("PARCA", "0"))
EL = "Caveat"
MAVI = "#1C3FAA"     # kâğıda yazı
KIRMIZI = "#E03131"  # işaret
TURUNCU = "#F59F00"  # şekilde vurgu
GRI = "#495057"
UYARI = "#E8590C"
UST, FLOOR = 3.75, -2.3
rng = np.random.default_rng(7)


def sure(wav: Path) -> float:
    with wave.open(str(wav)) as w:
        return w.getnframes() / w.getframerate()


def titrek(noktalar, genlik=0.012):
    """Noktalara küçük el titremesi ekleyip yumuşak yol yapar."""
    p = np.array(noktalar, dtype=float)
    p[1:-1, :2] += rng.normal(0, genlik, (len(p) - 2, 2))
    return VMobject().set_points_smoothly(p)


def kalem_yap():
    uc = Dot(ORIGIN, radius=0.001, fill_opacity=0)
    govde = Polygon([0, 0, 0], [0.07, 0.24, 0], [0.07, 1.45, 0], [-0.07, 1.45, 0], [-0.07, 0.24, 0],
                    fill_color="#2B2F36", fill_opacity=1, stroke_width=0)
    sivri = Polygon([0, 0, 0], [0.07, 0.24, 0], [-0.07, 0.24, 0], fill_color="#D4A72C", fill_opacity=1, stroke_width=0)
    kapak = Rectangle(width=0.15, height=0.22, fill_color="#C92A2A", fill_opacity=1, stroke_width=0).move_to([0, 1.4, 0])
    k = VGroup(uc, govde, sivri, kapak).rotate(-35 * DEGREES, about_point=ORIGIN)
    k.set_z_index(100)
    return k


def _cakisir(a, b, pay=0.04):
    return not (a[1][0] + pay < b[0][0] or b[1][0] + pay < a[0][0] or a[0][1] < b[1][1] - pay or b[0][1] < a[1][1] - pay)


class KalemSahnesi(Scene):
    def construct(self):
        plan = json.loads(PLAN.read_text(encoding="utf-8"))
        with register_font(plan["_font"]):
            self.ciz(plan)

    def ciz(self, plan):
        self.camera.background_color = WHITE
        klasor = PLAN.parent
        self.yerlestir_gorsel(plan)
        self.kalem = kalem_yap().shift(RIGHT * 8)
        self.kagit_ust = UST - 0.1
        if not plan.get("_dogrulandi", True):
            notu = Text("Doğrulanmadı — öğretmen kontrolü önerilir", font="DejaVu Sans", font_size=18, color=UYARI)
            notu.move_to([self.kagit_sol, UST, 0], aligned_edge=UL)
            self.add(notu)
            self.kagit_ust = notu.get_bottom()[1] - 0.1
        self.kagit_y = self.kagit_ust
        self.kagit = VGroup()
        self.etiketler = []  # şekle yazılan etiketlerin kutuları (çakışma önleme)
        self.hizli = False
        self.add(self.kalem)
        parcalar = []
        if plan.get("ipucu") and plan.get("ipucu_ses"):
            ipucu_metin = re.sub(r"\[/?en\]", "", str(plan["ipucu"]), flags=re.IGNORECASE).strip()
            parcalar.append((klasor / plan["ipucu_ses"], [("baslik", "İpucu"), ("satir", ipucu_metin)]))
        for i, a in enumerate(plan["adimlar"], 1):
            isler = [("baslik", f"{i}. {a['baslik']}")] if a.get("baslik") else []
            isler += [("isaret", m) for m in a.get("isaretler", [])]
            isler += [("satir", s) for s in a.get("yazi", [])]
            parcalar.append((klasor / a["ses"], isler))
        isler = []
        if plan.get("cevap_kutusu"):
            isler.append(("isaret", {"tur": "daire", "kutu": plan["cevap_kutusu"], "kalin": True}))
        isler.append(("cevap", plan["cevap"]))
        parcalar.append((klasor / plan["cevap_ses"], isler))
        onceki = VGroup()
        for k, (wav, isler) in enumerate(parcalar, 1):
            if PARCA and k > PARCA:
                return
            self.hizli = bool(PARCA) and k < PARCA
            if len(onceki):
                self.oynat(onceki.animate.set_opacity(0.3), lambda o=onceki: o.set_opacity(0.3), 0.3)
            onceki = self.adim(wav, isler)
        self.play(self.kalem.animate.shift(RIGHT * 3 + DOWN), run_time=0.5)
        self.wait(1.5)

    def oynat(self, anim, anlik, rt):
        """Hızlı kipte (önceki bölümler) animasyon yerine son durumu anında uygular."""
        if self.hizli:
            anlik()
        else:
            self.play(anim, run_time=rt)

    # ---------- yerleşim ----------
    def yerlestir_gorsel(self, plan):
        im = Image.open(plan["_gorsel"]).convert("RGB")
        W, H = im.size
        y0, x0, y1, x1 = plan["soru_kutusu"]
        pay = 30  # model soru kutusunu bazen kelimenin ortasından kesiyor
        cx0, cy0 = max(0, (x0 - pay) / 1000 * W), max(0, (y0 - pay) / 1000 * H)
        cx1, cy1 = min(W, (x1 + pay) / 1000 * W), min(H, (y1 + pay) / 1000 * H)
        if cx1 - cx0 < 20 or cy1 - cy0 < 20:  # bozuk soru kutusu: tüm görsel
            cx0, cy0, cx1, cy1 = 0, 0, W, H
        kirp = im.crop((int(cx0), int(cy0), int(cx1), int(cy1)))
        kw, kh = kirp.size
        olcek = min(8.6 / kw, (UST - FLOOR) / kh)  # birim / piksel
        img = ImageMobject(np.array(kirp))
        img.scale_to_fit_width(kw * olcek)
        img.move_to([-config.frame_width / 2 + 0.3 + img.width / 2, UST - img.height / 2, 0])
        self.add(img)
        sol_ust = img.get_corner(UL)
        self.donustur = lambda y, x: sol_ust + np.array([(x / 1000 * W - cx0) * olcek, -(y / 1000 * H - cy0) * olcek, 0])
        self.kagit_sol = img.get_right()[0] + 0.45
        self.kagit_gen = config.frame_width / 2 - 0.65 - self.kagit_sol  # el yazısı eğik: sağda pay
        self.add(Line([self.kagit_sol - 0.22, UST, 0], [self.kagit_sol - 0.22, FLOOR, 0], color="#DEE2E6", stroke_width=2))

    def nokta(self, p):
        return self.donustur(*p)

    def kutu(self, k):
        y0, x0, y1, x1 = k
        return self.nokta([y0, x0]), self.nokta([y1, x1])  # sol-üst, sağ-alt

    def etiket_yerlestir(self, t):
        """Etiketi başka bir etiketle çakışmayana kadar çevresinde kaydırır (bulamazsa olduğu yerde)."""
        baslangic = t.get_center()
        adaylar = [ORIGIN] + [r * np.array([np.cos(a), np.sin(a), 0]) for r in (0.3, 0.55)
                              for a in np.linspace(0, 2 * PI, 8, endpoint=False)]
        for d in adaylar:
            t.move_to(baslangic + d)
            kutu = (t.get_corner(UL), t.get_corner(DR))
            if not any(_cakisir(kutu, e) for e in self.etiketler):
                break
        else:
            t.move_to(baslangic)
        self.etiketler.append((t.get_corner(UL), t.get_corner(DR)))
        return t

    # ---------- bir bölüm: ses + işler, süre sese yayılır ----------
    def adim(self, wav: Path, isler):
        d = sure(wav)
        if not self.hizli:
            self.add_sound(str(wav))
        t0 = self.renderer.time
        rt = float(np.clip((d * 0.85) / max(len(isler), 1) - 0.3, 0.45, 1.5))
        cizilen = VGroup()
        for tur, deger in isler:
            if tur == "isaret":
                m = self.isaret(deger)
                if m is not None:
                    self.kalemle(m, rt)
                    cizilen.add(m)
            elif tur == "baslik":
                self.kagida(deger, 30, GRI, min(rt, 0.6), bosluk=0.25)
            elif tur == "satir":
                self.kagida(deger, 40, MAVI, rt)
            elif tur == "cevap":
                t = self.kagida("Cevap: " + deger, 48, KIRMIZI, rt, bosluk=0.3, pay=0.45)
                cerceve = titrek(self.dikdortgen(t, 0.15), 0.006).set_stroke(KIRMIZI, 4)
                self.kalemle(cerceve, 0.8)
        if not self.hizli:
            kalan = d - (self.renderer.time - t0)
            self.wait(max(kalan, 0) + 0.7)
        return cizilen

    def dikdortgen(self, mob, b):
        ul, dr = mob.get_corner(UL) + [-b, b, 0], mob.get_corner(DR) + [b, -b, 0]
        return [ul, [dr[0], ul[1], 0], dr, [ul[0], dr[1], 0], ul + [0.05, -0.02, 0]]

    # ---------- işaretler ----------
    def isaret(self, m):
        tur = m["tur"]
        if tur == "alti_ciz":
            ul, dr = self.kutu(m["kutu"])
            y = dr[1] - 0.06
            xs = np.linspace(ul[0] - 0.05, dr[0] + 0.05, 9)
            return titrek([[x, y + 0.02 * (j / 8), 0] for j, x in enumerate(xs)]).set_stroke(KIRMIZI, 4)
        if tur == "ustu_ciz":  # yanlış şıkkı eleme: yazının ortasından, hafif eğik
            ul, dr = self.kutu(m["kutu"])
            y = (ul[1] + dr[1]) / 2
            xs = np.linspace(ul[0] - 0.05, dr[0] + 0.05, 9)
            return titrek([[x, y - 0.03 + 0.06 * (j / 8), 0] for j, x in enumerate(xs)]).set_stroke(KIRMIZI, 4)
        if tur == "daire":
            ul, dr = self.kutu(m["kutu"])
            c = (ul + dr) / 2
            rx, ry = abs(dr[0] - ul[0]) / 2 + 0.16, abs(ul[1] - dr[1]) / 2 + 0.12
            ts = np.linspace(2.4, 2.4 + 2 * PI + 0.45, 42)
            pts = [c + [rx * np.cos(t) * (1 + 0.03 * np.sin(3 * t)), ry * np.sin(t), 0] for t in ts]
            return titrek(pts, 0.006).set_stroke(KIRMIZI, 6 if m.get("kalin") else 4)
        if tur == "cizgi":
            a, b = (self.nokta(p) for p in m["noktalar"][:2])
            pts = [a + (b - a) * t for t in np.linspace(0, 1, 7)]
            return titrek(pts, 0.006).set_stroke(TURUNCU, 9, opacity=0.75)
        if tur == "yaz":
            t = Text(m["metin"], font=EL, font_size=34, color=KIRMIZI, weight=BOLD)
            t.move_to(self.nokta(m["nokta"]))
            return self.etiket_yerlestir(t).set_stroke(WHITE, 5, background=True)
        o, k1, k2 = (self.nokta(m[a]) for a in ("merkez", "kol1", "kol2"))  # aci
        a1 = np.arctan2(*(k1 - o)[1::-1])
        a2 = np.arctan2(*(k2 - o)[1::-1])
        fark = (a2 - a1 + PI) % (2 * PI) - PI
        yay = Arc(radius=0.38, start_angle=a1, angle=fark, arc_center=o).set_stroke(KIRMIZI, 4)
        if not m.get("metin"):
            return yay
        orta = a1 + fark / 2
        etiket = Text(m["metin"], font=EL, font_size=30, color=KIRMIZI, weight=BOLD)
        etiket.move_to(o + 0.72 * np.array([np.cos(orta), np.sin(orta), 0]))
        return VGroup(yay, self.etiket_yerlestir(etiket).set_stroke(WHITE, 5, background=True))

    # ---------- kâğıt ----------
    def sayfa_temizle(self):
        # add() üst düzeydeki satırları gruba toplar; remove() tek başına alt nesneleri kaldırmaz
        self.oynat(FadeOut(self.kagit), lambda: self.remove(self.add(self.kagit) and self.kagit), 0.4)
        self.kagit = VGroup()
        self.kagit_y = self.kagit_ust

    def sar(self, metin, boyut, genislik):
        """Kâğıda sığmayan satırı kelime kelime alt satırlara böler (çok uzun tek kelime küçültülür)."""
        satirlar, cur = [], ""
        for kelime in metin.split():
            aday = f"{cur} {kelime}".strip()
            if cur and Text(aday, font=EL, font_size=boyut).width > genislik:
                satirlar.append(cur)
                cur = kelime
            else:
                cur = aday
        return satirlar + [cur]

    def kagida(self, metin, boyut, renk, rt, bosluk=0.18, pay=0.0):
        """pay: sağda ek boşluk (cevabın çerçevesi kâğıttan taşmasın)."""
        genislik = self.kagit_gen - pay
        satirlar = self.sar(metin, boyut, genislik)
        if len(satirlar) > 1:  # her parça ayrı satır; kalem sırayla yazar. Çerçeve hepsini sarsın diye grup döner
            # blok yarıda sayfa değiştirmesin (çerçeve silinen satırları da kapsıyordu): sığmıyorsa önce temizle
            yukseklik = sum(Text(x, font=EL, font_size=boyut).height + 0.05 for x in satirlar) + bosluk
            if self.kagit_y - yukseklik < FLOOR + 0.1:
                self.sayfa_temizle()
            return VGroup(*[self.kagida(parca, boyut, renk, rt / len(satirlar) + 0.1, bosluk if i == 0 else 0.05, pay)
                            for i, parca in enumerate(satirlar)])
        t = Text(metin, font=EL, font_size=boyut, color=renk)
        if t.width > genislik:
            t.scale_to_fit_width(genislik)
        if self.kagit_y - bosluk - t.height < FLOOR + 0.1:  # sayfa doldu: temizle
            self.sayfa_temizle()
        t.move_to([self.kagit_sol, self.kagit_y - bosluk, 0], aligned_edge=UL)
        self.kagit_y = t.get_bottom()[1]
        self.kalemle(t, rt)
        self.kagit.add(t)
        return t

    # ---------- kalem ----------
    def uca(self, hedef, rt=0.25):
        fark = hedef - self.kalem[0].get_center()
        if np.linalg.norm(fark) > 0.02:
            self.oynat(self.kalem.animate.shift(fark), lambda: self.kalem.shift(fark), rt)

    def kalemle(self, mob, rt):
        yazi = isinstance(mob, Text) or (isinstance(mob, VGroup) and any(isinstance(x, Text) for x in mob))
        if yazi:
            sol, sag = mob.get_left()[0], mob.get_right()[0]
            alt, h = mob.get_bottom()[1], mob.height

            def uc_nokta(a):  # yazarken kalem ucu satır boyunca ilerler, hafifçe iner-çıkar
                return np.array([sol + (sag - sol) * a, alt + h * (0.35 + 0.25 * np.sin(a * 38)), 0])
            baslangic, anim = uc_nokta(0), Write(mob)
        else:
            yol = mob.copy()

            def uc_nokta(a):
                return yol.point_from_proportion(min(max(a, 0), 0.999))
            baslangic, anim = uc_nokta(0), Create(mob)
        if self.hizli:  # önceki bölüm: son hâli anında; kalem ucu animasyonun bittiği yerde kalsın
            self.add(mob)
            self.kalem.shift(uc_nokta(1) - self.kalem[0].get_center())
            return
        self.uca(baslangic)
        self.play(anim, UpdateFromAlphaFunc(self.kalem, lambda k, a: k.shift(uc_nokta(a) - k[0].get_center())),
                  run_time=rt, rate_func=linear)
