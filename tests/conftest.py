import json
import time
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.signature import compute_signature

SECRET = "segredo-da-origem-" + "a" * 32
OLD_SECRET = "segredo-antigo-" + "b" * 32
ADMIN = {"X-Admin-Token": "t" * 40}

STOPPED_LINE = {
    "id": "evt-001",
    "type": "linha_producao.parada",
    "data": {"linha": "L-07", "motivo": "Esteira travada no setor de injeção", "critica": True},
}


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        secrets={"chatbot": [SECRET, OLD_SECRET]},
        admin_token="t" * 40,
        max_body_bytes=2048,
    )


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


def signed_headers(body: bytes, secret: str = SECRET, timestamp: int | None = None) -> dict:
    ts = str(timestamp if timestamp is not None else int(time.time()))
    return {
        "Content-Type": "application/json",
        "X-Timestamp": ts,
        "X-Signature": compute_signature(secret, ts, body),
    }


def send(client: TestClient, payload: dict, source: str = "chatbot", **kwargs):
    body = json.dumps(payload).encode()
    return client.post(f"/webhooks/{source}", content=body, headers=signed_headers(body, **kwargs))
