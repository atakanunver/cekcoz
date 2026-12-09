"""Türkçe anlatımı EMA'ya göndermeden önce okunuşa çevirir (EMA bu biçimleri bozuk okuyor).

Ölçüm (2026-12-09, EMA :8122 sesini bilgehan Whisper STT'ye dinleterek):
- Tek harf: "B şıkkı" -> "5 ıkkı", "D şıkkı" -> "da şıkkı", "A ve E şıkları" -> "Dağ ve eşlikleri". Ünsüzlü harf adı
  ünlüsü ikilenince ("bee şıkkı", "dee şıkkı") ve ünlü harften önce virgül konunca doğru duyuluyor. EMA deposu
  #14: tek harfler modelin bilinen zayıf noktası (yeni eğitim gerekir); önerilen geçici yol harf adını yazmak.
- Roma rakamı: "Yalnız III" -> "ı ı", "I. öncül" -> "Ve nokta"; yazıyla ("yalnız üç", "birinci öncül") doğru.
- "3/4" -> "3 eğik çizgi 4" ("dörtte üç" doğru); "2·24" -> "2 nokta işareti 24" ("çarpı" doğru).
- Kısaltma: "TBMM" -> "Tbm", "DNA ve RNA" -> anlamsız, "pH" -> "Peş", "MÖ" okunmuyor.
"""
import re

# Ünlü harfler kendi adıyla okunur; öncesine virgül konur (önceki kelimeyle kaynaşmasın: "cevap, a şıkkı").
# Ünsüz harflerin adı ünlüsü ikilenmiş yazılır ("bee"): düz "be" sonraki kelimeye yapışıyordu.
HARF = {"A": "a", "E": "e", "I": "ı", "İ": "i", "O": "o", "Ö": "ö", "U": "u", "Ü": "ü",
        "B": "bee", "C": "cee", "Ç": "çee", "D": "dee", "F": "fee", "G": "gee", "Ğ": "yumuşak gee", "H": "hee",
        "J": "jee", "K": "kee", "L": "lee", "M": "mee", "N": "nee", "P": "pee", "R": "ree", "S": "see", "Ş": "şee",
        "T": "tee", "V": "vee", "Y": "yee", "Z": "zee", "X": "iks", "W": "dabılyu", "Q": "kü"}
UNLU_HARF = set("AEIİOÖUÜ")
KISALTMA = {"M.Ö.": "milattan önce", "M.S.": "milattan sonra", "MÖ": "milattan önce", "MS": "milattan sonra",
            "pH": "pee hee", "TBMM": "tee bee mee mee", "DNA": "dee nee a", "RNA": "ree nee a", "ATP": "a tee pee",
            "ADP": "a dee pee", "TDK": "tee dee kaa", "BM": "bee mee", "AB": "a bee", "ABD": "a bee dee",
            "UV": "u vee", "TL": "lira", "YKS": "yee kaa see", "TYT": "tee yee tee", "AYT": "a yee tee",
            "LGS": "lee gee see", "KDV": "kaa dee vee"}
BIRIM = {"cm²": "santimetrekare", "m²": "metrekare", "km²": "kilometrekare", "cm³": "santimetreküp",
         "m³": "metreküp", "cm": "santimetre", "mm": "milimetre", "km": "kilometre", "kg": "kilogram",
         "km/sa": "kilometre bölü saat", "m/s": "metre bölü saniye", "°C": "derece selsiyus", "°": "derece"}
_ROMA_DEGER = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}
ROMA_RE = r"(?<![\wÇĞİÖŞÜçğıöşü])(X{0,3}(?:IX|IV|V?I{0,3})|XL|L)(?![\wÇĞİÖŞÜçğıöşü])"
_BIR = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
_ON = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]
_YUMUSAK = set("çfhkpsşt")  # fıstıkçı şahap: bulunma eki -te/-ta


def sayi_yazi(n: int) -> str:
    """0 ≤ n < 1 000 000 -> Türkçe yazı."""
    if n == 0:
        return "sıfır"
    parca = []
    binler, n = divmod(n, 1000)
    if binler:
        parca.append("bin" if binler == 1 else f"{sayi_yazi(binler)} bin")
    yuz, n = divmod(n, 100)
    if yuz:
        parca.append("yüz" if yuz == 1 else f"{_BIR[yuz]} yüz")
    on, bir = divmod(n, 10)
    parca += [x for x in (_ON[on], _BIR[bir]) if x]
    return " ".join(parca)


def bulunma(kelime: str) -> str:
    """Bulunma eki (-de/-da/-te/-ta): "dört" -> "dörtte", "iki" -> "ikide", "altı" -> "altıda"."""
    unlu = next((c for c in reversed(kelime) if c in "aeıioöuü"), "e")
    return kelime + ("t" if kelime[-1] in _YUMUSAK else "d") + ("a" if unlu in "aıou" else "e")


def roma_deger(t: str) -> int:
    toplam = 0
    for i, c in enumerate(t):
        d = _ROMA_DEGER[c]
        toplam += -d if i + 1 < len(t) and _ROMA_DEGER[t[i + 1]] > d else d
    return toplam


