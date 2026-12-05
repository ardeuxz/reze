"""Job runner: one worker thread, a jobs table, resumable named steps (decision 0001, plan section 2).

Scheduling is step by step. On every pass the worker picks the highest-priority, oldest job that can make progress and
runs exactly one of its steps, so one source is finished before the next starts heavy work. A job whose next step is
heavy and lacks free RAM goes to 'waiting' instead of failing; it is re-checked on every pass and continues by itself,
while light steps of other jobs keep running. Only one heavy step runs at a time (single worker + HEAVY_LOCK).

A step may also stop part-way with NeedRam (e.g. between transcription chunks); its saved checkpoints make the retry
cheap. Finished steps are recorded in `completed_steps`, so restarts, cancels and failures resume where they stopped.
"""
import logging
import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Callable

import psutil

from app.core.config import get_settings
from app.core.ids import utcnow
from app.core.resources import HEAVY_LOCK, free_ram_gb, kill_process_tree
from app.db.models import Job
from app.db.session import session_scope

log = logging.getLogger("clipper.jobs")
ACTIVE = ("queued", "running", "waiting")


class Cancelled(Exception):
    pass


class NeedRam(Exception):
    """Raised before or during a heavy step when free RAM is below its limit. The job waits and retries the step."""


def ram_shortfall(setting: str) -> str | None:
    need = getattr(get_settings(), setting)
    free = free_ram_gb()
    if free < need:
        return f"waiting for RAM: {free:.1f} GB free, needs {need:.1f} GB. Closing other apps lets it continue."
    return None


@dataclass
class StepContext:
    job_id: str
    target_id: str
    params: dict
    cancel_event: threading.Event
    _pids: set = field(default_factory=set)
    _progress_cb: Callable[[float], None] | None = None

    def check_cancel(self) -> None:
        if self.cancel_event.is_set():
            raise Cancelled()

    def require_ram(self, setting: str) -> None:
        """Call at safe points inside a heavy step (after saving a checkpoint)."""
        msg = ram_shortfall(setting)
        if msg:
            raise NeedRam(msg)

    def register_pid(self, pid: int) -> None:
        self._pids.add(pid)

    def unregister_pid(self, pid: int) -> None:
        self._pids.discard(pid)

    def progress(self, fraction: float) -> None:
        if self._progress_cb:
            self._progress_cb(max(0.0, min(1.0, fraction)))


@dataclass
class Step:
    name: str
    fn: Callable[[StepContext], None]
    heavy: bool = False
    ram_setting: str = "min_free_ram_gb"  # Settings field holding this step's free-RAM requirement


# job type -> list of steps; filled by app.jobs.pipelines at import
PIPELINES: dict[str, Callable[[dict], list[Step]]] = {}


class _PeakSampler:
    """Peak RSS of this process tree and peak GPU memory in use, sampled every 0.5 s."""

    def __init__(self):
        self.peak_ram_mb = 0.0
        self.peak_vram_mb: float | None = None
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        from app.core.gpu import gpu_used_mb
        me = psutil.Process()
        while not self._stop.is_set():
            try:
                rss = sum(p.memory_info().rss for p in [me] + me.children(recursive=True))
                self.peak_ram_mb = max(self.peak_ram_mb, rss / 1048576)
            except psutil.Error:
                pass
            v = gpu_used_mb()
            if v is not None:
                self.peak_vram_mb = v if self.peak_vram_mb is None else max(self.peak_vram_mb, v)
            self._stop.wait(0.5)

    def __enter__(self):
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()


def _set(job_id: str, **kw) -> None:
    with session_scope() as s:
        j = s.get(Job, job_id)
        for k, v in kw.items():
            setattr(j, k, v)


