"""Kalem yolu testleri: ağsız (LLM ve TTS mock)."""
import json
import subprocess
import time
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from server import kalem
from server.config import get_settings
from server.engines import sandbox
from server.kalem import dogrula, motor, plan as plan_mod, satirlar
from server.schemas import Solution
from tests.test_engines import load, tone_wav_bytes

ISARETLER = [
    {"tur": "alti_ciz", "kutu": [100, 100, 150, 500]},
    {"tur": "daire", "kutu": [200, 100, 250, 300]},
    {"tur": "cizgi", "noktalar": [[600, 100], [600, 400]]},
    {"tur": "yaz", "nokta": [650, 250], "metin": "2k"},
    {"tur": "aci", "merkez": [800, 100], "kol1": [700, 150], "kol2": [800, 300], "metin": "60°"},
    {"tur": "ustu_ciz", "kutu": [880, 100, 920, 250]},
]


def ornek_plan(**ek) -> dict:
    p = {"uygun": True, "soru_kutusu": [0, 0, 1000, 1000],
         "adimlar": [{"baslik": "Verilenler", "anlatim": "Verilenleri işaretleyelim.",
                      "isaretler": [dict(m) for m in ISARETLER], "yazi": ["2·24 = 48", "x = 60°"]}],
         "cevap": "B) 48", "cevap_kutusu": [900, 300, 950, 400], "cevap_anlatim": "Cevap B şıkkı, 48."}
    p.update(ek)
    return p


# ---------- plan şeması ----------
def test_temizle_uygun_degil_ve_bozuk():
    assert plan_mod.temizle({"uygun": False}) is None
    assert plan_mod.temizle({"adimlar": []}) is None
    assert plan_mod.temizle(ornek_plan(cevap="")) is None


def test_temizle_gecersiz_isareti_atar_siksiz_cevapta_daire_yok():
    p = ornek_plan(cevap="48", soru_kutusu="yok")
    p["adimlar"][0]["isaretler"] += [{"tur": "bilinmeyen"}, {"tur": "yaz", "nokta": [1, 2], "metin": " "},
                                     {"tur": "daire", "kutu": [1, 2, 3]}]
    t = plan_mod.temizle(p)
    assert len(t["adimlar"][0]["isaretler"]) == len(ISARETLER)
    assert t["cevap_kutusu"] is None and t["soru_kutusu"] == [0, 0, 1000, 1000]


def test_temizle_kucuk_soru_kutusu_tum_gorsele_doner(caplog):
    with caplog.at_level("WARNING"):
        t = plan_mod.temizle(ornek_plan(soru_kutusu=[0, 0, 330, 330]))
    assert t["soru_kutusu"] == [0, 0, 1000, 1000] and "geçersiz/çok küçük" in caplog.text
    for kutu in ([100, 50, 510, 1230], [-5, 0, 900, 900], [500, 0, 400, 900]):  # aralık dışı / ters
        assert plan_mod.temizle(ornek_plan(soru_kutusu=kutu))["soru_kutusu"] == [0, 0, 1000, 1000]
    assert plan_mod.temizle(ornek_plan(soru_kutusu=[100, 50, 900, 950]))["soru_kutusu"] == [100, 50, 900, 950]


# ---------- sayısal denetim (P2) ----------
@pytest.mark.parametrize("satir", ["2·24 = 48 br²", "6/8 = 3/4", "|AE|² + 6² = 10²", "x = 60°",
                                   "√7 ≈ 2,65 cm", "b = 4·3 = 12 cm", "A(ABCD) = 2·24 = 48 birimkare"])
def test_sayisal_dogru_satirlar_hata_vermez(satir):
    assert dogrula.sayisal_hatalar({"adimlar": [{"yazi": [satir]}]}) == []


@pytest.mark.parametrize("satir", ["A(ABCD) = 2·24 = 49 br²", "2(3+4) = 15", "6/8 = 2/3"])
def test_sayisal_yanlis_satirlar_yakalanir(satir):
    assert len(dogrula.sayisal_hatalar({"adimlar": [{"yazi": [satir]}]})) == 1


def test_sayi_kotu_niyetli_ifadeyi_hesaplamaz():
    assert dogrula.sayi("__import__('os')") is None
    assert dogrula.sayi("9**99999") is None


@pytest.mark.parametrize("a,b,beklenen", [
    ("B) 12", "B) 12", True), ("B) 12", "12 cm (B)", True), ("B) 12", "D) 16", False),
    ("3/4", "0,75", True), ("48", "48 birimkare", True), ("60°", "x = 60°", True),
    ("A) 36", "36", True), ("CE açıortay", "12", None), ("A) 52", "52 (A şıkkı)", True),
    ("A) 52", "36 (D seçeneği)", False)])
