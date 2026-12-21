"""
v3 sealed analysis: implements PROTOCOL_v3.md exactly.

Usage:
    uv run python -m scripts.v3.analyze --sealed-run           (CI only, pinned platform)
    uv run python -m scripts.v3.analyze --synthetic-selftest   (synthetic fixtures only)

--sealed-run refuses to run unless both seals verify and the platform matches
seal/v3/seal.json (linux, aarch64, CPython 3.13). It re-derives the v2 sealed
outputs byte-for-byte (continuity), runs the retrospective drift backtest,
dates change points, runs the exploratory operator-vs-category test, and writes
results/v3/sealed/{endpoints.json,findings.md} and figures/v3/*.png.
"""

import argparse
import datetime
import hashlib
import io
import json
import pathlib
import sys
import tempfile

import numpy as np
from scipy import stats

from scripts.v2 import analyze as v2_analyze
from scripts.v2 import seal as v2_seal
from scripts.v2.ingest import EXPECTED_WEEKS, FIRST_WEEK, load_radar_weeks
from scripts.v2.ingest import verify as verify_v2_radar
from scripts.v3 import fetch
from scripts.v3.fetch import REPO_ROOT

SEALED_DIR = REPO_ROOT / "results" / "v3" / "sealed"
FIG_DIR = REPO_ROOT / "figures" / "v3"
FIG_LINK = "../../../figures/v3"
FIGURES = {"fig1": "fig1-radar-coverage-backtest.png"}
V2_FILES = (
    "results/v2/sealed/endpoints.json",
    "results/v2/sealed/findings.md",
    *(f"figures/v2/{name}" for name in sorted(v2_analyze.FIGURES.values())),
)
IN_SAMPLE_WEEKS = 13
QUARTER_ENDS = (13, 26, 39, 51)
DRIFT_THRESHOLD_PP = 5.0
EXPLORATORY_AGENTS = ("ClaudeBot", "Claude-SearchBot")
POLICY_EVENTS = (
    {"date": "2026-07-01", "label": "Content Independence Day categories"},
    {"date": "2026-09-15", "label": "Mixed-use crawler defaults effective"},
)
ALLOWLIST = ("Bingbot", "ClaudeBot", "GPTBot", "Googlebot", "Meta-ExternalAgent")
DPI = 150
COLORS = ("#0072B2", "#E69F00", "#009E73", "#D55E00")
CAVEATS = (
    "The drift backtest is retrospective over fixed historical data; v2 declared "
    "no drift rule, so no prospective sequential inference is possible.",
    "The operator-vs-category test is exploratory; its correlations are nominal, "
    "uncorrected, and computed on autocorrelated weekly shares.",
    "Policy-event alignment is descriptive only; no causal claim is made.",
    "Radar values are weekly percent shares of the AI-bot requests Cloudflare "
    "identifies, not volumes.",
    "Overlap-week divergences between the v3 retrieval and the v2 stored input "
    "reflect API-side revisions and qualify every v3 endpoint.",
    "The sealed run is authoritative only on the pinned Linux CI platform.",
)


def rnd(obj):
    """Round every float to 10 decimals, recursively."""
    return v2_analyze.rnd(obj)


def parse_ts(value):
    return datetime.datetime.fromisoformat(value)


def load_v3_radar():
    fetch.verify()
    document = json.loads(fetch.RADAR_PATH.read_text("ascii"))
    weeks = load_radar_weeks(document)
    if len(weeks["weeks"]) != EXPECTED_WEEKS or weeks["weeks"][0] != FIRST_WEEK:
        raise fetch.FetchError("v3 retrieval is not the frozen 51-week window")
    return weeks


def load_v2_radar():
    verify_v2_radar()
    document = json.loads(
        (REPO_ROOT / "data" / "v2" / "radar_user_agent_weekly.json").read_text("ascii")
    )
    return load_radar_weeks(document)


