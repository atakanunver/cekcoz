"""OCR kelimeleri ve işaret kutularının gerçek yazıya oturtulması.

Vision modelinin kutuları küçük görsellerde yarım-bir satır kayabiliyor (350x417 px paragrafta ölçüldü: cevap
dairesi B satırına düştü). İki aşamalı tutturma:
1. Metin: işaret "metin" taşıyorsa (modelin gördüğü yazı, ör. "C) Yalnız III"), OCR kelime dizisinde bu metne en
   çok benzeyen ve modelin kutusuna en yakın pencere seçilir. Koordinat kaymasından etkilenmez.
2. Konum: metin yoksa ya da eşleşmezse, modelin kutusuna merkezi düşen kelimelerin birleşimi (eski yol).
Birden çok satıra yayılan alt çizgi / üstünü çizme satır başına ayrı işarete bölünür.
"""
import csv
import difflib
import io
import re
import statistics
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

PAY = 15        # konum yolunda model kutusu bu kadar (0-1000) genişletilip kelime merkezi aranır
MIN_GUVEN = 40
MIN_BENZERLIK = 0.72
SATIR_BOLUNEN = ("alti_ciz", "ustu_ciz")


def oku(gorsel: Path) -> list[dict]:
    """Okuma sırasında kelimeler: {"kutu": [ymin, xmin, ymax, xmax] (0-1000), "metin", "satir": (blok, paragraf, satır)}."""
    im = Image.open(gorsel).convert("L")
    W, H = im.size
    olcek = 2 if W < 1200 else 1  # küçük kırpıntılarda tesseract büyütünce çok daha iyi
    if olcek > 1:
        im = im.resize((W * olcek, H * olcek), Image.LANCZOS)
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        im.save(f.name)
        r = subprocess.run(["tesseract", f.name, "stdout", "-l", "tur+eng", "--psm", "3", "tsv"],
                           capture_output=True, text=True, timeout=20)
    kelimeler = []
    for s in csv.DictReader(io.StringIO(r.stdout), delimiter="\t"):
        try:
            if not s["text"].strip() or float(s["conf"]) < MIN_GUVEN:
                continue
            x, y, w, h = (int(s[k]) / olcek for k in ("left", "top", "width", "height"))
            satir = (int(s["block_num"]), int(s["par_num"]), int(s["line_num"]))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        kelimeler.append({"kutu": [y / H * 1000, x / W * 1000, (y + h) / H * 1000, (x + w) / W * 1000],
                          "metin": s["text"].strip(), "satir": satir})
    return kelimeler


def _sade(metin: str) -> str:
    """Karşılaştırma biçimi. OCR Roma rakamlarını karıştırır ("III" -> "Ill", "I1"): I/l/1/| aynı sayılır."""
    metin = re.sub(r"[Il1|]", "ı", metin.replace("İ", "i")).lower()
    return re.sub(r"[^0-9a-zçğıöşü]", "", metin)


def _birlesim(kelimeler: list[dict]) -> list[float]:
    return [min(k["kutu"][0] for k in kelimeler), min(k["kutu"][1] for k in kelimeler),
            max(k["kutu"][2] for k in kelimeler), max(k["kutu"][3] for k in kelimeler)]


def _metinle_bul(hedef: str, kutu: list[float], kelimeler: list[dict]) -> list[dict] | None:
    """Hedef metne en çok benzeyen ardışık kelime penceresi (modelin kutusuna yakın olan yeğlenir)."""
    aranan = _sade(hedef)
    n = len(hedef.split())
    if not aranan or not n:
        return None
    cy, cx = (kutu[0] + kutu[2]) / 2, (kutu[1] + kutu[3]) / 2
    en_iyi, en_puan = None, 0.0
    for uzunluk in {max(1, n - 1), n, n + 1}:
        for i in range(len(kelimeler) - uzunluk + 1):
            pencere = kelimeler[i:i + uzunluk]
            benzerlik = difflib.SequenceMatcher(None, aranan, _sade("".join(k["metin"] for k in pencere))).ratio()
            if benzerlik < MIN_BENZERLIK:
                continue
            b = _birlesim(pencere)
            uzaklik = abs((b[0] + b[2]) / 2 - cy) + abs((b[1] + b[3]) / 2 - cx) / 2
            puan = benzerlik - uzaklik / 2000  # aynı metin iki yerde geçerse modelin gösterdiği yer kazanır
            if puan > en_puan:
                en_iyi, en_puan = pencere, puan
    return en_iyi


def _konumla_bul(kutu: list[float], kelimeler: list[dict]) -> list[dict] | None:
    y0, x0, y1, x1 = kutu
    icindekiler = [k for k in kelimeler
                   if x0 - PAY <= (k["kutu"][1] + k["kutu"][3]) / 2 <= x1 + PAY
                   and y0 - PAY <= (k["kutu"][0] + k["kutu"][2]) / 2 <= y1 + PAY]
    if not icindekiler:
        return None
    b = _birlesim(icindekiler)
    # birleşim modelin kutusundan çok taşıyorsa (yanlış eşleşme) dokunma
    if b[1] < x0 - 3 * PAY or b[3] > x1 + 3 * PAY or b[0] < y0 - 3 * PAY or b[2] > y1 + 3 * PAY:
        return None
    return icindekiler


