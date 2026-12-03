import io
import json
import logging
import secrets
import sqlite3
from pathlib import Path

from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

from server import database as db
from server.config import get_settings
from server.schemas import JobCreated, JobStatus

log = logging.getLogger(__name__)
MAX_SIDE = 8000
ALLOWED = {"PNG", "JPEG", "WEBP"}


def require_token(x_token: str | None = Header(default=None)) -> None:
    token = get_settings().API_TOKEN
    if token and not (x_token and secrets.compare_digest(x_token, token)):
        raise HTTPException(401, "Yetkisiz")


router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])


def to_status(j: dict) -> JobStatus:
    return JobStatus(job_id=j["id"], status=j["status"], stage=j["stage"], progress=j["progress"],
                     subject=j["subject"], message=j["message"])


def _created(j: dict) -> JobCreated:
    return JobCreated(job_id=j["id"], status=j["status"], message=j["message"])


@router.post("/coz", response_model=JobCreated)
def coz(image: UploadFile = File(...), tahta_id: str | None = Form(None), istek_id: str | None = Form(None)):
    s = get_settings()
    istek_id = istek_id or None
    if istek_id and (old := db.get_by_istek(istek_id)):
        return _created(old)
    limit = s.MAX_UPLOAD_MB * 1024 * 1024
    data = image.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Dosya çok büyük (en fazla {s.MAX_UPLOAD_MB} MB)")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ALLOWED:
                raise HTTPException(400, "Yalnızca PNG, JPEG veya WEBP görsel kabul edilir")
            if max(im.size) > MAX_SIDE:
                raise HTTPException(400, f"Görsel çok büyük (en fazla {MAX_SIDE}x{MAX_SIDE})")
            im.load()
            if im.mode not in ("RGB", "RGBA", "L"):
                im = im.convert("RGB")
            job_id = db.new_job_id()
            path = s.TEMP_DIR / "uploads" / f"{job_id}.png"
            im.save(path, "PNG")
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise HTTPException(400, "Görsel okunamadı")
    try:
        db.create_job(job_id, str(path), tahta_id, istek_id)
    except sqlite3.IntegrityError:  # aynı istek_id eşzamanlı geldi
        path.unlink(missing_ok=True)
        old = db.get_by_istek(istek_id) if istek_id else None
        if old is None:
            raise
        return _created(old)
    return JobCreated(job_id=job_id, status="queued", message="Soru alındı, çözüm hazırlanıyor")


@router.get("/durum/{job_id}", response_model=JobStatus)
def durum(job_id: str):
    j = db.get_job(job_id)
    if j is None:
        raise HTTPException(404, "İş bulunamadı")
    return to_status(j)


class GeriBildirim(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    tur: Literal["yanlis"]
    notu: str | None = Field(default=None, alias="not", max_length=500)


@router.post("/geri-bildirim/{job_id}")
def geri_bildirim(job_id: str, body: GeriBildirim):
    j = db.get_job(job_id)
    if j is None:
        raise HTTPException(404, "İş bulunamadı")
    db.save_feedback(job_id, body.tur, body.notu)
    try:
        meta = json.loads(j["meta_json"] or "{}")
    except ValueError:
        meta = {}
    log.warning('GERI BILDIRIM job=%s tur=%s ders=%s model=%s cevap="%s"', job_id, body.tur,
                j["subject"] or meta.get("subject"), meta.get("model"), meta.get("final_answer"))
    return {"ok": True}


@router.get("/gecmis")
def gecmis(limit: int = 20):
    return [{"job_id": r.pop("id"), **r} for r in db.list_recent(max(1, min(limit, 200)))]


@router.delete("/is/{job_id}", response_model=JobStatus)
def iptal(job_id: str):
    j = db.get_job(job_id)
    if j is None:
        raise HTTPException(404, "İş bulunamadı")
    db.cancel_job(job_id)
    return to_status(db.get_job(job_id))
