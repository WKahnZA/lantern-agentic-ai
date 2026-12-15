r"""foundry_evals.py - evaluations visible in the museum's Foundry project (unit 63, 23 Oct 2026; Alex, 10:52: "are we using
evaluators in foundry at all?").

Logs evaluation runs to the Foundry project, where each run and its rows appear on the project's Evaluation page:
  the guide's answers  eval\evaluate_answers.py --foundry: Foundry's built-in groundedness, relevance and coherence evaluators
                       (builtin.groundedness, builtin.relevance, builtin.coherence; the judge model is the museum's own gpt-5.4
                       deployment) score every answer of a 60-question run; our citation rule, worked out in evaluate_answers.py as
                       before, is checked in the same run by a string check that calls no model
  the two judges       python eval\foundry_evals.py --judges: the latest results of judge_folio.py (F-15) and judge_trace.py
                       (F-16, M13 (c)) as evaluation runs. Their verdicts are read from their result files and checked by a string
                       check that calls no model: the judges' prompts, controls and verdicts are not touched and nothing is re-run.

How (Microsoft Learn, read 23 Oct 2026, "Cloud Evaluation with the Microsoft Foundry SDK" and "Evaluate datasets with the
Microsoft Foundry SDK"): azure-ai-projects 2.x - AIProjectClient(endpoint=<the project endpoint>).get_openai_client(), then
evals.create (a custom item schema, the testing criteria) and evals.runs.create with the rows given inline (file_content). The
results are stored in the project. The project endpoint has the form https://<resource>.services.ai.azure.com/api/projects/<name>;
it is read from docs\environment.md (FOUNDRY_PROJECT_ENDPOINT overrides it). Sign-in: your own (az login), never a key. Role:
Foundry User on the project.

What is sent: the rows built here and nothing else - the evaluation set's own questions (never a visitor's words), the guide's
answers and the public records they cite; for the judges, the judged links and fields, the verdicts and the judges' short reasons.

Dev box, in <repo>\eval:
  python foundry_evals.py --judges --estimate     the runs and rows it would log; nothing sent
  python foundry_evals.py --judges                the two judges' latest results into the project
Options: --trace <judge_trace result> · --folio <judge_folio result> (default: the newest live file of each) · --wait <seconds>
"""
from __future__ import annotations
import argparse, glob, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import telemetry_names as tn                                       # noqa: E402  the prices, read from the repository

VERSION = "foundry-evals-v1.1-2026-10-23"   # v1.1 (23 Oct 2026, unit 65): an evaluator's reason read back whole (v1.0 kept 300 characters); guide_items takes a context already cut record by record (context_chars=None)
# v1.0 line kept: VERSION = "foundry-evals-v1.0-2026-10-23"
ENV_DOC = os.path.join(REPO, "docs", "environment.md")
PROJECT_ENV = "FOUNDRY_PROJECT_ENDPOINT"
GUIDE_EVALUATORS = ("groundedness", "relevance", "coherence")
PROMPT_CHARS = 6600          # each built-in evaluator's own instructions, taken as the groundedness prompt's size (6.56 KB) - an assumption
OUT_TOKENS_CAP = 800         # Microsoft Learn: most AI-assisted evaluators generate at most 800 tokens - the estimate takes every call at the cap
CHARS_PER_TOKEN = 4
CONTEXT_CHARS = 8000         # the record text an answer is grounded against, as evaluate_answers.py v0.2 gave it (v0.4: each cited record at most this)
REASON_CHARS = 300           # a judge's short reason as SENT with its verdict (trace_runs, folio_runs); v1.1: the evaluators' reasons read back are kept whole
FIELD_CHARS = 600
WAIT_S, POLL_S = 1800, 10
DONE = ("completed", "failed", "canceled", "cancelled")


class NotLogged(Exception):
    """The project could not take the evaluation (said in one line); the results stay in the local file."""


