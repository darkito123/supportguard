"""HMAC-SHA256 signing and verification for webhook requests.

The signature is computed over the RAW request bytes, exactly as received.
Re-serialising parsed JSON would change whitespace and key order and break it.
Header format: `X-Signature: sha256=<hex digest>`.
"""
import hashlib
import hmac
from typing import Optional

PREFIX = "sha256="


def sign(secret: str, raw_body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return PREFIX + digest


def verify(secret: str, raw_body: bytes, header: Optional[str]) -> bool:
    if not header or not header.startswith(PREFIX):
        return False
    expected = sign(secret, raw_body)
    # compare_digest takes the same time however many leading characters match,
    # so an attacker cannot guess the signature one character at a time.
    return hmac.compare_digest(expected, header)