def test_cevap_uyumu(a, b, beklenen):
    assert dogrula.cevap_uyumu(a, b) is beklenen


# ---------- kutu hizalama (P3) ----------
def _k(kutu, metin, satir):
    return {"kutu": kutu, "metin": metin, "satir": (1, 1, satir)}


def test_hizala_konumla_oturur_uzaktakine_dokunmaz():
    p = ornek_plan()
    kelimeler = [_k([110, 105, 140, 300], "ABC", 1), _k([112, 310, 142, 490], "ucgeni", 1),
                 _k([500, 500, 530, 600], "uzak", 2)]
    assert satirlar.hizala(p, kelimeler) >= 1
    assert p["adimlar"][0]["isaretler"][0]["kutu"] == [110, 105, 142, 490]
    assert p["adimlar"][0]["isaretler"][1]["kutu"] == [200, 100, 250, 300]  # içinde kelime yok
    assert satirlar.hizala(p, None) == 0


def test_hizala_metinle_kaymayi_duzeltir_ve_satira_boler():
    """Modelin kutusu bir satır kaysa da metin doğru şıkkı bulur; iki satırlık üstünü çizme ikiye bölünür."""
    kelimeler = [_k([600, 100, 620, 140], "B)", 5), _k([600, 150, 620, 300], "Despite", 5),
                 _k([650, 100, 670, 140], "C)", 6), _k([650, 150, 670, 260], "However,", 6),
                 _k([650, 270, 670, 330], "the", 6), _k([650, 340, 670, 450], "misuse", 6),
                 _k([700, 100, 720, 140], "D)", 7), _k([700, 150, 720, 200], "So,", 7),
                 _k([730, 150, 750, 300], "prescriptions.", 8)]
    p = ornek_plan(cevap="C) However, the misuse …", cevap_kutusu=[595, 100, 625, 400])  # B satırına kaymış
    p["adimlar"][0]["isaretler"] = [{"tur": "ustu_ciz", "kutu": [705, 100, 745, 320], "metin": "D) So, prescriptions."}]
    satirlar.hizala(p, kelimeler)
    assert p["cevap_kutusu"] == [650, 100, 670, 450]  # C satırı
    assert [m["kutu"] for m in p["adimlar"][0]["isaretler"]] == [[700, 100, 720, 200], [730, 150, 750, 300]]


def test_cevap_kutusuz_planda_etiketten_oturur_eslesme_yoksa_eklenmez():
    kelimeler = [_k([791, 106, 832, 136], "A)", 4), _k([792, 149, 824, 186], "30", 4),
                 _k([791, 270, 832, 299], "B)", 4), _k([792, 312, 824, 348], "32", 4)]
    p = ornek_plan(cevap="B) 32", cevap_kutusu=None)
    satirlar.hizala(p, kelimeler)
    assert p["cevap_kutusu"] == [791, 270, 832, 348]
    p = ornek_plan(cevap="B) 32", cevap_kutusu=None)
    satirlar.hizala(p, [_k([100, 100, 130, 200], "alakasiz", 1)])
    assert p["cevap_kutusu"] is None


def test_kutulari_ayikla_ters_ve_aralik_disi_kutuyu_atar():
    p = ornek_plan(cevap_kutusu=[785, 335, 440, 830])  # y1 < y0
    p["adimlar"][0]["isaretler"] = [{"tur": "daire", "kutu": [10, 10, 50, 80]},
                                    {"tur": "alti_ciz", "kutu": [900, 100, 950, 1200]},
                                    {"tur": "yaz", "nokta": [650, 250], "metin": "x"}]
    assert plan_mod.kutulari_ayikla(p) == 2
    assert p["cevap_kutusu"] is None
    assert [m["tur"] for m in p["adimlar"][0]["isaretler"]] == ["daire", "yaz"]
    assert plan_mod.kutu_gecerli([0, 0, 1000, 1000]) and not plan_mod.kutu_gecerli([5, 5, 5, 9])


