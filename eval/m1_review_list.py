r"""m1_review_list.py - the works validated in seconds during the two void M1 runs of 15 Oct 2026 (tracker F-28). Read-only.

On 15 Oct the two first timed runs were void (the "by hand" works were already catalogued, so each took 12-24 seconds), but the
validations they wrote are real: each one is now the record of that work, and the publishing sequence may have put it online.
This lists every work in those runs - what the validation changed, who did it and when, and whether the work is public now -
so a curator can re-read each one and confirm it, or correct it through the Workbench's correction form.

  python m1_review_list.py                     both 15 Oct plans (eval\sessions\M1-plan-2026-10-15*.json) and timings files
                                               (M1-2026-10-15*.csv), plus every other validation a person made that day, from the store
  python m1_review_list.py --plans a.json b.json --day 2026-10-15      other plans or another day (bare names find eval\sessions)
  python m1_review_list.py --selftest          offline checks (no store, no network, no settings read)

Prints the list (public works with changes first) and writes a tick list beside the plans: eval\sessions\M1-review-<day>.md.
Nothing is written to the store. Roles: your own account (Cosmos data plane read) - the dev box has it.
"""
from __future__ import annotations
import argparse, csv, datetime, glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
SESSIONS = os.path.join(HERE, "sessions")
VERSION = "m1-review-list-v1.1-2026-10-15"   # v1.1: the timings files and the day's other validations too - a plan overwritten by a later pick loses no work
WORKBENCH = os.environ.get("WORKBENCH_URL", "https://ca-workbench-museum-demo-frc.yourenv-00000000.francecentral.azurecontainerapps.io")
sys.path.insert(0, os.path.join(REPO, "data")); sys.path.insert(0, os.path.join(REPO, "src", "functions"))
from load_events import current_record      # noqa: E402  (offline-safe: the store client loads only inside get_container)
import publishing                             # noqa: E402  (offline-safe: the gate is pure)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

IGNORE = {"has_image", "deposit_consent", "record_type"}           # derived, not catalogue text
SHORT = ("title", "author", "date", "technique", "dimensions")      # shown before -> after in the tick list
CHECK = {"accepted_as_is": "Folio's proposal accepted as it stood - read the changed fields against the photo and the old record",
         "edited": "Folio's proposal with edits - read the fields kept from Folio",
         "correction": "the correction form - confirm nothing was lost or mistyped in the changed fields",
         "catalogued_by_hand": "catalogued by hand - read every field",
         "validated_as_imported": "validated as it stood - nothing changed"}


def _seq(e) -> int:
    return int(e.get("seq") or 0)


def in_sessions(path: str) -> str:
    if path and not os.path.exists(path) and os.path.exists(os.path.join(SESSIONS, os.path.basename(path))):
        return os.path.join(SESSIONS, os.path.basename(path))
    return path


def load_plans(paths: list[str]) -> list[dict]:
    """The works of each plan, in plan order; a work in two plans is listed once (its first run)."""
    out, seen = [], set()
    for i, p in enumerate(paths, 1):
        with open(in_sessions(p), encoding="utf-8") as f:
            plan = json.load(f)
        for o in plan.get("objects", []):
            if o.get("ref") and o["ref"] not in seen:
                seen.add(o["ref"]); out.append({"run": i, "plan": os.path.basename(p), "mode": o.get("mode"), "ref": o["ref"], "title": o.get("title") or ""})
    return out


