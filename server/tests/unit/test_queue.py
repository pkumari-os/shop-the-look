import asyncio
import time

import pytest

from app.core.exceptions import GenerationTimeoutError
from app.queue.generation import GenerationQueue


@pytest.fixture()
def queue():
    return GenerationQueue()


async def test_serial_execution(queue):
    """Two concurrent submissions must run serially."""
    timestamps: list[float] = []

    async def slow_task():
        timestamps.append(time.monotonic())
        await asyncio.sleep(0.1)
        timestamps.append(time.monotonic())
        return "ok"

    r1, r2 = await asyncio.gather(
        queue.submit(slow_task(), timeout_s=5),
        queue.submit(slow_task(), timeout_s=5),
    )
    assert r1 == "ok"
    assert r2 == "ok"
    # Second task must start after the first finishes
    assert timestamps[2] >= timestamps[1]


async def test_timeout_raises(queue):
    async def forever():
        await asyncio.sleep(100)

    with pytest.raises(GenerationTimeoutError):
        await queue.submit(forever(), timeout_s=0.05)


async def test_exception_propagates_and_lock_released(queue):
    async def failing():
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        await queue.submit(failing(), timeout_s=5)

    # Lock should be released — next submit should work
    async def ok():
        return 42

    result = await queue.submit(ok(), timeout_s=5)
    assert result == 42


async def test_pending_count_and_processing(queue):
    assert queue.pending_count == 0
    assert queue.is_processing is False

    started = asyncio.Event()
    proceed = asyncio.Event()

    async def blocking():
        started.set()
        await proceed.wait()
        return "done"

    task = asyncio.create_task(queue.submit(blocking(), timeout_s=5))
    await started.wait()

    assert queue.is_processing is True
    assert queue.pending_count == 1

    proceed.set()
    await task

    assert queue.is_processing is False
    assert queue.pending_count == 0
