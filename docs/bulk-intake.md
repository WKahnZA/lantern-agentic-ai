# Bulk intake: the museum's own export, at production scale
*For the registrar (documentation officer) and the museum's IT team (the platform's operators).*

**Status.** The engine, the Import page and the production templates are built and tested offline (`src/workbench/tests/test_bulk_intake.py`, 68 checks). The Import page ships with the Workbench. The intake container, the two jobs and their grants are in the production templates only (`infra/bicep/modules/intake.bicep`). They are never deployed to the demo, so the job is described here **as designed, not as run**. The live acceptance check is a dry run and a real load of about 50 real records through the Import page; see STEPS.md for unit 46.
## 1. One engine, two ways in
**In plain words (the Import page says the same).** A larger batch goes through the background import: the same import, run by the museum's IT team (the platform's operators) on files placed in the museum's private intake storage, up to 50,000 records a run, once the registrar has read the dry run. In this demonstration the background import is not set up: the page keeps its files on its own server until it restarts.
| | The Import page (Workbench, *Import records*) | The background import: the intake job (production) |
|---|---|---|
| For | A few hundred records: 500 at most (`BULK_PAGE_MAX_ROWS`) | Any size: X records a run (`BULK_BATCH_ROWS`, 50,000) |
| Who | Documentation officer, head of collections, admin (the `import` lane). A curator types one object with *New object*. | The museum's IT team (the platform's operators) starts it, once the registrar has read the dry run. The person who confirmed is named with `--by`. |
| Files | Uploaded on the page: a CSV of 20 MB at most, a zip of photographs of 500 MB at most, an optional mapping | Placed in the museum's private intake storage (the intake container): `intake/batches/<name>/` |
| Runs | In the Workbench, in the background; the page shows progress | `python -m app.bulk_intake`, the Workbench's own image and code, under its own identity |
Both call `src/workbench/app/bulk_intake.py`, so one test suite covers both. Every step is the same:

1. **The dry run.** It writes nothing to the collection. It reports, row by row, what the load would do (section 3).
2. **The load.** Only after the dry run, and only for exactly the files the dry run read. If the export or the mapping changed since, the load refuses. The page asks the person to confirm the number of records they saw. The job needs `--by`.
3. **The proposals.** They are asked for later, at a pace and within a budget a day (section 5).

**Why a job and not a Function started by a manifest file.** The brief left this open. The job:
- runs on Azure, not on a person's machine;
- runs the same code, image and content check as the page;
- has no Function-style time limit, because a run is bounded by its own window (8 hours by default);
- leaves the start to a person. That matches "dry run first, then confirm". A file landing in a container would start a load nobody has read.

There is also a technical reason: a blob-triggered Function on the Flex Consumption plan needs Event Grid delivery, which a private app cannot receive.
## 2. The input
**The export.** It is a CSV with one row per object and the column names on the first line. The separator can be `;`, `,` or a tab; it is read from the first line. The encoding can be UTF-8 (with or without a BOM) or Windows-1252, and is detected. A binary file is refused. The only column that must exist is the inventory number.

**The mapping.** This maps the museum's column names to ours. The default is `src/workbench/app/mappings/joconde.json`: the open Joconde export's labels first (`Numero_inventaire`, `Titre`, `Auteur`, `Millesime_de_creation`…), then the older Joconde codes (`INV`, `TITR`, `AUTR`, `MILL`…). Columns match whatever their case, accents or spacing. To write another mapping, list the candidate column names for each field:
```json
{"name": "musee-x", "fields": {"inventory": ["N° inventaire"], "title": ["Titre"], "author": ["Artiste"], "date": ["Date"]}}
```
Only our field names are allowed (the 31 in the default mapping, plus `archive_note`, `photo_rights_holder`, `photo_credit` and `photo_licence`), and `inventory` is required. Every other field is optional. A column the mapping does not take is not loaded; the dry run lists it as ignored.

**The photographs.** These are JPEG or PNG files, named by inventory number: `2019.3.1.jpg`, then `2019.3.1_2.jpg`, `2019.3.1_3.png` for further views. Characters a file name cannot hold (`/ \ : * ? " < > |`) and spaces are written as `_`. The extension may be in capitals.
- Each file's type is checked from its bytes, not its name.
- A file over 50 MB (`BULK_PHOTO_MAX_MB`) is refused and listed.
- In a zip, only the file names count, not the folders. A Mac's shadow files are ignored.
- The first view is the object's photograph and gets a 480-pixel thumbnail.

