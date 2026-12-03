from pathlib import Path


class BaseTTS:
    name = "base"

    def synthesize(self, text: str) -> Path:
        """Metni seslendirir, WAV dosya yolunu döner."""
        raise NotImplementedError
