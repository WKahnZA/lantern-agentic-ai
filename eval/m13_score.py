r"""m13_score.py - the score of M13: provenance research, timed as a person's review of Trace's chain (16 Oct 2026, v1.0; design note
docs/design-notes/m13-lean-session-2026-10-16.md, option B, assisted only - Alex, 15 Oct 23:39; the 16 Oct 01:00 correction).

It reads the timings file the stopwatch wrote (timed_sessions.py run, on the plan m13_intake.py sitting made), the sealed set (the
answers, eval\sessions\<set>.json) and, on the dev box, each timed object's events in the store. It prints:
  time      the headline: the person's review per object, from the open page to Read or Flag recorded (median, minutes). Beside
            it Trace's own seconds (the host's AssistantsCompleted for the chain reviewed - made before the page was opened) and an
            end-to-end figure (review + Trace), so nothing is hidden.
  against   the museum's stated figure, at least 2 h an object for the same job (a graded chain from the records Trace reads):
            judged at 120 min, the strict end; -60 % = a review median of 48 min or less; a 90 % interval (bootstrap). Labelled
            every time: manual time: the museum's own figure (supplied in a proof of concept; here the stated working assumption),
            not measured in this session.
  quality   owners found or missed against the sealed records (Trace's chain, counted only when it cites the work's own record,
            plus the corrections in the person's note); links without a source sentence (a never-fail: 0); links traced to the
            sealed record; the record Trace matched (the work's own, another, none).
  verdict   PASS or NOT MET only for a sound test: one person and one sealed set, every review found in the store in the
            person's name during its timing, at least 4 objects, flags read (--reviewed). Otherwise "not a result yet" with the
            reasons. A miss is printed as NOT MET, never rounded up; the slide sentence never names the person.

Dev box, in <repo>\eval (file names may be bare: eval\sessions):
  python m13_score.py M13-<date>-<person>.csv --check-events
  python m13_score.py M13-<date>-<person>.csv --check-events --reviewed "<what was decided about each flag>"
  python m13_score.py selftest          offline checks - no store, no network
"""
from __future__ import annotations
import argparse, csv, datetime, json, math, os, random, re, statistics, sys

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
SESSIONS = os.path.join(HERE, "sessions")
for _p in (os.path.join(REPO, "data"), os.path.join(REPO, "src", "agents"), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import trace_v0 as trace                                     # noqa: E402  Trace's own split (stdlib only)
import m13_intake as mi                                      # noqa: E402  the owners, the pool name, the set file

VERSION = "m13-score-v1.0-2026-10-16"
STATED_MIN = 120.0  # "at least 2 h an object" - its strict end, the only figure stated
TARGET_DOWN = 0.60              # the brief: provenance research time down at least 60 %
MIN_N = 4                       # the lean note's 4 objects with Trace (the plan's 3-5); the set's 8 are said beside the result
AFTER_STOP = datetime.timedelta(minutes=5)                   # timed_sessions v1.2's window: the review lands before the stop + 5 min
LABEL = ("manual time: the museum's own figure (supplied in a proof of concept; here the stated working assumption), "
         "not measured in this session")
SCOPE = "scope: research in the records Trace reads (the national catalogue); external databases are not claimed"
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ----------------------------------------------------------------------------- small helpers
def parse_ts(v) -> datetime.datetime | None:
    """The stopwatch's 2026-10-22T09:00:00Z and the Workbench's 2026-10-22T09:00:00.123456+00:00 alike, in UTC."""
    t = str(v or "").strip()
    if not t:
        return None
    try:
        d = datetime.datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).astimezone(datetime.timezone.utc)


def seq_of(e) -> int:
    return int(e.get("seq") or 0)


def by_person(e) -> bool:
    return isinstance(e.get("actor"), dict) and e["actor"].get("type") == "person"


def median(xs):
    return statistics.median(xs) if xs else None


def quantile(xs, p):
    if not xs:
        return None
    s = sorted(xs); k = (len(s) - 1) * p; lo = int(k); hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def floor1(x):
    """One decimal, never rounded up (a miss is never rounded into a pass)."""
    return None if x is None else math.floor(x * 10 + 1e-9) / 10


def mentions(name: str, text: str) -> bool:
    return bool(name) and f" {name} " in f" {mi.norm(text)} "


