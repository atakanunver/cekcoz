"""Kalıcı iş kuyruğu: SQLite (WAL), stdlib sqlite3."""
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timedelta, timezone

from server.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    istek_id TEXT UNIQUE,
    tahta_id TEXT,
    status TEXT NOT NULL,
    stage TEXT,
    progress INTEGER NOT NULL DEFAULT 0,
    subject TEXT,
    message TEXT NOT NULL DEFAULT '',
    error_detail TEXT,
    image_path TEXT,
    video_path TEXT,
    meta_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    lease_until TEXT,
    attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at);
"""
MAX_ATTEMPTS = 2
LEASE_LOST_MSG = "Çözüm tamamlanamadı, lütfen tekrar deneyin."


def now_iso(delta_s: float = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=delta_s)).isoformat()


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(get_settings().DB_PATH, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


def init_db() -> None:
    with closing(connect()) as c:
        c.executescript(SCHEMA)


def new_job_id() -> str:
    return uuid.uuid4().hex


def create_job(job_id: str, image_path: str, tahta_id: str | None, istek_id: str | None) -> None:
    """istek_id çakışırsa sqlite3.IntegrityError fırlatır."""
    now = now_iso()
    with closing(connect()) as c:
        c.execute(
            "INSERT INTO jobs (id, istek_id, tahta_id, status, message, image_path, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (job_id, istek_id, tahta_id, "queued", "Soru alındı, çözüm hazırlanıyor", image_path, now, now),
        )


def get_job(job_id: str) -> dict | None:
    with closing(connect()) as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def get_by_istek(istek_id: str) -> dict | None:
    with closing(connect()) as c:
        row = c.execute("SELECT * FROM jobs WHERE istek_id=?", (istek_id,)).fetchone()
    return dict(row) if row else None


def list_recent(limit: int) -> list[dict]:
    with closing(connect()) as c:
        rows = c.execute(
            "SELECT id, tahta_id, status, stage, progress, subject, message, created_at, updated_at"
            " FROM jobs ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def claim_job() -> dict | None:
    """En eski queued işi atomik olarak processing yapar."""
    lease = now_iso(get_settings().JOB_TIMEOUT + 60)
    with closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            row = c.execute(
                "SELECT * FROM jobs WHERE status='queued' ORDER BY created_at, rowid LIMIT 1"
            ).fetchone()
            if row is None:
                c.execute("COMMIT")
                return None
            c.execute(
                "UPDATE jobs SET status='processing', stage=NULL, progress=0, message=?, lease_until=?,"
                " attempts=attempts+1, updated_at=? WHERE id=?",
                ("Çözüm hazırlanıyor", lease, now_iso(), row["id"]),
            )
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise
    return get_job(row["id"])


def recover_expired(all_processing: bool = False) -> int:
    """Lease süresi geçmiş (all_processing=True: tüm) processing işleri kuyruğa geri koyar ya da failed yapar."""
    now = now_iso()
    cutoff = "9999" if all_processing else now  # ISO metin karşılaştırması
    with closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute(
            "UPDATE jobs SET status='queued', stage=NULL, progress=0, lease_until=NULL, updated_at=?,"
            " message='Soru alındı, çözüm hazırlanıyor'"
            " WHERE status='processing' AND lease_until < ? AND attempts < ?", (now, cutoff, MAX_ATTEMPTS))
        n = c.execute("SELECT changes()").fetchone()[0]
        c.execute(
            "UPDATE jobs SET status='failed', lease_until=NULL, updated_at=?, message=?,"
            " error_detail='lease expired, max attempts reached'"
            " WHERE status='processing' AND lease_until < ?", (now, LEASE_LOST_MSG, cutoff))
        n += c.execute("SELECT changes()").fetchone()[0]
        c.execute("COMMIT")
    return n


def update_progress(job_id: str, stage: str, progress: int, subject: str | None = None) -> bool:
    """False dönerse iş artık processing değildir (iptal edilmiş)."""
    with closing(connect()) as c:
        cur = c.execute(
            "UPDATE jobs SET stage=?, progress=?, subject=COALESCE(?, subject), updated_at=?"
            " WHERE id=? AND status='processing'", (stage, progress, subject, now_iso(), job_id))
        return cur.rowcount == 1


def complete_job(job_id: str, video_path: str, meta: dict) -> bool:
    with closing(connect()) as c:
        cur = c.execute(
            "UPDATE jobs SET status='completed', stage='final_validation', progress=100, video_path=?,"
            " meta_json=?, message='Video hazır', lease_until=NULL, updated_at=?"
            " WHERE id=? AND status='processing'",
            (video_path, json.dumps(meta, ensure_ascii=False), now_iso(), job_id))
        return cur.rowcount == 1


def fail_job(job_id: str, message: str, detail: str = "") -> bool:
    with closing(connect()) as c:
        cur = c.execute(
            "UPDATE jobs SET status='failed', message=?, error_detail=?, lease_until=NULL, updated_at=?"
            " WHERE id=? AND status='processing'", (message, detail, now_iso(), job_id))
        return cur.rowcount == 1


def cancel_job(job_id: str) -> bool:
    with closing(connect()) as c:
        cur = c.execute(
            "UPDATE jobs SET status='cancelled', message='İş iptal edildi', lease_until=NULL, updated_at=?"
            " WHERE id=? AND status IN ('queued','processing')", (now_iso(), job_id))
        return cur.rowcount == 1
