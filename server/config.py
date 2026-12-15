"""Ayarlar: ortam değişkeni > .env dosyası > varsayılan. Her anahtar için tek kaynak."""
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read_env_file() -> dict[str, str]:
    path = Path(os.environ.get("CEKCOZ_ENV_FILE", ROOT / ".env"))
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        values[key.strip()] = val.strip().strip("'\"")
    return values


@dataclass(frozen=True)
class Settings:
    APP_HOST: str
    APP_PORT: int
    API_TOKEN: str
    LLM_BASE_URL: str
    LLM_API_KEY: str
    VISION_MODELS: str
    GEMINI_API_KEYS: str
    CODEGEN_MODELS: str
    TTS_ENGINE: str
    TTS_URL: str
    TTS_SPEED: float
    EDGE_TTS_HIZ: str
    MAX_WORKERS: int
    MAX_RENDER_RETRIES: int
    JOB_TIMEOUT: int
    MAX_UPLOAD_MB: int
    OUTPUT_DIR: Path
    TEMP_DIR: Path
    LOG_DIR: Path
    DB_PATH: Path
    RETENTION_DAYS: int
    LOG_LEVEL: str
    CEKCOZ_FAKE: bool
    PORTAL_VIDEO_URL: str


@lru_cache
def get_settings() -> Settings:
    file_vals = _read_env_file()

    def get(key: str, default: str) -> str:
        val = os.environ.get(key) or file_vals.get(key)
        return val if val else default  # boş değer = varsayılan

    s = Settings(
        APP_HOST=get("APP_HOST", "0.0.0.0"),
        APP_PORT=int(get("APP_PORT", "8140")),
        API_TOKEN=get("API_TOKEN", ""),
        LLM_BASE_URL=get("LLM_BASE_URL", "http://127.0.0.1:8317/v1"),
        LLM_API_KEY=get("LLM_API_KEY", ""),
        VISION_MODELS=get("VISION_MODELS", "gpt-6-luna,copilot/gemini-4-hydrogen"),
        GEMINI_API_KEYS=get("GEMINI_API_KEYS", ""),
        CODEGEN_MODELS=get("CODEGEN_MODELS", "claude-sonnet-5-5,gpt-6-luna"),
        TTS_ENGINE=get("TTS_ENGINE", "ema"),
        TTS_URL=get("TTS_URL", "http://localhost:8122"),
        TTS_SPEED=float(get("TTS_SPEED", "0.85")),
        EDGE_TTS_HIZ=get("EDGE_TTS_HIZ", "+0%"),
        MAX_WORKERS=int(get("MAX_WORKERS", "1")),
        MAX_RENDER_RETRIES=int(get("MAX_RENDER_RETRIES", "2")),
        JOB_TIMEOUT=int(get("JOB_TIMEOUT", "300")),
        MAX_UPLOAD_MB=int(get("MAX_UPLOAD_MB", "15")),
        OUTPUT_DIR=Path(get("OUTPUT_DIR", str(ROOT / "outputs"))),
        TEMP_DIR=Path(get("TEMP_DIR", str(ROOT / "temp"))),
        LOG_DIR=Path(get("LOG_DIR", str(ROOT / "logs"))),
        DB_PATH=Path(get("DB_PATH", str(ROOT / "data" / "cekcoz.db"))),
        RETENTION_DAYS=int(get("RETENTION_DAYS", "7")),
        LOG_LEVEL=get("LOG_LEVEL", "INFO"),
        CEKCOZ_FAKE=get("CEKCOZ_FAKE", "0") == "1",
        PORTAL_VIDEO_URL=get("PORTAL_VIDEO_URL", ""),
    )
    for d in (s.OUTPUT_DIR, s.TEMP_DIR / "uploads", s.LOG_DIR, s.DB_PATH.parent):
        d.mkdir(parents=True, exist_ok=True)
    return s
