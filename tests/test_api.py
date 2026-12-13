"""Tests for API authentication and response handling."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from urllib.error import HTTPError

from biathlon import api


class _Response:
    def __init__(self, body: bytes, status: int = 200):
        self.body = body
        self.status = status
        self.reason = "OK"

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return self.body


def test_request_preserves_http_status_for_auth_recovery(monkeypatch):
    def fake_urlopen(request, timeout):
        raise HTTPError(request.full_url, 401, "Authentication required", {}, None)

    monkeypatch.setattr(api, "urlopen", fake_urlopen)

    try:
        api._request("https://example.test")
    except api.BiathlonError as exc:
        assert exc.status == 401
    else:
        raise AssertionError("expected BiathlonError")


def test_request_rejects_incomplete_response(monkeypatch):
    class IncompleteResponse(_Response):
        def read(self):
            raise IncompleteRead(b"partial", 10)

    monkeypatch.setattr(
        api, "urlopen", lambda request, timeout: IncompleteResponse(b"")
    )

    try:
        api._request("https://example.test")
    except api.BiathlonError as exc:
        assert str(exc) == "Incomplete response body"
    else:
        raise AssertionError("expected BiathlonError")


def test_fetch_json_refreshes_api_key_after_401(monkeypatch):
    calls: list[tuple[str, dict[str, str]]] = []
    monkeypatch.setattr(api, "_api_key", None)

    def fake_urlopen(request, timeout):
        headers = {key.lower(): value for key, value in request.header_items()}
        calls.append((request.full_url, headers))
        if request.full_url.endswith("/Events?SeasonId=2627&Level=1"):
            if "apikey" not in headers:
                raise HTTPError(
                    request.full_url, 401, "Authentication required", {}, None
                )
            return _Response(b"[]")
        if request.full_url == api.SITE_URL:
            return _Response(b'<script src="/js/app.js"></script>')
        if request.full_url.endswith("/js/app.js"):
            return _Response(b'window.ApiKey = "12345678-1234-1234-1234-123456789012";')
        raise AssertionError(request.full_url)

    monkeypatch.setattr(api, "urlopen", fake_urlopen)

    assert api.fetch_json("Events?SeasonId=2627&Level=1") == []
    assert calls[-1][1]["apikey"] == "12345678-1234-1234-1234-123456789012"


def test_failed_refresh_does_not_discard_existing_key(monkeypatch):
    monkeypatch.setattr(api, "_api_key", "stale-key")
    monkeypatch.setattr(api, "_fetch_api_key", lambda: None)
    calls: list[dict[str, str]] = []

    def fake_urlopen(request, timeout):
        headers = {key.lower(): value for key, value in request.header_items()}
        calls.append(headers)
        if len(calls) == 1:
            raise HTTPError(request.full_url, 401, "", {}, None)
        return _Response(b"[]")

    monkeypatch.setattr(api, "urlopen", fake_urlopen)

    assert api.fetch_json("Events?SeasonId=2627&Level=1") == []
    assert api._api_key == "stale-key"
    assert calls[-1]["apikey"] == "stale-key"


def test_concurrent_refreshes_share_discovered_key(monkeypatch):
    monkeypatch.setattr(api, "_api_key", "stale-key")
    first_requests = threading.Barrier(2)
    call_lock = threading.Lock()
    call_count = 0
    discovery_count = 0

    def discover_key():
        nonlocal discovery_count
        with call_lock:
            discovery_count += 1
        return "fresh-key"

    def fake_urlopen(request, timeout):
        nonlocal call_count
        with call_lock:
            call_count += 1
            current_call = call_count
        if current_call <= 2:
            first_requests.wait(timeout=2)
            raise HTTPError(request.full_url, 401, "", {}, None)
        return _Response(b"[]")

    monkeypatch.setattr(api, "_fetch_api_key", discover_key)
    monkeypatch.setattr(api, "urlopen", fake_urlopen)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                api.fetch_json,
                ["Events?SeasonId=2627&Level=1"] * 2,
            )
        )

    assert results == [[], []]
    assert discovery_count == 1
    assert api._api_key == "fresh-key"


def test_api_key_environment_variable_is_sent(monkeypatch):
    monkeypatch.setattr(api, "_api_key", "environment-key")
    captured = {}

    def fake_urlopen(request, timeout):
        captured.update({key.lower(): value for key, value in request.header_items()})
        return _Response(b"[]")

    monkeypatch.setattr(api, "urlopen", fake_urlopen)
    assert api.fetch_json("Seasons") == []
    assert captured["apikey"] == "environment-key"
