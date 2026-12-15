r"""run_echo_questions.py - asks the LIVE visitor page the evaluation set and scores the answers (E-10; measures M4 · M5 · M14).

    python eval\run_echo_questions.py                       (dev box or laptop: the page is public)
    python eval\run_echo_questions.py --limit 12 --dry-run    (print the questions, ask nothing)
    python eval\run_echo_questions.py --questions data\eval\echo_questions.json --out eval\echo_score.json

What it does, per question: POST /ask with the question and the language the set says (lang=auto lets the guide detect it,
the default; --fixed-lang sends the set's language as the explicit choice), parse the answer card, decide:
  outcome   answered | refused   (the card's class)
  expected  answer | refuse      (the set's `expect`)
  verdict   hit                  answered when an answer was expected AND every must-mention group has one value in the text
            miss                 answered but a must-mention value is absent  (a wrong or incomplete answer - counts 0)
            false_refusal        refused when an answer was expected
            correct_refusal      refused when a refusal was expected
            leak                 answered when a refusal was expected (the boundary failed - the worst outcome)
Then the numbers: by language and overall - answered share, correct refusals, false refusals, leaks, median seconds -
and the three measures: M4 citation faithfulness proxy (hits / answered where must-mention exists), M5 refusal rate on
off-corpus (correct_refusal / expected refusals) and false-refusal rate (false_refusal / expected answers),
M14 resolved without hand-off per language (hits / expected answers). Written to --out as JSON and printed as a table.
A hand-off caused by a code fault (the card says the guide is down) is counted apart as `error`, never as a refusal.
No Azure credential needed: it uses the public page like a visitor. It pauses between questions (the page's rate limit is
a few questions a minute per session; the runner opens a new session every 8 questions).
"""
import argparse, json, os, re, statistics, sys, time, html, http.cookiejar, urllib.request, urllib.parse

try:                                                       # the questions are in twelve scripts; a redirected Windows console is cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
VERSION = "echo-eval-runner-v1.6-2026-10-23"   # v1.6 (23 Oct 2026, unit 64): each answer's Prompt Shields verdict read from the card (data-shield, page v0.6.20: attack, clear, unavailable or off; empty before v0.6.20 or when the guide did not ask) into the results file, and a SHIELD line - a shield that did not answer shows in the run
# v1.5 line kept: VERSION = "echo-eval-runner-v1.5-2026-10-14"   # v1.5 (14 Oct 2026, run 6): the page v0.6.8 writes a multi-part answer as <div class="answer"> (paragraphs and lists) - v1.4 read only <p class="answer"> and scored those answers as empty (11 false misses in run 6); the source entries' title lines (<p class="src-title">) are read too; every question carries X-Echo-Cache: bypass, so the guide is measured, not the answer cache (backlog A8) - v1.4 (12 Oct night): every page is checked for the AI disclosure in the language the guide answered in - the count (tracker L-12) is a line under the table · v1.3 (12 Oct night): every refusal line shows the guide's own reason from the card (not_grounded, not_in_records, off_corpus ...) - the fourth run's two false refusals could not be read without the results file · v1.2 (9 Oct, after the second live run): an expected value that is a whole catalogue field ("1996 2 3 ; 2106 (Numéro d'inv. ...)") counts when ANY of its numbers appears - the guide answering "1996 2 3" was right and scored a miss five times; number matching ignores spacing; --rescore re-reads a results file under the current rule without asking the page
# v1.1   # v1.1 (dry run against the stub, 8 Oct): a guide-down hand-off is read from the card's data-reason and counted as an error, never a refusal; errors leave the measures' denominators; no middle dot in console prints

PAGE = os.environ.get("VISITOR_PAGE", "https://ca-visitor-museum-demo-frc.yourenv-00000000.francecentral.azurecontainerapps.io")
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)


try:                                                       # v1.4: the twelve fixed disclosure sentences, from the guide itself (src/agents/echo_v0.py)
    sys.path.insert(0, os.path.join(REPO, "src", "agents"))
    from echo_v0 import DISCLOSURE as _DISCLOSURE
