"""folio_tools.py - Lantern (sample museum: MNAR) - the tools Folio may call (tracker E-03)

Three deterministic functions, written so the model LOOKS THINGS UP instead of guessing them. Each is a plain Python
function with a docstring: Microsoft Agent Framework turns such functions into tools the model can call (folio_v0.py v0.3
registers them). Loupe uses the same functions to check what Folio proposed, so the checker and the proposer share one
definition of "what the date means" and "who the author is".

    lookup_authority(name)        who is this artist? -> the museum's own authority list (data/curated/authorities.json), built
                                  from the collection by data/build_authorities.py; optional Getty ULAN / IdRef identifiers
                                  cached in the same file (no live call in the demo - ADR-012: no external dependency)
    normalise_date(text)          what does this French dating mean? -> earliest / latest year, precision, FR and EN display
    find_similar_objects(query)   how has the museum catalogued comparable objects? -> the RESEARCH index (hybrid search),
                                  read with id-agents (Search Index Data Reader); never the PUBLIC index

Tool rule (ADR-013, design note §3): the tools only READ. Nothing here writes an event, a record or an index.

v0.1.1 (16 Oct 2026, M1 - an object that arrives with no record; design note m1-no-record-test-2026-10-15.md §3): a run may hold
references back from every lookup (FOLIO_WITHHOLD). Unset - every run but the timed test's - nothing changes. The tool definitions the
model sees are unchanged, so TOOLS_VERSION (the agent definition's) stays.

v0.1.2 (19 Oct 2026, unit 29 - M7, Folio p95 at most 20 s): every lookup that leaves the machine has a time limit. The national
catalogue and the comparable objects read their deadline from lookup_deadline() - the one folio_v0.lookups_for() set for the call, else
FOLIO_LOOKUP_TIMEOUT_S from now (a lookup the model asks for) - and no request or retry runs past it: each request of the national
catalogue gets at most the time left, and Folio's one retry (after 2 s) is made only when the time left still holds it. A lookup that
ran out of time says so ("not answered in time", timed_out) and proposes nothing. The national search asks the national catalogue only,
never the sources added on the Sources page (they are Trace's; unit 14). The tools the model sees are unchanged: TOOLS_VERSION stays.

    python src\\agents\\folio_tools.py --authority "Barye"                 # try the lookup
    python src\\agents\\folio_tools.py --date "2e quart 19e siècle"         # try the date normaliser
    python src\\agents\\tests\\test_folio_tools.py                         # offline checks
"""
from __future__ import annotations
import argparse, inspect, json, os, re, threading, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))                        # <repo>/src/agents
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))
AUTHORITIES_FILE = os.environ.get("AUTHORITIES_FILE", os.path.join(REPO_ROOT, "data", "curated", "authorities.json"))
TOOLS_VERSION = "folio-tools-v0.1-2026-10-02"   # the agent definition's tool version (folio_agent metadata): unchanged by v0.1.1 - the tools the model
                                                 # sees (names, parameters, descriptions) are the same, so the registered agent needs no new version

# v0.1.1 (16 Oct 2026) - the timed test (M1) catalogues objects that arrive with no record. For those runs only, eval/m1_intake.py sets
# FOLIO_WITHHOLD in its own child process - never on the agent host, never in the store: the references of each object's own records,
# separated by commas (in the stand-in collection the national catalogue's reference is also the museum copy's objectId). The lookups
# leave them out: no national-catalogue candidate or match, no "use this record", no comparable object. Nothing a person sees names
# what was left out; each removal is printed for the run's log (the evidence that the hold-back fired).
WITHHELD = {r.strip() for r in os.environ.get("FOLIO_WITHHOLD", "").split(",") if r.strip()}

