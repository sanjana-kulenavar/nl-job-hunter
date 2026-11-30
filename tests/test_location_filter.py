from __future__ import annotations

from nl_job_hunter.filters.location import evaluate_location


def location(config, **kwargs):
    return evaluate_location(
        kwargs.pop("location", ""),
        company=kwargs.pop("company", "Acme"),
        config=config.locations,
        scoring=config.scoring,
        **kwargs,
    )


def test_primary_cities(config) -> None:
    for city in ("Utrecht", "Amsterdam", "Amsterdam, Netherlands"):
        match = location(config, location=city)
        assert match.allowed
        assert match.tier == "primary"


def test_commutable_city(config) -> None:
    match = location(config, location="Amersfoort, Netherlands")
    assert match.allowed
    assert match.tier == "commutable"


def test_lower_priority_city(config) -> None:
    match = location(config, location="Rotterdam, Netherlands")
    assert match.allowed
    assert match.tier == "lower"
    assert match.score < 100


def test_the_hague_alias(config) -> None:
    match = location(config, location="Den Haag")
    assert match.allowed
    assert match.tier == "lower"


def test_foreign_location_rejected(config) -> None:
    assert not location(config, location="Berlin, Germany").allowed
    assert not location(config, location="London, United Kingdom").allowed


def test_amsterdam_usa_rejected(config) -> None:
    assert not location(config, location="Amsterdam, New York, USA").allowed


def test_other_dutch_city_rejected(config) -> None:
    assert not location(config, location="Eindhoven, Netherlands").allowed


def test_unknown_location_rejected(config) -> None:
    assert not location(config, location="").allowed


def test_remote_from_unknown_employer_rejected(config) -> None:
    assert not location(config, location="Remote - Europe", remote=True).allowed


def test_remote_from_known_nl_employer_allowed(config) -> None:
    match = location(
        config, location="Remote - Europe", remote=True, company="Booking.com"
    )
    assert match.allowed
    assert match.tier == "remote_nl"


def test_metro_title_and_empty_location_allowed(config) -> None:
    match = location(config, location="", title="Data Analyst Utrecht")
    assert match.allowed
    assert match.tier == "primary"