**The photographs' rights.** On the page, or with `--photo-holder`, the registrar says who holds the rights for the whole batch: the museum, an open licence (it must then be named), a third party, or unknown. They may also give a credit and a licence. A column in the export, if the mapping takes one, wins.
## 3. The dry run: what it reports
Rows read, rows to load and rows refused. Each refused row has its line number and its reason:
| Reason | Meaning |
|---|---|
| no inventory number | The row has no inventory number |
| duplicate in the file | The same number earlier in the file (case and spacing ignored); the first is kept |
| already in the collection | An object with this number is already in the event store, from another batch or another way in |
| unreadable row | The row has a different number of values from the header |
It also reports:
- photographs matched, objects without a photograph, files that match no row, files of a refused type, files too large;
- dates understood and dates kept as text only;
- makers by qualifier;
- titles named, "sans titre" or empty;
- fields mapped per row;
- columns ignored;
- **possible personal data:** a column holding e-mail addresses or phone numbers is flagged so the museum can drop it. It is never loaded unless the mapping takes it.

The whole report downloads as a CSV (`;`, UTF-8 with a BOM, opens in Excel), one line per row.

**Limited knowledge, kept honest.** The record keeps the museum's own words. Nothing is guessed:
- **Title:** as written, "Sans titre" included. An empty title stays empty. The cataloguing assistant may propose one, as a proposal.
- **Maker:** as written, with its qualifier read but never promoted to a firm attribution. The qualifiers are anonymous, attributed, workshop, after, school, circle, follower and manner. Several makers separated by `;` each keep their own qualifier. An empty maker stays empty.
- **Date:** as written. Beside it goes a normalised range with its precision, when it can be read:
| Written | Read as | Precision |
|---|---|---|
| `1650`, `[1650]`, `12/03/1650` | 1650-1650 | exact |
| `vers 1650`, `ca. 1650`, `c. 1650` | 1640-1660 | about (±10 years) |
| `1650-1660`, `1650-60`, `entre 1650 et 1660` | 1650-1660 | range |
| `années 1650`, `1650s` | 1650-1659 | decade |
| `XVIIe siècle`, `17e s.`, `17th century` | 1601-1700 | century |
| `début` / `milieu` / `fin du XVIIe` (early / mid / late) | 1601-1633 / 1634-1666 / 1667-1700 | part of a century (thirds) |
| `1er quart du XVIIIe`, `2e moitié du XVIIe` | 1701-1725 / 1651-1700 | part of a century |
| `XVIIe-XVIIIe siècle` | 1601-1800 | centuries |
| `avant 1700` / `après 1650` | …-1700 / 1650-… | before / after |
| `vers 500 av. J.-C.`, `IIe siècle av. J.-C.` | -510 to -490 / -200 to -101 | BCE |
| `1650 ?`, `1854 ; 1855`, `s.d.`, words | no range | text only |
When the date column is empty, the period column is read instead, and its precision says so.
## 4. The load
Each object gets exactly the events the one-object intake writes, so the assistants, the rights, licensing and the publishing gate work unchanged. The events are numbered 1, 2, 3… with fixed ids:

1. `ObjectRegistered`, with `source: bulk-intake`, the batch and the line.
2. `MetadataImported`: the record as written; scope PUBLIC-CANDIDATE; rights NOT_CLEARED; the content check's result; the provenance watch terms; the normalised date and maker.
3. `ContentFlagged`, only if the content check flagged the object or could not run (the check fails closed). It is written in the content check's name, on behalf of the person.
4. `MediaAttached`, one for each photograph. The further views come first and the main photograph last.

**The content check** screens every record's text, its archive note and **every** photograph. A photograph over 4 MB is screened from its thumbnail. A throttled call is tried again, up to four times, honouring Retry-After. An instruction planted in an archive note holds the object: its proposals are never asked for until a curator clears it.

**Nothing is published.** Every object enters as a draft for a curator. The publishing rule has nothing to do until a person validates the record and decides its rights.

**Running it again writes nothing twice.**
- An object this batch completed is reported "already complete".
- An object this batch began but did not finish (the run was cut) is completed. Only the missing events are written, numbered after what is there.
- An object from elsewhere is "already in the collection".

**The pace.** At most `BULK_PACE_PER_S` objects are started a second (10). At most `BULK_WORKERS` objects are in flight at once (4). The event store and the storage account see a steady load, and the load records what it measured: objects a second, seconds an object, request units an event.

**X, a run's size.** A run loads `BULK_BATCH_ROWS` objects at most and says how many are left. The next run carries on. The job also stops starting objects 15 minutes before its window ends (`intakeJobTimeoutHours`, 8 by default).
## 5. Production scale: X, time and cost
Alex, 20 Oct 2026 (13:53): 20,000 is the PoC's number only. Production gets a batch size X that the museum's 600,000 objects can flow through smoothly.

**X = 50,000 objects a run (`bulkBatchRows` in `prod.bicepparam`).** The rule: X is the measured objects a second multiplied by the run's working window (8 h less 15 min), cut to a round number. At an assumed 2 objects a second with photographs, that is 55,800, so the round figure is 50,000.
- One dry-run report stays readable.
- 20,000 fits in one run.
- The whole collection takes 12 runs.

