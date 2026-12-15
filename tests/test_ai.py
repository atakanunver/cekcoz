import json
from pathlib import Path

import httpx
import pytest

from server.ai import validator, vision
from server.schemas import Solution, SympyCheck
from server.worker.processor import JobError

IMG = Path(__file__).parent / "fixtures" / "denklem.png"

SOL = {
    "subject": "Matematik", "topic": "İkinci derece denklem", "question": "x^2-5x+6=0",
    "readable": True, "confidence": 0.9,
    "steps": [{"title": "a", "explanation": "b", "visual_type": "equation", "math": "x^2", "narration": "x kare"}],
    "final_answer": "2 ve 3",
    "sympy_check": {"expr": "x**2-5*x+6", "variable": "x", "expected": ["2", "3"]},
}


def reply(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


@pytest.fixture(autouse=True)
def models(monkeypatch):
    monkeypatch.setenv("VISION_MODELS", "m1,m2")
    from server.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def run(handler):
    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        return vision.solve_image(IMG, client=c)


def test_valid_json():
    sol, model = run(lambda r: reply(json.dumps(SOL)))
    assert isinstance(sol, Solution) and model == "m1"


def test_fenced_json():
    sol, _ = run(lambda r: reply("```json\n" + json.dumps(SOL) + "\n```"))
    assert sol.final_answer == "2 ve 3"


def test_bad_json_retry():
    calls = []

    def h(r):
        calls.append(1)
        return reply("{bozuk" if len(calls) == 1 else json.dumps(SOL))
    sol, model = run(h)
    assert len(calls) == 2 and model == "m1" and sol.subject == "Matematik"


def test_first_model_429():
    def h(r):
        model = json.loads(r.content)["model"]
        return httpx.Response(429) if model == "m1" else reply(json.dumps(SOL))
    _, model = run(h)
    assert model == "m2"


def test_model_denemesi_loglanir(caplog):
    caplog.set_level("INFO")

    def h(r):
        return httpx.Response(503) if json.loads(r.content)["model"] == "m1" else reply(json.dumps(SOL))
    run(h)
    kayit = [(r.levelname, r.getMessage()) for r in caplog.records if "vision model=" in r.getMessage()]
    assert kayit[0][0] == "WARNING" and "vision model=m1 süre=" in kayit[0][1] and "sonuç=HTTP 503" in kayit[0][1]
    assert kayit[1][0] == "INFO" and "vision model=m2 süre=" in kayit[1][1] and "sonuç=ok" in kayit[1][1]


def test_all_fail():
    with pytest.raises(JobError) as e:
        run(lambda r: httpx.Response(503))
    assert "meşgul" in e.value.message


def test_response_format_fallback():
    def h(r):
        if "response_format" in json.loads(r.content):
            return httpx.Response(400)
        return reply(json.dumps(SOL))
    assert run(h)[1] == "m1"


def test_readable_false():
    d = {**SOL, "readable": False, "confidence": 0.1, "sympy_check": None}
    sol, _ = run(lambda r: reply(json.dumps(d)))
    assert sol.readable is False


def _sol(expected, expr="x**2-5*x+6"):
    return Solution.model_validate({**SOL, "sympy_check": {"expr": expr, "expected": expected}})


def test_sympy_ok():
    v = validator.verify(_sol(["2", "3"])).verification
    assert v.verified and v.method == "sympy"


def test_sympy_mismatch():
    s = validator.verify(_sol(["2", "4"]))
    assert not s.verification.verified and s.verification.method == "sympy-uyusmazlik"
    assert s.final_answer == "2 ve 3"


def test_sympy_malicious():
    v = validator.verify(_sol(["1"], "__import__('os').system('id')")).verification
    assert not v.verified and v.method == "sympy-hata"


def test_no_check():
    s = Solution.model_validate({**SOL, "sympy_check": None})
    assert validator.verify(s).verification.method == "llm"


def test_complex_roots():
    v = validator.verify(_sol(["I", "-I"], "x**2+1")).verification
    assert v.verified


def _in_daemon(q, payload, timeout):
    q.put(validator.verify(Solution.model_validate(payload), timeout).verification.model_dump())


def _daemon_verify(check, timeout=10):
    import multiprocessing as mp
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    p = ctx.Process(target=_in_daemon, args=(q, {**SOL, "sympy_check": check}, timeout), daemon=True)
    p.start()
    res = q.get(timeout=60)
    p.join()
    return res


def test_verify_in_daemon_process():
    res = _daemon_verify({"expr": "x**2-5*x+6", "expected": ["2", "3"]})
    assert res == {"verified": True, "method": "sympy"}


def test_sympy_timeout():
    import time
    t = time.time()
    v = validator.verify(_sol(["1"], "x**9 - sin(x)*exp(x) - x*tan(x)**3 - 1"), timeout=1).verification
    assert v.method == "sympy-hata" and time.time() - t < 5


def test_google_oneki_dogrudan_google_ve_anahtar(monkeypatch):
    monkeypatch.setenv("VISION_MODELS", "google/gemini-x,m2")
    monkeypatch.setenv("GEMINI_API_KEYS", "ka1,ka2")
    from server.config import get_settings
    get_settings.cache_clear()
    gorulen = []

    def h(r):
        gorulen.append((str(r.url), r.headers["authorization"], json.loads(r.content)["model"]))
        return reply(json.dumps(SOL))
    sol, model = run(h)
    assert model == "google/gemini-x"
    url, auth, govde_model = gorulen[0]
    assert url.startswith("https://generativelanguage.googleapis.com/") and govde_model == "gemini-x"
    assert auth in ("Bearer ka1", "Bearer ka2")


def test_google_anahtarsiz_siradaki_modele_duser(monkeypatch):
    monkeypatch.setenv("VISION_MODELS", "google/gemini-x,m2")
    monkeypatch.setenv("GEMINI_API_KEYS", "")
    from server.config import get_settings
    get_settings.cache_clear()
    sol, model = run(lambda r: reply(json.dumps(SOL)))
    assert model == "m2"


def test_model_sirala_tekrarlar():
    m = ["sonnet", "gemini", "qwen", "gemma"]
    assert vision.model_sirala(m, [], 0) == m
    assert vision.model_sirala(m, ["sonnet"], 1) == ["gemini", "qwen", "gemma", "sonnet"]
    assert vision.model_sirala(m, ["sonnet", "gemini"], 2) == ["qwen", "gemma", "sonnet", "gemini"]
    assert vision.model_sirala(m, ["gemini"], 1) == ["sonnet", "qwen", "gemma", "gemini"]  # 1. düştü, 2. çözdü
    assert vision.model_sirala(m, [], 1) == ["gemini", "qwen", "gemma", "sonnet"]  # önceki iş model yazamadı
    assert vision.model_sirala(m, m, 4) == m  # hepsi kullanıldı -> başa sarar


def test_solve_image_ozel_model_sirasi():
    with httpx.Client(transport=httpx.MockTransport(lambda r: reply(json.dumps(SOL)))) as c:
        _, model = vision.solve_image(IMG, client=c, models=["m2", "m1"])
    assert model == "m2"


def test_analyze_modelleri_kalem_ve_visiona_iletir(monkeypatch):
    from server import ai, kalem
    ilet = {}

    def sahte_coz(p, models=None):
        ilet["vision"] = models
        return Solution.model_validate(SOL), "m2"

    monkeypatch.setattr(kalem, "baslat", lambda p, m=None: ilet.setdefault("kalem", m))
    monkeypatch.setattr(ai, "solve_image", sahte_coz)
    ai.analyze(IMG, models=["m2", "m3", "m1"])
    assert ilet == {"kalem": ["m2", "m3", "m1"], "vision": ["m2", "m3", "m1"]}
