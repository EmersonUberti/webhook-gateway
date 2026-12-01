import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session

from app.config import Settings
from app.processing import EventProcessor

_admin_header = APIKeyHeader(name="X-Admin-Token", auto_error=False)


def get_settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Iterator[Session]:
    db: Session = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def get_processor(request: Request) -> EventProcessor:
    return request.app.state.processor


SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
DbSession = Annotated[Session, Depends(get_db)]
ProcessorDep = Annotated[EventProcessor, Depends(get_processor)]


def require_admin(
    settings: SettingsDep, token: Annotated[str | None, Security(_admin_header)]
) -> None:
    expected = settings.admin_token.get_secret_value().encode()
    if not token or not hmac.compare_digest(token.encode(), expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Não autorizado.")
