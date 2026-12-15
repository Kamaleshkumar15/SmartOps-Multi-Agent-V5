"""Single-threaded, fixed-rate Python automation scheduler.

No overlapping jobs and no burst catch-up after a long run. Sheet idempotence
and the durable outbox remain responsible for restart/recovery.
"""
from dataclasses import dataclass
import math
import time
from threading import Event
from typing import Callable

@dataclass(frozen=True)
class Tick:
    sequence: int
    outcome: str
    skipped_slots: int
    duration_seconds: float
    error_type: str | None = None

def run_loop(job: Callable[[], bool], interval_seconds: float = 600, *,
             max_runs: int | None = None, stop: Event | None = None,
             monotonic: Callable[[], float] = time.monotonic,
             wait: Callable[[float], bool] | None = None,
             on_tick: Callable[[Tick], None] = lambda tick: None) -> int:
    """Execute immediately, then on the monotonic schedule.

    job returns True for success or False for attention; exceptions are
    recorded by type and the next scheduled tick may retry. Return nonzero
    if any iteration needed attention. Never save PII or exception messages.
    """
    if not math.isfinite(interval_seconds) or interval_seconds <= 0:
        raise ValueError("interval must be positive and finite")
    if max_runs is not None and (type(max_runs) is not int or max_runs <= 0):
        raise ValueError("max_runs must be a positive integer")
    stop = stop if stop is not None else Event()
    wait = wait if wait is not None else stop.wait
    next_due = monotonic()
    sequence = 0
    attention = False
    while not stop.is_set() and (max_runs is None or sequence < max_runs):
        remaining = next_due - monotonic()
        if remaining > 0 and wait(remaining):
            break
        if stop.is_set():
            break
        started = monotonic()
        sequence += 1
        error_type = None
        try:
            outcome = "OK" if job() else "ATTENTION"
        except Exception as error:
            outcome, error_type = "ERROR", type(error).__name__
        attention |= outcome != "OK"
        finished = monotonic()
        next_due += interval_seconds
        # Preserve the original cadence. If the previous job overran, skip
        # elapsed slots rather than running multiple concurrent catch-up jobs.
        skipped = 0
        if next_due < finished:
            skipped = math.ceil((finished - next_due) / interval_seconds)
            next_due += skipped * interval_seconds
        on_tick(Tick(sequence, outcome, skipped, round(finished-started,3), error_type))
    return int(attention)