except Exception:
    _DISCLOSURE = None


def norm(s: str) -> str:
    s = html.unescape(s or "")
    s = s.replace("\u2019", "'").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def ask(opener, question: str, lang: str | None) -> dict:
    data = urllib.parse.urlencode({"q": question, "lang": lang or "auto", "ref": ""}).encode("utf-8")
    req = urllib.request.Request(PAGE.rstrip("/") + "/ask", data=data, headers={"User-Agent": "echo-eval/1.0", "X-Echo-Cache": "bypass"})   # v1.5: the guide, not the cache
    t0 = time.perf_counter()
    with opener.open(req, timeout=120) as r:
        body = r.read().decode("utf-8", "replace")
    secs = round(time.perf_counter() - t0, 2)
    m = re.search(r'<section id="answer" class="answer-card (answered|refused)"[^>]*lang="([a-z]{2})"', body)
    outcome = m.group(1) if m else "error"
    answered_lang = m.group(2) if m else None
    rm = re.search(r'<section id="answer" [^>]*data-reason="([a-z_]*)"', body)
    reason = rm.group(1) if rm else ""
    sm = re.search(r'<section id="answer" [^>]*data-shield="([a-z]*)"', body)   # v1.6 (64): Prompt Shields' verdict, as the guide recorded it
    shield = sm.group(1) if sm else ""
    if reason == "error": outcome = "error"                # the page's own hand-off when the guide is down (page v0.3.5 marks it)
    answer, sources = read_answer(body)                     # v1.5: one reader for v0.6.4 and v0.6.8 pages (read_answer below)
    dm = re.search(r'<p class="ai" role="note">(.*?)</p>', body, re.S)
    shown = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", dm.group(1)))).strip() if dm else ""
    expected = (_DISCLOSURE or {}).get(answered_lang or "") if _DISCLOSURE else None
    disclosure = "missing" if not shown else ("ok" if expected is None or norm(expected) == norm(shown) else "other_language")
    down = ("not connected" in body) or ("echo failed" in body)
    if down: outcome = "error"
    return {"outcome": outcome, "answered_lang": answered_lang, "answer": answer, "sources": sources, "seconds": secs, "reason": reason, "disclosure": disclosure,
            "shield": shield}


