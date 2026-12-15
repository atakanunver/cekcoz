"""Görsel -> Solution: CLIProxy (OpenAI uyumlu) üzerinden vision modelleri sırayla denenir."""
import base64
import io
import json
import logging
import random
import re
import time
from pathlib import Path

import httpx
from PIL import Image
from pydantic import ValidationError

from server.config import get_settings
from server.schemas import Solution
from server.worker.processor import JobError

log = logging.getLogger(__name__)
PROMPT_PATH = Path(__file__).parent / "prompts" / "solve.md"
BUSY_MSG = "Şu an çözüm servisi meşgul, biraz sonra tekrar deneyin."
TIMEOUT = 90
MAX_SIDE = 2048
_FALLBACK_STATUS = {403, 404, 408, 429}
GOOGLE_PREFIX = "google/"  # VISION_MODELS'te "google/<model>": doğrudan Google OpenAI uyumlu uç nokta, GEMINI_API_KEYS'ten rastgele anahtar
GOOGLE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


class _NextModel(Exception):
    pass


def system_prompt() -> str:
    schema = Solution.model_json_schema()
    schema["properties"].pop("verification", None)
    return PROMPT_PATH.read_text(encoding="utf-8") + json.dumps(schema, ensure_ascii=False)


def image_data_uri(image_path: Path) -> str:
    img = Image.open(image_path)
    img = img.convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _parse(text: str) -> Solution:
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    return Solution.model_validate_json(text)


def _chat(client: httpx.Client, model: str, messages: list[dict]) -> str:
    s = get_settings()
    url = s.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    key = s.LLM_API_KEY
    if model.startswith(GOOGLE_PREFIX):
        anahtarlar = [k.strip() for k in s.GEMINI_API_KEYS.split(",") if k.strip()]
        if not anahtarlar:
            raise _NextModel("GEMINI_API_KEYS boş")
        url, key, model = GOOGLE_URL, random.choice(anahtarlar), model[len(GOOGLE_PREFIX):]
    headers = {"Authorization": f"Bearer {key}"}
    body = {"model": model, "messages": messages, "temperature": 0.2}
    try:
        r = client.post(url, headers=headers, json={**body, "response_format": {"type": "json_object"}})
        if r.status_code == 400:  # response_format desteklenmiyor olabilir
            r = client.post(url, headers=headers, json=body)
    except httpx.HTTPError as e:
        raise _NextModel(f"{type(e).__name__}") from e
    if r.status_code in _FALLBACK_STATUS or r.status_code >= 500:
        raise _NextModel(f"HTTP {r.status_code}")
    if r.status_code != 200:
        raise _NextModel(f"HTTP {r.status_code}")
    try:
        return r.json()["choices"][0]["message"]["content"] or ""
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise _NextModel("bozuk yanıt gövdesi") from e


def _try_model(client: httpx.Client, model: str, messages: list[dict]) -> Solution:
    text = _chat(client, model, messages)
    try:
        return _parse(text)
    except (ValidationError, ValueError) as e:
        err = str(e)[:600]
    retry = messages + [
        {"role": "assistant", "content": text},
        {"role": "user", "content": f"Yanıtın geçersiz JSON/şema hatası verdi: {err}\nYalnız geçerli JSON ver."},
    ]
    try:
        return _parse(_chat(client, model, retry))
    except (ValidationError, ValueError) as e:
        raise _NextModel("geçersiz JSON (2 deneme)") from e


def model_sirala(modeller: list[str], kullanilan: list[str], tekrar: int = 0) -> list[str]:
    """Aynı sorunun tekrarında daha önce kullanılmamış modelleri başa, kullanılmışları yedek olarak sona alır."""
    if not modeller:
        return []
    gorulen = set(kullanilan)
    taze = [m for m in modeller if m not in gorulen]
    eski = [m for m in modeller if m in gorulen]
    if taze and eski:
        return taze + eski
    k = tekrar % len(modeller)
    return modeller[k:] + modeller[:k]


def solve_image(image_path: Path, client: httpx.Client | None = None,
                models: list[str] | None = None) -> tuple[Solution, str]:
    """(Solution, yanıt veren model). Hepsi düşerse JobError."""
    try:
        uri = image_data_uri(image_path)
    except Exception as e:  # noqa: BLE001
        raise JobError("Görsel okunamadı, lütfen tekrar deneyin.", f"{type(e).__name__}: {e}") from e
    messages = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": [
            {"type": "text", "text": "Ekrandaki ana soruyu çöz. Yalnız JSON ver."},
            {"type": "image_url", "image_url": {"url": uri}},
        ]},
    ]
    models = list(models) if models is not None else [m.strip() for m in get_settings().VISION_MODELS.split(",") if m.strip()]
    own = client is None
    client = client or httpx.Client(timeout=TIMEOUT)
    failures = []
    try:
        for model in models:
            t = time.monotonic()
            try:
                sol = _try_model(client, model, messages)
                log.info("vision model=%s süre=%.1f sonuç=ok", model, time.monotonic() - t)
                return sol, model
            except _NextModel as e:
                log.warning("vision model=%s süre=%.1f sonuç=%s", model, time.monotonic() - t, e)
                failures.append(f"{model}: {e}")
    finally:
        if own:
            client.close()
    raise JobError(BUSY_MSG, "; ".join(failures) or "VISION_MODELS boş")
