"""Video motorları: her ders önce kalem yolu (branşa özel plan); düşerse Matematik/Fizik/Kimya -> Manim şablonu,
diğerleri -> slayt."""
import logging
import time
from pathlib import Path

from server.config import get_settings
from server.kalem import KALEM_DERSLERI
from server.schemas import Solution
from server.utils import zaman
from server.utils.ffmpeg import validate_mp4

log = logging.getLogger(__name__)
MANIM_SUBJECTS = {"Matematik", "Fizik", "Kimya"}
ANALYSIS_RESERVE = 60  # sn; render başlamadan geçen süre için pay (manim_engine ile aynı varsayım)
SABLON_PAYI = 90       # sn; kalem yolu düşerse şablon yoluna bırakılan süre


def _kalem_dene(solution: Solution, workdir: Path, son: float) -> Path | None:
    from server.kalem.motor import render_kalem
    kdir = workdir / "kalem"
    kdir.mkdir(exist_ok=True)
    try:
        out = render_kalem(solution, kdir, son - SABLON_PAYI, workdir.name)
        validate_mp4(out)
        zaman.RAPOR["render_yolu"] = "kalem"
        return out
    except Exception as e:  # noqa: BLE001 — kalem yolu isteğe bağlı; her hatada şablona düşülür
        log.warning("kalem yolu kullanılamadı, şablona geçiliyor: %s", str(e)[:300])
        return None


def render(solution: Solution, workdir: Path) -> Path:
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    son = time.monotonic() + get_settings().JOB_TIMEOUT - ANALYSIS_RESERVE
    out = _kalem_dene(solution, workdir, son) if solution.subject in KALEM_DERSLERI else None
    if out is None and solution.subject in MANIM_SUBJECTS:
        from server.engines.manim_engine import render_manim
        out = render_manim(solution, workdir, budget=max(30.0, son - time.monotonic()))
    elif out is None:
        from server.engines.slide_engine import render_slides
        out = render_slides(solution, workdir)
    validate_mp4(out)
    return out