def load_set(set_name: str) -> dict | None:
    if not set_name:
        return None
    path = mi.in_sessions(set_name if set_name.endswith(".json") else set_name + ".json")
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ----------------------------------------------------------------------------- the store check, one object
def review_in_timing(row: dict, evs: list) -> dict:
    """The person's Read or Flag recorded during the object's timing, the chain it read, Trace's seconds for that chain, and what
    happened inside the timing that must be read before a result (a research or assistants request; a chain made while timed)."""
    t0, t1 = parse_ts(row.get("started_utc")), parse_ts(row.get("stopped_utc"))
    if not (t0 and t1):
        return {"found": False}
    t1w = t1 + AFTER_STOP

    def inside(e) -> bool:
        t = parse_ts(e.get("ts"))
        return t is not None and t0 <= t <= t1w
    reviews = [e for e in evs if e.get("type") == "ProvenanceReviewed" and inside(e)]
    mine = [e for e in reviews if by_person(e)]
    out = {"found": bool(mine), "by_other": bool(reviews) and not mine, "flags": []}
    if not mine:
        return out
    rv = max(mine, key=seq_of)
    p = rv.get("payload") or {}
    chains = [e for e in evs if e.get("type") == "ProvenanceAssessed" and seq_of(e) < seq_of(rv)]
    pa = next((e for e in chains if p.get("assessed_seq") is not None and seq_of(e) == int(p["assessed_seq"])), None) or max(chains, key=seq_of, default=None)
    done = min((e for e in evs if e.get("type") == "AssistantsCompleted" and pa and seq_of(e) > seq_of(pa)
                and ((e.get("payload") or {}).get("for") == "trace" or "trace" in ((e.get("payload") or {}).get("ran") or []))),
               key=seq_of, default=None)
    secs = (((done or {}).get("payload") or {}).get("timings_s") or {}).get("trace_s")
    asks = [e for e in evs if e.get("type") == "AssistantsRequested" and inside(e)]
    if any((e.get("payload") or {}).get("for") == "trace" for e in asks):
        out["flags"].append("research_asked_in_timing")              # « Try the research again » pressed: its seconds were timed
    elif asks:
        out["flags"].append("assistants_asked_in_timing")
    if pa and (parse_ts(pa.get("ts")) or t0) >= t0:
        out["flags"].append("chain_made_in_timing")
    if len(mine) > 1:
        out["flags"].append(f"{len(mine)}_reviews_in_timing")
    out.update({"review": rv, "decision": "flag" if p.get("outcome") == "flagged" else "read", "note": str(p.get("note") or ""),
                "assessed": pa, "trace_s": float(secs) if isinstance(secs, (int, float)) else None})
    return out


# ----------------------------------------------------------------------------- quality, one object
def quality_of(obj: dict, chk: dict) -> dict:
    """Owners found or missed against the sealed record: from Trace's chain only when it cites the work's own record (another
    record's chain counts 0 - the 6 Oct versions incident), and from the person's note whatever the decision."""
    sealed = obj.get("sealed") or {}
    owners = [o["name"] for o in (obj.get("answer") or {}).get("owners") or []]
    pa = (chk.get("assessed") or {}).get("payload") or {}
    match = (pa.get("national_match") or {}).get("ref")
    record = "none" if not match else ("own" if str(match).strip() == str(sealed.get("ref") or "").strip() else "another")
    chain = [l for l in pa.get("chain") or [] if isinstance(l, dict)]
    chain_text = " ; ".join(str(l.get("text") or "") for l in chain) if record == "own" else ""
    note = chk.get("note") or ""
    by_trace = [n for n in owners if mentions(n, chain_text)]
    by_person = [n for n in owners if n not in by_trace and mentions(n, note)]
    missed = [n for n in owners if n not in by_trace and n not in by_person]
    no_source = sum(1 for l in chain if not str(l.get("text") or "").strip() or not isinstance(l.get("source"), dict)
                    or not ((l.get("source") or {}).get("ref") or (l.get("source") or {}).get("field")))
    traced = 0
    for l in chain:
        src = l.get("source") or {}
        field = src.get("field")
        if record == "own" and src.get("kind") == "national_catalogue" and field in ("history", "former_owners", "acquisition"):
            passages = trace.split_links(str(sealed.get(field) or ""))
            if any(str(l.get("text") or "").strip(" .") == q or trace.same_passage(str(l.get("text") or ""), q) for q in passages):
                traced += 1
    dates = set((obj.get("answer") or {}).get("dates") or [])
    seen = set(trace.years_in(chain_text)) | set(trace.years_in(note))
    alarm = []
    if chk.get("decision") == "read" and record == "another":
        alarm.append("another record's chain read as right")
    if chk.get("decision") == "read" and record == "none" and owners:
        alarm.append("no record found, read as right")
    return {"record": record, "owners": len(owners), "by_trace": len(by_trace), "by_person": len(by_person), "missed": len(missed),
            "missed_names": missed, "links": len(chain), "links_no_source": no_source, "links_traced": traced,
            "dates": len(dates), "dates_found": len(dates & seen), "alarm": alarm}


