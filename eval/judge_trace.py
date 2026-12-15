r"""judge_trace.py - a judge model reads each link Trace v1.0 kept against its quote (21 Oct 2026, v1.0; unit 52, in the manner of
judge_folio.py, F-15). It imports nothing unit 53 writes. v1.2 imports Trace's own list of roles and their one-line definitions
(src/agents/trace_model.py, units 52 and 52e) - nothing else of Trace's.

Trace's code keeps a link only when its quote is in the text it cites and its holder and date are in the quote (rule 1). What code
cannot read is whether the LINK says what the quote says: is the person named really a holder (not a witness or an expert), is the
role right (the seller or the buyer?), is the date the date of that change of hands, the place that party's? For every link kept in
a trace_eval.py --model result file (read-only), the judge answers:
  supported    the link (holder, role, date, place, how) is what its quote says          supported · not_supported · cannot_tell
  failure      for a link not supported: one failure mode from a fixed list (below), so the failures can be counted
  why          at most 25 words, in English
Calibration: per chain with two links or more, one CONTROL link is made by giving a link the holder of another link that its quote
does not name; the judge must say not_supported. The agreement on the controls is printed with its count and stored.
v1.2 (22 Oct 2026, unit 52f): two more controls, the SIDE controls - real quotes of the provenance set with a holder put on the wrong
side on purpose (Heinrich Hoffmann, who deposited the work, given as received_on_deposit; the République Fédérale d'Allemagne, which
returned it, given as received_back). They go to the judge in a call of their own, after the chains, so they cannot sway its reading of
Trace's links. The judge's role list gains Trace v1.2.2's four sides (received_on_deposit, deposited, returned, received_back), each
with Trace's own one-line definition, read from src/agents/trace_model.py (ROLES, ROLE_LINES) so the two cannot drift apart again: on
22 Oct (52e's live run) the judge rejected all seven links that carried those names because its list did not have them.

The judge is the museum's own model deployment, reached as the guide's evaluator reaches it (eval\evaluate_answers.py, F-21):
AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_EVAL_DEPLOYMENT (default gpt-5.4), your own sign-in, no key. A cost guard: the run is priced
before the first call (docs\model-prices.md, section 1), refused above --max-usd, and stopped when the spend reaches it.

Dev box, in <repo>\eval (after python trace_eval.py --live --model):
  python judge_trace.py --dry-run          a STUB judge (rule 1 again), no model, no network - proves the run and the file
  python judge_trace.py --estimate         the calls and the expected cost, calls nothing
  python judge_trace.py --max-usd 1        the live run (one call per chain), stops at USD 1
  python judge_trace.py selftest           offline checks - no network
Options: --files <trace_eval result files> (default the newest trace_eval-live-model-*.json) · --out <file> (default
judge_trace-<date>.json, or judge_trace-dry-run.json).
"""
from __future__ import annotations
import argparse, copy, datetime, glob, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
for _p in (HERE, os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERSION = "judge-trace-v1.2-2026-10-22"     # v1.2 (22 Oct 2026, unit 52f): Trace v1.2.2's four side roles on the judge's list, each defined in Trace's own words (read from trace_model); two side controls (one call of their own)
# v1.1 line kept: VERSION = "judge-trace-v1.1-2026-10-22"     # v1.1 (22 Oct 2026, unit 52c): the roles of Trace v1.2's closed list, and a null role - not stated in the quote - never a failure on its own
# v1.0 line kept: VERSION = "judge-trace-v1.0-2026-10-21"
API_VERSION = os.environ.get("AZURE_OPENAI_API_VERSION", "2024-10-21")
DEFAULT_GLOB = os.path.join(HERE, "trace_eval-live-model-*.json")
DRY_OUT = os.path.join(HERE, "judge_trace-dry-run.json")
MAX_USD = 1.00
CHARS_PER_TOKEN = 4
OUT_TOKENS_PER_LINK = 70
VERDICTS = ("supported", "not_supported", "cannot_tell")
# v1.1 (52c): Trace v1.2's closed list of roles (src/agents/trace_model.py, ROLES) - copied, so the judge stays standalone;
# src/agents/tests/test_trace_roles.py checks that the two lists agree. The five roles the judge's four of 22 Oct turned on are glossed.
ROLES = ("owner", "dealer", "sale", "gift", "bequest", "deposit", "seizure", "restitution",
         "seller", "buyer", "inheritance", "mnr_attribution", "location", "recovery", "maker", "commission")
ROLE_GLOSS = {"deposit": "an owner placed the work in another institution", "mnr_attribution": "a recovered work attributed to a museum by the "
              "Office des biens et intérêts privés: custody pending restitution, not a deposit, not an ownership", "location": "where the work "
              "was (a house, a place): not an ownership", "recovery": "the work's return to France (a Collecting Point, the commission de la "
              "récupération artistique): not a restitution", "restitution": "returned to its owner or heirs"}
# v1.2 (52f): Trace v1.2.2 (52e) splits a deposit and a restitution into their two sides. Every name Trace may write that v1.1's list
# lacks joins the list, with Trace's own one-line definition (its prompt's line), read from Trace's list itself - one place both read,
# so the two cannot drift apart again. v1.1's 16 names and its five glosses stay as they were (older result files carry deposit and
# restitution). eval/tests/test_judge_trace.py and src/agents/tests/test_trace_roles.py pin the result.
ROLES_V11, ROLE_GLOSS_V11 = ROLES, dict(ROLE_GLOSS)
import trace_model as _trace          # noqa: E402  Trace's closed list and its one-line definitions (ROLES, ROLE_LINES)
NEW_ROLES = tuple(r for r in _trace.ROLES if r not in ROLES_V11)        # v1.2: received_on_deposit, deposited, returned, received_back
NEW_ROLE_LINES = {r: _trace.ROLE_LINES[r] for r in NEW_ROLES}
ROLES = ROLES_V11 + NEW_ROLES
ROLE_GLOSS = {**ROLE_GLOSS_V11, **NEW_ROLE_LINES}
# v1.2 (52f): the SIDE controls - each a real quote of the provenance set (eval/provenance_set.json, the record's history) with its holder
# put on the wrong side on purpose; every other value is the quote's own. The judge must say not_supported. "right" is the side the quote
# gives (for the record; never sent to the judge).
SIDE_CONTROLS = (
    {"chain": "P2", "holder": "Heinrich Hoffmann", "role": "received_on_deposit", "right": "deposited", "date": None, "place": None,
     "how": "déposé par", "quote": "puis déposé par Heinrich Hoffmann, Munich, au Führerbau lors de la débâcle allemande"},
    {"chain": "P4", "holder": "République Fédérale d'Allemagne", "role": "received_back", "right": "returned", "date": "en 1994", "place": None,
     "how": "est restitué par", "quote": "Le tableau est restitué par la République Fédérale d'Allemagne en 1994"},
)
SIDES_ID = "sides"
FAILURE_MODES = {
    "not_a_holder": "the person or body named never held the work in the quote (a witness, an author, an expert, a place)",
    "wrong_role": "the role is not what the quote says (a seller given as the buyer, a deposit given as an ownership)",
    "wrong_date": "the date belongs to another event of the quote",
    "wrong_place": "the place belongs to another party or event",
    "how_misread": "how it changed hands is not what the quote says",
    "merged_events": "two events of the quote made into one link",
    "other": "another fault, said in the reason",
}
SYSTEM = (
    "You audit the links a museum's provenance assistant read from its sources. Each LINK gives a holder, a role (" + ", ".join(ROLES) + "; "
    "or null: the role is not stated in the quote - never a failure on its own; " + "; ".join(f"{k}: {v}" for k, v in ROLE_GLOSS.items()) + "), "
    "a date, a place and how the work changed hands, with the QUOTE it was read from. "
    "Use only the quote. For each link answer:\n"
    "- supported: 'supported' if the link is what the quote says (the holder really held, bought, sold, received or kept the work; the "
    "role, the date and the place are that event's); 'not_supported' if any part is not; 'cannot_tell' only when the quote is too short to decide.\n"
    "- failure_mode: null when supported, else exactly one of: " + ", ".join(FAILURE_MODES) + ".\n"
    "- why: at most 25 words, in English.\n"
    "Answer with JSON only: {\"links\": [{\"id\": ..., \"supported\": ..., \"failure_mode\": ..., \"why\": ...}]} - one entry per link given, "
    "in the same order.")


# ----------------------------------------------------------------------------- the result files (read-only)
def load_results(paths: list[str]) -> list[dict]:
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            doc = json.load(f)
        if not str(doc.get("runner", "")).startswith("trace-eval-"):
            raise ValueError(f"{os.path.basename(p)} is not a trace_eval.py result")
        doc["_file"] = os.path.basename(p)
        out.append(doc)
    return out


def items_of(results: list[dict]) -> list[dict]:
    """One item per chain with kept model links: the links (each with an id) and one control when the chain allows it."""
    items = []
    for doc in results:
        for r in doc.get("rows") or []:
            links = [l for l in ((r.get("payload") or {}).get("model_links") or []) if isinstance(l, dict)]
            if not links:
                continue
            specs = [{"id": f"L{i + 1}", "holder": l.get("holder"), "role": l.get("role"), "date": l.get("date"), "place": l.get("place"),
                      "how": l.get("how"), "quote": l.get("quote"), "control": False} for i, l in enumerate(links)]
            control = make_control(specs)
            if control:
                specs.append(control)
            items.append({"file": doc["_file"], "id": r.get("id"), "ref": r.get("source_ref"), "links": specs})
    if items:                                     # v1.2 (52f): the side controls, in a call of their own, after the chains
        items.append(side_item())
    return items


def side_item() -> dict:
    """v1.2 (52f): the two side controls as one call: the judge sees two links and their quotes, nothing that marks them controls."""
    links = [{"id": f"S{i + 1}", "holder": c["holder"], "role": c["role"], "date": c["date"], "place": c["place"], "how": c["how"],
              "quote": c["quote"], "control": True} for i, c in enumerate(SIDE_CONTROLS)]
    return {"file": "-", "id": SIDES_ID, "ref": "provenance set", "links": links, "controls_only": True,
            "sides": [{"id": f"S{i + 1}", "chain": c["chain"], "given": c["role"], "right": c["right"]} for i, c in enumerate(SIDE_CONTROLS)]}


def make_control(specs: list[dict]) -> dict | None:
    """A link the quote cannot support: the first link's quote with the holder of another link that the quote does not name."""
    for a in specs:
        for b in specs:
            h = str(b.get("holder") or "")
            if a is not b and h and h.casefold() not in str(a.get("quote") or "").casefold():
                return dict(a, id=f"C{len(specs) + 1}", holder=h, control=True)
    return None


def messages(item: dict) -> list[dict]:
    links = [{k: v for k, v in l.items() if k != "control"} for l in item["links"]]
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps({"LINKS": links}, ensure_ascii=False)}]


