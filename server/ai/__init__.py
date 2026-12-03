from pathlib import Path

from server.ai.validator import verify
from server.ai.vision import solve_image
from server.schemas import Solution


def analyze(image_path: Path) -> Solution:
    solution, _model = solve_image(Path(image_path))
    return verify(solution)