The acceptance check measures the real pace; change X when it is known.
| | Runs at X = 50,000 | Load at the pace cap (10 a second) | Load at an assumed 2 a second | Proposals: cost | Proposals: days at $50 a day |
|---|---|---|---|---|---|
| 20,000 (the PoC) | 1 | 33 min 20 s | 2 h 46 min 40 s | $670 | 13.4 |
| 50,000 (one run, X) | 1 | 1 h 23 min 20 s | 6 h 56 min 40 s | $1,675 | 33.5 |
| 600,000 (the collection) | 12 | 16 h 40 min | 83 h 20 min (12 nights) | $20,100 | 402.1 |
How each figure was derived:
- **The pace cap** is a setting. It is an upper bound, not a measurement.
- **2 objects a second** is an assumption, to be replaced by the figure the acceptance check measures.
- **The cost** is an estimate on the measured $0.0335 a record (Folio v0.8.2, M2 run 4, 19 Oct 2026; `cost-model-v2.md`).
- **The days** are $50 a day ÷ $0.0335 = 1,492 records a day, cut.
- Only about 48,000 of the 600,000 objects are digitised, so most will load without a photograph and are marked *waiting for a photograph*.

**Why the proposals are not asked for by the load.** The agent host takes the waiting objects one at a time; Folio's measured p95 is 18.4 s a record. Asking for 20,000 at once would put every curator's own request behind days of batch work. Instead, the proposals job (every 15 minutes) asks only for:
- objects loaded in bulk and never asked for, oldest first;
- never more than 20 waiting for the agent host (`proposalsMaxBacklog`), bulk and interactive together;
- never more a day than the budget allows at the measured cost.

It skips held and withdrawn objects. At $50 a day that is 1,492 records, about 31.7 % of one agent host's day at the p95 time. One host processes at most 4,695 records a day at p95, and that ceiling is reached at $157.28 a day. A faster pace than that needs a second agent host, not more budget. The Import page has a *Ask for the next ones* button for the demo, which has no jobs.

**A curator's own request goes first (agent host v0.8.5, unit 46b).** Alex, 22 Oct 2026 (14:04), on whether a curator's own request to the assistants goes ahead of the queued bulk proposals: "it probably should". Until v0.8.4 the host served the waiting objects in reference order and ran the whole list before it looked again. A curator's request could wait behind up to 20 bulk objects: about 6 minutes at the p95 time (20 × 18.4 s = 6 min 8 s), longer if it arrived just after the host had read its list. Since v0.8.5:
- **Two lanes, each oldest request first.** Each poll (every 10 s) serves people's own requests first: every `AssistantsRequested` not marked `via: bulk-queue`, for example the one-object intake, *Ask the assistants again*, a proposal sent back with a reason, *Try the research again* or a recorded consent. The bulk queue's requests follow in the order they were asked, no longer by reference.
- **A look before each bulk object.** Before the next bulk object, the host reads only the requests written since its last look (by the store's own write time, `_ts`) and serves any person's request first. A curator waits at most for the object already in progress: the cataloguing draft's 18.4 s at p95, plus that object's checks.
- **A bulk object that a curator asks for again** while it still waits moves to the first lane, and is served once.
- **The look stays cheap.** It reads only the newest requests, however large the collection, so it can run before every bulk object at Phase 1's 20,000 objects. The full list is still read once a poll.
- **A store that does not answer never stops the listener.** A failed poll is logged and the next poll tries again; a failed look is skipped; a failed object is logged and the next one runs.
- **The waiting line names the lanes** when the bulk queue has objects: `pending=21 (1 from people, 20 from the bulk queue)`. It still starts with `pending=N`, which the alert reads. Without a bulk queue (the demonstration) the line, and the host's behaviour, are unchanged.

*Basis:* as built and tested offline (`src/agents/tests/test_host_order.py`); not measured live, because no bulk job runs in the demonstration.
## 6. Security and privacy
- **Where the files are.** The intake container is private, in the images account: private endpoint only, no shared keys, identity-only access. Each file is deleted `intakeRetentionDays` (30) after it was last written, loaded or not, together with its versions.
- **Without an intake container** (the demo), the page keeps a batch's files on its replica's disk until the replica restarts.
- **Who may do what:**
  - **The intake job's identity** (`id-intake-…`) writes the event store's `events` container only, the images and intake containers only, and calls Content Safety.
  - **The Workbench** may now write the images container. The one-object intake stores photographs, and it had read access only. It also calls Content Safety, which was off in the templates for want of the endpoint and the role.
  - **People or groups listed in `intakeUploaderPrincipalIds`** may write the intake container only.
- **Every upload is checked before it is stored:**
  - the CSV's type and size;
  - the zip's type, its size and that it opens;
  - the mapping's size (64 KB) and its fields;
  - an open licence must be named.
- **Inside the zip:** only file names are used, each file is size-capped and read without extracting to disk, and its type is checked from its bytes.
- **Batch names and reports:** batch names are the page's own (the time and a random part). A report is served by its own name only.
- **Every action** needs the `import` lane and the form's token.
## 7. Operating the job (as designed; production only)
Who: the museum's IT team (the platform's operators), once the registrar has read the dry run. What: the same import, run in the background on files placed in the museum's private intake storage, up to 50,000 records a run. In this demonstration the background import is not set up.

