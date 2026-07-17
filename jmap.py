import socket
from urllib.parse import urlparse

import httpx

_original_getaddrinfo = socket.getaddrinfo


def patch_dns(stalwart_url: str) -> None:
    parsed = urlparse(stalwart_url)
    target_host = parsed.hostname

    def _patched_getaddrinfo(host, port, *args, **kwargs):
        if host == target_host:
            host = "127.0.0.1"
        return _original_getaddrinfo(host, port, *args, **kwargs)

    socket.getaddrinfo = _patched_getaddrinfo


def get_session(
    client: httpx.Client, base_url: str, username: str, password: str
) -> dict | None:
    url = f"{base_url}/.well-known/jmap"

    resp = client.get(url, auth=(username, password))
    if resp.status_code == 200:
        return resp.json()

    if resp.status_code == 401:
        resp = client.get(url, headers={"Authorization": f"Bearer {password}"})
        if resp.status_code == 200:
            return resp.json()

    return None


JMAP_USING = ["urn:ietf:params:jmap:core", "urn:ietf:params:jmap:mail"]

EMAIL_PROPERTIES = [
    "id",
    "messageId",
    "receivedAt",
    "from",
    "to",
    "subject",
    "textBody",
    "htmlBody",
    "bodyValues",
    "headers:list-unsubscribe",
]


def build_query_request(account_id: str, after: str, limit: int) -> dict:
    return {
        "using": JMAP_USING,
        "methodCalls": [
            [
                "Email/query",
                {
                    "accountId": account_id,
                    "filter": {"after": after},
                    "sort": [{"property": "receivedAt", "isAscending": False}],
                    "limit": limit,
                    "position": 0,
                },
                "q0",
            ]
        ],
    }


def build_get_request(account_id: str, ids: list[str]) -> dict:
    return {
        "using": JMAP_USING,
        "methodCalls": [
            [
                "Email/get",
                {
                    "accountId": account_id,
                    "ids": ids,
                    "properties": EMAIL_PROPERTIES,
                    "fetchTextBodyValues": True,
                    "fetchHTMLBodyValues": True,
                },
                "g0",
            ]
        ],
    }


def build_changes_request(account_id: str, since_state: str) -> dict:
    return {
        "using": JMAP_USING,
        "methodCalls": [
            [
                "Email/changes",
                {
                    "accountId": account_id,
                    "sinceState": since_state,
                },
                "c0",
            ]
        ],
    }


def build_mark_seen_request(account_id: str, ids: list[str]) -> dict:
    update = {msg_id: {"keywords/$seen": True} for msg_id in ids}
    return {
        "using": JMAP_USING,
        "methodCalls": [
            [
                "Email/set",
                {
                    "accountId": account_id,
                    "update": update,
                },
                "s0",
            ]
        ],
    }


def extract_email_ids(response: dict) -> list[str]:
    return response["methodResponses"][0][1].get("ids", [])


def extract_emails(response: dict) -> tuple[list[dict], str]:
    data = response["methodResponses"][0][1]
    return data.get("list", []), data.get("state", "")


def fetch_body(client, account_id: str, api_url: str, auth: tuple, msg_id: str) -> str | None:
    req = {
        "using": JMAP_USING,
        "methodCalls": [
            [
                "Email/get",
                {
                    "accountId": account_id,
                    "ids": [msg_id],
                    "properties": ["textBody", "htmlBody", "bodyValues"],
                    "fetchTextBodyValues": True,
                    "fetchHTMLBodyValues": True,
                },
                "g0",
            ]
        ],
    }
    resp = client.post(api_url, json=req, auth=auth)
    if resp.status_code != 200:
        return None
    data = resp.json()["methodResponses"][0][1]
    emails = data.get("list", [])
    if not emails:
        return None
    email = emails[0]
    import normalize

    return normalize.normalize_email(email)
