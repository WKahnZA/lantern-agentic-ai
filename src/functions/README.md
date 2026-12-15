# The publishing sequence (`src/functions`) — tracker E-06 · ADR-004 · ADR-013
The one piece of the solution that may write **Published** and **Unpublished**. Nothing reaches the public without a curator's
signature, a clearing rights decision, no open provenance flag, no open content flag, and the object still in the collection —
and when any of those stops being true, the public copy is withdrawn within a minute. It runs as Durable Functions on
`func-saga-museum-demo-frc` (Flex Consumption, Python 3.12) with the identity `id-saga`.
## How it works, in two sentences
Every 30 seconds a timer scans the event store for objects whose latest decision (by a person or an assistant) is newer than the
sequence's last word on them, and starts one orchestration per object. The orchestration asks the rules (`publishing.py`) what to
do — **publish · republish · withdraw · nothing** — writes the public copy into the PUBLIC index, then the `Published` event; or
removes the copy, then writes `Unpublished`. If the copy is written but the event cannot be, the copy is removed again
(compensation): there is never a public document without a `Published` event, and never the other way round.

**The index refills itself (v0.1.15, decisions page 9l).** Once per pass, after the ledger, the timer reads the PUBLIC index's
ids (the id alone, pages of 1,000). A work the ledger holds public (its latest `Published` newer than any `Unpublished`) whose
copy is missing is written again by the normal path — `decide()` on its events, told the copy is missing — so it gets one new
`Published` event with `"refill": true` and `"reason": "refill — missing from the public index"` (no other `Published` carries a
reason). Withdrawn or blocked works are never re-added: the gate decides, as for any decision. A failed or short id read changes
nothing. Practical information (`record_type` info) is refilled first, after the fresh decisions and before the schema refreshes,
and a copy written in the last minute is never judged missing. 337 lost documents come back in about 8½ minutes (20 starts per
30-second pass) at no extra cost, and no new role is needed: `id-saga` already holds Search Index Data Contributor on PUBLIC.
## Files
| File | What |
|---|---|
| `publishing.py` | The rules — pure functions, no Azure: `gate()` (the five conditions), `decide()` (publish / republish / withdraw / nothing), `public_document()` (only the validated record and the clearing rights decision — never a proposal), the two event payloads. Tested offline by `tests/test_publishing.py` (25 checks). |
| `function_app.py` | The Durable Functions app: activities (`decide`, `project_public`, `remove_public`, `write_event`, `notify`), the orchestration `publish_orchestrator` with retries and the compensation path, the timer scan, `POST /api/publish/run?ref=…` (publish now, function key), `GET /api/publish/status?ref=…`, `GET /api/health` (anonymous). |
| `requirements.txt` · `host.json` | Durable task hub `museumpublish` on the Functions' own storage (identity-based — shared-key access is disabled by policy). |
| `../../infra/deploy-saga.ps1` | Attaches `id-saga`, sets the app settings, publishes with Core Tools (remote build), checks `/api/health`. |
| `../../data/public_index_check.py` | Dev box: `--count` the PUBLIC index · `--verify` the **M9 boundary test** (every public document justified; leaks = 0) · `--pending` what the sequence will do next · `--object REF` one verdict, reason by reason. |
## The event archive
`event_archive.py` holds the logic; `function_app.py` registers two more functions **only when `EVENT_ARCHIVE_ENABLED=1`**, which only the production templates set (`infra/bicep`, `eventArchive`), so the demo's app never runs them.
- `archive_events`: the Cosmos DB change feed of `events` (lease container `leases`, identity connection `ARCHIVE_COSMOS`). Each event, without the Cosmos system fields, becomes one JSON line in the append blob of its own UTC day, `events/YYYY/MM/DD.jsonl`, in the write-once container `event-archive` of the backup account (recovery region). A failure raises; the retry policy runs the batch again without limit, so an event may be archived twice but is never lost.
- `archive_check`: daily (`ARCHIVE_CHECK_SCHEDULE`, 02:30 UTC). Every event written to the store the previous UTC day is looked up in the archive; it counts unique ids and logs `EventArchiveCheck` with `result` ok or fail.
- Both use the archiver's own identity (`ARCHIVER_CLIENT_ID`): read `events`, write `leases` and `event-archive`, nothing else. Alerts: `alerts.bicep`. Tests: `tests/test_event_archive.py` (38 checks, offline). The whole picture: `docs/bcdr.md`.
## The rule, as code reads it
| Condition | Event that satisfies it | Event that breaks it (→ withdraw) |
|---|---|---|
| A curator's signature | the latest `RecordValidated` | `Withdrawn` by a person |
| Rights clear for the text | the latest `RightsDetermined` with `metadata_licence_code = TEXT_PUBLISHABLE` (v0 events: status public domain / in copyright / image quarantined) | a later `RightsDetermined` that blocks (e.g. the officer overrides to *deposit*); `RightsRevoked` |
| No open provenance flag | a watch term read with *no objection* (`ProvenanceReviewed`); no watch term at all | a person's *flag* |
| No open content flag | no `ContentFlagged`, or a later `ContentCleared` (E-20) | `ContentFlagged` |
| In the collection | no `ObjectStatusChanged`, or back to *in the collection* | left the collection — unless *stolen* with *keep the public record* (v5.11) |
A `RecordValidated` or `RightsDetermined` **newer than the last `Published`** re-publishes (a correction replaces the public copy).
The photograph is never public without its own clearing: the public copy carries `has_image = false` until a media licence is
recorded (target state), so the visitor guide shows no picture.
## Measurements it feeds
**M7** publish latency (`RecordValidated` → `Published`, p95 ≤ 60 s — bounded by the 30 s poll) · **M8** withdrawal ≤ 60 s ·
**M9** zero leaks (`public_index_check.py --verify` before every release).
## Target state (ADR-003 / ADR-004)
The Cosmos DB change feed replaces the timer (seconds instead of a poll); notifications go to Teams and to the rights officer's
mailbox; durable timers carry the statutory out-of-commerce six-month wait; the public copy gains a media licence field and a
credit line when the visitor guide shows pictures.
## History
- 23 Sept 2026 — D-07: the Function App created (Flex Consumption, identity-based storage); `hello` / `health` deployed with Core Tools.
- 3 Oct 2026 — E-06: the publishing sequence written and tested offline (built 2 Oct evening, ahead of the 24 Oct slot); first
  deployment from the dev box to follow — expect a debugging session, not a demo, on the first run.
- 16 Oct 2026 — v0.1.15 (staged; decisions page 9l): the public index refills itself (above). Deploy with `infra/deploy-saga.ps1`;
  the health line then reads `publish-saga-v0.1.15-2026-10-16`.
