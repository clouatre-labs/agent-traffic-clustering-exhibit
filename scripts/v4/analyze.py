"""
v4 sealed analysis: implements PROTOCOL_v4.md exactly.

Usage:
    uv run python -m scripts.v4.analyze --sealed-run           (CI only, pinned platform)
    uv run python -m scripts.v4.analyze --synthetic-selftest   (synthetic fixtures only)

--sealed-run refuses to run unless seal/v4/seal.json verifies and the platform
matches it. It re-derives the v2 AND v3 sealed outputs byte-for-byte
(continuity, extending the v3 rederive_v2 pattern), runs the confirmatory
Track A clustering of the /radar/bots catalog plus the ai-robots.txt arm, the
exploratory operator-vs-bot-vs-purpose drift, and the BotBase metadata summary,
and writes results/v4/sealed/{endpoints.json,findings.md} and figures/v4/*.png.
Track B is out of scope for v4 (no local edge-log export).
"""

import argparse
import collections
import datetime
import hashlib
import io
import json
import pathlib
import re
import sys
import tempfile

import numpy as np
from sklearn.metrics import adjusted_rand_score, silhouette_score

from scripts.v2 import analyze as v2_analyze
from scripts.v2 import features as v2_features
from scripts.v2 import seal as v2_seal
from scripts.v3 import analyze as v3_analyze
from scripts.v3 import seal as v3_seal
from scripts.v4 import fetch
from scripts.v4.fetch import REPO_ROOT

SEALED_DIR = REPO_ROOT / "results" / "v4" / "sealed"
FIG_DIR = REPO_ROOT / "figures" / "v4"
FIG_LINK = "../../../figures/v4"
FIGURES = {"fig1": "fig1-top5-concentration-drift.png"}
V2_FILES = v3_analyze.V2_FILES
V3_FILES = (
    "results/v3/sealed/endpoints.json",
    "results/v3/sealed/findings.md",
    *(f"figures/v3/{name}" for name in sorted(v3_analyze.FIGURES.values())),
)
IN_SAMPLE_WEEKS = 13
QUARTER_ENDS = (13, 26, 39, 51)
DRIFT_THRESHOLD_PP = 5.0
PRIMARY_K = 7
N_PERM = 10000
SEED = 0
SILHOUETTE_K_RANGE = (2, 12)
MIN_CLASS_SIZE = v2_features.MIN_CLASS_SIZE
DPI = 150
COLORS = ("#0072B2", "#E69F00", "#009E73", "#D55E00")
CAVEATS = (
    "The confirmatory clustering reuses the v2 protocol parameters, but its "
    "corpus is the Radar catalog snapshot; class sizes and stoplist differ from "
    "v2, so the two ARIs are comparable in method, not in corpus.",
    "Operator labels come from Radar's self-reported operator field; agreement "
    "with a self-reported label is not ground truth.",
    "Radar catalog composition may change between fetch and sealed run; the "
    "pins freeze one snapshot and the seal detects drift.",
    "The ai-robots.txt operator labels are 119 free-text strings; the "
    "normalization rule is deterministic but noisy, and the arm falls back to "
    "a descriptive summary when fewer than three operators reach the minimum "
    "class size.",
    "Drift endpoints are exploratory; USER_AGENT weeks that overlap v2/v3 are "
    "descriptive for API-side revisions, and no causal claim is made.",
    "The sealed run is authoritative only on the pinned Linux CI platform.",
)


def rnd(obj):
    return v2_analyze.rnd(obj)


_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize_operator(name):
    """PROTOCOL_v4.md Section 6: lowercase; non-[a-z0-9] runs to one '_'; strip."""
    if name is None:
        return ""
    return _NON_ALNUM.sub("_", name.lower()).strip("_")


def ua_tokens(patterns):
    """Token set of one bot's userAgentPatterns under the frozen v2 tokenizer."""
    tokens = set()
    for pattern in patterns or ():
        tokens.update(v2_features.tokenize(pattern))
    return frozenset(tokens)


