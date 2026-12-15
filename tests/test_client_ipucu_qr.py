"""Paket 2 istemci testleri: Sokratik ipucu modu (adim.lua) ve QR/yayın uçları."""
import json
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

try:
    import requests  # noqa: F401
except ImportError:
    stub = types.ModuleType("requests")
    stub.RequestException = type("RequestException", (Exception,), {})
    stub.request = None
    sys.modules["requests"] = stub

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK / "client"))
import api_client as ac  # noqa: E402
import geri_bildirim as gb  # noqa: E402


class Yanit:
    def __init__(self, kod=200, js=None, icerik=b""):
        self.status_code, self._js, self.icerik = kod, js, icerik

    def json(self):
        if isinstance(self._js, Exception):
            raise self._js
        return self._js


@pytest.fixture
def agsahte(monkeypatch):
    kuyruk, cagrilar = [], []

    def request(yontem, url, **kw):
        cagrilar.append((yontem, url, kw))
        o = kuyruk.pop(0)
        if isinstance(o, Exception):
            raise o
        return o

    monkeypatch.setattr(ac.requests, "request", request)
    return kuyruk, cagrilar


def ag_hatasi():
    return ac.requests.RequestException("kopuk")


# --- api_client.Api.yayin_bilgi ---
def test_yayin_bilgi_200(agsahte):
    kuyruk, cagrilar = agsahte
    veri = {"yayin_url": "https://portal.ornek.edu.tr/cozum/j1", "qr": ["101", "010", "101"]}
    kuyruk.append(Yanit(200, veri))
    sonuc = ac.Api("http://x:8140/", "gizli-tok").yayin_bilgi("j1")
    assert sonuc == veri
    yontem, url, kw = cagrilar[0]
    assert (yontem, url) == ("GET", "http://x:8140/api/yayin/j1")
    assert kw["headers"] == {"X-Token": "gizli-tok"}


@pytest.mark.parametrize("cevap", [
    Yanit(404, {"detail": "Bulunamadı"}),
    Yanit(500, {"detail": "Hata"}),
    Yanit(200, ["liste-degil-dict"]),
    Yanit(200, ValueError("bozuk json")),
])
def test_yayin_bilgi_hata_none_doner(agsahte, cevap):
    kuyruk, _ = agsahte
    kuyruk.append(cevap)
    assert ac.Api("http://x:8140").yayin_bilgi("j1") is None


def test_yayin_bilgi_ag_hatasi_none_doner(agsahte):
    kuyruk, _ = agsahte
    kuyruk.append(ag_hatasi())
    assert ac.Api("http://x:8140").yayin_bilgi("j1") is None


# --- geri_bildirim.py ---
def test_geri_bildirim_begen_stdout_json(agsahte, capsys):
    kuyruk, cagrilar = agsahte
    yanit = {
        "ok": True,
        "tur": "begen",
        "yayin_url": "https://portal.ornek.edu.tr/c/abc123",
        "qr": ["11101", "10100", "11111"],
    }
    kuyruk.append(Yanit(200, yanit))
    ayar = {"sunucu": "http://x:8140", "token": "t"}
    assert gb.calistir("abc12345678", "begen", ayar=ayar) == 0
    out = capsys.readouterr().out.strip()
    assert json.loads(out) == yanit
    assert cagrilar[0][:2] == ("POST", "http://x:8140/api/geri-bildirim/abc12345678")
    assert cagrilar[0][2]["json"] == {"tur": "begen"}


def test_geri_bildirim_begenme_stdout_json(agsahte, capsys):
    kuyruk, _ = agsahte
    kuyruk.append(Yanit(200, {"ok": True, "tur": "begenme"}))
    ayar = {"sunucu": "http://x:8140", "token": ""}
    assert gb.calistir("abc12345678", "begenme", ayar=ayar) == 0
    assert json.loads(capsys.readouterr().out.strip()) == {"ok": True, "tur": "begenme"}


def test_geri_bildirim_durum_200(agsahte, capsys):
    kuyruk, cagrilar = agsahte
    kuyruk.append(Yanit(200, {
        "yayin_url": "https://portal.ornek.edu.tr/c/xyz",
        "qr": ["10", "01"],
    }))
    ayar = {"sunucu": "http://x:8140", "token": "t"}
    assert gb.calistir("xyz98765432", "durum", ayar=ayar) == 0
    assert cagrilar[0][:2] == ("GET", "http://x:8140/api/yayin/xyz98765432")
    assert json.loads(capsys.readouterr().out.strip()) == {
        "ok": True,
        "tur": "begen",
        "yayin_url": "https://portal.ornek.edu.tr/c/xyz",
        "qr": ["10", "01"],
    }


def test_geri_bildirim_durum_404_ve_ag_hatasi(agsahte, capsys):
    kuyruk, _ = agsahte
    ayar = {"sunucu": "http://x:8140", "token": ""}
    kuyruk.append(Yanit(404, {"detail": "yok"}))
    assert gb.calistir("xyz98765432", "durum", ayar=ayar) == 1
    assert capsys.readouterr().out == ""

    kuyruk.append(ag_hatasi())
    assert gb.calistir("xyz98765432", "durum", ayar=ayar) == 1
    assert capsys.readouterr().out == ""


# --- client/adim.lua statik ve sözdizimi kontrolleri ---
def _lua_kod_temizle(metin):
    """Lua yorumlarını ve dizgelerini çıkararak salt kodu döner."""
    sonuc = []
    for satir in metin.splitlines():
        # Çift tırnaklı ve tek tırnaklı dizgeleri boşalt, ardından -- yorumunu kırp
        s = re.sub(r'"(?:\\.|[^"\\])*"', '""', satir)
        s = re.sub(r"'(?:\\.|[^'\\])*'", "''", s)
        s = re.sub(r"--.*$", "", s)
        sonuc.append(s)
    return "\n".join(sonuc)


def test_adim_lua_sozdizimi_ve_lua52_uyumu():
    yol = KOK / "client" / "adim.lua"
    metin = yol.read_text(encoding="utf-8")
    kod = _lua_kod_temizle(metin)

    # Lua 5.3+ tam sayı bölme operatörü // kullanılmamalı
    assert "//" not in kod, "Lua 5.2 uyumsuz '//' operatörü bulundu"
    # Açık kaynak kuralı: sabit portal URL'si gömülmemeli
    assert "https://" not in metin and "http://" not in metin

    # Sokratik ipucu modu gereksinimleri
    for beklenen in [
        '"İpucu"',
        "ipucu_bekle",
        'mode == "ipucu"',
        "İpucu tamamlandı — önce sınıfça düşünelim",
        "adim-ipucu-tekrar",
        "adim-tam-cozum",
        "327D2E",
        "⟲ İpucunu Tekrar",
        "▶ Tam Çözümü Aç",
        '"time-pos"',
    ]:
        assert beklenen in metin, f"adim.lua içinde eksik: {beklenen}"

    # Bitiş ekranı QR ve yayın gereksinimleri
    for beklenen in [
        "capture_stdout = true",
        '"durum"',
        "yayin_url",
        "qr_matris",
        "\\p1",
        "Evde izle",
        "Cevap — 👍 Beğen ile çözüm okul portalında öğrencilere açılır",
    ]:
        assert beklenen in metin, f"adim.lua içinde eksik: {beklenen}"

    # luac varsa gerçek sözdizimi denetimi çalıştır
    luac = shutil.which("luac5.2") or shutil.which("luac")
    if luac:
        r = subprocess.run([luac, "-p", str(yol)], capture_output=True, text=True)
        assert r.returncode == 0, f"luac hatası: {r.stderr}"
