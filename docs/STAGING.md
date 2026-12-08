# Polygon 3.0 — separate staging guild

Development only, not RC or production migration. Keep existing Discord guild and state intact. Use the same application only after stopping every existing bot runtime using its token, including on other hosts. A local lock does not coordinate hosts. No credentials in Git, screenshots or chat.

## Prepare a private test guild

1. Create a new empty Discord server, copy its ID, do not invite real community members. Never use 1579192544305221632.
2. Check out the exact candidate commit in a separate directory. Use its installer/ folder (not an old installer state or production directory).
3. Invite the existing bot application to the new private server with temporary Administrator for Community setup. Use the official installer command `python3 install.py --invite APPLICATION_ID` in installer/. Do not create a second runtime or rotate the production token.
4. From installer/ run `python3 install.py --guild TEST_GUILD_ID --check` then `python3 install.py --guild TEST_GUILD_ID` and type the matching ID. Do not opt in to native AutoMod unless testing that policy; existing rules are not deleted. Verify the installer results and complete the manual checklist in installer/README.md. No production maps or private records copied.
5. Assign test roles deliberately, using synthetic test accounts operated by humans. No public invite. Remove temporary Administrator after scoped permissions have been configured and checked; test the actual required operations without it.

## Start the candidate

From the repository/runtime ZIP root on macOS, Linux or Windows (use your Python executable):

```sh
python3 start.py --guild TEST_GUILD_ID --installer /path/to/staging/installer --data /path/to/staging-runtime
```

All three options required. Confirm the test guild ID; enter token locally at hidden prompt. The data directory must be empty or already have state.json bound to that guild. Both launcher and direct runtime block known production ID, mismatched confirmation, missing maps, nested data/installer paths, unbound nonempty data and offline snapshot/rehearsal directories. The runtime binds empty state before opening databases. These checks are guardrails, not a way to prove a manually copied database is free of production records. Never copy such data.

Direct container launch: copy only the test guild's installer state into ./staging-installer-state, fill both POLYGON_GUILD and POLYGON_STAGING_GUILD in private .env with the same test ID, set token locally, then use `docker compose -p polygon-staging up --build`. Default project and volume are staging-specific; do not reuse a production project or volume. No automatic restart. Optional integrations remain disabled by default; enable only approved test endpoints.

## Verify and stop

Check startup log guild, guild-scoped command sync and panels. Start with PL-01/02/04, UX-01/02/03, then test tickets, moderation, events and the rest of ACCEPTANCE.md. Use actual mobile and desktop. Stop candidate before restarting the existing bot. Do not merge, publish or migrate production based on successful startup. No live test has yet been performed.
## One-bundle Preview
The separate `polygon-preview-<sha>` CI artifact includes matching fresh-server installer code, assets and runtime from the exact commit. Extract the artifact and inner ZIP to a new local directory. Run `python3 preview.py --invite APPLICATION_ID` for the invite URL (temporary Administrator; do not use production guild). Stop existing bot processes, then run `python3 preview.py` and enter test guild ID, confirmation and token locally. The installer does read-only check, then its own typed confirmation and full verified setup; the launcher checks the guild again. On later launches a verified installer marker skips installation. Data stay under `preview-data/<test-id>`, separate from installer state. Optional POLYGON_* environment variables and inherited tokens are removed from subprocess environment. No live verification has occurred. After the first look, perform the role matrix and remove temporary Administrator through the reviewed least-privilege procedure. Production release gates unchanged.

Immediately after login use `/stav` to inspect the five panel initialization results, then `/polygon` and `/zacni`. A connected gateway alone does not prove all panels were attached. If an optional panel is unavailable, custom or archived, preserve it and use the equivalent slash command; review the reported state before recording live acceptance. Startup observations are time-stamped, not ongoing monitoring.

Optional integrations: test approved HTTPS endpoints separately with `python3 gateway.py` after installing runtime requirements in the local environment. This uses no Discord token or connection, prints redacted JSON, and returns nonzero for disabled-only, degraded or failed checks. Preview wizard still deliberately clears inherited optional settings; follow GATEWAY.md for explicitly configured staging launch.

The Preview wizard now supports explicit `--gateway` for testing the three approved read-only Gateway configuration variables only, with a second typed confirmation. No other optional feature settings are inherited. Use the regular wizard without this flag for the default disconnected Preview.