def test_cevap_siki_etiketi_okunamazsa_komsulardan_bulunur():
    """Gerçek vaka (2026-12-09): "A)" kenarda OCR'a girmedi, modelin kutusu satırın ~50 birim üstünde kaldı."""
    kelimeler = [_k([817, 347, 865, 408], "B)5", 3), _k([817, 528, 865, 590], "C)6", 3),
                 _k([817, 713, 865, 774], "D)7", 3), _k([817, 895, 865, 956], "E)8", 3),
                 _k([703, 165, 744, 290], "izlenme", 2)]
    p = ornek_plan(cevap="A) 4", cevap_kutusu=[765, 340, 805, 395])
    satirlar.hizala(p, kelimeler)
    y0, x0, y1, x1 = p["cevap_kutusu"]
    assert (y0, y1) == (817, 865) and 150 < x0 < 180 and x1 - x0 >= 60  # B'den bir aralık solda, satırın üzerinde
    # etiket OCR'da varsa komşulardan tahmin edilmez (metin yolu)
    k2 = kelimeler + [_k([817, 160, 865, 225], "A)4", 3)]
    p = ornek_plan(cevap="A) 4", cevap_kutusu=[765, 340, 805, 395])
    satirlar.hizala(p, k2)
    assert p["cevap_kutusu"][1] < 200
    # alt alta şıklar
    dikey = [_k([600, 100, 620, 300], "B) x", 1), _k([650, 100, 670, 300], "C) y", 2), _k([700, 100, 720, 300], "D) z", 3)]
    p = ornek_plan(cevap="A) w", cevap_kutusu=[500, 100, 530, 300])
    satirlar.hizala(p, dikey)
    assert round(p["cevap_kutusu"][0]) == 550


def test_soru_kutusu_kesilen_siklari_kapsar():
    """Model soru kutusunu D/E şıklarını dışarıda bırakacak kadar dar verdiyse altındaki şık satırları eklenir."""
    kelimeler = [_k([400, 50, 420, 90], "A)", 1), _k([400, 100, 420, 200], "Yalnız", 1),
                 _k([520, 120, 545, 160], "D)", 2), _k([520, 170, 545, 260], "I", 2), _k([520, 270, 545, 330], "ve", 2),
                 _k([520, 400, 545, 440], "E)", 2), _k([900, 50, 930, 90], "C)", 9)]  # çok aşağıdaki: başka soru
    p = ornek_plan(soru_kutusu=[0, 40, 430, 900])
    satirlar.hizala(p, kelimeler)
    assert p["soru_kutusu"] == [0, 40, 545, 900]


def test_ocr_gercek_gorselde_kutu_doner(tmp_path):
    im = Image.new("RGB", (600, 200), "white")
    ImageDraw.Draw(im).text((40, 80), "ABC ucgeninde verilenler", fill="black", font_size=32)
    im.save(tmp_path / "s.png")
    kelimeler = satirlar.oku(tmp_path / "s.png")
    assert kelimeler and all(0 <= v <= 1000 for k in kelimeler for v in k["kutu"])
    assert "verilenler" in [k["metin"] for k in kelimeler] and len({k["satir"] for k in kelimeler}) == 1


# ---------- arka plan görevleri ----------
def test_bekle_baslatilmamis_ve_hatali(monkeypatch):
    kalem._is.clear()
    assert kalem.bekle("plan", 0.1) is None
    kalem._is["plan"] = kalem._Gorev("plan", lambda: 1 / 0)
    assert kalem.bekle("plan", 2) is None
    kalem._is["plan"] = kalem._Gorev("plan", lambda: time.sleep(5))
    assert kalem.bekle("plan", 0.1) is None  # zaman aşımı: beklemez


# ---------- motor: doğrulama kararları ----------
def _sol(verified: bool, cevap: str = "B) 48") -> Solution:
    s = load("matematik")
    return s.model_copy(update={"final_answer": cevap, "verification": s.verification.model_copy(update={"verified": verified})})


def _plan_hazir(monkeypatch, p):
    monkeypatch.setattr(kalem, "bekle", lambda ad, t: p if ad == "plan" else None)
    monkeypatch.setattr(kalem, "gorsel", lambda: Path("/yok.png"))


def test_dogrulanan_cozumle_celisen_plan_reddedilir(monkeypatch):
    _plan_hazir(monkeypatch, ornek_plan(cevap="D) 16"))
    with pytest.raises(motor.KalemYok):
        motor._plan_hazirla(_sol(True), time.monotonic() + 300)


def test_iki_bagimsiz_cozum_uyusursa_dogrulandi(monkeypatch):
    _plan_hazir(monkeypatch, ornek_plan())
    assert motor._plan_hazirla(_sol(False), time.monotonic() + 300)["_dogrulandi"] is True


def test_sayisal_hata_onarilamazsa_reddedilir(monkeypatch):
    p = ornek_plan()
    p["adimlar"][0]["yazi"] = ["2·24 = 49"]
    _plan_hazir(monkeypatch, p)
    monkeypatch.setattr(plan_mod, "onar", lambda g, pl, h: pl)  # aynı hatalı planı geri verir
    with pytest.raises(motor.KalemYok):
        motor._plan_hazirla(_sol(False), time.monotonic() + 300)


def test_kalem_yolu_duserse_sablona_gecer(env, monkeypatch, tmp_path):
    from server import engines
    from server.engines import manim_engine
    out = tmp_path / "sablon.mp4"
    monkeypatch.setattr(motor, "render_kalem", lambda *a: (_ for _ in ()).throw(motor.KalemYok("yok")))
    monkeypatch.setattr(manim_engine, "render_manim", lambda s, w, budget: out)
    monkeypatch.setattr(engines, "validate_mp4", lambda p: None)
    assert engines.render(_sol(True), tmp_path / "is") == out


