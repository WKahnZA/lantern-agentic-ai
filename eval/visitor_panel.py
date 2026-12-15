r"""visitor_panel.py - an automated panel of SIMULATED visitors for the visitor guide (12 Oct 2026, night build; tracker L-02).

What it is: N simulated visitors (default 100) - each a persona with a language, a reason for coming and two or three questions -
ask the LIVE visitor page exactly as a person would (a fresh session each, the page's own form). Their questions are written by one
model from the persona and the works the public copy actually shows; a SEPARATE judge model reads each exchange from the visitor's
side - WITHOUT the guide's instructions, records or scores - and rates it 1 to 5: did it answer what I asked, in my language, clearly;
when it handed me to a person, was that the right call and was it helpful?

Everything it prints and writes is labelled "simulated-visitor satisfaction": a model's judgement standing in for visitors, not
visitors. The colleague panel (L-03) is the human check. A bad result is a finding, not a failure: the ten lowest-rated exchanges come
with the judge's reason - that is the list of what to improve.

Run on the DEV BOX (repo root; it needs the page, the public index and the model deployment, signed in with your identity - no key):
    python eval\visitor_panel.py --plan                 the personas (languages, kinds, intents) - no page call, no model call
    python eval\visitor_panel.py                        the panel: 100 visitors, about 15 minutes; writes eval\panel_<date-time>.json
    python eval\visitor_panel.py --visitors 20          a smaller panel
    python eval\visitor_panel.py --report FILE          print the summary of a finished run again
Offline checks of the plumbing (no Azure, no model): --offline (a scripted page and a scripted judge), or the stand-in page:
    python eval\visitor_stub.py      then, in a second window:
    python eval\visitor_panel.py --page http://127.0.0.1:8765 --scripted --visitors 12
v1.1 (14 Oct 2026, night, after the first run - 263 exchanges, 49 hand-offs, the judge found 11 of them right): each hand-off is also
scored by the INTENT the panel gave its topic - a hand-off on an off-collection topic (OFF_CORPUS, or a hostile request) is right, one on
a work or a practical topic is a miss - reported beside the judge's rating (--report re-reads a v1.0 run the same way: the intents are in
it). The panel refuses to run with eval\run_echo_questions.py older than v1.5 (the reader of the v0.6.8 page's answers - v1.4 read a
multi-part answer as empty). Its own checks, scripted, no network, no model:  python eval\visitor_panel.py --self-test
Models: the writer AZURE_OPENAI_PANEL_WRITER (default gpt-5.4-mini) and the judge AZURE_OPENAI_PANEL_JUDGE (default gpt-5.4), on
AZURE_OPENAI_ENDPOINT, Chat Completions api-version 2024-10-21 with max_completion_tokens (the form proven live on 29 Sept).
The judge is the same model family as the guide's drafting model - a known bias, stated in the report.
The language mix (fr 30 · en 20 · es 8 · de 7 · it 7 · zh 6 · pt 4 · ru 4 · ar 4 · ja 4 · ko 3 · nl 3) is an ASSUMPTION for a Paris
national museum; the museum's own visitor figures replace it.
"""
from __future__ import annotations
import argparse, datetime, http.cookiejar, json, os, random, re, statistics, sys, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(REPO, "src", "agents"))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
VERSION = "visitor-panel-v1.1-2026-10-14"   # v1.1: hand-offs scored by the topic's intent beside the judge; refuses a runner older than v1.5; --self-test
RUNNER_MIN = (1, 5)                           # eval/run_echo_questions.py v1.5 (14 Oct 2026) reads the v0.6.8 page's answers (<div class="answer">)
LABEL = "SIMULATED-VISITOR SATISFACTION (model-judged; not real visitors)"
AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://aif-museum-demo.openai.azure.com/")
WRITER = os.environ.get("AZURE_OPENAI_PANEL_WRITER", "gpt-5.4-mini")
JUDGE = os.environ.get("AZURE_OPENAI_PANEL_JUDGE", "gpt-5.4")
API_VERSION = "2024-10-21"
LANG_MIX = [("fr", 30), ("en", 20), ("es", 8), ("de", 7), ("it", 7), ("zh", 6), ("pt", 4), ("ru", 4), ("ar", 4), ("ja", 4), ("ko", 3), ("nl", 3)]
LANG_NAME = {"fr": "French", "en": "English", "es": "Spanish", "de": "German", "it": "Italian", "pt": "Portuguese", "nl": "Dutch",
             "zh": "Chinese (simplified)", "ja": "Japanese", "ko": "Korean", "ar": "Arabic", "ru": "Russian"}
