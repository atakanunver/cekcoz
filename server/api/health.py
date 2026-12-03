import importlib.util
import subprocess

import httpx
from fastapi import APIRouter

from server import database as db
from server.config import get_settings

router = APIRouter(prefix="/api")


def _get(url: str, headers: dict | None = None) -> bool:
    try:
        return httpx.get(url, headers=headers, timeout=3).status_code < 400
    except Exception:
        return False


@router.get("/saglik")
def saglik():
    s = get_settings()
    try:
        db.list_recent(1)
        db_ok = True
    except Exception:
        db_ok = False
    try:
        ffmpeg = subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5).returncode == 0
    except Exception:
        ffmpeg = False
    r = {
        "db": db_ok,
        "ffmpeg": ffmpeg,
        "manim": importlib.util.find_spec("manim") is not None,
        "llm": _get(f"{s.LLM_BASE_URL.rstrip('/')}/models", {"Authorization": f"Bearer {s.LLM_API_KEY}"}),
        "ollama": _get(f"{s.OLLAMA_URL.rstrip('/')}/api/tags"),  # yalnız GET /api/tags
        "tts": _get(f"{s.TTS_URL.rstrip('/')}/saglik"),
    }
    return {"ok": all(r.values()), **r}