# ----------------------------------------------------------------------------- the project, from the repository
def project_settings(env=None, text: str | None = None) -> dict:
    """The Foundry project's endpoint and name: FOUNDRY_PROJECT_ENDPOINT, else docs\\environment.md (the Foundry resource's row:
    "Foundry **project** endpoint `https://...`"). Raises tn.NamesMissing when neither gives it."""
    env = os.environ if env is None else env
    ep = (env.get(PROJECT_ENV) or "").strip().rstrip("/")
    source = PROJECT_ENV
    if not ep:
        t = text if text is not None else tn._read(ENV_DOC)
        m = re.search(r"Foundry \*{0,2}project\*{0,2} endpoint `(https://[A-Za-z0-9.-]+/api/projects/[A-Za-z0-9._-]+)`", t)
        if not m:
            raise tn.NamesMissing("the Foundry project endpoint was not found in docs/environment.md (set FOUNDRY_PROJECT_ENDPOINT)")
        ep, source = m.group(1).rstrip("/"), "docs/environment.md"
    m = re.match(r"https://([A-Za-z0-9-]+)\.services\.ai\.azure\.com/api/projects/([A-Za-z0-9._-]+)$", ep)
    if not m:
        raise tn.NamesMissing(f"not a Foundry project endpoint (https://<resource>.services.ai.azure.com/api/projects/<name>): {ep[:120]}")
    return {"endpoint": ep, "resource": m.group(1), "project": m.group(2), "source": source}


def openai_client(endpoint: str):
    """The project's OpenAI-compatible client (azure-ai-projects 2.x), signed in as you - no key."""
    try:
        from azure.identity import DefaultAzureCredential
        from azure.ai.projects import AIProjectClient
    except ImportError as ex:
        raise NotLogged(f"azure-ai-projects is not installed ({ex.name}) - see the steps: pip install, pinned") from None
    project = AIProjectClient(endpoint=endpoint, credential=DefaultAzureCredential(process_timeout=90))
    get = getattr(project, "get_openai_client", None)
    client = get() if callable(get) else getattr(project, "openai", None)
    if client is None or not hasattr(client, "evals"):
        raise NotLogged("this azure-ai-projects build has no evaluations client (azure-ai-projects 2.x is needed)")
    return client


# ----------------------------------------------------------------------------- the guide's run
GUIDE_SCHEMA = {"type": "object",
                "properties": {k: {"type": "string"} for k in ("id", "lang", "kind", "ref", "query", "response", "context", "citation_rule", "unsupported")},
                "required": ["id", "query", "response", "context", "citation_rule"]}


def guide_criteria(deployment: str, threshold: int | None, rule: bool = True) -> list[dict]:
    """Foundry's three built-in evaluators on the judge deployment (its pass mark our threshold when given), and the citation rule's
    result checked as it is - a string check, no model."""
    mapping = {"groundedness": {"query": "{{item.query}}", "context": "{{item.context}}", "response": "{{item.response}}"},
               "relevance": {"query": "{{item.query}}", "response": "{{item.response}}"},
               "coherence": {"query": "{{item.query}}", "response": "{{item.response}}"}}
    out = []
    for name in GUIDE_EVALUATORS:
        init = {"deployment_name": deployment}
        if threshold is not None:
            init["threshold"] = threshold
        out.append({"type": "azure_ai_evaluator", "name": name, "evaluator_name": f"builtin.{name}",
                    "data_mapping": mapping[name], "initialization_parameters": init})
    if rule:
        out.append({"type": "string_check", "name": "citation_rule", "input": "{{item.citation_rule}}", "reference": "pass", "operation": "eq"})
    return out


def guide_items(rows: list[dict], context_chars: int | None = CONTEXT_CHARS) -> list[dict]:
    """One item per answer that has its record: the question, the answer, the record's text and the rule's result - nothing else.
    v1.1: context_chars=None when the caller has already cut each record (evaluate_answers.py v0.4: every record the answer cites)."""
    out = []
    for i, r in enumerate(rows, 1):
        ctx = str(r.get("context") or "")
        ctx = ctx[:context_chars] if context_chars else ctx
        if not ctx:
            continue
        cf = r.get("citation") or {}
        out.append({"id": f"a{i:02d}", "lang": str(r.get("lang") or ""), "kind": str(r.get("kind") or ""), "ref": str(r.get("ref") or ""),
                    "query": str(r.get("question") or ""), "response": str(r.get("answer") or ""), "context": ctx,
                    "citation_rule": "pass" if cf.get("faithful") else "fail",
                    "unsupported": ", ".join((cf.get("missing_numbers") or []) + (cf.get("missing_names") or []))[:FIELD_CHARS]})
    return out


