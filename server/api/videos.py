import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from server import database as db
from server.api.jobs import require_token

router = APIRouter(prefix="/api", dependencies=[Depends(require_token)])


def _completed(job_id: str) -> dict:
    j = db.get_job(job_id)
    if j is None:
        raise HTTPException(404, "İş bulunamadı")
    if j["status"] != "completed":
        raise HTTPException(409, "Video henüz hazır değil")
    return j


@router.get("/video/{job_id}/bilgi")
def video_bilgi(job_id: str):
    return json.loads(_completed(job_id)["meta_json"] or "{}")


@router.get("/video/{job_id}")
def video(job_id: str):
    path = Path(_completed(job_id)["video_path"] or "")
    if not path.is_file() or path.stat().st_size == 0:
        raise HTTPException(404, "Video dosyası bulunamadı")
    return FileResponse(path, media_type="video/mp4", filename=f"{job_id}.mp4")  # Range'i Starlette sağlar