# ----------------------------------------------------------------------------- the score
def score_rows(rows: list[dict], st: dict | None, events_by: dict | None, stated: float = STATED_MIN, seed: int = 34) -> dict:
    done = [r for r in rows if r.get("outcome") == "done" and str(r.get("active_seconds") or "").strip()]
    mins = [float(r["active_seconds"]) / 60 for r in done]
    med = median(mins)
    res = {"measure": "M13", "version": VERSION, "n": len(done), "n_set": (st or {}).get("n"),
           "abandoned_skipped_or_left_out": sum(1 for r in rows if r.get("outcome") != "done"),
           "review_median_min": round(med, 2) if med is not None else None,
           "review_iqr_min": [round(quantile(mins, .25), 1), round(quantile(mins, .75), 1)] if mins else None,
           "stated_min": stated, "pass_line_min": round(stated * (1 - TARGET_DOWN), 1), "label": LABEL, "scope": SCOPE}
    if med is not None:
        down = 1 - med / stated
        res.update({"time_down_pct": floor1(100 * down), "pass": med <= stated * (1 - TARGET_DOWN)})
        if len(mins) >= 3:
            rng = random.Random(seed)
            boots = [median([rng.choice(mins) for _ in mins]) for _ in range(2000)]
            res["time_down_90ci"] = [floor1(100 * (1 - quantile(boots, .95) / stated)), floor1(100 * (1 - quantile(boots, .05) / stated))]
    if events_by is None:
        return res
    objs = {o["ref"]: o for o in (st or {}).get("objects") or []}
    per, trace_s, e2e = {}, [], []
    for r in done:
        chk = review_in_timing(r, events_by.get(r["ref"], []))
        o = {"minutes": round(float(r["active_seconds"]) / 60, 2), "found": chk["found"], "flags": chk.get("flags", [])}
        if chk.get("by_other"):
            o["flags"] = o["flags"] + ["reviewed_by_a_script_not_a_person"]
        if chk["found"]:
            o.update({"decision": chk["decision"], "trace_s": chk["trace_s"]})
            if chk["trace_s"] is not None:
                trace_s.append(chk["trace_s"]); e2e.append(float(r["active_seconds"]) / 60 + chk["trace_s"] / 60)
            if r["ref"] in objs:
                o["quality"] = quality_of(objs[r["ref"]], chk)
        per[r["ref"]] = o
    q = [o["quality"] for o in per.values() if o.get("quality")]
    res["store_check"] = {"reviewed_by_the_person_in_timing": f"{sum(1 for o in per.values() if o['found'])} of {len(done)}",
                          "decisions": {"read": sum(1 for o in per.values() if o.get("decision") == "read"),
                                        "flag": sum(1 for o in per.values() if o.get("decision") == "flag")},
                          "objects": per}
    res["trace_median_s"] = round(median(trace_s), 1) if trace_s else None
    res["trace_recorded"] = f"{len(trace_s)} of {len(done)}"
    res["end_to_end_median_min"] = round(median(e2e), 2) if e2e else None
    if q:
        res["quality"] = {"owners": sum(x["owners"] for x in q), "found": sum(x["by_trace"] + x["by_person"] for x in q),
                          "found_in_trace_chain": sum(x["by_trace"] for x in q), "added_by_the_person": sum(x["by_person"] for x in q),
                          "missed": sum(x["missed"] for x in q), "links": sum(x["links"] for x in q),
                          "links_without_a_source_sentence": sum(x["links_no_source"] for x in q),
                          "links_traced_to_the_sealed_record": sum(x["links_traced"] for x in q),
                          "dates": sum(x["dates"] for x in q), "dates_found": sum(x["dates_found"] for x in q),
                          "record": {k: sum(1 for x in q if x["record"] == k) for k in ("own", "another", "none")},
                          "alarms": sum(len(x["alarm"]) for x in q), "objects_scored": f"{len(q)} of {len(done)}"}
    return res


