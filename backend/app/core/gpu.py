"""GPU readings from nvidia-smi (None when unavailable)."""
import shutil
import subprocess

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _query(fields: str) -> list[str] | None:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5, creationflags=NO_WINDOW).stdout
        return [x.strip() for x in out.strip().splitlines()[0].split(",")]
    except Exception:
        return None


def gpu_used_mb() -> float | None:
    r = _query("memory.used")
    try:
        return float(r[0]) if r else None
    except ValueError:
        return None


def gpu_stats() -> dict | None:
    r = _query("name,utilization.gpu,memory.used,memory.total,temperature.gpu")
    if not r or len(r) < 5:
        return None

    def num(x):
        try:
            return float(x)
        except ValueError:
            return None  # "[N/A]" on some laptop GPUs

    return {"name": r[0], "util_pct": num(r[1]), "mem_used_mb": num(r[2]), "mem_total_mb": num(r[3]),
            "temp_c": num(r[4])}
