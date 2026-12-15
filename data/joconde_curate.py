"""joconde_curate.py — Lantern, dataset step
=============================================================
Downloads the Joconde open-data extract (Parquet working copy, ~133 MB), keeps
paintings and sculpture from the two or three best-documented museums, makes
sure about 100 records carry provenance text, and writes ~500 CANDIDATE records
plus a curation sheet for the half-day hand review.

Runs on your laptop. Needs Python 3.11+ and:   pip install pandas pyarrow requests
Run:                                            python joconde_curate.py
Everything is written under ./data/ next to this file.

Source of record: base-joconde-extrait.csv on data.gouv.fr (Licence Ouverte 2.0).
The Parquet file is the platform-generated derivative of that CSV, used here only
because it loads in seconds instead of minutes. The manifest records both.

Column names were confirmed against the live file on 15 September 2026. Step 2
still prints the column names it finds. If a needed column is missing, the script stops
and tells you which name to add to COLUMN_CANDIDATES below (the field codes are in
the Joconde nomenclature file: liste_champs_joconde_etiquettes_vdef_20241220.ods).
"""

from __future__ import annotations
import hashlib, json, sys, datetime as dt
from pathlib import Path

# ----------------------------------------------------------------------------
# Settings you may change   (v0.4 — object-type mix via DOMAIN_PLAN; museums = Petit Palais Paris, Augustins, Condé)
# ----------------------------------------------------------------------------
PARQUET_URL = "https://hydra.s3.rbx.io.cloud.ovh.net/parquet/7e3307c2-f2ff-455c-bbca-bb6f11aec7bb.parquet"
CSV_SOURCE_OF_RECORD = "https://www.data.gouv.fr/api/1/datasets/r/7e3307c2-f2ff-455c-bbca-bb6f11aec7bb"
DATASET_PAGE = "https://www.data.gouv.fr/datasets/collections-des-musees-de-france-base-joconde"

TARGET_TOTAL = 500          # candidate records to write (curation will trim a little)
MIN_WITH_PROVENANCE = 100   # of which at least this many have Historique / Ancienne appartenance text
MIN_UNDER_RIGHTS = 30       # and at least this many real in-copyright works (Artiste_sous_droits) for the rights engine
MUSEUMS: list[str] = ["Petit Palais, musée des beaux-arts de la ville de Paris", "musée des Augustins", "musée Condé"]  # substring match on "official name — city"; [] = auto-pick top 3

# Mix of object types. Group → (keywords matched in the Domaine field, target number of records). Shortfalls are
# filled from the other groups so the total still reaches TARGET_TOTAL. Order matters: the first group whose
# keyword appears in a record's Domaine wins (Joconde can list several domains separated by ";").
DOMAIN_PLAN = {
    "peinture":                 (["peinture"], 200),
    "sculpture":                (["sculpture"], 80),
    "arts graphiques":          (["dessin", "estampe", "photographie", "miniature"], 80),
    "arts décoratifs":          (["céramique", "verre", "orfèvrerie", "mobilier", "textile", "émail", "horlogerie", "bijou", "joaillerie", "ivoire"], 80),
    "archéologie et antiquités": (["archéologie", "antiquités", "numismatique", "égyptien", "grec", "romain", "gallo-romain", "étrusque", "orient"], 60),
}
N_MUSEUMS_AUTO = 3
RANDOM_SEED = 34            # the museum scenario — fixed so the sample is reproducible

DATA_DIR = Path(__file__).resolve().parent / "data"
RAW_DIR, CURATED_DIR = DATA_DIR / "raw", DATA_DIR / "curated"

