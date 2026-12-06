# POLYGON — Community operating system

## Product decisions
One Discord application and token. Existing role/channel/message IDs are stable; runtime does not recreate the server. Czech/Slovak first, no paid member tier, no XP for chat spam. Public community, education, laboratories and inter-school/professional network. Czech language for guidance and error messages; established technology terms in English. No fake infrastructure statistics. Official graphical assets are pending approval.

## Next consolidated release (working target 3.0; NOT a release)

| Workstream | Scope | Acceptance |
|---|---|---|
| Platform | single application, settings, migrations, backup/restore, process lock, readiness, least privilege | upgrade from running 1.0/2.0 without lost IDs, repeatable setup, no Administrator at steady state |
| Experience | welcome, onboarding, role selection, directory, panels, consistent visual language and help | every flow explains purpose, audience, steps, privacy and recovery; persistent views and validation |
| Community Desk | typed forms, ownership, triage, transfer, reasons, history, closure/reopen and retention | permission isolation, restart and concurrent actions tested; no unnecessary collection of personal data |
| Moderation | incident intake, actions and appeals, audit, queue, safety escalations | actor/target hierarchy, explicit confirmation, no public exposure, test with ordinary member and moderator |
| Editorial & Observatory | drafts, independent approval, scheduling, source attribution, deduplication, security/technology digests | no publication without approved content; feed timeouts and malformed data handled, no private-source leaks |
| Knowledge | searchable Czech catalog, suggestions, article review, resources, links to forum posts | durable author attribution, explicit publication consent/licence, no automatic copying of private messages |
| Community | suggestions, votes, feedback, events, achievements, starboard | opt-in, anti-abuse limits, no popularity-based access escalation, reporting/removal path |
| Voice | temporary rooms, owner controls, privacy, cleanup | permissions tested, restart recovery, no deletion of unmanaged rooms |
| Challenges | curated lab/CTF tasks, submissions, feedback and scoreboard | isolated authorized labs; no production access; anti-spam, no answers leaked |
| Integrations | public GitHub release information, CYLAB/CYRIS/intranet status and CzechCybertron | documented allowlisted adapters; read-only by default; no credentials in Discord; real integration or explicit unavailable |
| Delivery | CI, operational docs, signed-off migration, staging and live acceptance | all gates in RELEASE.md pass; publish a single stable release rather than daily ZIP files |

Do not treat this table as implemented scope. No stable version 3.0 has been created. Integration credentials and APIs, staging guild and real brand assets remain external prerequisites. No scope reduction by relabeling missing features as complete; changes require an explicit documented decision.
