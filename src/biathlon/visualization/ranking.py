"""Current-season leaderboard snapshots for the static ranking demo."""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..api import (
    BiathlonError,
    get_athlete_bio,
    get_cup_results,
    get_current_season_id,
    get_events,
)
from ..commands.form import _compute_athletes, _fetch_form_data
from ..commands.standings import (
    _age_on_date,
    _extract_age_text,
    _extract_birth_date,
    _find_first_race_date,
    find_cup_id,
)
from .data import _season_label
from .repository import profile_from_api


def _value(row: dict[str, Any], *keys: str) -> Any:
    return next((row.get(key) for key in keys if row.get(key) not in (None, "")), None)


def _prefetch_ages(
    athlete_ids: list[str], season_id: str, gender: str
) -> dict[str, str]:
    """Resolve ranking ages from standings values or athlete bios."""
    unique_ids = list(
        dict.fromkeys(athlete_id for athlete_id in athlete_ids if athlete_id)
    )
    if not unique_ids:
        return {}

    bios: dict[str, dict[str, Any]] = {}
    max_workers = min(16, max(1, len(unique_ids)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(get_athlete_bio, athlete_id): athlete_id
            for athlete_id in unique_ids
        }
        for future in as_completed(futures):
            athlete_id = futures[future]
            try:
                payload = future.result()
            except BiathlonError:
                payload = {}
            bios[athlete_id] = payload if isinstance(payload, dict) else {}

    reference_date = _find_first_race_date(season_id, gender, 1)
    ages: dict[str, str] = {}
    for athlete_id in unique_ids:
        bio = bios.get(athlete_id, {})
        if reference_date is not None:
            birth_date = _extract_birth_date(bio)
            if birth_date is not None:
                ages[athlete_id] = str(_age_on_date(birth_date, reference_date))
                continue
        age_text = _extract_age_text(bio)
        if age_text:
            ages[athlete_id] = age_text
    return ages


def _fill_missing_ages(rows: list[dict[str, Any]], season_id: str, gender: str) -> bool:
    missing_ids = [
        str(row.get("athlete_id"))
        for row in rows
        if row.get("age") in (None, "") and row.get("athlete_id")
    ]
    if not missing_ids:
        return False
    resolved_ages = _prefetch_ages(missing_ids, season_id, gender)
    changed = False
    for row in rows:
        if row.get("age") in (None, ""):
            age = resolved_ages.get(str(row.get("athlete_id")))
            if age is not None:
                row["age"] = age
                changed = True
    return changed


def _official(
    gender: str, season_id: str, limit: int | None = None
) -> tuple[list[dict[str, Any]], bool]:
    rows: dict[str, dict[str, Any]] = {}
    complete = True
    for score_type in ("total", "sprint", "pursuit", "individual", "massstart"):
        try:
            cup_id = find_cup_id(season_id, gender, level=1, cup_type=score_type)
            payload = get_cup_results(cup_id)
        except BiathlonError:  # API availability should not prevent the demo rendering.
            complete = False
            continue
        result_rows = payload.get("Rows") or payload.get("Results") or []
        for row in result_rows:
            athlete_id = str(_value(row, "IBUId", "IBU_ID", "Id") or "")
            if not athlete_id:
                continue
            entry = rows.setdefault(
                athlete_id,
                {
                    "athlete_id": athlete_id,
                    "name": _value(row, "Name", "FullName") or athlete_id,
                    "nationality": _value(row, "Nat", "NAT", "Nation") or "",
                    "age": _value(row, "Age"),
                    "disciplines": {},
                },
            )
            rank = _value(row, "Rank", "Position", "Place")
            points = _value(row, "Score", "Points", "TotalScore", "Total")
            try:
                rank = int(rank) if rank is not None else None
            except (TypeError, ValueError):
                rank = None
            try:
                points = float(points) if points is not None else None
                points = (
                    int(points)
                    if points is not None and points.is_integer()
                    else points
                )
            except (TypeError, ValueError):
                points = None
            discipline = (
                "TS"
                if score_type == "total"
                else score_type.upper().replace("MASSSTART", "MS")
            )
            entry["disciplines"][discipline] = {"rank": rank, "points": points}
    overall = sorted(
        rows.values(),
        key=lambda item: (
            item["disciplines"].get("TS", {}).get("rank") or 9999,
            item["name"],
        ),
    )
    visible = overall if limit is None else overall[:limit]
    _fill_missing_ages(visible, season_id, gender)
    for entry in visible:
        entry["rank"] = entry["disciplines"].get("TS", {}).get("rank")
        entry["points"] = entry["disciplines"].get("TS", {}).get("points")
        entry["disciplines"] = {
            key: value for key, value in entry["disciplines"].items() if key != "TS"
        }
    return visible, complete


def _form(gender: str, limit: int) -> dict[str, list[dict[str, Any]]]:
    args = argparse.Namespace(
        races=5,
        event=0,
        season=False,
        include_relay="",
        remove=[],
        top=0,
        min_pct=50,
        limit=limit,
        nat="",
        men=gender == "men",
    )
    data = _fetch_form_data(args, "SM" if gender == "men" else "SW")
    if data is None:
        return {"result": [], "course": [], "shooting": [], "combined": []}
    result = _compute_athletes(data, args, shoot_mode=False, result_mode=True) or []
    course = _compute_athletes(data, args, shoot_mode=False) or []
    shooting = _compute_athletes(data, args, shoot_mode=True) or []

    def compact(items: list[dict[str, Any]], metric: str) -> list[dict[str, Any]]:
        ranked = [
            item for item in items if isinstance(item.get("current_form"), (int, float))
        ]
        ordered = sorted(
            ranked,
            key=lambda item: (
                item["current_form"] if metric != "shooting" else -item["current_form"],
                item["name"],
            ),
        )[:limit]
        return [
            {
                key: item.get(key)
                for key in (
                    "ibu_id",
                    "name",
                    "nat",
                    "wc_rank",
                    "current_form",
                    "season_form",
                    "has_current_form",
                )
            }
            for item in ordered
        ]

    combined: dict[str, dict[str, Any]] = {}
    for item in result + course + shooting:
        combined.setdefault(
            item["ibu_id"],
            {
                "ibu_id": item["ibu_id"],
                "name": item["name"],
                "nat": item["nat"],
                "wc_rank": item.get("wc_rank"),
            },
        )
    for items, key in ((result, "result"), (course, "course"), (shooting, "shooting")):
        for item in items:
            combined[item["ibu_id"]][key] = item.get("current_form")
            combined[item["ibu_id"]][f"{key}_season"] = item.get("season_form")
    combined_rows = sorted(
        combined.values(),
        key=lambda item: (
            item.get("result") if item.get("result") is not None else 9999,
            item["name"],
        ),
    )[:limit]
    return {
        "result": compact(result, "result"),
        "course": compact(course, "course"),
        "shooting": compact(shooting, "shooting"),
        "combined": combined_rows,
    }


def build_current_rankings(limit: int = 25) -> dict[str, Any]:
    """Build current men's and women's official/form top-N snapshots."""
    season_id = get_current_season_id()
    men_official, _ = _official("men", season_id, limit)
    women_official, _ = _official("women", season_id, limit)
    return {
        "season_id": season_id,
        "season_label": _season_label(season_id),
        "men": {"official": men_official, "form": _form("men", limit)},
        "women": {"official": women_official, "form": _form("women", limit)},
    }


def season_ids(current: str, count: int = 6) -> list[str]:
    """Return the current season and preceding season IDs."""
    start = int(current[:2])
    return [
        f"{(start - offset) % 100:02d}{(start - offset + 1) % 100:02d}"
        for offset in range(count)
    ]


def build_standings_cache(output: str | Path = "site/data") -> dict[str, Any]:
    """Cache six seasons of official standings and current top-five profiles."""
    root = Path(output)
    standings_root = root / "standings"
    profiles_root = root / "profiles"
    current = get_current_season_id()
    ids = season_ids(current)
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    snapshots: dict[str, Any] = {}
    for season_id in ids:
        snapshot = {
            "season_id": season_id,
            "season_label": _season_label(season_id),
            "men": {},
            "women": {},
        }
        for gender in ("men", "women"):
            rows, complete = _official(gender, season_id)
            target = standings_root / season_id / f"{gender}.json"
            if complete:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(
                    json.dumps(
                        {
                            "season_id": season_id,
                            "season_label": _season_label(season_id),
                            "gender": gender,
                            "updated_at": generated_at,
                            "rows": rows,
                        },
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ),
                    encoding="utf-8",
                )
            else:
                print(
                    f"warning: incomplete {gender} standings refresh for {season_id}; retaining cached snapshot",
                    file=sys.stderr,
                )
                cached_snapshot = (
                    json.loads(target.read_text(encoding="utf-8"))
                    if target.exists()
                    else None
                )
                rows = cached_snapshot["rows"] if cached_snapshot is not None else []
                ages_updated = _fill_missing_ages(rows, season_id, gender)
                if cached_snapshot is not None and ages_updated:
                    cached_snapshot["rows"] = rows
                    target.write_text(
                        json.dumps(
                            cached_snapshot,
                            ensure_ascii=False,
                            separators=(",", ":"),
                        ),
                        encoding="utf-8",
                    )
            snapshot[gender] = {"official": rows, "form": {}}
        snapshots[season_id] = snapshot

    current_snapshot = snapshots[current]
    current_snapshot["men"]["form"] = _form("men", 25)
    current_snapshot["women"]["form"] = _form("women", 25)
    profile_index = []
    for gender in ("men", "women"):
        for standing in current_snapshot[gender]["official"][:5]:
            athlete_id = standing["athlete_id"]
            target = profiles_root / f"{athlete_id}.json"
            try:
                profile = profile_from_api(athlete_id).as_dict()
            except BiathlonError as error:
                if not target.exists():
                    print(
                        f"warning: profile refresh failed for {athlete_id}: {error}",
                        file=sys.stderr,
                    )
                    continue
                try:
                    profile = json.loads(target.read_text(encoding="utf-8"))["profile"]
                    print(
                        f"warning: retaining cached profile for {athlete_id}",
                        file=sys.stderr,
                    )
                except (OSError, json.JSONDecodeError, KeyError):
                    print(
                        f"warning: cached profile is invalid for {athlete_id}",
                        file=sys.stderr,
                    )
                    continue
            profile_payload = {
                "athlete_id": athlete_id,
                "standing_rank": standing.get("rank"),
                "standing_points": standing.get("points"),
                "profile_generated_at": generated_at,
                "profile_schema_version": 1,
                "profile": profile,
            }
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                json.dumps(profile_payload, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            profile_index.append(
                {
                    "athlete_id": athlete_id,
                    "name": profile["name"],
                    "nationality": profile.get("nationality", ""),
                    "gender": gender,
                    "standing_rank": standing.get("rank"),
                    "url": f"profiles/{athlete_id}.json",
                }
            )
    manifest = {
        "generated_at": generated_at,
        "current_season": current,
        "seasons": [
            {
                "id": season_id,
                "label": _season_label(season_id),
                "current": season_id == current,
            }
            for season_id in ids
        ],
        "genders": ["men", "women"],
        "profile_count": len(profile_index),
        "standings_scope": "world_cup",
        "form_window": 5,
    }
    root.mkdir(parents=True, exist_ok=True)
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (root / "athlete-index.json").write_text(
        json.dumps(profile_index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    try:
        schedule_events = get_events(current, 1)
    except BiathlonError:
        schedule_events = []
        print(
            f"warning: schedule refresh failed for {current}; retaining cached schedule",
            file=sys.stderr,
        )
        schedule_target = root / "schedule.json"
        if schedule_target.exists():
            try:
                schedule_events = json.loads(
                    schedule_target.read_text(encoding="utf-8")
                ).get("events", [])
            except (OSError, json.JSONDecodeError, AttributeError):
                schedule_events = []
    (root / "schedule.json").write_text(
        json.dumps(
            {
                "season_id": current,
                "season_label": _season_label(current),
                "events": schedule_events,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    return {
        "season_id": current,
        "season_label": _season_label(current),
        "seasons": snapshots,
        "men": current_snapshot["men"],
        "women": current_snapshot["women"],
    }


def cached_athletes(directory: str | Path) -> list[dict[str, Any]]:
    """Extract a small searchable athlete index from generated cache artifacts."""
    output = []
    seen: set[str] = set()
    root = Path(directory)

    profile_pages: dict[str, dict[str, Any]] = {}
    for path in sorted(root.rglob("*.html")):
        if "profiles" not in path.relative_to(root).parts:
            continue
        match = re.search(
            r"const DATA=(\{.*?\});\s*\nconst p=",
            path.read_text(encoding="utf-8"),
            re.DOTALL,
        )
        if not match:
            continue
        try:
            profile = json.loads(match.group(1))["profile"]
            athlete_id = str(profile["athlete_id"])
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
        gender_id = str(profile.get("bio", {}).get("GenderId") or "").upper()
        profile_pages[athlete_id] = {
            "athlete_id": athlete_id,
            "name": profile["name"],
            "nationality": profile.get("nationality", ""),
            "gender": {"M": "men", "W": "women"}.get(gender_id),
            "url": path.relative_to(root).as_posix(),
        }

    index_path = Path(directory) / "data" / "athlete-index.json"
    if index_path.exists():
        try:
            for item in json.loads(index_path.read_text(encoding="utf-8")):
                athlete_id = str(item.get("athlete_id") or "")
                published = profile_pages.get(athlete_id)
                if published:
                    output.append(published)
                    seen.add(athlete_id)
                elif athlete_id and athlete_id not in seen:
                    # Cache JSON entries are metadata only; they must not create
                    # links to profile pages that are not published statically.
                    seen.add(athlete_id)
        except (OSError, json.JSONDecodeError):
            pass
    for athlete_id, item in profile_pages.items():
        if athlete_id not in seen:
            output.append(item)
            seen.add(athlete_id)
    return output


if __name__ == "__main__":
    from .ranking_html import render_ranking_demo

    rankings = build_standings_cache()
    render_ranking_demo(rankings, cached_athletes("site"), "site/rankings-demo.html")