def verdict(res: dict, rows: list[dict], st: dict | None, reviewed: str = "") -> list[str]:
    """Why the output is not yet a result; empty when it is one. A broken test's output is never a finding about Trace."""
    reasons = []
    done = [r for r in rows if r.get("outcome") == "done"]
    if {r.get("measure") for r in rows} != {"M13"}:
        reasons.append("not an M13 timings file")
    pools = {r.get("pool") or "" for r in done}
    if pools != {mi.POOL}:
        reasons.append(f"not the sealed M13 set (pool: {', '.join(sorted(p or 'none' for p in pools))}) - the objects must come from m13_intake.py sitting")
    if any(r.get("mode") != "assisted" for r in done):
        reasons.append("a by-hand row in an assisted-only sitting (15 Oct 23:39: only the review of Trace's chain is timed)")
    if len({r.get("person") for r in done}) > 1 or len({r.get("set") for r in done}) > 1:
        reasons.append("more than one person or set in one file - each person's set is scored on its own, beside the other, never pooled")
    if not st:
        reasons.append("the sealed set was not found in eval\\sessions - owners found or missed cannot be scored")
    if res["n"] < MIN_N:
        reasons.append(f"fewer than {MIN_N} objects reviewed ({res['n']})")
    sc = res.get("store_check")
    if not sc:
        reasons.append("the store was not checked - add --check-events (dev box)")
    else:
        nf = [ref for ref, o in sc["objects"].items() if not o["found"]]
        if nf:
            reasons.append("no Read or Flag in the person's name within its timing: " + ", ".join(nf))
        alien = [ref for ref, o in sc["objects"].items() if o["found"] and not o.get("quality")]
        if st and alien:
            reasons.append("not in the sealed set (owners found or missed cannot be scored): " + ", ".join(alien))
    flags = [f"{r['ref']} {r['flag']}" for r in done if r.get("flag")]
    flags += [f"{ref} {' '.join(o['flags'])}" for ref, o in ((sc or {}).get("objects") or {}).items() if o.get("flags")]
    if flags and not reviewed:
        reasons.append("flags to read, then record what was decided (--reviewed): " + "; ".join(flags))
    return reasons


def sentence(res: dict) -> str:
    """The slide sentence: the person's review time against the stated figure, Trace's seconds and the end-to-end figure beside it,
    quality beside time, the label and the scope. Never the person's name."""
    med, n = res["review_median_min"], res["n"]
    m = f"{med:.1f}" if med < 10 else f"{med:.0f}"
    ci = res.get("time_down_90ci")
    ind = " - indicative: the interval includes the target" if ci and ci[0] < 100 * TARGET_DOWN <= ci[1] else ""
    tr = f"{res['trace_median_s']:.0f} s" if res.get("trace_median_s") is not None else "not recorded"
    e2e = f"{res['end_to_end_median_min']:.1f} min" if res.get("end_to_end_median_min") is not None else "not computed"
    q = res.get("quality") or {}
    h = res["stated_min"] / 60
    return (f"Provenance research for one object - a graded ownership chain from the records Trace reads: {m} min reviewing Trace's chain, "
            f"against the museum's stated {h:g} h - time down {res['time_down_pct']:.1f} % ({res['result']}; measured on {n} objects in one sitting, "
            f"one person{', 90 % interval ' + format(ci[0], '.0f') + '-' + format(ci[1], '.0f') + ' %' if ci else ''}; target at least 60 %{ind}). "
            f"Trace's own research: {tr} an object; end to end {e2e}. Owners found: {q.get('found', 0)} of {q.get('owners', 0)} against the sealed records; "
            f"links without a source sentence: {q.get('links_without_a_source_sentence', 0)}. {LABEL[0].upper() + LABEL[1:]}. {SCOPE[0].upper() + SCOPE[1:]}.")


def read_events(refs: list[str]) -> dict:
    """Dev box: each timed object's events from the store (read-only)."""
    from load_events import get_container
    c = get_container(create=False); out = {}
    for ref in refs:
        out[ref] = list(c.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}], enable_cross_partition_query=True))
    return out


