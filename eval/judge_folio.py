r"""judge_folio.py - F-15: a judge model scores Folio's proposals, field by field (16 Oct 2026, v1.0; tracker F-15, unit 27).

The M2 runner (golden_set_run.py) scores Folio's proposals by RULES: each value against the reference record, and "invented"
when no named source was really there. This script asks a judge model the three questions the rules cannot read, for every
field of every proposal in an existing score file (read-only):
  faithful     is the value supported by the sources Folio really had?        yes · no · cannot_tell
  cited        do the sources the field names hold it?                         yes · no · cannot_tell
  gap reason   for a field left empty: is the reason Folio gave sound?        sound · unsound · n/a
plus, for every field that fails, one failure mode from a fixed list (below), so the failures can be counted.

What the judge sees is what Folio was given, as the score file kept it: the notice (the record's own fields), the summaries of
the lookups Folio made (tools_used), the names of the sources it really had (sources_available) and whether a photograph was
sent. The judge does NOT see the photograph: a value whose only source is the photograph is "cannot_tell", never "no".

Calibration: the rules of the M2 runner v1.2 decide some fields beyond doubt - a field with no source Folio had (invented), a
value copied exactly from the notice, a gap where the notice held the value, a gap where nothing could be known. On those clear
cases the judge must agree with the rules; the agreement rate is printed with its count and stored.

The judge is the museum's own model deployment, reached the way the guide's evaluator reaches it (eval\evaluate_answers.py,
F-21): AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_EVAL_DEPLOYMENT (default gpt-5.4), your own sign-in, no key, and the same handling of
the reasoning models' parameters. The evaluator has no cost guard, so this script has its own: it prices the run before the first
call (the cost estimate's prices, docs\model-prices.md), refuses to start above --max-usd, and stops when the spend reaches it.

Dev box, in <repo>\eval (the score files are there only):
  python judge_folio.py --dry-run                       a STUB judge (the rules), no model, no network - proves the run and the files
  python judge_folio.py --estimate                      prints the calls and the expected cost, calls nothing
  python judge_folio.py --max-usd 3                     the live run (one call per proposal), stops at USD 3
  python judge_folio.py --md                            + the rows for the measurement plan's §3 failure-mode table
  python judge_folio.py selftest                        offline checks - no store, no network
Options: --files <score files> (default golden_set_score-v0.8.0*.json) · --limit N proposals · --models a,b · --out <file>
(default judge_folio-<date>.json, or judge_folio-dry-run.json).
"""
from __future__ import annotations
import argparse, datetime, glob, hashlib, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
for _p in (HERE, os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import evaluate_answers as ea                 # noqa: E402  the guide's evaluator layer: endpoint, judge deployment, sign-in, shim
import golden_set_run as gsr                  # noqa: E402  the M2 runner: the score file's shape, its rules, its prices

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERSION = "judge-folio-v1.1-2026-10-21"   # v1.1 (unit 53): the core in src/agents/judge_core.py, shared with Loupe; ONE rubric rule changes verdicts - an inscription Folio read on the photograph (« lue sur la photographie, à confirmer ») is "cannot tell", never the photograph_claim failure (the judge cannot see the photograph); options and output format unchanged
# v1.0 line kept: VERSION = "judge-folio-v1.0-2026-10-16"
API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21")
DEFAULT_GLOB = os.path.join(HERE, "golden_set_score-v0.8.0*.json")
DRY_OUT = os.path.join(HERE, "judge_folio-dry-run.json")
MAX_USD = 3.00
OUT_TOKENS_PER_FIELD = 90                      # a verdict line: three answers, a code, a reason of at most 25 words
# unit 53 (21 Oct 2026): the judge's core - its prompt, its fixed answers, its failure modes and the parser of its JSON - moved
# word for word to src/agents/judge_core.py, so Loupe (agent host v0.8.1, LOUPE_JUDGE) asks the same judge; this script's
# options, files and checks are unchanged.
import judge_core as jc                     # noqa: E402  (src/agents is on the path above)
from judge_core import FAILURE_MODES, parse_verdicts   # noqa: E402  the names this script uses (FAITHFUL, GAP and SYSTEM: jc.<name>)


# ----------------------------------------------------------------------------- the score files (read-only)
def runner_rank(run: dict) -> tuple:
    m = re.search(r"v(\d+)\.(\d+)", str(run.get("runner") or ""))
    return tuple(int(x) for x in m.groups()) if m else (0, 0)


def load_runs(paths: list[str]) -> list[dict]:
    runs = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            run = json.load(f)
        if not isinstance(run, dict) or "results" not in run or "plan" not in run:
            raise ValueError(f"{os.path.basename(p)} is not a golden-set score file (no plan or results)")
        run["_path"] = p
        runs.append(run)
    return runs


def phash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def proposals(runs: list[dict], models: list[str] | None = None) -> list[dict]:
    """One item per (model, record, proposal): the same answers in two files (a run and its rescore) are judged once. The
    rule verdicts come from the newest runner that scored them (v1.2 for a rescored file)."""
    rules = {}
    for run in sorted(runs, key=runner_rank):                   # the newest runner's rows win
        for row in run.get("rows") or []:
            rules[(row.get("model"), row.get("ref"), row.get("field"))] = dict(row, _runner=run.get("runner"))
    seen, items = set(), []
    for run in runs:
        prompt_version = (run.get("folio") or {}).get("prompt_version")
        plan = {p["ref"]: p for p in run.get("plan") or [] if isinstance(p, dict) and p.get("ref")}
        for model, by_ref in (run.get("results") or {}).items():
            if models and model not in models:
                continue
            for ref, res in by_ref.items():
                if not isinstance(res, dict) or res.get("error") or ref not in plan:
                    continue
                data = res.get("data") or {}
                prop = data.get("proposal") or {}
                key = (model, ref, phash(prop))
                if key in seen or not prop:
                    continue
                seen.add(key)
                items.append({"model": model, "ref": ref, "kind": plan[ref].get("kind"), "notice": plan[ref].get("notice") or {},
                              "proposal": prop, "tools_used": data.get("tools_used") or [], "sources_available": res.get("sources_available") or [],
                              "image_sent": bool(res.get("image_sent")), "photo_fields": list(gsr.photo_fields(prompt_version)),
                              "prompt_version": prompt_version, "file": os.path.basename(run["_path"]),
                              "rules": {f: rules.get((model, ref, f)) for f in gsr.FIELD_RULES}})
    return items


def field_specs(item: dict) -> list[dict]:
    out = []
    for field in gsr.FIELD_RULES:
        spec = item["proposal"].get(field)
        if spec is None:
            continue
        if not isinstance(spec, dict):
            spec = {"value": spec, "source_fields": []}
        empty = gsr.empty(spec.get("value"))
        out.append({"field": field, "value": spec.get("value"), "value_en": spec.get("value_en"),
                    "sources": gsr.source_list(spec), "rationale": spec.get("rationale_en") or spec.get("rationale"),
                    "gap": bool(spec.get("gap")) or empty, "gap_reason": (spec.get("gap_en") or spec.get("gap_fr")) if empty else None})
    return out


def evidence(item: dict) -> dict:
    tools = [{"tool": u.get("tool"), "by": u.get("by"), "result": str(u.get("en") or u.get("fr") or "")[:600]}
             for u in item["tools_used"] if isinstance(u, dict)]
    return {"record": item["notice"], "lookups": tools, "sources_available": item["sources_available"],
            "photograph_sent": item["image_sent"], "a_photograph_may_give": item["photo_fields"]}


def messages(item: dict) -> list[dict]:
    return jc.messages(evidence(item), field_specs(item))      # unit 53: the shared core builds the same two messages


# ----------------------------------------------------------------------------- the judges
def notice_text(notice: dict, keys=None) -> str:
    return gsr.fold(" ".join(str(v) for k, v in notice.items() if (keys is None or k in keys) and not gsr.empty(v)))


def stub_judge(item: dict) -> dict:
    """The dry run's STUB judge: the M2 runner's own rules, so the run, the files and the calibration can be proved offline.
    It is not a judge: its agreement with the rules is 100 % by construction."""
    out = {}
    for spec in field_specs(item):
        f = spec["field"]
        if spec["gap"]:
            ref_field = gsr.FIELD_RULES[f][0]
            had = not gsr.empty(item["notice"].get(ref_field))
            out[f] = {"faithful": "n/a", "cited": "n/a", "gap_reason": "unsound" if had else "sound",
                      "failure_mode": "gap_but_source_has_it" if had else None, "why": "stub"}
            continue
        inv = gsr.invented(f, {"value": spec["value"], "source_fields": spec["sources"]}, item["sources_available"], tuple(item["photo_fields"]))
        own = [s for s in spec["sources"] if s in item["notice"]]
        in_notice = gsr.fold(gsr.as_text(spec["value"])) in notice_text(item["notice"], own or None) if spec["value"] else False
        if inv["invented"]:
            out[f] = {"faithful": "no", "cited": "no", "gap_reason": "n/a", "failure_mode": "source_not_held" if inv["not_held"] else "unsupported_value", "why": "stub"}
        elif in_notice:
            out[f] = {"faithful": "yes", "cited": "yes", "gap_reason": "n/a", "failure_mode": None, "why": "stub"}
        else:
            out[f] = {"faithful": "cannot_tell", "cited": "cannot_tell", "gap_reason": "n/a", "failure_mode": None, "why": "stub"}
    return out


class LiveJudge:
    """The museum's judge deployment, reached as eval\\evaluate_answers.py reaches it (F-21)."""
    def __init__(self):
        from openai import AzureOpenAI
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider
        if ea.REASONING_JUDGE:
            ea._reasoning_shim()                                  # max_tokens -> max_completion_tokens; no fixed temperature
        token = get_bearer_token_provider(DefaultAzureCredential(process_timeout=90), "https://cognitiveservices.azure.com/.default")
        self.client = AzureOpenAI(azure_endpoint=ea.AOAI_ENDPOINT, azure_ad_token_provider=token, api_version=API_VERSION)
        self.deployment = ea.EVAL_DEPLOYMENT

    def __call__(self, item: dict) -> tuple[dict, dict]:
        fields = [s["field"] for s in field_specs(item)]
        r = self.client.chat.completions.create(model=self.deployment, messages=messages(item), response_format={"type": "json_object"},
                                                max_completion_tokens=OUT_TOKENS_PER_FIELD * len(fields) + 800)
        u = getattr(r, "usage", None)
        usage = {"in": getattr(u, "prompt_tokens", None), "out": getattr(u, "completion_tokens", None)} if u else {"in": None, "out": None}
        return parse_verdicts(r.choices[0].message.content, fields), usage


# ----------------------------------------------------------------------------- the cost guard
def price_of(model: str) -> tuple[dict, str]:
    prices = gsr.read_prices()
    p = (prices.get("models") or {}).get(model)
    if p:
        return p, prices.get("source", "")
    worst = max((prices.get("models") or gsr.PRICES).values(), key=lambda x: x["out"])
    return worst, f"no price for {model}: the dearest listed price is assumed"


def estimate(items: list[dict], model: str) -> dict:
    p, src = price_of(model)
    tin = sum(sum(len(m["content"]) for m in messages(it)) // gsr.CHARS_PER_TOKEN for it in items)
    tout = sum(OUT_TOKENS_PER_FIELD * len(field_specs(it)) for it in items)
    return {"calls": len(items), "tokens_in": tin, "tokens_out": tout, "usd": round(gsr.cost(tin, tout, p), 4), "price": p, "price_source": src}


# ----------------------------------------------------------------------------- calibration against the rules (v1.2)
def clear_cases(item: dict) -> list[tuple[str, str, str]]:
    """(field, check, expected) where the M2 runner's rules decide beyond doubt."""
    out = []
    for spec in field_specs(item):
        f, row = spec["field"], item["rules"].get(spec["field"]) or {}
        if not row:
            continue
        if spec["gap"]:
            ref_field = gsr.FIELD_RULES[f][0]
            if row.get("verdict") == "gap" and not gsr.empty(item["notice"].get(ref_field)):
                out.append((f, "gap_reason", "unsound"))           # Folio had the value in its own notice and left it empty
            elif row.get("verdict") == "gap_no_reference" and gsr.empty(item["notice"].get(ref_field)):
                out.append((f, "gap_reason", "sound"))             # nothing to know: no reference, nothing in the notice
            continue
        if row.get("invented"):
            out.append((f, "cited", "no"))                         # no named source Folio really had (the rules' 'invented')
            continue
        own = [s for s in spec["sources"] if s in item["notice"]]
        exact = row.get("verdict") == "accepted" and str(row.get("why")) == "exact"
        if exact and own and spec["value"] and gsr.fold(gsr.as_text(spec["value"])) in notice_text(item["notice"], own):
            out.append((f, "faithful", "yes"))
            out.append((f, "cited", "yes"))
    return out


def calibrate(results: list[dict]) -> dict:
    by = {}
    for r in results:
        for f, check, expected in r["clear_cases"]:
            got = (r["verdicts"].get(f) or {}).get(check)
            b = by.setdefault(check, {"n": 0, "agree": 0, "disagree": []})
            b["n"] += 1
            if got == expected:
                b["agree"] += 1
            else:
                b["disagree"].append({"model": r["model"], "ref": r["ref"], "field": f, "rules": expected, "judge": got})
    n = sum(b["n"] for b in by.values()); agree = sum(b["agree"] for b in by.values())
    return {"clear_cases": n, "agree": agree, "rate_pct": round(100.0 * agree / n, 1) if n else None,
            "by_check": {k: {"n": v["n"], "agree": v["agree"], "rate_pct": round(100.0 * v["agree"] / v["n"], 1) if v["n"] else None,
                             "disagree": v["disagree"][:20]} for k, v in by.items()}}


# ----------------------------------------------------------------------------- the run
def summarise(results: list[dict]) -> dict:
    out = {}
    for r in results:
        s = out.setdefault(r["model"], {"proposals": 0, "fields": 0, "faithful": {}, "cited": {}, "gap_reason": {}, "failure_modes": {}})
        s["proposals"] += 1
        for f, v in r["verdicts"].items():
            s["fields"] += 1
            for k in ("faithful", "cited", "gap_reason"):
                s[k][v.get(k)] = s[k].get(v.get(k), 0) + 1
            if v.get("failure_mode"):
                fm = s["failure_modes"].setdefault(v["failure_mode"], {"count": 0, "examples": []})
                fm["count"] += 1
                if len(fm["examples"]) < 3:
                    fm["examples"].append({"ref": r["ref"], "field": f, "why": v.get("why")})
    return out


def md_rows(summary: dict, label: str, day: str) -> list[str]:
    rows = []
    for model, s in summary.items():
        if not s["failure_modes"]:
            rows.append(f"| {day} | F-15 — judge on Folio's proposals ({model}, {label}) | none found | 0 of {s['fields']} fields | — | — |")
        for code, fm in sorted(s["failure_modes"].items(), key=lambda kv: -kv[1]["count"]):
            eg = "; ".join(f"{e['ref']} {e['field']}" for e in fm["examples"])
            rows.append(f"| {day} | F-15 — judge on Folio's proposals ({model}, {label}) | {FAILURE_MODES[code]} (e.g. {eg}) | "
                        f"{fm['count']} of {s['fields']} fields | none yet | — |")
    return rows


def run_judge(items: list[dict], judge, max_usd: float, price: dict | None) -> tuple[list[dict], dict]:
    results, spent, stopped, errors_in_a_row = [], 0.0, None, 0
    for i, it in enumerate(items, 1):
        if errors_in_a_row >= 3:
            stopped = f"stopped before proposal {i} of {len(items)}: three errors in a row (the last: {results[-1]['error']})"
            break
        if price is not None and spent >= max_usd:
            stopped = f"stopped before proposal {i} of {len(items)}: USD {spent:.4f} spent, the cap is USD {max_usd:.2f}"
            break
        t0 = time.perf_counter()
        try:
            got = judge(it)
            verdicts, usage = got if isinstance(got, tuple) else (got, {"in": 0, "out": 0})
            verdicts = jc.inscription_rule(it["proposal"], verdicts)      # v1.1: an inscription read on the photograph - "cannot tell", never a failure
            err = None
        except Exception as ex:
            verdicts, usage, err = {}, {"in": None, "out": None}, f"{type(ex).__name__}: {str(ex)[:200]}"
        errors_in_a_row = errors_in_a_row + 1 if err else 0
        c = gsr.cost(usage.get("in"), usage.get("out"), price) if price else 0.0
        spent += c or 0.0
        results.append({"model": it["model"], "ref": it["ref"], "kind": it["kind"], "file": it["file"], "verdicts": verdicts,
                        "clear_cases": clear_cases(it), "usage": usage, "usd": round(c, 5) if c is not None else None,
                        "seconds": round(time.perf_counter() - t0, 2), "error": err})
        fails = sum(1 for v in verdicts.values() if v.get("failure_mode"))
        print(f"  [{i:3}/{len(items)}] {it['model']:13} {it['ref']:16} {len(verdicts):2} fields  {fails:2} failing" + (f"  ERROR {err}" if err else ""), flush=True)
    return results, {"spent_usd": round(spent, 4), "stopped": stopped}


def rel(path: str) -> str:
    try:
        return os.path.relpath(path, REPO)
    except ValueError:                                         # another drive on Windows
        return path


def default_files() -> list[str]:
    return sorted(glob.glob(DEFAULT_GLOB))


def write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, path)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", nargs="*", default=None, help="score files (default golden_set_score-v0.8.0*.json, read-only)")
    ap.add_argument("--dry-run", action="store_true", help="a stub judge (the rules): no model, no network")
    ap.add_argument("--estimate", action="store_true", help="print the calls and the expected cost, call nothing")
    ap.add_argument("--max-usd", type=float, default=MAX_USD)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--models", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--md", action="store_true")
    a = ap.parse_args(argv)
    files = a.files if a.files else default_files()
    if not files:
        print(f"no score file: {rel(DEFAULT_GLOB)} is on the dev box only (golden_set_run.py writes it)"); return 2
    runs = load_runs(files)
    items = proposals(runs, [m for m in a.models.split(",") if m] or None)
    if a.limit:
        items = items[:a.limit]
    print(f"F-15 - judge on Folio's proposals - {VERSION} - {len(files)} file(s): {', '.join(os.path.basename(f) for f in files)}")
    print(f"  {len(items)} proposal(s) to judge (the same answers in two files are judged once); rules from "
          f"{max(runs, key=runner_rank).get('runner')}")
    est = estimate(items, ea.EVAL_DEPLOYMENT)
    print(f"  judge {ea.EVAL_DEPLOYMENT}: {est['calls']} call(s), about {est['tokens_in']:,} tokens in and {est['tokens_out']:,} out - "
          f"about USD {est['usd']:.2f} (cap USD {a.max_usd:.2f}; prices: {est['price_source']})")
    if a.estimate:
        return 0
    if a.dry_run:
        judge, price, label = stub_judge, None, "DRY RUN - stub judge (the rules), no model"
    else:
        if est["usd"] > a.max_usd:
            print(f"  NOT STARTED: the expected cost USD {est['usd']:.2f} is above the cap - raise --max-usd or use --limit"); return 3
        judge, price, label = LiveJudge(), est["price"], f"live - {ea.EVAL_DEPLOYMENT}"
    results, spend = run_judge(items, judge, a.max_usd, price)
    summary, cal = summarise(results), calibrate(results)
    for model, s in summary.items():
        print(f"  {model}: {s['proposals']} proposals, {s['fields']} fields - faithful {s['faithful']} - cited {s['cited']} - gaps {s['gap_reason']}")
        for code, fm in sorted(s["failure_modes"].items(), key=lambda kv: -kv[1]["count"]):
            print(f"    failure mode {code}: {fm['count']} - {FAILURE_MODES[code]}")
    rate = f"{cal['rate_pct']} %" if cal["rate_pct"] is not None else "no clear case"
    print(f"  calibration: the judge agrees with the rules (v1.2) on {cal['agree']} of {cal['clear_cases']} clear cases - {rate}"
          + (" (by construction: the stub IS the rules)" if a.dry_run else ""))
    print(f"  spent: USD {spend['spent_usd']:.4f}" + (f" - {spend['stopped']}" if spend["stopped"] else ""))
    out = a.out or (DRY_OUT if a.dry_run else os.path.join(HERE, f"judge_folio-{datetime.date.today().isoformat()}.json"))
    write_json(out, {"measure": "F-15 - a judge model scores Folio's proposals", "runner": VERSION, "mode": "dry-run" if a.dry_run else "live",
                     "judge": "stub (the rules)" if a.dry_run else ea.EVAL_DEPLOYMENT, "files": [os.path.basename(f) for f in files],
                     "run_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "estimate": est, "spend": spend,
                     "summary": summary, "calibration": cal, "failure_modes": FAILURE_MODES, "results": results})
    print(f"written {rel(out)}" + (" (DRY RUN)" if a.dry_run else ""))
    if a.md:
        print("\nmeasurement plan §3 rows (paste under the table):")
        for line in md_rows(summary, "dry run" if a.dry_run else "live", datetime.date.today().strftime("%d %b").lstrip("0")):
            print(line)
    return 0