These steps assume the resource group and the job names that `main.bicep` gives (`caj-intake-…` and `caj-prop-…`):

1. **Put the batch in the container:** `az storage blob upload-batch` with `--auth-mode login` and the destination `intake`, path `batches/<name>`. The batch holds the export as `export.csv`, the photographs in `photos/` or as `photos.zip`, and an optional `mapping.json`.
2. **Dry run:** `az containerapp job start` with `--container-name intake --image <the job's image> --args dry-run --batch <name>`. Read the job's image first with `az containerapp job show`. The summary lines are in the job's logs. The full report is `dry-run.csv` beside the export.
3. **Load:** the same start command with `--args load --batch <name> --by "<who confirmed>"`. Repeat until the summary says `0 left`. `--args status --batch <name>` reads the progress.
4. **Proposals:** nothing to do. The proposals job runs every 15 minutes within the day's budget.
## 8. Settings
| Setting | Default | Where |
|---|---|---|
| `BULK_BATCH_ROWS` (X) | 50,000 | job (`bulkBatchRows`) |
| `BULK_PACE_PER_S` | 10 | job (`bulkPacePerSecond`) |
| `BULK_WORKERS` | 4 | job (`bulkWorkers`) |
| `BULK_PAGE_MAX_ROWS`, `BULK_PAGE_MAX_CSV_MB`, `BULK_PAGE_MAX_ZIP_MB`, `BULK_PHOTO_MAX_MB` | 500, 20, 500, 50 | Workbench |
| `PROPOSALS_DAILY_BUDGET_USD`, `PROPOSALS_MAX_BACKLOG`, `PROPOSALS_COST_PER_RECORD_USD` | 50, 20, 0.0335 | Workbench and jobs (`proposalsDailyBudgetUsd`, `proposalsMaxBacklog`) |
| `INTAKE_ACCOUNT_URL`, `INTAKE_CONTAINER` | the images account, `intake` | Workbench and jobs |
| `intakeRetentionDays`, `intakeJobTimeoutHours`, `proposalsSchedule`, `intakeUploaderPrincipalIds` | 30, 8, every 15 min, none | `main.bicep` / `prod.bicepparam` |
## 9. The acceptance sample
`data/make_intake_sample.py` writes real records from the Joconde open data, as the open export publishes them (`;`, UTF-8 with a BOM, the open-data labels). It reads the dev box's working copy of the Joconde file, picks the records at random with a fixed seed, and adds a few of their photographs from POP, named by inventory number, in `photos.zip`. Every value is the record's own. The tests use their own synthetic export, which lives in the test only.
## 10. Duplicates
* (Workbench v5.42.7).*

An inventory number names one object. Both ways in hold to that, and they compare numbers the same way: letter case and repeated spaces are ignored, so « MNAR 2026.1.3 », « mnar 2026.1.3 » and « MNAR  2026.1.3 » are one number. Both read the collection's numbers from the same map, so they agree.
| | A number already in the collection | The same number twice in one go |
|---|---|---|
| **Import** (the Import page and the job) | The dry run refuses the row: "already in the collection", with the existing object's id. A number registered elsewhere between the dry run and the load is skipped and counted. | "Duplicate in the file", with the first row's line; the first is kept. |
| **New object** (one object, by hand) | Refused before anything is written: no event, no photograph stored. The form comes back with what was typed and a link to the record that holds the number. A curator also gets the link to that record's correction form. Nothing overrides the refusal. | Not applicable: one object a form. |
Running the import again writes nothing twice (section 4).

**Before v5.42.7,** New object checked only that a number and a title were given. A number already in the collection was registered again as a separate record (its id ending `-2`), the assistants ran on it, and nobody was told. The import already refused a row that repeated a number typed by hand; the reverse is now refused too.

**Two numbers, one id.** An object's id is made from its number (letters, digits, dots and dashes). « A/1 » and « A 1 » are two numbers, so both register, as `A-1` and `A-1-2`.

**What neither catches:** the same work under another number (a typing slip, an old number, a second numbering campaign). Telling that two records describe one work is the curator's check.

Tests: `src/workbench/tests/test_intake_duplicates.py` (39 checks) and `test_bulk_intake.py` (68).