def estimate_guide(items: list[dict], deployment: str, price_text: str | None = None) -> dict:
    """The model calls the three evaluators make and their cost, at most: each evaluator's instructions taken as PROMPT_CHARS, every
    call at the 800-token output cap. The string check calls no model."""
    tin = 0
    for it in items:
        qr = len(it["query"]) + len(it["response"])
        tin += (3 * PROMPT_CHARS + 3 * qr + len(it["context"])) // CHARS_PER_TOKEN
    calls = len(GUIDE_EVALUATORS) * len(items)
    tout = OUT_TOKENS_CAP * calls
    try:
        p = tn.prices(price_text).get(deployment)
    except tn.NamesMissing:
        p = None
    usd = None if p is None else tin / 1e6 * p["in"] + tout / 1e6 * p["out"]
    return {"rows": len(items), "calls": calls, "tokens_in": tin, "tokens_out_at_most": tout, "usd_at_most": usd, "price": p,
            "price_source": "docs/model-prices.md section 1" if p else f"no price for {deployment} in docs/model-prices.md"}


# ----------------------------------------------------------------------------- the judges' runs (their result files, read only)
JUDGE_SCHEMA = {"type": "object",
                "properties": {k: {"type": "string"} for k in ("id", "model", "ref", "item", "detail", "quote", "outcome", "expected", "failure_mode", "why")},
                "required": ["id", "outcome", "expected"]}
JUDGE_CRITERIA = [{"type": "string_check", "name": "verdict_as_expected", "input": "{{item.outcome}}", "reference": "{{item.expected}}", "operation": "eq"}]


def _s(x, n=FIELD_CHARS) -> str:
    return "" if x is None else str(x)[:n]


def trace_runs(doc: dict) -> list[dict]:
    """judge_trace.py's result file -> two runs: the links Trace kept (pass = the judge says supported) and the control links
    (pass = the judge refused the planted error, not_supported). The counts are the judge's own summary's."""
    links, controls = [], []
    for r in doc.get("results") or []:
        for l in r.get("links") or []:
            v = (r.get("verdicts") or {}).get(l.get("id")) or {}
            row = {"id": f"{_s(r.get('id'), 20)}:{_s(l.get('id'), 20)}", "model": "", "ref": _s(r.get("ref"), 60),
                   "item": _s(l.get("holder"), 200), "detail": " · ".join(_s(l.get(k), 80) for k in ("role", "date", "place") if l.get(k)),
                   "quote": _s(l.get("quote")), "outcome": _s(v.get("supported") or "no_verdict", 40),
                   "failure_mode": _s(v.get("failure_mode"), 60), "why": _s(v.get("why"), REASON_CHARS)}
            if l.get("control"):
                controls.append({**row, "expected": "not_supported"})
            else:
                links.append({**row, "expected": "supported"})
    return [r for r in ({"name": "links Trace kept: pass = supported by its quote", "items": links},
                        {"name": "control links: pass = the judge refused the planted error", "items": controls}) if r["items"]]


