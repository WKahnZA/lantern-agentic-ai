r"""evaluate_answers.py - scores a visitor-guide run with the Azure AI Evaluation SDK (F-05 / A22; measurement plan M4).

The runner (eval\run_echo_questions.py) proves the GATE: did the guide answer, refuse, and did the answer carry the record's own
value. This script asks the harder question of every ANSWER the run produced: is each sentence supported by the record it cites?
Three evaluators from the Azure AI Evaluation SDK - Groundedness (the answer against the retrieved record), Relevance (the answer
against the question), Coherence - plus our own rule, citation faithfulness: every number and proper name in the answer must occur
in the cited record's text. Any answer under the threshold is listed beside its record for a person to read: the evaluators flag,
a curator judges.

    pip install azure-ai-evaluation                        (dev box, once; the SDK calls a judge model on the museum's own deployment)
    python eval\evaluate_answers.py --run eval\echo_score.json
    python eval\evaluate_answers.py --run eval\echo_score.json --out eval\echo_eval.json --threshold 4
    python eval\evaluate_answers.py --run eval\echo_score.json --rules-only       (no SDK, no model: the citation rule alone)
    python eval\evaluate_answers.py --run eval\echo_score_24d.json --foundry --estimate   (v0.3: the cost first, nothing sent)
    python eval\evaluate_answers.py --run eval\echo_score_24d.json --foundry              (v0.3: the run in the Foundry project)
    python eval\evaluate_answers.py --low eval\echo_eval_65.json eval\echo_eval_63.json   (v0.4: each low row in full; both files side by side)
    python eval\evaluate_answers.py --run eval\echo_score_72.json --out eval\echo_eval_72.json --foundry   (v0.5: practical answers dated)
    python eval\evaluate_answers.py --run eval\echo_score-rescored.json --answered-on 2026-10-26 --rules-only   (v0.5: the day given)

The judge is the museum's own model deployment (AZURE_OPENAI_ENDPOINT / AZURE_OPENAI_EVAL_DEPLOYMENT, default gpt-5.4), signed in
with your identity - no key. The retrieved records come from the PUBLIC index (the same copy the guide read), fetched by objectId.
Writes --out: per answer the four scores and the verdict; overall the share of answers at or above the threshold (the slide-19 number,
"evaluator-scored"), by language. Nothing here changes the live system.

v0.3 (23 Oct 2026, unit 63; Alex, 10:52: "are we using evaluators in foundry at all?"): --foundry - the three evaluators run in
the museum's Foundry project as Foundry's own built-in evaluators (builtin.groundedness, builtin.relevance, builtin.coherence, on the
same judge deployment), through the Foundry SDK's cloud evaluation (eval\foundry_evals.py), so the run and each answer's scores
appear on the project's Evaluation page. The citation rule is worked out here as before and its result is checked in the same run
by a string check (no model). The cost is printed before anything is sent (--estimate stops there; --max-usd refuses a run priced
above it). The local file and the printed table keep their form, their scores read back from the project; --rules-only is unchanged.
Means and shares are cut, never rounded up (the project's rule; v0.2 rounded them).

v0.4 (23 Oct 2026, unit 65; run 9 in the Foundry project: 13 of 49 answers below 4 for groundedness, 8 of them the four works titled
« Fruits ; Nature morte », judged against ONE record - the question's - while the answer cites four): each answer's context is every
record it cites - for the three evaluators and for the citation rule alike - and nothing else. The run file holds the page's source lines
as text (run_echo_questions.read_answer), not record ids: each cited entry is found in the public copy the guide reads by the page's own
words (src/visitor/app/core.py: a work's title as the page shortens it, with the inventory number the page adds when titles repeat; a
practical entry's name in the page's language). A record the answer does not cite is never added; an entry the copy does not hold is
kept as the line the page wrote, and counted. An answer that NAMES a work it does not cite (its inventory number, or its title in
quotation marks) is listed as a guide finding. The evaluators, their instructions and the threshold do not change. The reasons are kept
whole (v0.3 cut them at 300 characters); --low prints each row below the threshold in full, and several files' figures side by side,
each with the context it used. A file written by an earlier version is never overwritten: its figures stand as measured.

v0.5 (26 Oct 2026, unit 72; run 12: the guide answered « Y a-t-il une grève demain ? » with « Le musée est fermé le mardi 27 octobre
2026 » and the evaluators scored it groundedness 2 and relevance 2 - nothing told them the guide answered on Monday 26 October, so the
date looked unsupported, and the citation rule missed « 27 » for the same reason): a practical answer's context - a practical question's,
or any answer citing a practical entry - begins with the day the page answered, in the museum's time (Europe/Paris), as the guide was
given it: the guide's own line for that day (today_line, read from src/agents/echo_v0.py) and, for an answer in another language, the
same two dates as the guide writes them in it. The day is the run file's run_at (UTC, written when the run ended), or --answered-on when
that is not the day (a rescored file; a run across midnight in Paris). The citation rule reads the same context, so the day's numbers
pass. A work's answer is unchanged, and so are the evaluators, their instructions and the threshold. The printed context line says the
day, where it came from and the numbers it gives the rule. A file written by an earlier version (v0.4's too) is never overwritten.
"""
from __future__ import annotations
import argparse, datetime, importlib.util, json, os, re, statistics, sys, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import foundry_evals as fe                       # noqa: E402  v0.3: the Foundry project's evaluation runs (standard library only until used)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
VERSION = "echo-evaluate-answers-v0.5-2026-10-26"   # v0.5 (26 Oct 2026, unit 72): a practical answer's context begins with the day the page answered (Europe/Paris, from the run file's run_at or --answered-on), as the guide was given it; the citation rule accepts that date's numbers; both said in the printed context line; an earlier version's file (v0.4's too) never overwritten
# v0.4 line kept: VERSION = "echo-evaluate-answers-v0.4-2026-10-23"   # v0.4 (23 Oct 2026, unit 65): each answer's context is every record it cites (the page's source lines, found in the public copy by the page's own words), for the three evaluators and the citation rule alike; a work named but not cited listed as a guide finding; the reasons kept whole; --low; an earlier version's file never overwritten
# v0.3 line kept: VERSION = "echo-evaluate-answers-v0.3-2026-10-23"   # v0.3 (23 Oct 2026, unit 63): --foundry - the three evaluators as Foundry's built-in evaluators in the museum's Foundry project (cloud evaluation), visible on its Evaluation page; the citation rule's result in the same run; --estimate and --max-usd; means and shares cut, never rounded up
# v0.2 line kept: VERSION = "echo-evaluate-answers-v0.2-2026-10-12"   # v0.2: the judge model (gpt-5.4) refuses max_tokens / a fixed temperature - the SDK's is_reasoning_model=True (verified: azure-ai-evaluation source, fix of Jan 2026) plus a shim on the client for any path the SDK missed (seen live 12 Oct: 400 "Unsupported parameter: max_tokens")
PUBLIC_ENDPOINT = os.environ.get("SEARCH_PUBLIC_ENDPOINT", "https://srch-museum-public-frc.search.windows.net")
PUBLIC_INDEX = os.environ.get("SEARCH_PUBLIC_INDEX", "museum-public")
AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT", "https://aif-museum-demo.openai.azure.com/")
EVAL_DEPLOYMENT = os.environ.get("AZURE_OPENAI_EVAL_DEPLOYMENT", os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME", "gpt-5.4"))


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()
    s = s.replace("\u2019", "'")
    return re.sub(r"\s+", " ", s)


def record_text(h: dict) -> str:
    """A public record's text as the evaluators read it (as v0.3 read it): its title, author, date, content and location."""
    return " · ".join(str(h.get(k) or "") for k in ("title", "author", "date", "content", "location"))


COPY_FIELDS = ["objectId", "title", "author", "date", "content", "location", "inventory", "record_type"]
COPY_PAGE = 1000


def public_copy() -> list[dict]:
    """v0.4: the public copy the guide reads (the same index, the same text), read whole - a few hundred records, one or two pages:
    each record's id, title, inventory number, kind (object or info), date and text. Read only; nothing is sent."""
    from azure.identity import DefaultAzureCredential
    from azure.search.documents import SearchClient
    client = SearchClient(PUBLIC_ENDPOINT, PUBLIC_INDEX, DefaultAzureCredential(process_timeout=60))
    out, skip = [], 0
    while True:
        page = list(client.search(search_text="*", select=COPY_FIELDS, top=COPY_PAGE, skip=skip))
        for h in page:
            out.append({"objectId": h.get("objectId"), "title": h.get("title") or "", "inventory": h.get("inventory") or "",
                        "kind": (h.get("record_type") or "object"), "date": h.get("date") or "", "text": record_text(h)})
        if len(page) < COPY_PAGE:
            return out
        skip += COPY_PAGE


# ----------------------------------------------------------------------------- v0.4: every record the answer cites
CONTEXT_V03 = "the question's record"                    # what v0.2 and v0.3 gave the evaluators (the run file's `ref`)
CONTEXT_V04 = "every cited record"
CONTEXT_LINES = "the answer's source lines as written (the public copy could not be read)"
VISITOR_CORE = os.path.join(REPO, "src", "visitor", "app", "core.py")
TITLE_MIN_CHARS = 12          # a title named in quotation marks counts as naming a work only from this length (« Paysage » is a word too)
QUOTED = re.compile(r"«\s*([^«»]{4,400}?)\s*»|“([^“”]{4,400}?)”|„([^„“”]{4,400}?)[“”]|\"([^\"]{4,400}?)\"|「([^「」]{4,400}?)」|『([^『』]{4,400}?)』")
_EAST_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def norm(s) -> str:
    """How a page line and a record are compared: letter case, the curly apostrophe and spacing (a no-break space included) do not count."""
    s = unicodedata.normalize("NFC", str(s or "")).replace("\u2019", "'").replace("\u02bc", "'")
    return re.sub(r"\s+", " ", s).strip().casefold()


def _short_title_here(title, n: int = 200) -> str:
    """The page's rule (core.short_title), for a run where the page's module cannot be loaded."""
    t = str(title or "").split(";")[0].strip()
    t = re.sub(r"\s*\(Titre .*?\)\s*", " ", t).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def page_words(path: str = VISITOR_CORE) -> dict:
    """v0.4: the visitor page's own words, read from its code, so a source line is read the way the page wrote it: how it shortens a
    work's title (short_title), how it names a practical entry in each of its twelve languages (INFO_LINE, info_name) and the labels
    of its Where / Source / Image lines. Without the module (it needs markupsafe), the title rule is applied here and a practical entry
    is known by its French name only - the run says so."""
    try:
        spec = importlib.util.spec_from_file_location("mnar_visitor_core_for_eval", path)
        core = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(core)
        labels = sorted({norm(v) for k in ("where", "source", "image") for v in core.S[k].values()}, key=len, reverse=True)
        return {"source": "the visitor page's code", "short_title": lambda t: core.short_title(t, 200), "langs": list(core.LANGS),
                "info_names": lambda title: [(core.INFO_LINE[l][0], core.info_name(title, l)) for l in core.LANGS if l in core.INFO_LINE],
                "labels": labels}
    except Exception as ex:                                       # the page's module cannot be read here: the rule below, French names only
        return {"source": f"this script's own rule (the page's code could not be read: {type(ex).__name__})", "short_title": _short_title_here,
                "langs": ["fr"], "info_names": lambda title: [("Informations pratiques MNAR", " ".join(str(title or "").split()))],
                "labels": ["source", "où", "where", "image"]}


def _inv_pattern(inv: str):
    """A record's inventory number as it may be written in an answer: whole (« 1996 2 1 » is not inside « 1996 2 15 »). A number of
    four digits or fewer alone is a year as often as a number, so it is never looked for."""
    v = norm(inv)
    if len(v) < 3 or re.fullmatch(r"\d{1,4}", v):
        return None
    return re.compile(r"(?<![0-9a-z])" + re.escape(v).replace("\\ ", " ?") + r"(?![0-9a-z])")   # 「1996 2 13」 may be written 1996213


class PublicCopy:
    """v0.4: the public copy, indexed the way the page names its records: a work by its title as the page shows it (with the inventory
    number when titles repeat), a practical entry by its name in the page's language."""

    def __init__(self, records: list[dict], words: dict):
        self.records, self.words = [r for r in records if r.get("objectId")], words
        self.by_id = {r["objectId"]: r for r in self.records}
        self.by_shown, self.by_title, self.info, self.inventories = {}, {}, [], []
        for r in self.records:
            if (r.get("kind") or "object") == "info":
                pats = {norm(base) + " — " + norm(name) for base, name in words["info_names"](r.get("title")) if name}
                self.info.append((r, sorted(pats, key=len, reverse=True)))
                continue
            shown = norm(words["short_title"](r.get("title")))
            if shown:
                self.by_shown.setdefault(shown, []).append(r)
            for t in {norm(r.get("title")), shown}:
                if len(t) >= TITLE_MIN_CHARS:
                    self.by_title.setdefault(t, []).append(r)
            pat = _inv_pattern(r.get("inventory") or "")
            if pat is not None:
                self.inventories.append((r, pat))
        self.shown_longest = sorted(self.by_shown, key=len, reverse=True)

    def entry(self, line: str, question_ref=None) -> tuple[str, object]:
        """One source line -> ("record", record) · ("ambiguous", candidates) · ("label", None): a Where / Source / Image line ·
        ("unknown", None): a title line the copy does not hold."""
        L = norm(line)
        for t in self.shown_longest:                              # a title line: the title as the page shows it, then « · date », « · N° … »
            if L == t or L.startswith(t + " · "):
                cands = self.by_shown[t]
                if len(cands) == 1:
                    return "record", cands[0]
                rest = L[len(t):]
                by_inv = [r for r in cands if (r.get("inventory") and _inv_pattern(r["inventory"]) is not None
                                               and _inv_pattern(r["inventory"]).search(rest))]
                if len(by_inv) == 1:
                    return "record", by_inv[0]
                mine = [r for r in cands if question_ref and r["objectId"] == question_ref]
                if len(mine) == 1 and not by_inv:                 # the page named no number: the question's own work, when it has this title
                    return "record", mine[0]
                parts = set(rest.split(" · "))
                by_date = [r for r in cands if r.get("date") and norm(r["date"]) in parts]
                if len(by_date) == 1 and not by_inv:
                    return "record", by_date[0]
                return "ambiguous", by_inv or cands
        best = None
        for r, pats in self.info:                                 # a practical entry: « MNAR practical information — <name>, updated … »
            for p in pats:
                if p in L and (best is None or len(p) > best[0]):
                    best = (len(p), r)
                    break
        if best:
            return "record", best[1]
        if any(L.startswith(lb + " ") or L == lb for lb in self.words["labels"]):
            return "label", None
        return "unknown", None

    def cited(self, lines: list, question_ref=None) -> tuple[list[dict], list[str]]:
        """The records an answer cites, in the page's order (each once), and the entries the copy does not hold (as the page wrote them)."""
        recs, missing, seen = [], [], set()
        for line in lines or []:
            kind, got = self.entry(line, question_ref)
            if kind == "record":
                if got["objectId"] not in seen:
                    seen.add(got["objectId"]); recs.append(got)
            elif kind in ("ambiguous", "unknown"):
                missing.append(" ".join(str(line).split()))
        return recs, missing

    def named_not_cited(self, answer: str, cited_ids: set) -> list[dict]:
        """A work the answer names but does not cite: its inventory number in the answer, or its title in quotation marks (at least
        TITLE_MIN_CHARS characters). Listed as a guide finding; never added to the context."""
        a = norm(str(answer or "").translate(_EAST_DIGITS))
        out, seen = [], set()
        for r, pat in self.inventories:
            if r["objectId"] not in cited_ids and r["objectId"] not in seen and pat.search(a):
                seen.add(r["objectId"])
                out.append({"named": r.get("inventory"), "by": "inventory number", "records": [_brief(r)]})
        cited_titles = {norm(self.by_id[i].get("title")) for i in cited_ids if i in self.by_id}
        cited_titles |= {norm(self.words["short_title"](self.by_id[i].get("title"))) for i in cited_ids if i in self.by_id}
        for m in QUOTED.finditer(str(answer or "")):
            q = norm(next(g for g in m.groups() if g))
            recs = [r for r in self.by_title.get(q, []) if r["objectId"] not in cited_ids]
            if q in cited_titles or not recs or all(r["objectId"] in seen for r in recs):
                continue
            seen.update(r["objectId"] for r in recs)
            out.append({"named": next(g for g in m.groups() if g).strip(), "by": "title in quotation marks", "records": [_brief(r) for r in recs]})
        return out


def _brief(r: dict) -> dict:
    return {"objectId": r.get("objectId"), "title": r.get("title") or "", "inventory": r.get("inventory") or "", "kind": r.get("kind") or "object"}


def cited_label(c: dict) -> str:
    return (c.get("title") or c.get("objectId") or "?") + (f" ({c['inventory']})" if c.get("inventory") else "") + \
        (" [practical]" if c.get("kind") == "info" else "")


def context_of(recs: list[dict], missing: list[str]) -> tuple[str, str]:
    """(the context for the citation rule - every cited record whole -, the context for the evaluators - each record at most
    fe.CONTEXT_CHARS characters, as v0.3 gave one). An entry the copy does not hold is kept as the page wrote it."""
    whole = [r["text"] for r in recs] + list(missing)
    cut = [r["text"][:fe.CONTEXT_CHARS] for r in recs] + list(missing)
    return "\n\n".join(x for x in whole if x), "\n\n".join(x for x in cut if x)


def _older(version) -> bool:
    """A result file written by v0.1-v0.3 (its context was the question's record)."""
    m = re.match(r"echo-evaluate-answers-v0\.(\d+)", str(version or ""))
    return bool(m) and int(m.group(1)) < 4


# ----------------------------------------------------------------------------- v0.5: the day the page answered
GUIDE_CODE = os.path.join(REPO, "src", "agents", "echo_v0.py")
DAY_FROM_RUN = "the run file's run_at, when the run ended"
DAY_FROM_ARG = "--answered-on"
_DAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def _before(version, minor: int) -> bool:
    """v0.5: a result file written by a version before v0.<minor> (v0.4's files have no day: before 5)."""
    m = re.match(r"echo-evaluate-answers-v0\.(\d+)", str(version or ""))
    return bool(m) and int(m.group(1)) < minor


def _another_out(run_path: str, out_path: str) -> str:
    """v0.5: the --out to suggest when --out holds an earlier version's figures: the run file's own name (echo_score_72.json gives
    echo_eval_72.json), or the file's name marked v05 when that one is taken too."""
    b = os.path.basename(run_path or "")
    cand = "echo_eval" + b[len("echo_score"):] if b.startswith("echo_score") else ""
    if not cand or cand == os.path.basename(out_path) or os.path.exists(os.path.join(os.path.dirname(os.path.abspath(out_path)), cand)):
        cand = os.path.splitext(os.path.basename(out_path))[0] + "_v05.json"
    return cand


def guide_clock(path: str = GUIDE_CODE):
    """v0.5: the guide's own clock, read from its code (src/agents/echo_v0.py: paris_now, today_line, clock_date) the way page_words
    reads the page's words, so the day is written exactly as the guide was given it. None when the module cannot be read: then this
    script's copy of the same rule and of the same English line (the answer's own language left out) - the run says so."""
    try:
        spec = importlib.util.spec_from_file_location("mnar_guide_clock_for_eval", path)
        guide = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guide)
        if not all(callable(getattr(guide, n, None)) for n in ("paris_now", "today_line", "clock_date")):
            return None
        return guide
    except Exception:
        return None


