"""
v2 sealed analysis: implements METHODOLOGY-v2.md exactly.

Usage:
    uv run python -m scripts.v2.analyze --sealed-run           (CI only, pinned platform)
    uv run python -m scripts.v2.analyze --synthetic-selftest   (synthetic fixtures only)

--sealed-run refuses to run unless `python -m scripts.v2.seal --verify` passes and
the platform matches the seal (linux, aarch64, CPython 3.13). It writes
results/v2/sealed/{endpoints.json,findings.md} and figures/v2/*.png.
"""

import argparse
import datetime
import io
import json
import math
import pathlib
import platform
import sys
import tempfile
import warnings
from importlib import metadata

import numpy as np
from scipy import stats
from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans
from sklearn.metrics import adjusted_rand_score

from scripts.v2 import features, pilot, seal
from scripts.v2.ingest import REPO_ROOT, verify

SEALED_DIR = REPO_ROOT / "results" / "v2" / "sealed"
FIG_DIR = REPO_ROOT / "figures" / "v2"
FIG_LINK = "../../../figures/v2"
FIGURES = {
    "fig1": "fig1-primary-ari-null.png",
    "fig2": "fig2-radar-allowlist-coverage.png",
    "fig3": "fig3-pca-ward-clusters.png",
}
IN_SAMPLE_WEEKS = 13
MIN_SEGMENT = 4
MAX_CHANGE_POINTS = 3
DPI = 150
COLORS = ("#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442")
MARKERS = ("o", "s", "D", "^", "v", "P", "X", "*")
CAVEATS = (
    (
        "The Radar series was viewed during the design of v2; every Radar endpoint is "
        "descriptive, not confirmatory."
    ),
    (
        "The Mintlify corpus was analysed in v1; the Mintlify endpoints are a "
        "secondary-data pre-registration."
    ),
    (
        "Arm B (identity_stripped) collapses toward a few browser and bot templates; "
        "a null result is the expected outcome of this falsification test."
    ),
    (
        "Radar values are weekly shares in percent; no endpoint returns absolute "
        "volumes, so no volume weighting is possible."
    ),
    (
        "Weekly shares are autocorrelated; the Kendall p-value is nominal and "
        "descriptive only."
    ),
    (
        "Descriptive Mintlify ARIs and their nominal permutation p-values carry no "
        "inference and no multiplicity correction."
    ),
    (
        "Header and impersonation endpoints are not evaluable: neither corpus holds "
        "per-agent or per-request header data, and catalog entries are self-declared."
    ),
    "The sealed run is authoritative only on the pinned Linux CI platform.",
)


class AnalysisError(Exception):
    """The sealed inputs do not match the sealed parameters."""


