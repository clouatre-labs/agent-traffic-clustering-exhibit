# AGENTS.md

AI agent instructions for the agent-traffic-clustering-exhibit repository.

## Scope

This is a sealed, pre-registered scientific exhibit. The protocol in `seal/seal.json`
and the methodology in `METHODOLOGY.md` are immutable after the seal: never edit
`seal/`, `results/`, or the pinned analysis parameters to change a result.

## Hard rules

- ASCII only in commits and content (Cloudflare Workers rejects non-ASCII in adjacent deployments).
- Commits: `git commit -S --signoff -m "type(scope): subject"` (Conventional Commits vocabulary).
- Branch through PRs; main is squash-only via the `protect-main` ruleset. Never push directly to main.
- The seal is one-way: any methodology change invalidates the sealed run and requires a new
  pre-registration (new seal file), never an edit to the existing one.
- No cluster/label agreement number may be computed outside the committed analysis script
  (`scripts/analyze.py`), and never before `seal/seal.json` is satisfied.
- v2: the only agreement path is `python -m scripts.v2.analyze --sealed-run`, executed only in CI
  (`.github/workflows/sealed-run-v2.yml`) after `seal/v2/seal.json` is merged; locally, run only
  `--synthetic-selftest`. `seal/v2/` is immutable; `python -m scripts.v2.seal --verify` must pass.
- v3: the only analysis path is `python -m scripts.v3.analyze --sealed-run`, executed only in CI
  (`.github/workflows/sealed-run-v3.yml`); locally, run only `--synthetic-selftest`. `seal/v3/` is
  immutable; `python -m scripts.v3.seal --verify` and `python -m scripts.v3.fetch --verify`
  (offline) must pass. `PROTOCOL_v3.md` is frozen before any data fetch; never edit it, `seal/v3/`,
  `results/v3/`, or `figures/v3/` to change a result.
- v4: the only analysis path is `python -m scripts.v4.analyze --sealed-run`, executed only in CI
  (`.github/workflows/sealed-run-v4.yml`); locally, run only `--synthetic-selftest`. `seal/v4/` is
  immutable once written; `python -m scripts.v4.seal --verify` and `python -m scripts.v4.fetch --verify`
  (offline) must pass. `PROTOCOL_v4.md` is frozen before any data fetch; never edit it, `seal/v4/`,
  `results/v4/`, or `figures/v4/` to change a result. Never send server-side `/radar/bots` query
  filters (silently ignored) and never use the deprecated lowercase
  `timeseries_groups/user_agent` path or the `botKind` filter.
  The v4 sealed run executed once in CI (run 50892459091) after the seal was merged; its
  outputs are committed under `results/v4/sealed/` and `figures/v4/` and must never be
  regenerated outside the sealed-run workflow.

## Layout

- `scripts/`: pinned feature extraction, clustering, permutation tests, figures.
- `results/raw/`: checksummed raw per-agent records (do not regenerate in place).
- `results/pilot/`: plumbing-only pilot outputs, excluded from the sealed analysis.
- `results/sealed-endpoints.json`, `results/findings.md`: sealed outputs; regenerate only via
  `scripts/analyze.py --sealed-run`.
- `figures/`: generated only by committed scripts; never hand-edited.
- `DEVIATIONS.md`: disclosure log of v1 audit deviations; record new deviations here, never by editing sealed files.
- `integrity/v1.sha256`: sha256 manifest of every sealed v1 file under `seal/`, `results/`, `figures/`.
- `scripts/v2/`: v2 feature builder, pilot, analysis (`analyze.py`), and seal tool (`seal.py`), all pinned by `seal/v2/seal.json`.
- `seal/v2/seal.json`: v2 pre-registration; sha256 of the protocol, frozen inputs, pilot output, `scripts/v2/`, `pyproject.toml`, `uv.lock`, and the sealed-run workflow, plus pilot-derived parameters.
- `results/v2/sealed/`, `figures/v2/`: v2 sealed outputs; written only by the CI sealed run and re-derived byte-for-byte by the CI v2 Re-derivation job.
- `PROTOCOL_v3.md`: v3 protocol, frozen before the v3 fetch; pinned by `seal/v3/seal.json`.
- `data/v3/`: fresh Radar retrieval and pins; `scripts/v3/`: v3 fetch, analysis, and seal tool, all pinned by `seal/v3/seal.json`.
- `seal/v3/seal.json`: v3 pre-registration; sha256 of the protocol, v2 and v3 inputs, the committed v2 sealed outputs, `scripts/v2/` and `scripts/v3/`, `pyproject.toml`, `uv.lock`, and the sealed-run workflow.
- `results/v3/sealed/`, `figures/v3/`: v3 sealed outputs; written only by the CI sealed run and re-derived byte-for-byte by the CI v3 Re-derivation job.
- `PROTOCOL_v4.md`: v4 protocol, frozen before the v4 fetch; pinned by `seal/v4/seal.json` (written at freeze time).
- `scripts/v4/`: v4 fetch, analysis, and seal tool, all pinned by `seal/v4/seal.json`.
- `data/v4/`: v4 catalog, timeseries, and ai-robots.txt retrieval and pins.
- `results/v4/sealed/`, `figures/v4/`: v4 sealed outputs; written only by the CI sealed run.

## Validation

- `uv run --locked python validate_schema.py --self-test` and `uv run --locked python validate_schema.py results/pilot results/raw` (the CI Schema Check job) must pass before push.
- `sha256sum -c integrity/v1.sha256` (the CI Integrity job) must pass: sealed v1 files never change.
- `uv run --locked python -m scripts.v2.seal --verify` and `uv run --locked python -m scripts.v3.seal --verify` must pass: sealed v2 and v3 files never change.
- Reproduction: exact pinned commits and sha256 pins in `seal/pins.json`, `METHODOLOGY.md`, `data/v2/pins.json`, `data/v3/pins.json`, and `PROTOCOL_v3.md`.
- `uv run --locked python -m scripts.v4.seal --verify` must pass once `seal/v4/seal.json` is written: sealed v4 files never change.

## Issues and pull requests

Before writing an issue or PR body, run `gh repo view --json issueTemplates,pullRequestTemplates` and fill in every heading of the matching template. Templates are inherited from [clouatre-labs/.github](https://github.com/clouatre-labs/.github), so this repo has no copies.