# Column names as they appear in the Parquet working copy.
# First match wins; case-insensitive. Old Joconde field codes are kept as fallbacks.
COLUMN_CANDIDATES = {
    "ref":            ["Reference", "REF"],
    "inventory":      ["Numero_inventaire"],
    "domain":         ["Domaine", "DOMN"],
    "denomination":   ["Denomination", "DENO"],
    "title":          ["Titre", "TITR"],
    "author":         ["Auteur", "AUTR"],
    "author_note":    ["Precisions_sur_l_auteur", "PAUT"],
    "former_attribution": ["Ancienne_attribution", "ATTR"],
    "school":         ["Ecole_pays", "ECOL"],
    "period":         ["Periode_de_creation", "PERI"],
    "date":           ["Millesime_de_creation", "MILL"],
    "epoch":          ["Epoque", "EPOQ"],
    "technique":      ["Materiaux_techniques", "TECH"],
    "dimensions":     ["Mesures", "DIMS"],
    "description":    ["Description", "DESC"],
    "subject":        ["Sujet_Represente", "REPR"],
    "inscription":    ["Inscription", "INSC"],
    "genre":          ["Genre"],
    "history":        ["Historique", "HIST"],
    "former_owners":  ["Ancienne_appartenance", "APTN"],
    "discovery":      ["Decouverte_collecte", "DECV"],
    "legal_status":   ["Statut_juridique", "STAT"],
    "acquisition":    ["Date_d_acquisition", "DACQ"],
    "deposit":        ["Lieu_de_depot", "DEPO"],
    "exhibitions":    ["Exposition", "EXPO"],
    "bibliography":   ["Bibliographie", "BIBL"],
    "comments":       ["Commentaires"],
    "museum_name":    ["Nom_officiel_musee", "NOMOFF"],
    "museum_label":   ["Appellation_Musee_de_France"],
    "museum_code":    ["Code_Museofile", "MUSEO"],
    "location":       ["Localisation", "LOCA"],
    "city":           ["Ville"],
    "region":         ["Region"],
    "artist_under_rights": ["Artiste_sous_droits"],
    "public_domain_date":  ["Date_entree_dans_le_domaine_public"],
    "copyright":      ["COPY"],
    "image":          ["Presence_image", "IMG", "CONTIENT_IMAGE"],
    "updated":        ["Date_de_mise_a_jour", "DMAJ"],
}
REQUIRED = ["ref", "domain", "title", "museum_name"]   # the script cannot work without these


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path) -> None:
    import requests
    if dest.exists() and dest.stat().st_size > 50_000_000:
        print(f"[1/6] Using existing download: {dest.name} ({dest.stat().st_size/1e6:.0f} MB)")
        return
    print(f"[1/6] Downloading {url}\n      → {dest}")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with open(dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk); done += len(chunk)
                if total:
                    print(f"\r      {done/1e6:6.0f} / {total/1e6:.0f} MB", end="")
    print()


def resolve_columns(schema_names: list[str]) -> dict[str, str]:
    lower = {n.lower(): n for n in schema_names}
    found = {}
    for key, cands in COLUMN_CANDIDATES.items():
        for c in cands:
            if c.lower() in lower:
                found[key] = lower[c.lower()]
                break
    missing = [k for k in REQUIRED if k not in found]
    print("[2/6] Columns found in the file:", ", ".join(schema_names[:80]), "..." if len(schema_names) > 80 else "")
    print("      Mapped:", {k: v for k, v in found.items()})
    if missing:
        sys.exit(f"\nSTOP: required field(s) not found: {missing}. "
                 f"Open the nomenclature file, find the right column name(s) above, add them to COLUMN_CANDIDATES and re-run.")
    return found


def nonempty(s):
    return s.notna() & (s.astype(str).str.strip() != "") & (s.astype(str).str.lower() != "nan")


def truthy(s):
    """Joconde flags arrive as oui/non, true/false, 1/0 or booleans."""
    return s.astype(str).str.strip().str.lower().isin(["oui", "true", "1", "yes", "vrai", "o", "y"])


