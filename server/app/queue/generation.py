"""Serialized generation queue using asyncio.Lock.

On single-GPU hardware only one VLM/image-gen call can run at a time.
This queue serializes AI calls and applies per-call timeouts.
"""

import asyncio
from collections.abc import Coroutine
from typing import Any, TypeVar

from app.core.exceptions import GenerationTimeoutError

T = TypeVar("T")


class GenerationQueue:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._pending = 0
        self._processing = False

    @property
    def pending_count(self) -> int:
        return self._pending

    @property
    def is_processing(self) -> bool:
        return self._processing

    async def submit(self, coro: Coroutine[Any, Any, T], timeout_s: float) -> T:
        self._pending += 1
        try:
            async with self._lock:
                self._processing = True
                try:
                    return await asyncio.wait_for(coro, timeout=timeout_s)
                except asyncio.TimeoutError:
                    raise GenerationTimeoutError(
                        "generation_timeout",
                        f"Generation timed out after {timeout_s}s",
                    )
                finally:
                    self._processing = False
        finally:
            self._pending -= 1
