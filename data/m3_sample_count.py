"""m3_sample_count.py - Lantern (sample museum: MNAR) - rights rule v0.5.3 counted offline on the real records read
(16 October 2026)

What it counts: the 69 of the 155 works that rule v0.5.2 sends to a person (UNDETERMINED, R6) whose national-catalogue notices
were read on 13 and 14 Oct (docs/rights-155-sample-2026-10-13.md; docs/design-notes/m3-judgement-sample-2026-10-14.md). The
records are data/fixtures/rights_155_sample.json: author and date verbatim from the curation sheet, « Précisions sur l'auteur »
and « Période de création » as the two notes quote them. Each record is decided twice by the repo's own rule - v0.5.2's reading
(cachet_core.READ_AGAIN = False) and v0.5.3's - and the count is printed: how many v0.5.3 decides, how, and why each other one
stays with a person.

This is a SAMPLE count, not M3. M3 is measured on the loaded records by the dev box's read-only dry run
(python data\\redecide_rights.py - its M3 line). The notes' own readings (note_verdict) are shown beside the rule's, never counted.

Repo root, offline (standard library + the rule; no Azure, no network):
    python data\\m3_sample_count.py              the 69, one line each, then the count ("hold": decisions page 3b)
    python data\\m3_sample_count.py --flag       the same with the 1926-1955 deaths decided public domain and flagged
    python data\\m3_sample_count.py --selftest   offline checks
"""
from __future__ import annotations
import argparse, collections, csv, datetime, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
if os.path.join(REPO, "src", "agents") not in sys.path:
    sys.path.insert(0, os.path.join(REPO, "src", "agents"))
import cachet_core                                                        # noqa: E402  - the rule itself (standard library only)

VERSION = "m3-sample-count-v1.0-2026-10-16"
SAMPLE = os.path.join(HERE, "fixtures", "rights_155_sample.json")
SHEET = os.path.join(HERE, "curation_sheet_prescreened_v2.csv")
FIELDS = ("author", "date", "period", "author_note", "domain", "museum_key")      # what the rule is given - nothing else


def load(path: str = SAMPLE) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)["records"]


def record(r: dict) -> dict:
    return {k: r[k] for k in FIELDS if r.get(k) is not None}


def decide_both(r: dict, today: datetime.date, mpf: str = "hold") -> tuple[cachet_core.Decision, cachet_core.Decision]:
    """(v0.5.2's decision, v0.5.3's) on the record - the module switches are put back whatever happens."""
    old = cachet_core.READ_AGAIN, cachet_core.MORT_POUR_LA_FRANCE
    try:
        cachet_core.READ_AGAIN = False
        first = cachet_core.decide(record(r), today)
        cachet_core.READ_AGAIN, cachet_core.MORT_POUR_LA_FRANCE = True, mpf
        return first, cachet_core.decide(record(r), today)
    finally:
        cachet_core.READ_AGAIN, cachet_core.MORT_POUR_LA_FRANCE = old


def count(recs: list[dict], today: datetime.date, mpf: str = "hold") -> dict:
    out = {"n": len(recs), "v052_person": 0, "decided": collections.Counter(), "person": collections.Counter(), "flagged": [], "rows": []}
    for r in recs:
        first, d = decide_both(r, today, mpf)
        out["v052_person"] += first.rule == "R6"
        if d.rule == "R6":
            out["person"][d.basis.get("reason") or "-"] += 1
        else:
            out["decided"][(d.rights_status, d.rule)] += 1
            if d.needs_human and d.basis.get("reason") == "check_mort_pour_la_france":
                out["flagged"].append(r["ref"])
        out["rows"].append((r, first, d))
    return out


def _yes(verdict: str) -> bool:
    """The note reads the work as decidable from the record itself (« Yes (a) », « Not (a); yes (b) », « Yes – record »)."""
    v = verdict.lower()
    return v.startswith("yes (") or "yes (b)" in v or v.startswith("yes – record")


