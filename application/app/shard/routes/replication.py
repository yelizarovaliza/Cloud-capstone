from fastapi import APIRouter, Query, Request, status

from app.api.routes.tables import problem_response
from app.schemas.replication_event import ReplicationEvent

router = APIRouter(
    prefix="/v1/internal/replication",
    tags=["Internal Replication"],
)


@router.get(
    "/events",
    response_model=list[ReplicationEvent],
    response_model_by_alias=True,
    responses={
        403: {"description": "Replication events are served by the Leader"},
    },
)
def get_replication_events(
    request: Request,
    after_offset: int = Query(
        default=0,
        alias="afterOffset",
        ge=0,
    ),
):
    """Return ordered Leader events after the supplied offset."""

    if request.app.state.role != "leader":
        return problem_response(
            status.HTTP_403_FORBIDDEN,
            "Follower cannot serve replication events",
            "Replication events must be retrieved from the Leader.",
        )

    record_store = request.app.state.record_store
    return record_store.get_events(
        record_store.shard_id,
        after_offset=after_offset,
    )

@router.get(
    "/status",
    responses={
        403: {
            "description": "Only the leader can provide replication status."
        }
    },
)
def get_replication_status(request: Request):
    if request.app.state.role != "leader":
        return problem_response(
            403,
            "Forbidden",
            "Only the leader can provide replication status.",
        )

    record_store = request.app.state.record_store

    return {
        "shardId": record_store.shard_id,
        "lastOffset": record_store.get_last_offset(record_store.shard_id),
    }