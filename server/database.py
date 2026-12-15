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
    gorsel_hash TEXT,
    video_path TEXT,
    meta_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    lease_until TEXT,
    attempts INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, created_at);
CREATE TABLE IF NOT EXISTS geri_bildirim (
    job_id TEXT PRIMARY KEY,
    tur TEXT NOT NULL,
    notu TEXT,
    created_at TEXT NOT NULL
);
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
        cols = {r[1] for r in c.execute("PRAGMA table_info(jobs)")}
        if "gorsel_hash" not in cols:
            c.execute("ALTER TABLE jobs ADD COLUMN gorsel_hash TEXT")


def new_job_id() -> str:
    return uuid.uuid4().hex


def create_job(job_id: str, image_path: str, tahta_id: str | None, istek_id: str | None,
               gorsel_hash: str | None = None) -> None:
    """istek_id çakışırsa sqlite3.IntegrityError fırlatır."""
    now = now_iso()
    with closing(connect()) as c:
        c.execute(
            "INSERT INTO jobs (id, istek_id, tahta_id, status, message, image_path, gorsel_hash, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (job_id, istek_id, tahta_id, "queued", "Soru alındı, çözüm hazırlanıyor", image_path, gorsel_hash, now, now),
        )


def get_job(job_id: str) -> dict | None:
    with closing(connect()) as c:
        row = c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row) if row else None


def get_by_istek(istek_id: str) -> dict | None:
    with closing(connect()) as c:
        row = c.execute("SELECT * FROM jobs WHERE istek_id=?", (istek_id,)).fetchone()
    return dict(row) if row else None


def list_recent(limit: int, tahta_id: str | None = None) -> list[dict]:
    where, args = ("WHERE j.tahta_id=? ", [tahta_id]) if tahta_id else ("", [])
    with closing(connect()) as c:
        rows = c.execute(
            "SELECT j.id, j.tahta_id, j.status, j.stage, j.progress, j.subject, j.message, j.created_at,"
            " j.updated_at, j.image_path, j.video_path, j.meta_json, g.tur AS geri_bildirim"
            " FROM jobs j LEFT JOIN geri_bildirim g ON g.job_id=j.id " + where +
            "ORDER BY j.created_at DESC, j.rowid DESC LIMIT ?", (*args, limit)
        ).fetchall()
    return [dict(r) for r in rows]


def list_between(bas_iso: str, son_iso: str) -> list[dict]:
    """created_at ∈ [bas, son) olan işler, geri bildirimleriyle (rapor için). ISO UTC metinleri sıralanabilir."""
    with closing(connect()) as c:
        rows = c.execute(
            "SELECT j.id, j.tahta_id, j.status, j.subject, j.message, j.created_at, j.image_path, j.video_path, j.meta_json,"
            " g.tur AS geri_bildirim, g.notu AS geri_bildirim_notu"
            " FROM jobs j LEFT JOIN geri_bildirim g ON g.job_id=j.id"
            " WHERE j.created_at >= ? AND j.created_at < ? ORDER BY j.created_at", (bas_iso, son_iso)
        ).fetchall()
    return [dict(r) for r in rows]


def list_recent_tahta(tahta_id: str | None, since_iso: str, exclude_id: str) -> list[dict]:
    """Son pencerede aynı tahtadan gelen önceki işler (aynı sorunun tekrar gönderimini tanımak için)."""
    where, args = ("tahta_id=?", [tahta_id]) if tahta_id else ("tahta_id IS NULL", [])
    with closing(connect()) as c:
        rows = c.execute(
            "SELECT id, status, gorsel_hash, meta_json, created_at FROM jobs"
            f" WHERE {where} AND created_at >= ? AND id != ? AND status != 'cancelled' ORDER BY created_at",
            (*args, since_iso, exclude_id),
        ).fetchall()
    return [dict(r) for r in rows]


def save_feedback(job_id: str, tur: str, notu: str | None) -> None:
    """Aynı iş için tekrar çağrı son değeri yazar; tur değişmediyse created_at (24 sa saklama saati) korunur."""
    with closing(connect()) as c:
        c.execute(
            "INSERT INTO geri_bildirim (job_id, tur, notu, created_at) VALUES (?,?,?,?)"
            " ON CONFLICT(job_id) DO UPDATE SET notu=excluded.notu,"
            " created_at=CASE WHEN tur=excluded.tur THEN created_at ELSE excluded.created_at END,"
            " tur=excluded.tur",
            (job_id, tur, notu, now_iso()))


def feedback_map() -> dict[str, tuple[str, str]]:
    """job_id -> (tur, created_at ISO)."""
    with closing(connect()) as c:
        return {r[0]: (r[1], r[2]) for r in c.execute("SELECT job_id, tur, created_at FROM geri_bildirim")}


def _tr_norm(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def list_liked(limit: int = 100, subject: str | None = None, q: str | None = None) -> list[dict]:
    """Yalnız tamamlanmış ve beğenilmiş (tur='begen') işler (tahta_id döndürülmez)."""
    where, args = ["j.status='completed'", "g.tur='begen'"], []
    if subject:
        where.append("j.subject=?")
        args.append(subject)
    sql = (
        "SELECT j.id, j.status, j.subject, j.created_at, j.updated_at, j.image_path, j.video_path,"
        " j.meta_json, g.created_at AS begen_at"
        " FROM jobs j INNER JOIN geri_bildirim g ON g.job_id=j.id"
        f" WHERE {' AND '.join(where)} ORDER BY g.created_at DESC, j.created_at DESC, j.rowid DESC"
    )
    q_norm = _tr_norm(q.strip()) if q and q.strip() else ""
    with closing(connect()) as c:
        if q_norm:
            rows = [dict(r) for r in c.execute(sql, args).fetchall()]
        else:
            rows = [dict(r) for r in c.execute(sql + " LIMIT ?", (*args, limit)).fetchall()]
    if not q_norm:
        return rows
    sonuc = []
    for r in rows:
        try:
            meta = json.loads(r.get("meta_json") or "{}")
        except ValueError:
            meta = {}
        alanlar = " ".join(str(x) for x in (r.get("subject"), meta.get("topic"), meta.get("final_answer"),
                                            meta.get("ipucu")) if x)
        if q_norm in _tr_norm(alanlar):
            sonuc.append(r)
            if len(sonuc) >= limit:
                break
    return sonuc


def get_liked_job(job_id: str) -> dict | None:
    """Yalnız tamamlanmış ve beğenilmiş (tur='begen') tekil iş (tahta_id döndürülmez)."""
    with closing(connect()) as c:
        row = c.execute(
            "SELECT j.id, j.status, j.subject, j.created_at, j.updated_at, j.image_path, j.video_path,"
            " j.meta_json, g.created_at AS begen_at"
            " FROM jobs j INNER JOIN geri_bildirim g ON g.job_id=j.id"
            " WHERE j.id=? AND j.status='completed' AND g.tur='begen'",
            (job_id,),
        ).fetchone()
    return dict(row) if row else None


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
