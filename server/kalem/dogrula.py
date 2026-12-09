"""Kalem planının sayısal denetimi (LLM'siz).

- `sayisal_hatalar`: kâğıt satırlarındaki "2·24 = 48" gibi eşitlik zincirlerinde, ardışık iki tarafı da
  saf sayısal olan halkaları hesaplar; tutmayanları döner. Değişken içeren halkalar atlanır.
- `cevap_uyumu`: kalem planının cevabı ile çözüm çağrısının cevabını karşılaştırır (iki bağımsız çözüm).
"""
import ast
import math
import operator
import re

_ISLEM = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
          ast.Pow: operator.pow, ast.USub: operator.neg, ast.UAdd: operator.pos}
_AYIRICI = re.compile(r"\s*(=|≈|→|⇒)\s*")
_BIRIM = re.compile(r"(birim\s*kare|birimkare|cm|mm|km|m|br|birim|derece|kg|g|s|sn|N|J|W|V|A|Ω|L|mL|cal|K)"
                    r"(²|³|\^?\d)?(?![\wçğıöşü])|°")
_SIK = re.compile(r"(?:^\s*|\(\s*)([A-E])\s*\)|\b([A-E])\s+(?:şıkkı|seçeneği)")  # "B) 12", "12 (B)", "52 (A şıkkı)"


def _hesapla(dugum):
    if isinstance(dugum, ast.Expression):
        return _hesapla(dugum.body)
    if isinstance(dugum, ast.Constant) and isinstance(dugum.value, (int, float)):
        return dugum.value
    if isinstance(dugum, ast.BinOp) and type(dugum.op) in _ISLEM:
        a, b = _hesapla(dugum.left), _hesapla(dugum.right)
        if isinstance(dugum.op, ast.Pow) and abs(b) > 10:
            raise ValueError("üs çok büyük")
        return _ISLEM[type(dugum.op)](a, b)
    if isinstance(dugum, ast.UnaryOp) and type(dugum.op) in _ISLEM:
        return _ISLEM[type(dugum.op)](_hesapla(dugum.operand))
    if isinstance(dugum, ast.Call) and isinstance(dugum.func, ast.Name) and dugum.func.id == "sqrt" \
            and len(dugum.args) == 1:
        return math.sqrt(_hesapla(dugum.args[0]))
    raise ValueError("sayısal değil")


def sayi(metin: str) -> float | None:
    """Saf sayısal ifadeyi hesaplar (birimler atılır); değişken/metin varsa None."""
    s = _BIRIM.sub("", metin).strip()
    s = s.replace("·", "*").replace("×", "*").replace("÷", "/").replace("−", "-").replace("²", "**2").replace("³", "**3")
    s = re.sub(r"(?<=\d),(?=\d)", ".", s)  # ondalık virgül
    s = re.sub(r"√\s*\(", "sqrt(", s)
    s = re.sub(r"√\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", s)
    s = re.sub(r"(\d)\s*\(", r"\1*(", s)  # 2(3+4)
    if not s or not re.fullmatch(r"[\d\s.+\-*/()]*|.*sqrt.*", s) or re.search(r"[a-zA-Zçğıöşü]", s.replace("sqrt", "")):
        return None
    try:
        return float(_hesapla(ast.parse(s, mode="eval")))
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, TypeError):
        return None


def _esit(a: float, b: float, yaklasik: bool) -> bool:
    tol = 1e-2 if yaklasik else 1e-6
    return math.isclose(a, b, rel_tol=tol, abs_tol=1e-9)


def sayisal_hatalar(plan: dict) -> list[str]:
    hatalar = []
    for a in plan["adimlar"]:
        for satir in a.get("yazi", []):
            parcalar = _AYIRICI.split(satir)
            taraflar, ayiricilar = parcalar[0::2], parcalar[1::2]
            for i in range(len(taraflar) - 1):
                if ayiricilar[i] not in ("=", "≈"):
                    continue
                x, y = sayi(taraflar[i]), sayi(taraflar[i + 1])
                if x is None or y is None:
                    continue
                yaklasik = ayiricilar[i] == "≈" or "." in taraflar[i + 1] or "," in taraflar[i + 1] or "√" in satir
                if not _esit(x, y, yaklasik):
                    hatalar.append(f"'{satir}': {taraflar[i]} = {x:g}, {taraflar[i + 1]} değil")
    return hatalar


def cevap_uyumu(kalem_cevap: str, cozum_cevap: str) -> bool | None:
    """True/False: karşılaştırılabildi; None: biçimler karşılaştırılamaz."""
    a, b = _SIK.search(kalem_cevap or ""), _SIK.search(cozum_cevap or "")
    if a and b:
        return (a.group(1) or a.group(2)) == (b.group(1) or b.group(2))
    sa = sayi(_SIK.sub("", kalem_cevap or "").split("=")[-1])
    sb = sayi(_SIK.sub("", cozum_cevap or "").split("=")[-1])
    if sa is None or sb is None:
        return None
    return _esit(sa, sb, True)
