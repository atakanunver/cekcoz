"""Soru görseli -> kalem planı (vision LLM). Koordinatlar görselin tamamına göre 0-1000 normalize."""
import json
import logging
import re
import time
from pathlib import Path

import httpx

from server.ai.vision import _chat, _NextModel, image_data_uri
from server.config import get_settings

log = logging.getLogger(__name__)
TIMEOUT = 120
MIN_KUTU_ALANI = 0.25  # soru_kutusu görselin bundan küçük kesriyse güvenilmez sayılır
TURLER = {"alti_ciz", "daire", "cizgi", "yaz", "aci", "ustu_ciz"}

PROMPT = """Sen akıllı tahtada soruyu SANAL BİR KALEMLE, SORUNUN ÜZERİNDE işaretleyerek çözen bir öğretmensin.
Soruyu güvenle okuyamıyorsan ya da ekranda soru yoksa YALNIZ {"uygun": false} ver.
Yoksa soruyu dikkatle ve DOĞRU çöz (kendi içinde iki kez kontrol et), sonra 3-6 adımlık bir kalem planına dök.
Önce dersi belirle ("ders": Matematik, Fizik, Kimya, Biyoloji, Tarih, Coğrafya, Türkçe, Edebiyat, İngilizce, Genel)
ve o BRANŞIN ÇÖZÜM DİNAMİĞİNE uy:

- Matematik / Fizik / Kimya: verilenlerin altını çiz, şekle değerleri yaz, kenar/açı vurgula; kâğıda işlemleri
  "2·24 = 48" gibi eşitlik zinciriyle yaz.
- İngilizce: cümledeki ipucu kelimelerin (bağlaç, zaman, edat, zıtlık/sebep sözcükleri) altını çiz ve kâğıda
  anlamını not et; şıkların Türkçe anlamlarını kâğıda HER ŞIK AYRI SATIRDA yaz ("A) competition: rekabet");
  yanlış şıkların üstünü çiz, doğru şıkkı daire içine al. SON ADIM "Çözülmüş cümle" olsun: anlatımda boşluk
  doldurulmuş cümlenin tamamı İngilizce okunur, ardından Türkçe çevirisi söylenir; kâğıda çevirinin kısa hâli yazılır.
- Türkçe / Edebiyat: paragraftaki kilit cümlenin/ifadenin altını çiz, anahtar kelimeleri daire içine al; kâğıda
  ana düşünceyi ve gerekçeyi kısa notla; yanlış şıkları neden yanlış olduklarını söyleyerek üstlerini çiz.
- Tarih / Coğrafya / Biyoloji / Genel: soru kökündeki anahtar bilgiyi (tarih, olay, kavram) altını çizerek
  işaretle; kâğıda kavram/sebep-sonuç notu al; şıkları tek tek eleyerek üstlerini çiz, doğrusunu daire içine al.

Koordinatlar: görselin tamamına göre 0-1000 normalize. Kutu = [ymin, xmin, ymax, xmax], nokta = [y, x].
Şekil noktalarında harfin değil GEOMETRİK NOKTANIN (köşe, kesişim) koordinatını ver.

İşaret türleri (her adımda 1-5 tane, en önemlileri):
- {"tur":"alti_ciz","kutu":[...],"metin":"..."}   bir bilginin/ifadenin altını çiz (kutu o yazıyı tam sarsın)
- {"tur":"daire","kutu":[...],"metin":"..."}      bir ifadeyi/harfi/kelimeyi daire içine al
- {"tur":"ustu_ciz","kutu":[...],"metin":"..."}   yanlış bir şıkkın üstünü çizerek ele (kutu şıkkın yazısını sarsın)
  Bu üç türde "metin" = kutunun içindeki yazının görseldeki AYNISI (ör. "C) Yalnız III", "easily controllable");
  işaret yazıya bu metinle oturtulur, o yüzden harfiyen yaz.
- {"tur":"cizgi","noktalar":[[y,x],[y,x]]}  şekilde bir kenarı/doğru parçasını renkli kalemle üzerinden geç
- {"tur":"yaz","nokta":[y,x],"metin":"2k"}  şeklin üzerine kısa değer/etiket yaz; nokta = yazının merkezi, çizgiye ve başka yazıya binmesin
- {"tur":"aci","merkez":[y,x],"kol1":[y,x],"kol2":[y,x],"metin":"60°"}  açıyı yayla işaretle (merkez köşe, kollar iki ışın üzerinde birer nokta)

Her adım:
- "baslik": 2-4 kelime
- "anlatim": öğretmenin sesli söyleyeceği 1-3 kısa, doğal Türkçe cümle. Sembol YAZMA, okunuşunu yaz ("A B uzunluğu",
  "x kare"). İngilizce kelime/cümle geçerse onu [en]…[/en] içine al (ör. "C şıkkı [en]installation[/en], yani kurulum").
  Kişisel veri yazma.
- "isaretler": yukarıdaki türlerden liste
- "yazi": sağdaki kâğıda el yazısıyla yazılacak 1-5 KISA satır (her satır en çok ~30 karakter). Düz metin + unicode
  (², √, ·, ⊥, ∠, °, →). LaTeX YOK. Sayısal işlemleri eşitlik zinciriyle yaz.

Ayrıca:
- "soru_kutusu": ana sorunun (şekil/paragraf, verilenler, soru kökü, şıklar) tamamını saran kutu; menü, başka soru vb. dışarıda.
- "ipucu": öğrenciye son cevabı veya son işlemi VERMEDEN çözüm yolunu sezdirip yönlendiren 1 kısa, doğal Türkçe cümle (sesli okunacak; sembol yazma, [en]…[/en] kuralı geçerli)
- "cevap": kısa cevap; şık varsa şık harfi ve metni: "C) installation" (uzun şıkta ilk birkaç kelime ve "…")
- "cevap_kutusu": doğru şıkkın kutusu; şık YOKSA null
- "cevap_anlatim": cevabı söyleyen tek cümle ([en]…[/en] kuralı burada da geçerli)

Yalnız JSON ver:
{"uygun":true,"ders":"","soru_kutusu":[...],"ipucu":"","adimlar":[{"baslik":"","anlatim":"","isaretler":[],"yazi":[]}],"cevap":"","cevap_kutusu":null,"cevap_anlatim":""}"""