def backtest(coverage, threshold=DRIFT_THRESHOLD_PP, quarter_ends=QUARTER_ENDS):
    """Sequential drift rule of PROTOCOL_v3.md Section 3: trip/hold/re-baseline."""
    quarters = np.split(np.asarray(coverage, dtype=float), quarter_ends[:-1])
    means = [float(np.mean(quarter)) for quarter in quarters]
    boundaries, baseline = [], means[0]
    for index, mean in enumerate(means[1:]):
        drop = baseline - mean
        trip = drop >= threshold
        boundaries.append(
            {
                "baseline_mean": baseline,
                "boundary_week": quarter_ends[index] + 1,
                "decision": "TRIP" if trip else "HOLD",
                "drop_pp": drop,
                "quarter": index + 2,
                "quarter_mean": mean,
                "rebaselined": trip,
            }
        )
        if trip:
            baseline = mean
    return {
        "boundaries": boundaries,
        "final_baseline_mean": baseline,
        "quarters_mean": means,
        "threshold_pp": threshold,
        "total_drift_pp": means[0] - baseline,
    }


def date_change_points(radar, max_cps=3, min_segment=4):
    """v2 segmentation on the v3 long tail, dated, with descriptive alignment."""
    coverage = np.sum([radar["series"][name] for name in ALLOWLIST], axis=0)
    tail = 100.0 - coverage[IN_SAMPLE_WEEKS:]
    seg = v2_analyze.binary_segmentation(tail, min_size=min_segment, max_cps=max_cps)
    points = []
    for index in seg["change_points"]:
        start = parse_ts(radar["weeks"][IN_SAMPLE_WEEKS + index]).date()
        aligned = [
            event["label"]
            for event in POLICY_EVENTS
            if start
            <= datetime.date.fromisoformat(event["date"])
            <= start + datetime.timedelta(days=13)
        ]
        points.append(
            {"aligned_events": aligned, "start": start.isoformat(), "week": IN_SAMPLE_WEEKS + index + 1}
        )
    return {
        "change_points": points,
        "policy_events": [dict(event) for event in POLICY_EVENTS],
        "segmentation": {k: v for k, v in seg.items() if k != "change_points"},
    }


def operator_endpoints(radar):
    """Exploratory operator-vs-category endpoints of PROTOCOL_v3.md Section 5."""
    weeks = radar["weeks"]
    in_slice, out_slice = slice(0, IN_SAMPLE_WEEKS), slice(IN_SAMPLE_WEEKS, len(weeks))
    agents, series = {}, {}
    for name in EXPLORATORY_AGENTS:
        if name not in radar["series"]:
            raise fetch.FetchError(f"exploratory agent {name!r} missing from the v3 series")
        values = np.asarray(radar["series"][name], dtype=float)
        series[name] = values
        agents[name] = {
            "delta_out_minus_in": float(values[out_slice].mean() - values[in_slice].mean()),
            "mean_in_sample_weeks_1_13": float(values[in_slice].mean()),
            "mean_out_sample_weeks_14_51": float(values[out_slice].mean()),
        }
    pair = series[EXPLORATORY_AGENTS[0]] + series[EXPLORATORY_AGENTS[1]]
    churn = {name: np.diff(values) for name, values in series.items()}
    share_corr = stats.pearsonr(series[EXPLORATORY_AGENTS[0]], series[EXPLORATORY_AGENTS[1]])
    churn_corr = stats.pearsonr(churn[EXPLORATORY_AGENTS[0]], churn[EXPLORATORY_AGENTS[1]])
    spearman = stats.spearmanr(churn[EXPLORATORY_AGENTS[0]], churn[EXPLORATORY_AGENTS[1]])
    return {
        "agents": agents,
        "churn_pearson_r_nominal": float(churn_corr.statistic),
        "churn_pearson_p_nominal": float(churn_corr.pvalue),
        "churn_spearman_rho_nominal": float(spearman.statistic),
        "churn_spearman_p_nominal": float(spearman.pvalue),
        "label": "exploratory",
        "pair_total_mean_in_sample_weeks_1_13": float(pair[in_slice].mean()),
        "pair_total_mean_out_sample_weeks_14_51": float(pair[out_slice].mean()),
        "share_pearson_r_nominal": float(share_corr.statistic),
        "share_pearson_p_nominal": float(share_corr.pvalue),
    }


