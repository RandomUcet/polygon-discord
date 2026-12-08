# POLYGON / Community operating system

**Development branch — working target 3.0, not a stable release. Do not deploy this branch to the existing server.** The existing Discord app, token, server, installer IDs and runtime state remain the migration baseline. Version in runtime remains 2.0.0 until release engineering approves a new version.

## Project

One permanent application for the Czech/Slovak technology community, education, open lab and professional network. See [product scope](docs/PRODUCT.md), [release gates](docs/RELEASE.md), [quality review](docs/QUALITY.md) and [integration evidence](docs/INTEGRATION.md). All original gates remain binding.

## Local development (no token or live Discord required)

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s . -p 'test_*.py' -v
python scripts/smoke_runtime.py
python -m unittest discover -s installer -v
docker build -t polygon:dev .
```

These are offline/simulated-interaction checks, not live acceptance. CI covers Python 3.11–3.13, installer and Docker.

## Service discovery

- /polygon and /napoveda: unified navigator.
- /ticket and /desk: private support, lifecycle and audit. New closure retains a read-only room rather than deleting it; closed-room retention and capacity need final review.
- /moderace: warnings, timeout cases, appeals.
- /redakce and redakcni-* commands: independent editorial approval and scheduled publication.
- /observatory, /znalosti, /vyzvy: reviewed source candidates, knowledge and educational challenges.
- /napady, /akce, /voice, /oceneni, /prehledy: community services.
- /system: diagnostics, permissions projection, infrastructure, automation, workers. Owner-only commands remain private.

Feature documentation describes capabilities and limitations. Optional external feeds, infrastructure endpoints and event DM delivery are disabled by default; live verification required. No fake infrastructure metrics, no mandatory message content intent. Do not remove Administrator solely based on an offline projection.

## Staging launch

[Staging guide](docs/STAGING.md): the development entrypoints require an explicitly confirmed non-production guild, separate installer maps and guild-bound data. The known production guild is hard blocked before Discord login. Use a fresh private staging server and stop the existing bot before starting this candidate with the same application.

## State and release

[Recovery](docs/RECOVERY.md) documents offline snapshot/verify/restore. Never commit tokens, private data, state or backups. Restore produces a separate directory and cannot undo Discord-side mutations. Do not start two hosts with different copies of the same state and token. Production rollout instructions will be finalized only after actual staging, backup/restore and rollback validation. No new installation or version is requested now.

[Offline upgrade rehearsal](docs/UPGRADE.md) prepares a separate migration candidate without connecting to Discord. This is not a stable installer or production cutover.

Development ZIP artifacts are built and tested in CI; see [PACKAGE.md](docs/PACKAGE.md). They are not approved for production deployment.

[Read-only Discord preflight](docs/PREFLIGHT.md) compares a verified offline snapshot with live REST data without starting the bot or changing the server.

## First look — Preview bundle
Download the commit-bound `polygon-preview-<sha>` Actions artifact from a successful push CI. Extract both ZIP layers if necessary. It includes the matching fresh-server installer and `preview.py`. With Python 3.11–3.13, create a private test guild, invite the existing app using `python3 preview.py --invite APPLICATION_ID`, stop the other bot runtime, then run `python3 preview.py`. Enter the test guild ID and the existing bot token locally. The wizard preflights and installs only if no verified marker exists; later launches reuse the same local state. Optional integrations are not inherited. No production deployment. See docs/STAGING.md.
