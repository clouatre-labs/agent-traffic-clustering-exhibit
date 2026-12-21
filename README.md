<div align="center">

# Agent Traffic Clustering Exhibit

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Result](https://img.shields.io/badge/result-sealed-red)](#sealed-endpoints)
[![Corpora](https://img.shields.io/badge/corpora-2-orange)](#corpora)
[![Schema](https://img.shields.io/badge/schema-validated-green)](validate_schema.py)

## Abstract

Does unsupervised clustering of agent and crawler web traffic recover known AI bot operators, and how much request volume sits outside the published allowlists that sites use to admit declared agents? This exhibit answers both questions on two publicly documented, checksum-pinned corpora: Cloudflare Radar AI bot aggregates and the Mintlify agent-traffic corpus. Every corpus is reduced to per-agent records whose feature space is pinned before any analysis: header-presence bits plus an L2-normalized, version-masked user-agent token bag, block-weighted so the maximum Euclidean distance in the concatenated vector is exactly 2. K-means, DBSCAN, and agglomerative Ward cluster the pinned space; agreement with known-operator labels is measured by adjusted Rand index against a 10,000-permutation null under a sealed reading criterion, with k chosen by silhouette argmax. On the labeled Mintlify corpus, operator structure is weak but statistically detectable (k-means ARI 0.0397, p=0.0013; Ward ARI 0.0449, p=0.0002; DBSCAN with the sealed eps is not significant), while on the Radar corpus every family scores ARI 0.0 because each aggregated record carries a unique operator label. Descriptively, the long-tail share of Radar AI bot request volume outside a pinned top-5 user-agent allowlist falls from 0.3591 to 0.3373 across the pinned four-week window: roughly a third of AI bot traffic remains outside the published allowlists. The primary result is sealed before analysis; all other findings are descriptive.

</div>

## Status

**Sealed primary result: read.** The primary endpoint (adjusted Rand index against known-operator labels, tested against a 10,000-permutation null) was read in the sealed-run phase; see Table 2. Everything below the primary line is descriptive: silhouette curves, cluster structure, and allowlist-volume change-point descriptions carry no inferential claim. See [METHODOLOGY.md](METHODOLOGY.md) for the pre-registered protocol and [results/findings.md](results/findings.md) for the sealed findings.

## Corpora

*Table 1: Checksum-pinned corpora. Raw per-agent records live in [results/raw/](results/raw/); pins live in [seal/pins.json](seal/pins.json).*

| Corpus | Source | Pin | Records |
| --- | --- | --- | --- |
| Cloudflare Radar AI bot aggregates | `https://api.cloudflare.com/client/v4/radar/ai/bots/summary/user_agent` (params `dateRange=28d&format=json&limit=50`, retrieved 2026-12-20) | sha256 `6f97669bde868f2051bda87bc222a4e7644065b8309e9056e6394195cadea6c3` | 9 |
| Mintlify agent-traffic | `mintlify/agent-traffic`, `data/agents.json` at commit `ee1bc00a8c11086c5ddd853f871b8434f8531d0c` (retrieved 2026-12-20) | sha256 `64bb2b241797d3645f210541fc5d46777af6759a383d9033e8cacf59fdf91800` | 98 |

## Sealed endpoints

*Table 2: Sealed endpoints, re-derived from the committed raw records via `uv run python scripts/analyze.py --sealed-run`; see [results/sealed-endpoints.json](results/sealed-endpoints.json) and [results/findings.md](results/findings.md).*

| Endpoint | Value | Note |
| --- | --- | --- |
| k* (silhouette argmax, k=2..12) | Mintlify 5, Radar 2 | descriptive |
| ARI k-means (Mintlify) | 0.0397, p=0.0013 | primary, significant at alpha=0.05 |
| ARI Ward (Mintlify) | 0.0449, p=0.0002 | primary, significant at alpha=0.05 |
| ARI DBSCAN (Mintlify) | 0.0007, p=0.4592 | primary, not significant |
| ARI, all families (Radar) | 0.0000 | labeling artifact: unique operator per record |
| Long-tail share of Radar AI bot volume outside the pinned top-5 allowlist | 0.3591 -> 0.3373 | co-primary, descriptive, pinned 4-week Radar window |

## Phases

*Table 3: Phases of the exhibit.*

| Phase | Question | Status | Findings |
| --- | --- | --- | --- |
| bootstrap | Are both corpora ingestable, checksum-pinned, and schema-valid? | complete | [results/raw/](results/raw/), [seal/](seal/) |
| pilot | Does the plumbing run end to end on a real slice without unsealing anything? | complete | [results/pilot/](results/pilot/) |
| seal | Are the pinned feature space, algorithms, k rule, and endpoints frozen before the full run? | complete | [seal/](seal/) |
| sealed run | Does the pinned clustering agree with known-operator labels beyond chance? | complete | [results/sealed-endpoints.json](results/sealed-endpoints.json), [results/findings.md](results/findings.md) |
| findings | What does the sealed agreement, and the descriptive structure, say about undeclared and impersonating AI bots? | complete | [results/findings.md](results/findings.md) |

## Figures

![Scatter plots of each corpus in 2-D principal-component space of the pinned primary feature space. Points are colored by predicted k-means cluster and shaped by known-operator label.](figures/fig1-pca-cluster-map.png)

*Figure 1: 2-D PCA cluster map of the pinned primary space, colored by predicted cluster with operator labels as shape markers; one-column operator legends sit outside each panel. Concordant color-shape pairing indicates agreement between clustering and labels; the Mintlify corpus shows weak concordance, consistent with the small primary ARIs in Table 2.*

![Stacked bar chart over the Radar weeks in the pinned window. Each bar shows the fraction of request volume inside the pinned top-5 user-agent allowlist (bottom) versus the long-tail share outside the allowlist (top).](figures/fig2-allowlist-coverage.png)

*Figure 2: Allowlist coverage over the pinned four-week Radar window, with per-week inside and long-tail share value labels and a percent-formatted axis. The long-tail share outside the pinned top-5 allowlist falls from 0.3591 to 0.3373; the movement is descriptive, with no causal claim.*

![Heatmaps of the five header-presence bits per predicted cluster. Cell value is the fraction of records in the cluster with that bit set; the Radar corpus is uniformly zero because its aggregates do not expose header presence.](figures/fig3-header-signature-heatmap.png)

*Figure 3: Header-signature heatmap per predicted cluster, with per-cell values annotated on a per-panel color range. Header presence separates clusters only on the Mintlify corpus, whose raw records expose headers; the Radar panel is uniformly 0.00, a documented labeling artifact noted in the figure footnote.*

## Repository Layout

- [seal/seal.json](seal/seal.json) and [seal/pins.json](seal/pins.json) - the sealed configuration: pinned feature space, algorithms, k rule, endpoints, and corpus checksums
- [scripts/ingest.py](scripts/ingest.py) - corpus ingestion and checksum pinning
- [scripts/analyze.py](scripts/analyze.py) - sealed analysis; `--plumbing-only` for no-peeking checks, `--sealed-run` for the sealed read
- [results/raw/](results/raw/) - 98 Mintlify and 9 Radar raw per-agent records
- [results/pilot/](results/pilot/) - pilot records, excluded from the primary analysis
- [results/sealed-endpoints.json](results/sealed-endpoints.json) and [results/findings.md](results/findings.md) - sealed outputs
- [figures/](figures/) - the three figures embedded above
- [METHODOLOGY.md](METHODOLOGY.md) - the pre-registered protocol
- [DATA_DICTIONARY.md](DATA_DICTIONARY.md) - the record schema
- [validate_schema.py](validate_schema.py) - schema validation for the raw records

## Reproduction

1. Install [uv](https://docs.astral.sh/uv/) and clone this repository. Reproduce at the pinned repository commit `ff65f1bf0c95cbde54a79cb4c24ff16690ef8444`:

   ```bash
   git checkout ff65f1bf0c95cbde54a79cb4c24ff16690ef8444
   ```

2. Ingest and checksum-pin both corpora (the Radar API reads `CLOUDFLARE_API_TOKEN` from the environment; responses are stored and pinned so nothing live is needed to reproduce):

   ```bash
   uv run python scripts/ingest.py
   ```

3. Run the pipeline in plumbing-only mode (validates schema, cluster counts, and findings-table generation; computes and prints no agreement number):

   ```bash
   uv run python scripts/analyze.py --plumbing-only
   ```

4. Re-derive the sealed endpoints from the committed raw records:

   ```bash
   uv run python scripts/analyze.py --sealed-run
   ```

5. Validate the record schema:

   ```bash
   uv run python validate_schema.py
   ```

The pinned artifacts and their SHA-256 digests live in [seal/](seal/); raw per-agent records live in [results/raw/](results/raw/) and the pilot slice in [results/pilot/](results/pilot/).

## Citing This Work

If you cite this work, see [CITATION.cff](CITATION.cff) or:

Clouatre, Hugues. *Agent Traffic Clustering Exhibit*. Version 0.1.0, released 2026-12-20. Apache-2.0. Dataset, https://github.com/clouatre/agent-traffic-clustering-exhibit.