def render(c: dict, today: datetime.date, mpf: str) -> list[str]:
    lines = [f"{VERSION} - rule {cachet_core.RULE_VERSION} - {c['n']} records ({os.path.relpath(SAMPLE, REPO)}) - today {today.isoformat()} - "
             f"1926-1955 deaths: {mpf}"]
    for r, first, d in c["rows"]:
        why = d.basis.get("reason") or ""
        dy = d.basis.get("author_death_year") or d.basis.get("work_date_year") or d.basis.get("work_year_latest") or ""
        lines.append(f"  {r['ref']:>15}  v0.5.2 {first.rule:<3} -> {d.rights_status:<14} {d.rule:<4} {why:<26} {str(dy):>6}  | note: {r.get('note_verdict', '')}")
    decided = sum(c["decided"].values()); person = sum(c["person"].values())
    lines += ["",
              f"v0.5.2 sends {c['v052_person']} of {c['n']} to a person.",
              f"v0.5.3 decides {decided} of {c['n']}: " + ", ".join(f"{s} {r} {k}" for (s, r), k in sorted(c["decided"].items())) +
              (f" - {len(c['flagged'])} flagged for a person to check (« mort pour la France »)" if c["flagged"] else ""),
              f"v0.5.3 keeps {person} with a person, each with its reason: " + ", ".join(f"{k} {v}" for k, v in c["person"].most_common())]
    differ = [(r["ref"], r.get("note_verdict", "")) for r, _, d in c["rows"] if _yes(r.get("note_verdict", "")) == (d.rule == "R6")]
    if differ:
        lines.append(f"where the rule and the note's reading differ ({len(differ)}; shown, never counted): " + " · ".join(f"{ref} ({v})" for ref, v in differ))
    lines.append("a SAMPLE count (69 of the 155), not M3: M3 is measured on the loaded records by the dev box's dry run (redecide_rights.py)")
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description="rule v0.5.3 counted offline on the 69 records read on the national catalogue")
    ap.add_argument("--flag", action="store_true", help="decide the 1926-1955 deaths public domain and flag them (decisions page 3b's other choice)")
    ap.add_argument("--today", default=None, help="YYYY-MM-DD (default: today)")
    ap.add_argument("--selftest", action="store_true", help="offline checks")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if a.selftest:
        return selftest()
    today = datetime.date.fromisoformat(a.today) if a.today else datetime.date.today()
    mpf = "flag" if a.flag else "hold"
    print("\n".join(render(count(load(), today, mpf), today, mpf)))
    return 0


# ----------------------------------------------------------------------------- offline check
def selftest() -> int:
    today = datetime.date(2026, 10, 16)
    checks = []

    def check(name, ok, detail=""):
        checks.append(bool(ok)); print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))

    recs = load()
    with open(SHEET, encoding="utf-8-sig") as f:
        sheet = {r["ref"]: r for r in csv.DictReader(f)}
    check("the sample is the 69 records read, each once, each on the curation sheet with its author and date verbatim",
          len(recs) == 69 and len({r["ref"] for r in recs}) == 69
          and all(r["ref"] in sheet and (r["author"] or "") == sheet[r["ref"]]["author"] and (r["date"] or "") == sheet[r["ref"]]["date"] for r in recs),
          [r["ref"] for r in recs if r["ref"] not in sheet or (r["author"] or "") != sheet[r["ref"]]["author"]])
    hold, flag = count(recs, today, "hold"), count(recs, today, "flag")
    check("v0.5.2's reading sends every one of the 69 to a person (they are from the 155)", hold["v052_person"] == 69, hold["v052_person"])
    check("v0.5.3: decided + kept with a person = 69, and what it decides it decides by a rule (never R6)",
          sum(hold["decided"].values()) + sum(hold["person"].values()) == 69 and all(r != "R6" for (_, r) in hold["decided"]), hold["decided"])
    rows6 = [(r, d) for r, _, d in hold["rows"] if d.rule == "R6"]
    check("every work kept with a person says why: a reason, a French and an English note",
          all(d.basis.get("reason") and d.note and d.note_en for _, d in rows6), [r["ref"] for r, d in rows6 if not d.basis.get("reason")])
    held = [r["ref"] for r, d in rows6 if d.basis.get("reason") == "check_mort_pour_la_france"]
    lo, hi = cachet_core.mpf_window(today)
    check("hold: no public-domain decision rests on a death in 1926-1955; each one is held with a person, its death year filled in",
          held and all(lo <= d.basis["author_death_year"] <= hi for r, d in rows6 if r["ref"] in held)
          and not any(lo <= (d.basis.get("author_death_year") or 0) <= hi for _, _, d in hold["rows"] if d.rights_status == "PUBLIC_DOMAIN"), held)
    check("flag: the held works are decided public domain and flagged for a person; nothing else moves",
          sorted(flag["flagged"]) == sorted(held) and sum(flag["decided"].values()) == sum(hold["decided"].values()) + len(held)
          and all(d.rights_status == "PUBLIC_DOMAIN" and d.needs_human for r, _, d in flag["rows"] if r["ref"] in held),
          (flag["flagged"], held))
    check("every decision v0.5.3 takes quotes what it read (basis.read_again) in both notes",
          all(d.basis.get("read_again") and "v0.5.3" in d.note and "v0.5.3" in d.note_en for _, _, d in hold["rows"] if d.rule != "R6"))
    out = render(hold, today, "hold")
    check("the report names the rule version and says it is a sample count, not M3",
          cachet_core.RULE_VERSION in out[0] and any("not M3" in x for x in out) and any(x.startswith("v0.5.3 decides") for x in out))
    tampered = [{**r, "note_verdict": "Yes (a)"} for r in recs]
    check("the notes' own readings are never counted: the same counts whatever they say",
          count(tampered, today, "hold")["decided"] == hold["decided"] and count(tampered, today, "hold")["person"] == hold["person"])
    print(f"\nselftest: {sum(checks)}/{len(checks)} checks ok")
    return 0 if all(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
