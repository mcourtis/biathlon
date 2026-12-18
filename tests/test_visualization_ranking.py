import json

from biathlon.api import BiathlonError
from biathlon.visualization import ranking, repository, server
from biathlon.visualization.ranking_html import render_ranking_demo


def test_official_failed_total_request_does_not_assign_alphabetic_ranks(monkeypatch):
    monkeypatch.setattr(ranking, "find_cup_id", lambda season, gender, level, cup_type: cup_type)
    monkeypatch.setattr(ranking, "_prefetch_ages", lambda athlete_ids, season, gender: {})

    def get_cup_results(cup_id):
        if cup_id == "total":
            raise BiathlonError("unavailable")
        if cup_id == "sprint":
            return {"Rows": [{"IBUId": "B"}, {"IBUId": "A"}]}
        return {"Rows": []}

    monkeypatch.setattr(ranking, "get_cup_results", get_cup_results)
    rows, complete = ranking._official("men", "2425")

    assert complete is False
    assert [row["athlete_id"] for row in rows] == ["A", "B"]
    assert [row["rank"] for row in rows] == [None, None]


def test_official_keeps_total_rank_when_a_discipline_request_fails(monkeypatch):
    monkeypatch.setattr(ranking, "find_cup_id", lambda season, gender, level, cup_type: cup_type)
    monkeypatch.setattr(ranking, "_prefetch_ages", lambda athlete_ids, season, gender: {})

    def get_cup_results(cup_id):
        if cup_id == "sprint":
            raise BiathlonError("unavailable")
        if cup_id == "total":
            return {"Rows": [{"IBUId": "A", "Rank": 7, "Points": 250}]}
        if cup_id == "pursuit":
            return {"Rows": [{"IBUId": "B", "Rank": 1, "Points": 90}]}
        return {"Rows": []}

    monkeypatch.setattr(ranking, "get_cup_results", get_cup_results)
    rows, complete = ranking._official("men", "2425")

    assert complete is False
    assert {row["athlete_id"]: row["rank"] for row in rows} == {"A": 7, "B": None}


def test_official_resolves_missing_age_from_athlete_bio(monkeypatch):
    monkeypatch.setattr(ranking, "_find_first_race_date", lambda season, gender, level: __import__("datetime").date(2024, 12, 1))
    monkeypatch.setattr(
        ranking,
        "get_athlete_bio",
        lambda athlete_id: {"BirthDate": "2000-05-10"} if athlete_id == "A" else {},
    )

    ages = ranking._prefetch_ages(["A", "B"], "2425", "men")

    assert ages == {"A": "24"}


def test_form_retrieval_does_not_pre_filter_before_form_ranking(monkeypatch):
    captured = {}

    def fetch(args, category):
        captured["top"] = args.top

    monkeypatch.setattr(ranking, "_fetch_form_data", fetch)
    ranking._form("women", 25)

    assert captured["top"] == 0


def test_failed_standings_refresh_retains_existing_snapshot(tmp_path, monkeypatch, capsys):
    target = tmp_path / "standings" / "2425" / "men.json"
    target.parent.mkdir(parents=True)
    previous = {"rows": []}
    target.write_text(json.dumps(previous), encoding="utf-8")
    original = target.read_bytes()

    monkeypatch.setattr(ranking, "get_current_season_id", lambda: "2425")
    monkeypatch.setattr(ranking, "season_ids", lambda current: [current])
    monkeypatch.setattr(ranking, "_official", lambda gender, season: ([], False))
    monkeypatch.setattr(ranking, "_form", lambda gender, limit: {})

    ranking.build_standings_cache(tmp_path)

    assert target.read_bytes() == original
    assert "incomplete men standings refresh" in capsys.readouterr().err


def test_incomplete_refresh_repairs_missing_age_in_cached_standings(tmp_path, monkeypatch):
    target = tmp_path / "standings" / "2627" / "men.json"
    target.parent.mkdir(parents=True)
    rows = [
        {"athlete_id": f"A{i}", "name": f"Athlete {i}", "rank": i, "age": "25"}
        for i in range(1, 6)
    ]
    rows.append({
        "athlete_id": "BTNOR12808200301",
        "name": "FREY Isak Leknes",
        "rank": 19,
        "age": None,
    })
    target.write_text(json.dumps({"rows": rows}), encoding="utf-8")
    monkeypatch.setattr(ranking, "get_current_season_id", lambda: "2627")
    monkeypatch.setattr(ranking, "season_ids", lambda current: [current])
    monkeypatch.setattr(ranking, "_official", lambda gender, season: ([], False))
    monkeypatch.setattr(ranking, "_form", lambda gender, limit: {})
    monkeypatch.setattr(
        ranking,
        "_prefetch_ages",
        lambda ids, season, gender: {"BTNOR12808200301": "23"},
    )
    monkeypatch.setattr(ranking, "get_events", lambda season, level: [])
    monkeypatch.setattr(
        ranking,
        "profile_from_api",
        lambda athlete_id: type("Profile", (), {"as_dict": lambda self: {"name": athlete_id}})(),
    )

    snapshot = ranking.build_standings_cache(tmp_path)

    repaired = next(
        row
        for row in snapshot["men"]["official"]
        if row["athlete_id"] == "BTNOR12808200301"
    )
    persisted = json.loads(target.read_text(encoding="utf-8"))
    assert repaired["age"] == "23"
    assert persisted["rows"][-1]["age"] == "23"


