# Contributing to TabberHealth

Thank you for helping. TabberHealth is a self-hosted health record for families,
so two things matter more than anything else: **people's records stay on
their own server**, and **the app never guesses about someone's health**.

## Before you start

- **Never put real health data anywhere in this project**: not in code,
  tests, issues, screenshots or pull requests. Use the made-up demo family
  (`tabberhealth demo`) and the report generator in `backend/tabberhealth/demo`.
  README screenshots are made by `scripts/screencast` from that family only.
- For anything larger than a fix, open an issue first so we can agree on the
  approach.
- Security problems go through private reporting: see [SECURITY.md](SECURITY.md).

## Setting up

```bash
cd backend && uv sync
cd web && npm ci
git config core.hooksPath .githooks   # checks every commit for anything personal
```

The hook runs `scripts/check-public.sh`, which also reads words that identify
you (your family's names, your domain) from `~/.config/tabberhealth/private-words`,
one per line. That list stays on your machine, outside the repository.

The backend tests need a Postgres the tests can create a database on:

```bash
TABBERHEALTH_TEST_PG=postgresql://user@127.0.0.1:5432 uv run pytest
```

Run the app with `uv run tabberhealth serve` and `npm run dev` (the web dev server
proxies `/api` to port 8080).

## What a pull request needs

- Tests for what it changes (`backend/tests`), passing.
- `uv run ruff check tabberhealth tests`, `npm run typecheck` and
  `npm run check:tokens` clean. CI runs all of these, plus
  `scripts/check-public.sh`.
- Words on screen that a non-technical family member understands: short,
  plain sentences, no jargon, never alarming without saying what to do.
- No new outbound connections, telemetry or third-party services. Anything
  that sends data off the server must be something the admin chooses, and
  the app must say so where it happens.
- No medical advice: TabberHealth explains and organises; it doesn't diagnose or
  suggest treatment.

## The contributor agreement

TabberHealth is licensed under the AGPL-3.0. So that the project can keep
choosing its licence (for example to offer a commercial licence alongside the
AGPL, or to change licence later), contributions are accepted under the
[Contributor License Agreement](CLA.md). You keep the copyright in your work.
Agree to it by ticking the box in the pull request template; a pull request
without it can't be merged.

## Releasing (maintainer)

1. Set the new version in `backend/tabberhealth/__init__.py`,
   `backend/pyproject.toml` and `web/package.json`.
2. Move the `[Unreleased]` notes in CHANGELOG.md under the new version.
3. Commit, then tag and push: `git tag v0.2.0 && git push origin v0.2.0`.
   The release workflow checks the tag matches the code, publishes the image
   and creates the GitHub release from the changelog.
