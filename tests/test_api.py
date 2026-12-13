"""Tests for API authentication and response handling."""

from __future__ import annotations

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


def test_fetch_json_refreshes_api_key_after_401(monkeypatch):
    calls: list[tuple[str, dict[str, str]]] = []
    monkeypatch.setattr(api, "_api_key", None)

    def fake_urlopen(request, timeout):
        headers = {key.lower(): value for key, value in request.header_items()}
        calls.append((request.full_url, headers))
        if request.full_url.endswith("/Events?SeasonId=2627&Level=1"):
            if "apikey" not in headers:
                raise HTTPError(request.full_url, 401, "Unauthorized", {}, None)
            return _Response(b"[]")
        if request.full_url == api.SITE_URL:
            return _Response(b'<script src="/js/app.js"></script>')
        if request.full_url.endswith("/js/app.js"):
            return _Response(b'window.ApiKey = "12345678-1234-1234-1234-123456789012";')
        raise AssertionError(request.full_url)

    monkeypatch.setattr(api, "urlopen", fake_urlopen)

    assert api.fetch_json("Events?SeasonId=2627&Level=1") == []
    assert calls[-1][1]["apikey"] == "12345678-1234-1234-1234-123456789012"


def test_api_key_environment_variable_is_sent(monkeypatch):
    monkeypatch.setattr(api, "_api_key", "environment-key")
    captured = {}

    def fake_urlopen(request, timeout):
        captured.update({key.lower(): value for key, value in request.header_items()})
        return _Response(b"[]")

    monkeypatch.setattr(api, "urlopen", fake_urlopen)
    assert api.fetch_json("Seasons") == []
    assert captured["apikey"] == "environment-key"
