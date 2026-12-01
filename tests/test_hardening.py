"""Testes das correções encontradas na revisão de código."""

from tests.conftest import signed_headers


def test_deeply_nested_json_returns_400_not_500(client, settings):
    settings.max_body_bytes = 64 * 1024
    body = b"[" * 5000 + b"]" * 5000  # cabe no limite de tamanho, mas é aninhado demais
    response = client.post("/webhooks/chatbot", content=body, headers=signed_headers(body))
    assert response.status_code == 400


def test_json_array_instead_of_object_returns_400(client):
    body = b'[{"id": "evt-1", "type": "x.y"}]'
    response = client.post("/webhooks/chatbot", content=body, headers=signed_headers(body))
    assert response.status_code == 400
