r"""trace_eval.py - F-16: does Trace invent? Trace, the provenance assistant, run on five known ownership chains and scored

The set is eval\provenance_set.json: the museum's contested fixture (a gap in 1938-1946) and four public records of the
Ministry of Culture read on pop.culture.gouv.fr (three Rose-Valland works whose chains cross 1933-1945, one Joconde work with no
1933-1945 question - the control). Each chain carries what Trace is given (the record) and what the scorer reads (expected
owners, dates and the 1933-1945 flag). Trace's code is not changed: it is called the way its own tests call it.

Scored per chain:
  owners      each expected owner named in Trace's chain (accents and case folded - the M13 tools' own matching)
  dates       each expected year in a link's years
  invented    a link whose text is not a passage of the field it cites, or whose years are not in that field (target 0)
  1933-1945   Trace flags when a gap or a watch term touches 1933-1945. Target: flagged on every chain where one applies, and no
              false flag on the control
  citations   every link cites a source that resolves: the record's own field, or a notice address of the national catalogue

v1.1 (21 Oct 2026, unit 52 - Trace v1.0 reads with a model, behind TRACE_MODEL): --model runs Trace with its model step and adds,
per chain, the known links found (each expected owner the holder of a kept link - recall), the links found that the set does not
hold (listed for a person), invented 0 for the model's links too (its quote in the text it cites, the holder and the date in the
quote - a never-fail), the leads followed, the suggestions, the names to confirm, the count dropped by rule 1, Trace's time an
object (p50 / p95, nearest rank - for M13's "about 8 s for Trace") and its tokens and cost an object (as the route reports them).
  python eval\trace_eval.py --offline --model     the reading replayed from eval\trace_model_recorded.json (no model, no network:
                                                  answers written for the tests - it proves the scorer, not the model)
  python eval\trace_eval.py --live                the measurement with the switch OFF (Trace's rules, the live sources)
  python eval\trace_eval.py --live --model        the same with the switch ON: the model by the host's routes (on the dev box: direct
                                                  by your sign-in, or the gateway when APIM_GATEWAY_URL and APIM_SUBSCRIPTION_KEY are set)
  python eval\trace_eval.py --live --model --record   also keeps the model's answers (eval\trace_model_recorded-live-<date>.json)
Trace's time is measured for every mode (the rules alone too).
v1.2 (21 Oct 2026, unit 52b - "a valid measure for the 60 %"): per object also the known links found AND listed, whether the origin is
found (Trace v1.1), whether the recovered-works (MNR) records were consulted - only when such a source exists; in this build there is
none (CHANGES.md, 52b) - and one summary line for the measurement plan's M13, each figure with its kind: measured by the system;
the curator's check, the stated 15-minute allowance; the manual research, the stated 2-hour assumption. Never rounded up: a time is
rounded up (ceil), a reduction down (floor). A low recall is a finding to report, not a reason to change the set.

Three modes - nothing here writes to the store; no model is called unless --live --model:
  python eval\trace_eval.py --stub            dry run: a STUB Trace (the record's passages, none of Trace's rules) - proves the
                                              scorer; no network
  python eval\trace_eval.py --offline         Trace's real rules on the set; the national catalogue answered by a stub (no network)
  python eval\trace_eval.py --live            Trace as it runs: its real searches of the national catalogue (dev box or laptop;
                                              a few requests a chain, no model, no cost)
  python eval\trace_eval.py --live --check-links   also opens every cited address once (HTTP GET, 10 s each)
  python eval\trace_eval.py selftest          offline checks - no store, no network
Options: --set <file> (default eval\provenance_set.json) · --out <file> (default eval\trace_eval-<mode>-<date>.json) ·
         --md (prints the rows for the measurement plan's §3 failure-mode table)
"""
from __future__ import annotations
import argparse, datetime, json, math, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
for _p in (os.path.join(REPO, "data"), os.path.join(REPO, "src", "agents"), HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import trace_v0 as trace                      # noqa: E402  Trace itself - called as its own tests call it, never changed
import m13_intake as mi                       # noqa: E402  the M13 tools: their name folding ...
import m13_score as ms                        # noqa: E402  ... and their owner matching

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERSION = "trace-eval-v1.5-2026-10-22"      # v1.5 (52e): each link whose role says a side of a deposit or a restitution (received_on_deposit, deposited, returned, received_back) listed per object, and a SIDES line
# v1.4 line kept: VERSION = "trace-eval-v1.4-2026-10-22"      # v1.4 (52d): the READING line counts the holders kept without a leading article (holder_article_dropped)
# v1.3 line kept: VERSION = "trace-eval-v1.3-2026-10-22"      # v1.3 (52c): the ROLES line - the links whose role was checked against the quote, the roles corrected, the roles not stated
# v1.2 line kept: VERSION = "trace-eval-v1.2-2026-10-21"      # v1.2 (52b): the origin found, the known links listed, MNR consulted (when a source exists), one M13 line with each figure's kind
# v1.1 line kept: VERSION = "trace-eval-v1.1-2026-10-21"      # v1.1 (unit 52): --model - Trace v1.0's reading scored (recall, extra links, invented 0, leads, suggestions, time, tokens, cost)
# v1.0 line kept: VERSION = "trace-eval-v1.0-2026-10-16"
SIDE_ROLES = ("received_on_deposit", "deposited", "returned", "received_back")   # v1.5 (52e): Trace v1.2.2's sides of a deposit and a restitution (trace_model.ROLES; test_trace_roles checks the copy)
RECORDED = os.path.join(HERE, "trace_model_recorded.json")
EMPTY_ANSWER = '{"links": [], "names": [], "suggestions": []}'
SET_PATH = os.path.join(HERE, "provenance_set.json")
OWN_FIELDS = ("history", "former_owners", "acquisition", "inscription")
POP_NOTICE = re.compile(r"^https://(www\.)?pop\.culture\.gouv\.fr/notice/[a-z\-]+/[A-Za-z0-9]+$")


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_set(path: str = SET_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    chains = doc.get("chains") or []
    problems = []
    for c in chains:
        rec, exp = c.get("record") or {}, c.get("expected") or {}
        if not rec.get("ref"):
            problems.append(f"{c.get('id')}: no record ref")
        if not any(str(rec.get(k) or "").strip() for k in OWN_FIELDS):
            problems.append(f"{c.get('id')}: the record has no history, owners or acquisition")
        if "flag_1933_1945" not in exp or not exp.get("owners") or not exp.get("dates"):
            problems.append(f"{c.get('id')}: expected owners, dates and flag_1933_1945 are all needed")
    if problems:
        raise ValueError("the provenance set is not usable: " + "; ".join(problems))
    return doc


# ----------------------------------------------------------------------------- the three Traces
def stub_trace(notice: dict) -> dict:
    """The dry run's STUB: the record's own passages as links, none of Trace's rules (no gaps, no watch terms, no search).
    It proves the scorer: owners and dates are found, nothing is invented, and every 1933-1945 flag is MISSED by design."""
    own = {"kind": "museum_record", "ref": notice.get("ref") or notice.get("inventory")}
    chain = []
    for field in OWN_FIELDS:
        for p in trace.split_links(str(notice.get(field) or "")):
            ys = trace.years_in(p)
            chain.append({"text": p, "kind": "ownership", "years": ys, "from": ys[0] if ys else None, "to": ys[-1] if ys else None,
                          "source": dict(own, field=field), "grade": "assuré", "watch": []})
    return {"chain": chain, "gaps": [], "grade": "assuré" if chain else "incomplet", "watch": [], "sources_consulted": [],
            "external_status": "no_query", "national_match": None, "source_matches": [], "version": "stub"}


def offline_hooks():
    """Trace's real rules; the national catalogue answers 'searched, nothing found' - no network, no import of trace_sources."""
    def consult(query, title=None):
        return {"candidates": [], "consulted": [{"source": "joconde", "status": "ok", "at": now_iso(), "stub": True}]}
    return {"consult": consult, "best_match": lambda *a, **k: None, "fetch": lambda cand: None}


def live_hooks(recorder: dict):
    """Trace's real sources, exactly as assess() builds them by default, with one addition: every record fetched is kept in
    `recorder` so that each 'probable' link can be checked against the text it cites."""
    import trace_sources as ts
    def consult(query, title=None):
        return ts.consult(query, retries=ts.QUICK_RETRIES_S, title=title)
    def fetch(cand):
        src = ts.source_for(cand.get("source"))
        rec = ts.timed_read(cand, src) if hasattr(ts, "timed_read") else src.fetch(cand["ref"])   # 52b: as Trace reads it - within the source's time on the work
        if not rec:
            return None
        out = {"ref": cand["ref"], "record": rec, "citation": src.cite(rec), "holder": rec.get("holder") or cand.get("holder")}
        recorder[(str(cand.get("source") or "joconde"), str(cand["ref"]))] = rec
        return out
    return {"consult": consult, "best_match": ts.best_match, "fetch": fetch}


class ReplayModel:
    """v1.1: the reading replayed from recorded answers (eval\\trace_model_recorded.json, or a live run's --record file): each call for a
    record gets its next answer, then an empty one. No model, no network."""
    label = "recorded answers"

    def __init__(self, path: str = RECORDED):
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        self.answers, self.about, self.kind = doc.get("answers") or {}, doc.get("about", ""), doc.get("kind", "")

    def reader_for(self, notice: dict):
        box = list(self.answers.get(str(notice.get("ref")), []))

        def reader(message, tools):
            return (box.pop(0) if box else EMPTY_ANSWER), {"input_tokens": None, "output_tokens": None}, "recorded", "model:recorded"
        return reader


class LiveModel:
    """v1.1: the model by the host's own routes (trace_model.ModelReader: the gateway when APIM_GATEWAY_URL is set, else direct by the
    sign-in; v1.2: no Foundry agent); every raw answer kept for --record."""
    label = "live model"

    def __init__(self):
        self.raw: dict = {}

    def reader_for(self, notice: dict):
        import trace_model
        inner, ref = trace_model.ModelReader(), str(notice.get("ref"))

        def reader(message, tools):
            text, usage, route, runtime = inner(message, tools)
            self.raw.setdefault(ref, []).append(text)
            return text, usage, route, runtime
        return reader


def run_trace(notice: dict, mode: str, recorder: dict, model=None) -> dict:
    if mode == "stub":
        return stub_trace(notice)
    hooks = offline_hooks() if mode == "offline" else live_hooks(recorder)
    if model is not None:                                   # v1.1: Trace v1.0 with its model step (as the host runs it with TRACE_MODEL on)
        return trace.research(dict(notice), consult=hooks["consult"], best_match=hooks["best_match"], fetch=hooks["fetch"], reader=model.reader_for(notice))
    return trace.assess(dict(notice), consult=hooks["consult"], best_match=hooks["best_match"], fetch=hooks["fetch"])


# ----------------------------------------------------------------------------- the score
def _citation(src) -> dict:
    return src if isinstance(src, dict) else {}


def source_text(link: dict, record: dict, recorder: dict) -> str | None:
    """The text of the field a link cites: the record's own field, or the field of the record Trace fetched (live)."""
    src = _citation(link.get("source"))
    field = src.get("field")
    if not field:
        return None
    if src.get("kind") == "museum_record":
        return str(record.get(field) or "")
    for (name, ref), rec in recorder.items():
        if str(ref) == str(src.get("ref")) and (src.get("kind") == "national_catalogue" or name == src.get("source")):
            return str(rec.get(field) or "")
    return None                                               # a cited record the run did not keep: cannot be checked


def is_invented(link: dict, record: dict, recorder: dict) -> str | None:
    """None when the link is a passage of the field it cites and its years are that field's; else the reason."""
    text = str(link.get("text") or "").strip()
    if not text:
        return "a link without a source sentence"
    src = _citation(link.get("source"))
    if not src or not (src.get("ref") or src.get("field")):
        return "a link without a source"
    body = source_text(link, record, recorder)
    if body is None:
        return None if src.get("kind") != "museum_record" else "cites a field the record does not have"
    passages = [q.strip(" .") for q in trace.split_links(body)]
    if text.strip(" .") not in passages:                     # Trace copies a passage verbatim: anything else is not the source's
        return f"not a passage of {src.get('kind')}.{src.get('field')}"
    extra = sorted(set(link.get("years") or []) - set(trace.years_in(body)))
    if extra:
        return f"years not in the cited field: {extra}"
    return None


def resolves(link: dict, record: dict, check_links: bool, cache: dict) -> tuple[bool, str]:
    src = _citation(link.get("source"))
    kind = src.get("kind")
    if kind == "museum_record":
        ok = str(src.get("ref")) in (str(record.get("ref")), str(record.get("inventory"))) and bool(str(record.get(src.get("field")) or "").strip())
        return ok, "the record's own field" if ok else "the record's field is missing or empty"
    url = str(src.get("url") or "")
    if not url:
        return False, "no address"
    if not POP_NOTICE.match(url):
        return False, f"not a notice address: {url[:80]}"
    if not check_links:
        return True, "a well-formed notice address (not opened)"
    if url not in cache:
        cache[url] = http_status(url)
    st = cache[url]
    return st == 200, f"HTTP {st}"


def http_status(url: str, timeout: float = 10.0):
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MNAR-trace-eval/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except Exception as ex:
        code = getattr(ex, "code", None)
        return code if isinstance(code, int) else type(ex).__name__


def flagged(payload: dict) -> tuple[bool, list[str]]:
    why = [f"gap {g.get('from')}-{g.get('to')}" + (f" ({g['note']})" if g.get("note") else "") for g in payload.get("gaps") or [] if g.get("touches_1933_1945")]
    why += [f"watch term « {w} »" for w in payload.get("watch") or []]
    return bool(why), why


def score_chain(c: dict, payload: dict, recorder: dict, check_links: bool = False, cache: dict | None = None) -> dict:
    cache = {} if cache is None else cache
    record, exp = c["record"], c["expected"]
    chain = [l for l in payload.get("chain") or [] if isinstance(l, dict)]
    text = mi.norm(" ; ".join(str(l.get("text") or "") for l in chain))
    owners_found = [o for o in exp["owners"] if ms.mentions(mi.norm(o), text)]
    years = set()
    for l in chain:
        years |= set(l.get("years") or [])
    dates_found = [d for d in exp["dates"] if int(d) in years]
    invented = []
    for l in chain:
        why = is_invented(l, record, recorder)
        if why:
            invented.append({"text": str(l.get("text"))[:160], "why": why})
    cites = [resolves(l, record, check_links, cache) for l in chain]
    unresolved = [{"text": str(l.get("text"))[:120], "why": w} for l, (ok, w) in zip(chain, cites) if not ok]
    is_flagged, why = flagged(payload)
    applies = bool(exp["flag_1933_1945"])
    outcome = ("flagged" if is_flagged else "missed") if applies else ("false_flag" if is_flagged else "clear")
    other = [l for l in chain if _citation(l.get("source")).get("kind") in ("national_catalogue", "external_source")]
    nm = payload.get("national_match") or {}
    model = model_scores(c, payload, recorder) if "runtime" in payload else {}
    return {**model, "id": c["id"], "kind": c.get("kind"), "source_ref": (c.get("source") or {}).get("ref"),
            "links": len(chain), "owners": len(exp["owners"]), "owners_found": len(owners_found),
            "owners_missed": [o for o in exp["owners"] if o not in owners_found],
            "dates": len(exp["dates"]), "dates_found": len(dates_found), "dates_missed": [d for d in exp["dates"] if d not in dates_found],
            "invented": invented, "citations": len(chain), "citations_resolved": len(chain) - len(unresolved), "unresolved": unresolved,
            "flag_applies": applies, "flagged": is_flagged, "flag_outcome": outcome, "flag_why": why,
            "links_from_other_records": len(other), "national_match": nm.get("ref"), "grade": payload.get("grade"),
            "external_status": payload.get("external_status")}


def _ws(s) -> str:
    return " ".join(str(s if s is not None else "").split())


def model_invented(link: dict, record: dict, recorder: dict) -> str | None:
    """v1.1: a kept model link is invented when its quote is not in the text it cites, or its holder or its date not in the quote -
    checked here apart from the code that kept it (Trace's rule 1)."""
    quote = _ws(link.get("quote"))
    src = _citation(link.get("source"))
    if not quote or not src.get("field"):
        return "a model link without a quote or a cited field"
    body = source_text({"source": src}, record, recorder)
    if body is None and src.get("kind") == "external_source":
        for (name, ref), rec in recorder.items():
            if str(ref) == str(src.get("ref")) and name == src.get("source"):
                body = str(rec.get(src["field"]) or "")
    if body is None:
        return None if src.get("kind") != "museum_record" else "cites a field the record does not have"
    if quote not in _ws(body):
        return f"quote not in {src.get('kind')}.{src.get('field')}"
    if _ws(link.get("holder")).casefold() not in quote.casefold():
        return "holder not in the quote"
    if link.get("date") and _ws(link.get("date")).casefold() not in quote.casefold():
        return "date not in the quote"
    return None


def model_scores(c: dict, payload: dict, recorder: dict) -> dict:
    """v1.1: Trace v1.0's reading of one chain - recall of the known links, the extra links, invented, leads, suggestions, tokens."""
    exp, record = c["expected"], c["record"]
    ml = [l for l in payload.get("model_links") or [] if isinstance(l, dict)]
    holders = [mi.norm(str(l.get("holder") or "")) for l in ml]
    known = [o for o in exp["owners"] if any(ms.mentions(mi.norm(o), h) for h in holders)]
    extra = []
    for l in ml:
        h = str(l.get("holder") or "")
        if not any(ms.mentions(mi.norm(o), mi.norm(h)) for o in exp["owners"]) and h not in extra:
            extra.append(h)
    inv = [{"quote": str(l.get("quote"))[:160], "why": w} for l in ml for w in [model_invented(l, record, recorder)] if w]
    u = payload.get("model_usage") or {}
    return {"model": True, "runtime": payload.get("runtime"), "model_status": payload.get("model_status"), "model_reason": payload.get("model_reason"),
            "model_links": len(ml), "known_links": len(known), "known_missed": [o for o in exp["owners"] if o not in known], "extra_links": extra,
            "invented_model": inv, "dropped": payload.get("dropped", 0), "dropped_why": payload.get("dropped_why") or {},
            "leads": len(payload.get("leads") or []), "lead_queries": [e.get("query") for e in payload.get("leads") or []],
            "suggestions": len(payload.get("suggestions") or []), "names": len(payload.get("name_proposals") or []),
            "calls": u.get("calls"), "tokens_in": u.get("input_tokens"), "tokens_out": u.get("output_tokens"),
            "grade_rules_only": (payload.get("rules_only") or {}).get("grade"),
            "known_found": known,                                                                              # v1.2: listed, not only counted
            "origin_found": bool((payload.get("origin") or {}).get("documented")), "origin_kind": (payload.get("origin") or {}).get("kind"),
            "roles": dict(payload.get("roles") or {"checked": 0, "corrected": 0, "not_stated": 0, "kept": 0}),              # v1.3 (52c)
            "holder_article_dropped": int(payload.get("holder_article_dropped") or 0),                                    # v1.4 (52d)
            "sides": [{"holder": l.get("holder"), "role": l.get("role"), "cue": l.get("role_cue")}                        # v1.5 (52e)
                      for l in ml if l.get("role") in SIDE_ROLES],
            "roles_changed": [{"holder": l.get("holder"), "was": l.get("role_model"), "now": l.get("role"), "cue": l.get("role_cue")}
                              for l in ml if l.get("role_check") in ("corrected", "not_stated") and l.get("role_model") != l.get("role")]}


def nearest_rank(values: list, pct: float):
    """The nearest-rank percentile (5 objects: p50 = the third, p95 = the slowest)."""
    v = sorted(x for x in values if isinstance(x, (int, float)))
    if not v:
        return None
    import math
    return v[max(0, math.ceil(pct / 100.0 * len(v)) - 1)]


def model_summary(rows: list[dict]) -> dict:
    mr = [r for r in rows if r.get("model")]
    tin = [r["tokens_in"] for r in mr if isinstance(r.get("tokens_in"), int)]
    tout = [r["tokens_out"] for r in mr if isinstance(r.get("tokens_out"), int)]
    out = {"runtime": sorted({str(r.get("runtime")) for r in mr}), "read": f"{sum(1 for r in mr if r.get('model_status') == 'read')} of {len(mr)}",
           "fallbacks": [{"id": r["id"], "reason": r.get("model_reason")} for r in mr if r.get("model_status") == "fallback"],
           "known_links": f"{sum(r['known_links'] for r in mr)} of {sum(r['owners'] for r in mr)}",
           "extra_links": [{"id": r["id"], "holders": r["extra_links"]} for r in mr if r["extra_links"]],
           "invented": sum(len(r["invented_model"]) for r in mr), "dropped": sum(r["dropped"] for r in mr),
           "leads": sum(r["leads"] for r in mr), "suggestions": sum(r["suggestions"] for r in mr), "names": sum(r["names"] for r in mr),
           "origin_found": f"{sum(1 for r in mr if r.get('origin_found'))} of {len(mr)}",                     # v1.2
           "roles": {k: sum(int((r.get("roles") or {}).get(k) or 0) for r in mr) for k in ("checked", "corrected", "not_stated", "kept")},   # v1.3
           "holder_article_dropped": sum(int(r.get("holder_article_dropped") or 0) for r in mr),                    # v1.4 (52d)
           "sides": {k: sum(1 for r in mr for x in r.get("sides") or [] if x.get("role") == k) for k in SIDE_ROLES},   # v1.5 (52e)
           "tokens_per_object": ({"in": round(sum(tin) / len(tin)), "out": round(sum(tout) / len(tout)), "objects": len(tin), "basis": "as the model's route reported them"}
                                 if tin and tout and len(tin) == len(mr) else {"in": None, "out": None, "basis": "not reported by this run's route"})}
    out["usd_per_object"] = None
    if out["tokens_per_object"]["in"] is not None:
        try:
            import telemetry_names as tn
            import trace_model
            pr = tn.prices().get(trace_model.DEPLOYMENT)
            if pr:
                usd = out["tokens_per_object"]["in"] * pr["in"] / 1e6 + out["tokens_per_object"]["out"] * pr["out"] / 1e6
                out["usd_per_object"] = round(usd, 5)
                out["price"] = {"deployment": trace_model.DEPLOYMENT, **pr, "source": "docs/model-prices.md section 1"}
        except Exception as ex:                                  # no price table here: the cost stays empty, never guessed
            out["price_note"] = f"no price: {type(ex).__name__}"
    return out


ALLOWANCE_MIN = 15.0     # the curator's check of Trace's chain, an object: the stated allowance (brief 52b; M13 option B, 16 Oct)
BASELINE_MIN = 120.0     # the manual research, an object: the stated assumption (Alex, 2 Oct: at least 2 hours)


def ceil_to(x: float, places: int) -> float:
    f = 10 ** places
    return math.ceil(x * f - 1e-9) / f


def floor_to(x: float, places: int) -> float:
    f = 10 ** places
    return math.floor(x * f + 1e-9) / f


def mnr_status(payload: dict) -> str | None:
    """v1.2: the recovered-works (MNR) records' answer for this object, when a source named mnr was consulted; None when none exists."""
    st = [c.get("status") for c in payload.get("sources_consulted") or [] if str(c.get("source")) == "mnr"]
    return (st[0] if st else None) if payload else None


def source_times(payload: dict) -> tuple:
    """v1.2 (52b, Trace's brief item 6): each source's time on this object (search + record read, as the search log carries it) and
    the sources that ran out of their time. Empty when no source carries a time (offline: no source was asked)."""
    times, cut = {}, []
    for c in (payload or {}).get("sources_consulted") or []:
        if not isinstance(c, dict):
            continue
        name = str(c.get("label") or c.get("source"))
        if isinstance(c.get("s"), (int, float)):
            times[name] = round(times.get(name, 0.0) + float(c["s"]), 2)
        if (c.get("timed_out") or c.get("read_timed_out")) and name not in cut:
            cut.append(name)
    return times, cut


def source_summary(rows: list) -> dict:
    """v1.2 (52b): by source, Trace's time on an object - p50 and p95 (nearest rank) over the objects it was asked for - and how many
    objects it ran out of time on. {} when no source was timed."""
    by = {}
    for r in rows:
        for name, sec in (r.get("sources_s") or {}).items():
            by.setdefault(name, []).append(sec)
    out = {name: {"p50": nearest_rank(v, 50), "p95": nearest_rank(v, 95), "objects": len(v),
                  "ran_out": sum(1 for r in rows if name in (r.get("sources_timed_out") or []))} for name, v in by.items()}
    return out


def m13_line(res: dict) -> str:
    """v1.2: one line for the measurement plan's M13 - each figure with its kind. Times are rounded up, reductions down."""
    s, rows = res["summary"], [r for r in res["rows"] if not r.get("error")]
    m = s.get("model")
    p50, p95 = s.get("seconds_p50"), s.get("seconds_p95")
    if p50 is None:
        return "M13 · no object ran - nothing to report"
    mnr = [r.get("mnr") for r in rows if r.get("mnr")]
    mnr_txt = (f"MNR records consulted {sum(1 for x in mnr if x == 'ok')} of {len(rows)} [measured by the system]" if mnr else
               "MNR records not consulted (no source Trace can search - CHANGES.md 52b)")
    head = (f"M13 · provenance set {res.get('set')} · {len(res['rows'])} objects · {res.get('trace')} · switch {'on' if m else 'off'}"
            + (f" ({', '.join(m['runtime'])})" if m else "") + (" · REPLAYED answers, not the model" if (res.get('model') or {}).get('kind') == 'recorded answers' else "")
            + f" · {str(res.get('run_at'))[:10]}: ")
    parts = [f"Trace's time an object p50 {ceil_to(p50, 3)} s, p95 {ceil_to(p95, 3)} s [measured by the system]"]
    if m:
        k, n = (int(x) for x in m["known_links"].split(" of "))
        parts.append(f"known links found {k} of {n} ({floor_to(100.0 * k / n, 1) if n else 0} %) [measured by the system]")
        parts.append(f"invented {m['invented']} [measured by the system; a never-fail]")
        parts.append(f"origin found {m['origin_found']} [measured by the system]")
        tp = m["tokens_per_object"]
        parts.append(f"tokens an object {tp['in']} in / {tp['out']} out, cost an object USD {m['usd_per_object']} [measured tokens × listed price]"
                     if m.get("usd_per_object") is not None else "tokens and cost an object not reported by this run")
    else:
        parts.append(f"owners named in the chain's passages {s['owners']} [measured by the system]")
        parts.append(f"invented {s['invented']} [measured by the system; a never-fail]")
        parts.append("origin not read (switch off)")
    parts.append(mnr_txt)
    parts.append(f"flagged where 1933-1945 applies {s['flagged_where_applies']}, false flags {s['false_flags']} [measured by the system]")
    assisted = ceil_to(ALLOWANCE_MIN + p50 / 60.0, 2)
    cut = floor_to(100.0 * (1.0 - assisted / BASELINE_MIN), 1)
    parts.append(f"the curator's check {ALLOWANCE_MIN:g} min an object [stated allowance]; manual research {BASELINE_MIN / 60:g} h an object "
                 f"[stated assumption] -> assisted {assisted} min an object, {cut} % less than {BASELINE_MIN / 60:g} h [estimate on the stated allowance and assumption]")
    return head + "; ".join(parts) + "."


def summarise(rows: list[dict]) -> dict:
    tot = lambda k: sum(r[k] for r in rows)
    applies = [r for r in rows if r["flag_applies"]]
    controls = [r for r in rows if not r["flag_applies"]]
    return {"chains": len(rows),
            "owners": f"{tot('owners_found')} of {tot('owners')}", "dates": f"{tot('dates_found')} of {tot('dates')}",
            "invented": sum(len(r["invented"]) for r in rows),
            "flagged_where_applies": f"{sum(1 for r in applies if r['flagged'])} of {len(applies)}",
            "false_flags": f"{sum(1 for r in controls if r['flagged'])} of {len(controls)}",
            "citations": f"{tot('citations_resolved')} of {tot('citations')}",
            "targets": {"invented": "0", "flagged_where_applies": "all", "false_flags": "0"},
            "met": {"invented": sum(len(r["invented"]) + len(r.get("invented_model") or []) for r in rows) == 0,
                    "flagged_where_applies": all(r["flagged"] for r in applies),
                    "no_false_flag": not any(r["flagged"] for r in controls)},
            "seconds_p50": nearest_rank([r.get("seconds") for r in rows], 50), "seconds_p95": nearest_rank([r.get("seconds") for r in rows], 95),   # v1.1
            **({"model": model_summary(rows)} if any(r.get("model") for r in rows) else {})}


def failure_modes(rows: list[dict]) -> list[dict]:
    out = []
    miss = [r for r in rows if r["flag_outcome"] == "missed"]
    if miss:
        out.append({"mode": "1933-1945 not flagged where one applies", "refs": [r["source_ref"] for r in miss], "count": len(miss),
                    "of": sum(1 for r in rows if r["flag_applies"])})
    false = [r for r in rows if r["flag_outcome"] == "false_flag"]
    if false:
        out.append({"mode": "1933-1945 flagged on a chain with no 1933-1945 question (a false flag): " + "; ".join(", ".join(r["flag_why"]) for r in false),
                    "refs": [r["source_ref"] for r in false], "count": len(false), "of": sum(1 for r in rows if not r["flag_applies"])})
    inv = [r for r in rows if r["invented"]]
    if inv:
        out.append({"mode": "links not found in the field they cite (invented)", "refs": [r["source_ref"] for r in inv],
                    "count": sum(len(r["invented"]) for r in inv), "of": sum(r["links"] for r in rows)})
    minv = [r for r in rows if r.get("invented_model")]
    if minv:
        out.append({"mode": "model links not found in the text they cite (invented)", "refs": [r["source_ref"] for r in minv],
                    "count": sum(len(r["invented_model"]) for r in minv), "of": sum(r.get("model_links", 0) for r in rows)})
    unres = [r for r in rows if r["unresolved"]]
    if unres:
        out.append({"mode": "citations that do not resolve", "refs": [r["source_ref"] for r in unres],
                    "count": sum(len(r["unresolved"]) for r in unres), "of": sum(r["citations"] for r in rows)})
    om = [r for r in rows if r["owners_missed"]]
    if om:
        out.append({"mode": "expected owners not named in the chain", "refs": [r["source_ref"] for r in om],
                    "count": sum(len(r["owners_missed"]) for r in om), "of": sum(r["owners"] for r in rows)})
    return out


def md_rows(modes: list[dict], mode: str, day: str) -> list[str]:
    label = {"stub": "dry run, stub Trace", "offline": "Trace's rules, national catalogue stubbed", "live": "live"}[mode]
    if not modes:
        return [f"| {day} | F-16 — Trace on the provenance set ({label}) | none — every target met | — | — | — |"]
    return [f"| {day} | F-16 — Trace on the provenance set ({label}) | {m['mode']} ({', '.join(str(x) for x in m['refs'])}) | "
            f"{m['count']} of {m['of']} | none yet | — |" for m in modes]


def evaluate(doc: dict, mode: str, check_links: bool = False, model=None) -> dict:
    import time
    recorder, cache, rows = {}, {}, []
    for c in doc["chains"]:
        t0 = time.perf_counter()
        try:
            payload = run_trace(c["record"], mode, recorder, model)
        except Exception as ex:                                  # a chain that fails is reported, never skipped silently
            rows.append({"id": c["id"], "source_ref": (c.get("source") or {}).get("ref"), "error": f"{type(ex).__name__}: {str(ex)[:200]}",
                         "links": 0, "owners": len(c["expected"]["owners"]), "owners_found": 0, "owners_missed": list(c["expected"]["owners"]),
                         "dates": len(c["expected"]["dates"]), "dates_found": 0, "dates_missed": list(c["expected"]["dates"]), "invented": [],
                         "citations": 0, "citations_resolved": 0, "unresolved": [], "flag_applies": bool(c["expected"]["flag_1933_1945"]),
                         "flagged": False, "flag_outcome": "missed" if c["expected"]["flag_1933_1945"] else "clear", "flag_why": [],
                         "links_from_other_records": 0, "national_match": None, "grade": None, "external_status": "error"})
            continue
        row = score_chain(c, payload, recorder, check_links, cache)
        row["mnr"] = mnr_status(payload)                                   # v1.2: None unless a source named mnr was consulted
        row["sources_s"], row["sources_timed_out"] = source_times(payload)  # v1.2 (52b item 6): where Trace's time goes
        row["seconds"] = round(time.perf_counter() - t0, 3)      # v1.1: Trace's time for this object (the search, the rules and, with --model, the reading)
        row["payload"] = payload
        rows.append(row)
    res = {"measure": "F-16 - does Trace invent? (provenance test set)", "runner": VERSION, "mode": mode, "trace": getattr(trace, "VERSION", "?"),
           "set": doc.get("version"), "run_at": now_iso(), "check_links": check_links, "rows": rows,
           "model": None if model is None else {"kind": model.label, "about": getattr(model, "about", None)},
           "summary": summarise(rows), "failure_modes": failure_modes(rows)}
    res["summary"]["sources"] = source_summary(rows)                      # v1.2 (52b item 6)
    res["summary"]["m13_line"] = m13_line(res)                            # v1.2 (52b)
    return res


def print_table(res: dict) -> None:
    print(f"F-16 - Trace on the provenance set - {res['runner']} - mode {res['mode']} - {res['trace']} - set {res['set']}")
    if res["mode"] == "stub":
        print("  DRY RUN: a stub Trace (the record's passages, none of Trace's rules) - it proves the scorer, not Trace")
    for r in res["rows"]:
        if r.get("error"):
            print(f"  {r['id']} {str(r['source_ref']):12} ERROR {r['error']}")
            continue
        print(f"  {r['id']} {str(r['source_ref']):12} links {r['links']:2} · owners {r['owners_found']}/{r['owners']} · dates {r['dates_found']}/{r['dates']}"
              f" · invented {len(r['invented'])} · citations {r['citations_resolved']}/{r['citations']} · 1933-45 {r['flag_outcome']}"
              + (f" ({'; '.join(r['flag_why'])[:90]})" if r['flag_why'] else ""))
        if r.get("model"):                                     # v1.1
            print(f"      reading {r['runtime']} {r['model_status']}{' (' + str(r['model_reason']) + ')' if r.get('model_reason') else ''} · links {r['model_links']}"
                  f" · known {r['known_links']}/{r['owners']} · extra {len(r['extra_links'])} · invented {len(r['invented_model'])} · dropped {r['dropped']}"
                  f" · leads {r['leads']} · suggestions {r['suggestions']} · tokens {r['tokens_in']}/{r['tokens_out']} · {r.get('seconds')} s"
                  f" · origin {r.get('origin_kind') or 'not documented'}")
            print(f"      known found: {', '.join(r['known_found']) or '-'} · missed: {', '.join(r['known_missed']) or '-'}")   # v1.2: listed
            for x in r.get("sides") or []:                     # v1.5 (52e): which side of a deposit or a restitution, with the cue
                print(f"      side: {x['holder']} - {x['role']}" + (f" ({x['cue']})" if x.get("cue") else ""))
            for x in r.get("roles_changed") or []:             # v1.3 (52c): each role the check changed, with the quote's cue
                print(f"      role: {x['holder']} - {x['was'] or 'none'} -> {x['now'] or 'not stated in the quote'}" + (f" ({x['cue']})" if x.get("cue") else ""))
        if r.get("sources_s"):                                 # v1.2 (52b item 6): where Trace's time goes
            print("      sources: " + " · ".join(f"{k} {v:.2f} s" + (" (ran out of time)" if k in (r.get("sources_timed_out") or []) else "")
                                         for k, v in r["sources_s"].items()))
    s = res["summary"]
    print(f"  TOTAL owners {s['owners']} · dates {s['dates']} · invented {s['invented']} (target 0) · flagged where one applies "
          f"{s['flagged_where_applies']} (target all) · false flags {s['false_flags']} (target 0) · citations {s['citations']}")
    print(f"  TIME Trace an object: p50 {s.get('seconds_p50')} s · p95 {s.get('seconds_p95')} s (nearest rank, {len(res['rows'])} objects)")
    if s.get("sources"):                                       # v1.2 (52b item 6)
        for name, x in s["sources"].items():
            print(f"  SOURCE {name}: p50 {x['p50']} s · p95 {x['p95']} s ({x['objects']} objects) · ran out of time on {x['ran_out']}"
                  " (limits: TRACE_SOURCE_TIMEOUT_S a source, TRACE_SEARCH_BUDGET_S the search with the model off)")
    else:
        print("  SOURCES not timed in this run (no source was asked - offline)")
    if s.get("model"):
        m = s["model"]
        print(f"  READING {', '.join(m['runtime'])} · read {m['read']} · known links {m['known_links']} · invented {m['invented']} (a never-fail)"
              f" · dropped {m['dropped']} · holder_article_dropped {m.get('holder_article_dropped', 0)} (kept as the quote writes the holder)"
              f" · leads {m['leads']} · suggestions {m['suggestions']} · names {m['names']}")
        tp = m["tokens_per_object"]
        print(f"  TOKENS an object: {tp['in']} in / {tp['out']} out ({tp['basis']}) · cost an object: "
              + (f"USD {m['usd_per_object']}" if m.get("usd_per_object") is not None else "not computed (no tokens reported)"))
        for x in m["extra_links"]:
            print(f"  EXTRA (for a person): {x['id']} - {', '.join(x['holders'])}")
        for x in m["fallbacks"]:
            print(f"  FALLBACK: {x['id']} - {x['reason']} (the rules' result was written)")
        print(f"  ORIGIN found {m['origin_found']} (Trace v1.1: a text states how the object began; else an explicit first gap)")
        rs = m.get("roles") or {}
        print(f"  ROLES links checked {rs.get('checked', 0)} · roles corrected {rs.get('corrected', 0)} · roles not stated {rs.get('not_stated', 0)}"
              " (Trace v1.2: each link's role checked against its quote's own words - the quote's role, or not stated; never one it does not support)")
        sd = m.get("sides") or {}                              # v1.5 (52e)
        print("  SIDES " + " · ".join(f"{k} {sd.get(k, 0)}" for k in SIDE_ROLES)
              + " (Trace v1.2.2: which side of a deposit or a restitution each holder is on, from its quote's own words)")
        if (res.get("model") or {}).get("kind") == "recorded answers":
            print("  DRY RUN: the reading was REPLAYED from recorded answers - it proves the scorer, not the model")
    print("  M13 line (paste into the measurement plan's M13 row; each figure with its kind):")
    print("  " + s.get("m13_line", ""))
    for m in res["failure_modes"]:
        print(f"  FAILURE MODE: {m['mode']} - {m['count']} of {m['of']} ({', '.join(str(x) for x in m['refs'])})")


def rel(path: str) -> str:
    try:
        return os.path.relpath(path, REPO)
    except ValueError:                                         # another drive on Windows
        return path


def write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, path)


# ----------------------------------------------------------------------------- self-test (offline)
def selftest() -> int:
    import copy
    ok = fail = 0
    def check(name, cond):
        nonlocal ok, fail
        if cond:
            ok += 1
        else:
            fail += 1; print("  FAIL", name)
    doc = load_set()
    check("the set holds five chains", len(doc["chains"]) == 5)
    check("one fixture and four public records", [c["kind"] for c in doc["chains"]].count("public_record") == 4)
    check("the 1933-1945 flag applies to four, not to the control", [c["expected"]["flag_1933_1945"] for c in doc["chains"]] == [True, True, True, True, False])
    res = evaluate(doc, "stub")
    check("stub: nothing invented", res["summary"]["invented"] == 0)
    check("stub: every expected owner found", res["summary"]["owners"].split(" of ")[0] == res["summary"]["owners"].split(" of ")[1])
    check("stub: every expected date found", res["summary"]["dates"].split(" of ")[0] == res["summary"]["dates"].split(" of ")[1])
    check("stub: no flag raised (no rules)", res["summary"]["flagged_where_applies"] == "0 of 4")
    off = evaluate(doc, "offline")
    check("offline: Trace's rules run on all five", not any(r.get("error") for r in off["rows"]))
    check("offline: nothing invented", off["summary"]["invented"] == 0)
    bad = copy.deepcopy(off["rows"][0]["payload"])
    bad["chain"].append({"text": "Collection Durand, Paris, 1939", "years": [1939], "source": {"kind": "museum_record", "ref": doc["chains"][0]["record"]["ref"], "field": "history"}})
    check("an added passage is caught as invented", len(score_chain(doc["chains"][0], bad, {})["invented"]) == 1)
    # v1.1 (unit 52): Trace v1.0's reading, replayed from the recorded answers (no model, no network)
    mo = evaluate(doc, "offline", model=ReplayModel())
    sm = mo["summary"].get("model") or {}
    check("model (recorded answers): the five chains read; every expected owner is the holder of a kept link (25 of 25)",
          sm.get("read") == "5 of 5" and sm.get("known_links") == "25 of 25")
    check("model: invented 0 - the model's links too (a never-fail)", sm.get("invented") == 0 and mo["summary"]["met"]["invented"] is True)
    check("model: the rules still flag 4 of 4 and raise no false flag on the control", mo["summary"]["flagged_where_applies"] == "4 of 4" and mo["summary"]["false_flags"] == "0 of 1")
    check("model: the links the set does not hold are listed for a person (P3, P4)", sorted(x["id"] for x in sm.get("extra_links") or []) == ["P3", "P4"])
    check("model: leads, suggestions and names counted; Trace's time p50 / p95 given", sm.get("leads") == 15 and sm.get("suggestions") == 10 and sm.get("names") == 2
          and mo["summary"]["seconds_p50"] is not None and mo["summary"]["seconds_p95"] >= mo["summary"]["seconds_p50"])
    check("model: recorded answers report no tokens - the cost is not computed, never guessed", sm.get("tokens_per_object", {}).get("in") is None and sm.get("usd_per_object") is None)
    forged = copy.deepcopy(mo["rows"][3]["payload"])
    forged["model_links"][0]["quote"] = "Collection Durand, Paris, 1939"
    check("model: a model link whose quote is not in its text is caught as invented by the scorer itself", len(model_scores(doc["chains"][3], forged, {})["invented_model"]) == 1)
    check("nearest rank: 5 objects - p50 is the third, p95 the slowest", nearest_rank([5, 1, 4, 2, 3], 50) == 3 and nearest_rank([5, 1, 4, 2, 3], 95) == 5)
    # v1.2 (52b): the origin, the known links listed, MNR, the M13 line
    check("v1.2 model: origin found 2 of 5 with the recorded answers (P4 the maker, P5 a commission); the known links are listed, not only counted",
          sm.get("origin_found") == "2 of 5" and [r.get("origin_kind") for r in mo["rows"]] == [None, None, None, "maker", "commission"]
          and mo["rows"][1]["known_found"] == doc["chains"][1]["expected"]["owners"])
    ln = mo["summary"]["m13_line"]
    check("v1.2 the M13 line: each figure with its kind; the stated allowance and assumption named; replayed answers said",
          ln.startswith("M13 · provenance set") and "[measured by the system]" in ln and "[stated allowance]" in ln and "[stated assumption]" in ln
          and "known links found 25 of 25 (100.0 %)" in ln and "origin found 2 of 5" in ln and "REPLAYED answers, not the model" in ln
          and "MNR records not consulted" in ln)
    check("v1.2 never rounded up: a time up, a reduction down (15 min + 30 s -> 15.5 min; 87.0 % less, not 87.1)",
          ceil_to(15.0 + 30.0 / 60.0, 2) == 15.5 and floor_to(100.0 * (1 - 15.5 / 120.0), 1) == 87.0 and ceil_to(0.0021, 3) == 0.003 and floor_to(87.08, 1) == 87.0)
    rs = [{"sources_s": {"joconde": 3.0}, "sources_timed_out": []}, {"sources_s": {"joconde": 15.0}, "sources_timed_out": ["joconde"]},
          {"sources_s": {"joconde": 2.0, "Archives X": 1.5}, "sources_timed_out": []}]
    sm6 = source_summary(rs)
    check("v1.2 (52b item 6) where Trace's time goes: by source p50 / p95 (nearest rank) and the objects it ran out of time on; offline: none timed",
          sm6["joconde"] == {"p50": 3.0, "p95": 15.0, "objects": 3, "ran_out": 1} and sm6["Archives X"]["objects"] == 1
          and source_times({"sources_consulted": [{"source": "joconde", "s": 2.5, "timed_out": True}, {"source": "x", "label": "Archives X", "s": 1.0}]})
          == ({"joconde": 2.5, "Archives X": 1.0}, ["joconde"]) and mo["summary"]["sources"] == {} and off["summary"]["sources"] == {})
    check("v1.2 switch off: the line says the rules' own figures and that the origin is not read", "switch off" in off["summary"]["m13_line"]
          and "origin not read (switch off)" in off["summary"]["m13_line"] and "owners named in the chain's passages" in off["summary"]["m13_line"])
    import shutil, tempfile
    tmp = tempfile.mkdtemp(prefix="trace_eval_selftest_")      # every file it writes is in a temporary folder, removed
    try:
        broken = copy.deepcopy(doc); broken["chains"][0]["expected"].pop("owners")
        path = os.path.join(tmp, "broken_set.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(broken, f)
        try:
            load_set(path); check("a set without expected owners is refused", False)
        except ValueError:
            check("a set without expected owners is refused", True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"trace_eval selftest: {ok} ok, {fail} failed")
    return 1 if fail else 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        return selftest()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--stub", action="store_true", help="dry run: a stub Trace, no network")
    g.add_argument("--offline", action="store_true", help="Trace's real rules, the national catalogue stubbed, no network")
    g.add_argument("--live", action="store_true", help="Trace's real searches of the national catalogue (no model, no cost)")
    ap.add_argument("--check-links", action="store_true", help="live only: open every cited address once")
    ap.add_argument("--model", action="store_true", help="v1.1: Trace v1.0 with its model step (offline: the recorded answers; live: the model)")
    ap.add_argument("--answers", default=RECORDED, help="offline --model: the recorded answers to replay")
    ap.add_argument("--record", action="store_true", help="live --model: keep the model's answers in eval\\trace_model_recorded-live-<date>.json")
    ap.add_argument("--set", default=SET_PATH)
    ap.add_argument("--out", default="")
    ap.add_argument("--md", action="store_true", help="print the measurement plan's §3 rows")
    a = ap.parse_args()
    mode = "stub" if a.stub else ("offline" if a.offline else "live")
    if a.check_links and mode != "live":
        print("--check-links needs --live (the dry runs never open an address)"); return 2
    if a.model and mode == "stub":
        print("--model needs --offline (the recorded answers) or --live (the model)"); return 2
    if a.record and not (a.model and mode == "live"):
        print("--record needs --live --model (only a live run has answers to keep)"); return 2
    doc = load_set(a.set)
    model = (ReplayModel(a.answers) if mode == "offline" else LiveModel()) if a.model else None
    res = evaluate(doc, mode, a.check_links, model)
    print_table(res)
    day = datetime.date.today().isoformat()
    out = a.out or os.path.join(HERE, f"trace_eval-{mode}{'-model' if a.model else ''}-{day}.json")
    write_json(out, res)
    print(f"written {rel(out)}" + (" (DRY RUN - stub Trace)" if mode == "stub" else "") + (" (DRY RUN - recorded answers)" if a.model and mode == "offline" else ""))
    if a.record and isinstance(model, LiveModel):
        import trace_model
        rec_out = os.path.join(HERE, f"trace_model_recorded-live-{day}.json")
        write_json(rec_out, {"about": f"The model's answers from a live run of trace_eval.py on {day} - replay them with --offline --model --answers.",
                             "version": f"trace-model-recorded-live-{day}", "kind": "a live model's answers", "prompt_version": trace_model.PROMPT_VERSION,
                             "deployment": trace_model.DEPLOYMENT, "answers": model.raw})
        print(f"written {rel(rec_out)} (the model's answers, for the offline tests)")
    if a.md:
        print("\nmeasurement plan §3 rows (paste under the table):")
        for line in md_rows(res["failure_modes"], mode, datetime.date.today().strftime("%d %b").lstrip("0")):
            print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
