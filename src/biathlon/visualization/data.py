"""Normalized data models and aggregations used by the visualisations."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from statistics import mean
from typing import Any

from ..constants import DISCIPLINE_NAMES, RELAY_DISCIPLINES, SHOTS_PER_DISCIPLINE


def _first(row: dict[str, Any], *keys: str) -> Any:
    return next((row[key] for key in keys if row.get(key) not in (None, "")), None)


def _number(value: Any) -> float | None:
    try:
        return float(str(value).rstrip("."))
    except (TypeError, ValueError):
        return None


def _place(value: Any) -> int | None:
    number = _number(value)
    return int(number) if number is not None and number > 0 and number < 10000 else None


def _season_label(value: Any) -> str:
    text = str(value or "")
    if len(text) == 4 and text.isdigit():
        return f"{text[:2]}/{text[2:]}"
    return text


def _competition(result: AthleteResult) -> str:
    """Return the broad competition family used by profile filters."""
    text = f"{result.level} {result.event} {result.race}".upper()
    if "OLYMP" in text or "OWG" in text:
        return "OWG"
    if "WORLD CHAMP" in text or "WCH" in text:
        return "WCH"
    if result.level.upper() == "WC" or "WORLD CUP" in text:
        return "WC"
    return result.level.upper() or "OTHER"


def _competition_tier(result: AthleteResult) -> str:
    """Return the broad competition tier used by placing breakdown filters."""
    level = result.level.upper().strip()
    text = f"{result.event} {result.race}".upper()
    junior = any(
        term in text or term in level
        for term in ("JUNIOR", "YOUTH", "JWCH", "YWCH", "YJWCH")
    )
    if not junior and (
        level in {"WC", "WCH", "OWG"}
        or any(term in text for term in ("WORLD CUP", "WORLD CHAMPIONS", "OLYMPIC"))
    ):
        return "top"
    if not junior and ("IBU CUP" in text or level in {"IBU C.", "IBU CUP"}):
        return "ibu_cup"
    return "other"


@dataclass(frozen=True)
class AthleteResult:
    """One athlete's result, with optional course and shooting measures."""

    season: str = ""
    date: str = ""
    event: str = ""
    location: str = ""
    race: str = ""
    discipline: str = ""
    place: int | None = None
    ski_rank: int | None = None
    ski_behind: float | None = None
    prone_misses: int | None = None
    standing_misses: int | None = None
    shooting_accuracy: float | None = None
    prone_accuracy: float | None = None
    standing_accuracy: float | None = None
    field_size: int | None = None
    level: str = ""
    country: str = ""
    individual: bool = True

    @property
    def discipline_name(self) -> str:
        return DISCIPLINE_NAMES.get(self.discipline.upper(), self.discipline)

    @property
    def relative_score(self) -> float | None:
        if self.place is None or not self.field_size or self.field_size <= 1:
            return None
        return 100 * (self.field_size - self.place) / (self.field_size - 1)

    @property
    def ski_speed(self) -> float | None:
        if (
            self.ski_rank is None
            or self.field_size is None
            or self.field_size <= 1
            or self.ski_rank < 1
            or self.ski_rank > self.field_size
        ):
            return None
        return 100 * (self.field_size - self.ski_rank) / (self.field_size - 1)

    @classmethod
    def from_api(cls, row: dict[str, Any]) -> AthleteResult:
        """Build a result from either ``AllResults`` or an enriched race row.

        Field aliases mirror the API's inconsistent historical spellings.  A
        caller can add course analytics before passing rows here without
        changing the public model.
        """
        discipline = str(
            _first(row, "DisciplineId", "Discipline", "Comp") or ""
        ).upper()
        prone = _number(_first(row, "ProneMisses", "Prone", "ShootingProne"))
        standing = _number(
            _first(row, "StandingMisses", "Standing", "ShootingStanding")
        )
        shootings = str(row.get("Shootings") or "")
        if prone is None and standing is None and shootings:
            stages = shootings.replace(" ", "+").split("+")
            try:
                misses = [int(stage) for stage in stages]
            except ValueError:
                misses = []
            if misses:
                midpoint = len(misses) // 2
                if discipline in {"IN", "SI"}:
                    prone_stages, standing_stages = misses[::2], misses[1::2]
                else:
                    prone_stages, standing_stages = misses[:midpoint], misses[midpoint:]
                prone = sum(prone_stages)
                standing = sum(standing_stages)
                prone_shots = len(prone_stages) * 5
                standing_shots = len(standing_stages) * 5
                prone_accuracy = (
                    100 * (prone_shots - prone) / prone_shots if prone_shots else None
                )
                standing_accuracy = (
                    100 * (standing_shots - standing) / standing_shots
                    if standing_shots
                    else None
                )
            else:
                prone_accuracy = standing_accuracy = None
        else:
            prone_accuracy = _number(_first(row, "ProneAccuracy"))
            standing_accuracy = _number(_first(row, "StandingAccuracy"))
        total_shots = _number(_first(row, "Shots", "TotalShots"))
        total_misses = _number(_first(row, "Misses", "ShootingTotal"))
        accuracy = _number(_first(row, "ShootingAccuracy", "HitPercentage", "HitPct"))
        if total_misses is None and prone is not None and standing is not None:
            total_misses = prone + standing
        if accuracy is None and total_misses is not None:
            total_shots = total_shots or SHOTS_PER_DISCIPLINE.get(discipline)
            if total_shots:
                accuracy = 100 * (total_shots - total_misses) / total_shots
        if accuracy is None and total_shots and total_misses is not None:
            accuracy = 100 * (total_shots - total_misses) / total_shots
        return cls(
            season=str(_first(row, "Season", "SeasonId") or ""),
            date=str(_first(row, "Date", "StartDate", "StartTime") or "").split("T")[0],
            event=str(_first(row, "Event", "EventDescription", "SportEvent") or ""),
            location=str(_first(row, "Location", "Venue", "Place", "Organizer") or ""),
            race=str(
                _first(
                    row,
                    "Race",
                    "Competition",
                    "Description",
                    "ShortDescription",
                    "Comp",
                )
                or ""
            ),
            discipline=discipline,
            place=_place(_first(row, "Rank", "SO", "Place", "Result")),
            ski_rank=_place(_first(row, "SkiRank", "CourseRank")),
            ski_behind=_number(_first(row, "SkiBehind", "CourseBehind")),
            prone_misses=int(prone) if prone is not None else None,
            standing_misses=int(standing) if standing is not None else None,
            shooting_accuracy=accuracy,
            prone_accuracy=prone_accuracy,
            standing_accuracy=standing_accuracy,
            field_size=int(_number(_first(row, "FieldSize", "Starters")) or 0) or None,
            level=str(row.get("Level") or ""),
            country=str(_first(row, "Nat", "Nation", "Country") or ""),
            individual=discipline not in RELAY_DISCIPLINES
            and not bool(row.get("IsTeam")),
        )

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {
            "season_label": _season_label(self.season),
            "discipline_name": self.discipline_name,
            "relative_score": round(self.relative_score, 1)
            if self.relative_score is not None
            else None,
            "ski_speed": round(self.ski_speed, 1)
            if self.ski_speed is not None
            else None,
            "competition": _competition(self),
        }