def _oturt(m: dict, kelimeler: list[dict]) -> list[dict]:
    """İşareti yazıya oturtur; alt/üst çizgi birden çok satıra yayılıyorsa satır başına bir işaret döner."""
    bulunan = (_metinle_bul(m["metin"], m["kutu"], kelimeler) if m.get("metin") else None) \
        or _konumla_bul(m["kutu"], kelimeler)
    if not bulunan:
        return [m]
    satirlar: dict = {}
    for k in bulunan:
        satirlar.setdefault(k["satir"], []).append(k)
    if m["tur"] in SATIR_BOLUNEN and len(satirlar) > 1:
        return [{**m, "kutu": _birlesim(s)} for s in satirlar.values()]
    return [{**m, "kutu": _birlesim(bulunan)}]


SIK_RE = re.compile(r"^\(?[A-E][).]$")
SIK_ARALIGI = 160  # soru kutusunun altında bu kadar (0-1000) içindeki şık satırları kesilmiş sayılır


def _siklari_kapsa(plan: dict, kelimeler: list[dict]) -> None:
    """Model soru kutusunu son şıkları dışarıda bırakacak kadar dar verdiyse (tarih sorusunda D/E kesildi),
    hemen altındaki şık etiketlerinin ("D)", "E)") satırlarını kutuya katar."""
    y0, x0, y1, x1 = plan["soru_kutusu"]
    siklar = {k["satir"] for k in kelimeler if SIK_RE.match(k["metin"]) and x0 <= k["kutu"][1] <= x1
              and y1 < k["kutu"][0] <= y1 + SIK_ARALIGI}
    if siklar:
        plan["soru_kutusu"] = [y0, x0, max(y1, *(k["kutu"][2] for k in kelimeler if k["satir"] in siklar)), x1]


SIK_ETIKET = re.compile(r"^\(?([A-E])\)")
SIRA_PAYI = 25  # etiketler bu kadar (0-1000) içinde aynı satırda/sütunda sayılır


def _eksik_sik_konumu(harf: str, kelimeler: list[dict]) -> list[float] | None:
    """OCR cevap şıkkının etiketini ("A)") okuyamadıysa (kenarda/kesik) diğer etiketlerden yeri bulunur:
    şıklar bir satırda yan yana (ya da bir sütunda alt alta) eşit aralıklıdır; sıra numarasına doğrusal oturtulur.
    Etiket OCR'da varsa ya da yeterli komşu etiket yoksa None (model kutusu/metin yolu kullanılır)."""
    etiket = {}
    for k in kelimeler:
        m = SIK_ETIKET.match(k["metin"])
        if m:
            etiket.setdefault(m.group(1), k["kutu"])
    if harf in etiket or len(etiket) < 2:
        return None
    sira = {h: "ABCDE".index(h) for h in etiket}
    ymin, xmin, ymax, xmax = (statistics.median(b[i] for b in etiket.values()) for i in range(4))
    gen = max(xmax - xmin, 60)  # etiket + kısa cevap metni
    yuk = ymax - ymin
    n = "ABCDE".index(harf)
    if max(b[0] for b in etiket.values()) - min(b[0] for b in etiket.values()) <= SIRA_PAYI:  # yan yana
        egim, kesen = statistics.linear_regression([sira[h] for h in etiket], [b[1] for b in etiket.values()])
        x = egim * n + kesen
        return [ymin, x, ymax, x + gen]
    if max(b[1] for b in etiket.values()) - min(b[1] for b in etiket.values()) <= SIRA_PAYI:  # alt alta
        egim, kesen = statistics.linear_regression([sira[h] for h in etiket], [b[0] for b in etiket.values()])
        y = egim * n + kesen
        return [y, xmin, y + yuk, xmax]
    return None


def hizala(plan: dict, kelimeler: list[dict] | None) -> int:
    """alti_ciz/daire/ustu_ciz kutularını ve cevap kutusunu yerinde oturtur; değişen işaret sayısını döner."""
    if not kelimeler:
        return 0
    _siklari_kapsa(plan, kelimeler)
    degisen = 0
    for a in plan["adimlar"]:
        yeni = []
        for m in a["isaretler"]:
            if m["tur"] in ("alti_ciz", "daire", "ustu_ciz"):
                oturan = _oturt(m, kelimeler)
                degisen += oturan != [m]
                yeni += oturan
            else:
                yeni.append(m)
        a["isaretler"] = yeni
    cevap = re.sub(r"\s*…\s*$", "", str(plan.get("cevap", "")))
    harf = re.match(r"\s*([A-E])\s*\)", cevap)
    if plan.get("cevap_kutusu") or harf:  # kutu yoksa ama cevap şıklıysa etiketten bulunur
        eksik = _eksik_sik_konumu(harf.group(1), kelimeler) if harf else None
        if plan.get("cevap_kutusu"):
            m = {"kutu": eksik} if eksik else _oturt({"tur": "daire", "kutu": plan["cevap_kutusu"], "metin": cevap}, kelimeler)[0]
            kutu = m["kutu"]
        else:  # kutu yok: yalnız metin/etiket eşleşirse eklenir (konum tahmini yok)
            bulunan = None if eksik else _metinle_bul(cevap, [0, 0, 1000, 1000], kelimeler)
            kutu = eksik or (_birlesim(bulunan) if bulunan else None)
        if kutu:
            degisen += kutu != plan.get("cevap_kutusu")
            plan["cevap_kutusu"] = kutu
    return degisen