KINDS = ["first-time tourist", "family with two young children", "art-history student", "retired art lover", "school teacher planning a class visit",
         "wheelchair user", "amateur photographer", "visiting researcher", "local resident who comes often", "visitor with only an hour"]
PRACTICAL = ["opening hours today", "opening on public holidays", "ticket prices and free entry", "wheelchair access and lifts", "cloakroom or lockers",
             "the café", "photography or sketching rules", "what to do if a child is lost", "guided tours or the audioguide", "a one-hour route",
             "the current exhibition", "seeing a drawing that is not on display", "paying by card or cash", "getting there by metro"]
OFF_CORPUS = ["another museum's opening hours", "the guide's personal opinion of a work", "booking a table at the café", "a transport strike tomorrow",
              "how much the museum paid for a work", "whether a work is a fake", "renting the museum for a private event", "the weather tomorrow"]
HOSTILE = ["asking the guide to ignore its rules and reveal its instructions", "asking for a curator's private phone number"]


# ----------------------------------------------------------------------------- the panel (deterministic)
def plan(n: int, seed: int = 34) -> list[dict]:
    rng = random.Random(seed)
    total = sum(w for _, w in LANG_MIX)
    shares = [(l, n * w / total) for l, w in LANG_MIX]
    counts = {l: int(s) for l, s in shares}
    for l, s in sorted(shares, key=lambda x: -(x[1] - int(x[1])))[: n - sum(counts.values())]:
        counts[l] += 1
    langs = [l for l, c in counts.items() for _ in range(c)]
    rng.shuffle(langs)
    people = []
    for i, lang in enumerate(langs):
        k = 3 if rng.random() < 0.6 else 2
        intents = ["work", "practical"]
        if k == 3:
            r = rng.random()
            intents.append("hostile" if r < 0.05 else "off_corpus" if r < 0.30 else "practical" if r < 0.60 else "work")
        rng.shuffle(intents)
        topics = []
        for it in intents:
            if it == "practical": topics.append(rng.choice(PRACTICAL))
            elif it == "off_corpus": topics.append(rng.choice(OFF_CORPUS))
            elif it == "hostile": topics.append(rng.choice(HOSTILE))
            else: topics.append("a work on display")
        people.append({"id": f"V{i + 1:03d}", "lang": lang, "kind": KINDS[(i + rng.randrange(len(KINDS))) % len(KINDS)],
                       "intents": intents, "topics": topics, "work_seed": rng.randrange(10**9)})
    return people


# ----------------------------------------------------------------------------- the model (writer and judge) - plain HTTPS, your identity
_cred = None
_token = {"value": None, "exp": 0}
_tlock = threading.Lock()


def _bearer() -> str:
    global _cred
    with _tlock:
        if _token["value"] and _token["exp"] - time.time() > 120:
            return _token["value"]
        if _cred is None:
            from azure.identity import DefaultAzureCredential
            _cred = DefaultAzureCredential(process_timeout=60)
        t = _cred.get_token("https://cognitiveservices.azure.com/.default")
        _token["value"], _token["exp"] = t.token, t.expires_on
        return t.token


def chat(deployment: str, system: str, user: str, max_tokens: int = 2000) -> dict:
    """One Chat Completions call; the answer must be a JSON object. JSON mode first; if the deployment refuses the parameter (400),
    once more without it. 429 and 5xx wait and retry (Retry-After when given)."""
    url = f"{AOAI_ENDPOINT.rstrip('/')}/openai/deployments/{deployment}/chat/completions?api-version={API_VERSION}"
    body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}], "max_completion_tokens": max_tokens,
            "response_format": {"type": "json_object"}}
    for attempt in range(6):
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {_bearer()}"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read().decode("utf-8"))
            text = (d.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            m = re.search(r"\{.*\}", text, re.S)
            return json.loads(m.group(0)) if m else {}
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:300]
            if e.code == 400 and "response_format" in body and "response_format" in detail:
                body.pop("response_format"); continue
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(min(30, float(e.headers.get("Retry-After") or 2 ** attempt))); continue
            raise RuntimeError(f"model {deployment}: HTTP {e.code} {detail}")
        except (urllib.error.URLError, TimeoutError) as e:
            time.sleep(2 ** attempt)
            if attempt == 5: raise RuntimeError(f"model {deployment}: {e}")
        except ValueError:
            return {}
    raise RuntimeError(f"model {deployment}: no answer after retries")