def main() -> None:
    import pandas as pd
    import pyarrow.parquet as pq

    RAW_DIR.mkdir(parents=True, exist_ok=True); CURATED_DIR.mkdir(parents=True, exist_ok=True)
    parquet = RAW_DIR / "joconde.parquet"
    download(PARQUET_URL, parquet)
    digest = sha256_of(parquet)

    cols = resolve_columns(pq.read_schema(parquet).names)
    print("[3/6] Loading only the needed columns ...")
    df = pd.read_parquet(parquet, columns=sorted(set(cols.values())))
    df = df.rename(columns={v: k for k, v in cols.items()})
    print(f"      {len(df):,} records in the extract")

    # --- filter: paintings and sculpture, with a title ---------------------------------
    dom = df["domain"].astype(str).str.lower()
    group = pd.Series("", index=df.index, dtype=object)
    for gname, (kws, _n) in DOMAIN_PLAN.items():
        m = pd.Series(False, index=df.index)
        for kw in kws:
            m |= dom.str.contains(kw, regex=False, na=False)
        group = group.where(group != "", other=pd.Series(gname, index=df.index).where(m, ""))
    keep = (group != "") & nonempty(df["title"])
    df["group"] = group
    if "image" in df.columns:
        img = df["image"]
        has_img = truthy(img) | (nonempty(img) & img.astype(str).str.contains("http", case=False, na=False))
    else:
        has_img = pd.Series(False, index=df.index)
    sub = df[keep].copy()
    sub["has_image"] = has_img[keep]
    sub["has_provenance"] = (nonempty(sub["history"]) if "history" in sub else False) | \
                            (nonempty(sub["former_owners"]) if "former_owners" in sub else False)
    n_rights = int(truthy(sub["artist_under_rights"]).sum()) if "artist_under_rights" in sub else 0
    print(f"[4/6] Records in the domain plan with a title: {len(sub):,}  (with image: {int(sub['has_image'].sum()):,}; with provenance text: {int(sub['has_provenance'].sum()):,}; artist under rights: {n_rights:,})")

    # --- choose museums (name + city, because dozens of museums are simply called "musée des beaux-arts") ----
    city = sub["city"].astype(str).str.strip() if "city" in sub else pd.Series("", index=sub.index)
    sub["museum_key"] = sub["museum_name"].astype(str).str.strip() + " — " + city
    mus = sub["museum_key"]
    if MUSEUMS:
        mask = pd.Series(False, index=sub.index)
        for m in MUSEUMS:
            mask |= mus.str.contains(m, case=False, na=False)
        chosen = sorted(mus[mask].unique().tolist())
    else:
        ranking = sub[sub["has_image"] & sub["has_provenance"]]["museum_key"].value_counts()
        if len(ranking) < N_MUSEUMS_AUTO:
            ranking = sub[sub["has_image"]]["museum_key"].value_counts()
        chosen = ranking.head(N_MUSEUMS_AUTO).index.tolist()
        mask = sub["museum_key"].isin(chosen)
        print("      Top museums by well-documented records (pick 2–3 and set MUSEUMS if you prefer others):")
        print(ranking.head(15).to_string())
    pool = sub[mask].copy()
    print(f"      Museums chosen: {chosen}  → {len(pool):,} records")

    # --- sample: provenance-rich and in-copyright quotas first, then fill each object-type group ---------------
    rng = RANDOM_SEED
    prov = pool[pool["has_provenance"]].sort_values("has_image", ascending=False)
    take_prov = prov.sample(n=min(MIN_WITH_PROVENANCE, len(prov)), random_state=rng) if len(prov) else prov
    rest = pool.drop(take_prov.index)
    under = rest[truthy(rest["artist_under_rights"])] if "artist_under_rights" in rest else rest.head(0)
    take_rights = under.sample(n=min(MIN_UNDER_RIGHTS, len(under)), random_state=rng) if len(under) else under
    rest = rest.drop(take_rights.index)
    taken = pd.concat([take_prov, take_rights])
    parts = [taken]
    shortfall = 0
    for gname, (_kws, target) in DOMAIN_PLAN.items():
        have = int((taken["group"] == gname).sum())
        need = max(0, target - have)
        cand = rest[rest["group"] == gname]
        cand = pd.concat([cand[cand["has_image"]], cand[~cand["has_image"]]])  # images first
        pick = cand.head(need)
        shortfall += need - len(pick)
        parts.append(pick); rest = rest.drop(pick.index)
    sample = pd.concat(parts)
    n_more = TARGET_TOTAL - len(sample)
    if n_more > 0 and len(rest):  # top up (covers groups this museum set cannot fill)
        topup = pd.concat([rest[rest["has_image"]], rest[~rest["has_image"]]]).head(n_more)
        sample = pd.concat([sample, topup])
    sample = sample.sample(frac=1, random_state=rng)
    if shortfall:
        print(f"      Note: {shortfall} records could not be filled in their own group and were taken from other groups.")
    print("      Object-type mix:", sample["group"].value_counts().to_dict())

    # --- flags for the hand review -----------------------------------------------------------
    # real rights signal from Joconde: Artiste_sous_droits (artist still under copyright) + public-domain entry date
    if "artist_under_rights" in sample:
        sample["rights_flag"] = truthy(sample["artist_under_rights"])
    else:
        copy_txt = sample["copyright"].astype(str).str.lower() if "copyright" in sample else pd.Series("", index=sample.index)
        sample["rights_flag"] = copy_txt.str.contains("adagp|droits|©|rights|succession|ayant", regex=True, na=False)
    sample["pop_url"] = "https://www.pop.culture.gouv.fr/notice/joconde/" + sample["ref"].astype(str)
    sample["isSynthetic"] = False

    # --- write outputs -------------------------------------------------------------------------
    stamp = dt.date.today().isoformat()
    out_csv = CURATED_DIR / "joconde_candidates_500.csv"
    out_json = CURATED_DIR / "joconde_candidates_500.json"
    sheet = CURATED_DIR / "curation_sheet.csv"
    sample.to_csv(out_csv, index=False, encoding="utf-8")
    sample.to_json(out_json, orient="records", force_ascii=False, indent=1)
    review_cols = [c for c in ["ref", "inventory", "title", "author", "date", "domain", "group", "museum_key", "has_image", "has_provenance", "rights_flag", "public_domain_date", "pop_url"] if c in sample]
    review = sample[review_cols].copy()
    review["keep (Y/N)"] = ""
    review["reason if dropped"] = ""
    review.to_csv(sheet, index=False, encoding="utf-8")

    manifest = {
        "dataset": "base Joconde — collections des musées de France (Ministère de la Culture)",
        "licence": "Licence Ouverte / Open Licence 2.0",
        "dataset_page": DATASET_PAGE,
        "source_of_record_csv": CSV_SOURCE_OF_RECORD,
        "working_copy_parquet": PARQUET_URL,
        "parquet_sha256": digest,
        "download_date": stamp,
        "records_in_extract": int(len(df)),
        "records_in_domain_plan_with_title": int(len(sub)),
        "museums": chosen,
        "object_type_mix": {k: int(v) for k, v in sample["group"].value_counts().items()},
        "candidates_written": int(len(sample)),
        "with_provenance_text": int(sample["has_provenance"].sum()),
        "with_image": int(sample["has_image"].sum()),
        "artist_under_rights_real_cases": int(sample["rights_flag"].sum()),
        "random_seed": RANDOM_SEED,
        "attribution": f"« Source : base Joconde, Ministère de la Culture, sous Licence Ouverte / Open Licence 2.0 — extraction du {stamp}. »",
        "next_step": "C-03: open curation_sheet.csv, read every row, mark keep Y/N, log reasons; then run fixtures step C-04.",
    }
    (CURATED_DIR / "dataset_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[5/6] Wrote {len(sample)} candidates → {out_csv.name}, {out_json.name}; review sheet → {sheet.name}")
    print(f"      provenance text: {manifest['with_provenance_text']}, images: {manifest['with_image']}, in-copyright (real, Artiste_sous_droits): {manifest['artist_under_rights_real_cases']}")
    print(f"[6/6] Manifest → dataset_manifest.json   |   {manifest['attribution']}")
    print("\nDone. Next: C-03 — half a day with curation_sheet.csv. Drop anything a public agent should not say aloud.")


if __name__ == "__main__":
    main()
