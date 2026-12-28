"""Stream the progress of a long call as JSON lines."""

import json
import logging
import queue
import threading
from collections.abc import Callable, Iterator

from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from agent.errors import AgentError

logger = logging.getLogger(__name__)

Emit = Callable[[BaseModel], None]


class _ClientGone(Exception):
    """Raised inside the worker to stop it once nobody is listening."""


def stream(work: Callable[[Emit], BaseModel]) -> StreamingResponse:
    """Run work in a thread and send its events, then its result or an error.

    Each line is {"type": "event" | "result" | "error", "data": {...}}. The status
    is already 200 when work fails, so clients must check for an error line.
    """
    lines: queue.SimpleQueue[tuple[str, dict] | None] = queue.SimpleQueue()
    gone = threading.Event()

    def emit(event: BaseModel) -> None:
        if gone.is_set():
            raise _ClientGone
        lines.put(("event", event.model_dump(exclude_none=True)))

    def run() -> None:
        try:
            lines.put(("result", work(emit).model_dump()))
        except _ClientGone:
            pass
        except AgentError as exc:
            logger.warning("%s: %s", exc.code, exc, exc_info=exc.__cause__)
            lines.put(("error", {"code": exc.code, "message": str(exc)}))
        except Exception:
            logger.exception("A streamed request failed")
            message = "Something went wrong on the server."
            lines.put(("error", {"code": "internal_error", "message": message}))
        finally:
            lines.put(None)

    def body() -> Iterator[str]:
        try:
            while (line := lines.get()) is not None:
                yield json.dumps({"type": line[0], "data": line[1]}) + "\n"
        finally:
            gone.set()

    threading.Thread(target=run, daemon=True).start()
    # The header stops nginx-style proxies from holding lines back.
    return StreamingResponse(
        body(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
    )
