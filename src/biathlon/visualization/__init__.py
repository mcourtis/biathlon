"""Data and rendering helpers for IBU World Cup visualisations.

The package deliberately has no third-party dependencies.  Use the data
builders with API payloads in applications, or call :func:`render_html` to
write a self-contained dashboard that can be opened locally or published as
an ordinary static page.
"""

from .data import (
    AthleteProfile,
    AthleteResult,
    HeadToHead,
    build_athlete_profile,
    compare_athletes,
)
from .html import render_html
from .ranking import build_current_rankings, cached_athletes
from .ranking_html import render_ranking_demo
from .repository import profile_from_api, search_athletes

__all__ = [
    "AthleteProfile",
    "AthleteResult",
    "HeadToHead",
    "build_athlete_profile",
    "build_current_rankings",
    "cached_athletes",
    "compare_athletes",
    "profile_from_api",
    "render_html",
    "render_ranking_demo",
    "search_athletes",
]