class JobRunner:
    def __init__(self, poll_interval: float = 1.0):
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._executing: str | None = None
        self._cancel = threading.Event()
        self._ctx: StepContext | None = None
        self._lock = threading.Lock()

    # ----- lifecycle -----
    def start(self) -> None:
        self.recover()
        if get_settings().low_cpu_priority:
            set_low_cpu_priority()
        self._thread = threading.Thread(target=self._loop, name="job-runner", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._cancel.set()
        if self._thread:
            self._thread.join(timeout=10)

    @staticmethod
    def recover() -> None:
        """After a crash, active jobs continue from their completed steps."""
        with session_scope() as s:
            for j in s.query(Job).filter(Job.status.in_(("running", "waiting"))):
                j.status, j.step = "queued", None

    # ----- public API -----
    @staticmethod
    def enqueue(job_type: str, target_id: str, params: dict | None = None, resource: str = "cpu",
                priority: int = 0) -> str:
        if job_type not in PIPELINES:
            raise ValueError(f"unknown job type {job_type!r}")
        with session_scope() as s:
            j = Job(type=job_type, target_id=target_id, params=params or {}, resource=resource, priority=priority)
            s.add(j)
            s.flush()
            return j.id

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            if self._executing == job_id:
                self._cancel.set()
                for pid in list(self._ctx._pids if self._ctx else []):
                    kill_process_tree(pid)
                return True
        with session_scope() as s:
            j = s.get(Job, job_id)
            if j and j.status in ACTIVE:
                j.status, j.finished_at, j.step, j.waiting_reason = "cancelled", utcnow(), None, None
                return True
        return False

    @staticmethod
    def resume(job_id: str) -> bool:
        with session_scope() as s:
            j = s.get(Job, job_id)
            if j is None or j.status not in ("failed", "cancelled"):
                return False
            j.status, j.error, j.attempt = "queued", None, j.attempt + 1
            return True

    @staticmethod
    def prioritize(job_id: str) -> int:
        """Move a job to the front: one above the highest active priority."""
        with session_scope() as s:
            top = max([j.priority for j in s.query(Job).filter(Job.status.in_(ACTIVE))] or [0])
            j = s.get(Job, job_id)
            if j is None:
                raise LookupError(job_id)
            j.priority = top + 1
            return j.priority

    def run_until_idle(self, timeout: float = 600) -> None:
        """Run steps in this thread until nothing can make progress (tests and CLI). Waiting jobs are left waiting."""
        end = time.time() + timeout
        while time.time() < end:
            if not self._run_next():
                return
        raise TimeoutError("jobs still runnable after timeout")

    # ----- worker -----
    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if not self._run_next():
                    self._stop.wait(self.poll_interval)
            except Exception:  # never let the worker thread die
                log.exception("job runner loop error")
                self._stop.wait(2)

    def _run_next(self) -> bool:
        """Pick one runnable step across all active jobs and run it. False when nothing can run now."""
        with session_scope() as s:
            jobs = (s.query(Job).filter(Job.status.in_(ACTIVE))
                    .order_by(Job.priority.desc(), Job.created_at).all())
            pick = None
            for j in jobs:
                steps = PIPELINES[j.type](dict(j.params or {}))
                nxt = next((st for st in steps if st.name not in (j.completed_steps or [])), None)
                if nxt is None:
                    j.status, j.finished_at, j.progress, j.step = "done", utcnow(), 1.0, None
                    continue
                if nxt.heavy:
                    msg = ram_shortfall(nxt.ram_setting)
                    if msg:
                        if j.status != "waiting" or j.waiting_reason != msg:
                            j.status, j.waiting_reason, j.step = "waiting", msg, nxt.name
                        continue
                pick = (j.id, j.type, j.target_id, dict(j.params or {}), list(j.completed_steps or []), steps, nxt)
                j.status, j.step, j.waiting_reason = "running", nxt.name, None
                if j.started_at is None:
                    j.started_at, j.attempt = utcnow(), max(j.attempt, 1)
                break
        if pick is None:
            return False
        self._execute_step(*pick)
        return True

    def _execute_step(self, job_id, job_type, target, params, done, steps, step: Step) -> None:
        idx, n = [s.name for s in steps].index(step.name), len(steps)
        self._cancel.clear()
        ctx = StepContext(job_id=job_id, target_id=target, params=params, cancel_event=self._cancel)
        ctx._progress_cb = lambda f: _set(job_id, progress=round((idx + f) / n, 3))
        with self._lock:
            self._executing, self._ctx = job_id, ctx
        t0 = time.time()
        outcome, error, waiting = "ok", None, None
        sampler = _PeakSampler()
        try:
            with sampler:
                if step.heavy:
                    with HEAVY_LOCK:
                        ctx.require_ram(step.ram_setting)  # re-check now that we hold the lock
                        step.fn(ctx)
                else:
                    step.fn(ctx)
        except NeedRam as exc:
            outcome, waiting = "waiting", str(exc)
        except Cancelled:
            outcome, error = "cancelled", "cancelled by user"
        except Exception as exc:
            outcome, error = "failed", f"{type(exc).__name__}: {exc}"
            log.error("job %s step %s failed:\n%s", job_id, step.name, traceback.format_exc())
        finally:
            with self._lock:
                self._executing, self._ctx = None, None

        with session_scope() as s:
            j = s.get(Job, job_id)
            j.peak_ram_mb = max(j.peak_ram_mb or 0, round(sampler.peak_ram_mb, 1))
            if sampler.peak_vram_mb is not None:
                j.peak_vram_mb = max(j.peak_vram_mb or 0, sampler.peak_vram_mb)
            secs = dict(j.step_seconds or {})
            secs[step.name] = round(secs.get(step.name, 0) + time.time() - t0, 2)  # waits excluded, retries summed
            j.step_seconds = secs
            if outcome == "ok":
                j.completed_steps = [*done, step.name]
                j.progress = round((idx + 1) / n, 3)
                if len(j.completed_steps) == n:
                    j.status, j.finished_at, j.step, j.progress = "done", utcnow(), None, 1.0
                else:
                    j.status, j.step = "running", None  # still in progress; next pass picks its next step
            elif outcome == "waiting":
                j.status, j.waiting_reason, j.step = "waiting", waiting, step.name
            else:
                j.status, j.error, j.finished_at, j.step = outcome, error, utcnow(), None


def set_low_cpu_priority() -> None:
    """Below-normal CPU priority for this process; FFmpeg children inherit it. Keeps the laptop responsive."""
    try:
        p = psutil.Process()
        p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if hasattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS") else 10)
    except (psutil.Error, OSError) as exc:
        log.warning("could not lower CPU priority: %s", exc)
