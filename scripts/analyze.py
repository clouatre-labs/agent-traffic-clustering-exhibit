"""
Analysis pipeline for the pinned clustering protocol.

Modes:
- --plumbing-only: validates schema conformance, checks non-empty cluster
  counts, and generates the findings table. Computes and prints NO
  cluster/label agreement number (no ARI, no contingency of clusters versus
  labels). This is the only mode allowed before seal.json is committed.
- (default, after seal) reserved for the sealed run; refuses to run unless
  seal.json exists.

Usage:
    uv run python scripts/analyze.py --plumbing-only [--records DIR]...
"""

import argparse
import json
import math
import pathlib
import sys
import warnings

warnings.filterwarnings("ignore", message=".*unique classes is greater than 50%.*")

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
SEAL_DIR = REPO_ROOT / "seal"
SEAL_ARTIFACTS = SEAL_DIR / "artifacts"
sys.path.insert(0, str(REPO_ROOT))
import validate_schema  # noqa: E402

HEADER_BITS = validate_schema.HEADER_BITS
K_RANGE = range(2, 13)
DBSCAN_QUANTILES = (0.10, 0.90)


def load_records(paths):
    envelopes = []
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            envelopes.append(json.load(handle))
    return envelopes


def build_primary_space(records):
    """Pinned primary space with block weighting (max Euclidean distance 2)."""
    import numpy as np
    from sklearn.preprocessing import normalize

    tokens = sorted({t for r in records for t in r["user_agent_token_bag"]})
    b = len(HEADER_BITS)
    bit_block = []
    token_block = []
    for r in records:
        bag = r["user_agent_token_bag"]
        token_block.append([float(bag.get(t, 0)) for t in tokens])
        bit_block.append([1.0 if r["header_bits"][bit] else 0.0 for bit in HEADER_BITS])
    bits = np.asarray(bit_block, dtype=float) / math.sqrt(b)
    toks = normalize(np.asarray(token_block, dtype=float), norm="l2", axis=1)
    return np.hstack([bits, toks])


def rank_features(values):
    import numpy as np

    arr = np.asarray(values, dtype=float)
    order = arr.argsort().argsort().astype(float)
    n = len(arr) - 1 if len(arr) > 1 else 1
    return order / n


def build_secondary(records):
    import numpy as np

    fields = ["records_per_day_p50", "records_per_day_p90", "records_per_day_p99"]
    cols = []
    for field in fields:
        values = [r["cadence"][field] if r.get("cadence") else 0.0 for r in records]
        cols.append(rank_features(values))
    return np.column_stack(cols)


def cluster_counts(space):
    """Run the pinned algorithms and return non-empty cluster counts only."""
    import numpy as np
    from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans
    from sklearn.metrics import pairwise_distances

    counts = {}
    dists = pairwise_distances(space)
    offdiag = dists[~np.eye(dists.shape[0], dtype=bool)]
    lo, hi = np_quantiles(offdiag, DBSCAN_QUANTILES)
    eps = round(float(lo + (hi - lo) / 2.0), 6)
    db = DBSCAN(eps=eps, min_samples=2).fit(space)
    counts["dbscan"] = len({l for l in db.labels_ if l != -1})

    best_k, curve = choose_k(space)
    counts["kmeans"] = len({l for l in KMeans(n_clusters=best_k, n_init=10, random_state=0).fit(space).labels_})
    counts["ward"] = len({l for l in AgglomerativeClustering(n_clusters=best_k).fit(space).labels_})
    return counts, best_k, curve, eps


def np_quantiles(values, qs):
    import numpy as np

    return [float(np.quantile(values, q)) for q in qs]


def choose_k(space):
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    curve = {}
    for k in K_RANGE:
        if k >= len(space):
            break
        labels = KMeans(n_clusters=k, n_init=10, random_state=0).fit(space).labels_
        curve[k] = float(silhouette_score(space, labels))
    best_k = max(curve, key=curve.get)
    return best_k, curve


