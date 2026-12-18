"""Build and validate the static GitHub Pages site."""

from __future__ import annotations

import argparse
import json
import os
import re
from html import escape
from pathlib import Path

from biathlon.visualization import compare_athletes
from biathlon.visualization.data import AthleteProfile, AthleteResult
from biathlon.visualization.html import render_html
from biathlon.visualization.ranking import build_standings_cache, cached_athletes
from biathlon.visualization.ranking_html import render_ranking_demo

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
DATA = SITE / "data"


def published_profiles() -> list[dict]:
    """Discover only profile HTML pages that are actually published under site/profiles."""
    profiles = []
    profile_root = SITE / "profiles"
    if not profile_root.exists():
        return profiles
    for path in sorted(profile_root.glob("*.html")):
        text = path.read_text(encoding="utf-8")
        match = re.search(r"const DATA=(\{.*?\});\s*\nconst p=", text, re.DOTALL)
        if not match:
            continue
        try:
            payload = json.loads(match.group(1))
            profile = payload["profile"]
            athlete_id = str(profile["athlete_id"])
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
        profiles.append(
            {
                "athlete_id": athlete_id,
                "name": str(profile.get("name") or athlete_id),
                "nationality": str(profile.get("nationality") or ""),
                "gender": {"M": "men", "W": "women"}.get(
                    str(profile.get("bio", {}).get("GenderId") or "").upper()
                ),
                "photo": str(profile.get("bio", {}).get("PhotoURI") or ""),
                "url": f"profiles/{path.name}",
                "medals": profile.get("achievements", {}).get("medals", {}),
            }
        )
    return profiles


def latest_standing_top(gender: str, limit: int = 5) -> list[dict]:
    snapshots = []
    standings_root = DATA / "standings"
    if standings_root.exists():
        for path in standings_root.glob("*"):
            candidate = path / f"{gender}.json"
            if candidate.is_file():
                try:
                    payload = json.loads(candidate.read_text(encoding="utf-8"))
                    snapshots.append((str(payload.get("season_id") or candidate.parent.name), payload))
                except (json.JSONDecodeError, OSError):
                    continue
    if not snapshots:
        return []
    _, payload = max(snapshots, key=lambda item: item[0])
    return list(payload.get("rows") or [])[:limit]


def display_athlete_name(name: str) -> str:
    parts = str(name).split()
    if len(parts) > 1:
        return f"{parts[1]} {parts[0].title()}"
    return str(name).title()


def refresh_static_profiles() -> None:
    """Re-render published profiles from their embedded normalized data."""
    for path in sorted((SITE / "profiles").glob("*.html")):
        text = path.read_text(encoding="utf-8")
        match = re.search(r"const DATA=(\{.*?\});\s*\nconst p=", text, re.DOTALL)
        if not match:
            raise RuntimeError(f"Could not read profile data from {path.relative_to(ROOT)}")
        try:
            payload = json.loads(match.group(1))
            profile_data = payload["profile"]
            profile = _profile_from_data(profile_data)
            comparison_profiles = payload.get("comparison_profiles") or []
            comparison = (
                compare_athletes(
                    _profile_from_data(comparison_profiles[0]),
                    _profile_from_data(comparison_profiles[1]),
                )
                if payload.get("comparison") and len(comparison_profiles) == 2
                else None
            )
        except (json.JSONDecodeError, KeyError, TypeError, IndexError) as error:
            raise RuntimeError(
                f"Invalid profile data in {path.relative_to(ROOT)}"
            ) from error
        if payload.get("comparison") and comparison is None:
            raise RuntimeError(
                f"Missing comparison profiles in {path.relative_to(ROOT)}"
            )
        render_html(profile, path, comparison)


def _profile_from_data(data: dict) -> AthleteProfile:
    results = [
        AthleteResult(
            **{
                key: row[key]
                for key in AthleteResult.__dataclass_fields__
                if key in row
            }
        )
        for row in data.get("results", [])
    ]
    return AthleteProfile(
        str(data["athlete_id"]),
        str(data["name"]),
        str(data.get("nationality") or ""),
        data.get("bio") or {},
        results,
    )


