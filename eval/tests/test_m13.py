"""Offline checks for M13 option B, assisted only (16 Oct 2026): eval/m13_intake.py, eval/m13_score.py, the stopwatch running the
M13 plan as it is (timed_sessions.py run, unchanged), and data/make_discovery_pool.py v0.2 (an M13 work is never redrawn).
Run: python eval/tests/test_m13.py
No Azure, no network, no store, no settings: sockets are blocked and every attempt is counted (the last lines say how many).
Every file it writes is in a temporary folder under eval/tests, removed at the end.
"""
from __future__ import annotations
import socket

ATTEMPTS: list[str] = []


def _blocked(*a, **k):
    ATTEMPTS.append(repr(a[:2])[:80])
    raise OSError("network blocked in test_m13.py")


socket.socket.connect = _blocked                      # every route out: connect, create_connection, name lookups
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked

import argparse, contextlib, csv, datetime, io, json, os, re, shutil, sys, tempfile   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
for _p in (EVAL, os.path.join(REPO, "data"), os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import m13_intake as mi                       # noqa: E402
import m13_score as ms                        # noqa: E402
import timed_sessions as ts                   # noqa: E402
import make_discovery_pool as mdp             # noqa: E402
import trace_v0 as trace                      # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
results: list[bool] = []


def check(name: str, cond, detail="") -> None:
    results.append(bool(cond))
    print(("ok   " if cond else "FAIL ") + name + (f"  -- {str(detail)[:400]}" if detail and not cond else ""))


def run_selftest(fn) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = fn()
    return code, buf.getvalue()


TMP = tempfile.mkdtemp(prefix="_m13_", dir=HERE)
try:
    # ------------------------------------------------------------------ 1 the two tools' own offline checks
    code, out = run_selftest(mi.selftest)
    last = out.strip().splitlines()[-1] if out.strip() else ""
    check(f"m13_intake.py selftest: {last}", code == 0 and re.fullmatch(r"\d+ ok, 0 failed", last), out[-600:])
    code, out = run_selftest(ms.selftest)
    last = out.strip().splitlines()[-1] if out.strip() else ""
    check(f"m13_score.py selftest: {last}", code == 0 and re.fullmatch(r"\d+ ok, 0 failed", last), out[-600:])

    # ------------------------------------------------------------------ 2 set-up -> stopwatch (unchanged) -> score, end to end, offline
    st = mi.draw(mi.fake_records(), 8, 2, 4, 13, exclude={"BAD-CORPUS", "BAD-POOL", "BAD-EARLIER"}, name="M13-intake-2026-10-22", year=2026)
    store, blobs = mi.FakeContainer(), mi.FakeBlobs()
    with contextlib.redirect_stdout(io.StringIO()):
        mi.register_set(st, store, blobs, fetch=lambda o: mi._jpeg(o["inventory"]), log=lambda *x: None)
    sealed_of = {o["ref"]: o for o in st["objects"]}
    started_at = datetime.datetime(2026, 10, 22, 7, 0, tzinfo=datetime.timezone.utc)

    def host_answers():
        """The agent host as it answers {for: trace}: Trace's own build_chain on the work's national record, its seconds recorded."""
        for ref in sorted({e["objectId"] for e in store.items}):
            evs = sorted([e for e in store.items if e["objectId"] == ref], key=lambda e: e["seq"])
            if mi.open_request(evs):
                seq, o = evs[-1]["seq"], sealed_of[ref]
                nat = {"record": o["sealed"], "ref": o["sealed"]["ref"], "holder": o["sealed"].get("museum_name"), "citation": {"ref": o["sealed"]["ref"], "url": o["sealed"]["pop_url"]}}
                chain, gaps, watch = trace.build_chain({"ref": ref, "inventory": o["inventory"], "date": o["given"].get("date")}, nat)
                when = started_at.isoformat()
                store.create_item({"id": f"{ref}:{seq + 1:04d}", "objectId": ref, "seq": seq + 1, "type": "ProvenanceAssessed", "ts": when, "actor": {"type": "agent", "id": "trace"},
                                   "payload": {"chain": chain, "gaps": gaps, "grade": trace.grade_of(chain, gaps, "ok"), "watch": watch, "external_status": "ok",
                                               "unverified_externally": False, "national_match": {"ref": o["sealed"]["ref"], "citation": {"url": o["sealed"]["pop_url"]}}}})
                store.create_item({"id": f"{ref}:{seq + 2:04d}", "objectId": ref, "seq": seq + 2, "type": "AssistantsCompleted", "ts": when, "actor": {"type": "agent", "id": "agent-host"},
                                   "payload": {"ran": ["trace"], "for": "trace", "timings_s": {"trace_s": 3.0}}})
    tclock = [0.0]
    with contextlib.redirect_stdout(io.StringIO()):
        mi.research_set(st, store, wait_s=30, poll_s=5, sleep=lambda x: (tclock.__setitem__(0, tclock[0] + x), host_answers()), clock=lambda: tclock[0], log=lambda *x: None)
    by = {}
    for e in store.items:
        by.setdefault(e["objectId"], []).append(e)
    plan = mi.sitting_plan(st, by, workbench="https://wb.test")
    plan_path = os.path.join(TMP, "M13-plan-2026-10-22.json")
    json.dump(plan, open(plan_path, "w", encoding="utf-8"), ensure_ascii=False)
    check("set-up: 10 registered, Trace's chain on each through the host, the stopwatch's plan of 8 - every object with Trace",
          len({e["objectId"] for e in store.items}) == 10 and len(plan["objects"]) == 8 and {o["mode"] for o in plan["objects"]} == {"assisted"} and plan["measure"] == "M13")

    minutes = [3.5, 4.0, 2.5, 5.0, 4.5, 3.0, 6.0, 4.0]
    answers, clock = [], [0.0]
    for i, m in enumerate(minutes):
        answers += [("open", 0), ("stop", m * 60), ("note", "r" if i == 6 else "")]
    feed = iter(answers)

    def read(prompt=""):                                  # the person at the stopwatch: Enter, Enter, the note
        kind, v = next(feed)
        if kind == "stop":
            clock[0] += v
        return v if kind == "note" else ""
    keep_sessions = ts.SESSIONS
    ts.SESSIONS = TMP
    csv_path = os.path.join(TMP, "M13-2026-10-22-Alex.csv")
    try:
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            code = ts.run(argparse.Namespace(plan=plan_path, person="Alex", out=csv_path), read=read, clock=lambda: clock[0])
        shown = buf.getvalue()
    finally:
        ts.SESSIONS = keep_sessions
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    check("stopwatch (timed_sessions.py run, as it is): the M13 plan runs - 8 rows, all with Trace, the sealed pool and set on each row, v1.2's columns first, in order (v1.3 adds bar and design after them)",
          code == 0 and len(rows) == 8 and {r["mode"] for r in rows} == {"assisted"} and {r["pool"] for r in rows} == {mi.POOL}
          and {r["set"] for r in rows} == {st["set"]} and list(rows[0].keys()) == ts.FIELDS
          and ts.FIELDS[:len(ms.FIELDS)] == ms.FIELDS)  # U11: REPO holds stopwatch v1.3 since 11:20; m13_score reads its columns by name
    check("stopwatch: each object shows Trace's line of the card and its inventory number, never a title; r in the note flags a recognised work",
          shown.count("with Trace: read the chain, check each link's source sentence, then Read or Flag") == 8
          and all(r["title"].startswith("MNAR 2026.P.") for r in rows) and not any(x in shown for x in ("essai", "Lion", "PEINTRE", "Dupont"))
          and [r["flag"] for r in rows].count("recognised") == 1 and [float(r["active_seconds"]) for r in rows] == [m * 60 for m in minutes])
    for r in rows:                                        # the person's Read, written by the Workbench during each timing
        evs = by[r["ref"]]
        seq = max(e["seq"] for e in evs) + 1
        pa = max((e for e in evs if e["type"] == "ProvenanceAssessed"), key=lambda e: e["seq"])
        evs.append({"objectId": r["ref"], "seq": seq, "type": "ProvenanceReviewed", "ts": ms.parse_ts(r["stopped_utc"]).isoformat(),
                    "actor": {"type": "person", "id": "alex@demo", "display": "Alex"}, "payload": {"outcome": "no_objection", "note": "", "assessed_seq": pa["seq"]}})
    sets_dir = os.path.join(TMP, "sessions")
    os.makedirs(sets_dir)
    json.dump(st, open(os.path.join(sets_dir, st["set"] + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
    events_path = os.path.join(TMP, "events.json")
    json.dump([e for v in by.values() for e in v], open(events_path, "w", encoding="utf-8"), ensure_ascii=False)
    keep_mi = mi.SESSIONS
    mi.SESSIONS = sets_dir
    try:
        ns = argparse.Namespace(csv=csv_path, check_events=False, events_file=events_path, set="", exclude="", why="", reviewed="", out="", stated_min=ms.STATED_MIN)
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            ms.score(ns)
        first = buf.getvalue()
        ns.reviewed = "read: the recognised work kept, its time stands"
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            ms.score(ns)
        second = buf.getvalue()
    finally:
        mi.SESSIONS = keep_mi
    saved = json.load(open(os.path.join(TMP, "M13-2026-10-22-Alex-score.json"), encoding="utf-8"))
    check("score: the recognised work is a flag to read first - not a result until --reviewed",
          "NOT A RESULT YET" in first and "recognised" in first and "RESULT: time down 96.6 %" in second)
    check("score: review median 4.0 min against 120 - PASS; Trace's 3 s beside it; end to end; every owner found; 0 links without a source sentence",
          saved["result"] == "PASS" and saved["review_median_min"] == 4.0 and saved["trace_median_s"] == 3.0 and saved["end_to_end_median_min"] == 4.05
          and saved["quality"]["found"] == saved["quality"]["owners"] > 0 and saved["quality"]["links_without_a_source_sentence"] == 0
          and saved["store_check"]["reviewed_by_the_person_in_timing"] == "8 of 8")
    check("score: the label, the strict end, the scope; the slide sentence never names the person",
          ms.LABEL in second and "judged at 120 min (the strict end)" in second and "external databases are not claimed" in second
          and "Alex" not in second.split("slide:")[1].split("\n")[0])

    # ------------------------------------------------------------------ 3 December's pool never redraws an M13 work (make_discovery_pool v0.2)
    recs = mi.fake_records()
    corpus = os.path.join(TMP, "corpus.json"); json.dump([{"ref": "FAKE0001"}, {"ref": "FAKE0002"}], open(corpus, "w", encoding="utf-8"))
    extra1 = os.path.join(TMP, "x1.json"); json.dump(["FAKE0003"], open(extra1, "w", encoding="utf-8"))
    extra2 = os.path.join(TMP, "x2.json"); json.dump({"objects": [{"joconde_ref": "FAKE0004"}]}, open(extra2, "w", encoding="utf-8"))
    m13dir = os.path.join(TMP, "m13sets"); os.makedirs(m13dir)
    sw = json.loads(json.dumps(st)); mi.swap_object(sw, "1")
    json.dump(sw, open(os.path.join(m13dir, "M13-intake-2026-10-22.json"), "w", encoding="utf-8"), ensure_ascii=False)
    m13_refs = {o["sealed"]["ref"] for o in sw["objects"]} | {x["out"] for x in sw["swapped"]}
    check("pool v0.2: references read from a record list, a bare list, December's answers and an M13 set (13 works after one swap + the one swapped out)",
          mdp.refs_in_file(corpus) == {"FAKE0001", "FAKE0002"} and mdp.refs_in_file(extra1) == {"FAKE0003"} and mdp.refs_in_file(extra2) == {"FAKE0004"}
          and mdp.refs_in_file(os.path.join(m13dir, "M13-intake-2026-10-22.json")) == m13_refs and len(m13_refs) == 14)
    keep_c, keep_s = mdp.CORPUS, mdp.M13_SESSIONS
    mdp.CORPUS, mdp.M13_SESSIONS = corpus, m13dir
    src = os.path.join(TMP, "records.json"); json.dump(recs, open(src, "w", encoding="utf-8"), ensure_ascii=False)
    outdir = os.path.join(TMP, "pool")
    keep_argv = sys.argv
    try:
        sys.argv = ["make_discovery_pool.py", "--source-json", src, "--exclude", extra1, "--exclude", extra2, "--out", outdir, "--n", "6", "--spares", "2"]
        with contextlib.redirect_stdout(io.StringIO()) as buf:
            mdp.main()
        said = buf.getvalue()
        answers_file = json.load(open(os.path.join(outdir, "discovery_answers.json"), encoding="utf-8"))
        drawn = {o["joconde_ref"] for o in answers_file["objects"]}
        sys.argv = ["make_discovery_pool.py", "--source-json", src, "--out", outdir, "--n", "6", "--spares", "2"]
        with contextlib.redirect_stdout(io.StringIO()):
            mdp.main()
        drawn_default = {o["joconde_ref"] for o in json.load(open(os.path.join(outdir, "discovery_answers.json"), encoding="utf-8"))["objects"]}
    finally:
        sys.argv = keep_argv
        mdp.CORPUS, mdp.M13_SESSIONS = keep_c, keep_s
    check("pool v0.2: --exclude twice, the corpus always, and every M13 sealed set - none of them drawn; the counts said",
          drawn and not (drawn & ({"FAKE0001", "FAKE0002", "FAKE0003", "FAKE0004"} | m13_refs))
          and "M13 sealed sets left out: 1 set(s), 14 work(s)" in said and "references excluded (x1.json): 1" in said and "references excluded (corpus.json): 2" in said)
    check("pool v0.2: without --exclude the corpus and the M13 sets are still left out", drawn_default and not (drawn_default & ({"FAKE0001", "FAKE0002"} | m13_refs)))
    check("pool v0.2: the M13 draw still uses the pool's own rules (eligible, group_of) unchanged",
          mdp.eligible(recs[0], set())[0] in (True, False) and mdp.group_of("peinture") == "peinture" and mdp.eligible({"ref": "X"}, {"X"}) == (False, "in corpus or no ref"))
finally:
    shutil.rmtree(TMP, ignore_errors=True)

check(f"network attempts: {len(ATTEMPTS)}", not ATTEMPTS, ATTEMPTS)
print(f"\n{sum(results)} ok, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
