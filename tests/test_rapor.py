"""Haftalık rapor: hafta sınırları (Türkiye saati), sayımlar, gruplar, 👎 listesi, eğilim."""
import json
from contextlib import closing

from server import database as db


def _is(jid, created_utc, status="completed", subject="Matematik", tahta="9a", meta=None, gb=None, notu=None,
        message=""):
    with closing(db.connect()) as c:
        c.execute("INSERT INTO jobs (id, tahta_id, status, subject, message, image_path, meta_json, created_at,"
                  " updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                  (jid, tahta, status, subject, message, "/yok/soru.png",
                   json.dumps(meta or {"generation_sec": 30, "render_yolu": "kalem", "verified": True,
                                       "topic": "Açıortay", "final_answer": "B) 12", "model": "m"}),
                   created_utc, created_utc))
    if gb:
        db.save_feedback(jid, gb, notu)


def test_hafta_siniri_turkiye_saati_ve_sayimlar(client):
    # 2026-W50 = 7-13 Aralık. Pazar 23:30 TR = 20:30 UTC (bu hafta); pazartesi 00:30 TR = pazar 21:30 UTC (sonraki)
    _is("a", "2026-12-07T05:00:00+00:00", gb="begen")
    _is("b", "2026-12-09T08:00:00+00:00", subject="Fizik", tahta="fenlab", gb="begenme", notu="yanlış",
        meta={"generation_sec": 20, "render_yolu": "sablon", "topic": "Isı", "final_answer": "K", "model": "m2"})
    _is("c", "2026-12-13T20:30:00+00:00")
    _is("d", "2026-12-13T21:30:00+00:00", gb="begen")  # sonraki hafta
    _is("e", "2026-12-08T09:00:00+00:00", status="failed", message="Soru okunamadı")
    _is("f", "2026-12-06T20:59:00+00:00", gb="begen")  # önceki hafta (pazar 23:59 TR)
    _is("g", "2026-12-08T10:00:00+00:00", tahta="kalem-test", gb="begenme")  # deneme: sayılmaz
    _is("h", "2026-12-08T10:00:00+00:00", tahta=None)                       # tahtasız deneme
    r = client.get("/api/rapor/haftalik", params={"hafta": "2026-W50"}).json()
    assert (r["baslangic"], r["bitis"], r["onceki"], r["sonraki"]) == ("2026-12-07", "2026-12-13", "2026-W49", "2026-W51")
    t = r["toplam"]
    assert (t["soru"], t["tamamlanan"], t["basarisiz"], t["begen"], t["begenme"], t["geri_bildirimsiz"]) == (4, 3, 1, 1, 1, 1)
    assert t["begeni_orani"] == 0.5 and t["ort_sure"] == round((30 + 20 + 30) / 3, 1)
    assert {d["ad"]: (d["soru"], d["begen"], d["begenme"]) for d in r["dersler"]} == {"Matematik": (3, 1, 0), "Fizik": (1, 0, 1)}
    assert {y["ad"]: y["soru"] for y in r["yollar"]} == {"kalem": 2, "sablon": 1}
    assert r["hata_nedenleri"] == [{"mesaj": "Soru okunamadı", "sayi": 1}]
    assert r["deneme_haric"] == 2 and "kalem-test" not in {x["ad"] for x in r["tahtalar"]}
    [b] = r["begenmeler"]
    assert (b["job_id"], b["tahta"], b["ders"], b["konu"], b["not"], b["soru_url"]) == ("b", "fenlab", "Fizik", "Isı", "yanlış", None)
    assert b["video_url"] is None  # dosya yok
    assert b["zaman"].startswith("2026-12-09T11:00")  # Türkiye saati
    assert len(r["egilim"]) == 8 and r["egilim"][-1] == {"hafta": "2026-W50", "baslangic": "2026-12-07",
                                                         "soru": 4, "begen": 1, "begenme": 1}
    assert r["egilim"][-2]["soru"] == 1  # f


def test_bos_hafta_ve_varsayilan(client):
    r = client.get("/api/rapor/haftalik", params={"hafta": "2020-W01"}).json()
    assert r["toplam"]["soru"] == 0 and r["toplam"]["begeni_orani"] is None and r["begenmeler"] == []
    assert client.get("/api/rapor/haftalik").status_code == 200  # bu hafta


def test_gecersiz_hafta(client):
    for h in ("2026-50", "2026-W60", "x"):
        assert client.get("/api/rapor/haftalik", params={"hafta": h}).status_code == 422