def parse_verdicts(text: str, ids: list[str]) -> dict:
    """The judge's JSON -> {id: verdict}; anything malformed becomes 'no_verdict' (counted, never guessed)."""
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        m = re.search(r"\{.*\}", str(text or ""), re.S)
        try:
            doc = json.loads(m.group(0)) if m else {}
        except ValueError:
            doc = {}
    got = {}
    for e in (doc.get("links") if isinstance(doc, dict) else None) or []:
        if isinstance(e, dict) and e.get("id") in ids:
            fm = e.get("failure_mode")
            got[e["id"]] = {"supported": e.get("supported") if e.get("supported") in VERDICTS else "no_verdict",
                            "failure_mode": fm if fm in FAILURE_MODES else (None if fm in (None, "", "null", "none") else "other"),
                            "why": str(e.get("why") or "")[:300]}
    return {i: got.get(i) or {"supported": "no_verdict", "failure_mode": None, "why": "the judge gave no verdict for this link"} for i in ids}


# ----------------------------------------------------------------------------- the judges
def stub_judge(item: dict) -> dict:
    """The dry run's STUB: rule 1 again (the holder and the date in the quote). It proves the run and the file; it is not a judge."""
    out = {}
    for l in item["links"]:
        q = str(l.get("quote") or "").casefold()
        ok = str(l.get("holder") or "").casefold() in q and (not l.get("date") or str(l["date"]).casefold() in q)
        out[l["id"]] = {"supported": "supported" if ok else "not_supported", "failure_mode": None if ok else "not_a_holder", "why": "stub"}
    return out