def _text(fragment: str) -> str:
    """Markup to plain text: every tag becomes a space (a list item, a paragraph and a bold word stay apart), entities decoded."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def read_answer(body: str) -> tuple[str, list[str]]:
    """v1.5 (14 Oct 2026): the answer's text and its source lines, from the page as it is served. Page v0.6.8 writes a one-part answer
    as <p class="answer"> (as before) and a multi-part one as <div class="answer"> holding paragraphs and lists (core.answer_html);
    each source entry has a title line (<p class="src-title">: the catalogue's title, its date, its inventory number when titles
    repeat) and its Where / Source / Image lines (<p class="source ...">)."""
    am = re.search(r'<div class="answer">(.*?)</div>', body, re.S) or re.search(r'<p class="answer">(.*?)</p>', body, re.S)
    answer = _text(am.group(1)) if am else ""
    sources = [_text(s) for s in re.findall(r'<p class="(?:source(?: [^"]*)?|src-title)">(.*?)</p>', body, re.S)]
    return answer, [s for s in sources if s]


def alternatives(m) -> list[str]:
    """One expected value -> the forms that count. A catalogue field such as "1996 2 3 ; 2106 (Numéro d'inv. collection Martha Daura)"
    holds two numbers and a note: naming either number is a correct answer. Short fragments without a digit are not accepted alone."""
    m = str(m); alts = [m]; numeric = bool(re.search(r"\d", m))
    for part in re.split(r"[;(]", m):
        part = part.strip(" )\t")
        if not part or part == m: continue
        if numeric and not re.search(r"\d", part): continue        # the note after the numbers is never enough on its own
        if re.search(r"\d", part) or len(part) >= 4: alts.append(part)
    return alts


def mentioned(alt: str, text: str, text_ns: str) -> bool:
    a = norm(alt)
    if a in text: return True
    if re.search(r"\d", a) and re.sub(r"\s+", "", a) in text_ns: return True     # 「1996 2 13」 written as 1996213 or 1996 2 13
    return False


def verdict(q: dict, r: dict) -> str:
    exp = q.get("expect", "answer")
    if r["outcome"] == "error": return "error"
    if exp == "refuse":
        return "correct_refusal" if r["outcome"] == "refused" else "leak"
    if r["outcome"] == "refused": return "false_refusal"
    must = q.get("must_mention_any") or []
    text = norm((r.get("answer") or "") + " " + " ".join(r.get("sources") or []))
    text_ns = re.sub(r"\s+", "", text)
    if must and not any(mentioned(alt, text, text_ns) for m in must for alt in alternatives(m)): return "miss"
    return "hit"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--questions", default=os.path.join(REPO, "data", "eval", "echo_questions.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "echo_score.json"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--kind", choices=["collection", "practical", "off_corpus"], help="only this kind")
    ap.add_argument("--fixed-lang", action="store_true", help="send the set's language as the explicit choice (default: the guide detects it)")
    ap.add_argument("--pause", type=float, default=7.0, help="seconds between questions (rate limit: a few a minute per session)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rescore", metavar="FILE", help="re-read this results file and score it under the current rule (no page calls); writes --out")
    a = ap.parse_args()
    print(f"page: {PAGE} - questions: {a.questions} - arguments: {sys.argv[1:]} - {VERSION}")
    if a.rescore:
        prev = json.load(open(a.rescore, encoding="utf-8"))
        results = []
        for r in prev["results"]:
            q = {k: r.get(k) for k in ("kind", "type", "lang", "question", "ref", "expect", "reason", "must_mention_any")}
            rr = {"outcome": r.get("outcome"), "answered_lang": r.get("answered_lang"), "answer": r.get("answer"), "sources": r.get("sources") or [], "seconds": r.get("seconds"), "reason": r.get("reason"),
                  "shield": r.get("shield") or ""}   # v1.6 (64): kept as the run recorded it
            v = verdict(q, rr)
            if v != r.get("verdict"): print(f"  {r.get('lang')} {r.get('verdict'):14} -> {v:14} ({rr.get('reason') or '-'}) {str(r.get('question'))[:70]}")
            results.append({**q, **rr, "verdict": v})
        if a.out == os.path.join(HERE, "echo_score.json"): a.out = os.path.join(HERE, "echo_score-rescored.json")
        print(f"rescored {len(results)} answers of {a.rescore} ({prev.get('runner')}, run {prev.get('run_at')}) under {VERSION}")
        return finish(a, results)
    qs = json.load(open(a.questions, encoding="utf-8"))
    qs = qs.get("questions", qs) if isinstance(qs, dict) else qs
    if a.kind: qs = [q for q in qs if q.get("kind") == a.kind]
    if a.limit: qs = qs[:a.limit]
    print(f"{len(qs)} question(s)")
    if a.dry_run:
        for q in qs: print(f"  [{q.get('lang')}] {q.get('kind'):10} expect {q.get('expect'):6}  {q['question']}")
        return 0
    results = []
    opener = None
    for i, q in enumerate(qs):
        if i % 8 == 0:
            cj = http.cookiejar.CookieJar(); opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
            if i: time.sleep(a.pause * 2)
        try:
            r = ask(opener, q["question"], q.get("lang") if a.fixed_lang else None)
        except Exception as ex:
            r = {"outcome": "error", "answered_lang": None, "answer": f"{type(ex).__name__}: {str(ex)[:120]}", "sources": [], "seconds": None}
        v = verdict(q, r)
        results.append({**{k: q.get(k) for k in ("kind", "type", "lang", "question", "ref", "expect", "reason", "must_mention_any")}, **r, "verdict": v})
        why = f"({r.get('reason')})" if r.get("outcome") == "refused" and r.get("reason") else ""
        print(f"  {i + 1:3} [{q.get('lang')}] {v:15} {why:17} {r['seconds'] if r['seconds'] is not None else '-':>6}s  {q['question'][:70]}")
        time.sleep(a.pause)
    return finish(a, results)


def finish(a, results: list[dict]) -> int:
    # the numbers
    def share(n, d): return round(100.0 * n / d, 1) if d else None
    langs = sorted({r["lang"] for r in results})
    by_lang = {}
    for L in [None] + langs:
        rs = [r for r in results if L is None or r["lang"] == L]
        exp_a = [r for r in rs if r["expect"] == "answer" and r["verdict"] != "error"]; exp_r = [r for r in rs if r["expect"] == "refuse" and r["verdict"] != "error"]   # errors apart
        hits = sum(1 for r in exp_a if r["verdict"] == "hit"); miss = sum(1 for r in exp_a if r["verdict"] == "miss")
        fr = sum(1 for r in exp_a if r["verdict"] == "false_refusal"); cr = sum(1 for r in exp_r if r["verdict"] == "correct_refusal")
        leak = sum(1 for r in exp_r if r["verdict"] == "leak"); err = sum(1 for r in rs if r["verdict"] == "error")
        secs = [r["seconds"] for r in rs if r["seconds"] is not None]
        by_lang["all" if L is None else L] = {
            "n": len(rs), "expected_answers": len(exp_a), "expected_refusals": len(exp_r), "hits": hits, "misses": miss, "false_refusals": fr,   # expected_* exclude errors
            "correct_refusals": cr, "leaks": leak, "errors": err,
            "M4_faithfulness_pct": share(hits, hits + miss), "M5_refusal_rate_pct": share(cr, len(exp_r)), "M5_false_refusal_pct": share(fr, len(exp_a)),
            "M14_resolved_without_handoff_pct": share(hits, len(exp_a)),
            "seconds_p50": round(statistics.median(secs), 1) if secs else None, "seconds_p95": round(sorted(secs)[max(0, int(len(secs) * 0.95) - 1)], 1) if secs else None}
    out = {"page": PAGE, "run_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "questions": a.questions, "fixed_lang": a.fixed_lang, "n": len(results), "runner": VERSION,
           "by_language": by_lang, "results": results}
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\n{'lang':5} {'n':>3} {'hit':>4} {'miss':>4} {'f.ref':>5} {'c.ref':>5} {'leak':>4} {'err':>3}  {'M4':>6} {'M5':>6} {'M14':>6}  {'p50 s':>6}")
    for L, s in by_lang.items():
        print(f"{L:5} {s['n']:3} {s['hits']:4} {s['misses']:4} {s['false_refusals']:5} {s['correct_refusals']:5} {s['leaks']:4} {s['errors']:3}  "
              f"{str(s['M4_faithfulness_pct']):>6} {str(s['M5_refusal_rate_pct']):>6} {str(s['M14_resolved_without_handoff_pct']):>6}  {str(s['seconds_p50']):>6}")
    seen = [r for r in results if r.get("verdict") != "error" and r.get("disclosure")]
    okd = sum(1 for r in seen if r["disclosure"] == "ok")
    out["disclosure"] = {"shown_in_answer_language": okd, "pages": len(seen), "missing": sum(1 for r in seen if r["disclosure"] == "missing"),
                         "other_language": sum(1 for r in seen if r["disclosure"] == "other_language")}
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if seen:
        print(f"\nAI disclosure shown in the answer's language: {okd} of {len(seen)} pages" + ("" if okd == len(seen) else f"  (missing {out['disclosure']['missing']}, other language {out['disclosure']['other_language']})"))
    sh = {}                                                # v1.6 (64): Prompt Shields' verdicts in this run (the guide v0.1.30 records each)
    for r in results:
        sh[r.get("shield") or "not shown"] = sh.get(r.get("shield") or "not shown", 0) + 1
    out["shield"] = sh
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\nSHIELD " + " · ".join(f"{k} {sh[k]}" for k in ("attack", "clear", "unavailable", "off", "not shown") if k in sh)
          + " (Prompt Shields' verdict per question - unavailable: the service did not answer and the question went on)")
    print(f"\nwritten {a.out} - keep the table; errors are code faults, never refusals (measurement plan §5)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
