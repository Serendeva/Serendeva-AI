from __future__ import annotations

import threading

import pytest

from worker.utils.blocking import run_blocking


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
