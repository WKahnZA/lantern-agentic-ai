"""load_run.py - the crowd test for the visitor page (v1, 8 October 2026; design note scaling-and-load.md §4; measurement plan M16).

What it measures. N visitors asking at once. The 60 evaluation questions (or a slice) are fired at the live page in parallel -
`--parallel` at a time, `--rounds` times over - and the page's answers are read the way the runner reads them (the card's
class and data-reason): answered / refused / error, and the seconds each took. Reported: p50 · p95 · max seconds, errors,
answers per minute achieved, and the outcome counts. It does NOT score the answers (that is run_echo_questions.py, M4/M5/M14);
it says what the page does when ten people ask at the same moment - the question a judge asks about opening day.

Dev box or laptop (the page is public):
  python eval\\load_run.py --parallel 10 --rounds 1            60 questions, ten at a time (about a minute)
  python eval\\load_run.py --parallel 20 --rounds 2 --limit 30  heavier: 60 asks, twenty at a time
  python eval\\load_run.py --dry-run                           prints the plan, asks nothing
Writes eval/load_run.json (the full table) and prints the summary line for the measurement plan.

Honest about the ceilings (scaling-and-load.md §2): the page scales to its max replicas within seconds; the model deployment's
tokens-per-minute quota and the gateway's cap are the walls - an answer refused for rate is an *error* here (the card says the
guide is not available), so the error count IS the measurement. Rate limits on the page itself (a few questions a minute per
session) are bypassed by varying the User-Agent per worker, as separate visitors would.
"""
import argparse, concurrent.futures, datetime, json, os, re, statistics, time, urllib.parse, urllib.request

VERSION = "echo-load-run-v1.1-2026-10-16"   # v1.1 (unit 24, L-10): --cache bypass (default) sends X-Echo-Cache: bypass, as the evaluation runner v1.5 does - the crowd test measures the guide, not the answer cache (on since 14 Oct); --cache use measures the page as visitors meet it. --page sets the address (since 13 Oct only Front Door reaches the page)
# v1 line kept: VERSION = "echo-load-run-v1-2026-10-08"
PAGE = os.environ.get("VISITOR_PAGE", "https://ca-visitor-museum-demo-frc.yourenv-00000000.francecentral.azurecontainerapps.io")
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)


CACHE = "bypass"


def headers_for(worker: int, cache: str | None = None) -> dict:
    """v1.1: one User-Agent per worker (separate visitors); the cache bypass unless --cache use."""
    h = {"User-Agent": f"echo-load/1.0 visitor-{worker}"}
    if (cache or CACHE) == "bypass":
        h["X-Echo-Cache"] = "bypass"
    return h


def ask(question: str, lang: str, worker: int) -> dict:
    data = urllib.parse.urlencode({"q": question, "lang": lang or "auto", "ref": ""}).encode("utf-8")
    req = urllib.request.Request(PAGE.rstrip("/") + "/ask", data=data, headers=headers_for(worker))
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            status, body = r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as ex:
        return {"outcome": "error", "reason": f"http_{ex.code}", "seconds": round(time.perf_counter() - t0, 2), "status": ex.code}
    except Exception as ex:
        return {"outcome": "error", "reason": type(ex).__name__, "seconds": round(time.perf_counter() - t0, 2), "status": None}
    secs = round(time.perf_counter() - t0, 2)
    m = re.search(r'<section id="answer" class="answer-card (answered|refused)"', body)
    outcome = m.group(1) if m else "error"
    rm = re.search(r'<section id="answer" [^>]*data-reason="([a-z_]*)"', body)
    reason = rm.group(1) if rm else ""
    if reason == "error" or "not connected" in body or "echo failed" in body:
        outcome = "error"
    return {"outcome": outcome, "reason": reason, "seconds": secs, "status": status}


def pct(values, p):
    if not values: return None
    s = sorted(values); k = (len(s) - 1) * p / 100
    f, c = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[f] + (s[c] - s[f]) * (k - f), 2)


def main() -> int:
    ap = argparse.ArgumentParser(description="the crowd test: N visitors at once against the live visitor page")
    ap.add_argument("--questions", default=os.path.join(REPO, "data", "eval", "echo_questions.json"))
    ap.add_argument("--parallel", type=int, default=10, help="visitors asking at the same moment")
    ap.add_argument("--rounds", type=int, default=1, help="how many times the set is asked")
    ap.add_argument("--limit", type=int, default=0, help="only the first N questions of the set")
    ap.add_argument("--out", default=os.path.join(HERE, "load_run.json"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--cache", choices=("bypass", "use"), default="bypass", help="v1.1: bypass = the guide itself (default); use = as visitors meet it")
    ap.add_argument("--page", default="", help="v1.1: the page's address (default: VISITOR_PAGE) - since 13 Oct the Front Door address")
    args = ap.parse_args()
    global CACHE, PAGE
    CACHE = args.cache
    if args.page:
        PAGE = args.page
    with open(args.questions, encoding="utf-8") as f:
        qs = json.load(f)
    qs = qs if isinstance(qs, list) else qs.get("questions", [])
    if args.limit: qs = qs[: args.limit]
    plan = [(q.get("question") or q.get("q") or "", q.get("lang") or "auto") for q in qs] * args.rounds
    print(f"{VERSION}: {len(plan)} asks ({len(qs)} questions x {args.rounds}), {args.parallel} at a time, page {PAGE}, cache {CACHE}")
    if args.dry_run:
        print("dry run: nothing asked"); return 0
    t0 = time.perf_counter(); rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel) as pool:
        futs = {pool.submit(ask, q, lang, i % args.parallel): (i, q, lang) for i, (q, lang) in enumerate(plan)}
        for fut in concurrent.futures.as_completed(futs):
            i, q, lang = futs[fut]; r = fut.result(); r.update({"i": i, "question": q[:80], "lang": lang}); rows.append(r)
            print(f"  {r['outcome']:8} {r['seconds']:6.2f}s  {r.get('reason') or '':14} {q[:60]}", flush=True)
    wall = round(time.perf_counter() - t0, 1)
    secs = [r["seconds"] for r in rows]
    counts = {k: sum(1 for r in rows if r["outcome"] == k) for k in ("answered", "refused", "error")}
    reasons = {}
    for r in rows:
        if r["outcome"] == "error": reasons[r.get("reason") or "?"] = reasons.get(r.get("reason") or "?", 0) + 1
    summary = {"version": VERSION, "when": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "page": PAGE,
               "asks": len(rows), "parallel": args.parallel, "rounds": args.rounds, "cache": CACHE, "wall_seconds": wall,
               "answers_per_minute": round(len(rows) / wall * 60, 1) if wall else None,
               "p50": pct(secs, 50), "p95": pct(secs, 95), "max": max(secs) if secs else None, "counts": counts, "error_reasons": reasons}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "rows": sorted(rows, key=lambda r: r["i"])}, f, ensure_ascii=False, indent=1)
    print(f"\nM16 crowd test: {len(rows)} asks, {args.parallel} at a time: p50 {summary['p50']} s, p95 {summary['p95']} s, max {summary['max']} s, "
          f"errors {counts['error']} ({', '.join(f'{k} x{v}' for k, v in reasons.items()) or 'none'}), "
          f"{summary['answers_per_minute']} asks/min over {wall} s - {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