def write_index() -> None:
    profiles = published_profiles()
    profile_by_id = {item["athlete_id"]: item for item in profiles}
    index_json = json.dumps(profiles, ensure_ascii=True).replace("</", "<\\/")
    schedule_events = []
    schedule_path = DATA / "schedule.json"
    if schedule_path.exists():
        try:
            schedule_payload = json.loads(schedule_path.read_text(encoding="utf-8"))
            schedule_events = schedule_payload.get("events") or []
        except (json.JSONDecodeError, OSError, AttributeError):
            schedule_events = []

    featured_ids = ("BTNZL12505200201", "BTITA20402199501")
    featured_cards = []
    for athlete_id in featured_ids:
        profile = profile_by_id.get(athlete_id)
        if not profile:
            continue
        name = profile["name"]
        initials = "".join(part[0] for part in name.split()[:2]).upper()
        photo = escape(profile["photo"], quote=True)
        photo_html = (
            f'<img src="{photo}" alt="" onerror="this.hidden=true">'
            if photo
            else ""
        )
        medal_counts = {"gold": 0, "silver": 0, "bronze": 0}
        for medal_group in profile["medals"].values():
            if not isinstance(medal_group, dict):
                continue
            for medal in medal_counts:
                medal_counts[medal] += int(medal_group.get(medal) or 0)
        medal_summary = (
            f'🥇{medal_counts["gold"]} 🥈{medal_counts["silver"]} 🥉{medal_counts["bronze"]}'
        )
        featured_cards.append(
            f'<article class="featured-card"><a href="{escape(profile["url"], quote=True)}">'
            f'<span class="photo-wrap"><span class="fallback">{initials}</span>'
            f"{photo_html}"
            f'</span><strong>{escape(name)}</strong><span>{escape(profile["nationality"])} · {medal_summary}</span></a></article>'
        )

    preview_sections = []
    for gender, label in (("men", "Men"), ("women", "Women")):
        rows = latest_standing_top(gender)
        items = []
        for row in rows:
            athlete_id = str(row.get("athlete_id") or "")
            name = display_athlete_name(str(row.get("name") or athlete_id))
            profile = profile_by_id.get(athlete_id)
            name_html = (
                f'<a href="{escape(profile["url"], quote=True)}">{escape(name)}</a>'
                if profile
                else escape(name)
            )
            items.append(
                f'<li><span class="rank">{escape(str(row.get("rank") or "—"))}</span>'
                f'<span class="athlete">{name_html}<small>{escape(str(row.get("nationality") or ""))}</small></span>'
                f'<strong>{escape(str(row.get("points") or "—"))}</strong></li>'
            )
        preview_sections.append(
                f'<section class="panel"><h2>{label} · Overall points</h2><ol class="preview">{"".join(items) if items else "<li><span>No standings snapshot</span></li>"}</ol></section>'
        )

    schedule_rows = []
    for event in sorted(schedule_events, key=lambda item: str(item.get("StartDate") or item.get("FirstCompetitionDate") or "")):
        start = str(event.get("StartDate") or event.get("FirstCompetitionDate") or "")
        date = escape(start[:10] if len(start) >= 10 else "TBD")
        label = escape(str(event.get("Description") or event.get("ShortDescription") or event.get("Organizer") or "Event"))
        venue = escape(str(event.get("Organizer") or event.get("Nat") or event.get("Nation") or ""))
        schedule_rows.append(f"<tr><td>{date}</td><td>{label}</td><td>{venue}</td></tr>")
    schedule_html = (
        '<section class="panel schedule"><h2>Current-season schedule</h2>'
        '<div class="table-wrap"><table><thead><tr><th>Date</th><th>Event</th><th>Venue</th></tr></thead><tbody>'
        + "".join(schedule_rows)
        + '</tbody></table></div></section>'
        if schedule_rows
        else '<section class="panel schedule"><h2>Current-season schedule</h2><p class="muted">Schedule unavailable</p></section>'
    )
    athlete_links = "".join(
        f'<li><a href="{escape(item["url"], quote=True)}">{escape(item["name"])}</a></li>'
        for item in profiles
    )
    document = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BiaStats | The numbers behind biathlon</title>
