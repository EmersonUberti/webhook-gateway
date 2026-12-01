import json
import time

from tests.conftest import ADMIN, OLD_SECRET, STOPPED_LINE, send, signed_headers


def test_valid_webhook_is_accepted_and_opens_ticket(client):
    response = send(client, STOPPED_LINE)
    assert response.status_code == 202
    assert response.json() == {"status": "accepted", "event_id": "evt-001"}

    tickets = client.get("/admin/tickets", headers=ADMIN).json()
    assert len(tickets) == 1
    assert tickets[0]["title"] == "Linha L-07 parada"
    assert tickets[0]["priority"] == "CRITICA"

    events = client.get("/admin/events", headers=ADMIN).json()
    assert events[0]["status"] == "PROCESSED"


def test_previous_secret_still_works_during_rotation(client):
    assert send(client, STOPPED_LINE, secret=OLD_SECRET).status_code == 202


def test_wrong_secret_is_rejected(client):
    assert send(client, STOPPED_LINE, secret="segredo-do-atacante-" + "x" * 32).status_code == 401


def test_tampered_body_is_rejected(client):
    body = json.dumps(STOPPED_LINE).encode()
    headers = signed_headers(body)
    tampered = body.replace(b"L-07", b"L-99")
    assert client.post("/webhooks/chatbot", content=tampered, headers=headers).status_code == 401


def test_missing_signature_headers_are_rejected(client):
    response = client.post("/webhooks/chatbot", json=STOPPED_LINE)
    assert response.status_code == 401


def test_non_numeric_timestamp_is_rejected(client):
    body = json.dumps(STOPPED_LINE).encode()
    headers = {**signed_headers(body), "X-Timestamp": "ontem"}
    assert client.post("/webhooks/chatbot", content=body, headers=headers).status_code == 401


def test_old_request_is_rejected_as_replay(client):
    old = int(time.time()) - 3600
    assert send(client, STOPPED_LINE, timestamp=old).status_code == 401


def test_unknown_source_looks_like_bad_signature(client):
    response = send(client, STOPPED_LINE, source="desconhecida")
    assert response.status_code == 401
    assert response.json() == {"detail": "Assinatura inválida."}


def test_invalid_source_name_is_rejected(client):
    assert client.post("/webhooks/NOME_INVALIDO!", content=b"{}").status_code in (404, 422)


def test_duplicate_delivery_is_acknowledged_once(client):
    assert send(client, STOPPED_LINE).status_code == 202
    again = send(client, STOPPED_LINE)
    assert again.status_code == 200
    assert again.json()["status"] == "duplicate"
    assert len(client.get("/admin/tickets", headers=ADMIN).json()) == 1


def test_oversized_payload_is_rejected(client):
    big = {**STOPPED_LINE, "data": {"linha": "L-1", "motivo": "x" * 5000}}
    assert send(client, big).status_code == 413


def test_oversized_payload_without_content_length_is_rejected(client):
    body = json.dumps({**STOPPED_LINE, "data": {"motivo": "x" * 5000}}).encode()
    headers = signed_headers(body)

    def chunks():
        yield body[:1000]
        yield body[1000:]

    response = client.post("/webhooks/chatbot", content=chunks(), headers=headers)
    assert response.status_code == 413


def test_invalid_json_and_envelope_are_rejected(client):
    body = b"nao-e-json"
    assert (
        client.post("/webhooks/chatbot", content=body, headers=signed_headers(body)).status_code
        == 400
    )
    assert send(client, {"type": "sem.id"}).status_code == 400


def test_unknown_event_type_is_ignored(client):
    send(client, {"id": "evt-002", "type": "pedido.criado", "data": {}})
    events = client.get("/admin/events?status=IGNORED", headers=ADMIN).json()
    assert [e["event_id"] for e in events] == ["evt-002"]


def test_handler_failure_marks_event_failed_and_can_be_reprocessed(client, app):
    send(client, {"id": "evt-003", "type": "linha_producao.parada", "data": {"linha": "L-1"}})
    failed = client.get("/admin/events?status=FAILED", headers=ADMIN).json()
    assert failed[0]["error"] == "ValidationError"
    assert client.get("/admin/tickets", headers=ADMIN).json() == []

    with app.state.session_factory() as db:
        from app.models import WebhookEvent

        event = db.get(WebhookEvent, failed[0]["id"])
        event.payload = {**event.payload, "data": {"linha": "L-1", "motivo": "corrigido"}}
        db.commit()

    response = client.post(f"/admin/events/{failed[0]['id']}/reprocess", headers=ADMIN)
    assert response.status_code == 200
    assert len(client.get("/admin/tickets", headers=ADMIN).json()) == 1


def test_only_failed_events_can_be_reprocessed(client):
    send(client, STOPPED_LINE)
    event_pk = client.get("/admin/events", headers=ADMIN).json()[0]["id"]
    assert client.post(f"/admin/events/{event_pk}/reprocess", headers=ADMIN).status_code == 409
    assert client.post("/admin/events/999/reprocess", headers=ADMIN).status_code == 404


def test_admin_routes_require_token(client):
    assert client.get("/admin/events").status_code == 401
    assert client.get("/admin/events", headers={"X-Admin-Token": "errado"}).status_code == 401


def test_health_and_security_headers(client):
    response = client.get("/health")
    assert response.json() == {"status": "ok"}
    assert response.headers["X-Frame-Options"] == "DENY"
