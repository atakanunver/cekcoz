"""ffmpeg/ffprobe yardımcıları ve çıktı doğrulaması."""
import json
import subprocess
from pathlib import Path

from server.worker.processor import JobError

GENERIC_MSG = "Çözüm hazırlanırken bir sorun oluştu, lütfen tekrar deneyin."


def run(cmd: list[str], timeout: int = 300) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise JobError(GENERIC_MSG, f"{cmd[0]} hata: {r.stderr[-1500:]}")


def probe(path: Path) -> dict:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,pix_fmt,width,height:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise JobError(GENERIC_MSG, f"ffprobe hata: {r.stderr[-500:]}")
    return json.loads(r.stdout)


def audio_duration(path: Path) -> float:
    return float(probe(path)["format"]["duration"])


def has_audio(path: Path) -> bool:
    return any(s["codec_type"] == "audio" for s in probe(path)["streams"])


def finalize_mp4(src: Path, dst: Path) -> Path:
    """Sesi AAC 48k/128k'ya çevirir; video h264/yuv420p ise kopyalar, değilse yeniden kodlar; faststart."""
    video = next(s for s in probe(src)["streams"] if s["codec_type"] == "video")
    vcodec = ["-c:v", "copy"] if video["codec_name"] == "h264" and video.get("pix_fmt") == "yuv420p" else \
        ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-r", "30"]
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), *vcodec, "-c:a", "aac", "-ar", "48000", "-b:a", "128k",
         "-movflags", "+faststart", str(dst)])
    return dst


def add_chapters(mp4: Path, chapters: list[dict]) -> None:
    """chapters: [{"title", "start"(sn)}]. FFMETADATA1 ile yerinde ekler (-c copy, faststart). Son END = video süresi."""
    mp4 = Path(mp4)
    if not chapters:
        return
    total_ms = int(audio_duration(mp4) * 1000)
    starts = [int(c["start"] * 1000) for c in chapters]
    lines = [";FFMETADATA1"]
    for i, c in enumerate(chapters):
        end = starts[i + 1] if i + 1 < len(chapters) else total_ms
        title = str(c["title"]).replace("\\", "\\\\").replace("=", "\\=").replace(";", "\\;").replace("#", "\\#").replace("\n", " ")
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={starts[i]}", f"END={max(end, starts[i] + 1)}", f"title={title}"]
    meta = mp4.with_suffix(".ffmeta")
    meta.write_text("\n".join(lines) + "\n", encoding="utf-8")
    tmp = mp4.with_suffix(".chap.mp4")
    try:
        run(["ffmpeg", "-y", "-v", "error", "-i", str(mp4), "-i", str(meta), "-map", "0", "-map_metadata", "1",
             "-map_chapters", "1", "-c", "copy", "-movflags", "+faststart", str(tmp)])
        tmp.replace(mp4)
    finally:
        meta.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)


def validate_mp4(path: Path) -> dict:
    """süre > 1 sn, h264 1280x720 ya da 1920x1080 video + aac ses; değilse JobError."""
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise JobError(GENERIC_MSG, "çıktı dosyası yok ya da boş")
    info = probe(path)
    dur = float(info["format"].get("duration", 0))
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    problems = []
    if dur <= 1:
        problems.append(f"süre {dur}")
    if not video or video["codec_name"] != "h264" or (video["width"], video["height"]) not in ((1280, 720), (1920, 1080)):
        problems.append(f"video {video}")
    if not audio or audio["codec_name"] != "aac":
        problems.append(f"ses {audio}")
    if problems:
        raise JobError(GENERIC_MSG, "doğrulama başarısız: " + "; ".join(problems))
    return {"duration": dur, "size": path.stat().st_size}
