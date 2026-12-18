from pathlib import Path

from biathlon.visualization import build_athlete_profile, compare_athletes, render_html
from biathlon.visualization.data import AthleteResult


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


def test_profile_layout_groups_specialties_and_pairs_overview_with_trend(tmp_path: Path):
    profile = build_athlete_profile("X", _rows(), {"FullName": "Test Athlete"})
    html = render_html(profile, tmp_path / "profile.html").read_text()
    assert 'href="https://www.biathlonworld.com/"' in html
    assert 'src="../data/IBU_official_logo.svg"' in html
    assert "<span>Official IBU Site</span>" in html
    assert "Unofficial, non-commercial fan site" in html
    assert "https://github.com/mcourtis/biathlon" in html

    profile_header = html.split('<div class="columns">', 1)[0]
    analysis_columns = html.split('<div class="columns">', 1)[1].split(
        '<section class="panel"><h2>Race results</h2>', 1
    )[0]
    assert profile_header.index('id="athlete-search"') < profile_header.index('class="profile-header panel"')
    assert 'class="profile-header panel"' in profile_header
    assert '<h2 id="specialty-heading">Specialties</h2>' in profile_header
    assert ".profile-search { grid-column:2" in html
    assert "<h2>Overview</h2>" in analysis_columns
    assert "<h2>Placing by season</h2>" in analysis_columns
    assert ".profile-header,.columns { display:block }" in html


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
    assert 'id="career-season"' in html
    assert 'id="breakdown-style"' in html
    assert 'id="performance-trend"' in html
    assert "Shooting and ski speed by season" in html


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


def test_year_alias_and_overall_position_render_with_labelled_season(tmp_path: Path):
    profile = build_athlete_profile(
        "X",
        [{"Season": "2425", "Event": "Event", "DisciplineId": "SP", "Rank": 1}],
        {"WC": [{"Year": "2425", "Tot": 4}]},
    )
    assert profile.as_dict()["overall_positions"] == {"24/25": 4}
    html = render_html(profile, tmp_path / "profile.html").read_text()
    assert "p.overall_positions?.[overallSeason]" in html
    assert "season.slice(0,2)" in html
    assert "const overallSeason=season.length===4" in html


def test_individual_shooting_stages_alternate_but_pursuit_stages_split():
    individual = AthleteResult.from_api({"DisciplineId": "IN", "Shootings": "1+0+2+1"})
    pursuit = AthleteResult.from_api({"DisciplineId": "PU", "Shootings": "1+0+2+1"})

    assert (individual.prone_misses, individual.standing_misses) == (3, 1)
    assert (individual.prone_accuracy, individual.standing_accuracy) == (70, 90)
    assert (pursuit.prone_misses, pursuit.standing_misses) == (1, 3)


def test_ski_speed_normalizes_course_rank_to_field_percentile():
    winner = AthleteResult.from_api({"CourseRank": 1, "FieldSize": 5})
    last = AthleteResult.from_api({"SkiRank": 5, "FieldSize": 5})

    assert winner.ski_speed == 100
    assert last.ski_speed == 0
    assert winner.as_dict()["ski_speed"] == 100


def test_ski_speed_is_missing_without_valid_rank_and_field_size():
    incomplete_results = [
        {"SkiRank": 1},
        {"FieldSize": 5},
        {"SkiRank": 1, "FieldSize": 1},
        {"SkiRank": 0, "FieldSize": 5},
        {"SkiRank": 6, "FieldSize": 5},
    ]

    assert [AthleteResult.from_api(row).ski_speed for row in incomplete_results] == [None] * 5
    assert AthleteResult(ski_rank=0, field_size=5).ski_speed is None


def test_ski_speed_specialty_uses_individual_samples_and_serialized_metric(tmp_path: Path):
    profile = build_athlete_profile(
        "X",
        [
            {"Season": "2425", "DisciplineId": "SP", "SkiRank": 3, "FieldSize": 5},
            {"Season": "2526", "DisciplineId": "PU", "CourseRank": 1, "FieldSize": 5},
            {"Season": "2526", "DisciplineId": "RL", "IsTeam": True, "SkiRank": 1, "FieldSize": 5},
        ],
    )

    data = profile.as_dict()
    html = render_html(profile, tmp_path / "profile.html").read_text()

    individual_speeds = {
        result["discipline"]: result["ski_speed"]
        for result in data["results"]
        if result["individual"]
    }
    assert individual_speeds == {"SP": 50, "PU": 100}
    assert "['Ski speed','ALL','ski_speed','specialty-ski-speed']" in html
    assert "r.season===season&&r.individual" in html


def test_career_medals_do_not_double_count_results_or_junior_championships():
    profile = build_athlete_profile(
        "X",
        [
            {"Level": "WCH", "Event": "World Championships", "DisciplineId": "SP", "Rank": 2},
            {"Level": "JWCH", "Event": "Youth/Junior World Championships", "DisciplineId": "SP", "Rank": 1},
            {"Level": "OWG", "Event": "Olympic Winter Games", "DisciplineId": "SP", "Rank": 1},
        ],
        {
            "Podiums": {
                "WCH_I_P": 2,
                "WCH_I_P_S": 2,
                "OWG_I_P": 1,
                "OWG_I_P_G": 1,
            }
        },
    )

    medals = profile.as_dict()["achievements"]["medals"]
    assert medals["WCH"] == {"gold": 0, "silver": 2, "bronze": 0}
    assert medals["OWG"] == {"gold": 1, "silver": 0, "bronze": 0}


def test_result_medals_are_used_without_career_podium_totals():
    profile = build_athlete_profile(
        "X",
        [
            {"Level": "WC", "Event": "World Cup", "DisciplineId": "SP", "Rank": 1},
            {"Level": "JWCH", "Event": "Youth/Junior World Championships", "DisciplineId": "SP", "Rank": 1},
        ],
    )

    medals = profile.as_dict()["achievements"]["medals"]
    assert medals["WC"] == {"gold": 1, "silver": 0, "bronze": 0}
    assert medals["WCH"] == {"gold": 0, "silver": 0, "bronze": 0}


def test_profile_html_guards_search_responses_and_escapes_external_text(tmp_path: Path):
    profile = build_athlete_profile(
        "X",
        [{"Season": "2425", "Event": "<img src=x>", "Race": "<script>", "DisciplineId": "SP", "Rank": 1}],
        {"FullName": "Athlete", "Podiums": {}, "NAT": "GBR"},
    )
    html = render_html(profile, tmp_path / "profile.html", profile_endpoint="/api/athletes").read_text()

    assert "if(requestId!==latestSearch)return" in html
    assert "if(requestId===latestSearch)matches.textContent='Search unavailable'" in html
    assert "esc(r.location||r.event)" in html
    assert "esc(e.event)" in html
    assert "window.location.assign(target.href)" in html