def findings_table(named_envelopes, cluster_counts_by_corpus, best_k_by_corpus):
    lines = [
        "| Corpus | Records | Known-operator labels | k | k-means clusters | DBSCAN clusters | Ward clusters |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, envelope in named_envelopes:
        records = envelope["records"]
        n_labels = len({r["operator_label"] for r in records})
        cc = cluster_counts_by_corpus[name]
        lines.append(
            f"| {name} | {len(records)} | {n_labels} | {best_k_by_corpus[name]} | "
            f"{cc['kmeans']} | {cc['dbscan']} | {cc['ward']} |"
        )
    return "\n".join(lines)


def run_sealed(records_by_corpus, seal):
    """Sealed run: endpoints computed here, inside the committed script only."""
    import numpy as np
    from sklearn.cluster import DBSCAN, AgglomerativeClustering, KMeans
    from sklearn.metrics import adjusted_rand_score

    rng = np.random.default_rng(seal["permutation_null"]["seed"])
    n_perm = seal["permutation_null"]["n"]
    alpha = seal["permutation_null"]["alpha"]

    endpoints = {}
    fit_by_corpus = {}
    for name, records in records_by_corpus.items():
        space = build_primary_space(records)
        best_k, curve = choose_k(space)
        y_true = np.array([r["operator_label"] for r in records])
        eps = seal["dbscan"][name]["eps"]
        min_samples = seal["dbscan"][name]["min_samples"]
        fits = {
            "kmeans": KMeans(n_clusters=best_k, n_init=10, random_state=0).fit(space),
            "dbscan": DBSCAN(eps=eps, min_samples=min_samples).fit(space),
            "ward": AgglomerativeClustering(n_clusters=best_k).fit(space),
        }
        family_endpoints = {}
        for alg, model in fits.items():
            observed = float(adjusted_rand_score(y_true, model.labels_))
            permuted = np.empty(n_perm)
            for i in range(n_perm):
                permuted[i] = adjusted_rand_score(rng.permutation(y_true), model.labels_)
            p_value = float((1 + int((permuted >= observed).sum())) / (1 + n_perm))
            family_endpoints[alg] = {
                "ari": observed,
                "permutation_p": p_value,
                "significant": p_value < alpha,
            }
        secondary = None
        if all(r.get("cadence") for r in records):
            sec_space = build_secondary(records)
            sec_fits = {
                "kmeans": KMeans(n_clusters=best_k, n_init=10, random_state=0).fit(sec_space),
                "dbscan": DBSCAN(eps=eps, min_samples=min_samples).fit(sec_space),
                "ward": AgglomerativeClustering(n_clusters=best_k).fit(sec_space),
            }
            secondary = {
                alg: float(adjusted_rand_score(y_true, m.labels_)) for alg, m in sec_fits.items()
            }
        endpoints[name] = {
            "k_star": best_k,
            "silhouette_curve": {str(k): v for k, v in curve.items()},
            "primary": family_endpoints,
            "sensitivity_secondary": secondary,
            "dbscan": {"eps": eps, "min_samples": min_samples},
        }
        fit_by_corpus[name] = {
            "space": space,
            "labels": {alg: m.labels_ for alg, m in fits.items()},
            "records": records,
            "k": best_k,
        }
    return endpoints, fit_by_corpus, rng


def co_primary(seal):
    """Weekly fraction of Radar request volume outside the pinned allowlist."""
    import numpy as np

    timeseries_doc = json.loads(
        (SEAL_ARTIFACTS / "radar_timeseries.json").read_bytes()
    )
    series = timeseries_doc["result"]["serie_0"]
    timestamps = series["timestamps"]
    n_hours = len(timestamps)
    weeks = []
    for ua, values in series.items():
        if ua == "timestamps":
            continue
        weekly = []
        for start in range(0, n_hours, 7 * 24):
            chunk = [float(v) for v in values[start : start + 7 * 24]]
            if chunk:
                weekly.append(sum(chunk))
        weeks.append((ua, weekly))
    n_weeks = max(len(w) for _, w in weeks)
    allowlist = set(seal["allowlist_top5_user_agents"])
    inside = []
    outside = []
    for w in range(n_weeks):
        total = sum(vals[w] for _, vals in weeks)
        out = sum(vals[w] for ua, vals in weeks if ua not in allowlist)
        inside.append((total - out) / total)
        outside.append(out / total)
    week_labels = [timestamps[w * 7 * 24][:10] for w in range(n_weeks)]
    wow = np.diff(outside)
    max_jump = int(np.argmax(np.abs(wow)))
    if wow[max_jump] > 0:
        note = (
            f"The largest week-over-week movement in long-tail (outside-allowlist) "
            f"share occurs between the week starting {week_labels[max_jump]} and the "
            f"week starting {week_labels[max_jump + 1]}, where the share rises from "
            f"{outside[max_jump]:.4f} to {outside[max_jump + 1]:.4f}. This is a "
            f"descriptive change-point description only; no causal claim is made."
        )
    else:
        note = (
            f"The largest week-over-week movement in long-tail (outside-allowlist) "
            f"share occurs between the week starting {week_labels[max_jump]} and the "
            f"week starting {week_labels[max_jump + 1]}, where the share falls from "
            f"{outside[max_jump]:.4f} to {outside[max_jump + 1]:.4f}. This is a "
            f"descriptive change-point description only; no causal claim is made."
        )
    return {
        "weeks": week_labels,
        "inside_allowlist": inside,
        "outside_allowlist": outside,
        "change_point_note": note,
    }


def make_figures(fit_by_corpus, co_primary_data):
    """Render the three exhibit figures in the house style (Okabe-Ito palette,
    left-loc panel titles, dashed alpha-0.4 grid behind data, value labels on
    bars, provenance footnote via fig.text).

    Regenerate with:
        uv run python scripts/analyze.py --sealed-run

    Every drawn value is read from committed data: the per-agent records in
    results/raw/ (fitted here under the pinned feature space) and the
    co-primary allowlist shares derived from the committed Radar window.
    Deterministic: no randomness beyond PCA(random_state=0).
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from sklearn.decomposition import PCA

    figures_dir = REPO_ROOT / "figures"
    figures_dir.mkdir(exist_ok=True)

    BLUE, ORANGE, GREEN, VERMILION, PURPLE, SKY, YELLOW, GREY = (
        "#0072B2",
        "#E69F00",
        "#009E73",
        "#D55E00",
        "#CC79A7",
        "#56B4E9",
        "#F0E442",
        "#999999",
    )
    CLUSTER_COLORS = [BLUE, ORANGE, GREEN, VERMILION, PURPLE, SKY, YELLOW, GREY]
    corpora = sorted(fit_by_corpus)
    provenance = (
        "Data: committed raw records in results/raw/ under the pinned feature space "
        "(seal/seal.json); every value is read from committed artifacts."
    )

    def style_axis(ax):
        ax.yaxis.grid(True, linestyle="--", alpha=0.4, zorder=0)
        ax.xaxis.grid(True, linestyle="--", alpha=0.4, zorder=0)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=8.5)

    # Figure 1: 2-D PCA cluster map per corpus. Manual axes reserve a
    # one-column legend gutter to the right of each panel, so no legend can
    # sit on top of a plot or another panel.
    fig = plt.figure(figsize=(14.5, 8.2))
    axes = [
        fig.add_axes([0.055, 0.09, 0.335, 0.78]),
        fig.add_axes([0.585, 0.09, 0.225, 0.78]),
    ]
    markers = "o s D ^ v P X *".split()
    for ax, name in zip(axes, corpora):
        state = fit_by_corpus[name]
        proj = PCA(n_components=2, random_state=0).fit_transform(state["space"])
        clusters = state["labels"]["kmeans"]
        operators = sorted({r["operator_label"] for r in state["records"]})
        marker_of = {op: markers[i % len(markers)] for i, op in enumerate(operators)}
        for op in operators:
            for cluster in sorted(set(clusters)):
                idx = [
                    i
                    for i, r in enumerate(state["records"])
                    if r["operator_label"] == op and clusters[i] == cluster
                ]
                if idx:
                    ax.scatter(
                        proj[idx, 0],
                        proj[idx, 1],
                        c=CLUSTER_COLORS[cluster % len(CLUSTER_COLORS)],
                        marker=marker_of[op],
                        label=op if cluster == clusters[idx[0]] else None,
                        edgecolors="k",
                        linewidths=0.4,
                        s=28,
                        zorder=3,
                    )
        ax.set_title(f"{name} (k={state['k']})", fontsize=10, loc="left")
        ax.set_xlabel("PC1", fontsize=9)
        ax.set_ylabel("PC2", fontsize=9)
        style_axis(ax)
        ax.legend(
            bbox_to_anchor=(1.01, 1.0),
            loc="upper left",
            fontsize=6,
            ncol=1,
            frameon=False,
            markerscale=0.8,
            handlelength=1.2,
            labelspacing=0.2,
            borderaxespad=0.0,
        )
    fig.suptitle("Predicted clusters in 2-D PCA of the pinned primary space", fontsize=11, fontweight="bold")
    fig.text(0.5, 0.006, provenance, ha="center", va="bottom", fontsize=8, style="italic", color="#555555")
    fig.savefig(figures_dir / "fig1-pca-cluster-map.png", dpi=150, bbox_inches="tight", pad_inches=0.3)
    plt.close(fig)

    # Figure 2: allowlist coverage vs long-tail share over the Radar window.
    fig, ax = plt.subplots(figsize=(8, 4.8))
    weeks = co_primary_data["weeks"]
    x = range(len(weeks))
    inside = co_primary_data["inside_allowlist"]
    outside = co_primary_data["outside_allowlist"]
    ax.bar(x, inside, color=BLUE, label="inside pinned top-5 allowlist", zorder=3)
    ax.bar(x, outside, bottom=inside, color=ORANGE, label="outside allowlist (long tail)", zorder=3)
    for i in x:
        ax.text(i, inside[i] / 2, f"{inside[i]:.1%}", ha="center", va="center", fontsize=8.5, color="white", zorder=4)
        ax.text(i, inside[i] + outside[i] / 2, f"{outside[i]:.1%}", ha="center", va="center", fontsize=8.5, color="white", zorder=4)
    ax.set_xticks(list(x))
    ax.set_xticklabels(weeks, fontsize=9)
    ax.set_ylabel("fraction of request volume", fontsize=9)
    ax.set_ylim(0, 1)
    ax.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.set_yticklabels(["0%", "20%", "40%", "60%", "80%", "100%"], fontsize=8.5)
    ax.set_title("Allowlist coverage versus long-tail share, per Radar week", fontsize=10, loc="left")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.02), ncol=2, frameon=False, fontsize=9)
    style_axis(ax)
    fig.text(0.5, 0.012, provenance, ha="center", va="bottom", fontsize=8, style="italic", color="#555555")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(figures_dir / "fig2-allowlist-coverage.png", dpi=150, bbox_inches="tight", pad_inches=0.3)
    plt.close(fig)

    # Figure 3: header-signature heatmap per cluster (corpora with true bits).
    fig, axes = plt.subplots(1, len(corpora), figsize=(6 * len(corpora), 4.2), squeeze=False)
    for ax, name in zip(axes[0], corpora):
        state = fit_by_corpus[name]
        clusters = sorted(set(state["labels"]["kmeans"]))
        grid = []
        for cluster in clusters:
            idx = [i for i, c in enumerate(state["labels"]["kmeans"]) if c == cluster]
            grid.append(
                [
                    sum(1 for i in idx if state["records"][i]["header_bits"][bit]) / len(idx)
                    for bit in HEADER_BITS
                ]
            )
        vmax = max(max(row) for row in grid)
        ax.imshow(grid, cmap="Blues", vmin=0, vmax=vmax, aspect="auto")
        for r in range(len(clusters)):
            for c in range(len(HEADER_BITS)):
                ax.text(
                    c,
                    r,
                    f"{grid[r][c]:.2f}",
                    ha="center",
                    va="center",
                    fontsize=8,
                    color="white" if grid[r][c] > 0.5 * vmax else "#222222",
                )
        ax.set_xticks(range(len(HEADER_BITS)))
        ax.set_xticklabels(HEADER_BITS, fontsize=8)
        ax.set_yticks(range(len(clusters)))
        ax.set_yticklabels([f"cluster {c}" for c in clusters], fontsize=8.5)
        ax.set_title(f"{name} (k={state['k']})", fontsize=10, loc="left")
    fig.suptitle("Header-presence signature per cluster (fraction of records with bit set)", fontsize=11, fontweight="bold")
    fig.text(
        0.5,
        0.012,
        "Radar panel is uniformly 0.00: its aggregates do not expose header presence "
        "(documented labeling artifact). " + provenance,
        ha="center",
        va="bottom",
        fontsize=8,
        style="italic",
        color="#555555",
    )
    fig.tight_layout(rect=(0, 0.05, 1, 0.93))
    fig.savefig(figures_dir / "fig3-header-signature-heatmap.png", dpi=150, bbox_inches="tight", pad_inches=0.3)
    plt.close(fig)

    return [
        "figures/fig1-pca-cluster-map.png",
        "figures/fig2-allowlist-coverage.png",
        "figures/fig3-header-signature-heatmap.png",
    ]


CAVEATS = [
    "Label attribution quality: known-operator labels come from corpus self-description and documented user-agent strings; mislabeled or stale entries propagate directly into the endpoints.",
    "Spoofing both directions: a bot can mimic a declared operator's user-agent string (false association), and a declared operator can be scored as undeclared when its string changes (false separation). The primary endpoint measures agreement between clustering and labels, not ground-truth bot identity.",
    "Radar volume weighting: Radar aggregates are request-volume-weighted, so high-volume operators dominate the summary shares and the co-primary fraction; low-volume agents are underrepresented in the derived records.",
    "Transductive permutation-null scope: the permutation null tests whether the observed agreement is compatible with exchangeable label assignment on this exact record set; it licenses no generalization to unseen agents or future weeks.",
    "Corpus cadence transferability: cadence quantiles exist only for the Radar corpus and are computed from aggregate timeseries, not per-request logs; the sensitivity variant's behavior on Mintlify-like sources is untested and may not transfer.",
]


def write_findings(endpoints, co_primary_data, figure_files):
    lines = [
        "# Sealed Findings",
        "",
        "Generated by `scripts/analyze.py --sealed-run` from the committed raw records in",
        "`results/raw/` and the pinned artifacts in `seal/artifacts/`; every number in this",
        "document re-derives by that committed script. Sealed configuration:",
        "`seal/seal.json` and `seal/pins.json`.",
        "",
        "## Methodology",
        "",
        "The feature space and algorithms are those pre-registered in",
        "[METHODOLOGY.md](METHODOLOGY.md): header-presence bits divided by `sqrt(B)`",
        "concatenated with an L2-normalized, lowercase, version-masked user-agent token",
        "bag (maximum Euclidean distance exactly 2). K-means (n_init=10), DBSCAN with",
        "pilot-quantile `eps`/`min_samples` recorded in `seal/seal.json`, and agglomerative",
        "Ward at the same `k` were fit with scikit-learn 1.7.2, `random_state=0`. `k` is",
        "the silhouette argmax over k = 2..12; the full silhouette curve is reported in",
        "`results/sealed-endpoints.json`. The primary endpoint is the adjusted Rand index",
        "between each pinned clustering and the known-operator labels, tested against a",
        "10,000-permutation null (`numpy.random.default_rng(0)`, alpha = 0.05,",
        "p = (1 + count) / (1 + 10000)). The sensitivity variant places rank-normalized",
        "cadence features in a pinned secondary space. The co-primary endpoint is the",
        "per-Radar-week fraction of request volume outside the pinned top-5 user-agent",
        "allowlist, described without causal claim.",
        "",
        "## Results",
        "",
    ]
    for name, ep in endpoints.items():
        lines.append(f"### {name}")
        lines.append("")
        lines.append(f"- k* = {ep['k_star']}")
        for alg, e in ep["primary"].items():
            lines.append(
                f"- {alg}: ARI = {e['ari']:.4f}, permutation p = {e['permutation_p']:.4f}"
                f" ({'significant at alpha=0.05' if e['significant'] else 'not significant at alpha=0.05'})"
            )
        if ep["sensitivity_secondary"] is not None:
            sec = ", ".join(
                f"{alg} ARI = {v:.4f}" for alg, v in ep["sensitivity_secondary"].items()
            )
            lines.append(f"- sensitivity variant (secondary cadence space, descriptive): {sec}")
        lines.append("")

    lines += [
        "### Co-primary: allowlist coverage over the pinned Radar window",
        "",
        "| Radar week | Inside allowlist | Outside (long tail) |",
        "| --- | --- | --- |",
    ]
    for week, inside, outside in zip(
        co_primary_data["weeks"],
        co_primary_data["inside_allowlist"],
        co_primary_data["outside_allowlist"],
    ):
        lines.append(f"| {week} | {inside:.4f} | {outside:.4f} |")
    lines += ["", co_primary_data["change_point_note"], ""]

    lines += ["## Figures", ""]
    alt_texts = [
        "Scatter plots of each corpus in 2-D principal-component space of the pinned "
        "primary feature space. Points are colored by predicted k-means cluster and "
        "shaped by known-operator label; concordant color-shape pairing indicates "
        "agreement between clustering and labels.",
        "Stacked bar chart over the Radar weeks in the pinned window. Each bar shows "
        "the fraction of request volume inside the pinned top-5 user-agent allowlist "
        "(bottom) versus the long-tail share outside the allowlist (top).",
        "Heatmaps of the five header-presence bits per predicted cluster. Cell value is "
        "the fraction of records in the cluster with that bit set; the Radar corpus is "
        "uniformly zero because its aggregates do not expose header presence.",
    ]
    captions = [
        "Figure 1: 2-D PCA cluster map of the pinned primary space, colored by predicted cluster with operator labels as shape markers.",
        "Figure 2: allowlist coverage versus long-tail share of Radar AI bot request volume over the pinned window, per Radar week.",
        "Figure 3: header-presence signature per predicted cluster, as the fraction of records with each of the five pinned bits set.",
    ]
    for path, alt, caption in zip(figure_files, alt_texts, captions):
        lines.append(f"![{alt}]({path})")
        lines.append("")
        lines.append(f"*{caption}*")
        lines.append("")

    lines += ["## Caveats", ""]
    lines += [f"- {c}" for c in CAVEATS]
    lines.append("")
    out = REPO_ROOT / "results" / "findings.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plumbing-only", action="store_true")
    parser.add_argument("--sealed-run", action="store_true")
    parser.add_argument("--records", action="append", default=[], help="record file or directory")
    parser.add_argument("--findings-out", default=None)
    args = parser.parse_args(argv)

    if args.sealed_run:
        if not (SEAL_DIR / "seal.json").exists():
            sys.exit("refusing sealed run: seal/seal.json not committed")
        raw = REPO_ROOT / "results" / "raw"
        paths = sorted(raw.glob("*_records.json"))
        if not paths:
            sys.exit("error: no raw record files; run scripts/ingest.py first")
        seal = json.loads((SEAL_DIR / "seal.json").read_text(encoding="utf-8"))
        records_by_corpus = {}
        for path in paths:
            envelope = json.loads(path.read_text(encoding="utf-8"))
            records_by_corpus[envelope["corpus"]] = envelope["records"]
        endpoints, fit_by_corpus, _ = run_sealed(records_by_corpus, seal)
        co = co_primary(seal)
        figure_files = make_figures(fit_by_corpus, co)
        endpoints_path = REPO_ROOT / "results" / "sealed-endpoints.json"
        with open(endpoints_path, "w", encoding="utf-8") as handle:
            json.dump(endpoints, handle, indent=2, allow_nan=False)
            handle.write("\n")
        findings_path = write_findings(endpoints, co, figure_files)
        print(f"sealed run complete: {endpoints_path.relative_to(REPO_ROOT)}, "
              f"{findings_path.relative_to(REPO_ROOT)}, {len(figure_files)} figures")
        return 0

    if not args.plumbing_only:
        if not (SEAL_DIR / "seal.json").exists():
            sys.exit(
                "refusing to run: seal.json not committed; use --plumbing-only "
                "until the protocol is sealed"
            )
        sys.exit("sealed run is not implemented in this bootstrap; see METHODOLOGY.md")

    paths = []
    for item in args.records:
        p = pathlib.Path(item)
        if p.is_dir():
            paths += sorted(p.glob("*.json"))
        else:
            paths.append(p)
    if not paths:
        pilot = REPO_ROOT / "results" / "pilot"
        paths = sorted(pilot.glob("*.json")) if pilot.is_dir() else []
    if not paths:
        sys.exit("error: no record files found; run scripts/ingest.py --pilot first")

    schema_failures = []
    for path in paths:
        schema_failures += validate_schema.validate_file(path)
    if schema_failures:
        print("SCHEMA FAILED")
        for line in schema_failures:
            print(f"  {line}")
        return 1
    print(f"schema OK for {len(paths)} file(s)")

    envelopes = load_records(paths)
    counts_by_corpus = {}
    best_k_by_corpus = {}
    curves = {}
    for path, envelope in zip(paths, envelopes):
        name = envelope["corpus"]
        records = envelope["records"]
        space = build_primary_space(records)
        counts, best_k, curve, eps = cluster_counts(space)
        counts_by_corpus[name] = counts
        best_k_by_corpus[name] = best_k
        curves[name] = curve
        empty = [alg for alg, c in counts.items() if c == 0]
        status = "OK" if not empty else f"EMPTY for {empty}"
        print(f"clusters [{name}]: k={best_k} dbscan={counts['dbscan']} "
              f"kmeans={counts['kmeans']} ward={counts['ward']} -> {status}")
        if empty:
            return 1

    table = findings_table(
        [(envelope["corpus"], envelope) for envelope in envelopes],
        counts_by_corpus,
        best_k_by_corpus,
    )
    print(table)
    out = pathlib.Path(args.findings_out) if args.findings_out else REPO_ROOT / "results" / "pilot" / "findings-table.md"
    out.write_text(table + "\n", encoding="utf-8")
    print(f"findings table written to {out.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