@dataclass
class AthleteProfile:
    athlete_id: str
    name: str
    nationality: str = ""
    bio: dict[str, Any] = field(default_factory=dict)
    results: list[AthleteResult] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        results = sorted(self.results, key=lambda r: (r.date, r.event), reverse=True)
        by_discipline: dict[str, list[AthleteResult]] = defaultdict(list)
        for result in results:
            by_discipline[result.discipline_name].append(result)
        specialties = []
        for discipline, rows in sorted(by_discipline.items()):
            places = [r.place for r in rows if r.place is not None]
            specialties.append(
                {
                    "discipline": discipline,
                    "races": len(rows),
                    "average_place": round(mean(places), 1) if places else None,
                    "wins": sum(r.place == 1 for r in rows),
                    "podiums": sum(r.place is not None and r.place <= 3 for r in rows),
                    "shooting_accuracy": round(
                        mean(
                            [
                                r.shooting_accuracy
                                for r in rows
                                if r.shooting_accuracy is not None
                            ]
                        ),
                        1,
                    )
                    if any(r.shooting_accuracy is not None for r in rows)
                    else None,
                    "ski_rank": round(
                        mean([r.ski_rank for r in rows if r.ski_rank is not None]), 1
                    )
                    if any(r.ski_rank is not None for r in rows)
                    else None,
                    "relative_score": round(
                        mean(
                            [
                                r.relative_score
                                for r in rows
                                if r.relative_score is not None
                            ]
                        ),
                        1,
                    )
                    if any(r.relative_score is not None for r in rows)
                    else None,
                    "prone_accuracy": round(
                        mean(
                            [
                                r.prone_accuracy
                                for r in rows
                                if r.prone_accuracy is not None
                            ]
                        ),
                        1,
                    )
                    if any(r.prone_accuracy is not None for r in rows)
                    else None,
                    "standing_accuracy": round(
                        mean(
                            [
                                r.standing_accuracy
                                for r in rows
                                if r.standing_accuracy is not None
                            ]
                        ),
                        1,
                    )
                    if any(r.standing_accuracy is not None for r in rows)
                    else None,
                }
            )
        calendar: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for result in results:
            calendar[result.season][
                result.event or result.location or "Unknown event"
            ].append(result.as_dict())
        return {
            "athlete_id": self.athlete_id,
            "name": self.name,
            "nationality": self.nationality,
            "countries": country_history(self),
            "bio": self.bio,
            "results": [r.as_dict() for r in results],
            "top_results": [
                r.as_dict()
                for r in sorted(
                    (r for r in results if r.individual), key=lambda r: r.place or 10000
                )[:10]
            ],
            "latest_results": [r.as_dict() for r in results[:10]],
            "specialties": specialties,
            "season_calendar": {
                season: [
                    {"event": event, "races": races} for event, races in events.items()
                ]
                for season, events in calendar.items()
            },
            "overall_positions": {
                _season_label(
                    item.get("Season") or item.get("Year") or item.get("SeasonId")
                ): _place(item.get("Tot"))
                for item in (self.bio.get("WC") or [])
                if item.get("Season") or item.get("Year") or item.get("SeasonId")
            },
            "active_season": _season_label(
                (self.bio.get("WC") or [{}])[0].get("Season")
                or (self.bio.get("WC") or [{}])[0].get("Year")
                or (self.bio.get("WC") or [{}])[0].get("SeasonId")
            ),
            "underway_seasons": self.bio.get("_UnderwaySeasons") or [],
            "placing_distribution": placing_distribution(self),
            "placing_distribution_by_competition": placing_distribution_by_competition(
                self
            ),
            "season_discipline_scores": season_discipline_scores(self),
            "achievements": achievements(self),
            "season_summary": season_summary(self),
        }