def folio_runs(doc: dict) -> list[dict]:
    """judge_folio.py's result file -> per model, the fields Folio proposed (pass = the judge found no failure), and the clear cases
    (pass = the judge agrees with the rules) - the judge's failure-mode counts and its calibration, row by row."""
    fields, clear = {}, []
    for r in doc.get("results") or []:
        verdicts = r.get("verdicts") or {}
        for f, v in verdicts.items():
            fields.setdefault(r.get("model") or "?", []).append(
                {"id": f"{_s(r.get('model'), 30)}:{_s(r.get('ref'), 40)}:{_s(f, 40)}", "model": _s(r.get("model"), 40), "ref": _s(r.get("ref"), 60),
                 "item": _s(f, 80), "detail": " · ".join(f"{k} {v.get(k)}" for k in ("faithful", "cited", "gap_reason") if v.get(k) is not None),
                 "quote": "", "outcome": "no failure" if not v.get("failure_mode") else _s(v.get("failure_mode"), 60), "expected": "no failure",
                 "failure_mode": _s(v.get("failure_mode"), 60), "why": _s(v.get("why"), REASON_CHARS)})
        for case in r.get("clear_cases") or []:
            f, check, want = (list(case) + [None, None, None])[:3]
            got = (verdicts.get(f) or {}).get(check)
            clear.append({"id": f"{_s(r.get('model'), 30)}:{_s(r.get('ref'), 40)}:{_s(f, 40)}:{_s(check, 20)}", "model": _s(r.get("model"), 40),
                          "ref": _s(r.get("ref"), 60), "item": _s(f, 80), "detail": _s(check, 40), "quote": "",
                          "outcome": _s(got if got is not None else "no_verdict", 40), "expected": _s(want, 40), "failure_mode": "", "why": ""})
    runs = [{"name": f"{m}: fields Folio proposed: pass = no failure found", "items": xs} for m, xs in sorted(fields.items())]
    if clear:
        runs.append({"name": "clear cases: pass = the judge agrees with the rules", "items": clear})
    return runs


def newest(pattern: str) -> str | None:
    """The newest live result file (judge_x-YYYY-MM-DD.json): the dry runs are never taken."""
    found = [f for f in glob.glob(os.path.join(HERE, pattern)) if "dry-run" not in os.path.basename(f)]
    return max(found, key=lambda f: (os.path.basename(f), os.path.getmtime(f))) if found else None


# ----------------------------------------------------------------------------- logging a run, waiting for it, reading it back
def as_dict(x):
    if isinstance(x, dict):
        return x
    for name in ("model_dump", "to_dict", "dict"):
        f = getattr(x, name, None)
        if callable(f):
            try:
                return f()
            except Exception:                                    # this build's object cannot say itself that way: the next way
                continue
    return dict(getattr(x, "__dict__", {}) or {})


def _err(ex: BaseException) -> str:
    st = getattr(ex, "status_code", None)
    return f"{type(ex).__name__}{f' {st}' if isinstance(st, int) else ''}: {str(ex)[:300]}"


def create_eval(client, name: str, schema: dict, variants: list[tuple], metadata: dict, say=print) -> tuple:
    """evals.create with the first variant of the testing criteria the project takes. Each variant is (label, criteria, words): after
    a refusal, a later variant is tried only when the refusal's message names one of its words (what that variant leaves out). A
    refusal is said in one line. Returns (the evaluation, the label of the variant taken)."""
    last = None
    for i, (label, criteria, words) in enumerate(variants):
        if i and not any(w in str(last).lower() for w in words):
            continue
        try:
            ev = client.evals.create(name=name, data_source_config={"type": "custom", "item_schema": schema, "include_sample_schema": False},
                                     testing_criteria=criteria, metadata=metadata)
            if i:
                say(f"  Foundry took the evaluation {label}")
            return ev, label
        except Exception as ex:
            last = ex
            say(f"  Foundry refused the evaluation ({label}): {_err(ex)}")
    raise NotLogged(f"the project did not take the evaluation: {_err(last) if last else 'no variant'}")


def guide_variants(deployment: str, threshold: int | None) -> list[tuple]:
    """As designed; then, only if the refusal names it, without the evaluators' pass mark, without the citation rule's check, or both."""
    return [("as designed", guide_criteria(deployment, threshold, True), ()),
            ("without the evaluators' pass mark", guide_criteria(deployment, None, True), ("threshold",)),
            ("without the citation rule's check", guide_criteria(deployment, threshold, False), ("string_check", "grader")),
            ("without the pass mark or the citation rule's check", guide_criteria(deployment, None, False), ("threshold", "string_check", "grader"))]


def start_run(client, eval_id: str, name: str, items: list[dict], metadata: dict):
    return client.evals.runs.create(eval_id=eval_id, name=name, metadata=metadata,
                                    data_source={"type": "jsonl", "source": {"type": "file_content", "content": [{"item": it} for it in items]}})


