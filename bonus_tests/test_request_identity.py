import json

import pytest

from bonus.request_identity import AUTHENTICATED_PRINCIPAL_HEADER, principal_from_headers


def test_parses_request_scoped_student_identity():
    principal = principal_from_headers({
        AUTHENTICATED_PRINCIPAL_HEADER: json.dumps({
            "user_id": 12, "role": "student", "scopes": ["portal:read", "portal:write"]
        })
    })
    assert principal == {"user_id": 12, "role": "student", "scopes": {"portal:read", "portal:write"}}


def test_missing_or_malformed_identity_is_rejected():
    for headers in (None, {}, {AUTHENTICATED_PRINCIPAL_HEADER: "not-json"}):
        with pytest.raises(PermissionError):
            principal_from_headers(headers)


def test_admin_cannot_receive_write_scope():
    with pytest.raises(PermissionError):
        principal_from_headers({
            AUTHENTICATED_PRINCIPAL_HEADER: json.dumps({
                "user_id": 7, "role": "admin", "scopes": ["portal:read", "portal:write"]
            })
        })


def test_boolean_user_id_is_not_accepted_as_integer_identity():
    with pytest.raises(PermissionError):
        principal_from_headers({
            AUTHENTICATED_PRINCIPAL_HEADER: json.dumps({
                "user_id": True, "role": "student", "scopes": ["portal:read"]
            })
        })