def score(a) -> int:
    path = mi.in_sessions(a.csv)
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    excluded = [x.strip() for x in (a.exclude or "").split(",") if x.strip()]
    if excluded and not (a.why or "").strip():
        print("--exclude needs --why: the reason is written beside the result"); return 1
    for r in rows:
        if r.get("ref") in excluded:
            r["outcome"] = "excluded"
    set_name = a.set or next((r.get("set") for r in rows if r.get("set")), "")
    st = load_set(set_name)
    events_by = None
    if a.events_file:
        evs = json.load(open(a.events_file, encoding="utf-8")); events_by = {}
        for e in evs:
            events_by.setdefault(e.get("objectId"), []).append(e)
    elif a.check_events:
        events_by = read_events(sorted({r["ref"] for r in rows if r.get("outcome") == "done"}))
    res = score_rows(rows, st, events_by, a.stated_min)
    reasons = verdict(res, rows, st, a.reviewed or "")
    res.update({"set": set_name, "reasons": reasons, "reviewed": a.reviewed or None, "excluded": {"refs": excluded, "why": a.why} if excluded else None})
    res["result"] = ("PASS" if res.get("pass") else "NOT MET") if res.get("time_down_pct") is not None and not reasons else "not a result yet"
    shown = os.path.basename(path)
    print(f"== M13 - provenance research, the review of Trace's chain (assisted only) - {shown} - {VERSION} ==")
    if res["review_median_min"] is not None:
        print(f"  review: {res['n']} objects{' of the set' + chr(39) + 's ' + str(res['n_set']) if res.get('n_set') and res['n_set'] != res['n'] else ''}, "
              f"median {res['review_median_min']} min (IQR {res['review_iqr_min']})")
    if res.get("store_check"):
        sc = res["store_check"]
        print(f"  beside it: Trace's own research, median {res['trace_median_s']} s (recorded for {res['trace_recorded']}); end to end, median {res['end_to_end_median_min']} min")
        print(f"  in the store: Read or Flag by the person within its timing {sc['reviewed_by_the_person_in_timing']} (read {sc['decisions']['read']}, flag {sc['decisions']['flag']})")
    if res.get("quality"):
        q = res["quality"]
        print(f"  quality: owners found {q['found']} of {q['owners']} (in Trace's chain {q['found_in_trace_chain']}, added by the person {q['added_by_the_person']}; "
              f"missed {q['missed']}) · dates found {q['dates_found']} of {q['dates']}")
        print(f"           links without a source sentence {q['links_without_a_source_sentence']} (never-fail: 0) · links traced to the sealed record "
              f"{q['links_traced_to_the_sealed_record']} of {q['links']} · Trace's record: the work's own {q['record']['own']}, another {q['record']['another']}, none {q['record']['none']}"
              + (f" · ALARMS {q['alarms']} (see the score file)" if q["alarms"] else ""))
    if res["abandoned_skipped_or_left_out"]:
        print(f"  abandoned, skipped or left out: {res['abandoned_skipped_or_left_out']} (reported beside the result)")
    if excluded:
        print(f"  left out: {', '.join(excluded)} - why: {a.why}")
    if a.reviewed:
        print(f"  flags read and recorded: {a.reviewed}")
    print(f"  against: at least {res['stated_min'] / 60:g} h an object, judged at {res['stated_min']:.0f} min (the strict end); "
          f"-60 % = a review median of {res['pass_line_min']:g} min or less")
    print(f"  {LABEL}")
    if res["result"] != "not a result yet":
        print(f"  RESULT: time down {res['time_down_pct']} % (90 % interval {res.get('time_down_90ci')}) - target at least 60 % - {res['result']}")
        print(f"  slide: {sentence(res)}")
    else:
        print("  NOT A RESULT YET - read these first:")
        for x in reasons or ["no timed object"]:
            print(f"    - {x}")
        if res.get("time_down_pct") is not None:
            print(f"  (for reading only, not a result: time down {res['time_down_pct']} % on these rows)")
    out = a.out or re.sub(r"\.csv$", "", path) + "-score.json"
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    print(f"written {os.path.basename(out)} - keep this (measurement plan M13; slide 14 only for a result)")
    return 0


# ----------------------------------------------------------------------------- self-test (offline)
FIELDS = ["measure", "session_date", "person", "order", "ref", "mode", "title", "started_utc", "stopped_utc", "active_seconds", "paused_seconds",
          "outcome", "note", "flag", "pool", "set", "inputs"]                # timed_sessions.py v1.2's timings file, as it writes it