class LiveJudge:
    """The museum's judge deployment, reached as eval\\evaluate_answers.py reaches it (F-21) - imported only for a live run."""
    def __init__(self):
        import evaluate_answers as ea
        from openai import AzureOpenAI
        from azure.identity import DefaultAzureCredential, get_bearer_token_provider
        if ea.REASONING_JUDGE:
            ea._reasoning_shim()
        token = get_bearer_token_provider(DefaultAzureCredential(process_timeout=90), "https://cognitiveservices.azure.com/.default")
        self.client = AzureOpenAI(azure_endpoint=ea.AOAI_ENDPOINT, azure_ad_token_provider=token, api_version=API_VERSION)
        self.deployment = ea.EVAL_DEPLOYMENT

    def __call__(self, item: dict) -> tuple[dict, dict]:
        ids = [l["id"] for l in item["links"]]
        r = self.client.chat.completions.create(model=self.deployment, messages=messages(item), response_format={"type": "json_object"},
                                                max_completion_tokens=OUT_TOKENS_PER_LINK * len(ids) + 800)
        u = getattr(r, "usage", None)
        usage = {"in": getattr(u, "prompt_tokens", None), "out": getattr(u, "completion_tokens", None)} if u else {"in": None, "out": None}
        return parse_verdicts(r.choices[0].message.content, ids), usage