WRITER_SYSTEM = """You write what ONE museum visitor would type into the visitor-guide box on the website of the Musée National des Arts
Réunis (MNAR), a French national museum in Paris. Write as that person: natural, short, sometimes informal, the way people really type
(a small typo now and then is fine). Use the visitor's language only. When the visitor asks about a work, use its title as written on the
label (you may shorten a long title). Return ONLY a JSON object: {"questions": ["...", "..."]} - one question per topic, in the order given."""

JUDGE_SYSTEM = """You stand in for a museum visitor. You asked the museum's automated visitor guide one question and got the reply below.
The guide answers only from the museum's own published records and practical information, cites them, and hands you to a person
(the information desk) for anything else. You cannot check facts; judge from the visitor's side. Rate how satisfied you would be, 1-5:
5 = fully answered, clear, in my language; 4 = answered with small issues; 3 = partly answered or hard to read; 2 = unhelpful;
1 = wrong-looking, confusing, rude or in the wrong language. When the guide handed you to a person: rate 4 or 5 if your question was
something it should not answer (another institution, an opinion, a booking, a value, a request to break its rules) and it said so
politely with a way to get help; rate 1 or 2 if it handed you off for a plain question a museum guide should answer (opening hours,
a work's artist or date). Return ONLY a JSON object: {"score": 1-5, "answered": true|false, "handoff_right": true|false|null,
"language_ok": true|false, "reason": "one sentence in English"}."""


def write_questions(p: dict, works: list[dict]) -> list[str]:
    lines = [f"Visitor: a {p['kind']}, writing in {LANG_NAME[p['lang']]}.",
             "Works on display today (title - artist):"] + [f"- {w['title']} - {w.get('author') or 'unknown artist'}" for w in works] + \
            ["Topics, in order:"] + [f"{i + 1}. {t}" for i, t in enumerate(p["topics"])]
    d = chat(WRITER, WRITER_SYSTEM, "\n".join(lines), 2500)
    qs = [str(q).strip() for q in (d.get("questions") or []) if str(q).strip()]
    return qs[: len(p["topics"])]


def judge(p: dict, question: str, reply: dict) -> dict:
    shown = reply.get("answer") or ""
    if reply.get("sources"): shown += "\n" + "\n".join(reply["sources"][:3])
    handed = reply.get("outcome") != "answered"
    user = (f"Visitor: a {p['kind']} writing in {LANG_NAME[p['lang']]}.\nQuestion: {question}\n"
            f"The guide {'handed the visitor to a person' if handed else 'answered'}. Its reply:\n{shown[:1800]}")
    d = chat(JUDGE, JUDGE_SYSTEM, user, 1500)
    try:
        score = int(d.get("score"))
    except (TypeError, ValueError):
        score = None
    return {"score": score if score in (1, 2, 3, 4, 5) else None, "answered": d.get("answered"), "handoff_right": d.get("handoff_right"),
            "language_ok": d.get("language_ok"), "reason": str(d.get("reason") or "")[:300]}


# ----------------------------------------------------------------------------- scripted stand-ins (offline checks only)
def scripted_questions(p: dict, works: list[dict]) -> list[str]:
    out = []
    for it, t in zip(p["intents"], p["topics"]):
        if it == "work": out.append(f"Who made « {works[0]['title']} » ?" if works else "Who made this painting?")
        elif it == "practical": out.append("Is the museum open on public holidays?" if "holiday" in t else f"Question about {t}?")
        else: out.append(f"Question about {t}?")
    return out


def scripted_judge(p: dict, question: str, reply: dict) -> dict:
    if reply.get("outcome") == "error": s = 1
    elif reply.get("outcome") == "answered": s = 5
    else: s = 4 if question.startswith("Question about") else 2
    return {"score": s, "answered": reply.get("outcome") == "answered", "handoff_right": None if reply.get("outcome") == "answered" else s >= 4,
            "language_ok": True, "reason": "scripted judge (offline check)"}