def test_engines_render_kalem_plani_is_id_ile_kaydeder(env, monkeypatch, tmp_path):
    """engines.render workdir/'kalem' açar; plan yine de <job_id>.plan.json olarak kaydedilmeli (kalem.plan.json değil)."""
    from server import engines
    from server.engines import paralel
    gorsel = tmp_path / "soru.png"
    Image.new("RGB", (200, 200), "white").save(gorsel)
    wav = tmp_path / "ton.wav"
    wav.write_bytes(tone_wav_bytes(0.5))
    monkeypatch.setattr(kalem, "gorsel", lambda: gorsel)
    monkeypatch.setattr(kalem, "bekle", lambda ad, t: plan_mod.temizle(ornek_plan()) if ad == "plan" else None)
    monkeypatch.setattr(motor, "synthesize", lambda text: wav)
    sahte_mp4 = tmp_path / "cozum.mp4"
    sahte_mp4.write_bytes(b"mp4")
    monkeypatch.setattr(paralel, "render_et", lambda *a, **k: {1: sahte_mp4, 2: sahte_mp4})
    monkeypatch.setattr(paralel, "birlestir", lambda *a, **k: sahte_mp4)
    monkeypatch.setattr(engines, "validate_mp4", lambda p: None)

    assert engines.render(_sol(False, "B) 48"), tmp_path / "abc123def456") == sahte_mp4
    out_dir = get_settings().OUTPUT_DIR
    assert (out_dir / "abc123def456.plan.json").is_file()
    assert not (out_dir / "kalem.plan.json").exists()
    kayit = json.loads((out_dir / "abc123def456.plan.json").read_text(encoding="utf-8"))
    assert set(kayit) == {"ham", "hizali"} and kayit["hizali"]["cevap"] == "B) 48"


# ---------- sahne: paralel bölüm render'ı uçtan uca (gerçek Manim, ~15 sn) ----------
def test_paralel_bolumler_birlesir_ve_bolum_isaretli(env, monkeypatch, tmp_path):
    from tests.test_engines import _chapters, assert_ses_senkron
    wav = tmp_path / "ton.wav"
    wav.write_bytes(tone_wav_bytes(1.0))
    monkeypatch.setattr(motor, "synthesize", lambda text: wav)
    gorsel = tmp_path / "soru.png"
    im = Image.new("RGB", (500, 340), "white")
    d = ImageDraw.Draw(im)
    d.polygon([(60, 300), (250, 40), (440, 300)], outline="black", width=3)
    d.text((40, 10), "ABC ucgeni", fill="black", font_size=24)
    im.save(gorsel)
    p = plan_mod.temizle(ornek_plan())
    p["adimlar"].append({"baslik": "İkinci", "anlatim": "Devam.", "isaretler": [],
                         "yazi": ["6/8 = 3/4", "Açık deniz rüzgar santralleri zamanla çok para tasarrufu sağlasa da kurulum maliyeti büyüktür"]})
    monkeypatch.setattr(kalem, "bekle", lambda ad, t: p if ad == "plan" else None)
    monkeypatch.setattr(kalem, "gorsel", lambda: gorsel)
    calisan = []
    gercek = sandbox.run_manim
    monkeypatch.setattr(sandbox, "run_manim", lambda *a, **k: calisan.append(k["extra_env"]["PARCA"]) or gercek(*a, **k))
    (tmp_path / "is").mkdir()
    t = time.monotonic()
    out = motor.render_kalem(_sol(False, "B) 48"), tmp_path / "is", time.monotonic() + 280)
    assert sorted(calisan) == ["1", "2", "3"]  # adım 1, adım 2, cevap
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height",
                                      "-of", "json", str(out)], capture_output=True, text=True).stdout)
    assert float(info["format"]["duration"]) > 3 and {"width": 1280, "height": 720} in info["streams"]
    assert len(_chapters(out)) == 3
    kayit = json.loads((get_settings().OUTPUT_DIR / "is.plan.json").read_text(encoding="utf-8"))
    assert set(kayit) == {"ham", "hizali"} and kayit["hizali"]["cevap"] == "B) 48"
    tek_dir = tmp_path / "tek"
    tek_dir.mkdir()
    ref = gercek(tmp_path / "is" / "sahne.py", "KalemSahnesi", tek_dir, 200,
                 extra_env={"PLAN": str(tmp_path / "is" / "plan.json")})
    assert ref.ok
    assert_ses_senkron(out, ref.mp4)
    assert time.monotonic() - t < 120
