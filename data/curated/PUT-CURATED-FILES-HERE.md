# data/curated: the curated extraction

`data/joconde_curate.py` downloads the Joconde open data and writes the curated set here:

- `joconde_candidates_500.json`
- `joconde_candidates_500.csv`
- `curation_sheet.csv`
- `dataset_manifest.json`

Its large working copy, `joconde.parquet`, goes in `data/raw/`, which git ignores.

A person then reviews the curation sheet (see [README-curation.md](../README-curation.md)). The pre-screened sheet, `data/curation_sheet_prescreened_v2.csv`, must come from the same extraction as `joconde_candidates_500.json`: `load_events.py --dry-run` reports `missing_in_json: 0` when they match.
