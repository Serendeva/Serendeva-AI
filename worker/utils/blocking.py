"""Run blocking work off the event loop, with a deadline.

A blocked loop stops BullMQ lock renewal, so jobs are declared stalled and processed twice
(SYSTEM_ARCHITECTURE.md §8). Image, mesh and inference calls go through here.
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import ParamSpec, TypeVar

_P = ParamSpec("_P")
_T = TypeVar("_T")


async def run_blocking(
    func: Callable[_P, _T], *args: _P.args, timeout_s: float, **kwargs: _P.kwargs
) -> _T:
    """Run ``func`` in a worker thread and wait at most ``timeout_s`` seconds for it.

    Raises ``TimeoutError`` at the deadline. A thread cannot be killed, so the abandoned call keeps
    running until it returns; its result is discarded. Exceptions from ``func`` propagate unchanged.
    """
    if timeout_s <= 0:
        raise ValueError("timeout_s must be positive")
    async with asyncio.timeout(timeout_s):
        return await asyncio.to_thread(func, *args, **kwargs)
