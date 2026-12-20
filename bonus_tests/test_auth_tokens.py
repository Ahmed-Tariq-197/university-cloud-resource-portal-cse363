import base64
import json

from bonus.auth_tokens import create_agent_token


def _decode(part):
    return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))


def test_agent_token_is_short_lived_and_user_scoped(monkeypatch):
    monkeypatch.setenv("MCP_JWT_SECRET", "a" * 48)
    token = create_agent_token(user_id=42, role="student")
    header, claims, signature = token.split(".")
    assert _decode(header) == {"alg": "HS256", "typ": "JWT"}
    payload = _decode(claims)
    assert payload["sub"] == "42"
    assert payload["role"] == "student"
    assert payload["scope"] == ["portal:read", "portal:write"]
    assert payload["exp"] - payload["iat"] == 300
    assert signature


def test_admin_agent_token_is_read_only(monkeypatch):
    monkeypatch.setenv("MCP_JWT_SECRET", "b" * 48)
    payload = _decode(create_agent_token(user_id=7, role="admin").split(".")[1])
    assert payload["scope"] == ["portal:read"]


def test_token_creation_rejects_placeholder_secret(monkeypatch):
    monkeypatch.setenv("MCP_JWT_SECRET", "replace-with-a-distinct-random-secret-at-least-32-characters")
    try:
        create_agent_token(user_id=42, role="student")
    except RuntimeError as exc:
        assert "distinct random" in str(exc)
    else:
        raise AssertionError("A placeholder token secret was accepted.")


def test_agent_token_verifier_accepts_valid_token(monkeypatch):
    from bonus.auth_tokens import verify_agent_token

    monkeypatch.setenv("MCP_JWT_SECRET", "c" * 48)
    principal = verify_agent_token(create_agent_token(user_id=19, role="student"))
    assert principal == {
        "user_id": 19,
        "role": "student",
        "scopes": {"portal:read", "portal:write"},
        "source": "portal-agent",
    }


def test_agent_token_verifier_rejects_tampering(monkeypatch):
    from bonus.auth_tokens import verify_agent_token

    monkeypatch.setenv("MCP_JWT_SECRET", "d" * 48)
    token = create_agent_token(user_id=19, role="student")
    header, claims, signature = token.split(".")
    tampered_claims = claims[:-1] + ("A" if claims[-1] != "A" else "B")
    assert verify_agent_token(f"{header}.{tampered_claims}.{signature}") is None


def test_agent_token_verifier_rejects_wrong_secret(monkeypatch):
    from bonus.auth_tokens import verify_agent_token

    monkeypatch.setenv("MCP_JWT_SECRET", "e" * 48)
    token = create_agent_token(user_id=19, role="student")
    monkeypatch.setenv("MCP_JWT_SECRET", "f" * 48)
    assert verify_agent_token(token) is None