def dedup_ua(bots):
    """Template collisions counted by unique token sets, not total records.

    PROTOCOL_v4.md Section 3: two bots collide when their pattern token sets
    are identical; the report counts colliding token sets and the records they
    cover, so cluster reading can be attributed against the collisions.
    """
    groups = collections.defaultdict(list)
    for bot in bots:
        tokens = ua_tokens(bot.get("userAgentPatterns"))
        if tokens:
            groups[tokens].append(bot.get("slug"))
    colliding = {tokens: slugs for tokens, slugs in groups.items() if len(slugs) > 1}
    with_patterns = sum(len(slugs) for slugs in groups.values())
    colliding_records = sum(len(slugs) for slugs in colliding.values())
    largest = max((len(slugs) for slugs in colliding.values()), default=0)
    return {
        "colliding_records": colliding_records,
        "colliding_token_sets": len(colliding),
        "largest_collision_records": largest,
        "records_with_patterns": with_patterns,
        "total_records": len(bots),
        "unique_token_sets": len(groups),
    }


def select_arm_records(bots):
    """Confirmatory corpus: operator documented, patterns non-empty, class >= 3.

    Null operator and null/empty userAgentPatterns are excluded per
    PROTOCOL_v4.md Section 6; no 'unknown' class is created.
    """
    eligible = [
        bot for bot in bots if bot.get("operator") and bot.get("userAgentPatterns")
    ]
    sizes = collections.Counter(normalize_operator(bot["operator"]) for bot in eligible)
    records = [
        bot
        for bot in eligible
        if sizes[normalize_operator(bot["operator"])] >= MIN_CLASS_SIZE
    ]
    return records, [normalize_operator(bot["operator"]) for bot in records]


def _v2_shape(bot):
    """Map a catalog bot onto the v2 record shape for the frozen feature builder."""
    return {
        "id": bot.get("slug"),
        "name": bot.get("name") or bot.get("slug"),
        "operator": normalize_operator(bot["operator"]),
        "examples": list(bot.get("userAgentPatterns") or ()),
    }


def arm_endpoints(bots, labels, params):
    """Confirmatory Ward ARI per arm under the exact v2 parameter set."""
    records = [_v2_shape(bot) for bot in bots]
    stoplist = v2_features.build_stoplist(records)
    results = {}
    for arm in v2_features.ARMS:
        _, matrix = v2_features.vectorize(
            [v2_features.build_bag(record, arm, stoplist) for record in records]
        )
        partition = v2_analyze.ward_primary(matrix, params["primary_k"])
        observed = float(adjusted_rand_score(labels, partition))
        null = v2_analyze.permutation_null(labels, params["n_perm"], params["seed"])
        p_value = float(
            v2_analyze.permutation_p(observed, v2_analyze.null_aris(partition, null))
        )
        silhouette = {
            str(k): float(silhouette_score(matrix, v2_analyze.ward_primary(matrix, k)))
            for k in range(*params["silhouette_k_range"])
            if k < len(records)
        }
        results[arm] = {
            "ari": observed,
            "n_records": len(records),
            "p_nominal": p_value,
            "silhouette": silhouette,
        }
    adjusted, decisions = v2_analyze.holm(
        [results[arm]["p_nominal"] for arm in v2_features.ARMS], params["alpha"]
    )
    for arm, value, reject in zip(v2_features.ARMS, adjusted, decisions):
        results[arm]["holm_p"] = float(value)
        results[arm]["decision"] = "reject H0" if reject else "retain H0"
    return results


def ai_robots_arm(catalog_bots, corpus, min_operators=3):
    """ai-robots.txt arm: clustering when labels are derivable, else descriptive."""
    operators = collections.Counter(
        normalize_operator(entry.get("operator")) for entry in corpus
    )
    normalized = {name: size for name, size in sorted(operators.items()) if name}
    eligible = sorted(
        name for name, size in normalized.items() if size >= MIN_CLASS_SIZE
    )
    if len(eligible) < min_operators:
        return {
            "fallback": "descriptive",
            "operators_eligible": eligible,
            "operator_counts": normalized,
            "records": len(corpus),
        }
    catalog_tokens = {ua_tokens(bot.get("userAgentPatterns")) for bot in catalog_bots}
    matched = sum(
        1 for entry in corpus if ua_tokens([entry.get("function", "")]) & catalog_tokens
    )
    return {
        "fallback": None,
        "matched_to_catalog_by_token_overlap": matched,
        "operators_eligible": eligible,
        "operator_counts": normalized,
        "records": len(corpus),
    }