def fake_sitting(minutes=(3.5, 4.0, 2.5, 5.0, 4.5, 3.0, 6.0, 4.0), person="Alex"):
    """A sealed set drawn by m13_intake's own draw, Trace's chains made by Trace's own build_chain from each sealed record, and a
    sitting: one row per object as the stopwatch writes it, one Read in the person's name inside each timing."""
    st = mi.draw(mi.fake_records(), 8, 2, 4, 13, exclude={"BAD-CORPUS", "BAD-POOL", "BAD-EARLIER"}, name="M13-intake-2026-10-22", year=2026)
    t = datetime.datetime(2026, 10, 22, 9, 0, tzinfo=datetime.timezone.utc)
    iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, events = [], {}
    timed = sorted((o for o in st["objects"] if o["role"] == "timed"), key=lambda o: o["slot"])
    for i, (o, m) in enumerate(zip(timed, minutes)):
        ref, sealed = o["ref"], o["sealed"]
        nat = {"record": sealed, "ref": sealed["ref"], "holder": sealed.get("museum_name"), "citation": {"ref": sealed["ref"], "url": sealed["pop_url"]}}
        chain, gaps, _w = trace.build_chain({"ref": ref, "inventory": o["inventory"], "date": o["given"].get("date")}, nat)
        pa = {"chain": chain, "gaps": gaps, "grade": trace.grade_of(chain, gaps, "ok"), "external_status": "ok", "unverified_externally": False,
              "national_match": {"ref": sealed["ref"], "holder": sealed.get("museum_name"), "citation": nat["citation"]}}
        start = t + datetime.timedelta(minutes=10 * i + 1); stop = start + datetime.timedelta(minutes=m)
        system = {"type": "system", "id": "m13-intake"}
        events[ref] = [
            {"objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": iso(t - datetime.timedelta(days=1)), "actor": system, "payload": {"isSynthetic": True}},
            {"objectId": ref, "seq": 4, "type": "AssistantsRequested", "ts": iso(t - datetime.timedelta(hours=2)), "actor": system, "payload": {"for": "trace"}},
            {"objectId": ref, "seq": 5, "type": "ProvenanceAssessed", "ts": iso(t - datetime.timedelta(hours=2)), "actor": {"type": "agent", "id": "trace"}, "payload": pa},
            {"objectId": ref, "seq": 6, "type": "AssistantsCompleted", "ts": iso(t - datetime.timedelta(hours=2)), "actor": {"type": "agent", "id": "agent-host"},
             "payload": {"ran": ["trace"], "for": "trace", "timings_s": {"trace_s": 2.0 + i}}},
            {"objectId": ref, "seq": 7, "type": "ProvenanceReviewed", "actor": {"type": "person", "id": "w@demo", "display": "Alex"},
             "ts": (stop - datetime.timedelta(seconds=5)).isoformat(), "payload": {"outcome": "no_objection", "note": "", "assessed_seq": 5}}]
        rows.append({"measure": "M13", "session_date": "2026-10-22", "person": person, "order": str(i + 1), "ref": ref, "mode": "assisted", "title": o["inventory"],
                     "started_utc": iso(start), "stopped_utc": iso(stop), "active_seconds": str(round(m * 60, 1)), "paused_seconds": "0.0", "outcome": "done",
                     "note": "", "flag": "", "pool": mi.POOL, "set": st["set"], "inputs": ""})
    return st, rows, events


