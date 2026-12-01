import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.config import Settings
from app.main import create_app
from app.models import WebhookEvent
from app.processing import EventProcessor
from app.signature import SignatureError, compute_signature, verify_signature


def test_signature_roundtrip_and_tolerance():
    secret = SecretStr("s" * 40)
    sig = compute_signature("s" * 40, "1000", b"{}")
    verify_signature(
        [secret], timestamp="1000", signature=sig, body=b"{}", now=1100, tolerance_seconds=300
    )
    with pytest.raises(SignatureError, match="janela"):
        verify_signature(
            [secret], timestamp="1000", signature=sig, body=b"{}", now=2000, tolerance_seconds=300
        )


def test_weak_secrets_are_rejected():
    with pytest.raises(ValidationError):
        Settings(secrets={"x": ["curto"]}, admin_token="t" * 40)
    with pytest.raises(ValidationError):
        Settings(secrets={"x": []}, admin_token="t" * 40)


def test_pending_events_are_resumed_on_startup(settings):
    first = create_app(settings)
    with TestClient(first), first.state.session_factory() as db:
        db.add(WebhookEvent(source="chatbot", event_id="e1", event_type="x.y", payload={}))
        db.commit()

    # Simula um restart: o evento que ficou RECEIVED é processado na subida.
    second = create_app(settings)
    with TestClient(second), second.state.session_factory() as db:
        assert db.get(WebhookEvent, 1).status == "IGNORED"


def test_processor_skips_missing_or_already_processed(client, app):
    processor = EventProcessor(app.state.session_factory, {})
    assert processor.process_event(999) is None
