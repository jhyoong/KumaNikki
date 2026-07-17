import json
from unittest.mock import MagicMock

import jmap


def _mock_response(status_code, json_data):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    resp.text = json.dumps(json_data)
    return resp


def test_get_session_basic_auth():
    session_data = {
        "accounts": {"acc1": {"name": "test"}},
        "apiUrl": "https://example.com/jmap",
        "capabilities": {"urn:ietf:params:jmap:core": {}, "urn:ietf:params:jmap:mail": {}},
    }
    client = MagicMock()
    client.get.return_value = _mock_response(200, session_data)

    result = jmap.get_session(client, "https://example.com", "user", "pass")
    assert result is not None
    assert result["apiUrl"] == "https://example.com/jmap"


def test_get_session_falls_back_to_bearer():
    session_data = {
        "accounts": {"acc1": {"name": "test"}},
        "apiUrl": "https://example.com/jmap",
        "capabilities": {"urn:ietf:params:jmap:core": {}, "urn:ietf:params:jmap:mail": {}},
    }
    client = MagicMock()
    client.get.side_effect = [
        _mock_response(401, {"error": "unauthorized"}),
        _mock_response(200, session_data),
    ]

    result = jmap.get_session(client, "https://example.com", "user", "pass")
    assert result is not None


def test_get_session_returns_none_on_failure():
    client = MagicMock()
    client.get.return_value = _mock_response(403, {"error": "forbidden"})

    result = jmap.get_session(client, "https://example.com", "user", "pass")
    assert result is None


def test_build_query_request():
    req = jmap.build_query_request("acc1", "2026-06-14T00:00:00Z", 50)
    assert req["methodCalls"][0][0] == "Email/query"
    call_args = req["methodCalls"][0][1]
    assert call_args["accountId"] == "acc1"
    assert call_args["limit"] == 50
    assert call_args["filter"]["after"] == "2026-06-14T00:00:00Z"


def test_build_get_request():
    req = jmap.build_get_request("acc1", ["id1", "id2"])
    assert req["methodCalls"][0][0] == "Email/get"
    call_args = req["methodCalls"][0][1]
    assert call_args["ids"] == ["id1", "id2"]
    assert call_args["fetchTextBodyValues"] is True
    assert call_args["fetchHTMLBodyValues"] is True


def test_build_changes_request():
    req = jmap.build_changes_request("acc1", "state123")
    assert req["methodCalls"][0][0] == "Email/changes"
    call_args = req["methodCalls"][0][1]
    assert call_args["sinceState"] == "state123"


def test_extract_email_ids():
    response = {
        "methodResponses": [
            ["Email/query", {"ids": ["id1", "id2", "id3"], "queryState": "qs1"}, "q0"]
        ]
    }
    ids = jmap.extract_email_ids(response)
    assert ids == ["id1", "id2", "id3"]


def test_extract_emails():
    response = {
        "methodResponses": [
            [
                "Email/get",
                {
                    "list": [
                        {
                            "id": "id1",
                            "messageId": ["<msg1@example.com>"],
                            "receivedAt": "2026-07-01T10:00:00Z",
                            "from": [{"email": "alice@example.com"}],
                            "subject": "Hello",
                            "textBody": [{"partId": "1"}],
                            "bodyValues": {"1": {"value": "body text"}},
                        }
                    ],
                    "state": "s1",
                },
                "g0",
            ]
        ]
    }
    emails, state = jmap.extract_emails(response)
    assert len(emails) == 1
    assert emails[0]["id"] == "id1"
    assert state == "s1"


def test_fetch_body_returns_text():
    response_data = {
        "methodResponses": [
            [
                "Email/get",
                {
                    "list": [
                        {
                            "id": "msg1",
                            "textBody": [{"partId": "1"}],
                            "htmlBody": [],
                            "bodyValues": {"1": {"value": "Hello world"}},
                        }
                    ],
                    "state": "s1",
                },
                "g0",
            ]
        ]
    }
    client = MagicMock()
    client.post.return_value = _mock_response(200, response_data)

    result = jmap.fetch_body(client, "acc1", "https://example.com/jmap", ("user", "pass"), "msg1")
    assert result == "Hello world"


def test_fetch_body_returns_none_when_not_found():
    response_data = {
        "methodResponses": [
            ["Email/get", {"list": [], "state": "s1"}, "g0"]
        ]
    }
    client = MagicMock()
    client.post.return_value = _mock_response(200, response_data)

    result = jmap.fetch_body(client, "acc1", "https://example.com/jmap", ("user", "pass"), "msg1")
    assert result is None


def test_fetch_body_returns_none_on_http_error():
    client = MagicMock()
    client.post.return_value = _mock_response(500, {})

    result = jmap.fetch_body(client, "acc1", "https://example.com/jmap", ("user", "pass"), "msg1")
    assert result is None