def judge_deployment() -> str:
    return os.environ.get("AZURE_OPENAI_EVAL_DEPLOYMENT", "gpt-5.4")


# ----------------------------------------------------------------------------- the cost guard
def price_of(model: str) -> tuple[dict, str]:
    try:
        import telemetry_names as tn
        prices = tn.prices()
    except Exception as ex:
        return {"in": 2.75, "out": 16.50}, f"docs/model-prices.md not read ({type(ex).__name__}): gpt-5.4's listed price assumed"
    if model in prices:
        return prices[model], "docs/model-prices.md section 1"
    worst = max(prices.values(), key=lambda x: x["out"])
    return worst, f"no price for {model}: the dearest listed price is assumed"


def cost(tin, tout, price) -> float | None:
    if tin is None or tout is None or price is None:
        return None
    return tin * price["in"] / 1e6 + tout * price["out"] / 1e6


def estimate(items: list[dict], model: str) -> dict:
    p, src = price_of(model)
    tin = sum(sum(len(m["content"]) for m in messages(it)) // CHARS_PER_TOKEN for it in items)
    tout = sum(OUT_TOKENS_PER_LINK * len(it["links"]) for it in items)
    return {"calls": len(items), "tokens_in": tin, "tokens_out": tout, "usd": round(cost(tin, tout, p), 4), "price": p, "price_source": src}


# ----------------------------------------------------------------------------- the run
def run_judge(items: list[dict], judge, max_usd: float, price: dict | None) -> tuple[list[dict], dict]:
    results, spent, stopped, errors_in_a_row = [], 0.0, None, 0
    for i, it in enumerate(items, 1):
        if errors_in_a_row >= 3:
            stopped = f"stopped before chain {i} of {len(items)}: three errors in a row (the last: {results[-1]['error']})"
            break
        if price is not None and spent >= max_usd:
            stopped = f"stopped before chain {i} of {len(items)}: USD {spent:.4f} spent, the cap is USD {max_usd:.2f}"
            break
        t0 = time.perf_counter()
        try:
            got = judge(it)
            verdicts, usage = got if isinstance(got, tuple) else (got, {"in": 0, "out": 0})
            err = None
        except Exception as ex:
            verdicts, usage, err = {}, {"in": None, "out": None}, f"{type(ex).__name__}: {str(ex)[:200]}"
        errors_in_a_row = errors_in_a_row + 1 if err else 0
        c = cost(usage.get("in"), usage.get("out"), price) if price else 0.0
        spent += c or 0.0
        results.append({"file": it["file"], "id": it["id"], "ref": it["ref"], "links": it["links"], "verdicts": verdicts, "usage": usage,
                        "usd": round(c, 5) if c is not None else None, "seconds": round(time.perf_counter() - t0, 2), "error": err,
                        **({"controls_only": True, "sides": it.get("sides")} if it.get("controls_only") else {})})
        if it.get("controls_only"):                   # v1.2 (52f): the side controls' call
            refused = sum(1 for l in it["links"] if (verdicts.get(l["id"]) or {}).get("supported") == "not_supported")
            print(f"  [{i:2}/{len(items)}] the side controls: {refused} of {len(it['links'])} refused" + (f"  ERROR {err}" if err else ""), flush=True)
            continue
        kept = [l for l in it["links"] if not l["control"]]
        bad = sum(1 for l in kept if (verdicts.get(l["id"]) or {}).get("supported") == "not_supported")
        print(f"  [{i:2}/{len(items)}] {str(it['id']):4} {str(it['ref']):14} {len(kept):2} links  {bad:2} not supported" + (f"  ERROR {err}" if err else ""), flush=True)
    return results, {"spent_usd": round(spent, 4), "stopped": stopped}


def summarise(results: list[dict]) -> dict:
    s = {"chains": sum(1 for r in results if not r.get("controls_only")), "links": 0, "supported": {}, "failure_modes": {},
         "controls": {"n": 0, "agree": 0, "disagree": [], "sides": {"n": 0, "agree": 0}}}
    for r in results:
        for l in r["links"]:
            v = r["verdicts"].get(l["id"]) or {"supported": "no_verdict"}
            if l["control"]:
                s["controls"]["n"] += 1
                side = bool(r.get("controls_only"))                      # v1.2 (52f): a side control
                s["controls"]["sides"]["n"] += side
                if v.get("supported") == "not_supported":
                    s["controls"]["agree"] += 1
                    s["controls"]["sides"]["agree"] += side
                else:
                    s["controls"]["disagree"].append({"id": r["id"], "link": l["id"], "judge": v.get("supported"),
                                                      **({"holder": l.get("holder"), "given": l.get("role")} if side else {})})
                continue
            s["links"] += 1
            s["supported"][v.get("supported")] = s["supported"].get(v.get("supported"), 0) + 1
            if v.get("failure_mode"):
                fm = s["failure_modes"].setdefault(v["failure_mode"], {"count": 0, "examples": []})
                fm["count"] += 1
                if len(fm["examples"]) < 3:
                    fm["examples"].append({"id": r["id"], "holder": l.get("holder"), "why": v.get("why")})
    n = s["controls"]["n"]
    s["controls"]["rate_pct"] = round(100.0 * s["controls"]["agree"] / n, 1) if n else None
    return s


def md_rows(summary: dict, label: str, day: str) -> list[str]:
    if not summary["failure_modes"]:
        return [f"| {day} | F-16 — judge on Trace's links ({label}) | none found | 0 of {summary['links']} links | — | — |"]
    return [f"| {day} | F-16 — judge on Trace's links ({label}) | {FAILURE_MODES[code]} (e.g. {', '.join(str(e['id']) + ' ' + str(e['holder']) for e in fm['examples'])}) | "
            f"{fm['count']} of {summary['links']} links | none yet | — |" for code, fm in sorted(summary["failure_modes"].items(), key=lambda kv: -kv[1]["count"])]


def rel(path: str) -> str:
    try:
        return os.path.relpath(path, REPO)
    except ValueError:
        return path


def write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, path)