# ----------------------------------------------------------------------------- self-test (offline)
def sample_run(runner: str = "golden-set-run-v1.2-2026-10-16") -> dict:
    """A small score file in the M2 runner's shape: two records, one model; one exact value, one invented, two gaps."""
    notice_a = {"ref": "R1", "title": "Portrait de femme", "author": "VALCOURT Étienne de", "technique": "huile sur toile"}
    notice_b = {"ref": "R2", "title": "Paysage", "dimensions": "H. 81 ; l. 65 cm"}
    prop_a = {"title_display": {"value": "Portrait de femme", "source_fields": ["title"]},
              "technique": {"value": "huile sur toile", "source_fields": ["technique"]},
              "school": {"value": "France", "source_fields": []},
              "inscription": {"value": None, "gap": True, "gap_en": "No inscription in the record and no photograph read.", "source_fields": []}}
    prop_b = {"title_display": {"value": "Paysage", "source_fields": ["title"]},
              "dimensions": {"value": None, "gap": True, "gap_en": "No measurements in the record.", "source_fields": []}}
    rows = [{"model": "gpt-5.4", "ref": "R1", "field": "title_display", "verdict": "accepted", "why": "exact", "invented": False},
            {"model": "gpt-5.4", "ref": "R1", "field": "technique", "verdict": "accepted", "why": "exact", "invented": False},
            {"model": "gpt-5.4", "ref": "R1", "field": "school", "verdict": "rejected", "why": "x", "invented": True},
            {"model": "gpt-5.4", "ref": "R1", "field": "inscription", "verdict": "gap_no_reference", "invented": False},
            {"model": "gpt-5.4", "ref": "R2", "field": "title_display", "verdict": "accepted", "why": "exact", "invented": False},
            {"model": "gpt-5.4", "ref": "R2", "field": "dimensions", "verdict": "gap", "invented": False}]
    return {"runner": runner, "models": ["gpt-5.4"], "folio": {"prompt_version": "folio-v0.8.0"},
            "plan": [{"ref": "R1", "kind": "golden", "notice": notice_a}, {"ref": "R2", "kind": "golden", "notice": notice_b}],
            "results": {"gpt-5.4": {"R1": {"data": {"proposal": prop_a, "tools_used": []}, "sources_available": sorted(set(notice_a) | {"record"}), "image_sent": False},
                                    "R2": {"data": {"proposal": prop_b, "tools_used": []}, "sources_available": sorted(set(notice_b) | {"record"}), "image_sent": False}}},
            "rows": rows}