def wait_run(client, eval_id: str, run_id: str, wait_s: float = WAIT_S, poll_s: float = POLL_S, sleep=time.sleep, clock=time.monotonic, say=print):
    """Polls the run until it ends or wait_s passes. Returns (the run as a dict, its status or 'still running')."""
    t0, said = clock(), None
    while True:
        run = as_dict(client.evals.runs.retrieve(run_id=run_id, eval_id=eval_id))
        st = str(run.get("status") or "")
        if st in DONE:
            return run, st
        if clock() - t0 >= wait_s:
            return run, "still running"
        if st != said:
            say(f"  ... {st or 'waiting'} ({int(clock() - t0)} s)"); said = st
        sleep(poll_s)


def output_rows(client, eval_id: str, run_id: str) -> dict:
    """Each row's results, by the id the row was sent with: {id: {criterion: {"score", "passed", "reason"}}} - the reason whole (v1.1)."""
    out = {}
    for it in client.evals.runs.output_items.list(run_id=run_id, eval_id=eval_id):
        d = as_dict(it)
        rid = str((d.get("datasource_item") or {}).get("id") or "")
        for r in d.get("results") or []:
            r = as_dict(r)
            name = str(r.get("name") or r.get("metric") or "")
            props = r.get("properties") or r.get("details") or r.get("sample") or {}
            props = props if isinstance(props, dict) else {}
            score = r.get("score")
            passed = r.get("passed")
            if not isinstance(passed, bool):
                passed = str(r.get("label") or "").lower() == "pass" if r.get("label") is not None else None
            reason = r.get("reason") or props.get("reason") or ""
            out.setdefault(rid, {})[name] = {"score": float(score) if isinstance(score, (int, float)) else None, "passed": passed,
                                              "reason": str(reason)}             # v1.1: whole (v1.0 cut it at REASON_CHARS: run 9's 13 low reasons ended mid-sentence)
    return out


def criterion_counts(run: dict) -> dict:
    """{criterion: (passed, failed)} from the run's per_testing_criteria_results."""
    out = {}
    for c in run.get("per_testing_criteria_results") or []:
        c = as_dict(c)
        out[str(c.get("testing_criteria") or c.get("name") or "?")] = (c.get("passed"), c.get("failed"))
    return out


def log_runs(client, eval_name: str, schema: dict, variants: list, runs: list[dict], metadata: dict, wait_s=WAIT_S, poll_s=POLL_S,
             sleep=time.sleep, clock=time.monotonic, say=print) -> dict:
    """One evaluation, then one run per entry of `runs` ({"name", "items"}); each waited for and read back."""
    ev, label = create_eval(client, eval_name, schema, variants, metadata, say)
    ev = as_dict(ev)
    out = {"eval_id": ev.get("id"), "eval_name": eval_name, "criteria": label, "runs": []}
    for r in runs:
        run = as_dict(start_run(client, out["eval_id"], r["name"], r["items"], metadata))
        say(f"  run '{r['name']}' started: {len(r['items'])} rows (evaluation {out['eval_id']}, run {run.get('id')})")
        done, st = wait_run(client, out["eval_id"], run.get("id"), wait_s, poll_s, sleep, clock, say)
        rows = output_rows(client, out["eval_id"], run.get("id")) if st == "completed" else {}
        out["runs"].append({"name": r["name"], "run_id": run.get("id"), "status": st, "rows_sent": len(r["items"]),
                            "report_url": done.get("report_url"), "result_counts": as_dict(done.get("result_counts") or {}),
                            "per_criterion": criterion_counts(done), "usage": [as_dict(u) for u in (done.get("per_model_usage") or [])], "rows": rows,
                            "error": _s(as_dict(done.get("error") or {}).get("message"), 300) if done.get("error") else None})
    return out


def measured_usd(usage, price_text: str | None = None):
    """The model use a run reports (per_model_usage), priced at the cost estimate's prices; None when it reports none or a model has no price."""
    if not usage:
        return None
    try:
        prices = tn.prices(price_text)
    except tn.NamesMissing:
        return None
    usd = 0.0
    for u in usage:
        p = prices.get(str(u.get("model_name") or ""))
        tin, tout = u.get("prompt_tokens"), u.get("completion_tokens")
        if p is None or not isinstance(tin, int) or not isinstance(tout, int):
            return None
        usd += tin / 1e6 * p["in"] + tout / 1e6 * p["out"]
    return usd


