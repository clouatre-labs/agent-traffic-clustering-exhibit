"""
Ingest and checksum-pin both corpora, then derive per-agent records.

Corpora:
- Cloudflare Radar AI bot aggregates, via the public Radar API
  (/radar/ai/bots/summary/user_agent, /radar/ai/bots/timeseries_groups/user_agent).
  Auth token read from the CLOUDFLARE_API_TOKEN environment variable.
- Mintlify agent-traffic corpus, data/agents.json at a pinned commit.

Outputs:
- seal/pins.json               corpus pins and sha256 digests
- results/raw/radar_records.json
- results/raw/mintlify_records.json

Usage:
    uv run python scripts/ingest.py [--offline] [--pilot]

--offline re-derives records from artifacts already stored under results/raw/
(no network). --pilot keeps a small real slice and writes results/pilot/.
"""

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys
import urllib.request

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS_RAW = REPO_ROOT / "results" / "raw"
RESULTS_PILOT = REPO_ROOT / "results" / "pilot"
SEAL_DIR = REPO_ROOT / "seal"
SEAL_ARTIFACTS = SEAL_DIR / "artifacts"

MINTLIFY_REPO = "mintlify/agent-traffic"
MINTLIFY_COMMIT = "ee1bc00a8c11086c5ddd853f871b8434f8531d0c"
MINTLIFY_RAW_URL = (
    f"https://raw.githubusercontent.com/{MINTLIFY_REPO}/{MINTLIFY_COMMIT}/data/agents.json"
)

RADAR_BASE = "https://api.cloudflare.com/client/v4"
RADAR_SUMMARY_PATH = "/radar/ai/bots/summary/user_agent"
RADAR_TIMESERIES_PATH = "/radar/ai/bots/timeseries_groups/user_agent"
RADAR_DATE_RANGE = "28d"

SCHEMA_VERSION = "1.0.0"
PILOT_RECORDS_PER_CORPUS = 12

# Distinctive Accept strings documented by the Mintlify corpus mark the
# accept bit; vendor-identifying headers are the signature family and any
# vendor product header documented under an agent's headers.
VENDOR_HEADER_MARKERS = ("signature", "signature-agent", "signature-input", "x-")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def http_get(url, token=None):
    request = urllib.request.Request(url, headers={"User-Agent": "agent-traffic-clustering-exhibit/0.1.0"})
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def radar_headers():
    import os

    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not token:
        sys.exit("error: CLOUDFLARE_API_TOKEN is not set; the Radar API requires it")
    return token


def fetch_radar():
    token = radar_headers()
    params = f"dateRange={RADAR_DATE_RANGE}&format=json"
    summary = http_get(f"{RADAR_BASE}{RADAR_SUMMARY_PATH}?{params}&limit=50", token)
    timeseries = http_get(f"{RADAR_BASE}{RADAR_TIMESERIES_PATH}?{params}&limit=15", token)
    return summary, timeseries


def fetch_mintlify():
    return http_get(MINTLIFY_RAW_URL)


def mask_tokens(user_agent):
    """Lowercase, split into tokens, mask version numbers to <V>."""
    lowered = user_agent.lower()
    lowered = re.sub(r"\d+(\.\d+)+", "<V>", lowered)
    lowered = re.sub(r"\d+", "<V>", lowered)
    return re.findall(r"[a-z][a-z<>/_.-]*|<V>", lowered)


def token_bag(user_agents):
    bag = {}
    for ua in user_agents:
        for token in mask_tokens(ua):
            bag[token] = bag.get(token, 0) + 1
    return bag


def build_mintlify_records(agents_doc, sha):
    agents = json.loads(agents_doc)
    records = []
    for agent in agents:
        user_agents = list(agent.get("examples", []))
        ua_patterns = agent.get("userAgents", [])
        # Strip regex syntax from patterns to a representative literal token set.
        for pattern in ua_patterns:
            literal = re.sub(r"[^A-Za-z0-9 <>/_.-]+", " ", pattern).strip()
            if literal:
                user_agents.append(literal)
        doc = json.dumps(agent).lower()
        bag = token_bag(user_agents)
        if not bag:
            # Some agents document regex-only user agents; fall back to the
            # agent id so the token bag is never empty.
            bag = token_bag([agent["id"].replace("-", " ")])
        records.append(
            {
                "record_id": f"mintlify:{agent['id']}",
                "user_agent_token_bag": bag,
                "header_bits": {
                    "accept": '"accept"' in doc and agent.get("accept") is not None,
                    "accept_language": "accept-language" in doc,
                    "accept_encoding": "accept-encoding" in doc,
                    "connection": '"connection"' in doc,
                    "vendor_identifying": any(m in doc for m in VENDOR_HEADER_MARKERS),
                },
                "corpus_source_label": f"mintlify:agents.json@{MINTLIFY_COMMIT[:12]}",
                "operator_label": agent.get("operator", "unknown"),
                "cadence": None,
            }
        )
    envelope = {
        "schema_version": SCHEMA_VERSION,
        "corpus": "mintlify",
        "source": {
            "url": MINTLIFY_RAW_URL,
            "retrieved": datetime.date.today().isoformat(),
            "sha256": sha,
        },
        "records": records,
    }
    return envelope


