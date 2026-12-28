import threading
from collections import OrderedDict

from fastapi import APIRouter, Request

from agent.brief import AdoptionBrief, generate_adoption_brief

from ..access import check_query
from ..schemas import BriefRequest
from ..streaming import stream

router = APIRouter(prefix="/brief", tags=["brief"])

# A commit never changes, so its brief can be reused.
MAX_SAVED = 50
_saved: OrderedDict[tuple[str, str], AdoptionBrief] = OrderedDict()
_lock = threading.Lock()


@router.post("/stream")
def brief_stream(req: BriefRequest, request: Request):
    """Write an adoption brief, sending progress as JSON lines while it runs."""
    check_query(request, req.repo_id, req.commit_sha)
    key = (req.repo_id, req.commit_sha)

    def work(emit) -> AdoptionBrief:
        with _lock:
            saved = _saved.get(key)
        if saved and not req.refresh:
            return saved
        brief = generate_adoption_brief(req.repo_id, req.commit_sha, on_event=emit)
        # Do not keep a brief that is missing sections because a service failed.
        if not any(section.error for section in brief.sections):
            with _lock:
                _saved[key] = brief
                while len(_saved) > MAX_SAVED:
                    _saved.popitem(last=False)
        return brief

    return stream(work)