def selftest() -> int:
    import tempfile
    ok = fail = 0
    def check(name, cond):
        nonlocal ok, fail
        if cond: ok += 1
        else: fail += 1; print("  FAIL", name)
    tmp = tempfile.mkdtemp(prefix="judge_selftest_")
    try:
        p1, p2 = os.path.join(tmp, "a.json"), os.path.join(tmp, "a-rescored.json")
        write_json(p1, sample_run("golden-set-run-v1.1-2026-10-16")); write_json(p2, sample_run())
        items = proposals(load_runs([p1, p2]))
        check("the same answers in a run and its rescore are judged once", len(items) == 2)
        check("the rules come from the newest runner", items[0]["rules"]["title_display"]["_runner"].startswith("golden-set-run-v1.2"))
        cc = clear_cases(items[0]) + clear_cases(items[1])
        check("clear cases: exact value, invented field, sound gap, unsound gap",
              ("title_display", "faithful", "yes") in cc and ("school", "cited", "no") in cc and ("inscription", "gap_reason", "sound") in cc
              and ("dimensions", "gap_reason", "unsound") in cc)
        res, spend = run_judge(items, stub_judge, 1.0, None)
        cal = calibrate(res)
        check("the stub agrees with the rules on every clear case", cal["rate_pct"] == 100.0 and cal["clear_cases"] == len(cc))
        v = parse_verdicts('{"fields": [{"field": "school", "faithful": "no", "cited": "maybe", "gap_reason": "n/a", "failure_mode": "made_up", "why": "x"}]}', ["school", "technique"])
        check("a malformed verdict is counted, never guessed", v["school"]["cited"] == "no_verdict" and v["school"]["failure_mode"] == "other" and v["technique"]["faithful"] == "no_verdict")
        est = estimate(items, "gpt-5.4")
        check("the cost guard prices the run before the first call", est["calls"] == 2 and est["usd"] > 0)
        check("an unknown judge model is priced at the dearest listed price", "dearest" in estimate(items, "no-such-model")["price_source"])
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"judge_folio selftest: {ok} ok, {fail} failed")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
