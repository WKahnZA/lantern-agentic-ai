# data/curated — the real extraction goes here
Copy from `%USERPROFILE%\Downloads\LanternData\data\curated\` (or download from the Storage container `curated`):

- `joconde_candidates_500.json`
- `joconde_candidates_500.csv`
- `curation_sheet.csv`
- `dataset_manifest.json`

Do **not** copy `joconde.parquet` — it belongs in `data/raw/`, which git ignores.

`push.ps1` does this copy for you when the Downloads folder exists. The pre-screened sheet you mark up (`data/curation_sheet_prescreened_v2.csv`) must come from the same extraction as `joconde_candidates_500.json` (check: `load_events.py --dry-run` reports `missing_in_json: 0`).