def load_timings(paths: list[str], seen: set, first_run: int) -> list[dict]:
    """Works named in the timings files (the stopwatch's CSV) that no plan listed - a plan overwritten by a later pick."""
    out = []
    for p in paths:
        with open(in_sessions(p), encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                ref = (row.get("ref") or "").strip()
                if ref and ref not in seen:
                    seen.add(ref); out.append({"run": first_run, "plan": os.path.basename(p), "mode": row.get("mode") or "?", "ref": ref, "title": row.get("title") or ""})
    return out


def day_validations(events: list[dict], day: str) -> dict:
    """ref -> title, for every RecordValidated a PERSON wrote that day (not a script or an assistant)."""
    out = {}
    for e in events:
        if e.get("type") == "RecordValidated" and str(e.get("ts") or "").startswith(day) and ((e.get("actor") or {}).get("type") or "person") != "system":
            out.setdefault(e.get("objectId"), ((e.get("payload") or {}).get("record_after") or {}).get("title") or "")
    return out


def to_local(ts: str, tz=None) -> str:
    try:
        t = datetime.datetime.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return str(ts)[:16]
    return t.astimezone(tz).strftime("%d %b %H:%M")


def _norm(v) -> str:
    return " ".join(str(v).split()) if v not in (None, "") else ""


def review_row(obj: dict, events: list[dict], day: str, tz=None) -> dict:
    evs = sorted(events, key=_seq)
    vals = [e for e in evs if e.get("type") == "RecordValidated" and str(e.get("ts") or "").startswith(day)]
    row = dict(obj, validated=False, public=publishing.gate(evs)["is_public"] if evs else False, changed=[], emptied=[], diff={}, later=None)
    if not vals:
        row["check"] = f"not validated on {day} - nothing to review" if evs else "not in the store - nothing to review"
        return row
    v = vals[-1]; p = v.get("payload") or {}
    before = current_record([e for e in evs if _seq(e) < _seq(v)])[0]
    after = p.get("record_after") or {}
    keys = [k for k in list(after) + [k for k in before if k not in after] if k not in IGNORE and not str(k).startswith("_")]
    changed = [k for k in keys if _norm(before.get(k)) != _norm(after.get(k))]
    later = [e for e in evs if e.get("type") == "RecordValidated" and _seq(e) > _seq(v)]
    actor = v.get("actor") or {}
    row.update(validated=True, when=to_local(v.get("ts"), tz), who=actor.get("display") or actor.get("id") or "?", decision=p.get("decision") or "?",
               changed=changed, emptied=[k for k in changed if _norm(before.get(k)) and not _norm(after.get(k))],
               diff={k: (_norm(before.get(k)), _norm(after.get(k))) for k in changed},
               later=to_local(later[-1].get("ts"), tz) if later else None)
    row["check"] = (("validated again since (" + row["later"] + ") - the later validation is the record; nothing to review") if later
                    else CHECK.get(row["decision"], "read the record") if changed else "validated with no change to the record - nothing to read")
    return row


def order(rows: list[dict]) -> list[dict]:
    """Public works whose record changed first (they are online), then other changes, then the rest; plan order inside each group."""
    def rank(r):
        live = r["validated"] and not r["later"]
        return (0 if live and r["public"] and r["changed"] else 1 if live and r["changed"] else 2 if live else 3, r["run"] or 99)
    return sorted(rows, key=rank)


def summary(rows: list[dict], day: str) -> str:
    val = [r for r in rows if r["validated"] and not r["later"]]
    other = sum(1 for r in rows if not r["run"])
    return (f"{len(rows) - other} works in the runs" + (f" and {other} other work(s) a person validated that day" if other else "") + f"; {len(val)} carry a {day} validation still in force "
            f"({sum(1 for r in val if r['decision'] in ('accepted_as_is', 'edited'))} from Folio's proposal, "
            f"{sum(1 for r in val if r['decision'] not in ('accepted_as_is', 'edited'))} by hand or correction); "
            f"{sum(1 for r in val if r['changed'])} changed the record; {sum(1 for r in val if r['public'])} public now; "
            f"{sum(1 for r in val if r['emptied'])} emptied a field")


def tick_list(rows: list[dict], day: str) -> str:
    lines = [f"# Works validated in the void M1 runs of {day} - review list", "", f"Made by {VERSION} on {datetime.datetime.now():%Y-%m-%d %H:%M}. Read-only list; "
             "correct a work through the Workbench's correction form (a public work is republished by the publishing sequence).", "",
             summary(rows, day) + ".", ""]
    for r in order(rows):
        head = f"- [ ] **{r['ref']}** - {r['title'][:70]} - " + (f"run {r['run']}, {r['mode']} half" if r["run"] else "another validation that day (not in a timed run)")
        if not r["validated"] or r["later"]:
            lines += [head + f" - {r['check']}", ""]; continue
        lines += [head + f" - {'**public now**' if r['public'] else 'not public'}",
                  f"  - validated {r['when']} by {r['who']} ({r['decision']}): {r['check']}"]
        if r["emptied"]:
            lines.append(f"  - **emptied:** {', '.join(r['emptied'])}")
        for k in r["changed"]:
            b, a = r["diff"][k]
            lines.append(f"  - {k}: {b[:80] or '(empty)'} -> {a[:80] or '(empty)'}" if k in SHORT else f"  - {k} now: {a[:160] or '(empty)'}")
        lines += [f"  - open: {WORKBENCH}/objects/{r['ref']}", ""]
    return "\n".join(lines) + "\n"


def fetch_day_validations(day: str) -> list[dict]:
    from load_events import get_container
    c = get_container(create=False)
    return list(c.query_items("SELECT * FROM c WHERE c.type = 'RecordValidated' AND STARTSWITH(c.ts, @d)",
                              parameters=[{"name": "@d", "value": day}], enable_cross_partition_query=True))


def fetch_events(refs: list[str]) -> dict:
    from load_events import get_container
    c = get_container(create=False)
    return {ref: list(c.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}], partition_key=ref)) for ref in refs}


