"""Work that takes longer than a request: started once, watched by its number, kept in memory only."""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

log = logging.getLogger("undercurrent.jobs")


@dataclass
class Job:
    id: str
    kind: str
    title: str
    status: str = "running"  # running, done, failed
    step: str = ""
    done: int = 0
    of: int = 0
    result: dict = field(default_factory=dict)
    error: str = ""

    def progress(self, step: str, done: int = 0, of: int = 0) -> None:
        self.step, self.done, self.of = step, done, of

    def view(self) -> dict:
        return dict(id=self.id, kind=self.kind, title=self.title, status=self.status, step=self.step, done=self.done, of=self.of, result=self.result, error=self.error)


_jobs: dict[str, Job] = {}
_lock = threading.Lock()


def start(kind: str, title: str, work: Callable[[Job], dict | None], expected: tuple[type[Exception], ...] = ()) -> Job:
    """Run ``work`` in a thread. A second start of the same kind returns the one that is already running."""
    with _lock:
        if running := next((j for j in _jobs.values() if j.kind == kind and j.status == "running"), None):
            return running
        job = _jobs[uuid.uuid4().hex[:12]] = Job("", kind, title)
        job.id = next(k for k, v in _jobs.items() if v is job)
        for old in [k for k, j in _jobs.items() if j.status != "running"][:-20]:
            del _jobs[old]

    def run() -> None:
        try:
            job.result = work(job) or {}
            job.status = "done"
        except expected as e:
            job.error, job.status = str(e), "failed"
        except Exception:
            log.exception("%s failed", kind)
            job.error, job.status = "Something went wrong here. The details are in the application's log.", "failed"
    threading.Thread(target=run, name=f"job-{kind}", daemon=True).start()
    return job


def get(job_id: str) -> Job | None:
    return _jobs.get(job_id)


def running() -> list[Job]:
    return [j for j in _jobs.values() if j.status == "running"]