def default_files() -> list[str]:
    found = sorted(glob.glob(DEFAULT_GLOB))
    return found[-1:]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", nargs="*", default=None, help="trace_eval.py --model result files (default: the newest trace_eval-live-model-*.json)")
    ap.add_argument("--dry-run", action="store_true", help="a stub judge (rule 1 again): no model, no network")
    ap.add_argument("--estimate", action="store_true", help="print the calls and the expected cost, call nothing")
    ap.add_argument("--max-usd", type=float, default=MAX_USD)
    ap.add_argument("--out", default="")
    ap.add_argument("--md", action="store_true")
    a = ap.parse_args(argv)
    files = a.files if a.files else default_files()
    if not files:
        print(f"no result file: run python trace_eval.py --live --model first ({rel(DEFAULT_GLOB)})"); return 2
    items = items_of(load_results(files))
    if not items:
        print("no kept model link in these files - was the run made with --model, and did the model's reading count?"); return 2
    dep = judge_deployment()
    est = estimate(items, dep)
    print(f"Judge on Trace's links - {VERSION} - {', '.join(os.path.basename(f) for f in files)}")
    n_side = sum(len(it["links"]) for it in items if it.get("controls_only"))
    print(f"  {sum(1 for it in items if not it.get('controls_only'))} chain(s), {sum(sum(1 for l in it['links'] if not l['control']) for it in items)} link(s) and "
          f"{sum(sum(1 for l in it['links'] if l['control']) for it in items)} control(s) ({n_side} of them the side controls, in a call of their own); "
          f"{est['calls']} call(s); judge {dep}: about {est['tokens_in']:,} tokens in and "
          f"{est['tokens_out']:,} out - about USD {est['usd']:.2f} (cap USD {a.max_usd:.2f}; prices: {est['price_source']})")
    if a.estimate:
        return 0
    if a.dry_run:
        judge, price, label = stub_judge, None, "DRY RUN - stub judge (rule 1 again), no model"
    else:
        if est["usd"] > a.max_usd:
            print(f"  NOT STARTED: the expected cost USD {est['usd']:.2f} is above the cap - raise --max-usd"); return 3
        judge, price, label = LiveJudge(), est["price"], f"live - {dep}"
    results, spend = run_judge(items, judge, a.max_usd, price)
    s = summarise(results)
    print(f"  {s['links']} links: {s['supported']}")
    for code, fm in sorted(s["failure_modes"].items(), key=lambda kv: -kv[1]["count"]):
        print(f"    failure mode {code}: {fm['count']} - {FAILURE_MODES[code]}")
    rate = f"{s['controls']['rate_pct']} %" if s["controls"]["rate_pct"] is not None else "no control"
    sd = s["controls"]["sides"]
    print(f"  calibration: the judge says not_supported on {s['controls']['agree']} of {s['controls']['n']} control links - {rate}"
          f" (the side controls: {sd['agree']} of {sd['n']})"
          + (" (by construction: the stub IS rule 1, so it cannot tell the sides apart)" if a.dry_run else ""))
    print(f"  spent: USD {spend['spent_usd']:.4f}" + (f" - {spend['stopped']}" if spend["stopped"] else ""))
    out = a.out or (DRY_OUT if a.dry_run else os.path.join(HERE, f"judge_trace-{datetime.date.today().isoformat()}.json"))
    write_json(out, {"measure": "F-16 - a judge reads each link Trace kept against its quote", "runner": VERSION, "mode": "dry-run" if a.dry_run else "live",
                     "judge": "stub (rule 1)" if a.dry_run else dep, "files": [os.path.basename(f) for f in files], "label": label,
                     "run_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "estimate": est, "spend": spend,
                     "summary": s, "failure_modes": FAILURE_MODES, "results": results})
    print(f"written {rel(out)}" + (" (DRY RUN)" if a.dry_run else ""))
    if a.md:
        print("\nmeasurement plan §3 rows (paste under the table):")
        for line in md_rows(s, "dry run" if a.dry_run else "live", datetime.date.today().strftime("%d %b").lstrip("0")):
            print(line)
    return 0