def run(plans: list[str], day: str, events_file: str | None = None, out: str | None = None, tz=None, timings: list[str] | None = None) -> int:
    if not plans and not timings:
        print(f"No plan or timings files found for {day} in {SESSIONS} - name them: --plans <file> <file>"); return 2
    objs = load_plans(plans)
    objs += load_timings(timings or [], {o["ref"] for o in objs}, len(plans) + 1)
    if events_file:
        with open(events_file, encoding="utf-8") as f:
            every = json.load(f)
        by = {}
        for e in every:
            by.setdefault(e.get("objectId"), []).append(e)
        day_vals = day_validations(every, day)
    else:
        day_vals = day_validations(fetch_day_validations(day), day)
    known = {o["ref"] for o in objs}
    objs += [{"run": 0, "plan": "the store", "mode": "other", "ref": ref, "title": title} for ref, title in sorted(day_vals.items()) if ref not in known]
    if not events_file:
        by = fetch_events([o["ref"] for o in objs])
    rows = [review_row(o, by.get(o["ref"], []), day, tz) for o in objs]
    print(f"== M1 review list - {day} - {', '.join(os.path.basename(p) for p in plans)} ==")
    for r in order(rows):
        state = ("PUBLIC " if r["public"] else "       ") if r["validated"] and not r["later"] else "       "
        what = (f"{r['when']}  {r['decision']:<16} changed: {', '.join(r['changed']) or '-'}" + (f"  EMPTIED: {', '.join(r['emptied'])}" if r["emptied"] else "")) if r["validated"] and not r["later"] else r["check"]
        print(f"  {state}{r['ref']:<12} {('run ' + str(r['run'])) if r['run'] else 'other'} {r['mode']:<8} {r['title'][:34]:<34}  {what}")
    print("\n  " + summary(rows, day))
    out = out or os.path.join(SESSIONS, f"M1-review-{day}.md")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(tick_list(rows, day))
    print(f"  tick list: {out}")
    return 0


