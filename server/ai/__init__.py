from pathlib import Path

from server.ai.validator import verify
from server.ai.vision import solve_image
from server.schemas import Solution
from server.utils import zaman


def analyze(image_path: Path, models: list[str] | None = None) -> Solution:
    from server import kalem
    kalem.baslat(Path(image_path), models)  # kalem planı çözüm çağrısıyla aynı anda, arka planda
    with zaman.olc("vision"):
        solution, model = solve_image(Path(image_path), models=models)
    zaman.RAPOR["model"] = model
    with zaman.olc("dogrulama"):
        return verify(solution)