<style>
:root {{ color-scheme:light; --bg:#F4F7F8; --panel:#FFF; --text:#17252D; --muted:#63747C; --line:#D7E1E5; --accent:#087E8B }}
* {{ box-sizing:border-box }} body {{ margin:0; background:var(--bg); color:var(--text); font:16px/1.5 system-ui,sans-serif }} main {{ max-width:1000px; margin:auto; padding:48px 20px }} h1,h2,p{{margin:0}} .site-footer{{margin-top:32px;padding-top:16px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}} .site-footer a{{color:var(--text)}} h1 {{ font-size:clamp(32px,7vw,56px); line-height:1; letter-spacing:-.05em }} .tagline{{margin-top:8px;color:var(--muted);font-size:18px}} h2{{font-size:18px;margin-bottom:12px}} .muted {{ color:var(--muted) }} .panel{{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px}} a{{color:inherit}} .topnav{{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:0 0 20px}} .topnav a{{display:inline-block;padding:8px 12px;border:1px solid var(--line);border-radius:8px;text-decoration:none;background:var(--panel)}} .topnav .ibu-link{{margin-left:auto;display:inline-flex;align-items:center;gap:6px}} .topnav .ibu-logo{{width:24px;height:24px;object-fit:contain}} .featured{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:20px 0}} .featured-card>a{{display:grid;grid-template-columns:72px 1fr;grid-template-rows:auto auto;column-gap:12px;padding:12px;text-decoration:none;background:var(--panel);border:1px solid var(--line);border-radius:12px}} .featured-card strong{{align-self:end}} .featured-card>a>span:last-child{{color:var(--muted);font-size:13px}} .photo-wrap{{grid-row:1/3;position:relative;width:72px;height:72px}} .photo-wrap img,.fallback{{width:72px;height:72px;border-radius:50%}} .photo-wrap img{{position:absolute;left:0;top:0;object-fit:cover;border:2px solid var(--accent);background:var(--line)}} .fallback{{display:grid;place-items:center;background:var(--accent);color:white;font-weight:700}} .previews{{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}} .preview{{list-style:none;padding:0;margin:0}} .preview li{{display:grid;grid-template-columns:32px 1fr auto;gap:8px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line)}} .rank{{color:var(--muted);text-align:right}} .athlete{{display:grid}} .athlete small{{color:var(--muted)}} .schedule{{margin:24px 0}} .schedule table{{border-collapse:collapse;width:100%}} .schedule th,.schedule td{{text-align:left;padding:8px;border-bottom:1px solid var(--line)}} .schedule th{{color:var(--muted);font-weight:500}} .table-wrap{{overflow-x:auto}} .search{{margin:24px 0}} .search input{{width:min(420px,100%);padding:9px;border:1px solid var(--line);border-radius:8px}} #athlete-index{{list-style:none;padding:8px 0;margin:0}} #athlete-index li{{padding:4px 0}} @media(max-width:650px){{.featured,.previews{{grid-template-columns:1fr}}}}
</style></head><body><main><header class="topnav" aria-label="Site links"><nav><a href="rankings-demo.html">Rankings</a></nav><a class="ibu-link" href="https://www.biathlonworld.com/" target="_blank" rel="noopener noreferrer"><img class="ibu-logo" src="data/IBU_official_logo.svg" alt="" aria-hidden="true"><span>Official IBU Site</span></a></header><h1>BiaStats</h1><p class="tagline">The numbers behind biathlon.</p>
<section><h2>Featured athletes</h2><div class="featured">{''.join(featured_cards)}</div></section>
<section class="previews">{''.join(preview_sections)}</section>
{schedule_html}
<section class="search panel"><h2>Published athlete profiles</h2><label for="athlete-search" class="muted">Search name or IBU ID</label><input id="athlete-search" type="search" autocomplete="off"><ul id="athlete-index">{athlete_links}</ul><p id="no-profiles" class="muted" hidden>No published athlete profiles found</p></section>
<script>const ATHLETES={index_json};const input=document.querySelector('#athlete-search'),list=document.querySelector('#athlete-index'),empty=document.querySelector('#no-profiles');input.addEventListener('input',()=>{{const q=input.value.toLowerCase().trim();let visible=0;[...list.querySelectorAll('li')].forEach((item,index)=>{{const athlete=ATHLETES[index];const match=!q||`${{athlete.name}} ${{athlete.athlete_id}} ${{athlete.nationality}}`.toLowerCase().includes(q);item.hidden=!match;if(match)visible++}});empty.hidden=visible!==0}});</script>
</main><footer class="site-footer">Unofficial, non-commercial fan site; not affiliated with or endorsed by the IBU. <a href="https://github.com/mcourtis/biathlon" target="_blank" rel="noopener noreferrer">View source on GitHub</a>.</footer></body></html>"""
    (SITE / "index.html").write_text(document, encoding="utf-8")


def validate(rankings: dict | None = None) -> None:
    json_files = list(DATA.rglob("*.json"))
    if not json_files:
        raise RuntimeError("No cached JSON files found")
    for path in json_files:
        json.loads(path.read_text(encoding="utf-8"))
    required = [SITE / "index.html", SITE / "rankings-demo.html"]
    profile_pages = list((SITE / "profiles").glob("*.html")) if (SITE / "profiles").exists() else []
    if not profile_pages:
        raise RuntimeError("No published athlete profile HTML files found")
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
    for path in SITE.rglob("*.html"):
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
    refresh_static_profiles()
    if rankings is not None:
        render_ranking_demo(
            rankings, cached_athletes(SITE), SITE / "rankings-demo.html"
        )
    write_index()
    disable_dynamic_profile_search()
    validate(rankings)


if __name__ == "__main__":
    main()
