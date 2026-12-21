import json

"""v4 analysis tests on synthetic fixtures only; no real data is analysed."""

from scripts.v4 import analyze, fetch


def test_normalize_operator_is_deterministic_and_handles_nulls():
    # Arrange
    samples = ["Alpha Labs", "Alpha--Labs!", "  Alpha Labs  ", None, ""]

    # Act
    normalized = [analyze.normalize_operator(sample) for sample in samples]

    # Assert
    assert normalized == ["alpha_labs", "alpha_labs", "alpha_labs", "", ""]
    assert analyze.normalize_operator("Alpha Labs") == analyze.normalize_operator(
        "Alpha--Labs!"
    )


def test_dedup_ua_counts_collisions_by_unique_token_sets():
    # Arrange: three bots share one token set; the rest carry distinct sets.
    bots = [
        {"slug": "a", "userAgentPatterns": ["Mozilla/5.0 compatible GPTBot/1"]},
        {"slug": "b", "userAgentPatterns": ["Mozilla/5.0 compatible GPTBot/2"]},
        {"slug": "c", "userAgentPatterns": ["Mozilla/5.0 compatible GPTBot/3"]},
        {"slug": "d", "userAgentPatterns": ["ClaudeBot unique pattern"]},
        {"slug": "e", "userAgentPatterns": []},
    ]

    # Act
    report = analyze.dedup_ua(bots)

    # Assert: 2 unique token sets; 1 colliding set covering 3 records; the
    # collision is counted once per unique token set, not per record.
    assert report["total_records"] == 5
    assert report["unique_token_sets"] == 2
    assert report["colliding_token_sets"] == 1
    assert report["colliding_records"] == 3
    assert report["largest_collision_records"] == 3


def test_select_arm_records_excludes_null_operator_and_undersized_classes():
    # Arrange
    bots = analyze.synthetic_catalog()

    # Act
    records, labels = analyze.select_arm_records(bots)

    # Assert: the null-operator bot and singleton classes drop; both remaining
    # operator classes reach the frozen minimum class size.
    assert "bot-n0" not in {bot["slug"] for bot in records}
    assert set(labels) == {"alpha_labs", "beta_inc"}
    assert len(labels) == 8


def test_rederive_continuity_flags_tampered_baseline_and_passes_committed(tmp_path):
    # Arrange: committed and derived bytes, identical except one flipped value.
    intact = analyze._diff_entry(b'{"ari": 0.1845}', b'{"ari": 0.1845}')
    tampered = analyze._diff_entry(b'{"ari": 0.1845}', b'{"ari": 0.9999}')

    # Act / Assert: byte-for-byte comparison passes the committed baseline and
    # flags the tampered re-derivation with both digests disclosed.
    assert intact["match"] is True
    assert tampered["match"] is False
    assert tampered["committed_sha256"] != tampered["derived_sha256"]
    assert intact["committed_sha256"] == intact["derived_sha256"]


def test_analyze_endpoints_on_synthetic_fixtures():
    # Arrange
    bots = analyze.synthetic_catalog()
    weeks = {
        "USER_AGENT": analyze.synthetic_weeks(),
        "CRAWL_PURPOSE": analyze.synthetic_weeks(seed=1),
    }
    files = {"f": analyze._diff_entry(b"x", b"x")}
    continuity = {
        "v2": {"files": dict(files), "v2_seal_verify": "ok"},
        "v3": {"files": dict(files), "v3_seal_verify": "ok"},
    }

    # Act
    e = analyze.analyze(
        bots,
        weeks,
        analyze.synthetic_corpus(),
        continuity,
        {"fetched_at": "1970-01-01T00:00:00Z", "ratios": {"o": "1.0"}},
    )

    # Assert: Track B absent, collisions reported, nulls retained, drift frozen.
    # Version masking collapses the alpha/beta unique patterns into two extra
    # colliding token sets: the shared template set plus alpha and beta sets.
    assert e["track_b"].startswith("out of scope")
    assert e["collisions"]["colliding_token_sets"] == 3
    assert e["collisions"]["colliding_records"] == 8
    assert e["collisions"]["unique_token_sets"] == 4
    assert e["metadata"]["content_use"].get("None") == 1
    assert e["ai_robots_arm"]["fallback"] == "descriptive"
    assert sorted(e["primary"]) == ["identity_stripped", "names_included"]
    for drift in e["drift"].values():
        assert drift["backtest"]["threshold_pp"] == analyze.DRIFT_THRESHOLD_PP


def test_real_ai_robots_corpus_entries_are_dicts():
    # Arrange: the committed robots.json snapshot is a dict keyed by bot name.
    # Act
    corpus = list(
        json.loads(
            (fetch.DATA_DIR / "ai_robots_robots.json").read_text("utf-8")
        ).values()
    )

    # Assert: the ai-robots arm iterates entries expecting .get("operator").
    assert corpus
    assert all(isinstance(entry, dict) and "operator" in entry for entry in corpus)