def metadata_summary(bots):
    """BotBase metadata summary per PROTOCOL_v4.md Sections 5-6."""
    categories = collections.Counter(
        category for bot in bots for category in bot.get("categories") or ()
    )
    return {
        "access_level": dict(
            sorted(
                collections.Counter(str(bot.get("accessLevel")) for bot in bots).items()
            )
        ),
        "bots": len(bots),
        "categories": dict(sorted(categories.items())),
        "content_use": dict(
            sorted(
                collections.Counter(str(bot.get("contentUse")) for bot in bots).items()
            )
        ),
        "multi_category": sum(
            1 for bot in bots if len(bot.get("categories") or ()) > 1
        ),
    }


def load_timeseries(name):
    fetch.verify()
    document = json.loads(
        (fetch.DATA_DIR / fetch.SERIES_FILES[name]).read_text("ascii")
    )
    params = document["request"]["params"]
    return fetch.filter_weeks(
        document["response"]["result"]["serie_0"], params["dateEnd"]
    )


def top5_concentration(weeks):
    """Sum of the 5 largest weekly shares, per week."""
    names = sorted(name for name in weeks["series"] if name != "other")
    if len(names) < 5:
        raise fetch.FetchError("fewer than 5 named groups in the series")
    values = np.asarray([weeks["series"][name] for name in names], dtype=float)
    return [float(value) for value in np.sort(values, axis=0)[-5:].sum(axis=0)]


def drift_endpoints(name, weeks):
    """Exploratory 5.0 pp drift backtest on top-5 concentration."""
    concentration = top5_concentration(weeks)
    return {
        "backtest": v3_analyze.backtest(concentration, threshold=DRIFT_THRESHOLD_PP),
        "label": "exploratory",
        "series": name,
        "top5_concentration": concentration,
    }


def _diff_entry(left_bytes, right_bytes):
    return {
        "committed_sha256": hashlib.sha256(left_bytes).hexdigest(),
        "derived_sha256": hashlib.sha256(right_bytes).hexdigest(),
        "match": left_bytes == right_bytes,
    }


def rederive_continuity(files, out_dir, fig_dir):
    """Byte-for-byte diff of committed vs re-derived files (v3 pattern, both v2+v3)."""
    derived = {}
    for rel in files:
        name = pathlib.PurePosixPath(rel).name
        source = out_dir if rel.startswith("results/") else fig_dir
        derived[rel] = _diff_entry(
            (REPO_ROOT / rel).read_bytes(), (source / name).read_bytes()
        )
    return {"files": derived, "mode": "byte-for-byte"}


def rederive_v2_and_v3():
    """Re-run both sealed analyses in temporary directories and diff each file."""
    mismatches = v2_seal.verify() + v3_seal.verify()
    if mismatches:
        raise v2_analyze.AnalysisError(f"v2/v3 seal mismatch: {mismatches}")
    with tempfile.TemporaryDirectory() as tmp:
        v2_out, v2_figs = (
            pathlib.Path(tmp) / "v2-sealed",
            pathlib.Path(tmp) / "v2-figures",
        )
        if v2_analyze.sealed_run(v2_out, v2_figs) != 0:
            raise v2_analyze.AnalysisError("v2 sealed re-derivation failed")
        v2 = rederive_continuity(V2_FILES, v2_out, v2_figs)
        v3_out, v3_figs = (
            pathlib.Path(tmp) / "v3-sealed",
            pathlib.Path(tmp) / "v3-figures",
        )
        if v3_analyze.sealed_run(v3_out, v3_figs) != 0:
            raise v2_analyze.AnalysisError("v3 sealed re-derivation failed")
        v3 = rederive_continuity(V3_FILES, v3_out, v3_figs)
    return {"v2": dict(v2, v2_seal_verify="ok"), "v3": dict(v3, v3_seal_verify="ok")}


def refer_ratio_summary():
    """Descriptive refer-ratio pull with its recorded retrieval date."""
    fetch.verify()
    document = json.loads((fetch.DATA_DIR / fetch.REFER_RATIO_FILE).read_text("ascii"))
    return {
        "fetched_at": document["request"]["fetched_at"],
        "ratios": fetch.parse_summary(document),
    }


