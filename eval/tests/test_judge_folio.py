"""Offline checks for F-15 (unit 27, 16 Oct 2026): eval/judge_folio.py - a judge model scores Folio's proposals, field by field.
Run: python eval/tests/test_judge_folio.py
No Azure, no network, no store, no settings: sockets are blocked and every attempt is counted (the last lines say how many).
The judge model is a stand-in that answers as a judge would (JSON); the score files are written to a temporary folder, removed.
"""
from __future__ import annotations
import socket

ATTEMPTS: list[str] = []


def _blocked(*a, **k):
    ATTEMPTS.append(repr(a[:2])[:80])
    raise OSError("network blocked in test_judge_folio.py")


socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked

import contextlib, io, json, os, shutil, sys, tempfile   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
for _p in (EVAL, os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import judge_folio as jf                      # noqa: E402

OK = FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global OK, FAIL
    if cond:
        OK += 1
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f" - {detail}" if detail else ""))


def quiet(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = fn(*a, **k)
    return r, buf.getvalue()


tmp = tempfile.mkdtemp(prefix="judge_folio_test_")
try:
    run11, run12 = jf.sample_run("golden-set-run-v1.1-2026-10-16"), jf.sample_run()
    p_run, p_res = os.path.join(tmp, "golden_set_score-v0.8.0.json"), os.path.join(tmp, "golden_set_score-v0.8.0-rescored.json")
    jf.write_json(p_run, run11); jf.write_json(p_res, run12)
    before = (open(p_run, "rb").read(), open(p_res, "rb").read())

    # 1. reading the score files
    runs = jf.load_runs([p_run, p_res])
    items = jf.proposals(runs)
    check("two files with the same answers give each proposal once", len(items) == 2)
    check("the rule verdicts come from the newest runner (v1.2)", all(it["rules"]["title_display"]["_runner"].endswith("v1.2-2026-10-16") for it in items))
    check("what Folio had is carried: the notice, its sources, the photograph flag",
          items[0]["notice"]["technique"] == "huile sur toile" and "technique" in items[0]["sources_available"] and items[0]["image_sent"] is False)
    check("the photograph's fields follow the answering Folio's rules (v0.8.0: + inscription)", "inscription" in items[0]["photo_fields"])
    jf.write_json(os.path.join(tmp, "x.json"), {"a": 1})
    try:
        jf.load_runs([os.path.join(tmp, "x.json")]); check("not a score file -> ValueError", False)
    except ValueError:
        check("not a score file -> ValueError", True)
    only = jf.proposals(runs, ["gpt-5.4-mini"])
    check("--models keeps only the models asked for", only == [])
    err_run = jf.sample_run(); err_run["results"]["gpt-5.4"]["R2"] = {"error": "timeout"}
    jf.write_json(os.path.join(tmp, "err.json"), err_run)
    check("an answer that failed is not judged", len(jf.proposals(jf.load_runs([os.path.join(tmp, "err.json")]))) == 1)

    # 2. what the judge is shown
    specs = jf.field_specs(items[0])
    check("every proposed field is shown, gaps with their reason", [s["field"] for s in specs] == ["title_display", "technique", "school", "inscription"]
          and specs[3]["gap"] and "No inscription" in specs[3]["gap_reason"])
    msgs = jf.messages(items[0])
    body = json.loads(msgs[1]["content"])
    check("the judge sees the evidence and the fields, nothing else", set(body) == {"EVIDENCE", "FIELDS"} and body["EVIDENCE"]["photograph_sent"] is False)
    check("the instructions say the photograph is not seen and name every failure mode",
          "cannot see the photograph" in msgs[0]["content"] and all(code in msgs[0]["content"] for code in jf.FAILURE_MODES))

    # 3. parsing the judge's answer
    good = json.dumps({"fields": [{"field": "title_display", "faithful": "yes", "cited": "yes", "gap_reason": "n/a", "failure_mode": None, "why": "copied"},
                                  {"field": "school", "faithful": "no", "cited": "no", "gap_reason": "n/a", "failure_mode": "unsupported_value", "why": "no source says France"}]})
    v = jf.parse_verdicts(good, ["title_display", "school", "technique"])
    check("a verdict per field; a field the judge skipped is 'no_verdict'", v["school"]["failure_mode"] == "unsupported_value" and v["technique"]["faithful"] == "no_verdict")
    v = jf.parse_verdicts("Here you are: " + good + " - done", ["school"])
    check("JSON wrapped in prose is still read", v["school"]["cited"] == "no")
    v = jf.parse_verdicts("not json", ["school"])
    check("an unreadable answer is 'no_verdict', never guessed", v["school"]["faithful"] == "no_verdict")

    # 4. the clear cases and the calibration
    cc = jf.clear_cases(items[0]) + jf.clear_cases(items[1])
    check("clear cases: exact copy -> faithful and cited", ("title_display", "faithful", "yes") in cc and ("technique", "cited", "yes") in cc)
    check("clear case: the rules' invented -> cited no", ("school", "cited", "no") in cc)
    check("clear cases: a gap with nothing to know is sound; a gap the notice could fill is unsound",
          ("inscription", "gap_reason", "sound") in cc and ("dimensions", "gap_reason", "unsound") in cc)

    def judge_like(item):                  # a stand-in judge: right on everything but the technique of R1
        out = jf.stub_judge(item)
        if item["ref"] == "R1":
            out["technique"] = dict(out["technique"], faithful="no", cited="no", failure_mode="embellished")
        return out, {"in": 1200, "out": 300}

    res, spend = jf.run_judge(items, judge_like, 5.0, {"in": 2.75, "out": 16.50})
    cal = jf.calibrate(res)
    check("the agreement rate counts every clear case", cal["clear_cases"] == len(cc))
    check("a disagreement lowers the rate and is listed", cal["rate_pct"] < 100 and any(d["field"] == "technique" for d in cal["by_check"]["faithful"]["disagree"]))
    check("the spend is counted from the judge's own token counts", abs(spend["spent_usd"] - 2 * jf.gsr.cost(1200, 300, {"in": 2.75, "out": 16.50})) < 1e-6)
    summ = jf.summarise(res)
    check("the summary counts failure modes per model", summ["gpt-5.4"]["failure_modes"]["embellished"]["count"] == 1)
    rows = jf.md_rows(summ, "live", "16 Oct")
    check("§3 rows have the table's six columns", rows and all(r.count("|") == 7 for r in rows))

    # 5. the cost guard
    _, spend = jf.run_judge(items, judge_like, 0.000001, {"in": 2.75, "out": 16.50})
    check("the run stops when the spend reaches the cap", spend["stopped"] and "cap" in spend["stopped"])
    calls = []
    def broken(item):
        calls.append(item["ref"]); raise RuntimeError("401 no token")
    many = items * 3
    res, spend = jf.run_judge(many, broken, 5.0, None)
    check("three errors in a row stop the run", len(calls) == 3 and spend["stopped"] and "three errors" in spend["stopped"])
    rc, text = quiet(jf.main, ["--files", p_run, p_res, "--max-usd", "0.000001"])
    check("the live run does not start when the estimate is above the cap", rc == 3 and "NOT STARTED" in text)
    rc, text = quiet(jf.main, ["--files", p_run, p_res, "--estimate"])
    check("--estimate prices the run and calls nothing", rc == 0 and "USD" in text and "written" not in text)

    # 6. the dry run end to end, and the files untouched
    out = os.path.join(tmp, "dry.json")
    rc, text = quiet(jf.main, ["--files", p_run, p_res, "--dry-run", "--out", out, "--md"])
    doc = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
    check("--dry-run writes its file, marked a dry run", rc == 0 and doc.get("mode") == "dry-run" and "DRY RUN" in text)
    check("--dry-run: the calibration line says the stub is the rules", "by construction" in text)
    check("--dry-run prints the §3 rows", "measurement plan §3 rows" in text)
    check("the score files are read, never written", before == (open(p_run, "rb").read(), open(p_res, "rb").read()))
    saved_glob = jf.DEFAULT_GLOB
    jf.DEFAULT_GLOB = os.path.join(tmp, "no-such-score-*.json")       # never a workstation's real score files
    try:
        rc, text = quiet(jf.main, [])
    finally:
        jf.DEFAULT_GLOB = saved_glob
    check("no score file: a clear message, no run", rc == 2 and "dev box only" in text)
    rc, text = quiet(jf.main, ["selftest"])
    check("the judge's own selftest passes", rc == 0 and "0 failed" in text, text[-200:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"{OK} ok, {FAIL} failed")
print(f"network attempts: {len(ATTEMPTS)}")
sys.exit(1 if FAIL or ATTEMPTS else 0)
