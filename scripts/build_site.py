"""Build and validate the static GitHub Pages site."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from biathlon.visualization.ranking import build_standings_cache, cached_athletes
from biathlon.visualization.ranking_html import render_ranking_demo

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
DATA = SITE / "data"


def write_index() -> None:
    links = [
        (
            "Rankings",
            "rankings-demo.html",
            "Current-season standings, form and cached athlete search.",
        ),
        (
            "Campbell Wright",
            "campbell-wright.html",
            "Athlete profile and career results.",
        ),
        ("Lisa Vittozzi", "lisa-vittozzi.html", "Athlete profile and career results."),
    ]
    cards = "".join(
        f'<li><a href="{href}"><strong>{title}</strong><span>{description}</span></a></li>'
        for title, href, description in links
    )
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Biathlon data</title>
<style>
:root {{ color-scheme:light; --bg:#F4F7F8; --panel:#FFF; --text:#17252D; --muted:#63747C; --line:#D7E1E5; --accent:#087E8B }}
* {{ box-sizing:border-box }} body {{ margin:0; background:var(--bg); color:var(--text); font:16px/1.5 system-ui,sans-serif }} main {{ max-width:760px; margin:auto; padding:64px 20px }} h1 {{ font-size:clamp(32px,7vw,56px); line-height:1; letter-spacing:-.05em }} .muted {{ color:var(--muted) }} ul {{ list-style:none; padding:0; display:grid; gap:12px; margin-top:28px }} a {{ display:grid; gap:4px; padding:18px; color:inherit; text-decoration:none; background:var(--panel); border:1px solid var(--line); border-radius:12px }} a:hover {{ border-color:var(--accent) }} span {{ color:var(--muted); font-size:14px }}
</style></head><body><main><p class="muted">IBU biathlon results · cached snapshots</p><h1>Biathlon data</h1><p class="muted">Static pages generated from selected IBU results data. Updates are published automatically after scheduled refreshes.</p><ul>{cards}</ul></main></body></html>"""
    (SITE / "index.html").write_text(document, encoding="utf-8")


def validate(rankings: dict | None = None) -> None:
    json_files = list(DATA.rglob("*.json"))
    if not json_files:
        raise RuntimeError("No cached JSON files found")
    for path in json_files:
        json.loads(path.read_text(encoding="utf-8"))
    required = [SITE / "index.html", SITE / "rankings-demo.html"]
    missing = [str(path.relative_to(ROOT)) for path in required if not path.exists()]
    if missing:
        raise RuntimeError(f"Missing generated site files: {', '.join(missing)}")
    if rankings is not None:
        for gender in ("men", "women"):
            if not rankings.get(gender, {}).get("official"):
                raise RuntimeError(f"Current-season {gender} standings are empty")
    secret = os.getenv("BIATHLONRESULTS_API_KEY")
    if secret:
        for path in SITE.rglob("*"):
            if path.is_file() and secret in path.read_text(
                encoding="utf-8", errors="ignore"
            ):
                raise RuntimeError(f"API key leaked into {path.relative_to(ROOT)}")


def disable_dynamic_profile_search() -> None:
    """Remove the optional API endpoint from pages published without a backend."""
    for path in SITE.glob("*.html"):
        text = path.read_text(encoding="utf-8")
        updated = text.replace(',"profile_endpoint":"/api/athletes"', "")
        if updated != text:
            path.write_text(updated, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--skip-refresh",
        action="store_true",
        help="Only rebuild local site metadata from existing cache",
    )
    args = parser.parse_args()

    SITE.mkdir(parents=True, exist_ok=True)
    if args.skip_refresh:
        rankings = (
            json.loads((DATA / "rankings.json").read_text(encoding="utf-8"))
            if (DATA / "rankings.json").exists()
            else None
        )
    else:
        rankings = build_standings_cache(DATA)
    if rankings is not None:
        render_ranking_demo(
            rankings, cached_athletes(SITE), SITE / "rankings-demo.html"
        )
    write_index()
    disable_dynamic_profile_search()
    validate(rankings)


if __name__ == "__main__":
    main()
