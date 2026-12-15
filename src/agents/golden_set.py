"""golden_set.py - Lantern (sample museum: MNAR) - the cataloguing golden set (tracker F-12)

Proposes the reference records Folio's accuracy is measured against (measurement plan M2): well-catalogued records a curator
already finished - complete title, author with dates (or an explicit anonymous with school/period), date, a description of a
sentence or more, technique and dimensions, ideally some history. Scores every record in the event store for completeness,
keeps a mix of domains, excludes anything already proposed (the demo pool, GDUT416), the fixtures and provenance-watch
records, and writes the candidates for Alex to strike out.

    python src\\agents\\golden_set.py --propose 30            # score, choose 30 candidates across domains, write data/eval/golden-candidates.csv
    python src\\agents\\golden_set.py --propose 30 --print    # same, and print the table
    python src\\agents\\golden_set.py --strike REF REF ...   # set keep=N on these refs (+REF sets Y back); prints the count
    python src\\agents\\golden_set.py --freeze               # data/eval/golden-candidates.csv with keep=Y rows → data/eval/golden-set.json (the frozen reference)

Runs on the dev box (Cosmos DB via DefaultAzureCredential). Nothing is written to the event store.
"""
import argparse, csv, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))              # <repo>/src/agents
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(REPO_ROOT, "data"))
from load_events import get_container, now_iso                   # noqa: E402

EVAL_DIR = os.path.join(REPO_ROOT, "data", "eval")
CANDIDATES = os.path.join(EVAL_DIR, "golden-candidates.csv")
FROZEN = os.path.join(EVAL_DIR, "golden-set.json")

GENERIC_TITLES = {"gobelet", "assiette", "plat", "vase", "tasse", "bol", "coupe", "buste", "portrait", "paysage", "sans titre", "fragment", "statuette", "médaille", "medaille", "tableau"}


def records(container) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for e in container.query_items("SELECT * FROM c", enable_cross_partition_query=True):
        oid = e["objectId"]; r = out.setdefault(oid, {"ref": oid, "record": {}, "synthetic": False, "watch": False, "proposed": False, "status": "REGISTERED"})
        t, p = e.get("type"), e.get("payload") or {}
        if t == "ObjectRegistered":
            r["synthetic"] = bool(p.get("isSynthetic"))
        elif t == "MetadataImported":
            r["record"] = p.get("record") or {}; r["watch"] = bool(p.get("provenance_watch"))
        elif t == "MetadataProposed":
            r["proposed"] = True
        elif t == "RecordValidated":
            r["status"] = "VALIDATED"
    return out


def score(rec: dict) -> tuple[int, list[str]]:
    """0–10, with the reasons. 'Well catalogued' = a curator finished this record."""
    pts, why = 0, []
    title = (rec.get("title") or "").strip()
    if title and title.lower().split(" (")[0] not in GENERIC_TITLES and len(title) > 6:
        pts += 2; why.append("title")
    author = (rec.get("author") or "").strip()
    if re.search(r"\d{4}", author):
        pts += 2; why.append("author+dates")
    elif author and ("anonyme" in author.lower() or "école" in author.lower() or "ecole" in author.lower()):
        pts += 1; why.append("anonymous/school")
    if (rec.get("date") or "").strip():
        pts += 1; why.append("date")
    desc = (rec.get("description") or "").strip()
    if len(desc) >= 80:
        pts += 2; why.append("description")
    elif len(desc) >= 25:
        pts += 1; why.append("short description")
    if (rec.get("technique") or "").strip():
        pts += 1; why.append("technique")
    if (rec.get("dimensions") or "").strip():
        pts += 1; why.append("dimensions")
    if (rec.get("history") or rec.get("former_owners") or "").strip():
        pts += 1; why.append("history")
    # "well catalogued" means a curator wrote it up: without a real description AND a history the score is capped at 6
    if "description" not in why or "history" not in why:
        pts = min(pts, 6); why.append("capped: needs a real description and a history")
    return min(pts, 10), why


def domain_of(rec: dict) -> str:
    d = (rec.get("domain") or "").lower()
    for key, name in (("peinture", "painting"), ("estampe", "print"), ("dessin", "drawing"), ("sculpture", "sculpture"), ("photographie", "photograph"),
                      ("céramique", "ceramics"), ("ceramique", "ceramics"), ("orfèvrerie", "metalwork"), ("mobilier", "furniture"), ("textile", "textile"),
                      ("numismatique", "coins & medals"), ("médaille", "coins & medals"), ("archéologie", "archaeology")):
        if key in d:
            return name
    return (d.split(";")[0].strip() or "other")


