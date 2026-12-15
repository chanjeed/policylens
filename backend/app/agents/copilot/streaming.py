"""Bridge synchronous authorized reads to SSE, keeping the request DB alive."""
import json
import logging
from threading import Event

import anyio
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from .progress import listener, stopped


class Cancelled(Exception):
    pass


def frame(name, data):
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def stream(work, on_cancel):
    stop = Event()
    send, receive = anyio.create_memory_object_stream(32)

    def publish(stage):
        if stop.is_set():
            raise Cancelled
        anyio.from_thread.run_sync(send.send_nowait, ("status", {"stage": stage}))

    def execute():
        progress = listener.set(publish)
        cancellation = stopped.set(stop)
        try:
            result = work()
            return "result", result
        except Cancelled:
            on_cancel()
            return "error", {"code": "cancelled"}
        except HTTPException as exc:
            return "error", {"status": exc.status_code}
        except Exception as exc:
            logging.getLogger(__name__).error("Copilot failed (%s)", type(exc).__name__)
            return "error", {"code": "unavailable"}
        finally:
            listener.reset(progress)
            stopped.reset(cancellation)

    async def produce():
        async with send:
            await send.send(await anyio.to_thread.run_sync(execute))

    async def events():
        yield frame("started", {})
        async with receive, anyio.create_task_group() as group:
            group.start_soon(produce)
            try:
                while True:
                    with anyio.move_on_after(10) as timeout:
                        name, data = await receive.receive()
                    if timeout.cancel_called:
                        yield ": heartbeat\n\n"
                        continue
                    yield frame(name, data)
                    if name == "result":
                        yield frame("done", {})
                        break
                    if name == "error":
                        break
            finally:
                stop.set()
                group.cancel_scope.cancel()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"X-Accel-Buffering": "no"})