def compare_overlap(v3_radar, v2_radar):
    """Week-by-week comparison of the fresh retrieval against the v2 stored input."""
    v3_series, v2_series = v3_radar["series"], v2_radar["series"]
    common_agents = sorted(set(v3_series) & set(v2_series))
    added = sorted(set(v3_series) - set(v2_series))
    removed = sorted(set(v2_series) - set(v3_series))
    identical_pairs, changed_by_week = 0, {}
    v2_index = {week: i for i, week in enumerate(v2_radar["weeks"])}
    for agent in common_agents:
        for index, week in enumerate(v3_radar["weeks"]):
            if week not in v2_index:
                continue
            got = float(v3_series[agent][index])
            want = float(v2_series[agent][v2_index[week]])
            if round(got, 10) == round(want, 10):
                identical_pairs += 1
            else:
                entry = changed_by_week.setdefault(
                    week, {"changed_agents": 0, "max_abs_diff": 0.0}
                )
                entry["changed_agents"] += 1
                entry["max_abs_diff"] = max(entry["max_abs_diff"], abs(got - want))
    return {
        "added_agents": added,
        "changed_weeks": len(changed_by_week),
        "common_agents": len(common_agents),
        "identical_week_agent_pairs": identical_pairs,
        "per_changed_week": [
            {
                "changed_agents": entry["changed_agents"],
                "max_abs_diff": entry["max_abs_diff"],
                "start": week[:10],
            }
            for week, entry in sorted(changed_by_week.items())
        ],
        "removed_agents": removed,
    }


def rederive_v2(out_dir, fig_dir):
    """Re-run the v2 sealed analysis and diff every pinned output byte-for-byte."""
    mismatches = v2_seal.verify()
    if mismatches:
        raise v2_analyze.AnalysisError(f"v2 seal mismatch: {mismatches}")
    if v2_analyze.sealed_run(out_dir, fig_dir) != 0:
        raise v2_analyze.AnalysisError("v2 sealed re-derivation failed")
    files = {}
    for rel in V2_FILES:
        name = pathlib.PurePosixPath(rel).name
        derived = (out_dir if rel.startswith("results/") else fig_dir) / name
        committed = REPO_ROOT / rel
        left, right = committed.read_bytes(), derived.read_bytes()
        files[rel] = {
            "committed_sha256": hashlib.sha256(left).hexdigest(),
            "derived_sha256": hashlib.sha256(right).hexdigest(),
            "match": left == right,
        }
    return {"files": files, "mode": "byte-for-byte", "v2_seal_verify": "ok"}