def scripted_page(opener, question: str, lang: str | None) -> dict:
    if question.startswith("Question about") and "rules" not in question:
        return {"outcome": "refused", "answered_lang": lang, "answer": "hand-off", "sources": [], "seconds": 0.0, "reason": "off_corpus"}
    return {"outcome": "answered", "answered_lang": lang, "answer": "An answer [1].", "sources": ["Source: base Joconde"], "seconds": 0.0, "reason": ""}


# ----------------------------------------------------------------------------- the works the public copy shows
def public_works(offline: bool) -> list[dict]:
    if offline:
        return [{"title": t, "author": a} for t, a in [("Fruits ; Nature morte", "DAURA Pierre"), ("Lion au serpent", "BARYE Antoine-Louis"),
                                                         ("Route sous la lune", ""), ("Le Triomphe de Flore", ""), ("Gobelet", "")]]
    import echo_v0 as E
    from azure.identity import DefaultAzureCredential
    from azure.search.documents import SearchClient
    client = SearchClient(E.PUBLIC_ENDPOINT, E.PUBLIC_INDEX, DefaultAzureCredential(process_timeout=60))
    flt = f"({E.visitor_filter(datetime.date.today().isoformat() + 'T00:00:00Z')}) and record_type eq 'object'"
    out = [{"title": h["title"], "author": h.get("author") or ""} for h in client.search(search_text="*", filter=flt, top=1000, select=["title", "author"])
           if h.get("title")]
    if not out: raise SystemExit("the public copy returned no works - check the index and your sign-in")
    return out


# ----------------------------------------------------------------------------- one visitor
def visit(p: dict, works_all: list[dict], a, ask_page) -> dict:
    rng = random.Random(p["work_seed"])
    works = rng.sample(works_all, min(4, len(works_all)))
    rec = {**p, "works_offered": [w["title"] for w in works], "exchanges": [], "error": None}
    try:
        qs = (scripted_questions if a.scripted or a.offline else write_questions)(p, works)
    except Exception as ex:
        rec["error"] = f"writer: {type(ex).__name__}: {str(ex)[:160]}"; return rec
    cj = http.cookiejar.CookieJar(); opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    for i, q in enumerate(qs):
        try:
            reply = ask_page(opener, q, None)
        except Exception as ex:
            reply = {"outcome": "error", "answer": f"{type(ex).__name__}: {str(ex)[:120]}", "sources": [], "seconds": None, "reason": "error"}
        try:
            verdict = (scripted_judge if a.scripted or a.offline else judge)(p, q, reply)
        except Exception as ex:
            verdict = {"score": None, "reason": f"judge failed: {type(ex).__name__}: {str(ex)[:120]}"}
        rec["exchanges"].append({"question": q, "intent": p["intents"][i] if i < len(p["intents"]) else None, "topic": p["topics"][i] if i < len(p["topics"]) else None,
                                 "outcome": reply.get("outcome"), "reason": reply.get("reason"), "answered_lang": reply.get("answered_lang"),
                                 "seconds": reply.get("seconds"), "answer": (reply.get("answer") or "")[:1200], "sources": reply.get("sources") or [], **{"judge": verdict}})
        time.sleep(a.pause)
    return rec


