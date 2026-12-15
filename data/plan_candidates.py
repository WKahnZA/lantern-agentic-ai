"""plan_candidates.py - Lantern (sample museum: MNAR) - which exhibition themes does THIS collection answer with 7-10 works? (8 Oct 2026)

The planning assistant (src/workbench/app/maquette.py) groups works by what they share - artist, school, technique, domain, period,
the words of their titles and descriptions. Whether a theme returns seven works or none depends on the records the museum holds,
so before the demonstration this script asks the data: it runs the same grouping and the same feasibility rules over the record
view and prints, for each candidate theme, how many works answer, the GO / CONDITIONAL / NO split for the destination, and the
shortlist itself. It also lists the artists and the subject words that occur most among the validated and published works -
the themes the collection can actually carry. Read-only; no Azure call; nothing written.

Dev box, repo root, after  python data\\load_events.py --replay  (records_view.json):
    python data\\plan_candidates.py
    python data\\plan_candidates.py --destination "Abu Dhabi" --theme "Pierre Daura" --theme "nature morte"
    python data\\plan_candidates.py --destination "Pays-Bas" --k 10
"""
from __future__ import annotations
import argparse, collections, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "src", "workbench", "app"))

DEFAULT_THEMES = ["paysages hollandais, vaches et bergers", "Pierre Daura", "nature morte", "portrait", "paysage", "sculpture bronze",
                  "gravure estampe", "scène religieuse saint", "cheval", "marine bateau", "fleurs fruits", "village neige", "composition abstraite"]


def load_view(path: str) -> list[dict]:
    with open(path, encoding="utf-8-sig") as f:
        view = json.load(f)
    view = view.get("objects", view) if isinstance(view, dict) else view
    out = []
    for rec in view:
        r = dict(rec)
        # the replay's view and the Workbench's read model name a few things differently - the planner reads the Workbench's names
        if "rights_decision" not in r and isinstance(r.get("rights"), dict):
            r["rights_decision"] = r["rights"]
        if "rights_decision" in r and isinstance(r["rights_decision"], dict) and "rights_status" not in r["rights_decision"] and r.get("rights_status"):
            r["rights_decision"]["rights_status"] = r["rights_status"]
        r.setdefault("objectId", r.get("ref"))
        out.append(r)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--view", default="records_view.json")
    ap.add_argument("--destination", default="Abu Dhabi")
    ap.add_argument("--theme", action="append", help="a candidate theme (repeatable); default: a built-in list")
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--min", type=int, default=7, help="the smallest shortlist worth showing")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        import maquette
    except ImportError:
        print("src\\workbench\\app\\maquette.py not found beside this repo - run from the repo root"); return 1
    if not os.path.exists(a.view):
        print(f"{a.view} not found - run  python data\\load_events.py --replay  first (dev box)"); return 1
    view = load_view(a.view)
    showable = [r for r in view if r.get("status") in ("VALIDATED", "PUBLISHED") and (r.get("record") or {}).get("title")
                and ((r.get("record") or {}).get("record_type") or r.get("record_type")) != "info"
                and ((r.get("collection") or {}).get("collection_status") or "IN_COLLECTION") == "IN_COLLECTION"]
    print(f"{len(view)} objects in the view - {len(showable)} a curator could show (validated or published, in the collection)")
    print(f"destination: {a.destination} - shortlist size: {a.k}\n")

    # 1. what the collection can carry: the artists and the subject words with the most showable works
    authors = collections.Counter((r["record"].get("author") or "").strip() for r in showable if (r["record"].get("author") or "").strip())
    words = collections.Counter()
    for r in showable:
        words.update(maquette.content_words(" ".join(str(r["record"].get(k) or "") for k in ("title", "subject", "description", "denomination"))))
    print("== Artists with the most showable works ==")
    for name, n in authors.most_common(8):
        print(f"{n:5}  {name[:70]}")
    print("\n== Subject words with the most showable works (stems) ==")
    print("  " + " · ".join(f"{w} ({n})" for w, n in words.most_common(30)))

    # 2. the candidate themes
    themes = a.theme or DEFAULT_THEMES + [n for n, c in authors.most_common(3) if c >= a.min]
    print(f"\n== Candidate themes (want {a.min}-{a.k} works, mostly GO or CONDITIONAL) ==")
    results = []
    for th in themes:
        rows = maquette.shortlist(th, showable, destination=a.destination, k=a.k)
        s = maquette.summary(rows)
        results.append((th, rows, s))
        verdict = "DEMO-READY" if len(rows) >= a.min and (s["GO"] + s["CONDITIONAL"]) >= a.min else ("thin" if rows else "nothing")
        print(f"{len(rows):3} works  GO {s['GO']:2}  COND {s['CONDITIONAL']:2}  NO {s['NO']:2}   {verdict:10}  {th}")
    best = [x for x in results if len(x[1]) >= a.min]
    best.sort(key=lambda x: (-(x[2]["GO"] + x[2]["CONDITIONAL"]), -len(x[1])))
    for th, rows, s in best[:3]:
        print(f"\n== Shortlist: {th}  ({len(rows)} works; GO {s['GO']} - CONDITIONAL {s['CONDITIONAL']} - NO {s['NO']}) ==")
        for i, r in enumerate(rows, 1):
            why = "; ".join(f"{k}: {v}" for k, v in r["why"])[:60]
            top = next((x["en"] for x in r["feasibility"]["reasons"] if x["severity"] in ("no", "conditional")), "")
            print(f"{i:3}. {r['feasibility']['flag']:<12} {(r['title'] or '')[:42]:<42} {(r['author'] or '')[:24]:<24} {str(r['date'] or '')[:9]:<9} {why}")
            if top:
                print(f"     - {top[:110]}")
    if not best:
        print(f"\nno theme reached {a.min} works - try the artists above as themes, or lower --min")
    print("\nnext: type the chosen theme in the Workbench's Exhibitions and loans tab with the same destination; the screen must show the same list")
    return 0


if __name__ == "__main__":
    sys.exit(main())