def sira_yazi(n: int) -> str:
    """3 -> "üçüncü", 15 -> "on beşinci" (son kelimeye -(ı)ncı eki)."""
    yazi = sayi_yazi(n)
    unlu = next(c for c in reversed(yazi) if c in "aeıioöuü")
    ek = {"a": "ıncı", "ı": "ıncı", "e": "inci", "i": "inci", "o": "uncu", "u": "uncu", "ö": "üncü", "ü": "üncü"}[unlu]
    if yazi[-1] in "aeıioöuü":
        ek = ek[1:]
    return (yazi[:-1] + "d" if yazi.endswith("dört") else yazi) + ek


def _roma(metin: str) -> str:
    """Yalnız Roma rakamı bağlamında: iki ya da daha çok rakam, "yalnız/öncül/yüzyıl..." ya da "XV." sıra biçimi."""
    adaylar = [m for m in re.finditer(ROMA_RE, metin) if m.group(1)]
    sira = [m for m in adaylar if metin[m.end():m.end() + 2] in (". ", ".")]
    baglam = len(adaylar) >= 2 or re.search(r"yalnız|öncül|numaralı|yüzyıl|ifade|bilgi", metin, re.IGNORECASE)
    if not adaylar or not (baglam or sira):
        return metin
    metin = re.sub(ROMA_RE + r"\.(\s|$)", lambda m: sira_yazi(roma_deger(m.group(1))) + m.group(2)
                   if m.group(1) else m.group(0), metin)  # "I. öncül", "XV. yüzyıl"
    return re.sub(ROMA_RE, lambda m: sayi_yazi(roma_deger(m.group(1))) if m.group(1) else m.group(0), metin)


def _kesir(m: re.Match) -> str:
    pay, payda = int(m.group(1)), int(m.group(2))
    return f"{bulunma(sayi_yazi(payda))} {sayi_yazi(pay)}" if payda < 1_000_000 and pay < 1_000_000 else m.group(0)


def _harf(m: re.Match) -> str:
    harf, onceki = m.group(2), m.group(1)
    ad = HARF.get(harf, harf)
    oncesi = m.string[:m.start(2)].rstrip()
    if harf in UNLU_HARF and oncesi and not oncesi.endswith((",", "(", ".", "!", "?", ":", ";")):
        return f"{onceki.rstrip()}, {ad}"  # önceki kelimeyle kaynaşmasın: "cevap, a şıkkı"
    return f"{onceki}{ad}"


# Edge'in doğru okuduğu düz harf adları (LLM "ef iks" yazınca doğru çıkıyordu); EMA'nın "bee" biçimi yalnız şık harfinde.
KUCUK_HARF = {"b": "be", "c": "ce", "d": "de", "f": "ef", "g": "ge", "h": "he", "j": "je", "k": "ke", "l": "el",
              "m": "em", "n": "en", "p": "pe", "r": "re", "s": "se", "t": "te", "v": "ve", "w": "dabılyu",
              "x": "iks", "y": "ye", "z": "ze"}
_KUCUK_HARF_RE = re.compile(r"(?<![\wÇĞİÖŞÜçğıöşü])([bcdfghjklmnprstvwxyz])(?![\wÇĞİÖŞÜçğıöşü])")


def _kucuk_harf(m: re.Match) -> str:
    """Değişken harfi (x, f(x), f(b), "b'nin"): LLM okunuşla yazmazsa Edge/EMA harfi bozuyor. Rakamdan sonra gelen
    tek harf birimdir ("5 m", "3 s"); sesli harfler ("a", "e", "o") kendi adıyla okunduğu için dokunulmaz."""
    if re.search(r"\d\s*$", m.string[:m.start()]):
        return m.group(0)
    return KUCUK_HARF[m.group(1)]


def duzelt(metin: str) -> str:
    for k in sorted(KISALTMA, key=len, reverse=True):
        metin = re.sub(r"(?<![\wÇĞİÖŞÜçğıöşü])" + re.escape(k) + r"(?![\wÇĞİÖŞÜçğıöşü])", KISALTMA[k], metin)
    metin = re.sub(r"(\d)\s*(" + "|".join(re.escape(b) for b in sorted(BIRIM, key=len, reverse=True)) + r")(?![\w²³])",
                   lambda m: f"{m.group(1)} {BIRIM[m.group(2)]}", metin)
    metin = _roma(metin)
    metin = re.sub(r"(?<![\d,./])(\d{1,6})\s*/\s*(\d{1,6})(?![\d,./])", _kesir, metin)  # tarih "12/05/2026" değil
    metin = re.sub(r"\s*[·×]\s*", " çarpı ", metin)
    metin = re.sub(r"\s*÷\s*", " bölü ", metin)
    metin = metin.replace("²", " kare").replace("³", " küp").replace("√", "karekök ")
    # Tek başına büyük harf (şık, nokta, kenar adı): "B şıkkı", "A ve E", "A B uzunluğu", "C)"
    metin = re.sub(r"(^|[\s(,])([A-ZÇĞİÖŞÜ])(?=\)?(?:[\s,.;:!?]|$))\)?", _harf, metin)
    metin = _KUCUK_HARF_RE.sub(_kucuk_harf, metin)
    return re.sub(r"[ \t]{2,}", " ", metin).strip()