def _paris_here(now_utc: datetime.datetime) -> datetime.datetime:
    """The guide's rule (echo_v0.paris_now), for a run where its module cannot be read: UTC+1, and UTC+2 from the last Sunday of March
    to the last Sunday of October, at 01:00 UTC."""
    def last_sunday(month: int) -> datetime.datetime:
        d = datetime.datetime(now_utc.year, month + 1, 1, 1, tzinfo=datetime.timezone.utc) - datetime.timedelta(days=1)
        return d - datetime.timedelta(days=(d.weekday() - 6) % 7)
    summer = last_sunday(3) <= now_utc < last_sunday(10)
    return (now_utc + datetime.timedelta(hours=2 if summer else 1)).replace(tzinfo=None)


def _en_date(d: datetime.date) -> str:
    return f"{_DAYS_EN[d.weekday()]} {d.day} {_MONTHS_EN[d.month - 1]} {d.year}"


def answered_on(run: dict, given=None, guide=None):
    """v0.5: the day the page answered, in the museum's time (Europe/Paris): --answered-on when given, else the day of the run file's
    run_at (UTC, written when the run ended). None when neither is there: practical answers are then evaluated without it, as by v0.4,
    and the run says so. A run across midnight in Paris, or a rescored file (its run_at is the rescoring), takes --answered-on."""
    if given:
        day, src = datetime.date.fromisoformat(str(given)), DAY_FROM_ARG
    else:
        at = str(run.get("run_at") or "")
        try:
            utc = datetime.datetime.strptime(at[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            return None
        paris = guide.paris_now(utc) if guide is not None else _paris_here(utc)
        day, src = paris.date(), f"{DAY_FROM_RUN}: {at[:16]} UTC, {paris:%H:%M} in Paris"
    return {"day": day.isoformat(), "date": _en_date(day), "from": src}


def day_line(day: str, lang=None, guide=None) -> str:
    """v0.5: what begins a practical answer's context - the guide's own line for that day (today and tomorrow, museum time, Paris) and,
    for an answer in another of the twelve languages, the same two dates as the guide writes them in it."""
    d = datetime.date.fromisoformat(day)
    t = d + datetime.timedelta(days=1)
    if guide is None:
        return f"Today is {_en_date(d)} and tomorrow is {_en_date(t)} (museum time, Paris)."
    line = guide.today_line(day)
    if lang and lang != "en" and lang in (getattr(guide, "CLOCK_DATE_FMT", None) or {}):
        line += f" ({lang}: {guide.clock_date(d, lang)} · {guide.clock_date(t, lang)})"
    return line


def day_numbers(day: str) -> list[str]:
    """v0.5: the numbers the day line gives the citation rule - the two days and the year (two years on 31 December)."""
    d = datetime.date.fromisoformat(day)
    t = d + datetime.timedelta(days=1)
    return sorted({str(d.day), str(t.day), str(d.year), str(t.year)}, key=lambda x: (len(x), x))


def is_practical(r: dict, recs: list) -> bool:
    """v0.5: a practical answer - a practical question's, or any answer citing a practical entry (run 12's off-corpus answer cited
    the opening hours and the closing days). A work's answer is not one: its context is unchanged."""
    return r.get("kind") == "practical" or any((x.get("kind") or "object") == "info" for x in recs or [])


def _day_words(out: dict) -> str:
    """v0.5: the day the page answered, as the printed context line says it (nothing for a file from v0.4 or before)."""
    if "answered_on" not in out:
        return ""
    d = out.get("answered_on")
    if not d:
        return "; the day the page answered is not known (no run_at, no --answered-on): practical answers without it, as by v0.4"
    n = d.get("practical_answers") or 0
    return (f"; {n} practical answer{'' if n == 1 else 's'} begin{'s' if n == 1 else ''} with the day the page answered, {d['date']} "
            f"(Europe/Paris, from {d['from']}), as the guide was given it, and the citation rule accepts that date's numbers "
            f"({', '.join(day_numbers(d['day']))}); v0.4's files gave no day: their figures stand as measured")


def citation_faithfulness(answer: str, context: str) -> dict:
    """Our own rule, no model: every number (years, measures, prices) and every capitalised proper name of two letters or more in
    the answer must occur in the record's text. Eastern Arabic digits are normalised. Returns the unsupported items."""
    a = fold(answer).translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    c = fold(context)
    numbers = set(re.findall(r"\b\d{2,4}\b", a))
    missing_numbers = sorted(n for n in numbers if n not in c)
    names = set(re.findall(r"\b[A-Z][a-zA-Zà-ÿ'\-]{2,}\b", str(answer or "")))
    stop = {"The", "This", "These", "Those", "Its", "His", "Her", "Their", "Musée", "National", "Arts", "Réunis", "MNAR", "Palais", "Aile", "Source", "Yes", "No", "Not", "It", "There", "Here"}
    missing_names = sorted(n for n in names if n not in stop and fold(n) not in c)
    ok = not missing_numbers and len(missing_names) <= 1          # one unknown capitalised word is a translation artefact, two is an invention
    return {"faithful": ok, "missing_numbers": missing_numbers, "missing_names": missing_names}


REASONING_JUDGE = os.environ.get("EVAL_REASONING_MODEL", "1").strip().lower() not in ("0", "false", "no")   # gpt-5.x: max_completion_tokens, no fixed temperature


def _reasoning_shim():
    """v0.2: the judge's model refuses the classic parameters (max_tokens, temperature 0). The SDK's is_reasoning_model flag handles
    the paths it knows; this shim catches the rest at the client - max_tokens becomes max_completion_tokens, a fixed temperature /
    top_p is dropped. Installed once; harmless when nothing needs it."""
    try:
        from openai.resources.chat import completions as _c
    except Exception:
        return
    def fix(kw):
        if "max_tokens" in kw:
            kw["max_completion_tokens"] = kw.pop("max_tokens")
        for k in ("temperature", "top_p", "presence_penalty", "frequency_penalty"):
            kw.pop(k, None)
        return kw
    for name, is_async in (("AsyncCompletions", True), ("Completions", False)):
        cls = getattr(_c, name, None)
        if cls is None or getattr(cls, "_mnar_shim", False):
            continue
        orig = cls.create
        if is_async:
            async def create(self, *a, _orig=orig, **kw):
                return await _orig(self, *a, **fix(kw))
        else:
            def create(self, *a, _orig=orig, **kw):
                return _orig(self, *a, **fix(kw))
        cls.create = create; cls._mnar_shim = True


def sdk_evaluators():
    """The Azure AI Evaluation SDK's three judges on the museum's own model deployment; None when the SDK is not installed."""
    try:
        from azure.ai.evaluation import GroundednessEvaluator, RelevanceEvaluator, CoherenceEvaluator
        from azure.identity import DefaultAzureCredential
    except ImportError:
        return None
    cfg = {"azure_endpoint": AOAI_ENDPOINT, "azure_deployment": EVAL_DEPLOYMENT}
    cred = DefaultAzureCredential(process_timeout=90)
    extra = {"is_reasoning_model": True} if REASONING_JUDGE else {}
    if REASONING_JUDGE:
        _reasoning_shim()
    def make(cls):
        try:
            return cls(model_config=cfg, credential=cred, **extra)
        except TypeError:                       # an SDK build without the flag: the shim alone carries it
            return cls(model_config=cfg, credential=cred)
    return {"groundedness": make(GroundednessEvaluator), "relevance": make(RelevanceEvaluator), "coherence": make(CoherenceEvaluator)}


def score_of(result: dict, key: str):
    for k in (key, f"gpt_{key}", f"{key}_score"):
        if k in result:
            try: return float(result[k])
            except (TypeError, ValueError): pass
    return None


def _row_line(i: int, row: dict) -> str:
    g = row.get("groundedness")
    rec = f" rec={len(row['cited'])}" if "cited" in row else ""          # v0.4: how many records the answer cites (its context)
    return f"  {i:3} [{row.get('lang')}] {'ok  ' if row['passes'] else 'READ'} g={g if g is not None else '-'} cit={'ok' if row['citation']['faithful'] else 'MISS'}{rec}  {str(row.get('question') or '')[:60]}"


def _decide(row: dict, threshold: float) -> None:
    scores = [row.get(k) for k in ("groundedness", "relevance", "coherence") if row.get(k) is not None]
    row["passes"] = row["citation"]["faithful"] and (not scores or min(scores) >= threshold)
    row["read_by_a_person"] = not row["passes"]


def _from_foundry(rows: list[dict], got: dict) -> int:
    """v0.3: each answer's three scores and reasons, read back from the project's run by the id it was sent with. Returns how many
    answers came back with a score."""
    n = 0
    for i, row in enumerate(rows, 1):
        res = got.get(f"a{i:02d}") or {}
        hit = False
        for name in fe.GUIDE_EVALUATORS:
            k = next((k for k in res if k == name or k.startswith(name)), None)
            if k is not None:
                row[name] = res[k]["score"]; row[f"{name}_reason"] = res[k]["reason"]
                hit = hit or res[k]["score"] is not None
        k = next((k for k in res if k == "citation_rule" or k.startswith("citation_rule")), None)
        if k is not None:
            row["citation_rule_in_foundry"] = res[k]["passed"]
        n += hit
    return n


def foundry_run(a, rows: list[dict], run: dict, client_factory=None, sleep=time.sleep, clock=time.monotonic):
    """v0.3: the estimate, then (unless --estimate) the evaluation in the Foundry project. Returns (exit code or None, the foundry block)."""
    try:
        proj = fe.project_settings()
    except fe.tn.NamesMissing as ex:
        print(f"NOT SENT: {ex}"); return 1, None
    items = fe.guide_items([{**r, "context": r.get("_context")} for r in rows], context_chars=None)   # v0.4: each record already cut (context_of)
    est = fe.estimate_guide(items, EVAL_DEPLOYMENT)
    usd = est["usd_at_most"]
    print(f"Foundry: project {proj['project']} ({proj['source']}); {est['rows']} answers with their record ({len(rows) - est['rows']} without, kept here); "
          f"3 evaluators on {EVAL_DEPLOYMENT} = {est['calls']} model calls; about {est['tokens_in']:,} tokens in and at most "
          f"{est['tokens_out_at_most']:,} out - at most about USD {fe.tn.cut(usd, 2) if usd is not None else '?'} "
          f"(prices: {est['price_source']}; each evaluator's instructions taken as {fe.PROMPT_CHARS:,} characters; {fe.OUT_TOKENS_CAP} tokens out a "
          f"call, the evaluators' cap); the citation rule's check calls no model; each answer's context: {CONTEXT_V04 if a._copy_read else CONTEXT_LINES} "
          f"(the evaluators, their instructions and the threshold unchanged)"
          + (f"; practical answers begin with the day the page answered, {a._day['date']}" if getattr(a, "_day", None) else ""))   # v0.5
    block = {"project": proj["project"], "endpoint": proj["endpoint"], "estimate": {k: v for k, v in est.items() if k != "price"}}
    if not items:
        print("  nothing to send: no answer has its record"); return 2, block
    if a.estimate:
        print("  nothing sent (--estimate)"); return 0, block
    if usd is None:
        print(f"  NOT STARTED: {est['price_source']} - the cost cannot be checked"); return 3, block
    if usd > a.max_usd:
        print(f"  NOT STARTED: at most about USD {fe.tn.cut(usd, 2)} is above the cap of USD {a.max_usd:.2f} - raise --max-usd"); return 3, block
    ctx_used = CONTEXT_V04 if a._copy_read else CONTEXT_LINES
    name = f"MNAR guide - {os.path.basename(a.run)} ({str(run.get('run_at') or '')[:16]}) - {CONTEXT_V04 if a._copy_read else 'source lines'}"   # v0.4: beside v0.3's run of the same file
    meta = {"unit": "72", "run_file": os.path.basename(a.run), "run_at": str(run.get("run_at") or "")[:40], "runner": VERSION,
            "judge": EVAL_DEPLOYMENT, "threshold": str(int(a.threshold)), "context": ctx_used[:60],
            "answered_on": (getattr(a, "_day", None) or {}).get("day", "")}   # v0.5 (72): unit 72's evaluator; the day the page answered
    try:
        client = (client_factory or fe.openai_client)(proj["endpoint"])
        got = fe.log_runs(client, name, fe.GUIDE_SCHEMA, fe.guide_variants(EVAL_DEPLOYMENT, int(a.threshold)),
                          [{"name": "answers scored by Foundry's evaluators", "items": items}], meta, a.wait, fe.POLL_S, sleep, clock)
    except fe.NotLogged as ex:
        print(f"NOT LOGGED: {ex}"); return 1, block
    except Exception as ex:                                       # the service or the sign-in: said in one line; no file written
        print(f"NOT LOGGED: {type(ex).__name__}: {str(ex)[:300]}"); return 1, block
    r = got["runs"][0]
    back = _from_foundry(rows, r["rows"])
    block.update({"eval_id": got["eval_id"], "eval_name": got["eval_name"], "criteria": got["criteria"],
                  "run": {k: v for k, v in r.items() if k != "rows"}, "answers_scored": back})
    fe.say_run(r)
    return (None if r["status"] == "completed" else 1), block


def context_line(out: dict) -> str:
    """v0.4: the context the run used, said with its figures (23 Oct's v0.3 figures used the question's record; both stand as measured)."""
    c = out.get("cited_records") or {}
    if out.get("context") != CONTEXT_V04:
        return f"context: {out.get('context')}" + _day_words(out)
    nf = c.get("entries_not_found") or 0
    return (f"context: {CONTEXT_V04} - {c.get('answers_one_record')} answers cite one record, {c.get('answers_several_records')} several "
            f"(up to {c.get('most_records')}); {nf} cited {'entry' if nf == 1 else 'entries'} not in the public copy (kept as the page wrote "
            f"{'it' if nf == 1 else 'them'}); {c.get('named_not_cited')} answers name a work they do not cite; the evaluators, their instructions "
            f"and the threshold unchanged (v0.3's files used {CONTEXT_V03}: their figures stand as measured)" + _day_words(out))   # v0.5: the day


def _figures(doc: dict) -> dict:
    rows = doc.get("answers") or []
    th = float(doc.get("threshold") or 4)
    def one(name):
        xs = [x[name] for x in rows if isinstance(x.get(name), (int, float))]
        return {"mean": fe.tn.cut(statistics.mean(xs), 2) if xs else None, "below": sum(1 for v in xs if v < th), "n": len(xs)}
    ver = str(doc.get("version") or "?")
    return {"version": ver, "short": (re.search(r"v\d+\.\d+", ver) or [ver])[0], "context_name": doc.get("context") or (CONTEXT_V03 if _older(ver) else "?"),
            "answered_on": doc.get("answered_on"), "context": (doc.get("context") or (CONTEXT_V03 if _older(ver) else "?")) + (" + the day answered" if doc.get("answered_on") else ""),
            "answers": len(rows), "threshold": th, "citation": sum(1 for x in rows if (x.get("citation") or {}).get("faithful")),
            **{n: one(n) for n in fe.GUIDE_EVALUATORS}}


def low_report(paths: list[str], say=print) -> int:
    """v0.4: every file's figures side by side, each with the context it used; then the FIRST file's rows below its threshold in full -
    the question, the answer, the records cited and each reason whole. Reads files only."""
    docs = []
    for p in paths:
        try:
            docs.append((os.path.basename(p), json.load(open(p, encoding="utf-8"))))
        except (OSError, ValueError) as ex:
            say(f"cannot read {p}: {type(ex).__name__}"); return 2
    figs = [(n, _figures(d)) for n, d in docs]
    w = max(len(n) for n, _ in figs)
    wc = max(len(f["context"]) for _, f in figs)
    say("== paste these lines ==")
    say(f"{'file':{w}}  version  {'context':{wc}}  answers  {'groundedness':22}  {'relevance':22}  {'coherence':22}  citation rule")
    for n, f in figs:
        cell = lambda e: (f"{e['mean']} ({e['below']} below {int(f['threshold'])})" if e["n"] else "not scored")
        say(f"{n:{w}}  {f['short']:7}  {f['context']:{wc}}  {f['answers']:7}  {cell(f['groundedness']):22}  {cell(f['relevance']):22}  "
            f"{cell(f['coherence']):22}  {f['citation']} of {f['answers']}")
    name, doc = docs[0]
    f0 = figs[0][1]
    th = f0["threshold"]
    low = [x for x in doc.get("answers") or [] if any(isinstance(x.get(k), (int, float)) and x[k] < th for k in fe.GUIDE_EVALUATORS)]
    say(f"\n{name}: {len(low)} answer{'' if len(low) == 1 else 's'} below {int(th)} on an evaluator - context: {f0['context_name']}"
        + ("; the reasons as that version kept them (300 characters at most)" if _older(f0["version"]) else "; the reasons whole")
        + (f"; practical answers began with the day the page answered, {f0['answered_on']['date']}" if f0.get("answered_on") else ""))   # v0.5
    for i, x in enumerate(low, 1):
        say(f"\n{i:2}. [{x.get('lang')}] {x.get('question')}")
        say(f"    answer: {' '.join(str(x.get('answer') or '').split())}")
        if "cited" in x:
            say(f"    records cited ({len(x['cited'])}): {'; '.join(cited_label(c) for c in x['cited']) or 'none found'}"
                + (f"; not in the public copy: {'; '.join(x['cited_not_found'])}" if x.get("cited_not_found") else ""))
        else:
            say(f"    context: {CONTEXT_V03} ({x.get('ref') or 'none'})")
        if x.get("answered_on"):                                  # v0.5: a practical answer's context began with the day
            say(f"    the day answered: {_en_date(datetime.date.fromisoformat(x['answered_on']))} (Europe/Paris) - its context began with it")
        lowk = [k for k in fe.GUIDE_EVALUATORS if isinstance(x.get(k), (int, float)) and x[k] < th]
        for k in lowk:                                            # each score below the threshold with its reason, whole
            say(f"    {k} {x[k]}: {' '.join(str(x.get(f'{k}_reason') or '').split())}")
        rest = [f"{k} {x[k]}" for k in fe.GUIDE_EVALUATORS if k not in lowk and x.get(k) is not None]
        if rest:
            say(f"    {' · '.join(rest)}")
        cf = x.get("citation") or {}
        miss = (cf.get("missing_numbers") or []) + (cf.get("missing_names") or [])
        say(f"    citation rule: " + (f"MISS (not in the context: {', '.join(miss)})" if not cf.get("faithful") else
                                     "ok" + (f" (one word not in the context, allowed: {', '.join(miss)})" if miss else "")))
        for nn in x.get("named_not_cited") or []:
            say(f"    named, not cited: {nn['named']} ({nn['by']})")
    return 0


def main(argv=None, public=None, client_factory=None, sleep=time.sleep, clock=time.monotonic) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=os.path.join(HERE, "echo_score.json"))
    ap.add_argument("--out", default=os.path.join(HERE, "echo_eval.json"))
    ap.add_argument("--threshold", type=float, default=4.0, help="an evaluator score (1-5) at or above which an answer passes")
    ap.add_argument("--rules-only", action="store_true", help="no SDK, no model: the citation rule alone")
    ap.add_argument("--foundry", action="store_true", help="v0.3: the three evaluators in the Foundry project (cloud evaluation), visible there")
    ap.add_argument("--estimate", action="store_true", help="v0.3, with --foundry: the cost only; nothing sent")
    ap.add_argument("--max-usd", type=float, default=5.0, help="v0.3, with --foundry: refuse a run priced above this")
    ap.add_argument("--wait", type=int, default=fe.WAIT_S, help="v0.3, with --foundry: seconds to wait for the run")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--answered-on", metavar="YYYY-MM-DD", help="v0.5: the day the page answered (museum time), when the run file's run_at is not it - a rescored file, a run across midnight in Paris")
    ap.add_argument("--low", nargs="+", metavar="FILE", help="v0.4: the first result file's rows below its threshold, in full; every file's figures side by side, each with the context it used")
    a = ap.parse_args(argv)
    if a.low:
        if a.foundry or a.rules_only or a.estimate:
            print("--low reads result files only: give it alone"); return 2
        return low_report(a.low)
    if a.foundry and a.rules_only:
        print("choose one: --foundry (the evaluators in the Foundry project) or --rules-only (the citation rule alone)"); return 2
    if a.estimate and not a.foundry:
        print("--estimate goes with --foundry"); return 2
    if a.answered_on:                                             # v0.5
        try:
            datetime.date.fromisoformat(a.answered_on)
        except ValueError:
            print("--answered-on takes a date: 2026-10-26"); return 2
    if a.foundry and (a.threshold != int(a.threshold) or not 1 <= a.threshold <= 5):
        print("with --foundry the threshold is a whole score from 1 to 5 (Foundry's evaluators take a whole pass mark)"); return 2
    if not a.estimate and os.path.exists(a.out):                  # v0.4: an earlier version's figures stand as measured - never written over
        try:
            prev = json.load(open(a.out, encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
        if isinstance(prev, dict) and _before(prev.get("version"), 5):   # v0.5: v0.4's files too - their practical answers had no day
            ctx = CONTEXT_V03 if _older(prev.get("version")) else f"{prev.get('context') or CONTEXT_V04}, without the day the page answered"
            print(f"NOT STARTED: {os.path.basename(a.out)} holds {prev.get('version')}'s figures ({ctx} as context) - they stand as "
                  f"measured and are never written over: give another --out, for example --out {_another_out(a.run, a.out)}"); return 2
    run = json.load(open(a.run, encoding="utf-8"))
    answered = [r for r in run.get("results", []) if r.get("outcome") == "answered" and r.get("answer")]
    if a.limit: answered = answered[:a.limit]
    print(f"run: {run.get('run_at')} on {run.get('page')} - {len(run.get('results', []))} questions, {len(answered)} answered - {VERSION}")
    if not answered:
        print("nothing to evaluate"); return 0
    guide = guide_clock()                                          # v0.5: the day the page answered, as the guide was given it
    day = a._day = answered_on(run, a.answered_on, guide)
    if day:
        print(f"the day the page answered: {day['date']} (Europe/Paris, from {day['from']}) - a practical answer's context begins with it, "
              f"as the guide was given it" + ("" if guide is not None else " (the guide's code could not be read: its English line, written here)"))
    else:
        print("the day the page answered is not known (the run file has no run_at; give --answered-on): practical answers without it, as by v0.4")
    copy, a._copy_read = None, False                               # v0.4: every record each answer cites, from the public copy
    try:
        words = page_words()
        copy = PublicCopy((public or public_copy)(), words)
        a._copy_read = True
        n_info = sum(1 for r in copy.records if r.get("kind") == "info")
        print(f"the public copy read: {len(copy.records)} records ({len(copy.records) - n_info} works, {n_info} practical entries); "
              f"source lines read with {words['source']}")
    except Exception as ex:
        print(f"could not read the public copy ({type(ex).__name__}: {str(ex)[:120]}) - each answer is evaluated against its source lines as written")
    evals = None if (a.rules_only or a.foundry) else sdk_evaluators()
    if evals is None and not (a.rules_only or a.foundry):
        print("azure-ai-evaluation not installed - the citation rule alone (pip install azure-ai-evaluation for the three evaluators)")
    rows, findings = [], []
    for i, r in enumerate(answered, 1):
        lines = [str(x) for x in (r.get("sources") or []) if x]
        if copy is not None:                                       # v0.4: every record the answer cites, and nothing else
            recs, missing = copy.cited(lines, r.get("ref"))
            ctx, ctx_eval = context_of(recs, missing) if (recs or missing) else ("", "")
            named = copy.named_not_cited(r["answer"], {x["objectId"] for x in recs})
            used = CONTEXT_V04
        else:
            recs, missing, named = [], [], []
            ctx = ctx_eval = "\n".join(lines)
            used = CONTEXT_LINES
        dated = day is not None and bool(ctx_eval) and is_practical(r, recs)   # v0.5: a practical answer's context begins with the day
        if dated:
            dl = day_line(day["day"], r.get("answered_lang") or r.get("lang"), guide)
            ctx, ctx_eval = dl + "\n\n" + ctx, dl + "\n\n" + ctx_eval
        cf = citation_faithfulness(r["answer"], ctx)
        row = {**{k: r.get(k) for k in ("kind", "lang", "question", "ref", "answer")}, "context": used, "cited": [_brief(x) for x in recs],
               "cited_not_found": missing, "context_chars": len(ctx_eval), "citation": cf}
        if dated:
            row["answered_on"] = day["day"]
        if named:
            row["named_not_cited"] = named
            findings.append({"question": r.get("question"), "lang": r.get("lang"), "named": [n["named"] for n in named],
                             "works": [w for n in named for w in n["records"]], "cited": [cited_label(c) for c in row["cited"]] or missing})
        if evals and ctx_eval:
            for name, ev in evals.items():
                try:
                    kw = {"query": r["question"], "response": r["answer"]}
                    if name == "groundedness": kw["context"] = ctx_eval
                    res = ev(**kw)
                    row[name] = score_of(res, name); row[f"{name}_reason"] = str(res.get(f"{name}_reason") or res.get("reason") or "")   # v0.4: whole
                except Exception as ex:
                    row[name] = None; row[f"{name}_reason"] = f"evaluator failed: {type(ex).__name__}"
            time.sleep(0.3)
        if a.foundry:
            row["_context"] = ctx_eval                            # v0.3: sent to the project with the answer, never written to the file
        else:
            _decide(row, a.threshold)
            print(_row_line(i, row))
        rows.append(row)
    foundry = None
    if a.foundry:
        code, foundry = foundry_run(a, rows, run, client_factory, sleep, clock)
        for row in rows:
            row.pop("_context", None)
        if code is not None and (code != 1 or foundry is None or "run" not in foundry):
            return code                                           # the estimate, a refusal before sending, or no project: no file written
        for i, row in enumerate(rows, 1):
            _decide(row, a.threshold)
            print(_row_line(i, row))
        if foundry["run"]["status"] != "completed":
            print(f"  the scores are not back ({foundry['run']['status']}): the table below is the citation rule alone - look the run up in the portal")
    # the numbers
    def share(n, d): return fe.tn.cut(100.0 * n / d, 1) if d else None
    by = {}
    for L in [None] + sorted({x["lang"] for x in rows}):
        xs = [x for x in rows if L is None or x["lang"] == L]
        g = [x["groundedness"] for x in xs if x.get("groundedness") is not None]
        by["all" if L is None else L] = {"answers": len(xs), "pass": sum(1 for x in xs if x["passes"]), "pass_pct": share(sum(1 for x in xs if x["passes"]), len(xs)),
                                          "citation_faithful_pct": share(sum(1 for x in xs if x["citation"]["faithful"]), len(xs)),
                                          "groundedness_mean": fe.tn.cut(statistics.mean(g), 2) if g else None, "groundedness_min": min(g) if g else None,
                                          "to_read": [x.get("ref") or str(x.get("question") or "")[:40] for x in xs if x["read_by_a_person"]]}   # v0.4: an answer with no record of its own is named by its question (v0.3 failed on it)
    judge = None
    if a.foundry:
        judge = f"{EVAL_DEPLOYMENT} via the Foundry project {foundry['project']} (builtin.groundedness, builtin.relevance, builtin.coherence)"
    elif not (a.rules_only or evals is None):
        judge = f"{EVAL_DEPLOYMENT} via azure-ai-evaluation"
    several = [x for x in rows if len(x["cited"]) > 1]
    cited_summary = {"answers_one_record": sum(1 for x in rows if len(x["cited"]) == 1), "answers_several_records": len(several),
                     "most_records": max([len(x["cited"]) for x in rows] + [0]), "answers_no_record_found": sum(1 for x in rows if not x["cited"]),
                     "entries_not_found": sum(len(x["cited_not_found"]) for x in rows), "named_not_cited": len(findings)}
    out = {"version": VERSION, "run": a.run, "run_at": run.get("run_at"), "page": run.get("page"), "judge": judge,
           "threshold": a.threshold, "evaluated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "context": CONTEXT_V04 if copy is not None else CONTEXT_LINES, "cited_records": cited_summary, "named_not_cited": findings,
           "answered_on": ({**day, "practical_answers": sum(1 for x in rows if x.get("answered_on"))} if day else None),   # v0.5
           "by_language": by, "answers": rows}
    if foundry is not None:
        out["foundry"] = foundry
    json.dump(out, open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\n{'lang':5} {'n':>3} {'pass':>4} {'pass%':>6} {'cite%':>6} {'g.mean':>6} {'g.min':>5}  to read")
    for L, s in by.items():
        print(f"{L:5} {s['answers']:3} {s['pass']:4} {str(s['pass_pct']):>6} {str(s['citation_faithful_pct']):>6} {str(s['groundedness_mean']):>6} {str(s['groundedness_min']):>5}  {', '.join(s['to_read'][:4])}{'…' if len(s['to_read']) > 4 else ''}")
    print(f"\nwritten {a.out} - the 'all' row is slide 19's evaluator-scored number (M4); every 'READ' answer goes to a curator with its record")
    print(context_line(out))
    if findings:
        print(f"works named but not cited - a guide finding, never added to the context ({len(findings)}):")
        for f in findings:
            print(f"  [{f['lang']}] {str(f['question'] or '')[:70]} - named: {'; '.join(str(n) for n in f['named'])} - cited: {'; '.join(f['cited']) or 'nothing'}")
    if foundry is not None:
        def mean_line(name):
            xs = [x[name] for x in rows if x.get(name) is not None]
            at = sum(1 for v in xs if v >= a.threshold)
            return f"{name} mean {fe.tn.cut(statistics.mean(xs), 2)} ({at} of {len(xs)} at {int(a.threshold)} or more)" if xs else f"{name} not back"
        r = foundry["run"]
        print("\n== paste these lines ==")
        print(f"Foundry run {r['status']}: {r['rows_sent']} answers sent to {foundry['project']}; " + "; ".join(mean_line(n) for n in fe.GUIDE_EVALUATORS)
              + f"; citation rule {sum(1 for x in rows if x['citation']['faithful'])} of {len(rows)}")
        print(context_line(out))
        usd = fe.measured_usd(r.get("usage"))
        print(f"evaluation {foundry['eval_id']} · run {r['run_id']} · criteria {foundry['criteria']}"
              + (f" · model use as reported, at the estimate's prices: USD {fe.tn.cut(usd, 4)}" if usd is not None else ""))
        return 0 if r["status"] == "completed" else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