# v0.1.2 - the time limits. Read at each call, so a host setting takes effect without a new image.
LOOKUP_TIMEOUT_DEFAULT_S = 4.0     # FOLIO_LOOKUP_TIMEOUT_S: each lookup that leaves the machine
LOOKUPS_BUDGET_DEFAULT_S = 6.0     # FOLIO_LOOKUPS_BUDGET_S: all of a proposal's lookups together (folio_v0.lookups_for)
REQUEST_CAP_S = 6.0                # one request of the national catalogue, as since 5 Oct - never more than the time left
RETRY_AFTER_S = (2.0,)             # Folio's own retry of the national search (since 5 Oct; Trace's QUICK_RETRIES_S 2/10/30 are not used)
MIN_ATTEMPT_S = 1.0                # a retry is made only if this much time is left after its wait
MIN_REQUEST_S = 0.25               # less time than this left: no new request is started
NOT_IN_TIME = "not answered in time"
_CALL = threading.local()          # the deadline folio_v0.lookups_for() gives a lookup thread (time.monotonic())


def _seconds(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        v = float(raw) if raw else default
    except ValueError:
        return default
    return min(v, 120.0) if v > 0 else default


def lookup_limits() -> tuple[float, float]:
    """(each, total): FOLIO_LOOKUP_TIMEOUT_S (default 4 s) for each lookup that leaves the machine, FOLIO_LOOKUPS_BUDGET_S (default
    6 s) for all of a proposal's lookups together. A value that is not a positive number is ignored (the default stands); at most 120 s."""
    return _seconds("FOLIO_LOOKUP_TIMEOUT_S", LOOKUP_TIMEOUT_DEFAULT_S), _seconds("FOLIO_LOOKUPS_BUDGET_S", LOOKUPS_BUDGET_DEFAULT_S)


def set_lookup_deadline(at: float | None) -> None:
    """folio_v0.lookups_for(): the deadline (time.monotonic()) of the lookup this thread runs; None clears it."""
    _CALL.at = at


def lookup_deadline() -> float:
    """The deadline of the lookup running in this thread: the one lookups_for() set, else each lookup's own limit from now."""
    at = getattr(_CALL, "at", None)
    return at if at is not None else time.monotonic() + lookup_limits()[0]


def _left(deadline: float) -> float:
    return deadline - time.monotonic()


def _bounded_national(sources, deadline: float):
    """The national catalogue as an instance whose every request gets at most the time left before the deadline (and at most
    REQUEST_CAP_S); past the deadline no request starts - it fails as the source layer's own 'unavailable' does, so the search stops
    cleanly. The class-wide setting other users of the source read (Trace) is not changed by this instance."""
    base = sources.JocondeSource
    unavailable = getattr(sources, "SourceUnavailable", RuntimeError)

    class _Bounded(base):
        @property
        def timeout_s(self):
            left = _left(deadline)
            if left <= MIN_REQUEST_S:
                raise unavailable(f"{getattr(self, 'name', 'joconde')}: {NOT_IN_TIME}")
            return min(REQUEST_CAP_S, left)

        @timeout_s.setter
        def timeout_s(self, value):          # a class-wide setting stays the class's; this instance keeps its deadline
            pass
    _Bounded.__name__ = base.__name__
    return _Bounded()


def _consult_in_time(sources, src, q: str, title: str, deadline: float) -> dict:
    """The national search, once, then Folio's one retry only when the time left still holds its wait and a real attempt."""
    try:
        takes_sources = "sources" in inspect.signature(sources.consult).parameters
    except (TypeError, ValueError):
        takes_sources = False
    attempt = 0
    while True:
        attempt += 1
        if takes_sources:
            res = sources.consult(q, sources=[src], retries=(), title=title or None, limit=25)
        else:                                 # an older source layer (or a test's stand-in) has no 'sources': its own list, one try each
            res = sources.consult(q, retries=(), title=title or None, limit=25)
        failed = any(c.get("status") == "unavailable" for c in res.get("consulted") or [])
        if not failed or attempt > len(RETRY_AFTER_S):
            break
        wait = RETRY_AFTER_S[attempt - 1]
        if _left(deadline) < wait + MIN_ATTEMPT_S:            # no retry may run past the limit
            break
        time.sleep(wait)
    res["attempts"] = attempt
    return res


def _mark_in_time(out: dict, deadline: float, limit_s: float) -> dict:
    """A lookup that did not answer and ran out of its time says so: note NOT_IN_TIME, timed_out, and its limit."""
    if _left(deadline) <= MIN_REQUEST_S + 0.05:
        out["note"] = NOT_IN_TIME; out["timed_out"] = True; out["limit_s"] = round(limit_s, 1)
        for c in out.get("consulted") or []:
            if c.get("status") != "ok":
                c["timed_out"] = True
    return out


def withheld(ref) -> bool:
    """True when this reference is held back for this run (FOLIO_WITHHOLD)."""
    return bool(WITHHELD) and str(ref or "").strip() in WITHHELD


def _held_back(where: str, n: int) -> None:
    if n:
        print(f"  Folio tools: {n} held-back record(s) left out of {where} (M1 test)", flush=True)

# ----------------------------------------------------------------------------- names
_ROLE_WORDS = ("attribué à", "atelier de", "entourage de", "d'après", "suiveur de", "école de", "cercle de", "dit", "dite",
               "genre de", "manière de", "copie d'après", "anonyme")


def fold(s: str | None) -> str:
    """lower-case, accents removed, punctuation to spaces - for matching only, never for display"""
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def parse_author(author: str | None) -> dict:
    """Split a catalogue author string into its parts.
    'BARYE Antoine-Louis (1795-1875)'            -> name 'BARYE Antoine-Louis', born 1795, died 1875
    'DURER Albrecht (1471-1528) (attribué à)'    -> ..., qualifier 'attribué à'
    'ANONYME (France, vers 1784)'                -> name 'ANONYME', anonymous True, note 'France, vers 1784'
    'MONET Claude (1840-1926) ; MANET Édouard (1832-1883)' -> the FIRST author; others under 'also'"""
    raw = str(author or "").strip()
    if not raw:
        return {"raw": raw, "name": "", "born": None, "died": None, "qualifier": None, "anonymous": False, "note": None, "also": []}
    parts = [p.strip() for p in re.split(r"\s*;\s*", raw) if p.strip()]
    first, also = parts[0], parts[1:]
    m = re.search(r"\(\s*(\d{4})?\s*[-–]\s*(\d{4})?\s*\)", first)
    born = int(m.group(1)) if m and m.group(1) else None
    died = int(m.group(2)) if m and m.group(2) else None
    qualifier = next((w for w in _ROLE_WORDS if w != "anonyme" and w in first.lower()), None)
    anonymous = "anonyme" in first.lower()
    name = first.split("(")[0].strip(" ,;")
    notes = [n.strip() for n in re.findall(r"\(([^)]*)\)", first)]
    note = next((n for n in notes if not re.fullmatch(r"\s*(\d{4})?\s*[-–]\s*(\d{4})?\s*", n) and fold(n) not in (fold(q) for q in _ROLE_WORDS)), None)
    return {"raw": raw, "name": name, "born": born, "died": died, "qualifier": qualifier, "anonymous": anonymous, "note": note, "also": also}


def _load_authorities(path: str = AUTHORITIES_FILE) -> list[dict]:
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("authorities", data if isinstance(data, list) else [])


def lookup_authority(name: str, authorities: list[dict] | None = None, limit: int = 3) -> dict:
    """Look an artist or maker up in the museum's authority list and return the matching entries with their identifiers.
    Use it before proposing an author: it tells you the museum's preferred form of the name, the life dates the museum
    already uses, how many objects carry it and, when known, the Getty ULAN / IdRef identifier. If nothing matches, say so
    in the proposal and keep the author as written in the source - never invent dates or an identifier.
    Args: name - the name as written in the record or the archive note, e.g. 'Barye' or 'BARYE Antoine-Louis'."""
    entries = authorities if authorities is not None else _load_authorities()
    q = fold(parse_author(name)["name"] or name)
    if not q:
        return {"query": name, "matches": [], "note": "empty name"}
    qtokens = set(q.split())
    scored = []
    for a in entries:
        label = fold(a.get("preferred") or a.get("name") or "")
        if not label:
            continue
        ltokens = set(label.split())
        surname = label.split()[0] if label else ""
        if label == q:
            score = 100
        elif qtokens and qtokens <= ltokens:
            score = 90
        elif surname and surname == (q.split()[0] if q else ""):
            score = 70
        elif surname and (surname in qtokens):
            score = 60
        else:
            continue
        scored.append((score, -int(a.get("object_count") or 0), a))
    scored.sort(key=lambda t: (-t[0], t[1], fold(t[2].get("preferred") or "")))
    matches = []
    for score, _, a in scored[:limit]:
        matches.append({"preferred": a.get("preferred") or a.get("name"), "born": a.get("born"), "died": a.get("died"),
                        "object_count": a.get("object_count", 0), "identifiers": a.get("identifiers") or {},
                        "authority_id": a.get("id"), "match": "exact" if score == 100 else ("name" if score == 90 else "surname")})
    note = None if matches else "no entry in the museum's authority list - keep the author as written; a person may create the entry"
    return {"query": name, "matches": matches, "note": note, "source": "MNAR authority list (collection-derived" + (" + cached identifiers)" if any(m["identifiers"] for m in matches) else ")")}


# ----------------------------------------------------------------------------- dates
_ORD = {"1er": 1, "1ère": 1, "1re": 1, "premier": 1, "première": 1, "2e": 2, "2ème": 2, "deuxième": 2, "second": 2, "seconde": 2,
        "3e": 3, "3ème": 3, "troisième": 3, "4e": 4, "4ème": 4, "quatrième": 4, "dernier": 4, "dernière": 4}
_EN_ORD = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}


