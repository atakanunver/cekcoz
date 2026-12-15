"""Sokratik ipucu modu, QR matris üreteci ve portal yayın API testleri (ağsız)."""
import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from server import database as db
from server.config import get_settings
from server.engines import manim_engine, slide_engine
from server.kalem import motor as kalem_motor, plan as kalem_plan
from server.schemas import Solution
from server.utils import qr
from server.worker import processor
from tests.conftest import post_img
from tests.test_engines import load, tone_wav_bytes
from tests.test_kalem import ornek_plan


# ---------- Bağımsız QR doğrulayıcı (round-trip + RS sendrom + BCH) ----------
def _bch_rem(val: int, gen: int, gen_deg: int) -> int:
    while val.bit_length() > gen_deg:
        val ^= gen << (val.bit_length() - gen_deg - 1)
    return val


def _qr_dogrula_ve_coz(matris: list[str]) -> tuple[int, int, str]:
    """Matrisi bağımsız olarak çözer: bulucu, zamanlama, hizalama, BCH, RS sendromları ve UTF-8 metin."""
    n = len(matris)
    assert n >= 21 and (n - 17) % 4 == 0
    assert all(len(row) == n and set(row) <= {"0", "1"} for row in matris)
    v = (n - 17) // 4
    g = [[int(c) for c in row] for row in matris]

    # 3 bulucu desen (7x7) + ayırıcılar
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < n and 0 <= c < n:
                    bek = int(0 <= dr <= 6 and 0 <= dc <= 6 and (
                        dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)
                    ))
                    assert g[r][c] == bek, f"bulucu ({r},{c})"

    # Zamanlama desenleri ve koyu modül
    for i in range(8, n - 8):
        assert g[6][i] == (1 if i % 2 == 0 else 0)
        assert g[i][6] == (1 if i % 2 == 0 else 0)
    assert g[4 * v + 9][8] == 1

    # Biçim bilgisi: iki kopya özdeş, BCH(15,5) geçerli, ECC-L (0b01)
    kopya1 = [(8, c) for c in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(r, 8) for r in range(5, -1, -1)]
    kopya2 = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    fmt1 = sum(g[r][c] << (14 - i) for i, (r, c) in enumerate(kopya1))
    fmt2 = sum(g[r][c] << (14 - i) for i, (r, c) in enumerate(kopya2))
    assert fmt1 == fmt2
    raw_fmt = fmt1 ^ 0x5412
    assert _bch_rem(raw_fmt, 0x537, 10) == 0
    ecc = (raw_fmt >> 13) & 0b11
    maske = (raw_fmt >> 10) & 0b111
    assert ecc == 0b01  # Level L

    # Sürüm bilgisi (v >= 7)
    if v >= 7:
        v1 = sum(g[n - 11 + (i % 3)][i // 3] << i for i in range(18))
        v2 = sum(g[i // 3][n - 11 + (i % 3)] << i for i in range(18))
        assert v1 == v2
        assert _bch_rem(v1, 0x1F25, 12) == 0
        assert (v1 >> 12) == v

    # Maskeyi kaldırıp veri+EC bitlerini zikzak sırayla oku
    _, islev = qr._sablon_kur(v)
    fn = qr._MASKELER[maske]
    bitler: list[int] = []
    c, yukari = n - 1, True
    while c > 0:
        if c == 6:
            c -= 1
        for r in (range(n - 1, -1, -1) if yukari else range(n)):
            for dc in (0, -1):
                cc = c + dc
                if not islev[r][cc]:
                    bitler.append(g[r][cc] ^ (1 if fn(r, cc) else 0))
        c -= 2
        yukari = not yukari

    ec_sayisi, bloklar, _, artik = qr._SURUMLER_L[v]
    cw_sayisi = (len(bitler) - artik) // 8
    assert bitler[cw_sayisi * 8:] == [0] * artik
    serpili = [int("".join(str(b) for b in bitler[i:i + 8]), 2) for i in range(0, cw_sayisi * 8, 8)]

    # De-interleave + her blok için Reed-Solomon sendrom kontrolü (C(alpha^j) == 0)
    uzunluklar = [d for adet, d in bloklar for _ in range(adet)]
    veri_bloklari = [[] for _ in uzunluklar]
    pos = 0
    for i in range(max(uzunluklar)):
        for bi, u in enumerate(uzunluklar):
            if i < u:
                veri_bloklari[bi].append(serpili[pos])
                pos += 1
    ec_bloklari = [[] for _ in uzunluklar]
    for _ in range(ec_sayisi):
        for bi in range(len(uzunluklar)):
            ec_bloklari[bi].append(serpili[pos])
            pos += 1
    assert pos == len(serpili)

    for db_cw, ec_cw in zip(veri_bloklari, ec_bloklari):
        tam = db_cw + ec_cw
        for j in range(ec_sayisi):
            a = qr._GF_EXP[j]
            val = 0
            for coef in tam:
                val = qr._gf_mul(val, a) ^ coef
            assert val == 0, f"RS sendromu sıfır değil (v={v}, j={j})"

    veri_bitleri = "".join(f"{b:08b}" for blok in veri_bloklari for b in blok)
    assert veri_bitleri[:4] == "0100"  # Byte kipi
    uz_bit = 8 if v <= 9 else 16
    uzunluk = int(veri_bitleri[4:4 + uz_bit], 2)
    bas = 4 + uz_bit
    ham = bytes(int(veri_bitleri[bas + 8 * i:bas + 8 * (i + 1)], 2) for i in range(uzunluk))
    return v, maske, ham.decode("utf-8")


@pytest.mark.parametrize("metin,beklenen_surum", [
    ("https://a.tr/1", 1),                                                   # 14 B -> V1
    ("https://portal.ornek.edu.tr/c/1", 2),                                  # 31 B -> V2
    ("https://portal.ornek.edu.tr/cozumler/" + "a" * 14, 3),                 # 53 B -> V3
    ("https://portal.ornek.edu.tr/cozumler/" + "a" * 32, 4),                 # 71 B -> V4
    ("https://portal.ornek.edu.tr/cozumler/" + "b" * 60, 5),                 # 99 B -> V5
    ("https://portal.ornek.edu.tr/cozumler/" + "c" * 85, 6),                 # 124 B -> V6 (2 blok)
    ("https://portal.ornek.edu.tr/cozumler/" + "d" * 110, 7),                # 149 B -> V7 (sürüm bilgisi)
    ("https://portal.ornek.edu.tr/cozumler/çözüm-" + "e" * 215, 10),         # V10 (2 grup + 16-bit uzunluk + UTF-8)
])
def test_qr_matris_roundtrip_ve_degismezler(metin, beklenen_surum):
    m = qr.qr_matris(metin)
    assert len(m) == 17 + 4 * beklenen_surum
    v, _, cozulen = _qr_dogrula_ve_coz(m)
    assert v == beklenen_surum
    assert cozulen == metin
    assert qr.qr_matris(metin) == m  # deterministik


def test_qr_matris_bilinen_vektor_ve_sinir():
    assert qr._bch_bicim(0) == 0x77C4  # ISO/IEC 18004 Tablo C.1: L + maske 0
    assert qr._bch_surum(7) == 0x07C94  # ISO/IEC 18004 Tablo D.1: Sürüm 7
    with pytest.raises(ValueError):
        qr.qr_matris("x" * 272)


# ---------- İpucu modu (Solution, slide_engine, kalem, manim) ----------
def _bolum_basliklari(mp4: Path) -> list[tuple[str, float]]:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(mp4)],
                       capture_output=True, text=True, check=True)
    return [(c["tags"]["title"], float(c["start_time"])) for c in json.loads(r.stdout)["chapters"]]


def test_slayt_ipucu_bolum0_ve_geriye_uyumluluk(env, tmp_path, monkeypatch):
    wav = tmp_path / "ton.wav"
    wav.write_bytes(tone_wav_bytes(1.0))
    okunan: list[str] = []
    monkeypatch.setattr(slide_engine, "synthesize", lambda text: (okunan.append(text), wav)[1])

    # İpucu yok -> mevcut davranış korunur
    sol_yok = load("tarih")
    assert sol_yok.ipucu is None
    out_yok = slide_engine.render_slides(sol_yok, tmp_path / "yok")
    ch_yok = _bolum_basliklari(out_yok)
    assert [t for t, _ in ch_yok] == [s.title for s in sol_yok.steps] + ["Cevap"]

    # İpucu var -> Bölüm 0 "İpucu" eklenir, soru görseli varsa korunur
    okunan.clear()
    sol_var = sol_yok.model_copy(update={"ipucu": "Önce [en]Malazgirt[/en] savaşının sonucunu düşün."})
    w_var = tmp_path / "var"
    w_var.mkdir()
    Image.new("RGB", (600, 800), "#336699").save(w_var / "soru.jpg")
    out_var = slide_engine.render_slides(sol_var, w_var)
    ch_var = _bolum_basliklari(out_var)
    assert [t for t, _ in ch_var] == ["İpucu"] + [s.title for s in sol_var.steps] + ["Cevap"]
    assert ch_var[0][1] == 0.0 and ch_var[1][1] > 1.5
    assert okunan[0] == sol_var.ipucu  # TTS [en] işaretini olduğu gibi alır
    assert (w_var / "cards" / "card_0.png").is_file()


def test_kalem_plan_temizle_ve_sesler_ipucu(env, tmp_path, monkeypatch):
    # İpucu yok / boş / str değil -> None
    assert kalem_plan.temizle(ornek_plan())["ipucu"] is None
    assert kalem_plan.temizle(ornek_plan(ipucu="   "))["ipucu"] is None
    assert kalem_plan.temizle(ornek_plan(ipucu=123))["ipucu"] is None
    assert kalem_plan.temizle(ornek_plan(ipucu=None))["ipucu"] is None

    # Geçerli ipucu -> kırpılır, en çok 240 karakter
    uzun = "  " + ("a" * 300) + "  "
    t = kalem_plan.temizle(ornek_plan(ipucu=uzun))
    assert t["ipucu"] == "a" * 240

    # _sesler ipucu varsa ipucu_ses üretir, yoksa eklemez
    wav = tmp_path / "t.wav"
    wav.write_bytes(tone_wav_bytes(0.5))
    monkeypatch.setattr(kalem_motor, "synthesize", lambda text: wav)

    p1 = kalem_plan.temizle(ornek_plan(ipucu="Üçgendeki ikizkenarlığı incele."))
    kalem_motor._sesler(p1, tmp_path / "w1" if (tmp_path / "w1").mkdir() is None else tmp_path)
    assert "ipucu_ses" in p1 and (tmp_path / "w1" / p1["ipucu_ses"]).is_file()

    p2 = kalem_plan.temizle(ornek_plan())
    (tmp_path / "w2").mkdir()
    kalem_motor._sesler(p2, tmp_path / "w2")
    assert "ipucu_ses" not in p2


def test_manim_prepare_ipucu(env, tmp_path, monkeypatch):
    wav = tmp_path / "t.wav"
    wav.write_bytes(tone_wav_bytes(0.5))
    monkeypatch.setattr(manim_engine, "synthesize", lambda text: wav)

    sol = load("matematik").model_copy(update={"ipucu": "Çarpımları altı, toplamları eksi beş olan iki sayı ara."})
    w = tmp_path / "m"
    w.mkdir()
    data = manim_engine.prepare(sol, w)
    assert data["ipucu"] == sol.ipucu
    assert (w / "voice" / f"{manim_engine.voice_key(sol.ipucu)}.wav").is_file()


def test_kalem_ve_manim_ipucu_paralel_render(env, tmp_path, monkeypatch):
    """Gerçek Manim paralel render: kalem ve şablon yolunda Bölüm 0 'İpucu' ve PARCA dikişsizliği."""
    import time
    from server import kalem
    from server.engines import sandbox
    from tests.test_engines import assert_ses_senkron

    wav = tmp_path / "ton.wav"
    wav.write_bytes(tone_wav_bytes(0.8))
    monkeypatch.setattr(kalem_motor, "synthesize", lambda text: wav)
    monkeypatch.setattr(manim_engine, "synthesize", lambda text: wav)

    # 1) Kalem yolu: İpucu + 1 adım + Cevap = 3 bölüm
    gorsel = tmp_path / "soru.png"
    Image.new("RGB", (400, 300), "white").save(gorsel)
    p = kalem_plan.temizle(ornek_plan(ipucu="Önce kenar oranlarını karşılaştır."))
    monkeypatch.setattr(kalem, "bekle", lambda ad, t: p if ad == "plan" else None)
    monkeypatch.setattr(kalem, "gorsel", lambda: gorsel)
    kw = tmp_path / "kw"
    kw.mkdir()
    sol_k = load("matematik").model_copy(update={"final_answer": "B) 48", "ipucu": None})
    out_k = kalem_motor.render_kalem(sol_k, kw, time.monotonic() + 240)
    assert [t for t, _ in _bolum_basliklari(out_k)] == ["İpucu", "Verilenler", "Cevap"]
    tek_k = tmp_path / "tek_k"
    tek_k.mkdir()
    ref_k = sandbox.run_manim(kw / "sahne.py", "KalemSahnesi", tek_k, 180,
                              extra_env={"PLAN": str(kw / "plan.json")})
    assert ref_k.ok
    assert_ses_senkron(out_k, ref_k.mp4)

    # 2) Manim şablon yolu: İpucu + 1 adım + Cevap = 3 bölüm
    sol_m = Solution(
        subject="Matematik", topic="Denklem", question="x - 2 = 0", readable=True, confidence=0.95,
        ipucu="Sabiti eşitliğin diğer tarafına geçir.",
        steps=[{"title": "Düzenle", "explanation": "x yalnız bırakılır.", "visual_type": "text",
                "math": None, "narration": "İks yalnız bırakılır."}],
        final_answer="x = 2",
        verification={"verified": True, "method": "sympy"},
    )
    mw = tmp_path / "mw"
    mw.mkdir()
    out_m = manim_engine.render_manim(sol_m, mw, budget=240)
    assert [t for t, _ in _bolum_basliklari(out_m)] == ["İpucu", "Düzenle", "Cevap"]
    tek_m = tmp_path / "tek_m"
    tek_m.mkdir()
    ref_m = sandbox.run_manim(mw / "manim_template.py", "CozumSahnesi", tek_m, 180)
    assert ref_m.ok
    assert_ses_senkron(out_m, ref_m.mp4)


# ---------- Yardımcı: tamamlanmış iş üret ----------
def _tamamla(client, tahta_id="10A-tahta", subject="Matematik", topic="İkinci dereceden denklem",
             ipucu="Çarpımları altı, toplamları eksi beş olan iki sayıyı bul.",
             final_answer="x = 2 veya x = 3") -> str:
    r = post_img(client, tahta_id=tahta_id)
    assert r.status_code == 200
    jid = r.json()["job_id"]
    job = db.claim_job()
    assert job and job["id"] == jid

    def sahte_analiz(_path, models=None):
        return Solution(
            subject=subject, topic=topic, question="x^2 - 5x + 6 = 0",
            readable=True, confidence=0.95, ipucu=ipucu,
            steps=[{"title": "Çarpanlara ayır", "explanation": "(x-2)(x-3)=0", "visual_type": "factorization",
                    "math": "(x-2)(x-3)=0", "narration": "Denklemi çarpanlarına ayırıyoruz."}],
            final_answer=final_answer,
            verification={"verified": True, "method": "sympy"},
        )

    ctx = processor.Context(sahte_analiz, processor.fake_render, "fake")
    processor.run_job(job, ctx)
    return jid


# ---------- Geri bildirim + PORTAL_VIDEO_URL ----------
def test_geri_bildirim_portal_url_bos_ve_dolu(client, env):
    jid = _tamamla(client)

    # PORTAL_VIDEO_URL boş -> yayin_url ve qr dönmez
    r = client.post(f"/api/geri-bildirim/{jid}", json={"tur": "begen"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "tur": "begen"}

    # PORTAL_VIDEO_URL dolu -> begen için yayin_url + qr döner, begenme için dönmez
    env.setenv("PORTAL_VIDEO_URL", "https://portal.ornek.edu.tr/cozumler/{job_id}")
    get_settings.cache_clear()

    r_begen = client.post(f"/api/geri-bildirim/{jid}", json={"tur": "begen"})
    assert r_begen.status_code == 200
    body = r_begen.json()
    beklenen_url = f"https://portal.ornek.edu.tr/cozumler/{jid}"
    assert body["ok"] is True and body["tur"] == "begen"
    assert body["yayin_url"] == beklenen_url
    assert body["qr"] == qr.qr_matris(beklenen_url)
    assert _qr_dogrula_ve_coz(body["qr"])[2] == beklenen_url

    r_begenme = client.post(f"/api/geri-bildirim/{jid}", json={"tur": "begenme"})
    assert r_begenme.status_code == 200
    assert r_begenme.json() == {"ok": True, "tur": "begenme"}


# ---------- Yayın API (/api/yayin*) ----------
def test_yayin_uc_noktalari_ve_erisim_denetimi(client, env):
    # 1) Beğenilen Matematik işi
    j_mat = _tamamla(client, tahta_id="gizli-tahta-9A", subject="Matematik",
                     topic="İkinci dereceden denklem", ipucu="Çarpanları düşün.")
    client.post(f"/api/geri-bildirim/{j_mat}", json={"tur": "begen"})

    # 2) Beğenilen Tarih işi
    j_tar = _tamamla(client, tahta_id="gizli-tahta-11B", subject="Tarih",
                     topic="Malazgirt Savaşı", ipucu="1071 yılını hatırla.", final_answer="1071")
    client.post(f"/api/geri-bildirim/{j_tar}", json={"tur": "begen"})

    # 3) Beğenilmemiş (işaretsiz) tamamlanmış iş
    j_isaretsiz = _tamamla(client, tahta_id="gizli-tahta-10C")

    # 4) Beğenilmemiş (begenme) tamamlanmış iş
    j_begenme = _tamamla(client, tahta_id="gizli-tahta-10D")
    client.post(f"/api/geri-bildirim/{j_begenme}", json={"tur": "begenme"})

    # 5) İşleniyor (processing) + beğenilmiş gibi işaretli iş
    r_proc = post_img(client, tahta_id="gizli-tahta-12A")
    j_proc = r_proc.json()["job_id"]
    db.claim_job()
    client.post(f"/api/geri-bildirim/{j_proc}", json={"tur": "begen"})

    # 6) Beğenilmiş ama video dosyası silinmiş iş
    j_silik = _tamamla(client, tahta_id="gizli-tahta-12B")
    client.post(f"/api/geri-bildirim/{j_silik}", json={"tur": "begen"})
    Path(db.get_job(j_silik)["video_path"]).unlink()

    # Liste: yalnız beğenilen + tamamlanmış + videosu olanlar
    r = client.get("/api/yayin")
    assert r.status_code == 200
    liste = r.json()
    assert {x["job_id"] for x in liste} == {j_mat, j_tar}
    for oge in liste:
        assert set(oge.keys()) == {
            "job_id", "subject", "topic", "final_answer", "duration_sec", "created_at", "soru_var", "ipucu",
        }
        assert "tahta_id" not in oge and "video_path" not in oge and "image_path" not in oge
        assert oge["soru_var"] is True and oge["duration_sec"] > 0

    # Ders ve Türkçe büyük/küçük harf duyarsız arama filtresi
    r_ders = client.get("/api/yayin", params={"ders": "Tarih"})
    assert [x["job_id"] for x in r_ders.json()] == [j_tar]
    r_q = client.get("/api/yayin", params={"q": "ikinci"})
    assert [x["job_id"] for x in r_q.json()] == [j_mat]

    # Detay: PORTAL_VIDEO_URL boşken yayin_url/qr yok; doluyken var
    r_det = client.get(f"/api/yayin/{j_mat}")
    assert r_det.status_code == 200
    det = r_det.json()
    assert det["job_id"] == j_mat
    assert det["question"] == "x^2 - 5x + 6 = 0"
    assert det["ipucu"] == "Çarpanları düşün."
    assert det["adimlar"] == [{"baslik": "Çarpanlara ayır", "aciklama": "(x-2)(x-3)=0"}]
    assert "tahta_id" not in det and "video_path" not in det and "image_path" not in det
    assert "yayin_url" not in det and "qr" not in det

    env.setenv("PORTAL_VIDEO_URL", "https://portal.ornek.edu.tr/cozumler/{job_id}")
    get_settings.cache_clear()
    det2 = client.get(f"/api/yayin/{j_mat}").json()
    assert det2["yayin_url"] == f"https://portal.ornek.edu.tr/cozumler/{j_mat}"
    assert _qr_dogrula_ve_coz(det2["qr"])[2] == det2["yayin_url"]

    # Video: 200 ve Range -> 206
    rv = client.get(f"/api/yayin/{j_mat}/video")
    assert rv.status_code == 200 and rv.headers["content-type"].startswith("video/mp4")
    assert len(rv.content) > 100
    rv_range = client.get(f"/api/yayin/{j_mat}/video", headers={"Range": "bytes=0-15"})
    assert rv_range.status_code == 206 and len(rv_range.content) == 16

    # Soru görseli: JPEG
    rs = client.get(f"/api/yayin/{j_mat}/soru")
    assert rs.status_code == 200 and rs.headers["content-type"] == "image/jpeg"
    assert rs.content[:2] == b"\xff\xd8"

    # Yetkisiz / beğenilmemiş / işleniyor / videosuz / olmayan -> 404
    for jid in (j_isaretsiz, j_begenme, j_proc, "olmayan-id"):
        assert client.get(f"/api/yayin/{jid}").status_code == 404
        assert client.get(f"/api/yayin/{jid}/video").status_code == 404
        assert client.get(f"/api/yayin/{jid}/soru").status_code == 404
    assert client.get(f"/api/yayin/{j_silik}").status_code == 404
    assert client.get(f"/api/yayin/{j_silik}/video").status_code == 404

    # API_TOKEN koruması
    env.setenv("API_TOKEN", "gizli-test-anahtari")
    get_settings.cache_clear()
    assert client.get("/api/yayin").status_code == 401
    assert client.get("/api/yayin", headers={"X-Token": "gizli-test-anahtari"}).status_code == 200
