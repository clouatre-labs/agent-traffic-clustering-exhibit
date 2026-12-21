"""Deviation diagnostic D1 (read-only): v1 co-primary under the declared allowlist rule.

seal/seal.json declares allowlist_source = "top-5 by request share in
seal/artifacts/radar_summary.json". This script derives that top-5 from the
pinned summary artifact and prints the weekly outside-allowlist share for both
the sealed allowlist and the declared-rule allowlist, using the same weekly
aggregation as scripts/analyze.py co_primary (sum of hourly PERCENTAGE shares
per 168-hour chunk). It reads committed artifacts only, writes nothing, and
performs no clustering and no label-agreement computation. It is a labeled
deviation diagnostic, not a sealed endpoint.

Usage: uv run python scripts/diagnostics/v1_declared_allowlist.py
"""

import json
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SEAL_DIR = REPO_ROOT / "seal"
HOURS_PER_WEEK = 7 * 24


def declared_top5(summary_doc):
    shares = {
        ua: float(v)
        for ua, v in summary_doc["result"]["summary_0"].items()
        if ua != "other"
    }
    return sorted(shares, key=lambda ua: shares[ua], reverse=True)[:5]


def weekly_outside(series, allowlist):
    n_hours = len(series["timestamps"])
    weekly = {
        ua: [
            sum(float(v) for v in values[s : s + HOURS_PER_WEEK])
            for s in range(0, n_hours, HOURS_PER_WEEK)
        ]
        for ua, values in series.items()
        if ua != "timestamps"
    }
    n_weeks = max(len(w) for w in weekly.values())
    out = []
    for w in range(n_weeks):
        total = sum(vals[w] for vals in weekly.values())
        outside = sum(vals[w] for ua, vals in weekly.items() if ua not in allowlist)
        out.append(outside / total)
    labels = [series["timestamps"][w * HOURS_PER_WEEK][:10] for w in range(n_weeks)]
    return labels, out


def main():
    seal = json.loads((SEAL_DIR / "seal.json").read_text(encoding="utf-8"))
    summary = json.loads((SEAL_DIR / "artifacts" / "radar_summary.json").read_bytes())
    series = json.loads(
        (SEAL_DIR / "artifacts" / "radar_timeseries.json").read_bytes()
    )["result"]["serie_0"]
    sealed = seal["allowlist_top5_user_agents"]
    declared = declared_top5(summary)
    print(f"sealed allowlist:   {', '.join(sealed)}")
    print(f"declared-rule top5: {', '.join(declared)}")
    labels, sealed_out = weekly_outside(series, set(sealed))
    _, declared_out = weekly_outside(series, set(declared))
    print("week_start  sealed_outside  declared_rule_outside")
    for label, s, d in zip(labels, sealed_out, declared_out):
        print(f"{label}  {s:.4f}          {d:.4f}")


if __name__ == "__main__":
    main()
