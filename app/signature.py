"""Assinatura HMAC-SHA256 no formato: X-Signature: sha256=<hex de HMAC(timestamp + "." + corpo)>"""

import hashlib
import hmac
from collections.abc import Iterable

from pydantic import SecretStr


class SignatureError(Exception):
    pass


def compute_signature(secret: str, timestamp: str, body: bytes) -> str:
    message = timestamp.encode() + b"." + body
    return "sha256=" + hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify_signature(
    secrets: Iterable[SecretStr],
    *,
    timestamp: str | None,
    signature: str | None,
    body: bytes,
    now: float,
    tolerance_seconds: int,
) -> None:
    if not timestamp or not signature:
        raise SignatureError("Cabeçalhos de assinatura ausentes.")
    try:
        sent_at = int(timestamp)
    except ValueError:
        raise SignatureError("Timestamp inválido.") from None
    # O timestamp entra na assinatura, então uma requisição capturada não pode ser
    # reenviada depois da janela de tolerância (proteção contra replay).
    if abs(now - sent_at) > tolerance_seconds:
        raise SignatureError("Timestamp fora da janela permitida.")
    for secret in secrets:
        expected = compute_signature(secret.get_secret_value(), timestamp, body)
        if hmac.compare_digest(expected, signature):
            return
    raise SignatureError("Assinatura inválida.")
