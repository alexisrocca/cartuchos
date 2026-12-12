from cartridges import library

from conftest import make_game


def names(games):
    return [game.name for game in games]


def test_sort_by_name_ignores_case_and_the():
    games = [make_game(name="zelda"), make_game(name="The Avalanche"), make_game(name="Braid")]
    assert names(library.sort_games(games, "a-z")) == ["The Avalanche", "Braid", "zelda"]
    assert names(library.sort_games(games, "z-a")) == ["zelda", "Braid", "The Avalanche"]


def test_sort_by_date_breaks_ties_by_name():
    games = [make_game(name="B", added=1), make_game(name="A", added=1), make_game(name="C", added=5)]
    assert names(library.sort_games(games, "newest")) == ["C", "A", "B"]
    assert names(library.sort_games(games, "oldest")) == ["A", "B", "C"]


def test_last_played_first():
    games = [make_game(name="Old", last_played=10), make_game(name="Never"),
             make_game(name="New", last_played=20)]
    assert names(library.sort_games(games, "last_played")) == ["New", "Old", "Never"]


def test_shelf_leaves_out_removed_blacklisted_and_other_shelf():
    shown = make_game(name="Shown")
    hidden = make_game(name="Hidden", hidden=True)
    games = [shown, hidden, make_game(name="Removed", removed=True),
             make_game(name="Blacklisted", blacklisted=True)]
    assert library.shelf(games, hidden=False) == [shown]
    assert library.shelf(games, hidden=True) == [hidden]


def test_query_searches_name_and_developer_within_a_source():
    games = [make_game(name="Hades", developer="Supergiant", source="steam"),
             make_game(name="Bastion", developer="Supergiant", source="heroic_epic"),
             make_game(name="Celeste", source="steam")]
    found = library.query(games, hidden=False, text="SUPERGIANT", source="heroic", sort="a-z")
    assert names(found) == ["Bastion"]
    assert names(library.query(games, hidden=False, text="", source="all", sort="a-z")) == [
        "Bastion", "Celeste", "Hades"]


def test_sources_by_size():
    games = [make_game(source="steam"), make_game(source="heroic_epic"),
             make_game(source="heroic_gog"), make_game(source="lutris")]
    assert library.sources_by_size(games) == ["heroic", "lutris", "steam"]


def test_relative_date_counts_calendar_days():
    from datetime import date, datetime

    from cartridges.utils.relative_date import relative_date

    today = date(2026, 12, 10)
    last_night = datetime(2026, 12, 9, 23, 30).timestamp()  # less than 24 hours before the morning
    assert relative_date(int(last_night), today) == "Yesterday"
    assert relative_date(int(datetime(2026, 12, 10, 0, 5).timestamp()), today) == "Today"
