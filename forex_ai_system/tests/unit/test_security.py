
from forex_ai_system.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_api_key,
    generate_secure_token,
    hash_password,
    verify_password,
)


class TestSecurity:
    def test_create_access_token(self):
        data = {"sub": "test_user", "role": "trader"}
        token = create_access_token(data)
        assert token is not None

        decoded = decode_token(token)
        assert decoded["sub"] == "test_user"
        assert decoded["role"] == "trader"
        assert decoded["type"] == "access"

    def test_create_refresh_token(self):
        data = {"sub": "test_user"}
        token = create_refresh_token(data)
        assert token is not None

        decoded = decode_token(token)
        assert decoded["type"] == "refresh"

    def test_token_expiry(self):
        from datetime import timedelta
        data = {"sub": "test_user"}
        token = create_access_token(data, expires_delta=timedelta(seconds=1))
        assert token is not None

    def test_hash_password(self):
        password = "test_password_123"
        hashed = hash_password(password)
        assert hashed != password
        assert verify_password(password, hashed)

    def test_verify_password_wrong(self):
        hashed = hash_password("correct_password")
        assert not verify_password("wrong_password", hashed)

    def test_generate_api_key(self):
        api_key = generate_api_key()
        assert api_key.startswith("fxai_")
        assert len(api_key) > 10

    def test_generate_secure_token(self):
        token = generate_secure_token()
        assert len(token) > 0
        assert isinstance(token, str)