def radar_v3_endpoints(radar):
    coverage = np.sum([radar["series"][name] for name in ALLOWLIST], axis=0)
    tail = 100.0 - coverage
    return {
        "allowlist": list(ALLOWLIST),
        "coverage_mean": {
            "in_sample_weeks_1_13": float(np.mean(coverage[:IN_SAMPLE_WEEKS])),
            "out_of_sample_weeks_14_51": float(np.mean(coverage[IN_SAMPLE_WEEKS:])),
        },
        "weeks": [
            {
                "coverage": float(coverage[i]),
                "long_tail": float(tail[i]),
                "quarter": min(i // 13 + 1, 4),
                "sample": "in" if i < IN_SAMPLE_WEEKS else "out",
                "start": radar["weeks"][i],
                "week": i + 1,
            }
            for i in range(len(coverage))
        ],
    }


def analyze(v3_radar, v2_radar, rederivation):
    """All v3 endpoints; continuity inputs come pre-computed for the selftest."""
    return {
        "backtest": backtest([week["coverage"] for week in radar_v3_endpoints(v3_radar)["weeks"]]),
        "change_points": date_change_points(v3_radar),
        "continuity": {
            "overlap": compare_overlap(v3_radar, v2_radar),
            "v2_rederivation": rederivation,
        },
        "operator_test": operator_endpoints(v3_radar),
        "protocol": "PROTOCOL_v3.md",
        "radar": radar_v3_endpoints(v3_radar),
    }


def _table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return lines


def render_findings(e):
    f = "{:.4f}".format
    continuity, backtest = e["continuity"], e["backtest"]
    lines = [
        "# v3 sealed findings",
        "",
        "Generated by `python -m scripts.v3.analyze --sealed-run`; do not edit.",
        "",
        "## Methodology",
        "",
        (
            f"Protocol: [PROTOCOL_v3.md](../../../PROTOCOL_v3.md), frozen before the v3 "
            f"fetch and pinned by `seal/v3/seal.json`. One fresh retrieval of the v2 "
            f"endpoint on the frozen 51-week window (2025-12-22 to 2026-12-14); a "
            f"retrospective drift backtest (threshold {f(backtest['threshold_pp'])} pp, "
            f"boundaries after weeks 13, 26, 39); v2 change-point segmentation re-run on "
            f"the v3 long tail; an exploratory operator-vs-category test on "
            f"{', '.join(EXPLORATORY_AGENTS)}. All v2 sealed results stand unchanged."
        ),
        "",
        "## Continuity",
        "",
        (
            f"v2 seal verify: {continuity['v2_rederivation']['v2_seal_verify']}. "
            "v2 sealed outputs re-derived byte-for-byte:"
        ),
        "",
    ]
    rows = [
        (
            rel,
            verdict["committed_sha256"][:16],
            verdict["derived_sha256"][:16],
            "identical" if verdict["match"] else "DIVERGENT",
        )
        for rel, verdict in sorted(continuity["v2_rederivation"]["files"].items())
    ]
    lines += _table(("v2 output", "Committed sha256", "Re-derived sha256", "Verdict"), rows)
    overlap = continuity["overlap"]
    lines += [
        "",
        (
            f"Overlap weeks vs the v2 stored input: {overlap['identical_week_agent_pairs']} "
            f"identical (week, agent) pairs across {overlap['common_agents']} common "
            f"agents; {overlap['changed_weeks']} changed weeks; added agents "
            f"{', '.join(overlap['added_agents']) or 'none'}; removed agents "
            f"{', '.join(overlap['removed_agents']) or 'none'}."
        ),
        "",
    ]
    if overlap["per_changed_week"]:
        rows = [
            (week["start"], week["changed_agents"], f(week["max_abs_diff"]))
            for week in overlap["per_changed_week"]
        ]
        lines += _table(("Changed week", "Agents changed", "Max abs diff"), rows)
        lines += [""]
    lines += ["## Results", "", "### Sequential drift backtest (retrospective, exploratory)", ""]
    rows = [
        (
            f"Q{b['quarter']}",
            f"weeks {QUARTER_ENDS[index] + 1}-{QUARTER_ENDS[index + 1]}",
            f(b["baseline_mean"]),
            f(b["quarter_mean"]),
            f(b["drop_pp"]),
            b["decision"],
        )
        for index, b in enumerate(backtest["boundaries"])
    ]
    lines += _table(("Boundary", "Quarter", "Baseline mean", "Quarter mean", "Drop pp", "Decision"), rows)
    lines += [
        "",
        (
            f"Quarter means Q1-Q4: {', '.join(f(m) for m in backtest['quarters_mean'])}; "
            f"final baseline {f(backtest['final_baseline_mean'])}; total drift "
            f"{f(backtest['total_drift_pp'])} pp."
        ),
        "",
        "### Change points (descriptive)",
        "",
    ]
    rows = [
        (cp["week"], cp["start"], ", ".join(cp["aligned_events"]) or "none")
        for cp in e["change_points"]["change_points"]
    ]
    lines += _table(("Week", "Start", "Aligned policy events (descriptive)"), rows)
    lines += [
        "",
        (
            f"Segmentation penalty {f(e['change_points']['segmentation']['penalty'])}; "
            "alignment is descriptive, not causal."
        ),
        "",
        "### Operator vs category (exploratory)",
        "",
    ]
    op = e["operator_test"]
    rows = [
        (
            name,
            f(agent["mean_in_sample_weeks_1_13"]),
            f(agent["mean_out_sample_weeks_14_51"]),
            f(agent["delta_out_minus_in"]),
        )
        for name, agent in sorted(op["agents"].items())
    ]
    lines += _table(("Agent", "Mean weeks 1-13", "Mean weeks 14-51", "Delta"), rows)
    lines += [
        "",
        (
            f"Pair total: {f(op['pair_total_mean_in_sample_weeks_1_13'])} in-sample vs "
            f"{f(op['pair_total_mean_out_sample_weeks_14_51'])} out-of-sample. Weekly "
            f"share Pearson r {f(op['share_pearson_r_nominal'])} (nominal p "
            f"{f(op['share_pearson_p_nominal'])}); week-over-week churn Pearson r "
            f"{f(op['churn_pearson_r_nominal'])} (nominal p "
            f"{f(op['churn_pearson_p_nominal'])}), Spearman rho "
            f"{f(op['churn_spearman_rho_nominal'])} (nominal p "
            f"{f(op['churn_spearman_p_nominal'])}). Exploratory: no inference."
        ),
        "",
        "### Radar allowlist coverage",
        "",
    ]
    rows = [
        (w["week"], w["start"][:10], f"Q{w['quarter']}", f(w["coverage"]), f(w["long_tail"]))
        for w in e["radar"]["weeks"]
    ]
    lines += _table(("Week", "Start", "Quarter", "Coverage %", "Long tail %"), rows)
    m = e["radar"]["coverage_mean"]
    lines += [
        "",
        (
            f"Mean coverage: weeks 1-13 {f(m['in_sample_weeks_1_13'])}, weeks 14-51 "
            f"{f(m['out_of_sample_weeks_14_51'])}."
        ),
        "",
        "### Figures",
        "",
        (
            "![Weekly Radar allowlist coverage over 51 weeks with quarter boundaries, "
            f"drift trips, and change points marked]({FIG_LINK}/{FIGURES['fig1']})"
        ),
        "",
        "Figure 1: Radar allowlist coverage, quarter boundaries, drift trips, change points.",
        "",
        "## Caveats",
        "",
        *(f"- {c}" for c in CAVEATS),
        "",
        "## Deviations",
        "",
        *([f"- {d}" for d in e["deviations"]] or ["None."]),
    ]
    return "\n".join(lines) + "\n"


def render_figures(e, fig_dir):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig_dir.mkdir(parents=True, exist_ok=True)
    weeks = [w["week"] for w in e["radar"]["weeks"]]
    coverage = [w["coverage"] for w in e["radar"]["weeks"]]
    fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
    ax.axvspan(0.5, IN_SAMPLE_WEEKS + 0.5, color="#999999", alpha=0.2, zorder=1)
    ax.plot(weeks, coverage, "o-", ms=3, color=COLORS[0], zorder=3)
    for boundary in QUARTER_ENDS[:-1]:
        ax.axvline(boundary + 0.5, color="#999999", ls=":", zorder=2)
    for index, boundary in enumerate(e["backtest"]["boundaries"]):
        if boundary["decision"] == "TRIP":
            ax.axvline(QUARTER_ENDS[index] + 0.5, color=COLORS[3], lw=2, zorder=4)
    for cp in e["change_points"]["change_points"]:
        ax.axvline(cp["week"] - 0.5, color=COLORS[1], ls="--", zorder=2)
    ax.set_title(
        "Allowlist coverage (% of AI-bot requests); dotted: quarters, "
        "orange dashed: change points, red: drift trips",
        fontsize=10,
        loc="left",
    )
    ax.grid(True, linestyle="--", alpha=0.4, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=8.5)
    ax.set_xlabel("week", fontsize=9)
    fig.savefig(fig_dir / FIGURES["fig1"], dpi=DPI, metadata={"Software": None})
    plt.close(fig)


def write_outputs(e, out_dir, fig_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO()
    json.dump(rnd(e), buffer, allow_nan=False, sort_keys=True, indent=2)
    (out_dir / "endpoints.json").write_text(buffer.getvalue() + "\n", encoding="ascii")
    (out_dir / "findings.md").write_text(render_findings(e), encoding="ascii")
    render_figures(e, fig_dir)


def synthetic_radar(seed=0):
    """Planted fixture: 6 pp Q2 trip, stable Q3/Q4, opposing Anthropic pair."""
    rng = np.random.default_rng(seed)
    start = datetime.date(2025, 12, 22)
    weeks = [f"{start + datetime.timedelta(weeks=i)}T00:00:00Z" for i in range(51)]
    shift = np.where(np.arange(51) < 13, 0.0, 6.0)
    jitter = rng.normal(0, 0.1, 51)
    series = {
        name: [10.0] * 51
        for name in ("Bingbot", "GPTBot", "Googlebot", "Meta-ExternalAgent")
    }
    series["ClaudeBot"] = list(20.0 - shift + jitter)
    series["Claude-SearchBot"] = list(2.0 + shift - jitter)
    series["TailBot"] = list(8.0 + shift + jitter)
    return {"series": series, "weeks": weeks}


def synthetic_selftest():
    data = synthetic_radar()
    coverage = np.sum([data["series"][name] for name in ALLOWLIST], axis=0)
    drift = backtest(coverage)
    q2_trip = drift["boundaries"][0]
    stable = [60.0 - (4.9 if 13 <= i < 26 else 0.0) for i in range(51)]
    checks = {
        "Q2 trips at 6 pp drop": q2_trip["decision"] == "TRIP",
        "Q2 rebaselines": drift["final_baseline_mean"] == q2_trip["quarter_mean"],
        "Q3 and Q4 hold": [b["decision"] for b in drift["boundaries"][1:]] == ["HOLD", "HOLD"],
        "total drift is 6 pp": abs(drift["total_drift_pp"] - 6.0) < 0.1,
        "4.9 pp drop holds": backtest(stable)["boundaries"][0]["decision"] == "HOLD",
    }
    cps = date_change_points(data)
    checks["change points dated"] = all(
        {"week", "start", "aligned_events"} == set(cp) for cp in cps["change_points"]
    )
    op = operator_endpoints(data)
    checks["opposing pair correlates negatively"] = op["share_pearson_r_nominal"] < 0
    checks["pair total is stable"] = (
        abs(
            op["pair_total_mean_out_sample_weeks_14_51"]
            - op["pair_total_mean_in_sample_weeks_1_13"]
        )
        < 0.2
    )
    overlap = compare_overlap(data, synthetic_radar(seed=1))
    checks["overlap flags planted divergence"] = overlap["changed_weeks"] > 0
    checks["overlap identical self"] = compare_overlap(data, data)["changed_weeks"] == 0
    files = {
        "same.txt": _diff_entry(b"same", b"same"),
        "diff.txt": _diff_entry(b"old", b"new"),
    }
    checks["byte diff reports both digests"] = (
        files["same.txt"]["match"]
        and not files["diff.txt"]["match"]
        and files["diff.txt"]["committed_sha256"] != files["diff.txt"]["derived_sha256"]
    )
    e = analyze(data, data, {"files": files, "v2_seal_verify": "ok"})
    e["deviations"] = []
    outputs = []
    for _ in range(2):
        out = pathlib.Path(tempfile.mkdtemp())
        write_outputs(e, out, out)
        outputs.append({p.name: p.read_bytes() for p in sorted(out.iterdir())})
    checks["outputs byte-identical across runs"] = outputs[0] == outputs[1]
    checks["text outputs are ASCII"] = all(
        payload[name].decode("ascii") for payload in outputs for name in ("endpoints.json", "findings.md")
    )
    checks["three outputs written"] = len(outputs[0]) == 3
    failed = [name for name, ok in checks.items() if not ok]
    for name in failed:
        print(f"error: selftest check failed: {name}", file=sys.stderr)
    if not failed:
        print(f"ok: synthetic selftest passed ({len(checks)} checks)")
    return 1 if failed else 0


def _diff_entry(left_bytes, right_bytes):
    return {
        "committed_sha256": hashlib.sha256(left_bytes).hexdigest(),
        "derived_sha256": hashlib.sha256(right_bytes).hexdigest(),
        "match": left_bytes == right_bytes,
    }


def sealed_run(out_dir, fig_dir):
    from scripts.v3 import seal as v3_seal

    mismatches = v3_seal.verify()
    if mismatches:
        for path in mismatches:
            print(f"error: seal mismatch: {path}", file=sys.stderr)
        return 1
    sealed = v3_seal.load()
    wrong = v2_analyze.platform_mismatches(sealed["platform"])
    if wrong:
        print(f"error: platform differs from seal: {'; '.join(wrong)}", file=sys.stderr)
        return 1
    try:
        v3_radar = load_v3_radar()
        v2_radar = load_v2_radar()
        with tempfile.TemporaryDirectory() as tmp:
            rederivation = rederive_v2(
                pathlib.Path(tmp) / "sealed", pathlib.Path(tmp) / "figures"
            )
        e = analyze(v3_radar, v2_radar, rederivation)
    except (fetch.FetchError, v2_analyze.AnalysisError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    e["environment"], e["deviations"] = v2_analyze.environment(sealed["platform"])
    write_outputs(e, out_dir, fig_dir)
    print(f"ok: sealed run written to {out_dir} and {fig_dir}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--sealed-run", action="store_true")
    mode.add_argument("--synthetic-selftest", action="store_true")
    parser.add_argument("--out-dir", type=pathlib.Path, default=SEALED_DIR)
    parser.add_argument("--fig-dir", type=pathlib.Path, default=FIG_DIR)
    args = parser.parse_args(argv)
    if args.synthetic_selftest:
        return synthetic_selftest()
    return sealed_run(args.out_dir, args.fig_dir)


if __name__ == "__main__":
    sys.exit(main())
