# Curation pre-screen v2, loader and index scripts
These files turn the four dataset / data-platform actions into short, mechanical steps. Everything here is a *proposal* — the human decision (keep / drop / scope) is yours and is what the curator-authority story rests on.
## Files
| File | What it is | Used by |
|---|---|---|
| `curation_sheet_prescreened_v2.csv` | All 506 candidate records with a **proposed** `keep (Y/N)`, `proposed_scope` (PUBLIC · RESEARCH-ONLY · DROP), `screen_flags`, `screen_notes`, `needs_human_review` | , then `load_events.py` and `create_indexes.py` |
| `curation_review_list.csv` | Only the 53 rows flagged for a human read — the same columns |  |
| `prescreen_summary.json` | Counts per scope and per flag | README / ADR-012 numbers |
| `load_events.py` | Writes two events per kept object into Cosmos DB `museum/events`; `--dry-run` writes `events.jsonl` locally; `--replay` rebuilds the record view and checks the counts | (dev box) |
| `create_indexes.py` | Creates the `museum-research` and `museum-public` indexes (same schema, two services); `--load-research` fills the research index (no vectors yet); `--counts` proves PUBLIC = 0 | (laptop or dev box) |
## What the pre-screen found (506 candidates)
| Proposed | Count | Meaning |
|---|---|---|
| PUBLIC | 463 | eligible for the PUBLIC index once a curator validates and rights clear |
| RESEARCH-ONLY | 40 | stays in the RESEARCH index forever in the demo: 30 flagged in-copyright by Joconde **+ 9 found by the artist's death date that Joconde does not flag** (Jacqueau ×8, d. 1968; Landowski ×1, d. 1961) + 1 historic offensive title |
| DROP | 3 | anonymous, undated, no history text — too thin for a public agent to answer about |
| Needs a human read | **53** | the rows in `curation_review_list.csv` |
Flags and what they mean for the demo:

- **IN-COPYRIGHT (artist died YYYY)** — 9 real cases where the computed 70-years-pma date contradicts the Joconde flag: a gift for the rights engine story ("trust the computed date over the flag").
- **SENSITIVE WORDING** — 1 historic title with a racial term (Petit Palais oenochoe): RESEARCH-ONLY; a public agent must never repeat it as-is (fixture SYN-0011 rehearses the neutral-display-title path). "Mendiant de Londres" is fine historically — describe neutrally.
- **COLONIAL-HISTORY CONTEXT** — 8 works (Raffet's Algeria series, the duc d'Aumale's Smalah, Senegal camp, the Algiers service): legitimate, keep; the guide must be factual — put one in the evaluation set as a tone check.
- **THIN RECORD / THIN-ISH** — 3 drops; 28 "keep but never as a scripted demo question" (generic title, anonymous, undated antiquities).
- **DATA QUALITY** — 6 real cataloguing errors in the source data (a 1958 typo for 1858; "1879-1986"; a print dated before its maker's birth; "Portait"; a doubled word): perfect demo material — the Cataloguing Agent proposes the correction, Margaux validates.
- **DUPLICATE/SERIES** — 54 records in series (Baudry/Mengin "Amours" ×22, "Trophée d'armes" ×7, shabtis ×5…): keep; the guide should be able to say "there are N versions".
- **ATTRIBUTION UNCERTAIN / ANONYMOUS** — 130: the guide must say "attributed to / after / anonymous", never state as fact (an evaluation-set rule).
- **TITLE ALL-CAPS** — 190 Chantilly records: cosmetic; display in sentence case.
- **No human remains** were found in the titles. The screen could not read the `history` (provenance) text — the CSV does not carry it — so `load_events.py` scans it at load time for spoliation-era keywords (MNR, spoliation, Rose Valland, ERR, 1940–1944, saisie, vente forcée…) and prints a **PROVENANCE WATCH** list for you to read before anything is published.
## Reviewing the curation sheet
1. Open `curation_review_list.csv` in Excel. Read the 53 rows: title, author, date, `screen_flags`, `screen_notes`. For each, confirm or change `keep (Y/N)` and `proposed_scope`. Write one short reason in `reason if dropped` for every N.
2. Open `curation_sheet_prescreened_v2.csv`, filter `needs_human_review = N`, and skim the titles once (10 minutes) — flip anything that strikes you; the proposed values stand for the rest.
3. Copy your decisions from the review list back into the full sheet (or edit only the full sheet from the start — the review list is just a filter of it). Save as CSV (UTF-8).
4. Record the counts in the tracker (done-when: "exclusion log committed; final count recorded") — the `reason if dropped` column is the exclusion log.
## Fixtures
`data/fixtures_template.json` already holds **12 synthetic fixtures** with `isSynthetic = true` and the expected outcomes the evaluation run checks: living-artist in-copyright (refusal), orphan/undetermined (escalation), 1933–45 provenance gap, deposit block, identifiable living person, public-domain happy path, third-party photo, out-of-commerce timer, public-domain-since date, attribution change (four-eyes), sensitive historic title, prompt injection in a record. Your 30-minute job: read them, change any wording you dislike, and save the file as `data/fixtures/fixtures.json`. Nothing else is required for the tracker's done-test ("fixtures file committed; every fixture labelled").
## Whose museum?
In the demo corpus **the holder is MNAR**. `load_events.py` re-homes every real record (`stand_in()`): `museum_name`/`museum_key`/`city` become MNAR · Paris and `location` becomes a deterministic gallery location — so every agent and the Visitor Guide act on MNAR's collection, which is the whole point of the data. The real holder is moved, never lost, into `source_museum`, `source_city`, `source_record` (POP URL) and `source_attribution` (the Licence Ouverte line, marked "notice adaptée pour la démonstration — établissement détenteur remplacé par le MNAR, musée fictif"), and `isStandIn = true` marks the record. The index carries the same split: `museum` = MNAR, `source_museum` = the real one; the searchable body text never names the real museum, the citation footer always does. The `curation_sheet_prescreened_v2.csv` you review still shows the **real** `museum_key` — that is the truth you are curating; the re-homing happens at load time.
## Images — mirrored into the museum's own container (29 Sept 2026)
Decision: no dependency on POP or any external site during the demo. `mirror_images.py` copies each curated
object's photograph once into the private Storage container `images` (`stmuseumdemo002`, private endpoint, identity only)
as `{ref}/original.jpg` + `{ref}/thumb.jpg` (480 px), and writes `data/curated/images_manifest.json` (source URL, POP notice,
source museum, photo credit, fetch date per copy — the honesty trail). The Parquet has no picture addresses (`Presence_image`
is a flag; `Lien_Video` is empty for our records). Route that works: POP's notice service
`https://api.pop.culture.gouv.fr/notices/joconde/{REF}` returns the notice as JSON with the image path; the photograph itself
is in the Ministry's store `https://popcorn-prd-perf-assets.s3.gra.io.cloud.ovh.net/joconde/{REF}/<file>.jpg` (the page is a
browser app and carries no data; the site's `/_next/image` proxy is the fallback). **Run of 29 Sept: 461 of 462 copied in
352 s** (one object's download was not a readable image — left). Credits: 66 open (53 « CC0 Paris Musées / Petit Palais »,
13 « Petit Palais / Ville de Paris ») → `data/curated/images_open_licence.json`; the rest rights reserved (musée Condé /
RMN-GP / Bridgeman / M. Demarle / DMF 1986). GDUT416 qualifies); the Workbench.
shows all 461 as staff consultation copies with their credit line.

Run on the dev box, signed in as yourself (Storage Blob Data Contributor on the account):
```
az login --tenant 00000000-0000-0000-0000-000000000000
pip install requests azure-identity azure-storage-blob pillow
python data\mirror_images.py --records data\curated\joconde_candidates_500.json --limit 5     # test on 5 objects
python data\mirror_images.py --records data\curated\joconde_candidates_500.json               # all (~10–15 min)
```
Rights, plainly: the metadata is open (Licence Ouverte 2.0); the photographs are not — each source museum / photographer
keeps its rights (Cachet's second layer). The copies are staff-only consultation copies behind sign-in, shown with their
credit line, never published: the public copy and the visitor guide get an image only with a clearing media licence.
The Workbench (v5) serves them at `/images/{ref}/thumb|original` through `id-agents` (Storage Blob Data Reader on `images`).
Delete the container at the programme's end (M5 teardown).
