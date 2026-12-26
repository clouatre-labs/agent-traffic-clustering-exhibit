# Contributing

## Prerequisites

- Install `git`, [`gh`](https://cli.github.com/), [`uv`](https://docs.astral.sh/uv/), and GPG commit signing, with an SSH key registered on GitHub.
- Verify authentication: `ssh -T git@github.com && gh auth status`.

## Commits

Follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat`, `fix`, `docs`, `refactor`, `ci`, `chore`, `test`), GPG-signed with a [DCO](https://developercertificate.org/) sign-off:

```bash
git commit -S --signoff -m "feat(experiments): pre-register <slug>"
```

## Branches & Pull Requests

- Branch from `origin/main` with one logical change per PR:

```bash
git fetch -p
git checkout -b feat/short-description origin/main
```

- Pre-register each experiment (the pinned protocol in `METHODOLOGY.md`) before executing runs; validate records with `uv run python validate_schema.py`.
- Open a PR against `main`, complete the PR template, and address feedback with follow-up commits.
- Required checks on `main`: `DCO` (org) and `CI Result` (aggregates `lint-commits`, golden `security-lint`, and `schema-check`).
- PRs squash-merge only; source branches are deleted automatically after merge.

## Policies

- [AI_POLICY.md](AI_POLICY.md) | [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) | [SECURITY.md](SECURITY.md) | [METHODOLOGY.md](METHODOLOGY.md)

## Issue and PR templates

GitHub fills in the template when you open an issue or pull request in the browser. From the command line, run `gh repo view --json issueTemplates,pullRequestTemplates` first, because `--body` and `--body-file` apply no template. Templates are inherited from [clouatre-labs/.github](https://github.com/clouatre-labs/.github), so this repo has no copies.
