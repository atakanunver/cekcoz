"""İstemci testleri: PyQt6 gerekmez; requests yoksa sahte modül konur."""
import sys
import threading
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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "client"))
import api_client as ac  # noqa: E402
import durum as dm  # noqa: E402


class Yanit:
    def __init__(self, kod=200, js=None, icerik=b""):
        self.status_code, self._js, self.icerik = kod, js, icerik

    def json(self):
        return self._js

    def iter_content(self, n):
        yield self.icerik


@pytest.fixture
def agsahte(monkeypatch):
    """kuyruk: Yanit ya da Exception; sırayla tüketilir."""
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


def test_kirmizi_sari_yesil_kirmizi(agsahte, tmp_path):
    kuyruk, cagrilar = agsahte
    api = ac.Api("http://x:1/", "tok")
    d = dm.Durum()
    assert d.tikla() == "yakala"
    kuyruk.append(Yanit(200, {"job_id": "j1", "status": "queued", "message": ""}))
    s = ac.gonder_yeniden(api, b"jpg", "fenlab", "i1")
    assert cagrilar[0][2]["headers"] == {"X-Token": "tok"} and cagrilar[0][2]["data"]["istek_id"] == "i1"
    d.gonderildi(s["job_id"], "i1")
    assert d.durum == dm.SARI
    kuyruk += [Yanit(200, {"status": "processing"}), Yanit(200, {"status": "completed"}), Yanit(200, icerik=b"mp4")]
    sonuc = ac.izle(api, "j1", d.baslangic, tmp_path, threading.Event(), sleep=lambda s: None)
    assert sonuc == ("completed", str(tmp_path / "j1.mp4")) and (tmp_path / "j1.mp4").read_bytes() == b"mp4"
    d.izleme_sonucu(sonuc)
    assert d.durum == dm.YESIL
    assert d.tikla() == "oynat" and d.durum == dm.OYNIYOR
    assert d.tikla() is None
    d.oynatma_bitti(True)
    assert d.durum == dm.KIRMIZI and d.job_id is None


def test_failed_turuncu_kirmizi(agsahte, tmp_path):
    kuyruk, _ = agsahte
    d = dm.Durum()
    d.gonderildi("j2", "i2")
    kuyruk.append(Yanit(200, {"status": "failed", "message": "Soru okunamadı"}))
    sonuc = ac.izle(ac.Api("http://x"), "j2", d.baslangic, tmp_path, threading.Event(), sleep=lambda s: None)
    assert sonuc == ("failed", "Soru okunamadı")
    d.izleme_sonucu(sonuc)
    assert d.durum == dm.TURUNCU and d.ipucu == "Soru okunamadı"
    assert d.tikla() is None and d.durum == dm.KIRMIZI


def test_mpv_hatasi_turuncu():
    d = dm.Durum()
    d.izleme_sonucu(("completed", "x"))
    d.tikla()
    d.oynatma_bitti(False)
    assert d.durum == dm.TURUNCU and d.ipucu == "Video açılamadı"


def test_ag_hatasi_geri_cekilme(agsahte, tmp_path):
    kuyruk, _ = agsahte
    beklemeler = []
    kuyruk += [ag_hatasi()] * 5 + [Yanit(200, {"status": "processing"}), ag_hatasi(), Yanit(200, {"status": "failed", "message": ""})]
    sonuc = ac.izle(ac.Api("http://x"), "j", 1000.0, tmp_path, threading.Event(), sleep=beklemeler.append, now=lambda: 1001.0)
    assert beklemeler == [2, 4, 8, 15, 15, 2, 2]  # hata sırası sıfırlanınca 2'ye döner
    assert sonuc[0] == "failed"


def test_zaman_asimi(agsahte, tmp_path):
    sonuc = ac.izle(ac.Api("http://x"), "j", 0.0, tmp_path, threading.Event(), sleep=lambda s: None, now=lambda: ac.ZAMAN_ASIMI + 1)
    assert sonuc == ("zaman_asimi", "Zaman aşımı")
    d = dm.Durum()
    d.gonderildi("j", "i")
    d.izleme_sonucu(sonuc)
    assert d.durum == dm.TURUNCU


def test_post_uc_deneme_ayni_istek_id(agsahte):
    kuyruk, cagrilar = agsahte
    kuyruk += [ag_hatasi(), Yanit(500), ag_hatasi()]
    with pytest.raises(ac.ApiHata):
        ac.gonder_yeniden(ac.Api("http://x"), b"j", "t", "ayni", sleep=lambda s: None)
    assert len(cagrilar) == 3 and {c[2]["data"]["istek_id"] for c in cagrilar} == {"ayni"}


