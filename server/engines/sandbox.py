"""Manim'i temizlenmiş ortamda, kaynak sınırlarıyla ve süreç grubu olarak çalıştırır."""
import logging
import os
import resource
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class SandboxResult:
    ok: bool
    mp4: Path | None
    stdout: str
    stderr: str  # son 4000 karakter
    timed_out: bool = False


def _limits(timeout: int):
    def apply():
        resource.setrlimit(resource.RLIMIT_AS, (6 << 30, 6 << 30))
        resource.setrlimit(resource.RLIMIT_CPU, (timeout + 5, timeout + 5))  # duvar saati zaman aşımı önce devreye girsin
        resource.setrlimit(resource.RLIMIT_NOFILE, (1024, 1024))
        resource.setrlimit(resource.RLIMIT_FSIZE, (2 << 30, 2 << 30))
    return apply


def run_manim(scene_file: Path, scene_name: str, workdir: Path, timeout: int,
              extra_env: dict[str, str] | None = None) -> SandboxResult:
    workdir = Path(workdir)
    (workdir / "tmp").mkdir(exist_ok=True)
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(workdir),
        "LANG": "C.UTF-8",
        "TMPDIR": str(workdir / "tmp"),
        "TEXMFVAR": str(workdir / "texmf"),
        **(extra_env or {}),
    }
    cmd = [sys.executable, "-m", "manim", "render", "--resolution", "1280,720", "--frame_rate", "30",
           "--media_dir", str(workdir / "media"), "--disable_caching", "-o", "out", str(scene_file), scene_name]
    proc = subprocess.Popen(cmd, cwd=workdir, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            errors="replace", start_new_session=True, preexec_fn=_limits(timeout))
    timed_out = False
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(proc.pid, signal.SIGKILL)
        out, err = proc.communicate()
        err = (err or "") + f"\nTIMEOUT: {timeout} sn aşıldı, süreç grubu öldürüldü"
    else:
        try:  # kalan torunlar (latex vb.) kalmasın
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    mp4 = next(iter(sorted((workdir / "media").rglob("out.mp4"))), None) if proc.returncode == 0 else None
    ok = mp4 is not None and not timed_out
    if not ok:
        log.warning("manim başarısız (rc=%s): %s", proc.returncode, (err or "")[-500:])
    return SandboxResult(ok, mp4, (out or "")[-4000:], (err or "")[-4000:], timed_out)
