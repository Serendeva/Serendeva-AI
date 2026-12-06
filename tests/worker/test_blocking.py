from __future__ import annotations

import asyncio
import threading

import pytest

from worker.utils.blocking import run_blocking


async def test_the_event_loop_keeps_serving_other_work_while_blocking_work_runs() -> None:
    """The reason the helper exists: BullMQ's lock renewal is a coroutine that must keep getting turns."""
    started, release = threading.Event(), threading.Event()

    def blocking_call() -> str:
        started.set()
        release.wait(timeout=5)  # stands in for decoding an image or running a model
        return "done"

    work = asyncio.create_task(run_blocking(blocking_call, timeout_s=5))
    while not started.is_set():
        await asyncio.sleep(0)
    ticks = 0
    for _ in range(20):  # if the loop were blocked, none of these sleeps could complete
        await asyncio.sleep(0)
        ticks += 1
    assert ticks == 20 and not work.done()
    release.set()
    assert await work == "done"


async def test_runs_the_function_off_the_event_loop_thread() -> None:
    loop_thread = threading.get_ident()
    assert await run_blocking(threading.get_ident, timeout_s=5) != loop_thread


async def test_passes_arguments_and_returns_the_result() -> None:
    assert await run_blocking(pow, 2, 10, timeout_s=5) == 1024


async def test_propagates_the_functions_exception_unchanged() -> None:
    def fail() -> None:
        raise KeyError("boom")

    with pytest.raises(KeyError):
        await run_blocking(fail, timeout_s=5)


async def test_a_call_that_outlives_its_timeout_raises_timeout_error() -> None:
    release = threading.Event()
    try:
        with pytest.raises(TimeoutError):
            await run_blocking(release.wait, timeout_s=0.05)
    finally:
        release.set()  # let the abandoned worker thread finish


async def test_rejects_a_non_positive_timeout() -> None:
    with pytest.raises(ValueError):
        await run_blocking(int, timeout_s=0)
