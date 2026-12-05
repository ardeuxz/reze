"""Run an FFmpeg command as a cancellable job step: the process is registered so cancel kills its whole tree."""
import subprocess
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Below-normal CPU priority keeps the laptop responsive while encoding (Windows only; 0 elsewhere).
LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


def run_ffmpeg(cmd: list[str], ctx, out_path: Path, cwd: Path | None = None) -> None:
    """Writes to a .part file first and renames on success, so a killed job never leaves a valid-looking output."""
    part = out_path.with_name(out_path.stem + ".part" + out_path.suffix)
    cmd = [*cmd[:-1], str(part)]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace",
                            creationflags=NO_WINDOW | LOW_PRIORITY, cwd=cwd)
    ctx.register_pid(proc.pid)
    try:
        _, err = proc.communicate()
    finally:
        ctx.unregister_pid(proc.pid)
    ctx.check_cancel()
    if proc.returncode != 0:
        part.unlink(missing_ok=True)
        lines = [l for l in (err or "").splitlines() if l.strip()]
        raise RuntimeError(f"ffmpeg exited {proc.returncode}: {' | '.join(lines[-3:])[:500]}")
    part.replace(out_path)
