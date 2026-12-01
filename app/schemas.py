from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

EventStatus = Literal["RECEIVED", "PROCESSED", "FAILED", "IGNORED"]


class WebhookEnvelope(BaseModel):
    """Formato mínimo esperado de qualquer origem."""

    model_config = ConfigDict(extra="allow")

    id: str = Field(pattern=r"^[A-Za-z0-9_.:-]{1,100}$")
    type: str = Field(pattern=r"^[a-z0-9_.]{1,100}$")
    data: dict[str, Any] = Field(default_factory=dict)


class StoppedLineData(BaseModel):
    model_config = ConfigDict(extra="ignore")

    linha: str = Field(min_length=1, max_length=50)
    motivo: str = Field(min_length=1, max_length=1000)
    critica: bool = False


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    event_id: str
    event_type: str
    status: EventStatus
    error: str | None
    received_at: datetime
    processed_at: datetime | None


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    priority: str
    event_pk: int
    created_at: datetime
