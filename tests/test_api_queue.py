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
    assert body["llm"] is body["ollama"] is body["tts"] is False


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
    assert s.TTS_URL == "http://bilgehan.local:8122" and s.API_TOKEN == ""


def test_startup_recovers_unexpired_processing(client):
    a = post_img(client).json()["job_id"]
    db.claim_job()  # lease henüz dolmadı
    assert db.recover_expired() == 0
    assert db.recover_expired(all_processing=True) == 1
    assert db.get_job(a)["status"] == "queued"
    db.claim_job()  # attempts=2
    db.recover_expired(all_processing=True)
    assert db.get_job(a)["status"] == "failed"