def rnd(obj):
    """Round every float to 10 decimals, recursively."""
    if isinstance(obj, dict):
        return {str(k): rnd(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [rnd(v) for v in obj]
    if isinstance(obj, (bool, np.bool_)):
        return bool(obj)
    if isinstance(obj, (int, np.integer)):
        return int(obj)
    if isinstance(obj, (float, np.floating)):
        return round(float(obj), pilot.DIGITS)
    return obj


def permutation_null(labels, n=10000, seed=0):
    """n permuted label vectors from one default_rng(seed), drawn in sequence."""
    rng = np.random.default_rng(seed)
    return np.array([rng.permutation(labels) for _ in range(n)])


def null_aris(partition, null):
    with warnings.catch_warnings():
        # DBSCAN singletons trip sklearn's "regression target" heuristic; ARI is unaffected.
        warnings.filterwarnings("ignore", "The number of unique classes", UserWarning)
        return np.array([adjusted_rand_score(perm, partition) for perm in null])


def permutation_p(observed, null_values):
    """One-sided p = (1 + #{null >= observed}) / (1 + N)."""
    null_values = np.asarray(null_values)
    return (1 + int(np.sum(null_values >= observed))) / (1 + len(null_values))


def holm(pvals, alpha=0.05):
    """Holm step-down adjusted p-values (input order) and reject decisions."""
    m = len(pvals)
    adjusted = [0.0] * m
    running = 0.0
    for rank, i in enumerate(sorted(range(m), key=lambda j: (pvals[j], j))):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adjusted[i] = running
    return adjusted, [a <= alpha for a in adjusted]


def ward_primary(matrix, k):
    return AgglomerativeClustering(n_clusters=k, linkage="ward").fit(matrix).labels_


def kmeans_labels(matrix, k, kmeans):
    return KMeans(n_clusters=k, **kmeans).fit(matrix).labels_


def dbscan_labels(matrix, eps, min_samples=3):
    """DBSCAN labels with each noise point (-1) as its own singleton cluster."""
    labels = DBSCAN(eps=eps, min_samples=min_samples).fit(matrix).labels_.copy()
    noise = np.flatnonzero(labels == -1)
    labels[noise] = labels.max(initial=-1) + 1 + np.arange(len(noise))
    return labels


def _cost(x):
    return float(np.sum((x - x.mean()) ** 2))


def binary_segmentation(series, min_size=MIN_SEGMENT, max_cps=MAX_CHANGE_POINTS):
    """Penalized binary segmentation (METHODOLOGY-v2.md, Radar change points).

    Change points are indices of the first value of each new segment.
    """
    x = np.asarray(series, dtype=float)
    n = len(x)
    d = np.diff(x)
    sigma = float(np.median(np.abs(d - np.median(d))) / (0.6745 * math.sqrt(2)))
    penalty = 2 * sigma**2 * math.log(n)
    segments, cps = [(0, n)], []
    while len(cps) < max_cps:
        best = None
        for s, e in segments:
            whole = _cost(x[s:e])
            for t in range(s + min_size, e - min_size + 1):
                gain = whole - _cost(x[s:t]) - _cost(x[t:e])
                if best is None or gain > best[0]:
                    best = (gain, t, (s, e))
        if best is None or best[0] <= penalty:
            break
        _, t, (s, e) = best
        segments.remove((s, e))
        segments = sorted([*segments, (s, t), (t, e)])
        cps.append(t)
    return {"change_points": sorted(cps), "n": n, "penalty": penalty, "sigma": sigma}


def radar_endpoints(radar, allowlist):
    """Allowlist coverage per week, long tail, change points, and trend."""
    series = radar["series"]
    coverage = np.sum([series[name] for name in allowlist], axis=0)
    tail = 100.0 - coverage
    out = tail[IN_SAMPLE_WEEKS:]
    weeks = np.arange(IN_SAMPLE_WEEKS + 1, len(coverage) + 1)
    seg = binary_segmentation(out)
    slope, intercept, low, high = stats.theilslopes(out, weeks)
    tau = stats.kendalltau(weeks, out)
    return {
        "allowlist": list(allowlist),
        "change_points": [
            {"start": radar["weeks"][IN_SAMPLE_WEEKS + c], "week": int(weeks[c])}
            for c in seg["change_points"]
        ],
        "coverage_mean": {
            "in_sample_weeks_1_13": float(np.mean(coverage[:IN_SAMPLE_WEEKS])),
            "out_of_sample_weeks_14_51": float(np.mean(coverage[IN_SAMPLE_WEEKS:])),
        },
        "segmentation": {k: v for k, v in seg.items() if k != "change_points"},
        "trend_weeks_14_51": {
            "kendall_p_nominal": float(tau.pvalue),
            "kendall_tau": float(tau.statistic),
            "theil_sen_intercept": float(intercept),
            "theil_sen_slope": float(slope),
            "theil_sen_slope_95_high": float(high),
            "theil_sen_slope_95_low": float(low),
        },
        "weeks": [
            {
                "coverage": float(coverage[i]),
                "long_tail": float(tail[i]),
                "sample": "in" if i < IN_SAMPLE_WEEKS else "out",
                "start": radar["weeks"][i],
                "week": i + 1,
            }
            for i in range(len(coverage))
        ],
    }


def analyze(data, params):
    """All endpoints from {"ids", "labels", "arms": {arm: matrix}, "radar"}."""
    labels = np.asarray(data["labels"])
    null = permutation_null(labels, params["n_perm"], params["seed"])
    k = params["primary_k"]
    primary, descriptive, plots = {}, {}, {}
    for arm, matrix in data["arms"].items():
        ward = ward_primary(matrix, k)
        values = null_aris(ward, null)
        ari = adjusted_rand_score(labels, ward)
        primary[arm] = {
            "ari": ari,
            "null_q95": float(np.quantile(values, 0.95, method="linear")),
            "p": permutation_p(ari, values),
        }
        plots[arm] = {"matrix": matrix, "null": values, "ward": ward}
        curve = pilot.silhouette_curve(matrix)
        k_star = max(curve, key=lambda c: (curve[c], -c))
        db = params["dbscan"][arm]
        fits = {
            "kmeans_k7": kmeans_labels(matrix, k, params["kmeans"]),
            "kmeans_k_star": kmeans_labels(matrix, k_star, params["kmeans"]),
            "ward_k_star": ward_primary(matrix, k_star),
            "dbscan": dbscan_labels(matrix, db["eps"], db["min_samples"]),
        }
        descriptive[arm] = {"k_star": k_star, "silhouette_curve_ward": curve}
        for name, fit in fits.items():
            observed = adjusted_rand_score(labels, fit)
            descriptive[arm][name] = {
                "ari": observed,
                "n_clusters": len(set(fit.tolist())),
                "p_nominal": permutation_p(observed, null_aris(fit, null)),
            }
        descriptive[arm]["dbscan"].update(db)
    arms = sorted(primary)
    adjusted, reject = holm([primary[a]["p"] for a in arms], params["alpha"])
    for arm, p_holm, decision in zip(arms, adjusted, reject):
        primary[arm].update({"p_holm": p_holm, "reject_h0": decision})
    endpoints = {
        "alpha": params["alpha"],
        "descriptive": descriptive,
        "n_classes": len(set(labels.tolist())),
        "n_perm": params["n_perm"],
        "n_records": len(labels),
        "primary": primary,
        "primary_k": k,
        "protocol": "METHODOLOGY-v2.md",
        "radar": radar_endpoints(data["radar"], params["radar"]["allowlist"]),
        "seed": params["seed"],
    }
    return endpoints, plots


def _table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return lines


def render_findings(e):
    f = "{:.4f}".format
    lines = [
        "# v2 sealed findings",
        "",
        "Generated by `python -m scripts.v2.analyze --sealed-run`; do not edit.",
        "",
        "## Methodology",
        "",
        (
            f"Protocol: [METHODOLOGY-v2.md](../../../METHODOLOGY-v2.md), frozen by "
            f"`seal/v2/seal.json`. {e['n_records']} Mintlify records, {e['n_classes']} "
            f"operator classes, Ward at k = {e['primary_k']} per arm, one-sided "
            f"permutation p over {e['n_perm']} shared label permutations (seed "
            f"{e['seed']}), Holm step-down at alpha {e['alpha']}."
        ),
        "",
        "## Results",
        "",
        "### Primary endpoints (Ward ARI vs operator labels)",
        "",
    ]
    rows = [
        (
            arm,
            f(p["ari"]),
            f(p["p"]),
            f(p["p_holm"]),
            "reject H0" if p["reject_h0"] else "retain H0",
            f(p["null_q95"]),
        )
        for arm, p in sorted(e["primary"].items())
    ]
    header = ("Arm", "ARI", "Permutation p", "Holm p", "Decision", "Null q95")
    lines += _table(header, rows)
    lines += ["", "### Descriptive endpoints (no inference)", ""]
    rows = [
        (arm, name, f(d[name]["ari"]), f(d[name]["p_nominal"]), d[name]["n_clusters"])
        for arm, d in sorted(e["descriptive"].items())
        for name in ("kmeans_k7", "kmeans_k_star", "ward_k_star", "dbscan")
    ]
    lines += _table(("Arm", "Fit", "ARI", "Nominal p", "Clusters"), rows)
    lines += ["", "Ward silhouette curve (k* = argmax, ties to the smaller k):", ""]
    curves = {arm: d["silhouette_curve_ward"] for arm, d in e["descriptive"].items()}
    ks = curves[min(curves)]
    rows = [(k, *(f(curves[a][k]) for a in sorted(curves))) for k in ks]
    lines += _table(("k", *sorted(curves)), rows)
    stars = ", ".join(
        f"{a} k* = {d['k_star']}" for a, d in sorted(e["descriptive"].items())
    )
    lines += ["", f"Silhouette argmax: {stars}.", ""]
    r = e["radar"]
    lines += ["### Radar allowlist coverage (descriptive)", ""]
    lines += [f"Allowlist (weeks 1-13): {', '.join(r['allowlist'])}.", ""]
    rows = [
        (w["week"], w["start"][:10], w["sample"], f(w["coverage"]), f(w["long_tail"]))
        for w in r["weeks"]
    ]
    lines += _table(("Week", "Start", "Sample", "Coverage %", "Long tail %"), rows)
    cps = ", ".join(f"week {c['week']} ({c['start'][:10]})" for c in r["change_points"])
    t, m = r["trend_weeks_14_51"], r["coverage_mean"]
    lines += [
        "",
        (
            f"Mean coverage: weeks 1-13 {f(m['in_sample_weeks_1_13'])}, weeks 14-51 "
            f"{f(m['out_of_sample_weeks_14_51'])}."
        ),
        "",
        (
            f"Change points (weeks 14-51 long tail): {cps or 'none'}; penalty "
            f"{f(r['segmentation']['penalty'])}."
        ),
        "",
        (
            f"Trend (weeks 14-51 long tail): Theil-Sen slope {f(t['theil_sen_slope'])} "
            f"per week (95% {f(t['theil_sen_slope_95_low'])} to "
            f"{f(t['theil_sen_slope_95_high'])}); Kendall tau {f(t['kendall_tau'])}, "
            f"nominal p {f(t['kendall_p_nominal'])}."
        ),
        "",
        "### Figures",
        "",
        (
            f"![Histogram per arm of the {e['n_perm']} permutation-null ARIs with the "
            f"observed Ward ARI and the null 95th percentile marked]"
            f"({FIG_LINK}/{FIGURES['fig1']})"
        ),
        "",
        "Figure 1: Primary Ward ARI against the shared permutation null, per arm.",
        "",
        (
            "![Weekly Radar allowlist coverage over 51 weeks, in-sample weeks 1-13 "
            "shaded, with change points on weeks 14-51 marked as dashed lines]"
            f"({FIG_LINK}/{FIGURES['fig2']})"
        ),
        "",
        (
            "Figure 2: Radar allowlist coverage, in-sample vs out-of-sample, with "
            "change points."
        ),
        "",
        (
            "![Two-dimensional PCA of each arm, points colored by Ward cluster at k = 7 "
            f"and shaped by operator]({FIG_LINK}/{FIGURES['fig3']})"
        ),
        "",
        "Figure 3: 2-D PCA per arm, colored by Ward cluster, operator as marker shape.",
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


def render_figures(e, plots, labels, fig_dir):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    from sklearn.decomposition import PCA

    fig_dir.mkdir(parents=True, exist_ok=True)
    arms = sorted(plots)

    def style(ax, title):
        ax.set_title(title, fontsize=10, loc="left")
        ax.grid(True, linestyle="--", alpha=0.4, zorder=0)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=8.5)

    def save(fig, key):
        fig.savefig(fig_dir / FIGURES[key], dpi=DPI, metadata={"Software": None})
        plt.close(fig)

    fig, axes = plt.subplots(1, len(arms), figsize=(11, 4.2), layout="constrained")
    for ax, arm in zip(axes, arms):
        p = e["primary"][arm]
        ax.hist(plots[arm]["null"], bins=40, color=COLORS[0], alpha=0.8, zorder=3)
        ax.axvline(p["ari"], color=COLORS[3], lw=2, label="observed ARI", zorder=4)
        ax.axvline(p["null_q95"], color="#555555", ls="--", label="null q95", zorder=4)
        style(ax, f"{arm}: p = {p['p']:.4f}, Holm p = {p['p_holm']:.4f}")
        ax.set_xlabel("ARI", fontsize=9)
        ax.legend(fontsize=8, frameon=False)
    axes[0].set_ylabel("permutations", fontsize=9)
    save(fig, "fig1")

    r = e["radar"]
    weeks = [w["week"] for w in r["weeks"]]
    coverage = [w["coverage"] for w in r["weeks"]]
    fig, ax = plt.subplots(figsize=(9, 4.2), layout="constrained")
    ax.axvspan(0.5, IN_SAMPLE_WEEKS + 0.5, color="#999999", alpha=0.2, zorder=1)
    ax.plot(
        weeks[:IN_SAMPLE_WEEKS],
        coverage[:IN_SAMPLE_WEEKS],
        "o-",
        ms=3,
        color=COLORS[1],
        label="in-sample (weeks 1-13)",
        zorder=3,
    )
    ax.plot(
        weeks[IN_SAMPLE_WEEKS:],
        coverage[IN_SAMPLE_WEEKS:],
        "o-",
        ms=3,
        color=COLORS[0],
        label="out-of-sample (weeks 14-51)",
        zorder=3,
    )
    for cp in r["change_points"]:
        ax.axvline(cp["week"] - 0.5, color=COLORS[3], ls="--", zorder=2)
    style(ax, "Allowlist coverage (% of AI-bot requests); dashed: change points")
    ax.set_xlabel("week", fontsize=9)
    ax.legend(fontsize=8, frameon=False)
    save(fig, "fig2")

    operators = sorted(set(labels))
    fig, axes = plt.subplots(1, len(arms), figsize=(11, 4.6), layout="constrained")
    for ax, arm in zip(axes, arms):
        proj = PCA(n_components=2, random_state=0).fit_transform(plots[arm]["matrix"])
        ward = plots[arm]["ward"]
        for j, op in enumerate(operators):
            idx = [i for i, label in enumerate(labels) if label == op]
            ax.scatter(
                proj[idx, 0],
                proj[idx, 1],
                marker=MARKERS[j % len(MARKERS)],
                c=[COLORS[ward[i] % len(COLORS)] for i in idx],
                s=30,
                edgecolors="k",
                linewidths=0.4,
                zorder=3,
            )
        style(ax, f"{arm}: color = Ward cluster (k = {e['primary_k']})")
        ax.set_xlabel("PC1", fontsize=9)
        ax.set_ylabel("PC2", fontsize=9)
    handles = [
        Line2D(
            [],
            [],
            ls="",
            marker=MARKERS[j % len(MARKERS)],
            color="#999999",
            markeredgecolor="k",
            label=op,
        )
        for j, op in enumerate(operators)
    ]
    axes[-1].legend(
        handles=handles,
        title="operator",
        fontsize=7,
        title_fontsize=7,
        frameon=False,
        loc="upper left",
        bbox_to_anchor=(1, 1),
    )
    save(fig, "fig3")


def environment(pinned):
    packages = {name: metadata.version(name) for name in sorted(pinned["packages"])}
    deviations = [
        f"{name} {got} differs from pinned {pinned['packages'][name]}"
        for name, got in packages.items()
        if got != pinned["packages"][name]
    ]
    return {"packages": packages, **platform_info()}, deviations


def platform_info():
    return {
        "machine": platform.machine(),
        "python": f"{sys.version_info[0]}.{sys.version_info[1]}",
        "sys_platform": sys.platform,
    }


def platform_mismatches(pinned):
    got = platform_info()
    return [f"{k}: {got[k]} != {pinned[k]}" for k in sorted(got) if got[k] != pinned[k]]


def write_outputs(e, plots, labels, out_dir, fig_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO()
    json.dump(rnd(e), buffer, allow_nan=False, sort_keys=True, indent=2)
    (out_dir / "endpoints.json").write_text(buffer.getvalue() + "\n", encoding="ascii")
    (out_dir / "findings.md").write_text(render_findings(e), encoding="ascii")
    render_figures(e, plots, labels, fig_dir)


def check_design(labels, params):
    """Fail closed unless n_records == sealed == 36 and primary_k == n classes."""
    n_records, n_classes = len(labels), len(set(labels))
    if not n_records == params["n_records"] == pilot.EXPECTED_RECORDS:
        raise AnalysisError(f"{n_records} records != sealed {params['n_records']}")
    if not params["primary_k"] == n_classes == params["n_classes"]:
        raise AnalysisError(
            f"sealed primary_k {params['primary_k']} != {n_classes} operator classes"
        )


def sealed_data(params):
    """Real inputs: records ordered by agent id ascending, both arms, Radar weeks."""
    radar = verify()
    records, _ = features.select_records(features.load_agents())
    records = sorted(records, key=lambda agent: agent["id"])
    check_design([agent["operator"] for agent in records], params)
    allowlist = [entry["user_agent"] for entry in pilot.radar_allowlist(radar)]
    if allowlist != params["radar"]["allowlist"]:
        raise AnalysisError(f"recomputed allowlist {allowlist} != sealed")
    stoplist = features.build_stoplist(records)
    arms = {
        arm: features.vectorize(
            [features.build_bag(agent, arm, stoplist) for agent in records]
        )[1]
        for arm in features.ARMS
    }
    labels = [agent["operator"] for agent in records]
    ids = [agent["id"] for agent in records]
    return {"arms": arms, "ids": ids, "labels": labels, "radar": radar}


def synthetic_data(seed=0):
    """Planted 7-class fixture (arm A separable, arm B noise) and a Radar step."""
    rng = np.random.default_rng(seed)
    sizes = (10, 9, 4, 4, 3, 3, 3)
    labels = [f"op{c}" for c, size in enumerate(sizes) for _ in range(size)]
    centers = np.eye(len(sizes))[[int(label[2:]) for label in labels]]
    planted = centers + rng.normal(0, 0.02, centers.shape)
    noise = np.random.default_rng(seed + 1).normal(size=(len(labels), 8))
    start = datetime.date(2025, 12, 22)
    weeks = [f"{start + datetime.timedelta(weeks=i)}T00:00:00Z" for i in range(51)]
    shift = np.where(np.arange(51) < 30, 0.0, 15.0) + rng.normal(0, 0.5, 51)
    series = {f"Bot{i}": [s] * 51 for i, s in enumerate((30.0, 25.0, 15.0, 10.0, 8.0))}
    series |= {f"Tail{i}": [4.0] * 51 for i in range(3)}
    series["Bot0"] = list(30.0 - shift)
    series["Tail0"] = list(4.0 + shift)
    return {
        "arms": {
            "names_included": planted / np.linalg.norm(planted, axis=1)[:, None],
            "identity_stripped": noise / np.linalg.norm(noise, axis=1)[:, None],
        },
        "ids": [f"agent-{i:02d}" for i in range(len(labels))],
        "labels": labels,
        "radar": {"series": series, "weeks": weeks},
    }


def synthetic_selftest():
    data = synthetic_data()
    params = {
        "alpha": 0.05,
        "dbscan": {arm: {"eps": 0.2, "min_samples": 3} for arm in data["arms"]},
        "kmeans": {"n_init": 10, "random_state": 0},
        "n_perm": 999,
        "primary_k": 7,
        "radar": {
            "allowlist": [e["user_agent"] for e in pilot.radar_allowlist(data["radar"])]
        },
        "seed": 0,
    }
    outputs = []
    for _ in range(2):
        e, plots = analyze(data, params)
        e["deviations"] = []
        out = pathlib.Path(tempfile.mkdtemp())
        write_outputs(e, plots, data["labels"], out, out)
        outputs.append({p.name: p.read_bytes() for p in sorted(out.iterdir())})
    checks = {
        "planted ARI is 1.0": e["primary"]["names_included"]["ari"] == 1.0,
        "planted p is 1/(1+N)": e["primary"]["names_included"]["p"] == 1 / 1000,
        "planted arm rejects H0": e["primary"]["names_included"]["reject_h0"],
        "noise arm retains H0": not e["primary"]["identity_stripped"]["reject_h0"],
        "radar step found at week 31": [c["week"] for c in e["radar"]["change_points"]]
        == [31],
        "outputs byte-identical across runs": outputs[0] == outputs[1],
        "five outputs written": len(outputs[0]) == 5,
    }
    failed = [name for name, ok in checks.items() if not ok]
    for name in failed:
        print(f"error: selftest check failed: {name}", file=sys.stderr)
    if not failed:
        print(f"ok: synthetic selftest passed ({len(checks)} checks)")
    return 1 if failed else 0


def sealed_run(out_dir, fig_dir):
    mismatches = seal.verify()
    if mismatches:
        for path in mismatches:
            print(f"error: seal mismatch: {path}", file=sys.stderr)
        return 1
    sealed = seal.load()
    wrong = platform_mismatches(sealed["platform"])
    if wrong:
        print(f"error: platform differs from seal: {'; '.join(wrong)}", file=sys.stderr)
        return 1
    params = sealed["params"]
    try:
        data = sealed_data(params)
    except AnalysisError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    e, plots = analyze(data, params)
    e["environment"], e["deviations"] = environment(sealed["platform"])
    write_outputs(e, plots, data["labels"], out_dir, fig_dir)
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