def propose(container, n: int, do_print: bool) -> list[dict]:
    recs = records(container)
    scored = []
    for oid, r in recs.items():
        if r["synthetic"] or r["watch"] or r["proposed"] or r["status"] == "VALIDATED" or not r["record"]:
            continue
        pts, why = score(r["record"])
        if pts >= 7:
            scored.append((pts, oid, r["record"], why))
    scored.sort(key=lambda x: (-x[0], x[1]))
    # a mix: round-robin over domains so no single domain fills the set
    by_dom: dict[str, list] = {}
    for item in scored:
        by_dom.setdefault(domain_of(item[2]), []).append(item)
    chosen, i = [], 0
    while len(chosen) < n and any(by_dom.values()):
        for dom in sorted(by_dom, key=lambda d: -len(by_dom[d])):
            if by_dom[dom] and len(chosen) < n:
                chosen.append(by_dom[dom].pop(0))
    os.makedirs(EVAL_DIR, exist_ok=True)
    with open(CANDIDATES, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["keep (Y/N)", "ref", "inventory", "domain", "score", "title", "author", "date", "description (first 90)", "technique", "dimensions", "has", "note"])
        for pts, oid, rec, why in chosen:
            w.writerow(["Y", oid, rec.get("inventory"), domain_of(rec), pts, rec.get("title"), rec.get("author"), rec.get("date"),
                        (rec.get("description") or "")[:90], rec.get("technique"), rec.get("dimensions"), " · ".join(why), ""])
    print(f"{len(chosen)} candidates (of {len(scored)} scoring ≥ 7) → {os.path.relpath(CANDIDATES, REPO_ROOT)}")
    print("domains: " + " · ".join(f"{d} {sum(1 for c in chosen if domain_of(c[2]) == d)}" for d in sorted({domain_of(c[2]) for c in chosen})))
    if do_print:
        print(f"\n{'ref':16} {'inv':12} {'dom':12} sc  title / author / date")
        for pts, oid, rec, why in chosen:
            print(f"{oid:16} {str(rec.get('inventory') or '')[:12]:12} {domain_of(rec):12} {pts:>2}  {(rec.get('title') or '')[:48]} / {(rec.get('author') or '')[:28]} / {rec.get('date') or ''}")
    print("\nnext: open the CSV, set keep=N on the ones you do not want (aim for 20 Y), then: python src\\agents\\golden_set.py --freeze")
    return chosen


def strike(refs: list[str]) -> None:
    """Edit the candidates CSV by command: keep=N for each ref; keep=Y for a ref written as +REF. Prints the resulting count."""
    if not os.path.exists(CANDIDATES):
        raise SystemExit("no candidates file - run --propose first")
    with open(CANDIDATES, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f)); fields = list(rows[0].keys())
    no = {r for r in refs if not r.startswith("+")}; yes = {r[1:] for r in refs if r.startswith("+")}
    seen = set()
    for row in rows:
        if row["ref"] in no: row["keep (Y/N)"] = "N"; seen.add(row["ref"])
        if row["ref"] in yes: row["keep (Y/N)"] = "Y"; seen.add(row["ref"])
    missing = (no | yes) - seen
    with open(CANDIDATES, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    kept = sum(1 for r in rows if (r.get("keep (Y/N)") or "").strip().upper() == "Y")
    print(f"candidates: {kept} kept (Y), {len(rows) - kept} struck (N)" + (f" · not found: {', '.join(sorted(missing))}" if missing else ""))
    if kept != 20:
        print("note: the golden set is meant to hold 20 — adjust with --strike REF / --strike +REF before --freeze")


def freeze(container) -> None:
    if not os.path.exists(CANDIDATES):
        raise SystemExit("no candidates file - run --propose first")
    keep = [row for row in csv.DictReader(open(CANDIDATES, encoding="utf-8-sig")) if (row.get("keep (Y/N)") or "").strip().upper() == "Y"]
    recs = records(container)
    out = {"purpose": "golden set for Folio accuracy (measurement plan M2): the curators' finished records are the reference",
           "frozen": now_iso(), "count": len(keep), "objects": []}
    for row in keep:
        r = recs.get(row["ref"])
        if r:
            out["objects"].append({"ref": row["ref"], "inventory": r["record"].get("inventory"), "reference_record": r["record"], "note": row.get("note") or ""})
    with open(FROZEN, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"frozen: {len(out['objects'])} objects → {os.path.relpath(FROZEN, REPO_ROOT)}  (commit it; the evaluation reads this file, never the live store)")


def main():
    ap = argparse.ArgumentParser(description="the cataloguing golden set: candidates by completeness, then a frozen reference")
    ap.add_argument("--propose", type=int, metavar="N", help="choose N candidates across domains and write the CSV")
    ap.add_argument("--print", action="store_true", help="also print the table")
    ap.add_argument("--freeze", action="store_true", help="freeze the keep=Y rows into golden-set.json")
    ap.add_argument("--strike", nargs="+", metavar="REF", help="set keep=N on these refs in the candidates CSV (and Y on any ref given as +REF)")
    args = ap.parse_args()
    if not (args.propose or args.freeze or args.strike):
        ap.error("give --propose N, --strike REF..., or --freeze")
    if args.strike:
        strike(args.strike)
        if not (args.propose or args.freeze):
            return
    container = get_container(create=False)
    if args.propose:
        propose(container, args.propose, args.print)
    if args.freeze:
        freeze(container)


if __name__ == "__main__":
    main()
