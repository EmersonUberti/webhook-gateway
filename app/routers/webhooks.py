import json
import logging
import time
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.deps import ProcessorDep, SettingsDep
from app.models import WebhookEvent
from app.schemas import WebhookEnvelope
from app.signature import SignatureError, verify_signature

logger = logging.getLogger(__name__)
router = APIRouter(tags=["webhooks"])

Source = Annotated[str, Path(pattern=r"^[a-z0-9_-]{1,50}$")]
_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Assinatura inválida."
)


async def _read_limited_body(request: Request, limit: int) -> bytes:
    too_large = HTTPException(status_code=413, detail="Payload muito grande.")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise too_large
    # Lê em blocos e para no limite, mesmo que o Content-Length tenha mentido.
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise too_large
        chunks.append(chunk)
    return b"".join(chunks)


def _store_event(
    session_factory: sessionmaker[Session], source: str, envelope: WebhookEnvelope, payload: dict
) -> int | None:
    """Grava o evento; devolve None quando ele já tinha sido recebido."""
    with session_factory() as db:
        event = WebhookEvent(
            source=source, event_id=envelope.id, event_type=envelope.type, payload=payload
        )
        db.add(event)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None
        return event.id


@router.post("/webhooks/{source}", status_code=status.HTTP_202_ACCEPTED)
async def receive_webhook(
    source: Source,
    request: Request,
    background: BackgroundTasks,
    settings: SettingsDep,
    processor: ProcessorDep,
) -> JSONResponse:
    body = await _read_limited_body(request, settings.max_body_bytes)

    # Origem desconhecida responde igual a assinatura errada: não revela quais existem.
    secrets = settings.secrets.get(source)
    if secrets is None:
        raise _UNAUTHORIZED
    try:
        verify_signature(
            secrets,
            timestamp=request.headers.get("X-Timestamp"),
            signature=request.headers.get("X-Signature"),
            body=body,
            now=time.time(),
            tolerance_seconds=settings.timestamp_tolerance_seconds,
        )
    except SignatureError as exc:
        logger.warning("Webhook rejeitado de %s: %s", source, exc)
        raise _UNAUTHORIZED from None

    try:
        payload = json.loads(body)
        envelope = WebhookEnvelope.model_validate(payload)
    # RecursionError: JSON aninhado demais ("[[[[...]]]]") estoura a pilha do parser.
    except (ValueError, RecursionError, ValidationError):
        raise HTTPException(status_code=400, detail="Payload inválido.") from None

    event_pk = await run_in_threadpool(
        _store_event, request.app.state.session_factory, source, envelope, payload
    )
    if event_pk is None:
        # Reentrega da origem: confirma com 200 para ela parar de tentar.
        return JSONResponse({"status": "duplicate", "event_id": envelope.id})

    # Responde rápido e processa depois, para a origem não estourar o timeout.
    background.add_task(processor.process_event, event_pk)
    return JSONResponse(
        {"status": "accepted", "event_id": envelope.id}, status_code=status.HTTP_202_ACCEPTED
    )
