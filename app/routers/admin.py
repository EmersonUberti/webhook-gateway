from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select

from app.deps import DbSession, ProcessorDep, require_admin
from app.models import Ticket, WebhookEvent
from app.schemas import EventOut, EventStatus, TicketOut

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])

Limit = Annotated[int, Query(ge=1, le=200)]


@router.get("/events", response_model=list[EventOut])
def list_events(
    db: DbSession,
    status_filter: Annotated[EventStatus | None, Query(alias="status")] = None,
    limit: Limit = 50,
) -> Sequence[WebhookEvent]:
    query = select(WebhookEvent).order_by(WebhookEvent.id.desc()).limit(limit)
    if status_filter is not None:
        query = query.where(WebhookEvent.status == status_filter)
    return db.scalars(query).all()


@router.post("/events/{event_pk}/reprocess", response_model=EventOut)
def reprocess_event(
    event_pk: int, db: DbSession, processor: ProcessorDep, background: BackgroundTasks
) -> WebhookEvent:
    event = db.get(WebhookEvent, event_pk)
    if event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evento não encontrado.")
    if event.status != "FAILED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Somente eventos com falha podem ser reprocessados.",
        )
    event.status = "RECEIVED"
    event.error = None
    db.commit()
    background.add_task(processor.process_event, event.id)
    return event


@router.get("/tickets", response_model=list[TicketOut])
def list_tickets(db: DbSession, limit: Limit = 50) -> Sequence[Ticket]:
    return db.scalars(select(Ticket).order_by(Ticket.id.desc()).limit(limit)).all()
