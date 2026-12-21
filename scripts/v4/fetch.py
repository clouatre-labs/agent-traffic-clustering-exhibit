"""
v4 fetch: the /radar/bots catalog dump, four timeseries trees, and the pinned
ai-robots.txt corpus, verified offline.

Usage:
    uv run python -m scripts.v4.fetch --verify   (default; offline)
    uv run python -m scripts.v4.fetch --fetch    (one-time; needs CLOUDFLARE_API_TOKEN
                                                 and a clean worktree at the frozen commit)

--fetch writes data/v4/*.json (API responses as returned, each beside a sibling
request block) and data/v4/pins.json per PROTOCOL_v4.md Section 2. CI never
fetches; CI verifies offline.

Per the live validation recorded in the protocol, server-side /radar/bots query
filters are accepted but silently ignored; this module therefore never sends a
filter parameter and always pulls one limit=5000 dump for client-side filtering.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys

from scripts.v2.ingest import (
    EXPECTED_WEEKS,
    FIRST_WEEK,
    REPO_ROOT,
    parse_ts,
)

DATA_DIR = REPO_ROOT / "data" / "v4"
PINS_PATH = DATA_DIR / "pins.json"

API_BASE = "https://api.cloudflare.com/client/v4"
CATALOG_ENDPOINT = f"{API_BASE}/radar/bots"
CATALOG_DETAIL_ENDPOINT = f"{API_BASE}/radar/bots/{{slug}}"
# Frozen endpoint trees (PROTOCOL_v4.md Section 2). The deprecated lowercase
# .../timeseries_groups/user_agent path and the botKind filter never appear here.
TIMESERIES_ENDPOINTS = {
    "BOT": f"{API_BASE}/radar/bots/timeseries_groups/BOT",
    "BOT_OPERATOR": f"{API_BASE}/radar/bots/timeseries_groups/BOT_OPERATOR",
    "BOT_OPERATOR_VERIFIED": (f"{API_BASE}/radar/bots/timeseries_groups/BOT_OPERATOR"),
    "USER_AGENT": f"{API_BASE}/radar/ai/bots/timeseries_groups/USER_AGENT",
    "CRAWL_PURPOSE": f"{API_BASE}/radar/ai/bots/timeseries_groups/CRAWL_PURPOSE",
}
REFER_RATIO_ENDPOINT = f"{API_BASE}/radar/bots/crawlers/summary/CRAWL_REFER_RATIO"
RADAR_PARAMS = {
    "aggInterval": "1w",
    "dateEnd": "2026-12-07T00:00:00Z",
    "dateStart": "2025-12-22T00:00:00Z",
    "format": "json",
    "limitPerGroup": "100",
    "normalization": "PERCENTAGE",
}
VERIFIED_PARAMS = dict(RADAR_PARAMS, botVerificationStatus="VERIFIED")
# Live-verified constraint (code 2001): limit_per_group is incompatible with
# the CRAWL_PURPOSE dimension, so that one request omits it. Disclosed as a
# pre-seal protocol note in DEVIATIONS.md; the protocol's other params hold.
CRAWL_PURPOSE_PARAMS = {
    key: value for key, value in RADAR_PARAMS.items() if key != "limitPerGroup"
}
CATALOG_LIMIT = 5000
DETAIL_SAMPLE_SIZE = 5
AI_ROBOTS_BASE = "https://raw.githubusercontent.com/ai-robots-txt/ai.robots.txt"
AI_ROBOTS_COMMIT = "d63d4aa3ea10227f659b47ec11f51e14193571d7"
AI_ROBOTS_BLOBS = {
    "robots.json": "c0e46dc96b41318abb56858dec97711877dfed3d",
}
AI_ROBOTS_FILES = {
    "ai_robots_robots.json": "robots.json",
    "ai_robots_table.md": "table-of-bot-metrics.md",
}
# Deprecated surface, never sent; kept only so tests can assert its absence.
DEPRECATED_PATHS = ("/radar/ai/bots/timeseries_groups/user_agent",)
DEPRECATED_PARAMS = ("botKind", "category", "kind")
SERIES_FILES = {
    "BOT": "radar_timeseries_bot.json",
    "BOT_OPERATOR": "radar_timeseries_bot_operator.json",
    "BOT_OPERATOR_VERIFIED": "radar_timeseries_bot_operator_verified.json",
    "USER_AGENT": "radar_timeseries_user_agent.json",
    "CRAWL_PURPOSE": "radar_timeseries_crawl_purpose.json",
}
CATALOG_FILE = "radar_bots_catalog.json"
DETAIL_FILE = "radar_bots_detail.json"
REFER_RATIO_FILE = "radar_refer_ratio.json"


class FetchError(Exception):
    """The retrieval or the stored input does not match the frozen protocol."""


def sha256_bytes(payload):
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path):
    return sha256_bytes(path.read_bytes())


def fetch_commit():
    """Commit SHA of a clean worktree; the fetch refuses to run dirty."""
    if subprocess.run(["git", "-C", str(REPO_ROOT), "diff", "--quiet"]).returncode:
        raise FetchError("worktree is dirty; PROTOCOL_v4.md Section 2 forbids fetching")
    if subprocess.run(
        ["git", "-C", str(REPO_ROOT), "diff", "--cached", "--quiet"]
    ).returncode:
        raise FetchError("index is staged; PROTOCOL_v4.md Section 2 forbids fetching")
    if subprocess.run(["git", "-C", str(REPO_ROOT), "status", "--porcelain"]).stdout:
        raise FetchError("worktree has untracked or modified files; fetch refused")
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def parse_catalog(document):
    """Bot records from result.bots; result.bot / serie_0-style keys are errors."""
    result = document.get("response", {}).get("result")
    if not isinstance(result, dict) or "bots" not in result:
        raise FetchError("catalog envelope lacks result.bots")
    for typo in ("bot", "serie_0", "series_0", "summary_0"):
        if typo in result:
            raise FetchError(f"catalog envelope carries timeseries-style key {typo!r}")
    return result["bots"]


def parse_single_bot(document):
    """The result.bot record with its documentation and operator website URLs."""
    result = document.get("response", {}).get("result")
    if not isinstance(result, dict) or "bot" not in result:
        raise FetchError("detail envelope lacks result.bot")
    bot = result["bot"]
    return {
        "slug": bot.get("slug"),
        "documentationUrl": bot.get("documentationUrl"),
        "operatorWebsiteUrl": bot.get("operatorWebsiteUrl"),
    }


def parse_timeseries(document):
    """Raw serie_0 mapping (group -> per-bucket values), timestamps excluded."""
    result = document.get("response", {}).get("result")
    if not isinstance(result, dict) or "serie_0" not in result:
        raise FetchError("timeseries envelope lacks result.serie_0")
    if "series_0" in result:
        raise FetchError("timeseries envelope carries the series_0 typo key")
    serie = result["serie_0"]
    return {name: values for name, values in serie.items() if name != "timestamps"}


def parse_summary(document):
    """The result.summary_0 map (for example the refer-ratio map by operator)."""
    result = document.get("response", {}).get("result")
    if not isinstance(result, dict) or "summary_0" not in result:
        raise FetchError("summary envelope lacks result.summary_0")
    return result["summary_0"]


def filter_weeks(serie, date_end):
    """Frozen 51-week window per the load_radar_weeks rule structure.

    Raw window responses legitimately carry 52 timestamps; any bucket whose
    week starts after date_end is dropped so exactly the 51 complete weeks
    starting 2025-12-22T00:00:00Z remain (live-verified: the frozen window
    returns 51 raw timestamps, all kept).
    """
    timestamps = serie["timestamps"]
    keep = [i for i, ts in enumerate(timestamps) if parse_ts(ts) <= parse_ts(date_end)]
    weeks = [timestamps[i] for i in keep]
    if len(weeks) != EXPECTED_WEEKS or weeks[0] != FIRST_WEEK:
        raise FetchError(f"expected {EXPECTED_WEEKS} weeks from {FIRST_WEEK}")
    series = {}
    for name, values in serie.items():
        if name == "timestamps":
            continue
        if len(values) != len(timestamps):
            raise FetchError(f"series {name!r} length differs from timestamps")
        series[name] = [float(values[i]) for i in keep]
    return {"weeks": weeks, "series": series}


def client_side_filters(
    bots,
    operator=None,
    access_level=None,
    content_use=None,
    name=None,
    slug=None,
    categories=(),
):
    """Replicate the silently-ignored server-side filters on the full dump.

    Equality on operator/accessLevel/contentUse/slug, substring on name,
    membership on the categories array. Pure function of the stored dump.
    """
    selected = []
    for bot in bots:
        if operator is not None and bot.get("operator") != operator:
            continue
        if access_level is not None and bot.get("accessLevel") != access_level:
            continue
        if content_use is not None and bot.get("contentUse") != content_use:
            continue
        if slug is not None and bot.get("slug") != slug:
            continue
        if name is not None and name.lower() not in (bot.get("name") or "").lower():
            continue
        if categories and not set(categories) <= set(bot.get("categories") or []):
            continue
        selected.append(bot)
    return selected


def _get_json(url, token):
    import urllib.request

    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def _get_bytes(url):
    import urllib.request

    with urllib.request.urlopen(url, timeout=120) as response:
        return response.read()


def _document(endpoint, params, response, commit, fetched_at):
    return {
        "request": {
            "api": API_BASE,
            "endpoint": endpoint,
            "params": params,
            "fetched_at": fetched_at,
            "fetch_commit": commit,
        },
        "response": response,
    }


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii")


def fetch():
    import datetime
    import urllib.parse

    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        sys.exit("error: CLOUDFLARE_API_TOKEN is not set; the Radar API requires it")
    commit = fetch_commit()
    fetched_at = (
        datetime.datetime.now(datetime.UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )
    pins, weeks_kept = {}, {}
    documents = {}

    catalog_response = _get_json(f"{CATALOG_ENDPOINT}?limit={CATALOG_LIMIT}", token)
    if catalog_response.get("success") is not True:
        raise FetchError(
            f"catalog request did not succeed: {catalog_response.get('errors')}"
        )
    catalog = _document(
        CATALOG_ENDPOINT,
        {"limit": str(CATALOG_LIMIT)},
        catalog_response,
        commit,
        fetched_at,
    )
    documents[CATALOG_FILE] = catalog

    bots = parse_catalog(catalog)
    slugs = sorted(bot["slug"] for bot in bots)[:DETAIL_SAMPLE_SIZE]
    detail = [
        _get_json(CATALOG_DETAIL_ENDPOINT.format(slug=slug), token) for slug in slugs
    ]
    documents[DETAIL_FILE] = {
        "request": {
            "api": API_BASE,
            "endpoint": CATALOG_DETAIL_ENDPOINT,
            "params": {"slugs": slugs},
            "fetched_at": fetched_at,
            "fetch_commit": commit,
        },
        "response": detail,
    }

    for name, endpoint in TIMESERIES_ENDPOINTS.items():
        if name == "BOT_OPERATOR_VERIFIED":
            params = VERIFIED_PARAMS
        elif name == "CRAWL_PURPOSE":
            params = CRAWL_PURPOSE_PARAMS
        else:
            params = RADAR_PARAMS
        response = _get_json(f"{endpoint}?{urllib.parse.urlencode(params)}", token)
        if response.get("success") is not True:
            raise FetchError(
                f"{name} timeseries did not succeed: {response.get('errors')}"
            )
        document = _document(endpoint, params, response, commit, fetched_at)
        documents[SERIES_FILES[name]] = document
        serie = response["result"]["serie_0"]
        meta = response["result"]["meta"]
        weeks_kept[name] = {
            "lastUpdated": meta["lastUpdated"],
            "series_count": len(parse_timeseries(document)),
            "weeks_kept": len(filter_weeks(serie, params["dateEnd"])["weeks"]),
        }

    refer = _get_json(f"{REFER_RATIO_ENDPOINT}?dateRange=7d", token)
    if refer.get("success") is not True:
        raise FetchError(f"refer ratio did not succeed: {refer.get('errors')}")
    documents[REFER_RATIO_FILE] = _document(
        REFER_RATIO_ENDPOINT, {"dateRange": "7d"}, refer, commit, fetched_at
    )

    for local, remote in AI_ROBOTS_FILES.items():
        payload = _get_bytes(f"{AI_ROBOTS_BASE}/{AI_ROBOTS_COMMIT}/{remote}")
        path = DATA_DIR / local
        # Verbatim bytes: the sha256 pin covers the upstream file as published,
        # including any non-ASCII characters it contains; only authored JSON in
        # this repo is guaranteed ASCII (json.dumps ensure_ascii default).
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        pins[local] = {
            "blob": AI_ROBOTS_BLOBS.get(remote),
            "commit": AI_ROBOTS_COMMIT,
            "path": path.relative_to(REPO_ROOT).as_posix(),
            "remote": remote,
            "sha256": sha256_file(path),
        }

    for name, document in documents.items():
        path = DATA_DIR / name
        _write(path, json.dumps(document, sort_keys=True, indent=2) + "\n")
        entry = {
            "endpoint": document["request"]["endpoint"],
            "fetched_at": fetched_at,
            "fetch_commit": commit,
            "params": document["request"]["params"],
            "path": path.relative_to(REPO_ROOT).as_posix(),
            "sha256": sha256_file(path),
        }
        if name in SERIES_FILES.values():
            series_name = next(n for n, f in SERIES_FILES.items() if f == name)
            entry.update(weeks_kept[series_name])
        elif name == CATALOG_FILE:
            entry["bot_count"] = len(parse_catalog(document))
        pins[name] = entry

    _write(PINS_PATH, json.dumps(pins, sort_keys=True, indent=2) + "\n")
    print(f"wrote {len(pins) - 1} artifacts and {PINS_PATH.relative_to(REPO_ROOT)}")


def verify():
    """Offline: every pin matches the stored bytes and the frozen request spec."""
    if not PINS_PATH.is_file():
        raise FetchError("data/v4/pins.json is missing; nothing to verify")
    pins = json.loads(PINS_PATH.read_text("ascii"))
    expected = {
        CATALOG_FILE,
        DETAIL_FILE,
        REFER_RATIO_FILE,
        *AI_ROBOTS_FILES,
        *SERIES_FILES.values(),
    }
    if set(pins) != expected:
        raise FetchError(f"pins cover {sorted(pins)}, expected {sorted(expected)}")
    for name, pin in pins.items():
        path = DATA_DIR / name
        if not path.is_file():
            raise FetchError(f"stored artifact {name} is missing")
        if pin["sha256"] != sha256_file(path):
            raise FetchError(f"sha256 mismatch for {name}")
        if name in AI_ROBOTS_FILES:
            if pin["commit"] != AI_ROBOTS_COMMIT:
                raise FetchError(f"{name} pin differs from the frozen ai-robots commit")
            continue
        if pin["fetch_commit"] != pins[CATALOG_FILE]["fetch_commit"]:
            raise FetchError(f"{name} was fetched at a different commit")
    for name in SERIES_FILES.values():
        document = json.loads((DATA_DIR / name).read_text("ascii"))
        params = document["request"]["params"]
        endpoint = document["request"]["endpoint"]
        if params.get("botVerificationStatus") == "VERIFIED":
            expected_params = VERIFIED_PARAMS
        elif endpoint == TIMESERIES_ENDPOINTS["CRAWL_PURPOSE"]:
            expected_params = CRAWL_PURPOSE_PARAMS
        else:
            expected_params = RADAR_PARAMS
        if params != expected_params:
            raise FetchError(f"{name} request params differ from the frozen spec")
        kept = filter_weeks(
            document["response"]["result"]["serie_0"], params["dateEnd"]
        )
        if len(kept["weeks"]) != EXPECTED_WEEKS or kept["weeks"][0] != FIRST_WEEK:
            raise FetchError(f"{name} is not the frozen {EXPECTED_WEEKS}-week window")
        if pins[name]["weeks_kept"] != len(kept["weeks"]):
            raise FetchError(
                f"{name} pinned weeks_kept differs from the stored response"
            )
    catalog = json.loads((DATA_DIR / CATALOG_FILE).read_text("ascii"))
    if pins[CATALOG_FILE]["bot_count"] != len(parse_catalog(catalog)):
        raise FetchError("pinned bot_count differs from the stored catalog")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fetch", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        try:
            fetch()
        except FetchError as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        return 0
    try:
        verify()
    except FetchError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"ok: {PINS_PATH.relative_to(REPO_ROOT)} matches the stored v4 retrieval")
    return 0


if __name__ == "__main__":
    sys.exit(main())
