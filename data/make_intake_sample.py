"""make_intake_sample.py - unit 46 (20 Oct 2026): the input for the bulk intake's acceptance check on the Import page.

Real records from the Joconde open data (the dev box's working copy, data/data/raw/joconde.parquet - joconde_curate.py downloads it),
written exactly as the open export is published: ';' separators, UTF-8 with a BOM, the open-data column labels. A few of them get
their photographs from POP, named by inventory number ('2019.3.1.jpg', '2019.3.1_2.jpg'), in photos.zip. Nothing here is made up:
every value is the record's own; a record is picked at random (a fixed seed) among those with an inventory number and a title.

    python data/make_intake_sample.py                       -> data/data/intake-sample/export.csv (+ photos.zip)
    python data/make_intake_sample.py --rows 50 --photos 5 --seed 46 --out <folder>
    python data/make_intake_sample.py --photos 0            (no network: the export only)

Needs pyarrow (the parquet); the photographs need requests and Pillow (as mirror_images.py does)."""
from __future__ import annotations
import argparse, csv, io, json, os, random, sys, zipfile

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
MAPPING_FILE = os.path.join(REPO, "src", "workbench", "app", "mappings", "joconde.json")
PARQUET = os.path.join(HERE, "data", "raw", "joconde.parquet")
OUT = os.path.join(HERE, "data", "intake-sample")
MAPPING = json.load(open(MAPPING_FILE, encoding="utf-8"))
COLUMNS = [(f, cands[0]) for f, cands in MAPPING["fields"].items()]          # our field -> the open export's own label


def write_export(records: list[dict]) -> bytes:
    """The open export's format: every column of the default mapping, its open-data label, ';', UTF-8 with a BOM, CRLF."""
    buf = io.StringIO(); w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow([col for _, col in COLUMNS])
    for r in records:
        w.writerow([" ".join(str(r.get(f) or "").split()) if f != "description" else str(r.get(f) or "").replace("\r", " ").replace("\n", " ")
                    for f, _ in COLUMNS])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def file_key(text: str) -> str:
    sys.path.insert(0, os.path.join(REPO, "src", "workbench", "app"))
    import bulk_intake
    return bulk_intake.file_key(text)


def read_records(path: str, rows: int, seed: int) -> list[dict]:
    """A seeded random pick (reservoir) over the whole file, read in slices - never the 600,000 rows in memory at once."""
    import pyarrow.parquet as pq
    sys.path.insert(0, HERE)
    import joconde_curate as JC
    pf = pq.ParquetFile(path)
    lower = {n.lower(): n for n in pf.schema.names}
    cols = {}
    for key, cands in JC.COLUMN_CANDIDATES.items():
        hit = next((lower[c.lower()] for c in cands if c.lower() in lower), None)
        if hit and (key in MAPPING["fields"] or key == "image"):
            cols[key] = hit
    if "inventory" not in cols or "title" not in cols:
        sys.exit("STOP: the parquet has no inventory or title column - check joconde_curate.COLUMN_CANDIDATES")
    rnd, pick, seen = random.Random(seed), [], 0
    for batch in pf.iter_batches(batch_size=20000, columns=list(cols.values())):
        for row in batch.to_pylist():
            rec = {k: row.get(c) for k, c in cols.items()}
            if not str(rec.get("inventory") or "").strip() or not str(rec.get("title") or "").strip():
                continue
            seen += 1
            if len(pick) < rows:
                pick.append(rec)
            else:
                j = rnd.randrange(seen)
                if j < rows:
                    pick[j] = rec
    print(f"picked {len(pick)} of {seen:,} records with an inventory number and a title (seed {seed})")
    return pick


def fetch_photos(records: list[dict], wanted: int) -> dict[str, bytes]:
    """POP's photographs for the first `wanted` records that have one (mirror_images.py's own route), named by inventory number."""
    import requests
    sys.path.insert(0, HERE)
    import mirror_images as MI
    s = requests.Session(); s.headers["User-Agent"] = MI.UA
    out, got = {}, 0
    for r in records:
        if got >= wanted:
            break
        if str(r.get("image") or "").strip().lower() not in ("oui", "yes", "true", "1") or not r.get("ref"):
            continue
        urls = MI.urls_from_api(s, str(r["ref"]))[:2]
        for i, u in enumerate(urls, start=1):
            try:
                data, ext = MI.download(s, u)
                if ext not in (".jpg", ".png"):
                    data, ext = MI.as_jpeg(data), ".jpg"
                out[file_key(str(r["inventory"])) + ("" if i == 1 else f"_{i}") + ext] = data
            except Exception as ex:
                print(f"  {r['ref']}: photograph not fetched ({type(ex).__name__})")
        got += 1 if urls else 0
    print(f"photographs: {len(out)} file(s) for {got} record(s)")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The bulk intake's acceptance-check input: real Joconde records in the open export's format")
    ap.add_argument("--rows", type=int, default=50); ap.add_argument("--photos", type=int, default=5)
    ap.add_argument("--seed", type=int, default=46); ap.add_argument("--parquet", default=PARQUET); ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    if not os.path.isfile(a.parquet):
        print(f"STOP: no Joconde working copy at {a.parquet} - run data/joconde_curate.py once (it downloads it)"); return 2
    recs = read_records(a.parquet, a.rows, a.seed)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "export.csv"), "wb") as f:
        f.write(write_export(recs))
    print(f"wrote export.csv: {len(recs)} records, {len(COLUMNS)} columns")
    if a.photos > 0:
        photos = fetch_photos(recs, a.photos)
        if photos:
            with zipfile.ZipFile(os.path.join(a.out, "photos.zip"), "w", zipfile.ZIP_STORED) as z:
                for name, data in photos.items():
                    z.writestr(name, data)
            print("wrote photos.zip")
    print(f"SAMPLE READY: {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