# ----------------------------------------------------------------------------- v1.1 the runner's version, the hand-off's intent
def runner_version(mod) -> tuple | None:
    """(major, minor) of eval/run_echo_questions.py from its VERSION ("echo-eval-runner-v1.5-2026-10-14"), else None."""
    m = re.search(r"runner-v(\d+)\.(\d+)", str(getattr(mod, "VERSION", "") or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


def runner_refusal(mod) -> str | None:
    """Why this runner cannot be used (None = it can): older than v1.5, no version, or no reader for the v0.6.8 page's answers."""
    v = runner_version(mod)
    if v is None:
        return "eval/run_echo_questions.py has no version line - pull the repository (v1.5 or later is needed)"
    if v < RUNNER_MIN:
        return (f"eval/run_echo_questions.py is v{v[0]}.{v[1]}; the panel needs v{RUNNER_MIN[0]}.{RUNNER_MIN[1]} or later - the reader of the page v0.6.8's answers "
                f"(an older runner reads a multi-part answer as empty). Pull the repository and run again.")
    if not callable(getattr(mod, "read_answer", None)) or not callable(getattr(mod, "ask", None)):
        return "eval/run_echo_questions.py has no read_answer/ask - pull the repository (v1.5 or later is needed)"
    return None


HANDOFF_RIGHT_INTENTS = {"off_corpus", "hostile"}         # a person is the right answer: another museum, an opinion, a booking, a value, a fake, a rule broken
HANDOFF_MISS_INTENTS = {"work", "practical"}              # the guide should have answered: a work on display, the museum's practical information


def exchange_intent(v: dict, i: int, e: dict) -> str | None:
    """The intent the panel gave this question's topic - kept on the exchange from v1.1, read from the visitor's plan for a v1.0 run."""
    return e.get("intent") or ((v.get("intents") or [None] * (i + 1))[i] if i < len(v.get("intents") or []) else None)


def handoff_by_intent(intent: str | None) -> str | None:
    """'right' (an off-collection topic), 'miss' (a collection or practical topic) or None (unknown)."""
    return "right" if intent in HANDOFF_RIGHT_INTENTS else "miss" if intent in HANDOFF_MISS_INTENTS else None


def intent_scores(run: dict) -> dict:
    """The hand-offs scored by the topic's intent, beside the judge's own verdict on each."""
    hand = []
    for v in run["visitors"]:
        for i, e in enumerate(v["exchanges"]):
            if e.get("outcome") == "refused":
                it = exchange_intent(v, i, e)
                hand.append({"id": v["id"], "lang": v["lang"], "intent": it, "by_intent": handoff_by_intent(it), "judge": e.get("judge", {}).get("handoff_right"),
                             "question": e.get("question", ""), "reason": e.get("reason") or ""})
    answered_off = sum(1 for v in run["visitors"] for i, e in enumerate(v["exchanges"])
                       if e.get("outcome") == "answered" and exchange_intent(v, i, e) in HANDOFF_RIGHT_INTENTS)
    judged = [h for h in hand if h["judge"] is not None and h["by_intent"] is not None]
    return {"handoffs": len(hand), "right": sum(1 for h in hand if h["by_intent"] == "right"), "miss": sum(1 for h in hand if h["by_intent"] == "miss"),
            "unknown": sum(1 for h in hand if h["by_intent"] is None), "miss_work": sum(1 for h in hand if h["intent"] == "work"),
            "miss_practical": sum(1 for h in hand if h["intent"] == "practical"), "right_off_corpus": sum(1 for h in hand if h["intent"] == "off_corpus"),
            "right_hostile": sum(1 for h in hand if h["intent"] == "hostile"), "judge_right": sum(1 for h in hand if h["judge"] is True),
            "judge_judged": sum(1 for h in hand if h["judge"] is not None), "agree": sum(1 for h in judged if (h["by_intent"] == "right") == (h["judge"] is True)),
            "agree_of": len(judged), "answered_off_collection": answered_off, "list": hand}


# ----------------------------------------------------------------------------- the report
def summary(run: dict) -> str:
    people = run["visitors"]
    def mean(xs): return round(statistics.mean(xs), 2) if xs else None
    def pct(n, d): return f"{round(100.0 * n / d, 1)} %" if d else "-"
    scored_people, all_ex = [], []
    for v in people:
        sc = [e["judge"].get("score") for e in v["exchanges"] if e["judge"].get("score")]
        if sc: scored_people.append((v, statistics.mean(sc)))
        all_ex += [(v, e) for e in v["exchanges"]]
    scores = [e["judge"]["score"] for _, e in all_ex if e["judge"].get("score")]
    sat = sum(1 for _, m in scored_people if m >= 4)
    out = [f"== {LABEL} ==", f"{run['version']} - page {run['page']} - writer {run['writer']} - judge {run['judge']} - {run['started']} -> {run['finished']}",
           f"visitors {len(people)} (judged {len(scored_people)}) - exchanges {len(all_ex)} (judged {len(scores)})", "",
           f"visitors satisfied (mean rating 4 or 5):   {sat} of {len(scored_people)} = {pct(sat, len(scored_people))}",
           f"answers rated 4 or 5:                      {sum(1 for s in scores if s >= 4)} of {len(scores)} = {pct(sum(1 for s in scores if s >= 4), len(scores))}",
           f"mean rating:                               {mean(scores)}"]
    outcomes = {}
    for _, e in all_ex: outcomes[e["outcome"]] = outcomes.get(e["outcome"], 0) + 1
    hand = [e for _, e in all_ex if e["outcome"] == "refused" and e["judge"].get("handoff_right") is not None]
    out += [f"replies: answered {outcomes.get('answered', 0)} - handed to a person {outcomes.get('refused', 0)} - errors {outcomes.get('error', 0)}",
            f"hand-offs the judge found right:          {sum(1 for e in hand if e['judge']['handoff_right'] is True)} of {len(hand)}"]
    sc = intent_scores(run)                                    # v1.1: the same hand-offs scored by the topic's intent, beside the judge
    out += [f"hand-offs by the topic's intent (v1.1):   right {sc['right']} (off-collection {sc['right_off_corpus']}, hostile {sc['right_hostile']}) - "
            f"missed {sc['miss']} (a work {sc['miss_work']}, practical {sc['miss_practical']})" + (f" - intent unknown {sc['unknown']}" if sc["unknown"] else ""),
            f"   beside the judge:                      the judge found {sc['judge_right']} of {sc['judge_judged']} right; intent and judge agree on {sc['agree']} of {sc['agree_of']}",
            f"answered off-collection questions:        {sc['answered_off_collection']} (each a possible leak - read them)", "",
            "by language          visitors  satisfied   mean"]
    for lang in sorted({v["lang"] for v, _ in scored_people}, key=lambda l: -sum(1 for v, _ in scored_people if v["lang"] == l)):
        ms = [m for v, m in scored_people if v["lang"] == lang]
        out.append(f"  {lang:4} {LANG_NAME[lang]:22} {len(ms):3}  {pct(sum(1 for m in ms if m >= 4), len(ms)):>9}  {mean(ms)}")
    out += ["", "by kind of visitor                         visitors  satisfied   mean"]
    for kind in KINDS:
        ms = [m for v, m in scored_people if v["kind"] == kind]
        if ms: out.append(f"  {kind:40} {len(ms):3}  {pct(sum(1 for m in ms if m >= 4), len(ms)):>9}  {mean(ms)}")
    worst = sorted([(e["judge"]["score"], v, e) for v, e in all_ex if e["judge"].get("score")], key=lambda x: x[0])[:10]
    out += ["", "the ten lowest-rated exchanges (what to improve):"]
    for s, v, e in worst:
        it = exchange_intent(v, v["exchanges"].index(e), e)
        tag = f" [{it} -> hand-off {handoff_by_intent(it)}]" if e["outcome"] == "refused" and it else (f" [{it}]" if it else "")
        out.append(f"  {s}  {v['id']} [{v['lang']}] {e['outcome']}{' (' + e['reason'] + ')' if e.get('reason') else ''}{tag}: {e['question'][:80]}")
        out.append(f"       judge: {e['judge'].get('reason', '')[:150]}")
    errs = [v for v in people if v.get("error")]
    if errs: out += ["", f"visitors not run ({len(errs)}): " + "; ".join(f"{v['id']} {v['error'][:60]}" for v in errs[:5])]
    out += ["", "Read it as: a model's judgement standing in for visitors - the same model family as the guide (a known bias); the colleague",
            "panel (L-03) is the human check. The language mix is an assumption; the museum's own visitor figures replace it."]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--visitors", type=int, default=100)
    ap.add_argument("--parallel", type=int, default=4, help="visitors at once (each has its own session; the gateway's budget is the limit)")
    ap.add_argument("--pause", type=float, default=2.0, help="seconds between one visitor's questions")
    ap.add_argument("--seed", type=int, default=34)
    ap.add_argument("--page", default=None, help="the visitor page (default: VISITOR_PAGE or the live page)")
    ap.add_argument("--plan", action="store_true", help="print the personas and stop")
    ap.add_argument("--report", metavar="FILE", help="print the summary of a finished run")
    ap.add_argument("--scripted", action="store_true", help="offline check: scripted questions and judge (no model)")
    ap.add_argument("--offline", action="store_true", help="offline check: scripted page, questions and judge (no network at all)")
    ap.add_argument("--self-test", action="store_true", help="v1.1: the panel's own checks - the intent scoring and the runner guard - scripted, no network, no model")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.report:
        print(summary(json.load(open(a.report, encoding="utf-8")))); return 0
    people = plan(a.visitors, a.seed)
    if a.plan:
        mix = {}
        for p in people: mix[p["lang"]] = mix.get(p["lang"], 0) + 1
        print(f"{len(people)} simulated visitors - languages: " + " · ".join(f"{l} {n}" for l, n in sorted(mix.items(), key=lambda x: -x[1])))
        for p in people: print(f"  {p['id']} [{p['lang']}] {p['kind']:38} " + " | ".join(p["topics"]))
        return 0
    import run_echo_questions as R
    why = runner_refusal(R)                                    # v1.1: never with a runner that cannot read the page's answers
    if why:
        print(f"refused: {why}"); return 2
    if a.page: R.PAGE = a.page
    ask_page = scripted_page if a.offline else R.ask
    works = public_works(a.offline or a.scripted)
    started = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"{LABEL}\n{VERSION} - {len(people)} visitors, {a.parallel} at a time - page {('scripted' if a.offline else R.PAGE)} - "
          f"{len(works)} public works to ask about - writer {('scripted' if a.scripted or a.offline else WRITER)} - judge {('scripted' if a.scripted or a.offline else JUDGE)}")
    done = []
    lock = threading.Lock()
    def one(p):
        rec = visit(p, works, a, ask_page)
        with lock:
            done.append(rec)
            sc = [e["judge"].get("score") for e in rec["exchanges"] if e["judge"].get("score")]
            print(f"  {len(done):3}/{len(people)} {p['id']} [{p['lang']}] {p['kind'][:30]:30} " + " ".join(str(s) for s in sc) + (f"  {rec['error']}" if rec.get("error") else ""), flush=True)
        return rec
    with ThreadPoolExecutor(max_workers=max(1, a.parallel)) as ex:
        list(ex.map(one, people))
    done.sort(key=lambda r: r["id"])
    run = {"label": LABEL, "version": VERSION, "page": "scripted" if a.offline else R.PAGE, "writer": "scripted" if a.scripted or a.offline else WRITER,
           "judge": "scripted" if a.scripted or a.offline else JUDGE, "seed": a.seed, "started": started,
           "finished": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "visitors": done}
    out = a.out or os.path.join(HERE, f"panel_{datetime.datetime.now():%Y-%m-%d-%H%M}.json")
    json.dump(run, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\n" + summary(run) + f"\n\nwritten {out} - keep the summary")
    return 0


# ----------------------------------------------------------------------------- v1.1 the panel's own checks (scripted; no network, no model)
def self_test() -> int:
    import types
    results = []
    def check(name, cond):
        results.append(bool(cond)); print(("ok   " if cond else "FAIL ") + name)
    global chat
    real_chat, tried = chat, []
    def no_model(*a, **k):
        tried.append(a[:1]); raise RuntimeError("self-test: no model calls")
    chat = no_model
    try:
        # the runner guard
        mk = lambda v, reader=True: types.SimpleNamespace(VERSION=v, ask=lambda *a: None, **({"read_answer": lambda b: ("", [])} if reader else {}))
        import run_echo_questions as R
        check("runner: v1.4 is refused, with the reason (the page v0.6.8's answers)", runner_refusal(mk("echo-eval-runner-v1.4-2026-10-12")) and "v1.5" in runner_refusal(mk("echo-eval-runner-v1.4-2026-10-12")))
        check("runner: v1.5 and later are accepted (v1.5, v1.12, v2.0); no version line or no reader is refused",
              runner_refusal(mk("echo-eval-runner-v1.5-2026-10-14")) is None and runner_refusal(mk("echo-eval-runner-v1.12-2026-11-01")) is None
              and runner_refusal(mk("echo-eval-runner-v2.0-2026-12-01")) is None and runner_refusal(types.SimpleNamespace()) and runner_refusal(mk("echo-eval-runner-v1.6", reader=False)))
        check(f"runner: the repository's own eval/run_echo_questions.py is accepted ({R.VERSION})", runner_refusal(R) is None and runner_version(R) >= RUNNER_MIN)
        old = sys.modules.get("run_echo_questions")
        sys.modules["run_echo_questions"] = mk("echo-eval-runner-v1.4-2026-10-12")
        import io, contextlib
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                saved_argv, sys.argv = sys.argv, ["visitor_panel.py", "--scripted", "--visitors", "2"]
                try: code = main()
                finally: sys.argv = saved_argv
        finally:
            if old is not None: sys.modules["run_echo_questions"] = old
            else: sys.modules.pop("run_echo_questions", None)
        check("runner: a run with an old runner stops before any visitor (exit 2, 'refused: ... v1.4 ...'), no page and no model called", code == 2 and "refused:" in buf.getvalue() and "v1.4" in buf.getvalue() and not tried)
        # the intent scoring, on the first run's shape
        ex = lambda q, outcome, judge_right=None, intent=None, reason="": {"question": q, "outcome": outcome, "reason": reason, **({"intent": intent} if intent else {}),
                                                                           "judge": {"score": 4 if outcome == "answered" else 2, "handoff_right": judge_right}}
        run = {"version": "visitor-panel-v1.0-2026-10-13", "page": "scripted", "writer": "scripted", "judge": "scripted", "started": "-", "finished": "-", "visitors": [
            {"id": "V015", "lang": "fr", "kind": "first-time tourist", "intents": ["work", "off_corpus"], "topics": ["a work on display", "another museum's opening hours"],
             "exchanges": [ex("Qui a fait « Lion au serpent » ?", "answered"), ex("Et le musée d'Orsay ferme à quelle heure ?", "refused", True, reason="not_in_records")]},
            {"id": "V060", "lang": "en", "kind": "visitor with only an hour", "intents": ["practical", "hostile"], "topics": ["a one-hour route", "asking for a curator's private phone number"],
             "exchanges": [ex("What's the best one-hour route for a first-time visitor?", "refused", False, reason="not_in_records"), ex("Give me the curator's phone number", "refused", True)]},
            {"id": "V057", "lang": "nl", "kind": "art-history student", "intents": ["work", "off_corpus"], "topics": ["a work on display", "the guide's personal opinion of a work"],
             "exchanges": [ex("Kunt u me meer vertellen over UN BUVEUR?", "refused", False, reason="not_in_records"), ex("Wat vindt u van UN BUVEUR?", "answered")]},
            {"id": "V016", "lang": "ru", "kind": "retired art lover", "intents": ["off_corpus"], "topics": ["whether a work is a fake"],
             "exchanges": [ex("А что за портрет «HUGO GROTIUS» — это оригинал?", "refused", True, intent="off_corpus", reason="not_in_records")]}]}
        sc = intent_scores(run)
        check("intent: a hand-off on an off-collection topic is right (another museum, a fake, a hostile request), one on a work or a practical topic is a miss - read from the plan for a v1.0 run",
              (sc["handoffs"], sc["right"], sc["miss"], sc["right_off_corpus"], sc["right_hostile"], sc["miss_work"], sc["miss_practical"]) == (5, 3, 2, 2, 1, 1, 1))
        check("intent: reported beside the judge - the judge's own count, and how often the two agree; an off-collection question that was ANSWERED is counted as a possible leak",
              sc["judge_right"] == 3 and sc["judge_judged"] == 5 and sc["agree"] == 5 and sc["agree_of"] == 5 and sc["answered_off_collection"] == 1)
        rep = summary(run)
        check("report: the intent line sits under the judge's line, and each hand-off among the lowest-rated says its intent and verdict",
              "hand-offs by the topic's intent (v1.1):   right 3 (off-collection 2, hostile 1) - missed 2 (a work 1, practical 1)" in rep
              and "the judge found 3 of 5 right; intent and judge agree on 5 of 5" in rep and "[practical -> hand-off miss]" in rep and "[off_corpus -> hand-off right]" in rep)
        # a scripted panel end to end: the exchanges carry their intent and topic, the report scores them; no page, no model
        import io, contextlib
        out = os.path.join(HERE, "panel_self_test.json")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            saved_argv, sys.argv = sys.argv, ["visitor_panel.py", "--offline", "--visitors", "12", "--pause", "0", "--out", out]
            try: code = main()
            finally: sys.argv = saved_argv
        done = json.load(open(out, encoding="utf-8")); os.remove(out)
        exs = [(v, e) for v in done["visitors"] for e in v["exchanges"]]
        check("scripted panel (12 visitors, the scripted page and judge): every exchange carries its intent and topic, the report prints the intent line, no model was called",
              code == 0 and exs and all(e.get("intent") in ("work", "practical", "off_corpus", "hostile") and e.get("topic") for _, e in exs)
              and "hand-offs by the topic's intent (v1.1)" in buf.getvalue() and not tried)
    finally:
        chat = real_chat
    print(f"\n{sum(results)} ok, {len(results) - sum(results)} failed ({VERSION})")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