def _century(text: str) -> int | None:
    m = re.search(r"\b(\d{1,2})\s*(?:e|er|ème|eme)\s*si[èe]cle", text, re.I)
    if m:
        return int(m.group(1))
    m = re.search(r"\b([IVX]{1,5})\s*(?:e|er|ème|eme)?\s*si[èe]cle", text)
    if m:
        roman = {"I": 1, "V": 5, "X": 10}; total, prev = 0, 0
        for ch in reversed(m.group(1)):
            v = roman[ch]; total = total - v if v < prev else total + v; prev = max(prev, v)
        return total or None
    return None


def normalise_date(text: str) -> dict:
    """Turn a French catalogue dating into a year range. Use it for every date you propose, and propose the range it gives
    rather than a single year you are not sure of.
    Handles: '1835' · 'vers 1835' · '1835-1840' · 'entre 1835 et 1840' · '19e siècle' · 'XVIIIe siècle' · '2e quart 19e siècle'
    · '1ère moitié 19e siècle' · 'fin 18e siècle' · 'début 20e siècle' · 'milieu 17e siècle' · 'avant 1700' · 'après 1700'.
    Returns earliest, latest, precision (year / circa / range / century-part / century / bound / unknown), display_fr, display_en.
    Args: text - the dating as written, e.g. '2e quart 19e siècle'."""
    t = str(text or "").strip()
    low = t.lower()
    years = [int(y) for y in re.findall(r"\b(1[0-9]{3}|20[0-9]{2})\b", t)]
    out = {"input": t, "earliest": None, "latest": None, "precision": "unknown", "display_fr": t, "display_en": t}
    if not t:
        return out
    c = _century(t)
    if c:
        c0, c1 = (c - 1) * 100 + 1, c * 100
        en_c = {1: "1st", 2: "2nd", 3: "3rd", 21: "21st"}.get(c, f"{c}th") + " century"
        part = None
        m = re.search(r"(\w+)\s*(quart|tiers)\b", low)
        if m and m.group(1) in _ORD:
            n, kind = _ORD[m.group(1)], m.group(2)
            span = 25 if kind == "quart" else 33
            e, l = c0 + (n - 1) * span, (c0 + n * span - 1) if n < (4 if kind == "quart" else 3) else c1
            part = (e, l, f"{n}{'er' if n == 1 else 'e'} {kind} du {c}e siècle", f"{_EN_ORD[n]} {'quarter' if kind == 'quart' else 'third'} of the {en_c}")
        m = re.search(r"(\w+)\s*moiti[ée]", low)
        if not part and m and m.group(1) in _ORD:
            n = 1 if _ORD[m.group(1)] in (1,) else 2
            e, l = (c0, c0 + 49) if n == 1 else (c0 + 50, c1)
            part = (e, l, f"{'1ère' if n == 1 else '2e'} moitié du {c}e siècle", f"{'1st' if n == 1 else '2nd'} half of the {en_c}")
        if not part:
            if "début" in low or "debut" in low:
                part = (c0, c0 + 29, f"début du {c}e siècle", f"early {en_c}")
            elif "fin" in low:
                part = (c1 - 29, c1, f"fin du {c}e siècle", f"late {en_c}")
            elif "milieu" in low:
                part = (c0 + 35, c0 + 65, f"milieu du {c}e siècle", f"mid-{en_c}")
        if part:
            out.update(earliest=part[0], latest=part[1], precision="century-part", display_fr=part[2], display_en=part[3])
        else:
            out.update(earliest=c0, latest=c1, precision="century", display_fr=f"{c}e siècle", display_en=en_c)
        return out
    if years:
        if re.search(r"\bavant\b", low) and len(years) == 1:
            out.update(earliest=None, latest=years[0], precision="bound", display_fr=f"avant {years[0]}", display_en=f"before {years[0]}")
        elif re.search(r"\bapr[èe]s\b", low) and len(years) == 1:
            out.update(earliest=years[0], latest=None, precision="bound", display_fr=f"après {years[0]}", display_en=f"after {years[0]}")
        elif len(years) >= 2:
            e, l = min(years), max(years)
            out.update(earliest=e, latest=l, precision="range", display_fr=f"{e}-{l}" if "entre" not in low else f"entre {e} et {l}", display_en=f"{e}–{l}" if "entre" not in low else f"between {e} and {l}")
        elif re.search(r"\bvers\b|\benv(iron)?\.?\b|\bca?\.\b|\bcirca\b", low):
            out.update(earliest=years[0] - 5, latest=years[0] + 5, precision="circa", display_fr=f"vers {years[0]}", display_en=f"c. {years[0]}")
        else:
            out.update(earliest=years[0], latest=years[0], precision="year", display_fr=str(years[0]), display_en=str(years[0]))
        return out
    return out


