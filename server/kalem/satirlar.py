"""OCR kelime kutuları ve alt çizgi/daire kutularının gerçek yazıya hizalanması.

Vision modelinin kutuları birkaç piksel kayabiliyor; Tesseract metni bozsa da kelime kutularını kesin verir.
Modelin kutusunun içine merkezi düşen kelimelerin birleşimi kullanılır (Set-of-Mark fikrinin ek model
çağrısı gerektirmeyen biçimi). Eşleşen kelime yoksa modelin kutusu aynen kalır.
"""
import csv
import io
import logging
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

log = logging.getLogger(__name__)
PAY = 15        # model kutusunu bu kadar (0-1000) genişletip kelime merkezi aranır
MIN_GUVEN = 40


def oku(gorsel: Path) -> list[list[float]]:
    """Kelime kutuları [ymin, xmin, ymax, xmax] (görselin tamamına göre 0-1000)."""
    im = Image.open(gorsel).convert("L")
    W, H = im.size
    olcek = 2 if W < 1200 else 1  # küçük kırpıntılarda tesseract büyütünce çok daha iyi
    if olcek > 1:
        im = im.resize((W * olcek, H * olcek), Image.LANCZOS)
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        im.save(f.name)
        r = subprocess.run(["tesseract", f.name, "stdout", "-l", "tur", "--psm", "11", "tsv"],
                           capture_output=True, text=True, timeout=20)
    kutular = []
    for s in csv.DictReader(io.StringIO(r.stdout), delimiter="\t"):
        try:
            if not s["text"].strip() or float(s["conf"]) < MIN_GUVEN:
                continue
            x, y, w, h = (int(s[k]) / olcek for k in ("left", "top", "width", "height"))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        kutular.append([y / H * 1000, x / W * 1000, (y + h) / H * 1000, (x + w) / W * 1000])
    return kutular


def _hizala_kutu(kutu: list[float], kelimeler: list[list[float]]) -> list[float]:
    y0, x0, y1, x1 = kutu
    icindekiler = [k for k in kelimeler
                   if x0 - PAY <= (k[1] + k[3]) / 2 <= x1 + PAY and y0 - PAY <= (k[0] + k[2]) / 2 <= y1 + PAY]
    if not icindekiler:
        return kutu
    yeni = [min(k[0] for k in icindekiler), min(k[1] for k in icindekiler),
            max(k[2] for k in icindekiler), max(k[3] for k in icindekiler)]
    # birleşim modelin kutusundan çok taşıyorsa (yanlış eşleşme) dokunma
    if yeni[1] < x0 - 3 * PAY or yeni[3] > x1 + 3 * PAY or yeni[0] < y0 - 3 * PAY or yeni[2] > y1 + 3 * PAY:
        return kutu
    return yeni


def hizala(plan: dict, kelimeler: list[list[float]] | None) -> int:
    """alti_ciz/daire kutularını ve cevap kutusunu yerinde hizalar; değişen kutu sayısını döner."""
    if not kelimeler:
        return 0
    degisen = 0
    hedefler = [m for a in plan["adimlar"] for m in a["isaretler"] if m["tur"] in ("alti_ciz", "daire")]
    for m in hedefler:
        yeni = _hizala_kutu(m["kutu"], kelimeler)
        degisen += yeni != m["kutu"]
        m["kutu"] = yeni
    if plan.get("cevap_kutusu"):
        yeni = _hizala_kutu(plan["cevap_kutusu"], kelimeler)
        degisen += yeni != plan["cevap_kutusu"]
        plan["cevap_kutusu"] = yeni
    return degisen
