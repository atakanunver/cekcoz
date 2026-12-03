"""YEDEK yol: yerel Ollama modeline Manim sahnesi yazdırır. Şablon başarısız olursa kullanılır.
Canlı okul LLM'i: yalnız temperature/num_predict gönderilir (num_ctx/num_gpu/keep_alive ASLA)."""
import ast
import json
import logging
import re
import time
from pathlib import Path

import httpx

from server.config import get_settings
from server.engines import sandbox

log = logging.getLogger(__name__)

ALLOWED_IMPORTS = {"manim", "manim_voiceover", "voice_service", "math", "numpy"}
FORBIDDEN_NAMES = {"open", "exec", "eval", "compile", "__import__", "globals", "locals", "vars", "getattr",
                   "setattr", "delattr", "input", "breakpoint", "help", "memoryview"}
FORBIDDEN_MODULES = {"os", "sys", "subprocess", "socket", "pathlib", "shutil", "importlib", "ctypes", "pickle"}
MANIM_VERSION = "0.22.1"
OLLAMA_TIMEOUT = 180
MIN_LLM_BUDGET = 20  # sn; kalan süre bunun altındaysa LLM yolu atlanır


def check_code(src: str) -> list[str]:
    """AST denetimi; ihlal listesi döner (boş = temiz)."""
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return [f"sözdizimi hatası: {e}"]
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] not in ALLOWED_IMPORTS:
                    bad.append(f"yasak import: {a.name} (satır {node.lineno})")
        elif isinstance(node, ast.ImportFrom):
            if node.level or (node.module or "").split(".")[0] not in ALLOWED_IMPORTS:
                bad.append(f"yasak import: {node.module} (satır {node.lineno})")
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_NAMES or node.id in FORBIDDEN_MODULES or node.id.startswith("__"):
                bad.append(f"yasak isim: {node.id} (satır {node.lineno})")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                is_super_init = (node.attr == "__init__" and isinstance(node.value, ast.Call)
                                 and isinstance(node.value.func, ast.Name) and node.value.func.id == "super")
                if not is_super_init:
                    bad.append(f"yasak dunder erişimi: .{node.attr} (satır {node.lineno})")
            elif node.attr in FORBIDDEN_NAMES:
                bad.append(f"yasak öznitelik: .{node.attr} (satır {node.lineno})")
    if not any(isinstance(n, ast.ClassDef) and n.name == "CozumSahnesi" for n in ast.walk(tree)):
        bad.append("CozumSahnesi sınıfı yok")
    return bad


def extract_code(reply: str) -> str:
    m = re.search(r"```(?:python)?\s*\n(.*?)```", reply, re.S)
    return (m.group(1) if m else reply).strip()


def _chat(messages: list[dict], timeout: float = OLLAMA_TIMEOUT) -> str:
    s = get_settings()
    r = httpx.post(f"{s.OLLAMA_URL.rstrip('/')}/api/chat", timeout=min(timeout, OLLAMA_TIMEOUT), json={
        "model": s.OLLAMA_MODEL, "messages": messages, "stream": False,
        "options": {"temperature": 0.2, "num_predict": 4096}})
    r.raise_for_status()
    return r.json()["message"]["content"]


def _rules() -> str:
    return (
        "Manim Community 0.22.1 ile Türkçe sesli bir çözüm sahnesi yaz.\n"
        "KURALLAR: sınıf adı CozumSahnesi (VoiceoverScene alt sınıfı); "
        "`from manim import *`, `from manim_voiceover import VoiceoverScene`, "
        "`from voice_service import PrecomputedService`; construct başında "
        "`self.set_speech_service(PrecomputedService(voice_dir='voice'))`. "
        "Her adımın narration metnini AYNEN (tek karakter değiştirmeden) `with self.voiceover(text=...) as tracker:` "
        "içine ver; son cevap için 'final_narration' alanını aynen kullan. "
        "Yalnız manim, manim_voiceover, voice_service, math, numpy import et; dosya/ağ/sistem erişimi, "
        "open/exec/eval/getattr ve __dunder__ kullanma. Türkçe metin için Text(..., font='DejaVu Sans'); "
        "formül için MathTex. Koyu zemin (#0A1128), beyaz/sarı büyük yazı, 1920x1080. "
        "Yalnız tek bir ```python bloğu ver.")


def build_with_llm(solution_data: dict, workdir: Path, deadline: float, max_repairs: int | None = None) -> Path | None:
    """Kodu üretir, sandbox'ta dener, en fazla max_repairs onarım yapar. Başarıda mp4 yolu, aksi halde None.
    deadline: time.monotonic() cinsinden mutlak bitiş; her LLM/render çağrısı kalan süreyi timeout alır."""
    def left() -> float:
        return deadline - time.monotonic()

    if left() < MIN_LLM_BUDGET:
        log.warning("codegen atlandı: kalan süre %.0f sn", left())
        return None
    workdir = Path(workdir)
    if max_repairs is None:
        max_repairs = get_settings().MAX_RENDER_RETRIES
    sol = json.dumps(solution_data, ensure_ascii=False)
    messages = [{"role": "user", "content": f"{_rules()}\n\nÇözüm JSON:\n{sol}"}]
    code = extract_code(_chat(messages, left()))
    history: list[str] = []
    for attempt in range(max_repairs + 1):
        violations = check_code(code)
        if violations:
            error = "AST denetimi reddetti: " + "; ".join(violations)
        else:
            scene = workdir / "scene_llm.py"
            scene.write_text(code, encoding="utf-8")
            if left() < MIN_LLM_BUDGET:
                log.warning("codegen durdu: kalan süre %.0f sn", left())
                return None
            res = sandbox.run_manim(scene, "CozumSahnesi", workdir, int(left()))
            if res.ok:
                return res.mp4
            error = res.stderr
        log.warning("codegen deneme %d başarısız: %s", attempt + 1, error[-300:])
        if attempt == max_repairs or left() < MIN_LLM_BUDGET:
            break
        history.append(error[-600:])
        prev = "\n---\n".join(history[:-1])
        messages = [{"role": "user", "content": (
            f"{_rules()}\n\nManim sürümü: {MANIM_VERSION}\nÇözüm JSON:\n{sol}\n\n"
            f"Önceki kod:\n```python\n{code}\n```\n\nHata (son kısım):\n{error[-2500:]}\n\n"
            + (f"Önceki denemelerin hataları:\n{prev}\n\n" if prev else "")
            + "Yalnızca hatayı düzelt; senaryoyu ve narration metinlerini DEĞİŞTİRME. Tam kodu ver.")}]
        code = extract_code(_chat(messages, left()))
    return None
