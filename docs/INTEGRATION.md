# Integrated 3.0 development baseline

Created integration/3.0 from 0da647327868e18a35de8bc28a298ca569dd60c2. GitHub compare against main 68ace5b320a54e316c510ab958507a32f4ecef77: 46 commits ahead, 0 behind, 89 changed files; every one of the 17 open feature PR heads is present in that history. No cherry-pick or merge reconstruction needed. Keep feature PRs as review records; main unchanged.

## Current integration work

- Shared worker-cycle health for six background loops, explicit disabled/stopped/stale/failed/completed states; no claim that a completed cycle proves delivery or service health.
- Cancel and await background tasks before SQLite shutdown. Uncertain editorial delivery remains blocked if interrupted; notification outbox keeps uncertain semantics. No automatic blind resend.
- No network polling when all infrastructure adapters are disabled.
- README updated to reflect actual development scope and retained case closure; old 2.0 installation instructions must not be used for this branch.

## Evidence and outstanding gates

Baseline PR #18 CI passed 5/5, run 47883049423. Integration changes require their own CI. Live staging not performed. All ten RELEASE.md gates are retained. The remaining scope includes closed-room retention/capacity, moderation incident handling and safety escalation, editorial revision/digest, external opportunities, recognition UX, actual integration contracts, official visual identity, full cross-role mobile/desktop testing, migration and rollback. No release version or production changes. Do not treat number of commits or tests as percentage of completion.

## Native moderation and audit increment

Owner-provisioned Audit Centre, eight distinct webhook streams and metadata-only flood signal added. Installer native AutoMod is explicit opt-in; existing rules untouched. See [AUDIT.md](AUDIT.md). This is not a full native AutoMod replacement: enforcement, invitation attribution, wider audit sources, retention and live verification remain required. Do not remove protections before testing replacement.