ONARIM = """Planındaki kâğıt satırlarında şu sayısal eşitlikler TUTMUYOR:
{hatalar}
Soruyu yeniden kontrol et ve planın DÜZELTİLMİŞ hâlinin tamamını aynı JSON biçiminde ver. Yalnız JSON."""


def _sayilar(v, n: int) -> bool:
    return isinstance(v, list) and len(v) == n and all(isinstance(x, (int, float)) for x in v)


def _isaret_gecerli(m) -> bool:
    if not isinstance(m, dict) or m.get("tur") not in TURLER:
        return False
    t = m["tur"]
    if t in ("alti_ciz", "daire", "ustu_ciz"):
        return _sayilar(m.get("kutu"), 4)
    if t == "cizgi":
        n = m.get("noktalar")
        return isinstance(n, list) and len(n) >= 2 and all(_sayilar(p, 2) for p in n[:2])
    if t == "yaz":
        return _sayilar(m.get("nokta"), 2) and isinstance(m.get("metin"), str) and m["metin"].strip() != ""
    return all(_sayilar(m.get(k), 2) for k in ("merkez", "kol1", "kol2"))


KUTULU = ("alti_ciz", "daire", "ustu_ciz")


def kutu_gecerli(k) -> bool:
    """[ymin, xmin, ymax, xmax] 0-1000 içinde ve ters değil (model x/y'yi karıştırabiliyor)."""
    return _sayilar(k, 4) and min(k) >= 0 and max(k) <= 1000 and k[2] > k[0] and k[3] > k[1]


def kutulari_ayikla(plan: dict) -> int:
    """Hizalamadan SONRA çağrılır (OCR bozuk kutuyu metinle düzeltebilsin): hâlâ geçersiz kutulu işaretleri atar,
    geçersiz cevap kutusunu siler (daire çizilmez). Atılan sayıyı döner."""
    atilan = 0
    for a in plan["adimlar"]:
        kalan = [m for m in a["isaretler"] if m["tur"] not in KUTULU or kutu_gecerli(m["kutu"])]
        atilan += len(a["isaretler"]) - len(kalan)
        a["isaretler"] = kalan
    if plan.get("cevap_kutusu") and not kutu_gecerli(plan["cevap_kutusu"]):
        plan["cevap_kutusu"] = None
        atilan += 1
    if atilan:
        log.warning("kalem planı: %d işaret geçersiz kutu nedeniyle atıldı", atilan)
    return atilan


