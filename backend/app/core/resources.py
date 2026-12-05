"""Heavy-job gate: one GPU/render job at a time (decision 0001). Free-RAM waiting lives in app.jobs.runner."""
import threading

import psutil

HEAVY_LOCK = threading.Lock()


def free_ram_gb() -> float:
    return psutil.virtual_memory().available / 1024**3


def kill_process_tree(pid: int) -> None:
    """Windows: terminate a process and all its children, so no orphaned FFmpeg keeps running."""
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    procs = parent.children(recursive=True) + [parent]
    for p in procs:
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(procs, timeout=5)
