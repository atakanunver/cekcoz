"""Portal yayın uçları: yalnız tamamlanmış ve beğenilmiş (👍) çözümler sunulur."""
import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse

from server import database as db
from server.api.jobs import require_token
from server.config import get_settings
from server.utils.files import jpeg_bytes
from server.utils.qr import qr_matris

router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])


def _meta(raw: str | None) -> dict:
    try:
        return json.loads(raw or "{}")
    except ValueError:
        return {}


def _cozum_json(job_id: str) -> dict:
    yol = get_settings().OUTPUT_DIR / f"{job_id}.json"
    if not yol.is_file():
        return {}
    try:
        data = json.loads(yol.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _video_var(video_path: str | None) -> bool:
    if not video_path:
        return False
    p = Path(video_path)
    return p.is_file() and p.stat().st_size > 0


def _begenilen_videolu(job_id: str) -> dict:
    j = db.get_liked_job(job_id)
    if j is None or not _video_var(j.get("video_path")):
        raise HTTPException(404, "Yayın bulunamadı")
    return j


@router.get("/yayin")
def yayin_liste(ders: str | None = None, q: str | None = None, limit: int = 100):
    satirlar = db.list_liked(limit=max(1, min(limit, 200)), subject=ders or None, q=q or None)
    sonuc = []
    for r in satirlar:
        if not _video_var(r.get("video_path")):
            continue
        meta = _meta(r.get("meta_json"))
        ipucu = meta.get("ipucu")
        if ipucu is None:
            ipucu = _cozum_json(r["id"]).get("ipucu")
        img = r.get("image_path")
        sonuc.append({
            "job_id": r["id"],
            "subject": r.get("subject") or meta.get("subject"),
            "topic": meta.get("topic"),
            "final_answer": meta.get("final_answer"),
            "duration_sec": meta.get("duration_sec"),
            "created_at": r["created_at"],
            "soru_var": bool(img) and Path(img).is_file(),
            "ipucu": ipucu,
        })
    return sonuc


@router.get("/yayin/{job_id}")
def yayin_detay(job_id: str):
    j = _begenilen_videolu(job_id)
    meta = _meta(j.get("meta_json"))
    cozum = _cozum_json(job_id)
    adimlar = [
        {"baslik": s.get("title", ""), "aciklama": s.get("explanation", "")}
        for s in (cozum.get("steps") or [])
        if isinstance(s, dict)
    ]
    img = j.get("image_path")
    sonuc: dict = {
        "job_id": j["id"],
        "subject": j.get("subject") or meta.get("subject") or cozum.get("subject"),
        "topic": meta.get("topic") or cozum.get("topic"),
        "question": cozum.get("question"),
        "final_answer": meta.get("final_answer") or cozum.get("final_answer"),
        "ipucu": meta.get("ipucu") if meta.get("ipucu") is not None else cozum.get("ipucu"),
        "adimlar": adimlar,
        "duration_sec": meta.get("duration_sec"),
        "created_at": j["created_at"],
        "soru_var": bool(img) and Path(img).is_file(),
    }
    portal_url = get_settings().PORTAL_VIDEO_URL
    if portal_url:
        yayin_url = portal_url.replace("{job_id}", job_id)
        sonuc["yayin_url"] = yayin_url
        sonuc["qr"] = qr_matris(yayin_url)
    return sonuc


@router.get("/yayin/{job_id}/video")
def yayin_video(job_id: str):
    j = _begenilen_videolu(job_id)
    return FileResponse(Path(j["video_path"]), media_type="video/mp4", filename=f"{job_id}.mp4")


@router.get("/yayin/{job_id}/soru")
def yayin_soru(job_id: str):
    j = db.get_liked_job(job_id)
    if j is None or not j.get("image_path") or not Path(j["image_path"]).is_file():
        raise HTTPException(404, "Soru görseli bulunamadı")
    try:
        data = jpeg_bytes(Path(j["image_path"]), 900)
    except (OSError, ValueError):
        raise HTTPException(404, "Soru görseli okunamadı")
    return Response(data, media_type="image/jpeg")
