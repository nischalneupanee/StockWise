import uuid
from datetime import timedelta

import pytest

from app.core.exceptions import AuthenticationError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_refresh_token,
    hash_password,
    hash_token,
    verify_password,
)


def test_argon2id_password_hashing_and_verification() -> None:
    raw = "StrongPass!2026"
    hashed = hash_password(raw)
    assert hashed.startswith("$argon2id$")
    assert hashed != raw
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPass!2026", hashed) is False
    assert verify_password(raw, "not-a-valid-hash") is False


def test_access_token_creation_and_decoding() -> None:
    user_id = uuid.uuid4()
    business_id = uuid.uuid4()
    token, jti, expires_at = create_access_token(
        user_id=user_id,
        business_id=business_id,
        role="admin",
    )
    payload = decode_access_token(token)
    assert payload["sub"] == str(user_id)
    assert payload["business_id"] == str(business_id)
    assert payload["role"] == "admin"
    assert payload["jti"] == jti
    assert payload["type"] == "access"
    assert expires_at is not None


def test_expired_access_token_raises_authentication_error() -> None:
    token, _, _ = create_access_token(
        user_id=uuid.uuid4(),
        business_id=uuid.uuid4(),
        role="staff",
        expires_delta=timedelta(seconds=-5),
    )
    with pytest.raises(AuthenticationError) as exc_info:
        decode_access_token(token)
    assert exc_info.value.code == "TOKEN_EXPIRED"


def test_refresh_token_generation_and_hashing() -> None:
    raw_a = generate_refresh_token()
    raw_b = generate_refresh_token()
    assert raw_a != raw_b
    assert len(raw_a) >= 40
    hash_a = hash_token(raw_a)
    assert len(hash_a) == 64
    assert hash_a == hash_token(raw_a)
    assert hash_a != hash_token(raw_b)
