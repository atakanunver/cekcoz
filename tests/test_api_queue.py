import os
import sys
import subprocess
import time
from datetime import datetime, timedelta, timezone

from server import database as db
from server.config import get_settings
from server.worker import main as wmain
from server.worker.processor import UNREADABLE_MSG, Context, build_context, fake_analyze, fake_render, run_job
from tests.conftest import png_bytes, post_img


def streams(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return set(r.stdout.split())


def work_one():
    job = db.claim_job()
    run_job(job, build_context())
    return db.get_job(job["id"])


def test_post_queues(client):
    r = post_img(client)
    assert r.status_code == 200
    j = r.json()
    assert j["status"] == "queued"
    assert db.get_job(j["job_id"])["status"] == "queued"
    assert client.get(f"/api/durum/{j['job_id']}").json()["status"] == "queued"
    assert client.get("/api/durum/yok").status_code == 404
    assert client.get(f"/api/video/{j['job_id']}").status_code == 409


def test_worker_process_completes(client):
    """Gerçek worker döngüsü (spawn süreci) ile."""
    jid = post_img(client).json()["job_id"]
    procs = {}
    deadline = time.time() + 90
    while time.time() < deadline:
        wmain.tick(procs)
        if db.get_job(jid)["status"] in ("completed", "failed"):
            break
        time.sleep(0.5)
    job = db.get_job(jid)
    assert job["status"] == "completed", job
    assert streams(job["video_path"]) == {"h264", "aac"}
    r = client.get(f"/api/video/{jid}")
    assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
    assert client.get(f"/api/video/{jid}", headers={"Range": "bytes=0-9"}).status_code == 206
    meta = client.get(f"/api/video/{jid}/bilgi").json()
    assert meta["resolution"] == "1920x1080" and meta["subject"] == "Matematik"
    assert client.get("/api/gecmis").json()[0]["job_id"] == jid
    assert "video_path" not in client.get("/api/gecmis").json()[0]


def test_istek_id_dedup(client):
    a = post_img(client, istek_id="abc").json()["job_id"]
    assert post_img(client, istek_id="abc").json()["job_id"] == a


def test_two_jobs_sequential(client):
    a = post_img(client).json()["job_id"]
    b = post_img(client, png_bytes((30, 30))).json()["job_id"]
    assert a != b
    first, second = work_one(), work_one()
    assert (first["id"], second["id"]) == (a, b)  # en eski önce
    for j in (first, second):
        assert j["status"] == "completed"
        assert j["video_path"].endswith(f"{j['id']}.mp4")
    assert first["video_path"] != second["video_path"]


def test_kucuk_kirpinti_buyutulur(client):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (400, 250), "white").save(buf, "PNG")
    r = client.post("/api/coz", files={"image": ("x.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200
    with Image.open(db.get_job(r.json()["job_id"])["image_path"]) as im:
        assert im.size == (1600, 1000)


def test_bad_image_and_size(client, env):
    assert client.post("/api/coz", files={"image": ("x.png", b"not an image", "image/png")}).status_code == 400
    assert post_img(client, png_bytes((8001, 10))).status_code == 400
    env.setenv("MAX_UPLOAD_MB", "0")
    get_settings.cache_clear()
    assert post_img(client).status_code == 413


def test_lease_recovery(client):
    jid = post_img(client).json()["job_id"]
    db.claim_job()
    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    with db.connect() as c:
        c.execute("UPDATE jobs SET lease_until=? WHERE id=?", (past, jid))
    assert db.recover_expired() == 1
    assert db.get_job(jid)["status"] == "queued"
    db.claim_job()  # attempts=2
    with db.connect() as c:
        c.execute("UPDATE jobs SET lease_until=? WHERE id=?", (past, jid))
    db.recover_expired()
    assert db.get_job(jid)["status"] == "failed"


def test_unreadable_fails(client):
    jid = post_img(client).json()["job_id"]
    job = db.claim_job()
    ctx = Context(lambda p: fake_analyze(p).model_copy(update={"readable": False}), fake_render, "fake")
    run_job(job, ctx)
    j = db.get_job(jid)
    assert j["status"] == "failed" and j["message"] == UNREADABLE_MSG and j["error_detail"]
    assert j["video_path"] is None


def test_empty_video_never_completed(client):
    jid = post_img(client).json()["job_id"]

    def empty_render(sol, wd):
        p = wd / "e.mp4"
        p.touch()
        return p

    run_job(db.claim_job(), Context(fake_analyze, empty_render, "fake"))
    assert db.get_job(jid)["status"] == "failed"


def test_cancel(client):
    jid = post_img(client).json()["job_id"]
    assert client.delete(f"/api/is/{jid}").json()["status"] == "cancelled"
    assert db.claim_job() is None


def test_token(client, env):
    env.setenv("API_TOKEN", "gizli")
    get_settings.cache_clear()
    assert post_img(client).status_code == 401
    assert client.get("/api/gecmis").status_code == 401
    assert client.get("/api/saglik").status_code == 200
    ok = client.post("/api/coz", files={"image": ("x.png", png_bytes(), "image/png")}, headers={"X-Token": "gizli"})
    assert ok.status_code == 200


def test_saglik_mocked(client, env):
    import httpx

    def boom(*a, **k):
        raise httpx.ConnectError("kapalı")

    env.setattr(httpx, "get", boom)
    r = client.get("/api/saglik")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False and body["db"] is True and body["ffmpeg"] is True
    assert body["llm"] is body["tts"] is False


def test_no_fake_fallback_when_real_missing(client, env):
    env.setenv("CEKCOZ_FAKE", "0")
    env.setitem(sys.modules, "server.ai", None)  # import ImportError verir
    env.setitem(sys.modules, "server.engines", None)
    get_settings.cache_clear()
    jid = post_img(client).json()["job_id"]
    run_job(db.claim_job(), build_context())
    j = db.get_job(jid)
    assert j["status"] == "failed" and j["message"] == "Çözüm servisi hazır değil." and j["video_path"] is None


def test_empty_env_values_use_defaults(env, tmp_path):
    for k in ("APP_PORT", "MAX_WORKERS", "JOB_TIMEOUT", "RETENTION_DAYS", "TTS_URL"):
        env.setenv(k, "")
    get_settings.cache_clear()
    s = get_settings()
    assert (s.APP_PORT, s.MAX_WORKERS, s.JOB_TIMEOUT, s.RETENTION_DAYS) == (8140, 1, 300, 7)
    assert s.TTS_URL == "http://localhost:8122" and s.API_TOKEN == ""


def test_startup_recovers_unexpired_processing(client):
    a = post_img(client).json()["job_id"]
    db.claim_job()  # lease henüz dolmadı
    assert db.recover_expired() == 0
    assert db.recover_expired(all_processing=True) == 1
    assert db.get_job(a)["status"] == "queued"
    db.claim_job()  # attempts=2
    db.recover_expired(all_processing=True)
    assert db.get_job(a)["status"] == "failed"


def _bitmis_is(client):
    jid = post_img(client).json()["job_id"]
    assert work_one()["status"] == "completed"
    return jid


def test_asama_loglari_ve_sureler(client, caplog):
    caplog.set_level("INFO")
    jid = _bitmis_is(client)
    meta = client.get(f"/api/video/{jid}/bilgi").json()
    assert {"vision", "toplam"} <= set(meta["sureler"]) and meta["sureler"]["toplam"] >= 0
    assert meta["resolution"] == "1920x1080" and meta["subject"] == "Matematik"
    satirlar = [r.getMessage() for r in caplog.records if "aşama=" in r.getMessage()]
    assert any(s.startswith(f"job {jid[:8]} aşama=vision süre=") for s in satirlar)
    assert any("aşama=toplam" in s for s in satirlar)
    assert (get_settings().OUTPUT_DIR / f"{jid}.json").is_file()


def test_hata_logu(client, caplog):
    def bozuk(_p):
        raise RuntimeError("patladı")
    jid = post_img(client).json()["job_id"]
    run_job(db.claim_job(), Context(bozuk, fake_render, "fake"))
    assert any(f"job {jid[:8]} HATA aşama=vision süre=" in r.getMessage() and r.levelname == "WARNING"
               for r in caplog.records)


def test_geri_bildirim(client, caplog):
    jid = _bitmis_is(client)
    assert client.get("/api/gecmis").json()[0]["geri_bildirim"] is None
    r = client.post(f"/api/geri-bildirim/{jid}", json={"tur": "yanlis", "not": "cevap 3 olmalı"})
    assert r.status_code == 200 and r.json() == {"ok": True, "tur": "begenme"}  # yanlis -> begenme
    assert client.post(f"/api/geri-bildirim/{jid}", json={"tur": "begenme"}).status_code == 200  # idempotent
    assert client.get("/api/gecmis").json()[0]["geri_bildirim"] == "begenme"
    assert any("GERI BILDIRIM" in r.getMessage() and f"job={jid}" in r.getMessage() and "tur=begenme" in r.getMessage()
               and r.levelname == "WARNING" for r in caplog.records)
    assert client.post("/api/geri-bildirim/yok", json={"tur": "begen"}).status_code == 404
    assert client.post(f"/api/geri-bildirim/{jid}", json={"tur": "doğru"}).status_code in (400, 422)
    assert client.post(f"/api/geri-bildirim/{jid}", json={"tur": "begen", "not": "x" * 501}).status_code in (400, 422)


def test_geri_bildirim_degistirilebilir(client):
    jid = _bitmis_is(client)
    assert client.post(f"/api/geri-bildirim/{jid}", json={"tur": "begen"}).json() == {"ok": True, "tur": "begen"}
    assert client.get("/api/gecmis").json()[0]["geri_bildirim"] == "begen"
    assert client.post(f"/api/geri-bildirim/{jid}", json={"tur": "begenme"}).json()["tur"] == "begenme"
    assert client.get("/api/gecmis").json()[0]["geri_bildirim"] == "begenme"
    assert client.post(f"/api/geri-bildirim/{jid}", json={"tur": "begen"}).status_code == 200
    assert client.get("/api/gecmis").json()[0]["geri_bildirim"] == "begen"


def test_gecmis_tahta_suzme_ve_alanlar(client):
    a = post_img(client, tahta_id="t1").json()["job_id"]
    assert work_one()["status"] == "completed"
    b = post_img(client, tahta_id="t2").json()["job_id"]
    assert [r["job_id"] for r in client.get("/api/gecmis").json()] == [b, a]  # en yeni önce
    assert [r["job_id"] for r in client.get("/api/gecmis", params={"tahta_id": "t1"}).json()] == [a]
    assert client.get("/api/gecmis", params={"tahta_id": "yok"}).json() == []
    assert len(client.get("/api/gecmis", params={"limit": 1}).json()) == 1
    r = client.get("/api/gecmis", params={"tahta_id": "t1"}).json()[0]
    assert r["topic"] == "İkinci dereceden denklem" and r["final_answer"] == "x = 2 veya x = 3"
    assert r["geri_bildirim"] is None and r["video_var"] is True and r["soru_url"] == f"/api/is/{a}/soru"
    q = client.get("/api/gecmis", params={"tahta_id": "t2"}).json()[0]  # henüz işlenmedi
    assert q["topic"] is None and q["final_answer"] is None and q["video_var"] is False and q["soru_url"]
    os.unlink(db.get_job(a)["video_path"])
    assert client.get("/api/gecmis", params={"tahta_id": "t1"}).json()[0]["video_var"] is False
    os.unlink(db.get_job(a)["image_path"])
    assert client.get("/api/gecmis", params={"tahta_id": "t1"}).json()[0]["soru_url"] is None


def test_soru_gorseli(client):
    import io
    from PIL import Image
    jid = post_img(client, data=png_bytes((2400, 1200))).json()["job_id"]
    r = client.get(f"/api/is/{jid}/soru")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    im = Image.open(io.BytesIO(r.content))
    assert im.format == "JPEG" and im.size == (800, 400)
    assert client.get("/api/is/yok/soru").status_code == 404
    os.unlink(db.get_job(jid)["image_path"])
    assert client.get(f"/api/is/{jid}/soru").status_code == 404


def test_soru_token(client, env):
    env.setenv("API_TOKEN", "gizli")
    get_settings.cache_clear()
    assert client.get("/api/is/x/soru").status_code == 401


def test_geri_bildirim_token(client, env):
    env.setenv("API_TOKEN", "gizli")
    get_settings.cache_clear()
    assert client.post("/api/geri-bildirim/x", json={"tur": "begen"}).status_code == 401


def _is_dosyalari(client, tur=None, saat_once=0.0, dosya_yasi_gun=8):
    """Bitmiş iş + mp4/json/görsel (eski zaman damgalı); tur verilirse geri bildirimi saat_once saat önceye yazar."""
    from datetime import datetime, timedelta, timezone
    from contextlib import closing
    s = get_settings()
    jid = _bitmis_is(client)
    if tur:
        db.save_feedback(jid, tur, None)
        with closing(db.connect()) as c:
            c.execute("UPDATE geri_bildirim SET created_at=? WHERE job_id=?",
                      ((datetime.now(timezone.utc) - timedelta(hours=saat_once)).isoformat(), jid))
    dosyalar = [s.OUTPUT_DIR / f"{jid}.mp4", s.OUTPUT_DIR / f"{jid}.json", s.TEMP_DIR / "uploads" / f"{jid}.png"]
    for p in dosyalar:
        p.touch()
        t = time.time() - dosya_yasi_gun * 86400
        os.utime(p, (t, t))
    return dosyalar


def test_temizlik_saklama_kurallari(client):
    from server.utils.files import cleanup_old
    kal_begenme = _is_dosyalari(client, "begenme", 24 * 30, dosya_yasi_gun=30)  # 👎 inceleme için saklanır
    kal_begen = _is_dosyalari(client, "begen", 24 * 30, dosya_yasi_gun=30)
    sil_isaretsiz = _is_dosyalari(client)
    kal_yeni = _is_dosyalari(client, dosya_yasi_gun=1)
    cleanup_old()
    assert not any(p.exists() for p in sil_isaretsiz if p.parent.name != "uploads")  # mp4/json silinir
    assert all(p.exists() for p in sil_isaretsiz if p.parent.name == "uploads")  # ekran görüntüsü hiç silinmez
    assert all(p.exists() for p in kal_begenme + kal_begen + kal_yeni)
    assert len(client.get("/api/gecmis").json()) == 4


def test_dhash_ayni_soru_kirpma_ve_farkli_soru(tmp_path):
    from pathlib import Path
    from PIL import Image, ImageOps
    from server.utils.files import DHASH_ESIK, dhash, dhash_mesafe
    fdir = Path(__file__).parent / "fixtures"
    h_denklem = dhash(fdir / "denklem.png")
    h_tarih = dhash(fdir / "tarih.png")
    assert dhash_mesafe(h_denklem, h_tarih) > DHASH_ESIK
    genis = tmp_path / "denklem_genis.png"
    ImageOps.expand(Image.open(fdir / "denklem.png"), border=(40, 20, 70, 50), fill="white").save(genis)
    assert dhash_mesafe(h_denklem, dhash(genis)) <= DHASH_ESIK


def test_ayni_soru_2_ve_3_gonderimde_farkli_model_cozer(client, env):
    import io
    import json
    from contextlib import closing
    from pathlib import Path
    from PIL import Image, ImageOps
    from server.utils import zaman

    env.setenv("VISION_MODELS", "m1,m2,m3")
    get_settings.cache_clear()
    fdir = Path(__file__).parent / "fixtures"
    ham = (fdir / "denklem.png").read_bytes()
    buf = io.BytesIO()
    ImageOps.expand(Image.open(fdir / "denklem.png"), border=(35, 25, 60, 40), fill="white").save(buf, "PNG")
    genis = buf.getvalue()

    secilen = []

    def sahte_analiz(path, models=None):
        liste = models or [x.strip() for x in get_settings().VISION_MODELS.split(",")]
        secilen.append(liste[0])
        zaman.RAPOR["model"] = liste[0]
        return fake_analyze(path)

    ctx = Context(sahte_analiz, fake_render, "fake")

    def gonder_ve_calistir(veri, tahta):
        jid = post_img(client, data=veri, tahta_id=tahta).json()["job_id"]
        run_job(db.claim_job(), ctx)
        j = db.get_job(jid)
        assert j["status"] == "completed"
        return jid, json.loads(j["meta_json"])["model"]

    j1, m1 = gonder_ve_calistir(ham, "fenlab")
    j2, m2 = gonder_ve_calistir(genis, "fenlab")  # aynı soru, farklı kenar boşluğu -> 2. model
    j3, m3 = gonder_ve_calistir(ham, "fenlab")    # 3. gönderim -> 3. model
    _, m_baska_tahta = gonder_ve_calistir(ham, "vestel9b")  # başka tahta -> 1. model
    assert [m1, m2, m3] == ["m1", "m2", "m3"]
    assert m_baska_tahta == "m1"

    # 30 dk penceresi dolunca tekrar 1. modele döner
    eski = (datetime.now(timezone.utc) - timedelta(minutes=35)).isoformat()
    with closing(db.connect()) as c:
        c.execute("UPDATE jobs SET created_at=? WHERE id IN (?,?,?)", (eski, j1, j2, j3))
    _, m_sonra = gonder_ve_calistir(ham, "fenlab")
    assert m_sonra == "m1"


def test_db_eski_sema_gorsel_hash_eklenir(env):
    from contextlib import closing
    with closing(db.connect()) as c:
        c.execute("DROP TABLE jobs")
        c.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    db.init_db()
    with closing(db.connect()) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
    assert "gorsel_hash" in cols