def temizle(plan) -> dict | None:
    """Şemaya uymayan planı reddeder (None); geçersiz tekil işaretleri atar."""
    if not isinstance(plan, dict) or plan.get("uygun") is False:
        return None
    adimlar = plan.get("adimlar")
    if not isinstance(adimlar, list) or not 1 <= len(adimlar) <= 8:
        return None
    for a in adimlar:
        if not isinstance(a, dict) or not str(a.get("anlatim", "")).strip():
            return None
        a["baslik"] = str(a.get("baslik", "")).strip()[:40]
        a["isaretler"] = [m for m in a.get("isaretler") or [] if _isaret_gecerli(m)][:6]  # 4 şık eleme + daire + 1
        a["yazi"] = [str(s).strip() for s in a.get("yazi") or [] if str(s).strip()][:6]
    if not str(plan.get("cevap", "")).strip() or not str(plan.get("cevap_anlatim", "")).strip():
        return None
    if not _sayilar(plan.get("soru_kutusu"), 4):
        plan["soru_kutusu"] = [0, 0, 1000, 1000]
    else:
        y0, x0, y1, x1 = plan["soru_kutusu"]
        aralik_disi = min(y0, x0, y1, x1) < 0 or max(y0, x0, y1, x1) > 1000 or y1 <= y0 or x1 <= x0  # model piksel/oran karıştırmış
        if aralik_disi or (y1 - y0) * (x1 - x0) < MIN_KUTU_ALANI * 1000 * 1000:  # küçük kutu: köşe büyütülüp bozuk görünür
            log.warning("kalem planı: soru_kutusu geçersiz/çok küçük %s, tüm görsel kullanılacak", plan["soru_kutusu"])
            plan["soru_kutusu"] = [0, 0, 1000, 1000]
    if not _sayilar(plan.get("cevap_kutusu"), 4) or not re.match(r"\s*[A-E]\s*\)", str(plan["cevap"])):
        plan["cevap_kutusu"] = None  # şıksız soruda daire çizilmez
    ipucu = plan.get("ipucu")
    plan["ipucu"] = (ipucu.strip()[:240].strip() or None) if isinstance(ipucu, str) else None
    return plan


def _iste(mesajlar: list[dict], baslangic: float, modeller: list[str] | None = None) -> dict | None:
    modeller = list(modeller) if modeller is not None else [m.strip() for m in get_settings().VISION_MODELS.split(",") if m.strip()]
    with httpx.Client(timeout=TIMEOUT) as client:
        for model in modeller:
            t = time.monotonic()
            try:
                metin = _chat(client, model, mesajlar)
                m = re.search(r"\{.*\}", metin, re.S)
                plan = temizle(json.loads(m.group(0)) if m else None)
                log.info("kalem plan model=%s süre=%.1f sonuç=%s soru_kutusu=%s", model, time.monotonic() - t,
                         "ok" if plan else "uygun değil", plan and plan["soru_kutusu"])
                if plan is not None:
                    plan["_model"] = model
                    plan["_plan_sn"] = round(time.monotonic() - baslangic, 1)
                return plan  # "uygun değil" de kesin cevaptır; sıradaki model denenmez
            except (_NextModel, ValueError) as e:
                log.warning("kalem plan model=%s süre=%.1f sonuç=%s", model, time.monotonic() - t, e)
    return None


def plan_al(gorsel: Path, modeller: list[str] | None = None) -> dict | None:
    uri = image_data_uri(gorsel)
    mesajlar = [{"role": "user", "content": [{"type": "text", "text": PROMPT},
                                             {"type": "image_url", "image_url": {"url": uri}}]}]
    return _iste(mesajlar, time.monotonic(), modeller)


def onar(gorsel: Path, plan: dict, hatalar: list[str], modeller: list[str] | None = None) -> dict | None:
    """Sayısal hataları bildirip düzeltilmiş planı ister (tek tur)."""
    eski = {k: v for k, v in plan.items() if not k.startswith("_")}
    mesajlar = [
        {"role": "user", "content": [{"type": "text", "text": PROMPT},
                                     {"type": "image_url", "image_url": {"url": image_data_uri(gorsel)}}]},
        {"role": "assistant", "content": json.dumps(eski, ensure_ascii=False)},
        {"role": "user", "content": ONARIM.format(hatalar="\n".join(f"- {h}" for h in hatalar))},
    ]
    return _iste(mesajlar, time.monotonic(), modeller)
