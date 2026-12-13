"""Lightweight helper for calling the Biathlon results API."""

from __future__ import annotations

import json
import os
import re
import socket
import threading
from http.client import IncompleteRead
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

SITE_URL = "https://biathlonresults.com/"
API_BASE = "https://biathlonresults.com/modules/sportapi/api"
API_KEY_ENV = "BIATHLONRESULTS_API_KEY"
TIMEOUT = 30

# These are the headers sent by the site's own frontend.  The API now rejects
# data requests unless they also carry the public key from the frontend bundle.
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"
    ),
    "Referer": SITE_URL,
}
SCRIPT_SRC_RE = re.compile(r"<script[^>]*\ssrc=[\"']?([^\"'\s>]+\.js)", re.IGNORECASE)
API_KEY_RE = re.compile(r"ApiKey\s*=\s*[\"']([0-9a-fA-F-]{36})[\"']")
_api_key = os.environ.get(API_KEY_ENV)
_api_key_lock = threading.Lock()


class BiathlonError(Exception):
    """Raised when the remote API call fails."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


def _request(url: str, headers: dict[str, str] | None = None) -> bytes:
    """Fetch a URL and return its response body."""
    request = Request(url, headers=headers or REQUEST_HEADERS)
    try:
        with urlopen(request, timeout=TIMEOUT) as resp:
            if resp.status != 200:
                raise BiathlonError(
                    f"Request failed: {resp.status} {resp.reason}", status=resp.status
                )
            try:
                return resp.read()
            except IncompleteRead as exc:
                raise BiathlonError("Incomplete response body") from exc
    except HTTPError as exc:
        raise BiathlonError(
            f"Request failed: {exc.code} {exc.reason}", status=exc.code
        ) from exc
    except URLError as exc:
        raise BiathlonError(f"Network error: {exc.reason}") from exc
    except socket.timeout as exc:
        raise BiathlonError(
            "Request timed out - server may be slow or unreachable"
        ) from exc


def _fetch_api_key() -> str | None:
    """Read the public API key used by the site's frontend bundle."""
    try:
        page = _request(SITE_URL)
        script_urls = [
            urljoin(SITE_URL, src)
            for src in SCRIPT_SRC_RE.findall(page.decode("utf-8", errors="replace"))
        ]
        # The key normally lives in the app bundle, so check those first.
        script_urls.sort(key=lambda url: "app" not in url.rsplit("/", 1)[-1])
        for script_url in script_urls:
            try:
                script = _request(script_url)
            except BiathlonError:
                continue
            match = API_KEY_RE.search(script.decode("utf-8", errors="replace"))
            if match:
                return match.group(1)
    except BiathlonError:
        return None
    return None


def _fetch_api_payload(path: str) -> bytes:
    """Fetch an API payload, refreshing the key once after an unauthorized response."""
    global _api_key
    url = f"{API_BASE}/{path}"

    def request_with_key(key: str | None) -> bytes:
        headers = dict(REQUEST_HEADERS)
        if key:
            headers["apikey"] = key
        return _request(url, headers)

    request_key = _api_key
    try:
        return request_with_key(request_key)
    except BiathlonError as exc:
        if exc.status != 401:
            raise

    with _api_key_lock:
        # Another worker may have refreshed the key while this request was in
        # flight. Reuse it rather than replacing it with a second discovery.
        if _api_key == request_key:
            discovered_key = _fetch_api_key()
            if discovered_key is not None:
                _api_key = discovered_key
        retry_key = _api_key

    try:
        return request_with_key(retry_key)
    except BiathlonError as exc:
        if retry_key is None:
            raise BiathlonError(
                f"{exc}. Could not discover the API key from {SITE_URL}"
            ) from exc
        raise


def fetch_json(path: str) -> Any:
    """Retrieve JSON data from the API and decode it."""
    payload = _fetch_api_payload(path)

    try:
        return json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise BiathlonError("Could not parse API response as JSON") from exc


def get_seasons() -> list[dict[str, Any]]:
    """Return all seasons from the API."""
    return list(fetch_json("Seasons"))


def get_current_season_id() -> str:
    """Return the current season id (fallback to the newest one)."""
    seasons = get_seasons()
    if not seasons:
        raise BiathlonError("No seasons returned by API")

    current = next((season for season in seasons if season.get("IsCurrent")), None)
    if current:
        return str(current.get("SeasonId"))

    newest = max(seasons, key=lambda season: season.get("SortOrder", 0))
    return str(newest.get("SeasonId"))


def get_events(season_id: str, level: int) -> list[dict[str, Any]]:
    """Return events for a season/level combination."""
    return list(fetch_json(f"Events?SeasonId={season_id}&Level={level}"))


def get_races(event_id: str) -> list[dict[str, Any]]:
    """Return races (competitions) for a given event."""
    return list(fetch_json(f"Competitions?EventId={event_id}"))


def get_race_results(race_id: str) -> dict[str, Any]:
    """Return full results payload for a race."""
    return dict(fetch_json(f"Results?RaceId={race_id}"))


def get_cups(season_id: str) -> list[dict[str, Any]]:
    """Return all cup definitions for a season."""
    return list(fetch_json(f"Cups?SeasonId={season_id}"))


def get_cup_results(cup_id: str) -> dict[str, Any]:
    """Return standings for a cup (score list)."""
    return dict(fetch_json(f"CupResults?CupId={cup_id}"))


def get_analytic_results(race_id: str, type_id: str) -> dict[str, Any]:
    """Return analytic results for a race (e.g., course/range/shooting times)."""
    return dict(fetch_json(f"AnalyticResults?RaceId={race_id}&TypeId={type_id}"))


def get_athlete_bio(ibu_id: str) -> dict[str, Any]:
    """Return CIS bio information for an athlete by IBU id."""
    return dict(fetch_json(f"CISBios?IBUId={ibu_id}"))


def get_athletes(
    family_name: str, given_name: str = "", request_id: int = 0
) -> list[dict[str, Any]]:
    """Search athletes by family/given name."""
    query = urlencode(
        {
            "FamilyName": family_name,
            "GivenName": given_name,
            "RequestId": request_id,
        }
    )
    payload = fetch_json(f"Athletes?{query}")
    if isinstance(payload, dict):
        athletes = payload.get("Athletes") or payload.get("athletes") or []
        return list(athletes)
    return list(payload)


def get_all_results(ibu_id: str) -> dict[str, Any]:
    """Return results list for an athlete by IBU id."""
    return dict(fetch_json(f"AllResults?IBUId={ibu_id}"))