def date_consistent_with_author(date_text: str, author: str | None, slack: int = 1) -> dict:
    """Could this author have made a work of this date? Compares the normalised date range with the life dates in the author
    string. Returns {consistent: True/False/None, reason}. None = cannot tell (no dates on one side)."""
    d = normalise_date(date_text); a = parse_author(author)
    if d["earliest"] is None and d["latest"] is None:
        return {"consistent": None, "reason": "date not understood"}
    if a["born"] is None and a["died"] is None:
        return {"consistent": None, "reason": "author has no life dates"}
    if a["qualifier"]:
        return {"consistent": None, "reason": f"attribution qualified ({a['qualifier']}) - the maker may not be the named artist"}
    lo = (a["born"] or 0) - slack; hi = (a["died"] or 9999) + slack
    e = d["earliest"] if d["earliest"] is not None else lo; l = d["latest"] if d["latest"] is not None else hi
    ok = not (l < lo or e > hi)
    reason = "date range overlaps the author's life" if ok else f"date {d['display_en']} outside the author's life ({a['born']}–{a['died']})"
    return {"consistent": ok, "reason": reason, "date": d, "author": a}


# ----------------------------------------------------------------------------- the research index
def find_similar_objects(query: str, top: int = 5) -> dict:
    """Find objects the museum has ALREADY catalogued that resemble this one - same artist, same kind of object, same subject -
    so your proposal follows the museum's own wording and keyword vocabulary. Reads the staff RESEARCH index only.
    Args: query - a few words, e.g. 'Barye bronze lion' or the object's title."""
    endpoint = os.environ.get("SEARCH_RESEARCH_ENDPOINT", "https://srch-museum-researcher-frc.search.windows.net")
    index = os.environ.get("SEARCH_RESEARCH_INDEX", "museum-research")
    deadline = lookup_deadline(); limit_s = max(0.0, _left(deadline))                    # v0.1.2 (unit 29)
    if limit_s <= MIN_REQUEST_S:
        return {"query": query, "results": [], "note": NOT_IN_TIME, "timed_out": True, "limit_s": round(limit_s, 1)}
    try:
        from azure.identity import DefaultAzureCredential
        from azure.search.documents import SearchClient
    except ImportError:
        return {"query": query, "results": [], "note": "search client not installed (azure-search-documents)"}
    client = SearchClient(endpoint=endpoint, index_name=index, credential=DefaultAzureCredential(process_timeout=90))
    # 5 Oct 2026: select only fields the index HAS (data/create_indexes.py) - the first live run asked for denomination /
    # keywords / description, which the one schema does not carry, and the service answered 400 (HttpResponseError).
    kw = dict(search_text=query, top=top, query_type="simple", select=["objectId", "title", "author", "date", "domain", "group", "content"])
    left = max(MIN_REQUEST_S, _left(deadline))
    try:     # v0.1.2: the SDK's own limits within the time left - the whole call with its retries (timeout), and each request
        rows = list(client.search(**kw, timeout=left, connection_timeout=left, read_timeout=left))
    except TypeError:                                   # a client that takes no such options (a test's stand-in): as before
        rows = client.search(**kw)
    except Exception:
        if _left(deadline) <= MIN_REQUEST_S + 0.05:
            return {"query": query, "results": [], "note": NOT_IN_TIME, "timed_out": True, "limit_s": round(limit_s, 1)}
        raise
    results = []
    for r in rows:
        results.append({k: r.get(k) for k in ("objectId", "title", "author", "date", "domain", "group")}
                       | {"description": (r.get("content") or "")[:300], "score": round(float(r.get("@search.score") or 0), 2)})
    kept = [r for r in results if not withheld(r.get("objectId"))]          # v0.1.1: never a held-back record as a comparable object
    _held_back("the comparable objects", len(results) - len(kept))
    return {"query": query, "results": kept, "index": "RESEARCH (staff only)"}


