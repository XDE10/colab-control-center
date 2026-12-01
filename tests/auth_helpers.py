"""HTTP helpers for exercising the dashboard's browser pairing boundary."""

import json
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


_PAIRINGS: dict[str, dict[str, object]] = {}


def _origin(url: str) -> str:
    parsed = urlsplit(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def pair_server(url: str, pairing_token: str) -> dict[str, str]:
    origin = _origin(url)
    request = Request(
        origin + "/api/auth/pair", method="POST",
        data=json.dumps({"pairing_token": pairing_token}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urlopen(request, timeout=3) as response:
        payload = json.load(response)
        set_cookie = response.headers["Set-Cookie"]
    headers = {
        "Cookie": set_cookie.split(";", 1)[0],
        "X-Colab-Client": payload["client_token"],
        "X-Colab-CSRF": payload["csrf_token"],
    }
    _PAIRINGS[origin] = {"headers": headers, "set_cookie": set_cookie}
    return dict(headers)


def auth_headers(url: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers = dict(_PAIRINGS[_origin(url)]["headers"])
    if extra:
        headers.update(extra)
    return headers


def pairing_cookie(url: str) -> str:
    return str(_PAIRINGS[_origin(url)]["set_cookie"])