def analyze(bots, weeks, corpus, continuity, refer, deviations=()):
    """All v4 endpoints; continuity inputs come pre-computed for the selftest."""
    records, labels = select_arm_records(bots)
    params = dict(v2_seal.load()["params"])
    params.update(
        {
            "primary_k": PRIMARY_K,
            "n_perm": N_PERM,
            "seed": SEED,
            "silhouette_k_range": list(SILHOUETTE_K_RANGE),
            "alpha": 0.05,
        }
    )
    return {
        "ai_robots_arm": ai_robots_arm(bots, corpus),
        "collisions": dedup_ua(bots),
        "continuity": continuity,
        "drift": {
            name: drift_endpoints(name, data) for name, data in sorted(weeks.items())
        },
        "metadata": metadata_summary(bots),
        "primary": arm_endpoints(records, labels, params),
        "protocol": "PROTOCOL_v4.md",
        "refer_ratio": refer,
        "track_b": "out of scope: no local edge-log export available for v4",
    }


def _table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return lines


def render_findings(e):
    f = "{:.4f}".format
    lines = [
        "# v4 sealed findings",
        "",
        "Generated by `python -m scripts.v4.analyze --sealed-run`; do not edit.",
        "",
        "## Methodology",
        "",
        (
            "Protocol: [PROTOCOL_v4.md](../../../PROTOCOL_v4.md), frozen before the "
            "v4 fetch and pinned by `seal/v4/seal.json`. One client-side-filtered "
            "Radar catalog dump, four timeseries trees on the frozen 51-week window "
            "(2025-12-22 to 2026-12-07), the pinned ai-robots.txt corpus, the "
            "confirmatory v2 Ward/permutation/Holm protocol on the catalog UA "
            "corpus plus an ai-robots.txt arm, exploratory 5.0 pp drift on top-5 "
            "concentration, and byte-for-byte continuity with the committed v2 and "
            "v3 sealed outputs. Track B (edge-log transfer test) is out of scope "
            "for v4."
        ),
        "",
        "## Continuity",
        "",
        "v2 and v3 sealed outputs re-derived byte-for-byte:",
        "",
    ]
    for version in ("v2", "v3"):
        rows = [
            (
                rel,
                verdict["committed_sha256"][:16],
                verdict["derived_sha256"][:16],
                "identical" if verdict["match"] else "DIVERGENT",
            )
            for rel, verdict in sorted(e["continuity"][version]["files"].items())
        ]
        lines += _table(
            (f"{version} output", "Committed sha256", "Re-derived sha256", "Verdict"),
            rows,
        )
        lines += [""]
    collisions = e["collisions"]
    lines += [
        "## Results",
        "",
        "### Primary (confirmatory): Ward ARI vs operator labels",
        "",
    ]
    rows = [
        (
            arm,
            result["n_records"],
            f(result["ari"]),
            f(result["p_nominal"]),
            f(result["holm_p"]),
            result["decision"],
        )
        for arm, result in sorted(e["primary"].items())
    ]
    lines += _table(
        ("Arm", "Records", "ARI", "Permutation p", "Holm p", "Decision"), rows
    )
    lines += [
        "",
        (
            f"Template collisions: {collisions['colliding_token_sets']} colliding "
            f"unique token sets covering {collisions['colliding_records']} of "
            f"{collisions['records_with_patterns']} patterned records "
            f"({collisions['unique_token_sets']} unique token sets overall); "
            f"largest collision {collisions['largest_collision_records']} records. "
            "Collisions are counted by unique token sets, not total records."
        ),
        "",
        "### ai-robots.txt arm",
        "",
    ]
    arm = e["ai_robots_arm"]
    if arm["fallback"] == "descriptive":
        lines += [
            (
                f"Fallback (strictly descriptive): {arm['records']} records across "
                f"{len(arm['operator_counts'])} normalized operators; fewer than "
                f"three operators reach the minimum class size, so no clustering "
                f"claim is made."
            ),
            "",
        ]
    else:
        lines += [
            (
                f"{arm['records']} records; {len(arm['operators_eligible'])} eligible "
                f"operators; {arm['matched_to_catalog_by_token_overlap']} matched to "
                "catalog bots by UA token overlap."
            ),
            "",
        ]
    lines += ["### Exploratory drift (5.0 pp threshold, top-5 concentration)", ""]
    rows = []
    for name, drift in sorted(e["drift"].items()):
        backtest = drift["backtest"]
        rows.append(
            (
                name,
                f(backtest["quarters_mean"][0]),
                f(backtest["final_baseline_mean"]),
                f(backtest["total_drift_pp"]),
                ", ".join(b["decision"] for b in backtest["boundaries"]),
            )
        )
    lines += _table(
        ("Series", "Q1 mean", "Final baseline", "Total drift pp", "Decisions"), rows
    )
    lines += [
        "",
        "### Metadata summary",
        "",
    ]
    rows = [
        (key, value)
        for key, value in sorted(e["metadata"].items())
        if key != "categories"
    ]
    lines += _table(("Field", "Value"), rows)
    lines += [
        "",
        "### Figures",
        "",
        (
            "![Weekly top-5 concentration per series with quarter boundaries and "
            f"drift trips marked]({FIG_LINK}/{FIGURES['fig1']})"
        ),
        "",
        "Figure 1: top-5 concentration per series, quarter boundaries, drift trips.",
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
    fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
    for index, (name, drift) in enumerate(sorted(e["drift"].items())):
        ax.plot(
            range(1, len(drift["top5_concentration"]) + 1),
            drift["top5_concentration"],
            "o-",
            ms=3,
            color=COLORS[index % len(COLORS)],
            label=name,
            zorder=3,
        )
    for boundary in QUARTER_ENDS[:-1]:
        ax.axvline(boundary + 0.5, color="#999999", ls=":", zorder=2)
    for drift in e["drift"].values():
        for position, backtest in enumerate(drift["backtest"]["boundaries"]):
            if backtest["decision"] == "TRIP":
                ax.axvline(
                    QUARTER_ENDS[position] + 0.5, color=COLORS[3], lw=2, zorder=4
                )
    ax.set_title(
        "Top-5 concentration (% of requests); dotted: quarters, red: drift trips",
        fontsize=10,
        loc="left",
    )
    ax.legend(fontsize=8)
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


def synthetic_catalog(seed=0):
    """Planted fixture: two operators of 4 bots each plus a null-operator bot;
    three bots share one UA template (a template collision)."""
    shared = "Mozilla/5.0 compatible shared-crawler/1 example-crawler"
    bots = []
    for index in range(4):
        bots.append(
            {
                "accessLevel": "DIRECT",
                "categories": ["SEARCH"],
                "contentUse": "reference",
                "operator": "Alpha Labs",
                "slug": f"bot-a{index}",
                "userAgentPatterns": [shared]
                if index < 2
                else [f"alpha unique {index}"],
            }
        )
    for index in range(4):
        bots.append(
            {
                "accessLevel": "INTERMEDIARY",
                "categories": ["TRAINING"],
                "contentUse": "full",
                "operator": "Beta Inc",
                "slug": f"bot-b{index}",
                "userAgentPatterns": [shared]
                if index == 0
                else [f"beta unique {index}"],
            }
        )
    bots.append(
        {
            "accessLevel": None,
            "categories": [],
            "contentUse": None,
            "operator": None,
            "slug": "bot-n0",
            "userAgentPatterns": ["null operator pattern"],
        }
    )
    return bots


def synthetic_weeks(seed=0):
    rng = np.random.default_rng(seed)
    start = datetime.date(2025, 12, 22)
    timestamps = [f"{start + datetime.timedelta(weeks=i)}T00:00:00Z" for i in range(52)]
    series = {}
    for index, name in enumerate(("A", "B", "C", "D", "E", "Tail")):
        shift = 0.0 if index < 5 else 6.0
        series[name] = [round(20.0 - index * 2 + shift + rng.normal(0, 0.05), 4)] * 52
    serie = {"timestamps": timestamps, **series}
    return fetch.filter_weeks(serie, fetch.RADAR_PARAMS["dateEnd"])


def synthetic_corpus(seed=0):
    return [
        {
            "function": f"crawler-{index} fetcher",
            "operator": ["Alpha Labs", "Beta Inc"][index % 2],
        }
        for index in range(6)
    ]


def synthetic_selftest():
    data_bots = synthetic_catalog()
    weeks = synthetic_weeks()
    corpus = synthetic_corpus()
    files = {
        "same.txt": _diff_entry(b"same", b"same"),
        "diff.txt": _diff_entry(b"old", b"new"),
    }
    continuity = {
        "v2": {"files": dict(files), "v2_seal_verify": "ok"},
        "v3": {"files": dict(files), "v3_seal_verify": "ok"},
    }
    refer = {"fetched_at": "1970-01-01T00:00:00Z", "ratios": {"Alpha Labs": "10.0"}}
    e = analyze(
        data_bots,
        {"USER_AGENT": weeks, "CRAWL_PURPOSE": synthetic_weeks(seed=1)},
        corpus,
        continuity,
        refer,
    )
    e["deviations"] = []
    collisions = e["collisions"]
    operators = e["primary"]
    checks = {
        "collisions counted by token sets": (
            collisions["colliding_token_sets"] == 3
            and collisions["colliding_records"] == 8
            and collisions["unique_token_sets"] == 4
        ),
        "null operator excluded": "bot-n0"
        not in {bot["slug"] for bot in select_arm_records(data_bots)[0]},
        "normalization deterministic": (
            normalize_operator("Alpha Labs") == "alpha_labs"
            and normalize_operator("Alpha--Labs!") == "alpha_labs"
            and normalize_operator(None) == ""
        ),
        "primary has both arms": sorted(operators) == sorted(v2_features.ARMS),
        "drift per series": all(
            drift["backtest"]["threshold_pp"] == DRIFT_THRESHOLD_PP
            for drift in e["drift"].values()
        ),
        "ai-robots arm falls back": e["ai_robots_arm"]["fallback"] == "descriptive",
        "metadata counts nulls": "None" in e["metadata"]["content_use"],
        "refer ratio present": e["refer_ratio"]["ratios"] == {"Alpha Labs": "10.0"},
        "byte diff reports both digests": (
            files["same.txt"]["match"]
            and not files["diff.txt"]["match"]
            and files["diff.txt"]["committed_sha256"]
            != files["diff.txt"]["derived_sha256"]
        ),
        "track b absent": "out of scope" in e["track_b"],
    }
    outputs = []
    for _ in range(2):
        out = pathlib.Path(tempfile.mkdtemp())
        write_outputs(e, out, out)
        outputs.append({p.name: p.read_bytes() for p in sorted(out.iterdir())})
    checks["outputs byte-identical across runs"] = outputs[0] == outputs[1]
    checks["text outputs are ASCII"] = all(
        payload[name].decode("ascii")
        for payload in outputs
        for name in ("endpoints.json", "findings.md")
    )
    checks["three outputs written"] = len(outputs[0]) == 3
    failed = [name for name, ok in checks.items() if not ok]
    for name in failed:
        print(f"error: selftest check failed: {name}", file=sys.stderr)
    if not failed:
        print(f"ok: synthetic selftest passed ({len(checks)} checks)")
    return 1 if failed else 0


def sealed_run(out_dir, fig_dir):
    from scripts.v4 import seal as v4_seal

    mismatches = v4_seal.verify()
    if mismatches:
        for path in mismatches:
            print(f"error: seal mismatch: {path}", file=sys.stderr)
        return 1
    sealed = v4_seal.load()
    wrong = v2_analyze.platform_mismatches(sealed["platform"])
    if wrong:
        print(f"error: platform differs from seal: {'; '.join(wrong)}", file=sys.stderr)
        return 1
    try:
        fetch.verify()
        catalog = json.loads((fetch.DATA_DIR / fetch.CATALOG_FILE).read_text("ascii"))
        bots = fetch.parse_catalog(catalog)
        weeks = {
            name: load_timeseries(name)
            for name in (
                "USER_AGENT",
                "BOT_OPERATOR",
                "BOT_OPERATOR_VERIFIED",
                "CRAWL_PURPOSE",
            )
        }
        # robots.json is a JSON object keyed by bot name; the arm needs the
        # entry objects, not the keys (CI sealed run 50891526781 caught this).
        corpus = list(
            json.loads(
                (fetch.DATA_DIR / "ai_robots_robots.json").read_text("utf-8")
            ).values()
        )
        continuity = rederive_v2_and_v3()
        e = analyze(bots, weeks, corpus, continuity, refer_ratio_summary())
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