def national_record(ref: str, chosen_by: str = "") -> dict:
    """A person has said WHICH national record is this object (the 'Use this record' button, 6 Oct 2026): read that record and
    return it in the same shape as a found match, marked as a person's choice. No search, no guess - the reference came from the
    candidates the museum's own card listed. None-shaped (match None, note) when the record cannot be read."""
    if withheld(ref):                                                      # v0.1.1: a held-back record is never read
        _held_back("the chosen national record", 1)
        return {"ref": ref, "chosen_by": chosen_by or None, "consulted": [], "candidates": 0, "match": None, "note": "not available"}
    try:
        import trace_sources as sources
    except ImportError:
        return {"ref": ref, "consulted": [], "match": None, "note": "source layer not installed"}
    deadline = lookup_deadline(); limit_s = max(0.0, _left(deadline))                    # v0.1.2 (unit 29)
    src = _bounded_national(sources, deadline)
    out = {"ref": ref, "chosen_by": chosen_by or None, "consulted": [], "candidates": 1, "match": None}
    try:
        rec = src.fetch(ref)
    except Exception as ex:
        out["note"] = type(ex).__name__; out["consulted"] = [{"source": src.name, "status": "unavailable", "error": str(ex)[:120]}]
        return _mark_in_time(out, deadline, limit_s)
    out["consulted"] = [{"source": src.name, "status": "ok" if rec else "not_found"}]
    if not rec:
        out["note"] = "no such record"; return out
    cite = src.cite(rec)
    out["match"] = {"ref": ref, "score": 1.0, "chosen_by": chosen_by or None, "holder": rec.get("holder"), "citation": cite,
                    "record": {k: rec.get(k) for k in ("title", "author", "date", "period", "technique", "dimensions", "description", "subject", "inscriptions", "school", "domain", "denomination", "history", "former_owners", "acquisition", "updated") if rec.get(k)}}
    return out