def selftest() -> int:
    import copy
    ok = fail = 0

    def check(name, cond):
        nonlocal ok, fail
        ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)

    def full(rows, st, evs, reviewed=""):
        res = score_rows(rows, st, evs)
        reasons = verdict(res, rows, st, reviewed)
        res["result"] = ("PASS" if res.get("pass") else "NOT MET") if res.get("time_down_pct") is not None and not reasons else "not a result yet"
        return res, reasons

    st, rows, evs = fake_sitting()
    res, reasons = full(rows, st, evs)
    check("time: the review median of 8 objects (4.0 min) against the stated 120 min - time down 96.6 %, PASS, with a 90 % interval",
          res["n"] == 8 and res["review_median_min"] == 4.0 and res["time_down_pct"] == 96.6 and res["result"] == "PASS" and not reasons
          and res["time_down_90ci"][0] <= 96.6 <= res["time_down_90ci"][1] and res["pass_line_min"] == 48.0)
    check("beside it: Trace's own seconds for the chain reviewed (median 5.5 s), and end to end (review + Trace), nothing in the review time",
          res["trace_median_s"] == 5.5 and res["trace_recorded"] == "8 of 8" and abs(res["end_to_end_median_min"] - (4.0 + 5.5 / 60)) < 0.02)
    q = res["quality"]
    check("quality: Trace's chain from the work's own record - every owner found, no link without a source sentence, every link traced to the sealed record",
          q["owners"] == q["found"] == q["found_in_trace_chain"] and q["owners"] >= 16 and q["missed"] == 0 and q["links_without_a_source_sentence"] == 0
          and q["links_traced_to_the_sealed_record"] == q["links"] > 0 and q["record"] == {"own": 8, "another": 0, "none": 0} and q["alarms"] == 0)
    s = sentence(res)
    check("the slide sentence: review time against the museum's stated 2 h, n, the interval, Trace's seconds, end to end, owners found, the label, the scope - never the person",
          "4.0 min reviewing Trace's chain" in s and "stated 2 h" in s and "time down 96.6 %" in s and "measured on 8 objects in one sitting, one person" in s
          and "Trace's own research: 6 s an object" in s and "Owners found:" in s and "links without a source sentence: 0" in s
          and "the museum's own figure" in s and "not measured in this session" in s and "external databases are not claimed" in s and "Alex" not in s)
    # the pass line, never rounded up
    st2, rows2, evs2 = fake_sitting(minutes=(48.0, 48.0, 48.1, 48.1, 48.1, 48.0, 48.1, 48.1))
    r2, _ = full(rows2, st2, evs2)
    st3, rows3, evs3 = fake_sitting(minutes=(47.0, 48.0, 48.0, 48.0, 48.0, 49.0, 49.0, 49.0))
    r3, _ = full(rows3, st3, evs3)
    check("pass line: a median of 48.1 min is NOT MET (59.9 %, never rounded up to 60); exactly 48 min passes",
          r2["review_median_min"] == 48.1 and r2["result"] == "NOT MET" and r2["time_down_pct"] == 59.9 and r3["review_median_min"] == 48.0 and r3["result"] == "PASS")
    st4, rows4, evs4 = fake_sitting(minutes=(20, 70, 30, 60, 35, 65, 40, 55))
    r4, _ = full(rows4, st4, evs4)
    check("an interval that includes 60 % is said: indicative", r4["time_down_90ci"][0] < 60 <= r4["time_down_90ci"][1] and "indicative" in sentence(r4))
    # the store check
    e = copy.deepcopy(evs); refs = [r["ref"] for r in rows]
    e[refs[0]] = [x for x in e[refs[0]] if x["type"] != "ProvenanceReviewed"]
    for x in e[refs[1]]:
        if x["type"] == "ProvenanceReviewed":
            x["actor"] = {"type": "system", "id": "a-script"}
    for x in e[refs[2]]:
        if x["type"] == "ProvenanceReviewed":
            x["ts"] = "2026-10-22T08:00:00+00:00"                         # before its timing
    rr, why = full(rows, st, e)
    check("store check: a review missing, one by a script, one before the timing - not a result, each named",
          rr["result"] == "not a result yet" and any(refs[0] in w and refs[1] in w and refs[2] in w for w in why)
          and rr["store_check"]["reviewed_by_the_person_in_timing"] == "5 of 8" and "reviewed_by_a_script_not_a_person" in rr["store_check"]["objects"][refs[1]]["flags"])
    rr, why = full(rows, st, None)
    check("store check: not run - not a result (add --check-events)", rr["result"] == "not a result yet" and any("--check-events" in w for w in why))
    # flags inside a timing
    e = copy.deepcopy(evs); r5 = copy.deepcopy(rows)
    t_in = (parse_ts(rows[3]["started_utc"]) + datetime.timedelta(minutes=1)).isoformat()
    e[refs[3]] += [{"objectId": refs[3], "seq": 8, "type": "AssistantsRequested", "ts": t_in, "actor": {"type": "person", "id": "w@demo"}, "payload": {"for": "trace"}}]
    for x in e[refs[4]]:
        if x["type"] == "ProvenanceAssessed":
            x["ts"] = (parse_ts(rows[4]["started_utc"]) + datetime.timedelta(seconds=30)).isoformat()
    r5[5]["flag"] = "under_1_min"; r5[6]["flag"] = "recognised"
    rr, why = full(r5, st, e)
    fl = next((w for w in why if w.startswith("flags to read")), "")
    check("flags: « Try the research again » pressed inside a timing, a chain made inside a timing, under a minute, a recognised work - read before any result",
          rr["result"] == "not a result yet" and "research_asked_in_timing" in fl and "chain_made_in_timing" in fl and "under_1_min" in fl and "recognised" in fl)
    rr, why = full(r5, st, e, reviewed="read 22 Oct: kept, the times stand")
    check("flags read and recorded (--reviewed): the result stands, the flags kept in the file", rr["result"] == "PASS" and not why
          and rr["store_check"]["objects"][refs[3]]["flags"] == ["research_asked_in_timing"])
    # quality against the sealed records
    e = copy.deepcopy(evs); sealed_of = {o["ref"]: o for o in st["objects"]}
    o0 = sealed_of[refs[0]]; first, second = o0["answer"]["owners"][0], o0["answer"]["owners"][1]
    for x in e[refs[0]]:
        if x["type"] == "ProvenanceAssessed":
            x["payload"]["chain"] = [l for l in x["payload"]["chain"] if not mentions(second["name"], l["text"])]
        if x["type"] == "ProvenanceReviewed":
            x["payload"].update(outcome="flagged", note=f"{second['text']} - catalogue national, Ancienne appartenance")
    for x in e[refs[1]]:
        if x["type"] == "ProvenanceAssessed":
            x["payload"]["national_match"]["ref"] = "ANOTHER-RECORD"
    for x in e[refs[2]]:
        if x["type"] == "ProvenanceAssessed":
            x["payload"]["chain"][0]["source"] = None; x["payload"]["chain"].append({"text": "", "source": {"kind": "national_catalogue", "field": "history"}})
    rq, _ = full(rows, st, e)
    q1, q2, q3 = (rq["store_check"]["objects"][refs[k]]["quality"] for k in range(3))
    check("quality: an owner Trace's chain left out and the person wrote in the Flag's note is found - added by the person",
          q1["by_person"] == 1 and q1["missed"] == 0 and q1["by_trace"] == q1["owners"] - 1 and rq["store_check"]["objects"][refs[0]]["decision"] == "flag")
    check("quality: another record's chain counts 0 (the versions incident) and, read as right, is an alarm",
          q2["record"] == "another" and q2["by_trace"] == 0 and q2["missed"] == q2["owners"] and q2["alarm"] == ["another record's chain read as right"]
          and rq["quality"]["record"]["another"] == 1)
    check("quality: a link without its source or without its sentence is counted (the never-fail) and printed in the sentence",
          q3["links_no_source"] == 2 and rq["quality"]["links_without_a_source_sentence"] == 2 and "links without a source sentence: 2" in sentence(rq))
    # the soundness gate
    r6 = copy.deepcopy(rows); r6[0]["pool"] = "fresh"
    r7 = copy.deepcopy(rows); r7[1]["person"] = "Claire"
    r8 = copy.deepcopy(rows); r8[2]["mode"] = "manual"
    g6, g7, g8 = full(r6, st, evs)[1], full(r7, st, evs)[1], full(r8, st, evs)[1]
    check("gate: not the sealed set's pool, two people pooled, a by-hand row - each says why, none is a result",
          any("not the sealed M13 set" in w for w in g6) and any("never pooled" in w for w in g7) and any("by-hand row" in w for w in g8))
    r9 = copy.deepcopy(rows)
    for r in r9[3:]:
        r["outcome"] = "abandoned"
    res9, g9 = full(r9, st, evs)
    check("gate: fewer than 4 objects reviewed is not a result; abandoned objects are counted beside it",
          any("fewer than 4" in w for w in g9) and res9["abandoned_skipped_or_left_out"] == 5)
    res10, g10 = full(rows, None, evs)
    check("gate: no sealed set - owners found or missed cannot be scored, not a result", any("sealed set was not found" in w for w in g10) and "quality" not in res10)
    # the files: a timings file as the stopwatch writes it, scored end to end through the command
    import tempfile, contextlib, io
    folder = tempfile.mkdtemp(prefix="m13score_", dir=HERE)
    try:
        csv_path = os.path.join(folder, "M13-2026-10-22-Alex.csv")
        with open(csv_path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS); w.writeheader(); w.writerows(rows)
        json.dump(st, open(os.path.join(folder, st["set"] + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        json.dump([x for v in evs.values() for x in v], open(os.path.join(folder, "events.json"), "w", encoding="utf-8"), ensure_ascii=False)
        global SESSIONS
        keep, keep_mi = SESSIONS, mi.SESSIONS
        SESSIONS = mi.SESSIONS = folder
        try:
            ns = argparse.Namespace(csv=csv_path, check_events=False, events_file=os.path.join(folder, "events.json"), set="", exclude="", why="",
                                    reviewed="", out="", stated_min=STATED_MIN)
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                code = score(ns)
            out = buf.getvalue()
            saved = json.load(open(os.path.join(folder, "M13-2026-10-22-Alex-score.json"), encoding="utf-8"))
            check("command: the stopwatch's timings file, the sealed set by its bare name, the events file - RESULT and the slide line printed, the score file written",
                  code == 0 and "RESULT: time down 96.6 %" in out and "slide: Provenance research for one object" in out and saved["result"] == "PASS"
                  and saved["set"] == "M13-intake-2026-10-22" and saved["quality"]["owners"] == res["quality"]["owners"])
            check("command: the label and the strict end printed every time; no title, owner or museum on the screen",
                  LABEL in out and "judged at 120 min (the strict end)" in out and not any(x in out for x in ("essai", "Dupont", "Martin", "Lion", "PEINTRE")))
            ns.exclude = rows[0]["ref"]
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                code_x = score(ns)
            check("command: --exclude needs --why", code_x == 1 and "--why" in buf.getvalue())
        finally:
            SESSIONS, mi.SESSIONS = keep, keep_mi
    finally:
        for name in os.listdir(folder):
            os.remove(os.path.join(folder, name))
        os.rmdir(folder)
    print(f"\n{ok} ok, {fail} failed")
    return 1 if fail else 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", help="the timings file timed_sessions.py run wrote (a bare name is looked up in eval\\sessions)")
    ap.add_argument("--check-events", action="store_true", help="read each timed object's events in the store (dev box, read-only)")
    ap.add_argument("--events-file", default="", help="the events as a JSON list, instead of the store")
    ap.add_argument("--set", default="", help="the sealed set (default: the timings file's set column)")
    ap.add_argument("--exclude", default="", help="references left out, comma-separated - needs --why")
    ap.add_argument("--why", default="")
    ap.add_argument("--reviewed", default="", help="what was decided about the flags, after reading them")
    ap.add_argument("--stated-min", type=float, default=STATED_MIN, help="the museum's figure in minutes (default 120: at least 2 h, the strict end)")
    ap.add_argument("--out", default="")
    return score(ap.parse_args())


if __name__ == "__main__":
    sys.exit(main())
