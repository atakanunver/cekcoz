"""Video motorları: Matematik/Fizik/Kimya -> Manim, diğerleri -> slayt."""
import logging
from pathlib import Path

from server.schemas import Solution
from server.utils.ffmpeg import validate_mp4

log = logging.getLogger(__name__)
MANIM_SUBJECTS = {"Matematik", "Fizik", "Kimya"}


def render(solution: Solution, workdir: Path) -> Path:
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    if solution.subject in MANIM_SUBJECTS:
        from server.engines.manim_engine import render_manim
        out = render_manim(solution, workdir)
    else:
        from server.engines.slide_engine import render_slides
        out = render_slides(solution, workdir)
    validate_mp4(out)
    return out