def search_national_catalogue(title: str, author: str = "", date: str = "", dimensions: str = "") -> dict:
    """Look the object up in the NATIONAL catalogue of the musées de France (Joconde, open data) by its title and, when known,
    its maker - the way a cataloguer would, never by a reference. If ONE record matches (same title, same maker's name), its
    date, technique, dimensions, description and subject may be PROPOSED for the museum's record, each citing that national
    record. A near miss is not a match, and SEVERAL records of the same title by the same maker (a painting and its sketch, a
    bronze and its reductions) are an ambiguity: then nothing is proposed and the candidates are listed for a person to choose -
    unless the museum's own date or dimensions (pass them) single one out. Args: title - the object's title; author - the maker
    as written, or empty; date, dimensions - the museum's own values when the record has them."""
    try:
        import trace_sources as sources
    except ImportError:
        return {"title": title, "author": author, "consulted": [], "match": None, "note": "source layer not installed"}
    q = " ".join(x for x in (title or "", (author or "").split("(")[0]) if x).strip()
    if not q:
        return {"title": title, "author": author, "consulted": [], "match": None}
    for cls in sources.SOURCES.values():
        cls.timeout_s = 6                                   # a cataloguing proposal must not wait on a slow public portal (5 Oct: 43 s) - kept: the class-wide value other users read
    deadline = lookup_deadline(); limit_s = max(0.0, _left(deadline))                    # v0.1.2 (unit 29): Folio's own calls stop at the deadline
    src = _bounded_national(sources, deadline)
    res = _consult_in_time(sources, src, q, title, deadline)   # the extract is searched on the title alone (25 rows: a famous title has copies and prints); the maker's name decides the match
    cands = [c for c in res["candidates"] if not withheld(c.get("ref"))]    # v0.1.1: held-back records leave before matching - never the match
    _held_back("the national-catalogue search", len(res["candidates"]) - len(cands))
    out = {"title": title, "author": author, "query": q, "consulted": res["consulted"], "candidates": len(cands), "match": None,
           "near": [{"ref": c.get("ref"), "title": c.get("title"), "author": c.get("author"), "holder": c.get("holder")} for c in cands[:5]]}
    found = sources.matches(title or "", author or None, cands)
    narrowed = sources.discriminate({"date": date, "dimensions": dimensions}, found)
    if len(narrowed) > 1:                                               # several national records are this object's title and maker: a person decides which
        out["ambiguous"] = [{"ref": c.get("ref"), "title": c.get("title"), "author": c.get("author"), "holder": c.get("holder"), "date": c.get("date"),
                             "dimensions": c.get("dimensions"), "technique": c.get("technique"), "denomination": c.get("denomination"),
                             "url": sources.SOURCES.get(c.get("source"), sources.JocondeSource)().notice_url.format(ref=c.get("ref"))} for c in narrowed[:6]]
        return out
    m = narrowed[0] if len(narrowed) == 1 else None
    if any(c.get("status") == "unavailable" for c in out["consulted"]) and not cands:
        _mark_in_time(out, deadline, limit_s)                           # v0.1.2: out of time, not 'nothing found'
    if m:
        if m.get("source") not in (None, "", getattr(src, "name", "joconde")):          # (an older source layer's other sources)
            src = sources.SOURCES.get(m.get("source"), sources.JocondeSource)()
        try:
            rec = src.fetch(m["ref"])
        except Exception as ex:                                         # found, but the record could not be read: say so, propose nothing
            out["note"] = f"{type(ex).__name__}"; rec = None
            _mark_in_time(out, deadline, limit_s)
        if rec:
            cite = src.cite(rec)
            out["match"] = {"ref": m["ref"], "score": m["score"], "holder": rec.get("holder") or m.get("holder"), "citation": cite,
                            "record": {k: rec.get(k) for k in ("title", "author", "date", "period", "technique", "dimensions", "description", "subject", "inscriptions", "school", "domain", "denomination", "history", "former_owners", "acquisition", "updated") if rec.get(k)}}
    return out


TOOLS = [lookup_authority, normalise_date, find_similar_objects, search_national_catalogue]   # what folio_v0.py registers with the agent (v0.5: + the national catalogue)


# ----------------------------------------------------------------------------- try it
def main():
    ap = argparse.ArgumentParser(description="try Folio's tools by hand")
    ap.add_argument("--authority", metavar="NAME")
    ap.add_argument("--date", metavar="TEXT")
    ap.add_argument("--similar", metavar="QUERY")
    args = ap.parse_args()
    if args.authority:
        print(json.dumps(lookup_authority(args.authority), ensure_ascii=False, indent=1))
    if args.date:
        print(json.dumps(normalise_date(args.date), ensure_ascii=False, indent=1))
    if args.similar:
        print(json.dumps(find_similar_objects(args.similar), ensure_ascii=False, indent=1))
    if not (args.authority or args.date or args.similar):
        ap.error("give --authority NAME, --date TEXT or --similar QUERY")


if __name__ == "__main__":
    main()
