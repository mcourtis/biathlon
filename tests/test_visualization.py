from pathlib import Path

from biathlon.visualization import build_athlete_profile, compare_athletes, render_html


def _rows():
    return [
        {"Season": "2425", "Date": "2025-01-10", "Event": "Oestersund", "Race": "Sprint", "DisciplineId": "SP", "Rank": 1, "ShootingAccuracy": 90, "SkiRank": 2},
        {"Season": "2425", "Date": "2025-01-12", "Event": "Oestersund", "Race": "Relay", "DisciplineId": "RL", "Rank": 3, "IsTeam": True},
        {"Season": "2526", "Date": "2025-12-01", "Event": "Kontiolahti", "Race": "Individual", "DisciplineId": "IN", "Rank": 5, "ProneMisses": 1, "StandingMisses": 0},
    ]


def test_profile_aggregates_individual_top_results_and_distribution():
    profile = build_athlete_profile("BTST", _rows(), {"FullName": "Test Athlete", "NAT": "GBR"})
    data = profile.as_dict()
    assert data["name"] == "Test Athlete"
    assert len(data["top_results"]) == 2
    sprint = next(item for item in data["specialties"] if item["discipline"] == "Sprint")
    assert sprint["wins"] == 1
    assert data["placing_distribution"]["2425"]["1"] == 1
    assert data["season_calendar"]["2425"][0]["event"] == "Oestersund"


def test_h2h_and_html_are_self_contained(tmp_path: Path):
    left = build_athlete_profile("A", _rows(), {"FullName": "A <One>"})
    right = build_athlete_profile("B", _rows()[1:], {"FullName": "B Two"})
    output = render_html(left, tmp_path / "profile.html", compare_athletes(left, right))
    html = output.read_text()
    assert "A &lt;One&gt;" in html
    assert "Head-to-head" in html
    assert "B Two" in html
    assert "<iframe" not in html


def test_profile_exposes_competitions_medals_and_season_summary(tmp_path: Path):
    rows = [
        {"Season": "2425", "Event": "Olympic Winter Games", "Race": "Sprint", "DisciplineId": "SP", "Rank": 1, "Level": "OWG"},
        {"Season": "2425", "Event": "World Championships", "Race": "Pursuit", "DisciplineId": "PU", "Rank": 2, "Level": "WCH"},
        {"Season": "2526", "Event": "World Cup", "Race": "Sprint", "DisciplineId": "SP", "Rank": 3, "Level": "WC"},
    ]
    profile = build_athlete_profile("X", rows)
    data = profile.as_dict()
    assert data["results"][0]["competition"] == "WC"
    assert data["results"][-1]["season_label"] == "24/25"
    assert data["season_summary"][0]["season"] == "25/26"
    assert data["achievements"]["medals"]["OWG"]["gold"] == 1
    output = render_html(profile, tmp_path / "profile.html", profile_endpoint="/api/athletes")
    html = output.read_text()
    assert "result-competition" in html
    assert "Find athlete" in html
    assert "breakdownScale=20" in html
    assert "breakdownScale*100" in html


def test_placing_breakdown_can_be_filtered_by_competition_tier():
    profile = build_athlete_profile("X", [
        {"Season": "2425", "Event": "World Cup", "DisciplineId": "SP", "Rank": 1, "Level": "WC"},
        {"Season": "2425", "Event": "IBU Cup Biathlon", "DisciplineId": "SP", "Rank": 2, "Level": "IBU C."},
        {"Season": "2425", "Event": "Youth/Junior World Championships", "DisciplineId": "SP", "Rank": 3, "Level": "JWCH"},
        {"Season": "2627", "Event": "Loop One Festival", "Race": "Men Super Sprint Qualification", "DisciplineId": "SP", "Rank": 7, "Level": "SBSIBUL1"},
    ])
    distribution = profile.as_dict()["placing_distribution_by_competition"]
    assert distribution["top"]["2425"]["1"] == 1
    assert distribution["ibu_cup"]["2425"]["2–3"] == 1
    assert distribution["other"]["2425"]["2–3"] == 1
    assert distribution["other"]["2627"]["4–10"] == 1
