import json

from biathlon.api import BiathlonError
from biathlon.visualization import ranking, repository, server
from biathlon.visualization.ranking_html import render_ranking_demo


def test_official_failed_total_request_does_not_assign_alphabetic_ranks(monkeypatch):
    monkeypatch.setattr(ranking, "find_cup_id", lambda season, gender, level, cup_type: cup_type)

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

    assert "button.dataset.id=item.athlete_id" in html
    assert "data-id=\"${item.athlete_id}\"" not in html
    assert "gender=athlete.gender" in html
    assert "item[key+'_season']" in html