def test_post_kalici_hata_tekrarlanmaz(agsahte):
    kuyruk, cagrilar = agsahte
    kuyruk.append(Yanit(413, {"detail": "Dosya çok büyük"}))
    with pytest.raises(ac.ApiHata) as e:
        ac.gonder_yeniden(ac.Api("http://x"), b"j", "t", "i", sleep=lambda s: None)
    assert e.value.mesaj == "Dosya çok büyük" and len(cagrilar) == 1


def test_son_is_ile_devam(tmp_path):
    yol = tmp_path / "son_is.json"
    assert dm.son_is_oku(yol) is None
    dm.son_is_yaz("j9", "i9", 123.0, yol)
    d = dm.Durum()
    d.devam(dm.son_is_oku(yol))
    assert (d.durum, d.job_id, d.istek_id, d.baslangic) == (dm.SARI, "j9", "i9", 123.0)
    dm.son_is_sil(yol)
    assert dm.son_is_oku(yol) is None


def test_ayar_varsayilan_olusur(tmp_path):
    yol = tmp_path / "c" / "ayar.json"
    a = dm.ayar_yukle(yol)
    assert a["sunucu"] == "http://192.168.23.20:8140" and a["token"] == "" and a["tahta_id"] and yol.exists()


def test_eski_onbellek_silinir(tmp_path):
    eski, yeni = tmp_path / "a.mp4", tmp_path / "b.mp4"
    eski.write_bytes(b"1"); yeni.write_bytes(b"2")
    import os
    os.utime(eski, (1, 1))
    ac.onbellek_temizle(tmp_path)
    assert not eski.exists() and yeni.exists()


def test_geri_bildirim_url_govde_baslik(agsahte):
    kuyruk, cagrilar = agsahte
    kuyruk.append(Yanit(200, {"ok": True}))
    assert ac.Api("http://x:1/", "tok").geri_bildirim("job1") == {"ok": True}
    yontem, url, kw = cagrilar[0]
    assert (yontem, url) == ("POST", "http://x:1/api/geri-bildirim/job1")
    assert kw["json"] == {"tur": "yanlis"} and kw["headers"] == {"X-Token": "tok"}


def test_geri_bildirim_404_kalici(agsahte):
    kuyruk, cagrilar = agsahte
    kuyruk.append(Yanit(404, {"detail": "Bilinmeyen iş"}))
    with pytest.raises(ac.ApiHata) as e:
        ac.Api("http://x").geri_bildirim("yok")
    assert e.value.kalici and len(cagrilar) == 1


def test_geri_bildirim_betigi_cikis_kodlari(agsahte, caplog):
    import geri_bildirim as gb
    kuyruk, cagrilar = agsahte
    ayar = {"sunucu": "http://x", "token": ""}
    kuyruk.append(Yanit(200, {"ok": True}))
    with caplog.at_level("INFO", logger="cekcoz"):
        assert gb.calistir("abcdefgh123", ayar=ayar) == 0
        kuyruk.append(Yanit(404, {"detail": "x"}))
        assert gb.calistir("abcdefgh123", ayar=ayar) == 1
        kuyruk.append(ag_hatasi())
        assert gb.calistir("abcdefgh123", ayar=ayar) == 1
    assert "iş abcdefgh aşama=geri_bildirim" in caplog.text
    assert gb.main(["geri_bildirim.py"]) == 2


def test_zamanlama_loglari(agsahte, tmp_path, caplog):
    kuyruk, _ = agsahte
    kuyruk += [Yanit(200, {"status": "queued"}), Yanit(200, {"status": "processing", "stage": "tts"}),
               Yanit(200, {"status": "completed"}), Yanit(200, icerik=b"mp4")]
    with caplog.at_level("INFO", logger="cekcoz"):
        ac.izle(ac.Api("http://x"), "abcdefgh-1", 5.0, tmp_path, threading.Event(), sleep=lambda s: None,
                now=lambda: 15.0)
    m = caplog.text
    assert "iş abcdefgh aşama=sunucu_queued süre=10.0" in m
    assert "aşama=sunucu_processing/tts süre=10.0" in m
    assert "aşama=sunucu süre=10.0" in m
    assert "aşama=indirme süre=" in m and "mb=0.00" in m


def test_indirme_hatasi_loglanir(agsahte, tmp_path, caplog):
    kuyruk, _ = agsahte
    kuyruk.append(Yanit(404, {"detail": "yok"}))
    with caplog.at_level("WARNING", logger="cekcoz"), pytest.raises(ac.ApiHata):
        ac.Api("http://x").video_indir("abcdefgh-1", tmp_path)
    assert "iş abcdefgh aşama=indirme hata" in caplog.text
