"""LLM çözümünü sympy ile doğrular."""
import logging
import signal
import threading

import sympy
from sympy.parsing.sympy_parser import parse_expr, standard_transformations

from server.schemas import Solution, SympyCheck, Verification

log = logging.getLogger(__name__)
SOLVE_TIMEOUT = 10


def _parse(text: str):
    if "__" in text:
        raise ValueError("güvensiz ifade")
    return parse_expr(text, transformations=standard_transformations, evaluate=True)


def _solve(check: SympyCheck) -> tuple[list, list]:
    var = sympy.Symbol(check.variable)
    expr = _parse(check.expr)
    got = sympy.solve(expr, var)
    want = [_parse(e) for e in check.expected]
    return got, want


def _same(got, want) -> bool:
    if len(got) != len(want):
        return False
    left = [complex(sympy.N(g)) for g in got]
    right = [complex(sympy.N(w)) for w in want]
    return all(any(abs(a - b) < 1e-6 for b in right) for a in left) and \
        all(any(abs(a - b) < 1e-6 for a in left) for b in right)


def _run_limited(check: SympyCheck, timeout: float = SOLVE_TIMEOUT):
    """solve'u SIGALRM ile süreyle sınırlar (yalnız ana thread'de); zaman aşımında TimeoutError."""
    if threading.current_thread() is not threading.main_thread():
        log.warning("ana thread değil: sympy süre sınırsız çalışıyor")
        return _solve(check)

    def on_alarm(signum, frame):
        raise TimeoutError("sympy zaman aşımı")

    old = signal.signal(signal.SIGALRM, on_alarm)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        return _solve(check)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def verify(solution: Solution, timeout: float = SOLVE_TIMEOUT) -> Solution:
    check = solution.sympy_check
    if check is None:
        v = Verification(verified=False, method="llm")
    else:
        try:
            if "__" in check.expr or any("__" in e for e in check.expected):
                raise ValueError("güvensiz ifade")
            got, want = _run_limited(check, timeout)
            if _same(list(got), list(want)):
                v = Verification(verified=True, method="sympy")
            else:
                log.warning("sympy uyuşmazlığı: expr=%s beklenen=%s bulunan=%s",
                            check.expr, check.expected, got)
                v = Verification(verified=False, method="sympy-uyusmazlik")
        except Exception as e:  # noqa: BLE001
            log.warning("sympy hatası: %s", e)
            v = Verification(verified=False, method="sympy-hata")
    return solution.model_copy(update={"verification": v})
