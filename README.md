<div align="center">

# Agent Traffic Clustering Exhibit

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Result](https://img.shields.io/badge/result-sealed-red)](#status)
[![Corpora](https://img.shields.io/badge/corpora-2-orange)](DATA_DICTIONARY.md)
[![Schema](https://img.shields.io/badge/schema-validated-green)](validate_schema.py)

</div>

## Abstract

This exhibit clusters agent and crawler web traffic to surface undeclared and
impersonating AI bots. Two publicly documented corpora are ingested and
checksum-pinned: Cloudflare Radar AI bot aggregates and the Mintlify
agent-traffic corpus. Each corpus is reduced to per-agent records whose feature
space is pinned before any analysis: header-presence bits plus an
L2-normalized, version-masked user-agent token bag, block-weighted so the
maximum Euclidean distance in the concatenated vector is exactly 2. K-means,
DBSCAN, and agglomerative Ward cluster the pinned space; agreement with
known-operator labels is measured by adjusted Rand index against a permutation
null under a sealed reading criterion. Volume outside a pinned top-5
user-agent allowlist, per Radar week, is tracked descriptively as a
co-primary signal of undeclared traffic. The primary result is sealed before
analysis; all other findings are descriptive.

## Status

**Sealed primary result: read.** The primary endpoint (adjusted Rand index
against known-operator labels, tested against a 10,000-permutation null) was
read in the sealed-run phase. Operator structure is weak but statistically
detectable on the labeled corpus (k-means ARI 0.0397, p=0.0013; Ward ARI 0.0449,
p=0.0002); DBSCAN with the sealed pilot-quantile eps is not (p=0.46).
Everything below that line is descriptive: cluster structure, silhouette
curves, and allowlist-volume change-point descriptions carry no inferential
claim. See [METHODOLOGY.md](METHODOLOGY.md) for the pre-registered protocol.


## Sealed endpoints

Numbers re-derive from committed raw records via `uv run python scripts/analyze.py --sealed-run`; see [results/sealed-endpoints.json](results/sealed-endpoints.json) and [results/findings.md](results/findings.md).

| Endpoint | Value | Note |
| --- | --- | --- |
| k* (silhouette argmax) | Mintlify 5, Radar 2 | descriptive |
| ARI k-means (Mintlify) | 0.0397, p=0.0013 | significant at alpha=0.05 |
| ARI Ward (Mintlify) | 0.0449, p=0.0002 | significant at alpha=0.05 |
| ARI DBSCAN (Mintlify) | 0.0007, p=0.4592 | not significant |
| ARI (Radar) | 0.0000, all families | labeling artifact: unique operator per record |
| Long-tail allowlist share | 0.3591 -> 0.3373 | descriptive, pinned 4-week Radar window |


## Phases

*Table 1: Phases of the exhibit.*

| Phase | Question | Status | Findings |
| --- | --- | --- | --- |
| bootstrap | Are both corpora ingestable, checksum-pinned, and schema-valid? | complete | [results/raw/](results/raw/), [seal/](seal/) |
| pilot | Does the plumbing run end to end on a real slice without unsealing anything? | complete | [results/pilot/](results/pilot/) |
| seal | Are the pinned feature space, algorithms, k rule, and endpoints frozen before the full run? | complete | [seal/](seal/) |
| sealed run | Does the pinned clustering agree with known-operator labels beyond chance? | pending | sealed until run |
| findings | What does the sealed agreement, and the descriptive structure, say about undeclared and impersonating AI bots? | pending | not yet written |

## Reproduction

1. Install [uv](https://docs.astral.sh/uv/) and clone this repository.
2. Ingest and checksum-pin both corpora (the Radar API reads
   `CLOUDFLARE_API_TOKEN` from the environment; responses are stored and
   pinned so nothing live is needed to reproduce):

   ```bash
   uv run python scripts/ingest.py
   ```

3. Run the pipeline in plumbing-only mode (validates schema, cluster counts,
   and findings-table generation; computes and prints no agreement number):

   ```bash
   uv run python scripts/analyze.py --plumbing-only
   ```

4. Validate the record schema:

   ```bash
   uv run python validate_schema.py
   ```

The pinned artifacts and their SHA-256 digests live in [seal/](seal/); raw
per-agent records live in [results/raw/](results/raw/) and the pilot slice in
[results/pilot/](results/pilot/). See [DATA_DICTIONARY.md](DATA_DICTIONARY.md)
for the record schema.
