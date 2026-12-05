import pytest

from app.db.models import Job
from app.db.session import session_scope
from app.jobs import runner as R


@pytest.fixture
def pipes():
    """Register throwaway pipelines; returns the call log and a state dict the steps read."""
    log: list[str] = []
    state = {"fail_b": True, "need_ram_once": True}

    def rec(name):
        return lambda ctx: log.append(f"{ctx.target_id}:{name}")

    def b(ctx):
        log.append(f"{ctx.target_id}:b")
        if state["fail_b"]:
            raise RuntimeError("boom")

    def chunked(ctx):
        log.append(f"{ctx.target_id}:chunk1")
        if state["need_ram_once"]:
            state["need_ram_once"] = False
            raise R.NeedRam("waiting for RAM: test")
        log.append(f"{ctx.target_id}:chunk2")

    R.PIPELINES.update({
        "abc": lambda p: [R.Step("a", rec("a")), R.Step("b", b), R.Step("c", rec("c"))],
        "light_heavy": lambda p: [R.Step("light", rec("light")),
                                  R.Step("heavy", rec("heavy"), heavy=True, ram_setting="transcribe_min_free_ram_gb")],
        "fake_render": lambda p: [R.Step("r", rec("r"), heavy=True)],
        "chunked": lambda p: [R.Step("tx", chunked, heavy=True, ram_setting="transcribe_min_free_ram_gb")],
    })
    yield log, state
    for k in ("abc", "light_heavy", "fake_render", "chunked"):
        R.PIPELINES.pop(k, None)


def _job(job_id) -> Job:
    with session_scope() as s:
        return s.get(Job, job_id)


def test_failed_job_resumes_at_first_unfinished_step(db, pipes):
    log, state = pipes
    run = R.JobRunner()
    jid = run.enqueue("abc", "t")
    run.run_until_idle()
    j = _job(jid)
    assert j.status == "failed" and "boom" in j.error and j.completed_steps == ["a"]
    state["fail_b"] = False
    assert run.resume(jid)
    run.run_until_idle()
    j = _job(jid)
    assert j.status == "done" and j.progress == 1.0 and j.attempt == 2
    assert log == ["t:a", "t:b", "t:b", "t:c"]  # 'a' was not re-run
    assert set(j.step_seconds) == {"a", "b", "c"}


def test_low_ram_makes_job_wait_then_continue_by_itself(db, pipes, settings):
    log, _ = pipes
    settings.transcribe_min_free_ram_gb = 10_000
    run = R.JobRunner()
    jid = run.enqueue("light_heavy", "t")
    run.run_until_idle()
    j = _job(jid)
    assert j.status == "waiting" and j.step == "heavy" and "waiting for RAM" in j.waiting_reason
    assert j.completed_steps == ["light"] and log == ["t:light"]
    settings.transcribe_min_free_ram_gb = 0.0  # RAM frees up: no click needed
    run.run_until_idle()
    j = _job(jid)
    assert j.status == "done" and j.waiting_reason is None and log == ["t:light", "t:heavy"]


def test_light_steps_of_other_jobs_run_while_one_waits(db, pipes, settings):
    log, _ = pipes
    settings.transcribe_min_free_ram_gb = 10_000
    run = R.JobRunner()
    first = run.enqueue("light_heavy", "first")
    second = run.enqueue("light_heavy", "second")
    run.run_until_idle()
    assert log == ["first:light", "second:light"]
    assert _job(first).status == "waiting" and _job(second).status == "waiting"


def test_one_source_is_finished_before_the_next_starts(db, pipes, settings):
    log, _ = pipes
    settings.transcribe_min_free_ram_gb = 0.0
    run = R.JobRunner()
    run.enqueue("light_heavy", "first")
    run.enqueue("light_heavy", "second")
    run.run_until_idle()
    assert log == ["first:light", "first:heavy", "second:light", "second:heavy"]


def test_prioritized_job_runs_first(db, pipes, settings):
    log, _ = pipes
    settings.transcribe_min_free_ram_gb = 0.0
    run = R.JobRunner()
    run.enqueue("light_heavy", "old")
    newer = run.enqueue("light_heavy", "urgent")
    assert run.prioritize(newer) == 1
    run.run_until_idle()
    assert log[:2] == ["urgent:light", "urgent:heavy"]


def test_step_can_pause_midway_for_ram_and_resume(db, pipes, settings):
    log, _ = pipes
    settings.transcribe_min_free_ram_gb = 0.0
    run = R.JobRunner()
    jid = run.enqueue("chunked", "t")
    assert run._run_next()  # first attempt stops after chunk 1
    j = _job(jid)
    assert j.status == "waiting" and j.waiting_reason == "waiting for RAM: test"
    run.run_until_idle()
    assert _job(jid).status == "done"
    assert log == ["t:chunk1", "t:chunk1", "t:chunk2"]  # the real step skips saved chunks; see test_chunking


def test_each_heavy_step_uses_its_own_ram_limit(db, pipes, settings):
    settings.transcribe_min_free_ram_gb = 0.0
    settings.min_free_ram_gb = 10_000
    run = R.JobRunner()
    tx, rd = run.enqueue("light_heavy", "a"), run.enqueue("fake_render", "b")
    run.run_until_idle()
    assert _job(tx).status == "done"
    assert _job(rd).status == "waiting"


def test_cancel_queued_and_waiting_jobs(db, pipes, settings):
    settings.transcribe_min_free_ram_gb = 10_000
    run = R.JobRunner()
    q = run.enqueue("abc", "q")
    assert run.cancel(q) and _job(q).status == "cancelled"
    w = run.enqueue("light_heavy", "w")
    run.run_until_idle()
    assert _job(w).status == "waiting"
    assert run.cancel(w) and _job(w).status == "cancelled"


def test_active_jobs_are_requeued_after_crash(db, pipes):
    jid = R.JobRunner.enqueue("abc", "t")
    with session_scope() as s:
        s.get(Job, jid).status = "running"
    R.JobRunner.recover()
    assert _job(jid).status == "queued"


def test_transcribe_step_is_wired_to_the_transcription_limit():
    from app.jobs import pipelines  # noqa: F401
    steps = {s.name: s for s in R.PIPELINES["analyze"]({})}
    assert steps["transcribe"].heavy and steps["transcribe"].ram_setting == "transcribe_min_free_ram_gb"