def test_analytics_failure_preserves_race_results(monkeypatch):
    monkeypatch.setattr(repository, "get_race_results", lambda race_id: {
        "Results": [{"IBUId": "A", "Nat": "GBR"}],
        "Competition": {"Description": "Sprint"},
        "SportEvt": {"Description": "Venue"},
    })

    def fail_analytics(race_id, metric):
        raise BiathlonError("unavailable")

    monkeypatch.setattr(repository, "get_analytic_results", fail_analytics)
    rows = [{"RaceId": "R1"}]
    repository._enrich_race_rows("A", rows)

    assert rows[0]["FieldSize"] == 1
    assert rows[0]["Race"] == "Sprint"
    assert "SkiRank" not in rows[0]


def test_server_launcher_uses_environment_and_preserves_programmatic_serve(monkeypatch):
    calls = []
    monkeypatch.setattr(server, "serve", lambda host, port: calls.append((host, port)))
    monkeypatch.setenv("BIATHLON_HOST", "0.0.0.0")
    monkeypatch.delenv("PORT", raising=False)
    monkeypatch.setenv("BIATHLON_PORT", "8123")

    server.main()

    assert calls == [("0.0.0.0", 8123)]


def test_ranking_demo_uses_safe_search_buttons_and_combined_measurements(tmp_path):
    output = render_ranking_demo(
        {"season_id": "2425", "seasons": {}, "men": {}, "women": {}},
        [],
        tmp_path / "rankings.html",
    )
    html = output.read_text(encoding="utf-8")

    assert 'href="https://www.biathlonworld.com/"' in html
    assert 'src="data/IBU_official_logo.svg"' in html
    assert "<span>Official IBU Site</span>" in html
    assert "Unofficial, non-commercial fan site" in html
    assert "https://github.com/mcourtis/biathlon" in html
    assert "Search published athlete profiles" in html
    assert "data-id=\"${item.athlete_id}\"" not in html
    assert "link.href=item.url" in html
    assert "item[key+'_season']" in html
    assert 'class="nation"' in html
    assert "https://flagcdn.com/${iso}.svg" in html
    assert "USA:'us'};" in html
    assert "seasonSelect.value=seasonId" in html
    assert "Form values are based on the last five races." in html
    assert "new Set()" in html


def test_build_standings_cache_writes_current_schedule(tmp_path, monkeypatch):
    monkeypatch.setattr(ranking, "get_current_season_id", lambda: "2425")
    monkeypatch.setattr(ranking, "season_ids", lambda current: [current])
    monkeypatch.setattr(ranking, "_official", lambda gender, season: ([], True))
    monkeypatch.setattr(ranking, "_form", lambda gender, limit: {})
    monkeypatch.setattr(ranking, "get_events", lambda season, level: [{
        "StartDate": "2024-11-30",
        "Description": "Kontiolahti",
    }])

    ranking.build_standings_cache(tmp_path)

    schedule = json.loads((tmp_path / "schedule.json").read_text(encoding="utf-8"))
    assert schedule["season_id"] == "2425"
    assert schedule["events"][0]["Description"] == "Kontiolahti"


def test_cached_athletes_discovers_only_nested_profile_html(tmp_path):
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    (profiles / "wright.html").write_text(
        'const DATA={"profile":{"athlete_id":"W1","name":"WRIGHT Campbell","nationality":"USA","bio":{"GenderId":"M"}}};\n'
        "const p=DATA.profile;",
        encoding="utf-8",
    )
    (tmp_path / "unpublished.html").write_text(
        'const DATA={"profile":{"athlete_id":"X","name":"X"}};\nconst p=DATA.profile;',
        encoding="utf-8",
    )

    athletes = ranking.cached_athletes(tmp_path)

    assert athletes == [{
        "athlete_id": "W1",
        "name": "WRIGHT Campbell",
        "nationality": "USA",
        "gender": "men",
        "url": "profiles/wright.html",
    }]


def test_ranking_demo_static_search_links_to_published_profiles(tmp_path):
    output = render_ranking_demo(
        {"season_id": "2627", "seasons": {}, "men": {}, "women": {}},
        [{
            "athlete_id": "W1",
            "name": "WRIGHT Campbell",
            "nationality": "USA",
            "gender": "men",
            "url": "profiles/wright.html",
        }],
        tmp_path / "rankings.html",
    )
    html = output.read_text(encoding="utf-8")

    assert "Search published athlete profiles" in html
    assert "link.href=item.url" in html
    assert "No published athlete profiles found" in html
    assert 'id="country"' in html
    assert 'id="age"' in html
    assert 'value="nations"' in html
    assert "const totals={}" in html
    assert "athleteName(item)" in html
