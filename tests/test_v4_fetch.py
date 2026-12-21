"""v4 fetch tests on fixtures only; no network access."""

import datetime

import pytest

from scripts.v4 import fetch


def weekly_timestamps(count):
    start = datetime.date(2025, 12, 22)
    return [
        f"{start + datetime.timedelta(weeks=index)}T00:00:00Z" for index in range(count)
    ]


def catalog_document(bots):
    return {"response": {"success": True, "errors": [], "result": {"bots": bots}}}


def timeseries_document(groups):
    return {
        "response": {
            "success": True,
            "errors": [],
            "result": {"meta": {}, "serie_0": {"timestamps": [], **groups}},
        }
    }


def test_parse_catalog_happy_path_and_count():
    # Arrange
    document = catalog_document([{"slug": "a"}, {"slug": "b"}, {"slug": "c"}])

    # Act
    bots = fetch.parse_catalog(document)

    # Assert
    assert bots == [{"slug": "a"}, {"slug": "b"}, {"slug": "c"}]
    assert len(bots) == 3


def test_parse_catalog_rejects_missing_key_and_series_0_typo():
    # Arrange
    missing = {"response": {"result": {}}}
    typo = {"response": {"result": {"bots": [], "series_0": {}}}}

    # Act / Assert
    with pytest.raises(fetch.FetchError, match="result.bots"):
        fetch.parse_catalog(missing)
    with pytest.raises(fetch.FetchError, match="series_0"):
        fetch.parse_catalog(typo)


def test_parse_single_bot_happy_path():
    # Arrange
    document = {
        "response": {
            "result": {
                "bot": {
                    "slug": "gptbot",
                    "documentationUrl": "https://example.com/docs",
                    "operatorWebsiteUrl": "https://example.com",
                }
            }
        }
    }

    # Act
    bot = fetch.parse_single_bot(document)

    # Assert
    assert bot["slug"] == "gptbot"
    assert bot["documentationUrl"] == "https://example.com/docs"
    assert bot["operatorWebsiteUrl"] == "https://example.com"


def test_parse_timeseries_happy_path_and_rejects_series_0_typo():
    # Arrange
    document = timeseries_document({"GPTBot": ["1.0", "2.0"]})

    # Act
    serie = fetch.parse_timeseries(document)

    # Assert
    assert serie == {"GPTBot": ["1.0", "2.0"]}

    # Act / Assert
    with pytest.raises(fetch.FetchError, match="series_0"):
        fetch.parse_timeseries(
            {"response": {"result": {"serie_0": {}, "series_0": {}}}}
        )
    with pytest.raises(fetch.FetchError, match="serie_0"):
        fetch.parse_timeseries({"response": {"result": {"series_0": {}}}})


def test_filter_weeks_reduces_52_raw_timestamps_to_51():
    # Arrange: the raw window legitimately carries 52 timestamps; the last
    # bucket's week ends after dateEnd and is dropped by the load_radar_weeks rule.
    timestamps = weekly_timestamps(52)
    values = [str(float(index)) for index in range(52)]
    serie = {"timestamps": timestamps, "GPTBot": values}

    # Act
    kept = fetch.filter_weeks(serie, fetch.RADAR_PARAMS["dateEnd"])

    # Assert
    assert len(timestamps) == 52
    assert len(kept["weeks"]) == fetch.EXPECTED_WEEKS
    assert kept["weeks"][0] == fetch.FIRST_WEEK
    assert kept["series"]["GPTBot"] == [float(value) for value in values[:51]]


def test_module_constants_avoid_deprecated_paths_and_params():
    # Arrange
    surface = repr(fetch.TIMESERIES_ENDPOINTS) + repr(fetch.DEPRECATED_PARAMS)

    # Act / Assert
    for deprecated in fetch.DEPRECATED_PATHS:
        assert deprecated not in repr(fetch.TIMESERIES_ENDPOINTS)
        assert deprecated in fetch.DEPRECATED_PATHS
    for param in fetch.DEPRECATED_PARAMS:
        assert param not in repr(fetch.RADAR_PARAMS)
        assert param not in repr(fetch.VERIFIED_PARAMS)
    assert "timeseries_groups/USER_AGENT" in surface
    assert "timeseries_groups/user_agent" not in repr(fetch.TIMESERIES_ENDPOINTS)


def test_client_side_filters_replicate_ignored_server_side_filters():
    # Arrange
    bots = [
        {
            "operator": "OpenAI",
            "accessLevel": "DIRECT",
            "contentUse": "reference",
            "name": "GPTBot",
            "slug": "gptbot",
            "categories": ["TRAINING"],
        },
        {
            "operator": "Anthropic",
            "accessLevel": "INTERMEDIARY",
            "contentUse": None,
            "name": "ClaudeBot",
            "slug": "claudebot",
            "categories": ["SEARCH"],
        },
    ]

    # Act
    by_operator = fetch.client_side_filters(bots, operator="OpenAI")
    by_level = fetch.client_side_filters(bots, access_level="INTERMEDIARY")
    by_use = fetch.client_side_filters(bots, content_use="reference")
    by_name = fetch.client_side_filters(bots, name="claude")
    by_slug = fetch.client_side_filters(bots, slug="gptbot")
    by_categories = fetch.client_side_filters(bots, categories=("SEARCH",))
    combined = fetch.client_side_filters(bots, operator="OpenAI", slug="claudebot")

    # Assert
    assert [bot["slug"] for bot in by_operator] == ["gptbot"]
    assert [bot["slug"] for bot in by_level] == ["claudebot"]
    assert [bot["slug"] for bot in by_use] == ["gptbot"]
    # content_use=None is the no-filter call, mirroring the silently-ignored
    # server-side behavior; only an explicit value filters.
    assert fetch.client_side_filters(bots, content_use=None) == bots
    assert [bot["slug"] for bot in by_name] == ["claudebot"]
    assert [bot["slug"] for bot in by_slug] == ["gptbot"]
    assert [bot["slug"] for bot in by_categories] == ["claudebot"]
    assert combined == []


def test_crawl_purpose_params_omit_limit_per_group_only():
    # Arrange / Act
    params = fetch.CRAWL_PURPOSE_PARAMS

    # Assert
    assert "limitPerGroup" not in params
    assert "limitPerGroup" in fetch.RADAR_PARAMS
    assert {
        key: value
        for key, value in fetch.RADAR_PARAMS.items()
        if key != "limitPerGroup"
    } == params
