import logging
from collections.abc import Callable, Mapping

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db import utcnow
from app.models import Ticket, WebhookEvent
from app.schemas import StoppedLineData

logger = logging.getLogger(__name__)

Handler = Callable[[WebhookEvent, Session], None]


def open_ticket_for_stopped_line(event: WebhookEvent, db: Session) -> None:
    """Linha de produção parada vira chamado no service desk automaticamente."""
    data = StoppedLineData.model_validate(event.payload.get("data", {}))
    db.add(
        Ticket(
            title=f"Linha {data.linha} parada",
            description=data.motivo,
            priority="CRITICA" if data.critica else "ALTA",
            event_pk=event.id,
        )
    )


DEFAULT_HANDLERS: dict[str, Handler] = {
    "linha_producao.parada": open_ticket_for_stopped_line,
}


class EventProcessor:
    """Despacha cada evento para o handler do seu tipo, isolando falhas."""

    def __init__(
        self, session_factory: sessionmaker[Session], handlers: Mapping[str, Handler]
    ) -> None:
        self._session_factory = session_factory
        self._handlers = handlers

    def process_event(self, event_pk: int) -> str | None:
        with self._session_factory() as db:
            event = db.get(WebhookEvent, event_pk)
            if event is None or event.status != "RECEIVED":
                return None
            handler = self._handlers.get(event.event_type)
            if handler is None:
                event.status = "IGNORED"
            else:
                try:
                    handler(event, db)
                    event.status = "PROCESSED"
                    event.error = None
                except Exception as exc:
                    # Desfaz o que o handler gravou; guarda só o tipo do erro, sem dados sensíveis.
                    db.rollback()
                    event.status = "FAILED"
                    event.error = type(exc).__name__
                    logger.exception("Falha ao processar evento %s", event_pk)
            event.processed_at = utcnow()
            db.commit()
            return event.status

    def process_pending(self, limit: int = 100) -> int:
        with self._session_factory() as db:
            ids = db.scalars(
                select(WebhookEvent.id)
                .where(WebhookEvent.status == "RECEIVED")
                .order_by(WebhookEvent.id)
                .limit(limit)
            ).all()
        for event_pk in ids:
            self.process_event(event_pk)
        return len(ids)