@dataclass
class HeadToHead:
    left: AthleteProfile
    right: AthleteProfile

    def as_dict(self) -> dict[str, Any]:
        def summary(profile: AthleteProfile) -> dict[str, Any]:
            rows = [r for r in profile.results if r.place is not None]
            places = [r.place for r in rows if r.place is not None]
            return {
                "name": profile.name,
                "wins": sum(place == 1 for place in places),
                "podiums": sum(place <= 3 for place in places),
                "races": len(places),
                "average_place": round(mean(places), 1) if places else None,
                "shooting_accuracy": round(
                    mean(
                        r.shooting_accuracy
                        for r in rows
                        if r.shooting_accuracy is not None
                    ),
                    1,
                )
                if any(r.shooting_accuracy is not None for r in rows)
                else None,
                "ski_rank": round(
                    mean(r.ski_rank for r in rows if r.ski_rank is not None), 1
                )
                if any(r.ski_rank is not None for r in rows)
                else None,
            }

        return {
            "left": summary(self.left),
            "right": summary(self.right),
            "placing_trend": placing_trend(self.left, self.right),
        }


def build_athlete_profile(
    athlete_id: str, rows: Iterable[dict[str, Any]], bio: dict[str, Any] | None = None
) -> AthleteProfile:
    bio = bio or {}
    name = str(_first(bio, "FullName", "Name") or athlete_id)
    nationality = str(_first(bio, "NAT", "Nat", "Nation", "Country") or "")
    return AthleteProfile(
        athlete_id, name, nationality, bio, [AthleteResult.from_api(r) for r in rows]
    )


