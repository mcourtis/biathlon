"""API adapters for visualization models.

Keeping this small adapter separate means the metric and HTML layers can be
used with fixtures, cached JSON, or a future GitHub Pages generation job.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..api import (
    BiathlonError,
    get_all_results,
    get_analytic_results,
    get_athlete_bio,
    get_athletes,
    get_race_results,
    get_seasons,
)
from .data import AthleteProfile, build_athlete_profile


def search_athletes(query: str) -> list[dict[str, Any]]:
    """Return a stable, JSON-friendly search result shape for a web endpoint."""
    terms = [part for part in query.strip().split() if part]
    if not terms:
        return []
    family_name = terms[-1]
    given_name = " ".join(terms[:-1])
    matches = get_athletes(family_name, given_name)
    if not matches and len(terms) > 1:
        matches = get_athletes(" ".join(terms), "")
    return [
        {
            "athlete_id": row.get("IBUId") or row.get("IBU_ID") or row.get("Id"),
            "name": row.get("FullName")
            or row.get("Name")
            or " ".join(
                part for part in (row.get("GivenName"), row.get("FamilyName")) if part
            ),
            "nationality": row.get("Nat") or row.get("NAT") or row.get("Nation") or "",
        }
        for row in matches
    ]


def profile_from_api(
    athlete_id: str, *, season: str | None = None, level: str = ""
) -> AthleteProfile:
    """Load an athlete profile from the API's AllResults and CISBios endpoints."""
    payload = get_all_results(athlete_id)
    rows: list[dict[str, Any]] = list(payload.get("Results") or [])
    if season and season.lower() != "all":
        rows = [
            r for r in rows if str(r.get("Season") or r.get("SeasonId") or "") == season
        ]
    if level:
        rows = [
            r
            for r in rows
            if not r.get("Level") or str(r.get("Level")).upper() == level.upper()
        ]
    _enrich_race_rows(athlete_id, rows)
    try:
        bio = get_athlete_bio(athlete_id)
    except BiathlonError:  # API failures should not prevent a results report.
        bio = {}
    try:
        seasons = get_seasons()

        def season_label(item: dict[str, Any]) -> str:
            value = str(item.get("SeasonId") or item.get("Description") or "")
            return (
                f"{value[:2]}/{value[2:]}"
                if len(value) == 4 and value.isdigit()
                else value
            )

        bio["_UnderwaySeasons"] = [
            season_label(season) for season in seasons if season.get("IsCurrentResults")
        ]
    except BiathlonError:
        bio["_UnderwaySeasons"] = []
    return build_athlete_profile(athlete_id, rows, bio)


def _enrich_race_rows(athlete_id: str, rows: list[dict[str, Any]]) -> None:
    """Add field size and race metadata needed for relative profile metrics."""
    race_ids = {str(row.get("RaceId")) for row in rows if row.get("RaceId")}

    def fetch(race_id: str) -> tuple[str, dict[str, Any], dict[str, Any]]:
        try:
            payload = get_race_results(race_id)
        except BiathlonError:
            return race_id, {}, {}
        try:
            course = get_analytic_results(race_id, "CRST")
        except BiathlonError:
            course = {}
        return race_id, payload, course

    with ThreadPoolExecutor(max_workers=8) as executor:
        cache: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
            race_id: (payload, course)
            for race_id, payload, course in executor.map(fetch, race_ids)
        }

    for row in rows:
        race_id = str(row.get("RaceId") or "")
        if not race_id:
            continue
        payload, course = cache[race_id][0], cache[race_id][1]
        competitors = [r for r in payload.get("Results", []) if not r.get("IsTeam")]
        if competitors:
            row["FieldSize"] = len(competitors)
        competition = payload.get("Competition") or {}
        event = payload.get("SportEvt") or {}
        row.setdefault(
            "Event", event.get("Description") or event.get("ShortDescription")
        )
        row.setdefault("Location", event.get("Organizer"))
        row.setdefault(
            "Race",
            competition.get("Description") or competition.get("ShortDescription"),
        )
        row.setdefault(
            "Date", competition.get("StartTime") or competition.get("StartDate")
        )
        athlete_row = next(
            (
                r
                for r in competitors
                if str(r.get("IBUId", "")).lower() == athlete_id.lower()
            ),
            None,
        )
        if athlete_row:
            if athlete_row.get("Nat"):
                row["Nat"] = athlete_row["Nat"]
            for key in (
                "Shootings",
                "ShootingTotal",
                "SkiRank",
                "SkiBehind",
                "CourseRank",
                "CourseBehind",
            ):
                if athlete_row.get(key) not in (None, ""):
                    row[key] = athlete_row[key]
        course_rows = [r for r in course.get("Results", []) if not r.get("IsTeam")]
        course_athlete = next(
            (
                r
                for r in course_rows
                if str(r.get("IBUId", "")).lower() == athlete_id.lower()
            ),
            None,
        )
        if course_athlete:
            row["SkiRank"] = course_athlete.get("Rank")
            row["SkiBehind"] = course_athlete.get("Behind")