# ----------------------------------------------------------------------------- self-test (offline)
def selftest() -> int:
    import tempfile
    azure_at_start = {m for m in sys.modules if m.startswith("azure")}   # the dev box may load some at start-up; the test adds none
    ok = fail = 0
    def check(name, cond):
        nonlocal ok, fail
        ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)
    tz = datetime.timezone(datetime.timedelta(hours=2))
    imp = {"title": "Nature morte", "author": "Anonyme", "date": "18e siècle", "technique": "huile sur toile", "description": "Fruits sur une table."}
    def ev(ref, seq, t, payload=None, ts=None, who="Alex Martin"):
        return {"objectId": ref, "seq": seq, "type": t, "ts": ts or f"2026-10-15T11:{seq:02d}:00Z", "payload": payload or {}, "actor": {"id": "w", "display": who}}
    base = lambda ref: [ev(ref, 1, "ObjectRegistered", ts="2026-09-20T08:00:00Z"), ev(ref, 2, "MetadataImported", {"record": dict(imp)}, ts="2026-09-20T08:00:00Z")]
    a1 = base("A1") + [ev("A1", 3, "MetadataProposed"), ev("A1", 4, "RecordValidated", {"decision": "accepted_as_is", "proposal_seq": 3,
                       "record_after": dict(imp, title="Nature morte aux pêches", keywords="fruits ; table ; nature morte")})]
    m1 = base("M1") + [ev("M1", 3, "RecordValidated", {"decision": "correction", "record_after": dict(imp, description="")})]
    m2 = base("M2") + [ev("M2", 3, "RecordValidated", {"decision": "correction", "record_after": dict(imp)}, ts="2026-10-14T09:00:00Z")]
    a2 = base("A2") + [ev("A2", 3, "RecordValidated", {"decision": "accepted_as_is", "record_after": dict(imp, title="X")}),
                       ev("A2", 4, "RecordValidated", {"decision": "correction", "record_after": dict(imp)}, ts="2026-10-16T08:00:00Z")]
    r = review_row({"run": 1, "mode": "assisted", "ref": "A1", "title": "t"}, a1, "2026-10-15", tz)
    check("an accepted proposal: the changed fields are found against the imported record (title, keywords), decision and SAST time kept",
          r["validated"] and r["changed"] == ["title", "keywords"] and r["decision"] == "accepted_as_is" and r["when"] == "15 Oct 13:04" and r["who"] == "Alex Martin")
    r = review_row({"run": 1, "mode": "manual", "ref": "M1", "title": "t"}, m1, "2026-10-15", tz)
    check("a correction that emptied a field is flagged as emptied", r["emptied"] == ["description"] and r["changed"] == ["description"])
    m3 = base("M3") + [ev("M3", 3, "RecordValidated", {"decision": "correction", "edits": {}, "record_after": dict(imp)})]
    r = review_row({"run": 1, "mode": "manual", "ref": "M3", "title": "t"}, m3, "2026-10-15", tz)
    check("a validation that changed nothing says so (nothing to read)", r["validated"] and r["changed"] == [] and "no change" in r["check"])
    r = review_row({"run": 2, "mode": "manual", "ref": "M2", "title": "t"}, m2, "2026-10-15", tz)
    check("a work validated on another day only is listed as nothing to review", not r["validated"] and "not validated on 2026-10-15" in r["check"])
    r = review_row({"run": 2, "mode": "assisted", "ref": "A2", "title": "t"}, a2, "2026-10-15", tz)
    check("a work validated again since (16 Oct) is listed with the later validation, nothing to review", r["later"] == "16 Oct 10:00" and "validated again since" in r["check"])
    pub = a1 + [ev("A1", 5, "Published", {"doc_schema": 3})]
    unpub = pub + [ev("A1", 6, "Unpublished")]
    check("public now: a Published after the validation is public; an Unpublished after it is not (the publishing gate's own rule)",
          review_row({"run": 1, "mode": "assisted", "ref": "A1", "title": "t"}, pub, "2026-10-15", tz)["public"]
          and not review_row({"run": 1, "mode": "assisted", "ref": "A1", "title": "t"}, unpub, "2026-10-15", tz)["public"])
    check("a work missing from the store is listed, never a crash", "not in the store" in review_row({"run": 1, "mode": "manual", "ref": "Z", "title": "t"}, [], "2026-10-15", tz)["check"])
    rows = [review_row({"run": 1, "mode": "manual", "ref": "M1", "title": "t"}, m1, "2026-10-15", tz),
            review_row({"run": 2, "mode": "manual", "ref": "M2", "title": "t"}, m2, "2026-10-15", tz),
            review_row({"run": 1, "mode": "assisted", "ref": "A1", "title": "t"}, pub, "2026-10-15", tz)]
    check("order: public works with changes first, then other changes, then nothing to review", [x["ref"] for x in order(rows)] == ["A1", "M1", "M2"])
    d = tempfile.mkdtemp()
    def put(name, obj):
        with open(os.path.join(d, name), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
    put("p1.json", {"objects": [{"ref": "A1", "mode": "assisted", "title": "Nature morte"}, {"ref": "M1", "mode": "manual", "title": "N"}]})
    put("p2.json", {"objects": [{"ref": "A1", "mode": "assisted", "title": "dup"}, {"ref": "M2", "mode": "manual", "title": "N2"}]})
    t1 = base("T1") + [ev("T1", 3, "RecordValidated", {"decision": "correction", "record_after": dict(imp, title="Paysage")})]
    x9 = base("X9") + [ev("X9", 3, "RecordValidated", {"decision": "edited", "record_after": dict(imp, title="Vase")})]
    s9 = base("S9") + [dict(ev("S9", 3, "RecordValidated", {"decision": "accepted_as_is", "record_after": dict(imp)}), actor={"type": "system", "id": "seed"})]
    put("ev.json", pub + m1 + m2 + t1 + x9 + s9)
    with open(os.path.join(d, "t.csv"), "w", encoding="utf-8", newline="") as f:
        f.write("measure,ref,mode,title\nM1,A1,assisted,dup\nM1,T1,manual,Paysage\n")
    global SESSIONS
    keep = SESSIONS; SESSIONS = d
    try:
        objs = load_plans(["p1.json", "p2.json"])
        check("plans: bare names find eval/sessions; a work in both runs is listed once, under its first run", [(o["ref"], o["run"]) for o in objs] == [("A1", 1), ("M1", 1), ("M2", 2)])
        out = os.path.join(d, "review.md")
        rc = run(["p1.json", "p2.json"], "2026-10-15", events_file=os.path.join(d, "ev.json"), out=out, tz=tz, timings=["t.csv"])
        with open(out, encoding="utf-8") as f:
            md = f.read()
        check("end to end from an events file: the tick list carries a box per work, the public flag, the emptied field and an open link",
              rc == 0 and md.count("- [ ]") == 5 and "**public now**" in md and "**emptied:** description" in md and "/objects/A1" in md
              and "title: Nature morte -> Nature morte aux pêches" in md)
        check("v1.1 a work only in a timings file (its plan overwritten) is listed under its own run; a work in both is listed once",
              "**T1** - Paysage - run 3, manual half" in md and md.count("**A1**") == 1)
        check("v1.1 another work a person validated that day is listed apart; a script's validation is not",
              "**X9**" in md and "another validation that day" in md and "**S9**" not in md and "1 other work(s) a person validated that day" in md)
        check("no plan and no timings files: a plain message and exit 2, no crash", run([], "2026-10-15", tz=tz) == 2)
    finally:
        SESSIONS = keep
    check("offline: the self-test loaded neither the store client nor any Azure library", {m for m in sys.modules if m.startswith("azure")} <= azure_at_start)
    print(f"\n{ok} ok, {fail} failed")
    return 1 if fail else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plans", nargs="*"); ap.add_argument("--timings", nargs="*"); ap.add_argument("--day", default="2026-10-15"); ap.add_argument("--events-file"); ap.add_argument("--out")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    plans = a.plans if a.plans else sorted(glob.glob(os.path.join(SESSIONS, f"M1-plan-{a.day}*.json")))
    timings = a.timings if a.timings is not None else sorted(glob.glob(os.path.join(SESSIONS, f"M1-{a.day}*.csv")))
    return run(plans, a.day, a.events_file, a.out, timings=timings)


if __name__ == "__main__":
    sys.exit(main())