def placing_trend(*profiles: AthleteProfile) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for profile in profiles:
        for result in profile.results:
            if result.season and result.place is not None:
                grouped[result.season][profile.name].append(result.place)
    return [
        {
            "season": season,
            **{name: round(mean(places), 1) for name, places in values.items()},
        }
        for season, values in sorted(grouped.items())
    ]


def compare_athletes(left: AthleteProfile, right: AthleteProfile) -> HeadToHead:
    return HeadToHead(left, right)


def placing_distribution(profile: AthleteProfile) -> dict[str, dict[str, int]]:
    """Return season-by-season placing buckets for stacked charts."""
    buckets = {
        "1": lambda p: p == 1,
        "2–3": lambda p: 2 <= p <= 3,
        "4–10": lambda p: 4 <= p <= 10,
        "11–20": lambda p: 11 <= p <= 20,
        "21–40": lambda p: 21 <= p <= 40,
        "41+": lambda p: p >= 41,
    }
    output: dict[str, dict[str, int]] = defaultdict(
        lambda: {name: 0 for name in buckets}
    )
    for result in profile.results:
        if not result.season or result.place is None:
            continue
        for name, matches in buckets.items():
            if matches(result.place):
                output[result.season][name] += 1
                break
    return dict(output)


def placing_distribution_by_competition(
    profile: AthleteProfile,
) -> dict[str, dict[str, dict[str, int]]]:
    """Return placing buckets by season and competition tier."""
    bucket_matches = (
        ("1", lambda p: p == 1),
        ("2–3", lambda p: 2 <= p <= 3),
        ("4–10", lambda p: 4 <= p <= 10),
        ("11–20", lambda p: 11 <= p <= 20),
        ("21–40", lambda p: 21 <= p <= 40),
        ("41+", lambda p: p >= 41),
    )
    output: dict[str, defaultdict[str, dict[str, int]]] = {
        tier: defaultdict(lambda: {name: 0 for name, _ in bucket_matches})
        for tier in ("top", "ibu_cup", "other")
    }
    for result in profile.results:
        if not result.season or result.place is None:
            continue
        for name, matches in bucket_matches:
            if matches(result.place):
                output[_competition_tier(result)][result.season][name] += 1
                break
    return {tier: dict(seasons) for tier, seasons in output.items()}


def season_discipline_scores(profile: AthleteProfile) -> list[dict[str, Any]]:
    """Return average placing and relative scores by season and discipline."""
    grouped: dict[tuple[str, str], list[AthleteResult]] = defaultdict(list)
    for result in profile.results:
        discipline = result.discipline.upper()
        if not result.individual or discipline not in {"IN", "SI", "SP", "PU", "MS"}:
            continue
        grouped[(result.season, "IN" if discipline == "SI" else discipline)].append(
            result
        )
        grouped[(result.season, "ALL")].append(result)
    output = []
    for (season, discipline), rows in sorted(grouped.items()):
        places = [r.place for r in rows if r.place is not None]
        scores = [r.relative_score for r in rows if r.relative_score is not None]
        output.append(
            {
                "season": _season_label(season),
                "discipline": discipline,
                "races": len(rows),
                "average_place": round(mean(places), 1) if places else None,
                "score": round(mean(scores), 1) if scores else None,
            }
        )
    return output


