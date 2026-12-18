"""Small HTTP adapter for the dynamic profile frontend.

This intentionally uses only the standard library so it can run beside the
existing package during local development or on a small Python host. GitHub
Pages remains the static frontend; this service owns API credentials and
expensive profile enrichment.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from .html import render_html
from .repository import profile_from_api, search_athletes


class ProfileService:
    """Cache search and profile responses for a lightweight API process."""

    def __init__(self, *, ttl_seconds: int = 900, public_base_url: str = "") -> None:
        self.ttl_seconds = ttl_seconds
        self.public_base_url = public_base_url.rstrip("/")
        self._profiles: dict[str, tuple[float, dict]] = {}
        self._lock = threading.Lock()

    def profile(self, athlete_id: str) -> dict:
        now = time.monotonic()
        with self._lock:
            cached = self._profiles.get(athlete_id)
            if cached and cached[0] > now:
                return cached[1]
        value = profile_from_api(athlete_id).as_dict()
        with self._lock:
            self._profiles[athlete_id] = (now + self.ttl_seconds, value)
        return value

    def search(self, query: str) -> list[dict]:
        results = []
        for item in search_athletes(query):
            athlete_id = item.get("athlete_id")
            if not athlete_id:
                continue
            item = dict(item)
            item["url"] = (
                f"{self.public_base_url}/profile/{quote(str(athlete_id), safe='')}"
            )
            results.append(item)
        return results


def make_handler(
    service: ProfileService, *, allowed_origin: str = "*"
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "BiathlonProfile/1.0"

        def _headers(self, content_type: str) -> None:
            self.send_header("Content-Type", content_type)
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Cache-Control", "no-store")

        def _json(self, status: int, payload: object) -> None:
            body = json.dumps(
                payload, ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
            self.send_response(status)
            self._headers("application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _html(self, status: int, body: str) -> None:
            encoded = body.encode("utf-8")
            self.send_response(status)
            self._headers("text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self._headers("text/plain")
            self.end_headers()

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            try:
                if path == "/healthz":
                    self._json(200, {"ok": True})
                elif path == "/api/athletes":
                    query = parse_qs(parsed.query).get("q", [""])[0]
                    self._json(200, {"results": service.search(query) if query else []})
                elif path.startswith("/api/profiles/"):
                    athlete_id = unquote(path.removeprefix("/api/profiles/"))
                    self._json(200, {"profile": service.profile(athlete_id)})
                elif path.startswith("/profile/"):
                    athlete_id = unquote(path.removeprefix("/profile/"))
                    profile = service.profile(athlete_id)
                    with tempfile.TemporaryDirectory() as directory:
                        output = Path(directory) / "profile.html"
                        endpoint = (
                            f"{service.public_base_url}/api/athletes"
                            if service.public_base_url
                            else "/api/athletes"
                        )
                        # Rehydrate only the normalized profile for rendering.
                        from .data import AthleteProfile, AthleteResult

                        model = AthleteProfile(
                            profile["athlete_id"],
                            profile["name"],
                            profile.get("nationality", ""),
                            profile.get("bio", {}),
                            [
                                AthleteResult(
                                    **{
                                        key: row[key]
                                        for key in AthleteResult.__dataclass_fields__
                                        if key in row
                                    }
                                )
                                for row in profile.get("results", [])
                            ],
                        )
                        render_html(model, output, profile_endpoint=endpoint)
                        self._html(200, output.read_text(encoding="utf-8"))
                else:
                    self._json(404, {"error": "not found"})
            except Exception as error:  # noqa: BLE001 - keep API failures as useful JSON responses
                self._json(502, {"error": str(error)})

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def serve(host: str = "127.0.0.1", port: int = 8000) -> None:
    """Run the profile API until interrupted."""
    service = ProfileService(
        ttl_seconds=int(os.getenv("BIATHLON_PROFILE_CACHE_SECONDS", "900")),
        public_base_url=os.getenv("BIATHLON_PUBLIC_BASE_URL", f"http://{host}:{port}"),
    )
    allowed_origin = os.getenv("BIATHLON_ALLOWED_ORIGIN", "*")
    server = ThreadingHTTPServer(
        (host, port), make_handler(service, allowed_origin=allowed_origin)
    )
    print(f"Biathlon profile API listening on http://{host}:{port}")
    server.serve_forever()


def main() -> None:
    """Run the profile server using its environment-configured address."""
    serve(
        host=os.getenv("BIATHLON_HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", os.getenv("BIATHLON_PORT", "8000"))),
    )


if __name__ == "__main__":
    main()
