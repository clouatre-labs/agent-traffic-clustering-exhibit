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

## Layout

- `scripts/`: pinned feature extraction, clustering, permutation tests, figures.
- `results/raw/`: checksummed raw per-agent records (do not regenerate in place).
- `results/pilot/`: plumbing-only pilot outputs, excluded from the sealed analysis.
- `results/sealed-endpoints.json`, `results/findings.md`: sealed outputs; regenerate only via
  `scripts/analyze.py --sealed-run`.
- `figures/`: generated only by committed scripts; never hand-edited.
- `DEVIATIONS.md`: disclosure log of v1 audit deviations; record new deviations here, never by editing sealed files.
- `integrity/v1.sha256`: sha256 manifest of every sealed v1 file under `seal/`, `results/`, `figures/`.

## Validation

- `uv run --locked python validate_schema.py --self-test` and `uv run --locked python validate_schema.py results/pilot results/raw` (the CI Schema Check job) must pass before push.
- `sha256sum -c integrity/v1.sha256` (the CI Integrity job) must pass: sealed v1 files never change.
- Reproduction: exact pinned commits and sha256 pins in `seal/pins.json` and `METHODOLOGY.md`.