def say_run(r: dict, say=print) -> None:
    rc = r.get("result_counts") or {}
    say(f"  {r['name']}: {r['status']} - {r['rows_sent']} rows sent" + (f"; passed {rc.get('passed')}, failed {rc.get('failed')}, errored {rc.get('errored')}" if rc else ""))
    for name, (p, f) in (r.get("per_criterion") or {}).items():
        say(f"    {name}: {p} passed, {f} failed")
    for u in r.get("usage") or []:
        say(f"    model use, as the run reports it: {u.get('model_name')} - {u.get('invocation_count')} calls, {u.get('prompt_tokens')} tokens in, "
            f"{u.get('completion_tokens')} out")
    usd = measured_usd(r.get("usage"))
    if usd is not None:
        say(f"    its cost at the cost estimate's prices: USD {tn.cut(usd, 4)}")
    if r.get("report_url"):
        say(f"    in the portal: {r['report_url']}")
    if r.get("error"):
        say(f"    error: {r['error']}")


# ----------------------------------------------------------------------------- the judges, from the command line
def main(argv=None, client_factory=None, sleep=time.sleep, clock=time.monotonic, env=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--judges", action="store_true", help="the two judges' latest results into the Foundry project")
    ap.add_argument("--estimate", action="store_true", help="the runs and rows it would log; nothing sent")
    ap.add_argument("--trace", default="", help="a judge_trace.py result file (default: the newest live one)")
    ap.add_argument("--folio", default="", help="a judge_folio.py result file (default: the newest live one)")
    ap.add_argument("--wait", type=int, default=900)
    a = ap.parse_args(argv)
    if not a.judges:
        ap.print_help(); return 2
    print(f"The judges' results into Foundry - {VERSION}")
    try:
        proj = project_settings(env)
    except tn.NamesMissing as ex:
        print(f"NOT LOGGED: {ex}"); return 1
    print(f"  project {proj['project']} ({proj['source']})")
    plan = []
    for label, path, pat, runs_of in (("Trace's links", a.trace, "judge_trace-*.json", trace_runs), ("Folio's fields", a.folio, "judge_folio-*.json", folio_runs)):
        f = path or newest(pat)
        if not f or not os.path.exists(f):
            print(f"  {label}: no live result file ({pat}) - nothing to log"); continue
        doc = json.load(open(f, encoding="utf-8"))
        if doc.get("mode") != "live":
            print(f"  {label}: {os.path.basename(f)} is not a live run ({doc.get('mode')}) - not logged"); continue
        runs = runs_of(doc)
        day = str(doc.get("run_at") or "")[:10]
        name = f"MNAR - {label}, judged ({doc.get('runner')}, {day})"
        plan.append((name, runs, {"unit": "63", "source_file": os.path.basename(f), "judge": _s(doc.get("judge"), 60), "runner": VERSION}))
        print(f"  {label}: {os.path.basename(f)} - " + "; ".join(f"{r['name']}: {len(r['items'])} rows" for r in runs) + " - no model call (string checks only)")
    if not plan:
        return 2
    if a.estimate:
        print("  nothing sent (--estimate)"); return 0
    try:
        client = (client_factory or openai_client)(proj["endpoint"])
    except NotLogged as ex:
        print(f"NOT LOGGED: {ex}"); return 1
    code = 0
    for name, runs, meta in plan:
        print(f"\n{name}")
        try:
            got = log_runs(client, name, JUDGE_SCHEMA, [("as designed", JUDGE_CRITERIA, ())], runs, meta, a.wait, POLL_S, sleep, clock)
        except NotLogged as ex:
            print(f"  NOT LOGGED: {ex} - the judge's results stay in its local file"); code = 1; continue
        for r in got["runs"]:
            say_run(r)
            code = code if r["status"] == "completed" else 1
    return code


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main())
