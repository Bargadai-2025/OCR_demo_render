import asyncio
import time
from collections.abc import AsyncIterator


async def iter_verification_stream_events(
    queue: asyncio.Queue,
    worker_task: asyncio.Task,
    heartbeat_seconds: float,
) -> AsyncIterator[dict]:
    """Yield queue events; emit heartbeats while the worker runs so proxies keep the connection open."""
    interval = float(heartbeat_seconds)
    if interval <= 0:
        interval = 15.0
    while True:
        try:
            item = await asyncio.wait_for(queue.get(), timeout=interval)
        except asyncio.TimeoutError:
            if worker_task.done():
                worker_exc = worker_task.exception()
                if worker_exc is not None:
                    raise worker_exc
                async for drained in _drain_worker_queue(queue):
                    yield drained
                break
            yield {"event": "heartbeat", "ts": int(time.time())}
            continue
        if item is None:
            break
        yield item


async def _drain_worker_queue(queue: asyncio.Queue) -> AsyncIterator[dict]:
    """Worker finished; thread-safe queue puts may still be pending on the event loop."""
    while True:
        await asyncio.sleep(0)
        try:
            item = queue.get_nowait()
        except asyncio.QueueEmpty:
            item = await queue.get()
        if item is None:
            break
        yield item