def achievements(profile: AthleteProfile) -> dict[str, Any]:
    """Return compact career highlights for the profile overview."""
    podiums = profile.bio.get("Podiums") or {}
    medals = {
        scope: {medal: 0 for medal in ("gold", "silver", "bronze")}
        for scope in ("OWG", "WCH", "WC")
    }
    olympic_medals = 0
    career_totals: set[str] = set()
    for key, value in podiums.items():
        key_text = str(key)
        scope = next(
            (name for name in ("OWG", "WCH", "WC") if key_text.startswith(f"{name}_")),
            None,
        )
        suffix = {"_G": "gold", "_S": "silver", "_B": "bronze"}
        if (
            scope
            and "_O_" not in key_text
            and key_text.endswith("_P")
            and _number(value) is not None
        ):
            career_totals.add(scope)
        if scope and "_O_" not in key_text:
            for ending, medal in suffix.items():
                if key_text.endswith(ending):
                    if _number(value) is not None:
                        career_totals.add(scope)
                    medals[scope][medal] += int(_number(value) or 0)
                    break
    for result in profile.results:
        scope = _competition(result)
        if (
            scope in medals
            and scope not in career_totals
            and _competition_tier(result) == "top"
            and result.individual
            and result.place in (1, 2, 3)
        ):
            medals[scope][("gold", "silver", "bronze")[result.place - 1]] += 1
    olympic_medals = sum(medals["OWG"].values())
    world_championship_podiums = sum(medals["WCH"].values())
    wins: dict[str, int] = defaultdict(int)
    for result in profile.results:
        if (
            result.individual
            and result.place == 1
            and result.level.upper() == "WC"
            and result.discipline in {"IN", "SI", "SP", "PU", "MS"}
        ):
            wins["IN" if result.discipline == "SI" else result.discipline] += 1
    return {
        "olympic_medals": olympic_medals,
        "world_championship_podiums": world_championship_podiums,
        "medals": medals,
        "world_cup_wins": [
            {
                "discipline": discipline,
                "name": DISCIPLINE_NAMES.get(discipline, discipline),
                "wins": count,
            }
            for discipline, count in sorted(wins.items())
        ],
    }


def season_summary(profile: AthleteProfile) -> list[dict[str, Any]]:
    """Return compact season totals for the profile summary table."""
    grouped: dict[str, list[AthleteResult]] = defaultdict(list)
    for result in profile.results:
        if result.season:
            grouped[result.season].append(result)
    output = []
    for season, rows in sorted(grouped.items(), reverse=True):
        places = [r.place for r in rows if r.place is not None]
        output.append(
            {
                "season": _season_label(season),
                "races": len(rows),
                "wins": sum(place == 1 for place in places),
                "podiums": sum(place <= 3 for place in places),
                "top_tens": sum(place <= 10 for place in places),
                "best_place": min(places) if places else None,
                "competitions": {
                    scope: sum(_competition(r) == scope for r in rows)
                    for scope in ("WC", "WCH", "OWG")
                },
            }
        )
    return output


def country_history(profile: AthleteProfile) -> list[dict[str, Any]]:
    """Return countries represented, grouped by the seasons in the results."""
    history: dict[str, set[str]] = defaultdict(set)
    for result in profile.results:
        if result.country:
            history[result.country].add(result.season)
    if profile.nationality and profile.nationality not in history:
        history[profile.nationality] = set()
    return [
        {"country": country, "seasons": sorted(seasons)}
        for country, seasons in sorted(history.items())
    ]