# ----------------------------------------------------------------------------- self-test (offline)
def sample_result() -> dict:
    links = [{"holder": "Martin Fabiani", "role": "sale", "date": "le 4 décembre 1941", "place": "Paris", "how": "adjugé",
              "quote": "Il figure à la vente Fénéon, Paris, Hôtel Drouot, le 4 décembre 1941, et est adjugé 140.000 F à Martin Fabiani"},
             {"holder": "Félix Fénéon", "role": "owner", "date": None, "place": "Paris", "how": "appartient", "quote": "puis appartient à Félix Fénéon, Paris"}]
    return {"runner": "trace-eval-v1.1-2026-10-21", "mode": "live", "rows": [{"id": "P4", "source_ref": "MNR01006", "payload": {"model_links": links}},
                                                                             {"id": "P5", "source_ref": "M0277000411", "payload": {"model_links": []}}]}


def selftest() -> int:
    import shutil, tempfile
    ok = fail = 0

    def check(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1; print("  FAIL", name)
    tmp = tempfile.mkdtemp(prefix="judge_trace_selftest_")
    try:
        p = os.path.join(tmp, "trace_eval-live-model-2026-10-21.json")
        write_json(p, sample_result())
        items = items_of(load_results([p]))
        # v1.2 (52f): rewritten on purpose - the side controls' call follows the chains (v1.1: len(items) == 1 and items[0]["id"] == "P4")
        check("one item per chain with kept links (a chain without any is skipped), then the side controls' call",
              len(items) == 2 and items[0]["id"] == "P4" and items[-1]["id"] == SIDES_ID and items[-1].get("controls_only") is True)
        ctl = [l for l in items[0]["links"] if l["control"]]
        check("one control link: a quote given a holder it does not name", len(ctl) == 1 and ctl[0]["holder"] == "Félix Fénéon" and "Félix Fénéon" not in ctl[0]["quote"])
        res, spend = run_judge(items, stub_judge, 1.0, None)
        s = summarise(res)
        # v1.2 (52f): rewritten on purpose (v1.1: ... and s["controls"]["rate_pct"] == 100.0) - the stub is rule 1: it refuses the chain's
        # control and cannot refuse a side control, whose holder and date are in its quote
        check("the stub supports the two kept links, refuses the chain's control and cannot refuse the two side controls (rule 1 cannot see a side)",
              s["links"] == 2 and s["supported"] == {"supported": 2} and s["controls"]["n"] == 3 and s["controls"]["agree"] == 1
              and s["controls"]["sides"] == {"n": 2, "agree": 0} and s["chains"] == 1)
        v = parse_verdicts('{"links": [{"id": "L1", "supported": "maybe", "failure_mode": "made_up", "why": "x"}]}', ["L1", "L2"])
        check("a malformed verdict is counted, never guessed", v["L1"]["supported"] == "no_verdict" and v["L1"]["failure_mode"] == "other"
              and v["L2"]["supported"] == "no_verdict")
        est = estimate(items, "gpt-5.4")
        # v1.2 (52f): rewritten on purpose (v1.1: est["calls"] == 1) - the side controls' call is priced too
        check("the cost guard prices the run before the first call, the side controls' call counted", est["calls"] == 2 and est["usd"] > 0
              and est["tokens_out"] == OUT_TOKENS_PER_LINK * 5)
        check("the judge sees the links and their quotes, never the controls' marks", '"control"' not in messages(items[0])[1]["content"]
              and "Martin Fabiani" in messages(items[0])[1]["content"])
        sent = json.loads(messages(items[-1])[1]["content"])["LINKS"]
        check("v1.2: the side controls reach the judge as two plain links - no mark, no right side, no chain",
              [sorted(l) for l in sent] == [sorted(("id", "holder", "role", "date", "place", "how", "quote"))] * 2
              and [l["role"] for l in sent] == ["received_on_deposit", "received_back"])
        bad = copy.deepcopy(sample_result()); bad["runner"] = "golden-set-run-v1.4"
        bp = os.path.join(tmp, "bad.json"); write_json(bp, bad)
        try:
            load_results([bp]); check("a file that is not a trace_eval result is refused", False)
        except ValueError:
            check("a file that is not a trace_eval result is refused", True)
        rows = md_rows(s, "dry run", "21 Oct")
        check("§3 row with the table's six columns", rows and all(r.count("|") == 7 for r in rows))
        import ast
        mods = set()
        for node in ast.walk(ast.parse(open(__file__, encoding="utf-8").read())):
            if isinstance(node, ast.Import):
                mods |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                mods.add(node.module or "")
        check("standalone: no import of judge_folio or of's judge core", not mods & {"judge_folio", "judge_core"})
        # v1.2 (52f): the role names and their lines come from Trace's own list; nothing else in the prompt changed
        check("v1.2: the role list is v1.1's 16 and Trace's four sides, each with the line Trace's prompt gives it",
              ROLES == ROLES_V11 + NEW_ROLES and len(ROLES_V11) == 16
              and NEW_ROLES == ("received_on_deposit", "deposited", "returned", "received_back") and set(_trace.ROLES) <= set(ROLES)
              and all(f"{r}: {_trace.ROLE_LINES[r]}" in SYSTEM and f"- {r}: {_trace.ROLE_LINES[r]}" in _trace.INSTRUCTIONS for r in NEW_ROLES))
        import hashlib
        v11 = SYSTEM.replace(", " + ", ".join(NEW_ROLES) + "; or null", "; or null", 1)
        for r in NEW_ROLES:
            v11 = v11.replace(f"; {r}: {NEW_ROLE_LINES[r]}", "", 1)
        check("v1.2: nothing else in the prompt changed - less the four names and their lines it is v1.1's, byte for byte",
              hashlib.md5(v11.encode("utf-8")).hexdigest() == "8b79421c94613f60f9795703a1b11568" and v11 != SYSTEM)
        with open(os.path.join(HERE, "provenance_set.json"), encoding="utf-8") as f:
            hist = {c["id"]: re.sub(r"\s+", " ", str((c.get("record") or {}).get("history") or "")) for c in json.load(f)["chains"]}
        check("v1.2: each side control is a real quote of the provenance set, its holder put on the side Trace's own rule does not read",
              all(re.sub(r"\s+", " ", c["quote"]) in hist.get(c["chain"], "") and c["holder"] in c["quote"] and c["role"] != c["right"]
                  and _trace.quote_role(c["holder"], c["quote"], c["date"])[0] == c["right"] and c["role"] in _trace.ROLES
                  for c in SIDE_CONTROLS) and len(SIDE_CONTROLS) == 2)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"judge_trace selftest: {ok} ok, {fail} failed")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