def radar_weekly_series(timeseries_doc):
    """Map each user agent to weekly aggregated request weights.

    The timeseries_groups response is a flat map of user agent to hourly
    values plus a "timestamps" array; aggregate the hourly values into
    7-day (Radar week) sums.
    """
    result = timeseries_doc.get("result", {})
    series = result.get("serie_0", {})
    timestamps = series.get("timestamps", [])
    if not timestamps:
        return {}
    out = {}
    for ua, values in series.items():
        if ua == "timestamps":
            continue
        weekly = []
        chunk = []
        for value in values:
            chunk.append(float(value))
            if len(chunk) == 7 * 24:
                weekly.append(sum(chunk))
                chunk = []
        if chunk:
            weekly.append(sum(chunk))
        out[ua] = weekly
    return out


def build_radar_records(summary_doc, timeseries_doc, sha):
    summary = summary_doc.get("result", {}).get("summary_0", {})
    weekly = radar_weekly_series(timeseries_doc)
    records = []
    for ua, weight in summary.items():
        if ua == "other":
            continue
        cadence = None
        values = weekly.get(ua)
        if values:
            per_day = sorted(v / 7.0 for v in values)
            n = len(per_day)

            def quantile(q):
                if n == 1:
                    return per_day[0]
                idx = q * (n - 1)
                low = int(idx)
                high = min(low + 1, n - 1)
                frac = idx - low
                return per_day[low] + (per_day[high] - per_day[low]) * frac

            cadence = {
                "records_per_day_p50": quantile(0.50),
                "records_per_day_p90": quantile(0.90),
                "records_per_day_p99": quantile(0.99),
            }
        records.append(
            {
                "record_id": f"radar:{ua.lower().replace(' ', '-')}",
                "user_agent_token_bag": token_bag([ua]),
                "header_bits": {
                    "accept": False,
                    "accept_language": False,
                    "accept_encoding": False,
                    "connection": False,
                    "vendor_identifying": False,
                },
                "corpus_source_label": f"radar:ai-bots-summary-user-agent@{RADAR_DATE_RANGE}",
                "operator_label": ua,
                "cadence": cadence,
            }
        )
    envelope = {
        "schema_version": SCHEMA_VERSION,
        "corpus": "radar",
        "source": {
            "url": f"{RADAR_BASE}{RADAR_SUMMARY_PATH}",
            "retrieved": datetime.date.today().isoformat(),
            "sha256": sha,
        },
        "records": records,
    }
    return envelope


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, allow_nan=False)
        handle.write("\n")


def take_pilot(envelope):
    pilot = dict(envelope)
    records = envelope["records"]
    # Deterministic even spread over the corpus slice.
    k = min(PILOT_RECORDS_PER_CORPUS, len(records))
    step = max(1, len(records) // k)
    pilot["records"] = records[::step][:k]
    return pilot


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="re-derive from stored artifacts only")
    parser.add_argument("--pilot", action="store_true", help="also write a small pilot slice to results/pilot/")
    args = parser.parse_args(argv)

    RESULTS_RAW.mkdir(parents=True, exist_ok=True)
    SEAL_DIR.mkdir(parents=True, exist_ok=True)

    mintlify_sha = None
    radar_sha = None
    if args.offline:
        mintlify_path = SEAL_ARTIFACTS / "mintlify_agents.json"
        radar_summary_path = SEAL_ARTIFACTS / "radar_summary.json"
        radar_ts_path = SEAL_ARTIFACTS / "radar_timeseries.json"
        mintlify_doc = mintlify_path.read_bytes()
        radar_summary_doc = radar_summary_path.read_bytes()
        radar_ts_doc = radar_ts_path.read_bytes()
    else:
        mintlify_doc = fetch_mintlify()
        radar_summary_doc, radar_ts_doc = fetch_radar()
        mintlify_sha = sha256_bytes(mintlify_doc)
        radar_sha = sha256_bytes(radar_summary_doc)
        SEAL_ARTIFACTS.mkdir(parents=True, exist_ok=True)
        (SEAL_ARTIFACTS / "mintlify_agents.json").write_bytes(mintlify_doc)
        (SEAL_ARTIFACTS / "radar_summary.json").write_bytes(radar_summary_doc)
        (SEAL_ARTIFACTS / "radar_timeseries.json").write_bytes(radar_ts_doc)

    if mintlify_sha is None:
        mintlify_sha = sha256_bytes(mintlify_doc)
    if radar_sha is None:
        radar_sha = sha256_bytes(radar_summary_doc)

    pins = {
        "radar": {
            "endpoint": f"{RADAR_BASE}{RADAR_SUMMARY_PATH}",
            "params": f"dateRange={RADAR_DATE_RANGE}&format=json&limit=50",
            "retrieved": datetime.date.today().isoformat(),
            "sha256": radar_sha,
        },
        "mintlify": {
            "repo": MINTLIFY_REPO,
            "commit": MINTLIFY_COMMIT,
            "file": "data/agents.json",
            "sha256": mintlify_sha,
            "retrieved": datetime.date.today().isoformat(),
        },
    }
    write_json(SEAL_DIR / "pins.json", pins)

    mintlify_records = build_mintlify_records(mintlify_doc, mintlify_sha)
    radar_records = build_radar_records(
        json.loads(radar_summary_doc), json.loads(radar_ts_doc), radar_sha
    )
    write_json(RESULTS_RAW / "mintlify_records.json", mintlify_records)
    write_json(RESULTS_RAW / "radar_records.json", radar_records)

    if args.pilot:
        RESULTS_PILOT.mkdir(parents=True, exist_ok=True)
        write_json(RESULTS_PILOT / "mintlify_records.json", take_pilot(mintlify_records))
        write_json(RESULTS_PILOT / "radar_records.json", take_pilot(radar_records))

    print(
        f"ingest: radar={len(radar_records['records'])} records, "
        f"mintlify={len(mintlify_records['records'])} records; pins written to seal/pins.json"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
