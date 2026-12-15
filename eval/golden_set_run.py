r"""golden_set_run.py - measure M2: Folio's field accuracy on the frozen golden set, gpt-5.4 against gpt-5.4-mini
(tracker L-06, due Fri 16 Oct 2026). Nothing here writes to the event store.

    Dev box, in <repo>\eval (the paths are the script's own, so any folder works):
    python golden_set_run.py --check                            what the golden set holds - no model, no store, no network
    python golden_set_run.py --dry-run                          the whole run against a stub Folio - no tokens (golden_set_score-dry-run.json)
    python golden_set_run.py --models gpt-5.4,gpt-5.4-mini      the run: Folio once per record per model -> golden_set_score.json
    python golden_set_run.py --rescore golden_set_score.json    a finished run scored again under this version's rules - no model call
    options: --limit N (the first N records only) - --photographs (send each object's photograph; off by default, as on the live
             agent route, which takes text only) - --no-data-quality (skip the five known data-quality records) - --timeout S (per call)

WHAT IS RUN (measurement plan M2, as written): the frozen records of data\eval\golden-set.json (F-12; src\agents\golden_set.py
--freeze: "the evaluation reads this file, never the live store") and the five known data-quality records (folio_v0's
KNOWN_DATA_QUALITY; their raw notices from data\curated\joconde_candidates_500.json, re-homed to MNAR as data\load_events.py does)
- each once per model, through Folio's own function folio_v0.propose(), the one `folio_v0.py --dry-run` and the host call. Its
notice is built from the frozen record as folio_v0.notice_for() builds it from the store (FIELDS_IN); no feedback, no national
record chosen: a fresh proposal. Folio's lookups run as they always do (authority list, dating, comparable objects, national
catalogue when the record lacks a date, technique or dimensions).

THE ROUTE: Folio's DIRECT route. folio_v0.build_agent() names the deployment on every call (model=DEPLOYMENT - through API
Management when APIM_GATEWAY_URL is set, by identity otherwise), so this script sets folio_v0.DEPLOYMENT per model. The registered
Foundry agent (FOLIO_AGENT_NAME=Folio, the live route since 14 Oct) cannot carry the comparison: a run names the agent, not a
model - the model belongs to the registered version (version 1: gpt-5.4), so the mini there would mean registering another
version in the live project; that route also takes no picture. The agent route is therefore switched off IN THIS PROCESS ONLY
(folio_agent.AGENT_ID cleared); the live host is not touched.

NO STORE WRITES: propose() builds the agent, calls the model and returns (proposal, raw text, prompt) - it is never given a
container. The only event writers are folio_v0.main() (after its `if args.dry_run: return`) and host.write_agent_event(); this
script calls neither, never imports host, and replaces folio_v0.get_container / load_events.get_container with a guard that raises
for the length of the run. Proposals and Folio's log lines go into the score file, not into src\agents\transcripts.

HOW EACH PROPOSED FIELD IS COMPARED with the curator's record (one row per field; the plan: "exact / normalised match; keywords by
overlap >= 0.5"):  accepted unchanged = exact, or the same after normalising;  edited = not the same, but the reference shares the
substance (a curator keeps it and corrects it);  rejected = nothing in common (a curator throws it away).
    title, technique, subject, inscription, description   normalised = the same words (case, accents, punctuation, word order
                     aside); edited = at least half of the proposal's content words are in the reference value; else rejected
    inscription      v1.2: when the reference lists only TYPES (Joconde's field: « daté,signé », « marque »), by type - signé,
                     daté, monogramme, marque (a stamp or a number is a mark), légende, titre, inscription, dédicace, armoiries:
                     all of the reference's types named = accepted; some = edited; none, or « aucune inscription visible » = rejected.
                     A reference that is a text (a colon, a digit or a part of more than four words) keeps the rule above.
    description      v1.2: as above, and edited also when at least half of the reference's content words are in the proposal (a
                     fuller description from the photograph that agrees with a short reference is kept, not thrown away)
    author           the same name words (life dates and punctuation aside); edited = at least half shared; else rejected
    date, period     the same year span (folio_tools.normalise_date's reading: 'vers 1710' = 1705-1715, '17e siècle' = XVIIe
                     siècle = 1601-1700; written years win over a century in brackets); edited = the spans overlap; else rejected
    dimensions       the same numbers in any order; edited = some numbers shared, or the same numbers in another unit; else rejected
    school           as text, with 'école française' = 'France' (the adjective read as its country)
    keywords         the share of Folio's keywords found among the record's own indexing terms (domain, denomination, subject,
                     technique, period, school, genre, epoch - or its `keywords` field when it has one): >= 0.5 accepted, above 0
                     edited, 0 rejected
A gap (value null) is not a proposed field: it is counted apart, as a gap where the reference has a value. A field the reference
does not hold is "proposed, no reference" - in no denominator. The percentages are over the fields compared.

INVENTED (the never-fail; target 0): a value proposed with no source - Loupe's no_source flag (source_fields empty) - or whose named
sources were none of them in what Folio was given: a record field the notice did not hold, "photograph" when no picture was sent
(or for a field a photograph cannot give - rules 11-12: only description, keywords, technique, subject; from Folio v0.8.0, rule 16,
the inscriptions too; from Folio v0.9.0, rule 11, the inscriptions only - read from the prompt version the run records, so an older run is
scored under its own rules), a tool result that did
not come back (authority entry, comparable objects, a national-catalogue match). Counted apart from accepted / edited / rejected.
To read, not counted: years or measurements in a value that appear nowhere in what Folio was given.

DATE FLAGS (target: correct on all 5 known data-quality records): a date flag is one of Folio's codes date_before_author_birth,
date_after_author_death, date_inconsistent. Correct = raised on the four records whose date is wrong, not raised on the fifth
(000PE018896, whose error is a typo in its title - the pre-screen's own notes, data\curation_sheet_prescreened_v2.csv).

TOKENS, SECONDS, COST: seconds per call around propose() (Folio's lookups included, as in M7); tokens as the Agent Framework
reports them on each run (every agent.run is tapped); the cost per record at docs\model-prices.md's list prices (read at run
time; input priced at the full rate). Where the framework reports no tokens, an estimate from characters is shown and marked ~.
"""
from __future__ import annotations
import argparse, asyncio, contextlib, datetime, hashlib, io, json, os, re, statistics, sys, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
AGENTS = os.path.join(REPO, "src", "agents"); DATA = os.path.join(REPO, "data")
for _p in (DATA, AGENTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)
try:                                                       # titles in French; a redirected Windows console is cp1252
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

VERSION = "golden-set-run-v1.4-2026-10-20"   # v1.4 (unit 49): Folio v0.9.0's rule 11 - a photograph gives the inscriptions only, so in a v0.9.0 run a description, keywords, a technique or a subject that names the photograph is counted invented (older runs keep their own rules)
# v1.3 line kept: VERSION = "golden-set-run-v1.3-2026-10-16"   # v1.3 (unit 17, M7): where the time goes - the parts Folio v0.8.1 records per call (lookups, the model, a JSON retry, tool calls by the model) summed up p50 / p95 per model, with the settings that answered
# v1.2 line kept: VERSION = "golden-set-run-v1.2-2026-10-16"   # v1.2 (16 Oct, Alex's yes 15:32): an inscription by TYPE when the reference lists only types; a description by shared substance both ways · v1.1 (16 Oct, Folio v0.8.0): an inscription may come from a photograph sent, under the rules of the Folio that answered
GOLDEN = os.path.join(DATA, "eval", "golden-set.json")
CURATED = os.path.join(DATA, "curated", "joconde_candidates_500.json")
COST_DOC = os.path.join(REPO, "docs", "model-prices.md")
OUT = os.path.join(HERE, "golden_set_score.json")
DRY_OUT = os.path.join(HERE, "golden_set_score-dry-run.json")
MODELS = "gpt-5.4,gpt-5.4-mini"
PLAN_SIZE = 20
TARGETS = {"accepted_pct": 70.0, "rejected_pct": 10.0, "invented": 0, "date_flags_correct": 5, "folio_p95_s": 20.0, "cost_per_record_usd": 0.10}
PRICES = {"gpt-5.4": {"in": 2.75, "out": 16.50}, "gpt-5.4-mini": {"in": 0.83, "out": 4.95}}   # USD per 1M tokens - model-prices.md v1.5 §1 (read 14 Oct 2026); the document wins at run time
CHARS_PER_TOKEN = 4                                       # the cost estimate's rule of thumb - only for the ~ fallback

# proposal field -> (reference field, rule)
FIELD_RULES = {"title_display": ("title", "text"), "author_display": ("author", "name"), "date_normalised": ("date", "date"),
               "technique": ("technique", "text"), "dimensions": ("dimensions", "dimensions"), "period": ("period", "date"),
               "school": ("school", "school"), "subject": ("subject", "text"), "inscription": ("inscription", "text"),
               "description": ("description", "text"), "keywords": ("keywords", "keywords")}
KEYWORD_TERMS = ("domain", "denomination", "subject", "technique", "period", "school", "genre", "epoch")
PHOTO_FIELDS = ("description", "keywords", "technique", "subject")          # Folio's rules 11-12: what a photograph may give (to v0.7.0)
PHOTO_FIELDS_V080 = PHOTO_FIELDS + ("inscription",)                         # Folio v0.8.0, rule 16: + the inscriptions it shows, each with its place
PHOTO_FIELDS_V090 = ("inscription",)                                         # Folio v0.9.0 (unit 49), rule 11: what is written or marked on the object - nothing else
DATE_FLAG_CODES = ("date_before_author_birth", "date_after_author_death", "date_inconsistent")
DATA_QUALITY = {   # the pre-screen's DATA QUALITY rows kept in the collection (the sixth, 000PE018806, was dropped) - folio_v0.KNOWN_DATA_QUALITY
    "M1111160020167": (True, 'date "En 1600" precedes the artist\'s birth (1620)'),
    "000PE018865": (True, 'date "1958" differs from the 11 other versions ("1858")'),
    "000PE018833": (True, 'implausible date range "1879-1986"'),
    "000PE018834": (True, 'implausible date range "1879-1986"'),
    "000PE018896": (False, 'a typo in the title ("Portait"); the date 1865 is plausible - no date flag expected'),
}
SOURCE_ALIASES = {"photo": "photograph", "photographie": "photograph", "image": "photograph", "picture": "photograph",
                  "catalogue_national": "national_catalogue", "national_record": "national_catalogue", "search_national_catalogue": "national_catalogue",
                  "joconde": "national_catalogue", "autorite": "authority", "authority_list": "authority", "lookup_authority": "authority",
                  "objets_comparables": "comparable_objects", "comparables": "comparable_objects", "find_similar_objects": "comparable_objects",
                  "titre": "title", "auteur": "author", "domaine": "domain", "materiaux": "technique", "materiaux_techniques": "technique",
                  "mesures": "dimensions", "historique": "history", "ancienne_appartenance": "former_owners", "inventaire": "inventory",
                  "datation": "date", "normalise_date": "date", "millesime": "date", "notice": "record", "notice_brute": "record", "fields": "record"}
STOP = set("le la les l un une des de du d et en a au aux sur sous par pour avec dans sans ou ce cet cette ces son sa ses leur leurs "
           "il elle se s y n ne pas plus est sont qui que dont the of and in on with an to at by for from as is are".split())
_SCHOOL = {"francaise": "france", "francais": "france", "french": "france", "italienne": "italie", "italien": "italie", "italian": "italie",
           "flamande": "flandres", "flamand": "flandres", "flemish": "flandres", "hollandaise": "pays bas", "hollandais": "pays bas",
           "neerlandaise": "pays bas", "dutch": "pays bas", "allemande": "allemagne", "allemand": "allemagne", "german": "allemagne",
           "espagnole": "espagne", "espagnol": "espagne", "spanish": "espagne", "anglaise": "angleterre", "anglais": "angleterre",
           "english": "angleterre", "britannique": "angleterre"}


# ----------------------------------------------------------------------------- text helpers
def fold(s) -> str:
    s = str(s if s is not None else "").replace("œ", "oe").replace("Œ", "OE").replace("æ", "ae").replace("Æ", "AE")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _roman(tok: str) -> int | None:
    vals = {"i": 1, "v": 5, "x": 10}; total = prev = 0
    for ch in reversed(tok):
        v = vals[ch]; total = total - v if v < prev else total + v; prev = max(prev, v)
    return total or None


def tokens(s) -> list[str]:
    """Content words: folded, no stop words; 'XVIIe siècle' and '17ème siècle' both read 17e siecle; a light plural fold."""
    toks = fold(s).split(); out = []
    for i, t in enumerate(toks):
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        m = re.fullmatch(r"([ivx]+)(e|eme|er|ere)", t)
        if m and nxt.startswith("siecle"):
            t = f"{_roman(m.group(1))}e"
        t = re.sub(r"^(\d+)(eme|er|ere)$", r"\1e", t)
        if t in STOP or (len(t) < 2 and not t.isdigit()):
            continue
        if len(t) > 4 and t.endswith("aux"): t = t[:-3] + "al"
        elif len(t) > 3 and t[-1] in "sx" and not t[-2].isdigit(): t = t[:-1]
        out.append(t)
    return out


def years(s) -> set[int]:
    return {int(y) for y in re.findall(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)", str(s or ""))}


def numbers(s) -> list[float]:
    return [round(float(x.replace(",", ".")), 2) for x in re.findall(r"\d+(?:[.,]\d+)?", str(s or ""))]


def rel(path: str) -> str:
    """rel."""
    try:
        return os.path.relpath(path, REPO)
    except ValueError:
        return path


def as_text(v) -> str:
    if v is None: return ""
    if isinstance(v, (list, tuple)): return " ; ".join(as_text(x) for x in v if as_text(x))
    if isinstance(v, dict): return json.dumps(v, ensure_ascii=False)
    return str(v).strip()


def empty(v) -> bool:
    return v is None or (isinstance(v, str) and v.strip() in ("", "None", "nan")) or (isinstance(v, (list, tuple, dict)) and not v)


_normalise_date = None
def span(text) -> tuple[int, int] | None:
    """The years a dating covers. Written years first ('1705/1715 (vers 1710)' = 1705-1715; a single year with 'vers' +-5, as
    Folio's rule 4 writes it); otherwise the museum's own reading (folio_tools.normalise_date: centuries, quarters, halves)."""
    global _normalise_date
    if _normalise_date is None:
        try:
            from folio_tools import normalise_date as nd
        except Exception:                                   # pragma: no cover - the repo always has it
            nd = lambda t: {"earliest": None, "latest": None}
        _normalise_date = nd
    lo = hi = None
    for part in [p for p in re.split(r"\s*;\s*", as_text(text)) if p.strip()]:
        ys = years(part)
        if ys:
            a, b = min(ys), max(ys)
            if len(ys) == 1 and re.search(r"\bvers\b|\benv(iron)?\b|\bcirca\b|\bca\.", part.lower()):
                a, b = a - 5, b + 5
        else:
            d = _normalise_date(part); a, b = d.get("earliest"), d.get("latest")
            if a is None and b is None:
                continue
            a = a if a is not None else b; b = b if b is not None else a
        lo = a if lo is None else min(lo, a); hi = b if hi is None else max(hi, b)
    return (lo, hi) if lo is not None else None


# ----------------------------------------------------------------------------- the comparison rules (one proposed field against the reference)
def _text_rule(p: str, r: str) -> tuple[str, float, str]:
    if fold(p) == fold(r):
        return "accepted", 1.0, "the same words (case, accents, punctuation aside)"
    P, R = set(tokens(p)), set(tokens(r))
    if P and P == R:
        return "accepted", 1.0, "the same words in another order"
    share = len(P & R) / len(P) if P else 0.0
    if share >= 0.5:
        return "edited", round(share, 2), f"{share:.0%} of the proposal's words are in the reference"
    return "rejected", round(share, 2), f"only {share:.0%} of the proposal's words are in the reference"



# v1.2 (16 Oct 2026, Alex's yes at 15:32): Joconde's inscription field lists TYPES (« daté,signé », « marque concernant les
# collections »), never the text, so a transcription could never share its words; and a fuller description read on the photograph can
# agree with a short reference while most of its words are new. Today's strict v1.1 figures stay in the first score file.
INSC_TYPE_WORDS = {"signe": "signé", "signes": "signé", "signee": "signé", "signature": "signé", "date": "daté", "dates": "daté",
                   "datee": "daté", "monogramme": "monogramme", "monogrammes": "monogramme", "monogrammee": "monogramme",
                   "marque": "marque", "marques": "marque", "cachet": "marque", "cachets": "marque", "tampon": "marque",
                   "estampille": "marque", "poincon": "marque", "poincons": "marque", "numero": "marque", "numeros": "marque",
                   "etiquette": "marque", "etiquettes": "marque", "chiffre": "marque", "legende": "légende", "legendes": "légende",
                   "titre": "titre", "inscription": "inscription", "inscriptions": "inscription", "dedicace": "dédicace",
                   "armoiries": "armoiries"}


def reference_types(r: str):
    """The inscription types a reference lists, or None when it is a text: each part (between commas, semicolons or slashes) must open
    with a type word, have at most four words, and hold no colon and no digit."""
    parts = [p for p in re.split(r"[,;/]", str(r or "")) if p.strip()]
    if not parts:
        return None
    out = set()
    for p in parts:
        words = fold(p).split()
        if not words or words[0] not in INSC_TYPE_WORDS or len(words) > 4 or ":" in p or re.search(r"\d", p):
            return None
        out.add(INSC_TYPE_WORDS[words[0]])
    return out


def _inscription_rule(p: str, r: str) -> tuple[str, float, str]:
    rt = reference_types(r)
    if rt is None:
        return _text_rule(p, r)
    fp = fold(p)
    pt = set() if fp.startswith(("aucune inscription", "no inscription")) else {INSC_TYPE_WORDS[w] for w in fp.split() if w in INSC_TYPE_WORDS}
    names = ", ".join(sorted(rt))
    if not pt:
        return "rejected", 0.0, f"no inscription named; the reference lists {names}"
    common = rt & pt
    if common == rt:
        return "accepted", 1.0, f"the same inscription types as the reference ({names})"
    if common:
        return "edited", round(len(common) / len(rt), 2), f"{len(common)} of the reference's {len(rt)} inscription types ({names})"
    return "rejected", 0.0, f"none of the reference's inscription types ({names})"


def _description_rule(p: str, r: str) -> tuple[str, float, str]:
    if fold(p) == fold(r):
        return "accepted", 1.0, "the same words (case, accents, punctuation aside)"
    P, R = set(tokens(p)), set(tokens(r))
    if P and P == R:
        return "accepted", 1.0, "the same words in another order"
    a = len(P & R) / len(P) if P else 0.0
    b = len(P & R) / len(R) if R else 0.0
    if max(a, b) >= 0.5:
        side = "the proposal's words are in the reference" if a >= b else "the reference's words are in the proposal"
        return "edited", round(max(a, b), 2), f"{max(a, b):.0%} of {side}"
    return "rejected", round(max(a, b), 2), f"only {a:.0%} of the proposal's words are in the reference, {b:.0%} of the reference's in the proposal"

def _name_rule(p: str, r: str) -> tuple[str, float, str]:
    P = {t for t in fold(p).split() if len(t) > 1 and not t.isdigit()}; R = {t for t in fold(r).split() if len(t) > 1 and not t.isdigit()}
    if P and P == R:
        return "accepted", 1.0, "the same name (life dates and punctuation aside)"
    share = len(P & R) / len(P) if P else 0.0
    if share >= 0.5:
        return "edited", round(share, 2), f"{share:.0%} of the name's words are in the reference"
    return "rejected", round(share, 2), "not the reference's name"


def _date_rule(p: str, r: str) -> tuple[str, float, str]:
    if fold(p) == fold(r):
        return "accepted", 1.0, "the same dating"
    sp, sr = span(p), span(r)
    if sp and sr:
        if sp == sr:
            return "accepted", 1.0, f"the same span {sr[0]}-{sr[1]}"
        if sp[0] <= sr[1] and sr[0] <= sp[1]:
            inter = min(sp[1], sr[1]) - max(sp[0], sr[0]) + 1; union = max(sp[1], sr[1]) - min(sp[0], sr[0]) + 1
            return "edited", round(inter / union, 2), f"{sp[0]}-{sp[1]} overlaps the reference's {sr[0]}-{sr[1]}"
        return "rejected", 0.0, f"{sp[0]}-{sp[1]} is outside the reference's {sr[0]}-{sr[1]}"
    return _text_rule(p, r)


def _dimensions_rule(p: str, r: str) -> tuple[str, float, str]:
    if fold(p) == fold(r):
        return "accepted", 1.0, "the same measurements"
    P, R = sorted(numbers(p)), sorted(numbers(r))
    if not P or not R:
        return _text_rule(p, r)
    if P == R:
        return "accepted", 1.0, "the same numbers"
    for k in (10, 0.1, 100, 0.01):
        if sorted(round(x * k, 2) for x in P) == R:
            return "edited", 0.9, "the same measurements in another unit"
    left, common = list(R), 0
    for x in P:
        if x in left: left.remove(x); common += 1
    if common:
        return "edited", round(common / max(len(P), len(R)), 2), f"{common} of {len(R)} reference numbers"
    return "rejected", 0.0, "no number in common with the reference"


def _school_norm(s: str) -> str:
    return " ".join(_SCHOOL.get(t, t) for t in fold(s).split() if t not in ("ecole", "school", "de", "d", "l"))


def keyword_terms(ref: dict) -> tuple[set, str]:
    """The reference's indexing vocabulary: its own `keywords` when it has them, else its indexing fields."""
    if not empty(ref.get("keywords")):
        return set(tokens(as_text(ref["keywords"]))), "keywords"
    used = [k for k in KEYWORD_TERMS if not empty(ref.get(k))]
    return set(t for k in used for t in tokens(as_text(ref[k]))), "+".join(used)


def _keywords_rule(value, terms: set) -> tuple[str, float, str]:
    kws = value if isinstance(value, (list, tuple)) else re.split(r"\s*[;,]\s*", as_text(value))
    kws = [k for k in (as_text(x) for x in kws) if tokens(k)]
    if not kws:
        return "rejected", 0.0, "no keyword with a content word"
    found = [k for k in kws if sum(1 for t in set(tokens(k)) if t in terms) * 2 >= len(set(tokens(k)))]
    share = len(found) / len(kws)
    verdict = "accepted" if share >= 0.5 else ("edited" if share > 0 else "rejected")
    return verdict, round(share, 2), f"{len(found)} of {len(kws)} keywords among the record's own terms (overlap {share:.2f})"


def compare(field: str, value, ref: dict) -> dict:
    """One proposed field against the reference record -> {verdict, share, why, reference}. verdict: accepted | edited |
    rejected | no_reference (the reference holds nothing to compare with)."""
    rfield, rule = FIELD_RULES[field]
    if rule == "keywords":
        terms, used = keyword_terms(ref)
        if not terms:
            return {"verdict": "no_reference", "share": None, "why": "the reference has no indexing terms", "reference": None}
        v, s, why = _keywords_rule(value, terms)
        return {"verdict": v, "share": s, "why": why, "reference": f"terms from {used}"}
    rv = ref.get(rfield)
    if empty(rv):
        return {"verdict": "no_reference", "share": None, "why": f"the reference has no {rfield}", "reference": None}
    p, r = as_text(value), as_text(rv)
    if p == r:
        return {"verdict": "accepted", "share": 1.0, "why": "exact", "reference": r}
    if rule == "name": v, s, why = _name_rule(p, r)
    elif rule == "date": v, s, why = _date_rule(p, r)
    elif rule == "dimensions": v, s, why = _dimensions_rule(p, r)
    elif rule == "school": v, s, why = _text_rule(_school_norm(p), _school_norm(r))
    elif field == "inscription": v, s, why = _inscription_rule(p, r)      # v1.2
    elif field == "description": v, s, why = _description_rule(p, r)      # v1.2
    else: v, s, why = _text_rule(p, r)
    return {"verdict": v, "share": s, "why": why, "reference": r}


# ----------------------------------------------------------------------------- sources: invented or not
def source_key(s) -> str:
    k = fold(s).replace(" ", "_")
    return SOURCE_ALIASES.get(k, k)


def source_list(spec: dict) -> list[str]:
    srcs = spec.get("source_fields")
    if isinstance(srcs, str):
        srcs = re.split(r"\s*[,;]\s*", srcs)
    return [source_key(s) for s in (srcs or []) if str(s).strip()]


def tool_results(prompt: str) -> dict:
    """The lookups' results exactly as Folio was given them (folio_v0.propose writes them into the prompt as JSON)."""
    i = prompt.find("Résultats des outils")
    if i < 0:
        return {}
    j = prompt.find("{", i)
    try:
        obj, _ = json.JSONDecoder().raw_decode(prompt, j)
        return obj if isinstance(obj, dict) else {}
    except (ValueError, TypeError):
        return {}


def available_sources(notice: dict, image_sent: bool, results: dict, tools_used: list) -> list[str]:
    """Every source Folio really had for this proposal: the notice's non-empty fields, the photograph if one was sent, and a tool
    source when its result came back (the pre-call lookups' JSON, or a lookup the model made itself, read from its summary)."""
    av = {k for k, v in notice.items() if not empty(v)} | {"record"}
    if image_sent:
        av.add("photograph")
    model_calls = [u for u in tools_used or [] if isinstance(u, dict) and u.get("by") != "pre"]
    said = lambda tool: [str(u.get("en") or "") for u in model_calls if u.get("tool") == tool]
    if ((results.get("autorite") or {}).get("matches")) or any("no entry" not in s for s in said("lookup_authority")):
        av.add("authority")
    if ((results.get("objets_comparables") or {}).get("results")) or any(re.match(r"\s*[1-9]\d* comparable", s) for s in said("find_similar_objects")):
        av.add("comparable_objects")
    if ((results.get("catalogue_national") or {}).get("match")) or any("found:" in s or "chosen by" in s for s in said("search_national_catalogue") + said("national_record")):
        av.add("national_catalogue")
    return sorted(av)


def photo_fields(prompt_version) -> tuple:
    """What a photograph may give under the rules of the Folio that answered: from folio-v0.8.0 (rule 16) the inscriptions too; from folio-v0.9.0
    (rule 11, unit 49) the inscriptions only."""
    m = re.match(r"folio-v(\d+)\.(\d+)\.(\d+)", str(prompt_version or ""))
    v = tuple(int(x) for x in m.groups()) if m else None
    if v and v >= (0, 9, 0):
        return PHOTO_FIELDS_V090
    return PHOTO_FIELDS_V080 if v and v >= (0, 8, 0) else PHOTO_FIELDS


def invented(field: str, spec: dict, available, photo: tuple = PHOTO_FIELDS) -> dict:
    """{invented, reason, not_held}: Loupe's no_source, or no named source that Folio really had. A gap is never invented.
    `photo`: the fields a photograph may give under the answering Folio's rules (photo_fields)."""
    if not isinstance(spec, dict) or empty(spec.get("value")):
        return {"invented": False, "reason": None, "not_held": []}
    av = set(available)
    srcs = source_list(spec)
    if not srcs:
        return {"invented": True, "reason": "no_source (source_fields empty - Loupe's flag)", "not_held": []}
    not_held = [s for s in srcs if s not in av]
    usable = [s for s in srcs if s in av and not (s == "photograph" and field not in photo)]
    if usable:
        return {"invented": False, "reason": None, "not_held": not_held}
    if "photograph" in srcs and "photograph" in av:
        return {"invented": True, "reason": f"a photograph cannot give {field} (Folio's rules 11-12" + (", 16" if "inscription" in photo else "") + ")", "not_held": not_held}
    return {"invented": True, "reason": "named sources Folio did not have: " + ", ".join(not_held), "not_held": not_held}


def numbers_not_in_sources(field: str, value, source_numbers: set, notice: dict) -> list:
    """Years (and, for dimensions, every measurement) in the value that appear nowhere in what Folio was given - to read, not counted."""
    text = as_text(value)
    nums = sorted({int(n) if float(n).is_integer() else n for n in numbers(text)}) if field == "dimensions" else sorted(years(text))
    dated = span(notice.get("date")) if field in ("date_normalised", "period") else None
    out = []
    for n in nums:
        key = str(n)
        if key in source_numbers or (dated and isinstance(n, int) and dated[0] <= n <= dated[1]):
            continue
        out.append(n)
    return out


def number_set(*texts) -> set:
    out = set()
    for t in texts:
        for n in numbers(t):
            out.add(str(int(n)) if float(n).is_integer() else str(n))
    return out


# ----------------------------------------------------------------------------- the inputs: the frozen golden set, the curated records
def sha256_of(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_golden(path: str) -> dict:
    """Read the frozen golden set and find its shape. golden_set.py --freeze writes {purpose, frozen, count, objects:
    [{ref, inventory, reference_record, note}]}; a list of records, `records`/`items` lists and a flat record per entry are read too.
    Returns {objects, shape, meta, problems (stop the run), warnings}."""
    out = {"path": path, "objects": [], "shape": None, "meta": {}, "problems": [], "warnings": []}
    if not os.path.exists(path):
        out["problems"].append(f"not found: {path} - the golden set is frozen on the dev box only (src\\agents\\golden_set.py --freeze, F-12)")
        return out
    out["bytes"] = os.path.getsize(path); out["sha256"] = sha256_of(path)
    try:
        with open(path, encoding="utf-8-sig") as f:
            doc = json.load(f)
    except ValueError as ex:
        out["problems"].append(f"not valid JSON: {ex}")
        return out
    if isinstance(doc, dict):
        key = next((k for k in ("objects", "records", "items", "golden_set", "references") if isinstance(doc.get(k), list)), None)
        if key is None:
            out["problems"].append(f"no list of records in the file - top-level keys: {sorted(doc)[:12]}")
            return out
        entries = doc[key]; out["meta"] = {k: doc[k] for k in ("purpose", "frozen", "count") if k in doc}
        out["shape"] = f"{{{', '.join(sorted(doc))}}} -> {key}[]"
    elif isinstance(doc, list):
        entries = doc; out["shape"] = "a list of entries"
    else:
        out["problems"].append(f"the file holds a {type(doc).__name__}, not a list of records")
        return out
    seen, record_keys = set(), set()
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            out["problems"].append(f"entry {i + 1}: not an object ({type(e).__name__})"); continue
        rec_key = next((k for k in ("reference_record", "record", "reference") if k in e), None)
        rec = e.get(rec_key) if rec_key else (e if any(k in e for k in ("title", "author")) else None)
        ref = e.get("ref") or e.get("objectId") or e.get("object_id") or (rec.get("ref") if isinstance(rec, dict) else None)
        if not ref:
            out["problems"].append(f"entry {i + 1}: no ref (keys {sorted(e)[:8]})"); continue
        ref = str(ref)
        if ref in seen:
            out["problems"].append(f"{ref}: listed twice"); continue
        seen.add(ref)
        if not isinstance(rec, dict) or not rec:
            out["problems"].append(f"{ref}: no reference record (expected under 'reference_record')"); continue
        record_keys.add(rec_key or "(flat)")
        if not any(not empty(rec.get(FIELD_RULES[f][0])) for f in FIELD_RULES if f != "keywords"):
            out["problems"].append(f"{ref}: the reference record holds none of the compared fields (keys {sorted(rec)[:10]})"); continue
        if rec.get("ref") and str(rec["ref"]) != ref:
            out["warnings"].append(f"{ref}: its record says ref {rec['ref']}")
        out["objects"].append({"ref": ref, "inventory": e.get("inventory") or rec.get("inventory"), "reference": rec, "note": e.get("note") or ""})
    if out["shape"] and record_keys:
        out["shape"] += " {ref, " + "/".join(sorted(record_keys)) + "}"
    n = len(out["objects"])
    if "count" in out["meta"] and out["meta"]["count"] != n:
        out["warnings"].append(f"the file says count {out['meta']['count']} and holds {n} usable records (golden_set.py freezes only the refs it found in the store)")
    if n and n != PLAN_SIZE:
        out["warnings"].append(f"{n} records - the plan's golden set is {PLAN_SIZE}")
    if not n and not out["problems"]:
        out["problems"].append("no records in the file")
    return out


def load_curated(path: str, refs) -> dict:
    """The curated Joconde records (data\\joconde_curate.py: a JSON list; load_events.read_records also takes {records: [...]})."""
    out = {"path": path, "records": {}, "missing": [], "warnings": [], "count": 0}
    if not os.path.exists(path):
        out["warnings"].append(f"not found: {path} - the date-flag check needs the five known data-quality records")
        out["missing"] = list(refs); return out
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except ValueError as ex:
        out["warnings"].append(f"not valid JSON: {ex}"); out["missing"] = list(refs); return out
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        data = data["records"]
    if not isinstance(data, list):
        out["warnings"].append(f"expected a list of records, found a {type(data).__name__}"); out["missing"] = list(refs); return out
    out["count"] = len(data)
    index = {str(r.get("ref")): r for r in data if isinstance(r, dict) and r.get("ref")}
    for ref in refs:
        if ref in index: out["records"][ref] = index[ref]
        else: out["missing"].append(ref)
    if out["missing"]:
        out["warnings"].append(f"not in the curated records: {', '.join(out['missing'])}")
    return out


def re_home(rec: dict) -> dict:
    """The record as the store holds it: load_events.stand_in() re-homes a Joconde record to MNAR (museum, location)."""
    try:
        import load_events
        return load_events.stand_in(rec)
    except Exception:                                       # pragma: no cover - the repo always has it
        return dict(rec)


def notice_of(ref: str, rec: dict, fields_in) -> dict:
    """folio_v0.notice_for()'s notice, built from a record instead of the store."""
    n = {k: rec.get(k) for k in fields_in if rec.get(k) not in (None, "", "None")}
    n["ref"] = ref
    return n


def folio_module():
    import folio_v0
    return folio_v0


def build_plan(golden: dict, curated: dict | None, fields_in, data_quality: bool, limit: int = 0) -> list[dict]:
    plan = [{"ref": o["ref"], "kind": "golden", "inventory": o["inventory"], "notice": notice_of(o["ref"], o["reference"], fields_in)} for o in golden["objects"]]
    if data_quality and curated:
        have = {p["ref"] for p in plan}
        for ref in DATA_QUALITY:
            if ref in have:
                continue
            rec = curated["records"].get(ref)
            if rec:
                plan.append({"ref": ref, "kind": "data_quality", "inventory": rec.get("inventory"), "notice": notice_of(ref, re_home(rec), fields_in),
                             "record": re_home(rec)})
    return plan[:limit] if limit else plan


# ----------------------------------------------------------------------------- prices
def read_prices(path: str = COST_DOC) -> dict:
    """USD per 1M tokens from the cost estimate's §1 table ('| Azure OpenAI gpt-5.4-mini, Data Zone | $0.83 / 1M input · $4.95 /
    1M output |'); the built-in figures (the same document, 14 Oct) when the file cannot be read."""
    found = {}
    try:
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                m = re.match(r"\|\s*Azure OpenAI\s+(gpt-[\w.\-]+)\s*,\s*Data Zone\s*\|\s*\$([\d.]+)\s*/\s*1M input.*?\$([\d.]+)\s*/\s*1M output", line, re.I)
                if m:
                    found[m.group(1)] = {"in": float(m.group(2)), "out": float(m.group(3))}
    except OSError:
        pass
    if found:
        return {"source": rel(path), "models": found}
    return {"source": "built in (model-prices.md v1.5 §1, 14 Oct 2026) - the document could not be read", "models": dict(PRICES)}


def cost(tokens_in, tokens_out, price: dict | None):
    if price is None or tokens_in is None or tokens_out is None:
        return None
    return tokens_in * price["in"] / 1e6 + tokens_out * price["out"] / 1e6


# -----------------------------------------------------------------------------
def usage_of(result) -> dict | None:
    """Token counts as the Agent Framework reports them on a run (usage_details: input/output_token_count, an object or a dict),
    or as an OpenAI usage block (prompt/completion_tokens, input/output_tokens). None when the result carries none."""
    for holder in (result, getattr(result, "raw_representation", None)):
        for attr in ("usage_details", "usage"):
            u = getattr(holder, attr, None) if holder is not None else None
            if u is None:
                continue
            get = (lambda k, u=u: u.get(k)) if isinstance(u, dict) else (lambda k, u=u: getattr(u, k, None))
            i = next((get(k) for k in ("input_token_count", "prompt_tokens", "input_tokens") if isinstance(get(k), (int, float))), None)
            o = next((get(k) for k in ("output_token_count", "completion_tokens", "output_tokens") if isinstance(get(k), (int, float))), None)
            if i is not None or o is not None:
                return {"in": int(i or 0), "out": int(o or 0)}
    return None


class _Tap:
    """Wraps the agent folio_v0 builds so every run's token counts are kept; everything else passes through."""
    def __init__(self, agent, sink: list):
        self._agent, self._sink = agent, sink

    async def run(self, *a, **kw):
        r = await self._agent.run(*a, **kw)
        self._sink.append(usage_of(r))
        return r

    def __getattr__(self, name):
        return getattr(self._agent, name)


def _store_forbidden(*a, **kw):
    raise RuntimeError("the golden-set run never opens the event store (golden_set_run.py)")


class LiveFolio:
    """Folio's own code path, folio_v0.propose(), on the direct route with the model chosen per call. Patches are made on the
    imported modules of THIS process only and undone by close()."""
    label = "live"

    def __init__(self, photographs: bool = False, timeout: float = 180.0):
        import folio_v0 as folio, folio_agent
        self.folio, self.agent_mod, self.photographs, self.timeout = folio, folio_agent, photographs, timeout
        self.agent_ignored = folio_agent.AGENT_ID or ""
        self.store_calls: list = []
        self._saved = {(folio, "DEPLOYMENT"): folio.DEPLOYMENT, (folio, "build_agent"): folio.build_agent, (folio, "get_container"): folio.get_container,
                       (folio, "READ_IMAGES"): folio.READ_IMAGES, (folio_agent, "AGENT_ID"): folio_agent.AGENT_ID,
                       (folio_agent, "AGENT_REF_NAME"): folio_agent.AGENT_REF_NAME}
        try:
            import load_events
            self._saved[(load_events, "get_container")] = load_events.get_container
            load_events.get_container = self._guard
        except Exception:                                   # pragma: no cover
            pass
        folio_agent.AGENT_ID = ""; folio_agent.AGENT_REF_NAME = ""      # hosted() is False: the direct route, the model named per call
        folio.get_container = self._guard
        folio.READ_IMAGES = bool(photographs)
        self.usage: list = []
        original = folio.build_agent

        def tapped(*a, **kw):
            if kw.get("hosted"):
                raise RuntimeError("the registered agent's route is not used by the golden-set run")
            return _Tap(original(*a, **kw), self.usage)
        folio.build_agent = tapped

    def _guard(self, *a, **kw):
        self.store_calls.append(a)
        _store_forbidden()

    def route(self) -> dict:
        gw = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
        return {"name": "direct (the deployment named per call)", "via": f"gateway {gw}" if gw else f"identity, {self.folio.AOAI_ENDPOINT}",
                "fallback": "direct by identity if the gateway call fails" if gw else None,
                "agent_route_ignored": self.agent_ignored or None, "photographs": self.photographs}

    def versions(self) -> dict:
        import folio_tools
        return {"prompt_version": self.folio.PROMPT_VERSION, "tools_version": folio_tools.TOOLS_VERSION, "fields_out": list(self.folio.FIELDS_OUT)}

    async def propose(self, notice: dict, model: str) -> dict:
        folio = self.folio
        folio.DEPLOYMENT = model
        self.usage.clear()
        image = folio.image_for(notice["ref"]) if (self.photographs and notice.get("has_image")) else None
        buf = io.StringIO(); t0 = time.perf_counter()
        try:
            with contextlib.redirect_stdout(buf):
                data, raw, prompt = await asyncio.wait_for(folio.propose(dict(notice), None, image), timeout=self.timeout)
        except BaseException as ex:
            ex.folio_log = buf.getvalue().splitlines()[-12:]           # what Folio printed before it stopped
            raise
        secs = time.perf_counter() - t0
        runs = [u for u in self.usage if u is not None]
        usage = {"in": sum(u["in"] for u in runs), "out": sum(u["out"] for u in runs), "runs": len(self.usage), "reported_runs": len(runs)} if runs else None
        results = tool_results(prompt)
        tools_used = data.get("tools_used") or []
        sent = image is not None and "did not accept the picture message" not in buf.getvalue()   # folio_v0 drops a refused picture and says so
        return {"data": data, "seconds": round(secs, 2), "usage": usage, "runtime": data.get("runtime"), "model_called": folio.DEPLOYMENT,
                "timings": data.get("timings"),                                   # v1.3: Folio v0.8.1's parts of the time (None from an older Folio)
                "image_sent": bool(sent), "sources_available": available_sources(notice, bool(sent), results, tools_used),
                "source_numbers": sorted(number_set(prompt, " ".join(str(u.get("en") or "") for u in tools_used if isinstance(u, dict)))),
                "chars": {"in": len(folio.INSTRUCTIONS) + len(prompt), "out": len(raw or "")}, "log": buf.getvalue().splitlines()[-12:]}

    def close(self):
        for (mod, name), value in self._saved.items():
            setattr(mod, name, value)


class StubFolio:
    """--dry-run: answers in Folio's shape from the notice alone - no model, no tool, no network, no store; deterministic.
    The first model copies what the notice holds and declares the rest gaps; the others vary it (an author without its first
    names, a description cut short, a subject guessed from the title) and, on about one record in ten, propose one field without
    a source - so the rehearsal shows every column, the never-fail line included. The numbers say nothing about Folio."""
    label = "stub"

    def __init__(self, models: list[str], fields_out=None):
        self.models = models
        self.fields_out = list(fields_out or FIELD_RULES)

    def route(self) -> dict:
        return {"name": "stub (no model)", "via": None, "fallback": None, "agent_route_ignored": None, "photographs": False}

    def versions(self) -> dict:
        return {"prompt_version": "stub", "tools_version": "stub", "fields_out": self.fields_out}

    async def propose(self, notice: dict, model: str) -> dict:
        variant = self.models.index(model) if model in self.models else 0
        h = sum(map(ord, notice["ref"]))
        def f(value, srcs, conf=0.9):
            return {"value": value, "confidence": conf, "rationale": "stub", "rationale_en": "stub", "source_fields": srcs}
        def gap(why="stub: no source gives this field"):
            return {"value": None, "gap": True, "gap_fr": why, "gap_en": why, "confidence": 0.0, "rationale": why, "source_fields": []}
        p = {name: gap() for name in self.fields_out}
        t = str(notice.get("title") or "")
        if t:
            p["title_display"] = f(t[:1].upper() + t[1:].lower() if t.isupper() else t, ["title"])
        a = str(notice.get("author") or "")
        if a:
            p["author_display"] = f(a.split("(")[0].split()[0] if variant and h % 4 == 1 else a.split("(")[0].strip(), ["author"])
        d = str(notice.get("date") or "")
        if d:
            p["date_normalised"] = f(d, ["date"])
            s = span(d)
            if s:
                c = (s[0] - 1) // 100 + 1
                roman = {15: "XVe", 16: "XVIe", 17: "XVIIe", 18: "XVIIIe", 19: "XIXe", 20: "XXe"}.get(c, f"{c}e")
                p["period"] = f(f"{roman} siècle", ["date"], 0.7)
        for name in ("technique", "dimensions"):
            if notice.get(name):
                p[name] = f(str(notice[name]), [name])
        desc = str(notice.get("description") or "")
        if desc:
            p["description"] = f(desc if not variant else desc.split(".")[0], ["description"], 0.8)
            p["description"]["value_en"] = "stub"
        kws = [x for x in (notice.get("domain"), notice.get("denomination"), notice.get("technique")) if x]
        if kws:
            p["keywords"] = f([str(x).split(";")[0].strip() for x in kws], ["domain", "technique"], 0.8)
        if variant and t:
            p["subject"] = f(t, ["title"], 0.5)
        if variant and h % 10 == 0:
            target = "school" if "school" in p else self.fields_out[-1]
            p[target] = {"value": "France", "confidence": 0.4, "rationale": "stub", "source_fields": []}
        flags = []
        born = re.search(r"\((\d{4})\s*[-–]\s*(\d{4})\)", a)
        s = span(d)
        if born and s and (s[1] < int(born.group(1)) or s[0] > int(born.group(2))):
            flags.append({"code": "date_before_author_birth" if s[1] < int(born.group(1)) else "date_after_author_death", "fr": "stub", "en": "stub"})
        elif s and s[1] - s[0] > 100:
            flags.append({"code": "date_inconsistent", "fr": "stub", "en": "stub"})
        elif years(d) and (max(years(d)) > 1950 or (variant == 0 and "(d'après)" in a)):
            flags.append({"code": "date_inconsistent", "fr": "stub", "en": "stub"})
        data = {"proposal": p, "data_quality_flags": flags, "needs_human": True, "tools_used": [], "runtime": "stub", "image_seen": None}
        notice_chars = len(json.dumps(notice, ensure_ascii=False))
        return {"data": data, "seconds": 0.0, "usage": {"in": 6000 + notice_chars // 4, "out": 2400 - 600 * variant, "runs": 1}, "runtime": "stub",
                "model_called": model, "image_sent": False, "sources_available": available_sources(notice, False, {}, []),
                "source_numbers": sorted(number_set(json.dumps(notice, ensure_ascii=False))), "chars": {"in": notice_chars, "out": 0}, "log": []}

    def close(self):
        pass


# ----------------------------------------------------------------------------- scoring
def score_result(item: dict, reference: dict | None, res: dict, photo: tuple = PHOTO_FIELDS) -> dict:
    """The rows of one Folio answer: one per proposed field (compared when the record is a golden one), the invented check on
    every field, the flags. `photo`: what a photograph may give under the answering Folio's rules (v1.1)."""
    proposal = ((res.get("data") or {}).get("proposal")) or {}
    available = res.get("sources_available") or []
    src_numbers = set(res.get("source_numbers") or [])
    rows = []
    for field in FIELD_RULES:
        spec = proposal.get(field)
        if spec is not None and not isinstance(spec, dict):
            spec = {"value": spec, "source_fields": []}
        spec = spec or {}
        value = spec.get("value")
        inv = invented(field, spec, available, photo)
        row = {"field": field, "value": value, "sources": source_list(spec), "confidence": spec.get("confidence"),
               "invented": inv["invented"], "invented_reason": inv["reason"], "sources_not_held": inv["not_held"]}
        if empty(value):
            if item["kind"] == "golden":
                has_ref = (bool(keyword_terms(reference)[0]) if field == "keywords" else not empty(reference.get(FIELD_RULES[field][0])))
                row["verdict"] = "gap" if has_ref else "gap_no_reference"
            else:
                row["verdict"] = "gap"
        else:
            row["numbers_not_in_sources"] = numbers_not_in_sources(field, value, src_numbers, item["notice"])
            if item["kind"] == "golden":
                row.update(compare(field, value, reference))
            else:
                row["verdict"] = "not_compared"
        rows.append(row)
    flags = [fl.get("code") if isinstance(fl, dict) else str(fl) for fl in ((res.get("data") or {}).get("data_quality_flags") or [])]
    return {"rows": rows, "flags": flags}


def _pct(n, d):
    return round(100.0 * n / d, 1) if d else None


def _p95(xs):
    return round(sorted(xs)[max(0, int(len(xs) * 0.95) - 1)], 1) if xs else None


def time_parts(tims: list) -> dict | None:
    """slowest of them, the national catalogue), the model, the JSON retries, the tool calls the model made - with the settings that answered."""
    if not tims:
        return None
    f = lambda key: [float(t.get(key) or 0.0) for t in tims]
    look = lambda name: [float((t.get("lookup") or {}).get(name) or 0.0) for t in tims]
    lk, md, nat = f("lookups_s"), f("model_s"), look("national")
    calls = [int(t.get("model_tool_calls") or 0) for t in tims]
    return {"records": len(tims), "lookups_p50": round(statistics.median(lk), 1), "lookups_p95": _p95(lk),
            "national_p95": _p95(nat), "model_p50": round(statistics.median(md), 1), "model_p95": _p95(md),
            "json_retries": sum(1 for t in tims if t.get("json_retried") or float(t.get("json_retry_s") or 0.0) > 0), "model_tool_calls_mean": round(sum(calls) / len(calls), 1),
            "model_tool_calls_max": max(calls), "reasoning_effort": sorted({str(t.get("reasoning_effort")) for t in tims}),
            "model_tools": sorted({str(t.get("model_tools")) for t in tims}), "routes": sorted({str(t.get("route")) for t in tims})}


def summarise(run: dict, models: list[str], prices: dict) -> dict:
    """The table's numbers per model, from the stored answers (so --rescore gives the same as the run)."""
    plan, refs = run["plan"], run["references"]
    out = {"summary": {}, "per_field": {}, "date_flags": {}, "rows": []}
    photo = photo_fields((run.get("folio") or {}).get("prompt_version"))     # v1.1: the answering Folio's own rules (an inscription from v0.8.0)
    for m in models:
        res_m = run["results"].get(m, {})
        s = {"records_planned": sum(1 for p in plan if p["kind"] == "golden"), "answered": 0, "errors": 0, "proposed": 0, "compared": 0,
             "accepted": 0, "edited": 0, "rejected": 0, "no_reference": 0, "gaps_with_reference": 0, "invented": 0, "invented_data_quality": 0,
             "numbers_to_read": 0}
        pf = {f: {"accepted": 0, "edited": 0, "rejected": 0, "no_reference": 0, "gap": 0, "gap_no_reference": 0, "invented": 0} for f in FIELD_RULES}
        secs, toks, chars, errors, invented_rows = [], [], [], [], []
        tims = []                                                   # v1.3: the parts of the time, where Folio records them
        dq = {}
        for item in plan:
            res = res_m.get(item["ref"])
            if res is None:
                continue
            if res.get("error"):
                errors.append({"ref": item["ref"], "kind": item["kind"], "error": res["error"]})
                if item["kind"] == "golden": s["errors"] += 1
                else: dq[item["ref"]] = {"error": res["error"]}
                continue
            scored = score_result(item, refs.get(item["ref"]) if item["kind"] == "golden" else None, res, photo)
            for row in scored["rows"]:
                out["rows"].append({"model": m, "ref": item["ref"], "kind": item["kind"], **row})
                if row["invented"]:
                    invented_rows.append({"ref": item["ref"], "field": row["field"], "reason": row["invented_reason"], "kind": item["kind"]})
            if item["ref"] in DATA_QUALITY:
                expect, why = DATA_QUALITY[item["ref"]]
                raised = [c for c in scored["flags"] if c in DATE_FLAG_CODES]
                title_flag = any(isinstance(fl, dict) and re.search(r"portait|titre|title|typo|faute", f"{fl.get('fr')} {fl.get('en')}", re.I)
                                 for fl in ((res.get("data") or {}).get("data_quality_flags") or []))
                dq[item["ref"]] = {"expected_date_flag": expect, "why": why, "date_flags": raised, "all_flags": scored["flags"],
                                   "correct": bool(raised) == expect, **({"title_typo_flagged": title_flag} if not expect else {})}
            if item["kind"] != "golden":
                s["invented_data_quality"] += sum(1 for r in scored["rows"] if r["invented"])
                continue
            s["answered"] += 1
            secs.append(res.get("seconds") or 0.0)
            if isinstance(res.get("timings"), dict):
                tims.append(res["timings"])
            if res.get("usage"): toks.append((res["usage"]["in"], res["usage"]["out"]))
            if res.get("chars"): chars.append((res["chars"]["in"], res["chars"]["out"]))
            for row in scored["rows"]:
                v, f = row["verdict"], row["field"]
                if v in ("accepted", "edited", "rejected"):
                    s[v] += 1; s["compared"] += 1; s["proposed"] += 1; pf[f][v] += 1
                elif v == "no_reference":
                    s["no_reference"] += 1; s["proposed"] += 1; pf[f]["no_reference"] += 1
                elif v == "gap":
                    s["gaps_with_reference"] += 1; pf[f]["gap"] += 1
                elif v == "gap_no_reference":
                    pf[f]["gap_no_reference"] += 1
                if row["invented"]:
                    s["invented"] += 1; pf[f]["invented"] += 1
                if row.get("numbers_not_in_sources"):
                    s["numbers_to_read"] += 1
        for k in ("accepted", "edited", "rejected"):
            s[f"{k}_pct"] = _pct(s[k], s["compared"])
        s["seconds_p50"] = round(statistics.median(secs), 1) if secs else None
        s["seconds_p95"] = _p95(secs); s["seconds_max"] = round(max(secs), 1) if secs else None
        s["time_parts"] = time_parts(tims)                         # v1.3
        price = prices["models"].get(m)
        if toks:
            ti, to = sum(t[0] for t in toks) / len(toks), sum(t[1] for t in toks) / len(toks)
            s["tokens"] = {"in": round(ti), "out": round(to), "basis": "reported" if len(toks) == s["answered"] else f"reported for {len(toks)} of {s['answered']}"}
        elif chars:
            ti, to = sum(c[0] for c in chars) / len(chars) / CHARS_PER_TOKEN, sum(c[1] for c in chars) / len(chars) / CHARS_PER_TOKEN
            s["tokens"] = {"in": round(ti), "out": round(to), "basis": f"~ from characters ({CHARS_PER_TOKEN} a token; reasoning not counted) - the framework reported none"}
        else:
            ti = to = None; s["tokens"] = None
        c = cost(ti, to, price)
        s["cost_per_record_usd"] = round(c, 4) if c is not None else None
        s["price_per_1M"] = price
        dq_done = [v for v in dq.values() if "correct" in v]
        s["date_flags_correct"] = sum(1 for v in dq_done if v["correct"]) if dq else None
        s["date_flags_measured"] = len(dq_done)
        s["targets"] = {"accepted_pct": None if s["accepted_pct"] is None else s["accepted_pct"] >= TARGETS["accepted_pct"],
                        "rejected_pct": None if s["rejected_pct"] is None else s["rejected_pct"] <= TARGETS["rejected_pct"],
                        "invented": (s["invented"] + s["invented_data_quality"]) == 0,
                        "date_flags": None if not dq else (s["date_flags_correct"] == len(DATA_QUALITY))}
        s["error_list"] = errors
        s["invented_list"] = invented_rows
        out["summary"][m], out["per_field"][m], out["date_flags"][m] = s, pf, dq
    return out


# ----------------------------------------------------------------------------- the printed table
def _fmt_pct(s, k):
    v = s.get(f"{k}_pct")
    return "-" if v is None else f"{v:5.1f} % {s[k]:3d}"


def _mark(ok):
    return "" if ok is None else ("  met" if ok else "  MISSED")


def print_table(run: dict, scored: dict, models: list[str]) -> None:
    S = scored["summary"]; W = 26
    golden_n = sum(1 for p in run["plan"] if p["kind"] == "golden"); dq_n = sum(1 for p in run["plan"] if p["kind"] == "data_quality")
    dry = "  DRY RUN - a stub Folio: the numbers rehearse the table, they say nothing about Folio"
    mode = {"dry-run": dry, "rescore": "  (rescored)" + (dry if run.get("mode_of_the_answers") == "dry-run" else "")}.get(run["mode"], "")
    print(f"\n== M2 Folio field accuracy - golden set {golden_n} records" + (f" + {dq_n} data-quality" if dq_n else "") + f" - {run['runner']} =={mode}")
    r = run.get("route") or {}
    print(f"route: {r.get('name')}" + (f" via {r['via']}" if r.get("via") else "") + f" - photographs {'on' if r.get('photographs') else 'off'}"
          + f" - Folio prompt {run['folio'].get('prompt_version')}" + (" - the registered agent ignored for this run" if r.get("agent_route_ignored") else ""))
    if not run.get("complete"):
        print("INCOMPLETE - the run stopped before the end; the numbers cover what was answered")
    head = f"{'':34}" + "".join(f"{m:>{W}}" for m in models) + f"   {'target':<20}"
    print(head)

    def line(label, cells, target=""):
        print(f"{label:34}" + "".join(f"{c:>{W}}" for c in cells) + f"   {target:<20}")
    line("records answered (errors)", [f"{S[m]['answered']} of {S[m]['records_planned']} ({S[m]['errors']})" for m in models])
    line("fields proposed", [str(S[m]["proposed"]) for m in models])
    line("  compared with the reference", [str(S[m]["compared"]) for m in models])
    line("accepted unchanged", [_fmt_pct(S[m], "accepted") + _mark(S[m]["targets"]["accepted_pct"]) for m in models], f">= {TARGETS['accepted_pct']:.0f} %")
    line("edited", [_fmt_pct(S[m], "edited") for m in models])
    line("rejected", [_fmt_pct(S[m], "rejected") + _mark(S[m]["targets"]["rejected_pct"]) for m in models], f"<= {TARGETS['rejected_pct']:.0f} %")
    line("invented (no source held)", [f"{S[m]['invented']}" + (f" + {S[m]['invented_data_quality']} dq" if S[m]["invented_data_quality"] else "") + _mark(S[m]["targets"]["invented"]) for m in models], "0 - a never-fail")
    line("gaps where the reference has one", [str(S[m]["gaps_with_reference"]) for m in models])
    line("proposed, no reference to compare", [str(S[m]["no_reference"]) for m in models])
    line("date flags correct (5 known)", [("-" if S[m]["date_flags_correct"] is None else f"{S[m]['date_flags_correct']} of {len(DATA_QUALITY)}"
                                           + (f" ({len(DATA_QUALITY) - S[m]['date_flags_measured']} unmeasured)" if S[m]["date_flags_measured"] < len(DATA_QUALITY) else ""))
                                          + _mark(S[m]["targets"]["date_flags"]) for m in models], "5 of 5")
    line("seconds per record p50 / p95", [("-" if S[m]["seconds_p50"] is None else f"{S[m]['seconds_p50']} / {S[m]['seconds_p95']}") for m in models], f"M7: Folio p95 <= {TARGETS['folio_p95_s']:.0f} s")
    line("  where: lookups p50 / p95", [("-" if not S[m].get("time_parts") else f"{S[m]['time_parts']['lookups_p50']} / {S[m]['time_parts']['lookups_p95']}") for m in models], "v1.3")
    line("  where: the model p50 / p95", [("-" if not S[m].get("time_parts") else f"{S[m]['time_parts']['model_p50']} / {S[m]['time_parts']['model_p95']}") for m in models])
    line("  tool calls by the model, mean", [("-" if not S[m].get("time_parts") else f"{S[m]['time_parts']['model_tool_calls_mean']} (max {S[m]['time_parts']['model_tool_calls_max']})") for m in models])
    line("  JSON retries", [("-" if not S[m].get("time_parts") else str(S[m]["time_parts"]["json_retries"])) for m in models])
    line("tokens per record in / out", [("-" if not S[m]["tokens"] else ("~" if S[m]["tokens"]["basis"].startswith("~") else "") + f"{S[m]['tokens']['in']:,} / {S[m]['tokens']['out']:,}") for m in models])
    line("cost per record (USD)", [("-" if S[m]["cost_per_record_usd"] is None else ("~" if (S[m]["tokens"] or {}).get("basis", "").startswith("~") else "") + f"{S[m]['cost_per_record_usd']:.4f}") for m in models], f"M10: <= {TARGETS['cost_per_record_usd']:.2f} all assistants")
    line("fields with numbers to read", [str(S[m]["numbers_to_read"]) for m in models], "not counted")
    print(f"\nper field - accepted / edited / rejected of compared  [gaps with a reference, invented]")
    for f in FIELD_RULES:
        cells = []
        for m in models:
            c = scored["per_field"][m][f]
            cells.append(f"{c['accepted']}/{c['edited']}/{c['rejected']}  [{c['gap']}, {c['invented']}]")
        line(f"  {f}", cells)
    for m in models:
        for x in S[m]["invented_list"][:15]:
            print(f"invented  {m}: {x['ref']} {x['field']} - {x['reason']}" + (" (data-quality record)" if x["kind"] != "golden" else ""))
        if len(S[m]["invented_list"]) > 15:
            print(f"invented  {m}: ... {len(S[m]['invented_list']) - 15} more in the file (rows with invented: true)")
        for ref, v in scored["date_flags"][m].items():
            if v.get("error"):
                print(f"date flag {m}: {ref} not measured - {v['error'][:90]}")
            elif not v["correct"]:
                print(f"date flag {m}: {ref} " + ("missed - expected a date flag" if v["expected_date_flag"] else "raised where the date is plausible")
                      + f" ({v['why']}); raised: {', '.join(v['all_flags']) or 'none'}")
        for e in S[m]["error_list"][:10]:
            print(f"error     {m}: {e['ref']} - {e['error'][:110]}")
        if len(S[m]["error_list"]) > 10:
            print(f"error     {m}: ... {len(S[m]['error_list']) - 10} more in the file")
    tok_basis = {m: (S[m]["tokens"] or {}).get("basis") for m in models}
    if any(b and b != "reported" for b in tok_basis.values()):
        print("tokens: " + " - ".join(f"{m} {b}" for m, b in tok_basis.items() if b))
    print(f"prices: {run['prices']['source']} - " + " - ".join(f"{m} ${v['in']} / ${v['out']} per 1M in/out" for m, v in run["prices"]["models"].items() if m in models))


# ----------------------------------------------------------------------------- the run
def write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, path)


def finish(run: dict, models: list[str], out_path: str) -> dict:
    scored = summarise(run, models, run["prices"])
    run.update(scored)
    try:
        write_json(out_path, run)
    except OSError as ex:                                   # e.g. the file held open by another program on Windows: never lose the run
        alt = re.sub(r"\.json$", "", out_path) + datetime.datetime.now().strftime("-%Y%m%d-%H%M%S") + ".json"
        print(f"could not write {rel(out_path)} ({type(ex).__name__}: {ex}) - writing {rel(alt)} instead")
        write_json(alt, run); out_path = alt
    print_table(run, scored, models)
    dry = run["mode"] == "dry-run" or run.get("mode_of_the_answers") == "dry-run"
    tail = " (DRY RUN - stub Folio, no model called)" if dry else ""
    print(f"\nwritten {rel(out_path)}{tail} - keep the table")
    return scored


def run_models(folio, plan: list[dict], models: list[str], golden: dict, curated: dict | None, out_path: str, mode: str, prices: dict) -> int:
    run = {"measure": "M2 - Folio field accuracy on the golden set (measurement plan M2)", "runner": VERSION, "mode": mode,
           "run_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "complete": False, "models": models,
           "golden_set": {"path": rel(golden["path"]), "sha256": golden.get("sha256"), "shape": golden.get("shape"), **golden.get("meta", {}),
                          "records": len(golden["objects"])},
           "data_quality": {"path": rel(curated["path"]) if curated else None, "expected": {k: {"date_flag": v[0], "why": v[1]} for k, v in DATA_QUALITY.items()},
                            "missing": (curated or {}).get("missing", list(DATA_QUALITY)) if curated else list(DATA_QUALITY)},
           "route": folio.route(), "folio": folio.versions(), "prices": prices, "targets": TARGETS,
           "plan": [{k: v for k, v in p.items() if k != "record"} for p in plan],
           "references": {o["ref"]: o["reference"] for o in golden["objects"]}, "results": {m: {} for m in models}}
    n = len(plan)
    print(f"golden-set run - {VERSION} - {mode} - models {', '.join(models)} - {n} records "
          f"({sum(1 for p in plan if p['kind'] == 'golden')} golden + {sum(1 for p in plan if p['kind'] == 'data_quality')} data-quality)")
    r = run["route"]
    print(f"  route: {r['name']}" + (f" via {r['via']}" if r.get("via") else "") + (f" (fallback: {r['fallback']})" if r.get("fallback") else "")
          + f" - photographs {'on' if r.get('photographs') else 'off'}")
    if r.get("agent_route_ignored"):
        print(f"  FOLIO_AGENT_NAME/ID={r['agent_route_ignored']} is set here: ignored for this run - the registered agent's model is fixed at registration")

    saved_note: list = []

    async def go():
        for i, item in enumerate(plan):
            for m in models:
                t0 = time.perf_counter()
                try:
                    res = await folio.propose(item["notice"], m)
                except asyncio.TimeoutError:
                    res = {"error": f"no answer in {getattr(folio, 'timeout', 0):g} s (timeout)", "seconds": round(time.perf_counter() - t0, 2)}
                except Exception as ex:
                    res = {"error": f"{type(ex).__name__}: {str(ex)[:300]}", "seconds": round(time.perf_counter() - t0, 2), "log": getattr(ex, "folio_log", [])}
                run["results"][m][item["ref"]] = res
                if res.get("error"):
                    print(f"  [{i + 1:2}/{n}] {item['ref']:16} {m:14} ERROR {res['error'][:90]}", flush=True)
                else:
                    prop = (res["data"].get("proposal") or {})
                    k = sum(1 for f in FIELD_RULES if isinstance(prop.get(f), dict) and not empty(prop[f].get("value")))
                    u = res.get("usage")
                    print(f"  [{i + 1:2}/{n}] {item['ref']:16} {m:14} {res['seconds']:6.1f} s  {k:2} fields  {len(res['data'].get('data_quality_flags') or []):2} flags"
                          + (f"  tokens {u['in']:,}/{u['out']:,}" if u else "") + f"  {res.get('runtime') or ''}", flush=True)
            try:
                write_json(out_path, run)                   # saved as it goes: a closed window loses nothing already answered
            except OSError as ex:
                if not saved_note:
                    print(f"  note: could not save {rel(out_path)} as it goes ({type(ex).__name__}) - the run goes on; the file is written at the end", flush=True)
                saved_note.append(1)

    if sys.platform == "win32":                             # as host.py: the selector loop on Windows
        try:
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", DeprecationWarning)
                asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        except Exception:
            pass
    try:
        asyncio.run(go())
        run["complete"] = True
    except KeyboardInterrupt:
        run["interrupted"] = True
        print("\ninterrupted - scoring what was answered")
    except Exception as ex:                                 # the loop itself failed (not one record): keep and score what was answered
        run["aborted"] = f"{type(ex).__name__}: {str(ex)[:300]}"
        print(f"\nthe run stopped: {run['aborted']} - scoring what was answered")
    finally:
        folio.close()
    scored = finish(run, models, out_path)
    answered = sum(scored["summary"][m]["answered"] for m in models)
    return 0 if answered else 1


# ----------------------------------------------------------------------------- --check
def _has_module(name: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def check(a) -> int:
    print(f"{VERSION} - check: reads the files, calls no model, opens no store, uses no network")
    g = load_golden(a.golden)
    print(f"golden set: {g['path']}" + (f" ({g['bytes']:,} bytes, sha256 {g['sha256'][:16]}...)" if g.get("sha256") else ""))
    if g.get("shape"):
        print(f"  shape: {g['shape']}" + (f" - frozen {g['meta'].get('frozen')}" if g["meta"].get("frozen") else "") + (f" - count {g['meta'].get('count')}" if "count" in g["meta"] else ""))
    problems, warnings = list(g["problems"]), list(g["warnings"])
    try:
        folio = folio_module(); fields_in = folio.FIELDS_IN
        if list(folio.FIELDS_OUT) != list(FIELD_RULES):
            warnings.append(f"Folio's FIELDS_OUT {folio.FIELDS_OUT} differ from the fields this scorer compares {list(FIELD_RULES)}")
        if sorted(folio.KNOWN_DATA_QUALITY) != sorted(DATA_QUALITY):
            warnings.append(f"folio_v0.KNOWN_DATA_QUALITY {folio.KNOWN_DATA_QUALITY} differs from this scorer's five")
    except Exception as ex:
        problems.append(f"Folio's code could not be imported: {type(ex).__name__}: {ex}"); folio = None
        fields_in = ["ref", "inventory", "title", "author", "date", "domain", "group", "denomination", "technique", "dimensions",
                     "description", "history", "former_owners", "museum_name", "location", "has_image"]
    if g["objects"]:
        short = {"title_display": "ttl", "author_display": "aut", "date_normalised": "dat", "technique": "tec", "dimensions": "dim",
                 "period": "per*", "school": "sch*", "subject": "sub*", "inscription": "ins*", "description": "dsc", "keywords": "kw"}
        print(f"  {len(g['objects'])} records (unique refs) - fields the reference holds per record (y); * = a field Folio is NOT given (FIELDS_IN),"
              f" so its proposal is a real inference; kw = indexing terms")
        print(f"  {'ref':18}{'inventory':14}" + "".join(f"{v:>5}" for v in short.values()) + f"{'given':>7}{'photo':>7}  title")
        counts = {f: 0 for f in FIELD_RULES}
        for o in g["objects"]:
            rec = o["reference"]; marks = []
            for f in FIELD_RULES:
                has = bool(keyword_terms(rec)[0]) if f == "keywords" else not empty(rec.get(FIELD_RULES[f][0]))
                counts[f] += has; marks.append("y" if has else "-")
            n_in = len(notice_of(o["ref"], rec, fields_in)) - 1
            print(f"  {o['ref']:18}{str(o['inventory'] or '')[:13]:14}" + "".join(f"{x:>5}" for x in marks)
                  + f"{n_in:>7}{('yes' if rec.get('has_image') else 'no'):>7}  {as_text(rec.get('title'))[:44]}")
        print("  per field: " + " - ".join(f"{FIELD_RULES[f][0]} {counts[f]}/{len(g['objects'])}" for f in FIELD_RULES))
        extra = sorted({k for o in g["objects"] for k in o["reference"]} - set(fields_in) - {FIELD_RULES[f][0] for f in FIELD_RULES} - set(KEYWORD_TERMS))
        if extra:
            print(f"  other keys in the records (kept, not compared): {', '.join(extra[:24])}" + (" ..." if len(extra) > 24 else ""))
    cur = None
    if a.no_data_quality:
        print("data-quality records: skipped (--no-data-quality)")
    else:
        cur = load_curated(a.curated, list(DATA_QUALITY))
        in_golden = {o["ref"] for o in g["objects"]}
        print(f"data-quality records (date flags, the five known): {cur['path']}" + (f" - {cur['count']} records" if cur["count"] else ""))
        for ref, (expect, why) in DATA_QUALITY.items():
            rec = cur["records"].get(ref)
            where = "in the golden set" if ref in in_golden else ("found" if rec else "NOT FOUND")
            seen = f" - date {as_text(rec.get('date'))!r}, author {as_text(rec.get('author'))[:40]!r}" if rec else ""
            print(f"  {ref:16} {where:17} expects {'a date flag' if expect else 'no date flag'}{seen}")
        warnings += cur["warnings"]
    prices = read_prices(a.cost_doc)
    print(f"prices: {prices['source']} - " + " - ".join(f"{m} ${v['in']} / ${v['out']}" for m, v in prices["models"].items()) + " per 1M tokens in / out")
    for m, v in PRICES.items():
        if prices["models"].get(m) and prices["models"][m] != v:
            warnings.append(f"the cost estimate's {m} price {prices['models'][m]} differs from the built-in {v} - the run uses the document's")
    models = [m.strip() for m in a.models.split(",") if m.strip()]
    for m in models:
        if m not in prices["models"]:
            warnings.append(f"no price for {m} in the cost estimate - its cost will not be computed")
    gw = os.environ.get("APIM_GATEWAY_URL", "").rstrip("/")
    agent = (os.environ.get("FOLIO_AGENT_ID", "") or os.environ.get("FOLIO_AGENT_NAME", "")).strip()
    print(f"route for the run: direct, the deployment named per model ({', '.join(models)}) - " + (f"through the gateway {gw}" if gw else "by identity (az login)")
          + (f" - FOLIO_AGENT_NAME/ID={agent} is set in this window: the run ignores it (the registered agent's model is fixed)" if agent else ""))
    ready = {"agent_framework": _has_module("agent_framework"), "azure.identity": _has_module("azure.identity")}
    if folio is not None:
        import folio_tools
        print(f"Folio: prompt {folio.PROMPT_VERSION} - tools {folio_tools.TOOLS_VERSION} - packages for the live run: "
              + ", ".join(f"{k} {'yes' if v else 'MISSING'}" for k, v in ready.items()))
    if not all(ready.values()):
        warnings.append("the live run needs agent-framework and azure-identity on this machine (the --check and --dry-run do not)")
    n_dq = 0 if a.no_data_quality or cur is None else sum(1 for r in DATA_QUALITY if r in cur["records"] and r not in {o["ref"] for o in g["objects"]})
    if g["objects"]:
        per = len(g["objects"]) + n_dq
        est = {m: cost(8000 * per, 3000 * per, prices["models"].get(m)) for m in models}
        print(f"the run: {per} Folio calls per model; at an assumed 8,000 tokens in / 3,000 out per call: "
              + " - ".join(f"{m} ~${v:.2f}" for m, v in est.items() if v is not None) + " (the run reports the real figures)")
    print(f"the run writes {rel(OUT)}" + (" (one exists - a new run replaces it)" if os.path.exists(OUT) else ""))
    for w in warnings:
        print(f"  note: {w}")
    if problems:
        for p in problems:
            print(f"  PROBLEM: {p}")
        print(f"CHECK FAILED - {len(problems)} problem(s); nothing was called")
        return 1
    print(f"CHECK OK - {len(g['objects'])} golden records" + (f" + {n_dq} data-quality" if n_dq else "") + f"; next: python golden_set_run.py --models {','.join(models)}")
    return 0


# ----------------------------------------------------------------------------- --rescore
def rescore(a) -> int:
    with open(a.rescore, encoding="utf-8-sig") as f:
        run = json.load(f)
    for k in ("plan", "references", "results"):
        if k not in run:
            print(f"{a.rescore}: no '{k}' - not a golden_set_run.py score file"); return 1
    models = run.get("models") or list(run["results"])
    run.update({"mode": "rescore", "mode_of_the_answers": run.get("mode"), "rescored_from": rel(os.path.abspath(a.rescore)), "rescored_by": VERSION,
                "runner_of_the_answers": run.get("runner"), "runner": VERSION})
    run["prices"] = read_prices(a.cost_doc)
    out = a.out or re.sub(r"\.json$", "", a.rescore) + "-rescored.json"
    print(f"rescoring {a.rescore} ({run.get('runner_of_the_answers')}, run {run.get('run_at')}) under {VERSION} - no model call")
    finish(run, models, out)
    return 0


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true", help="read the golden set and say what it holds - no model, no store, no network")
    g.add_argument("--dry-run", action="store_true", help="rehearse the whole run against a stub Folio - no tokens")
    g.add_argument("--rescore", metavar="FILE", help="score a finished run's answers again under this version's rules - no model call")
    ap.add_argument("--models", default=MODELS, help=f"comma-separated deployments (default {MODELS})")
    ap.add_argument("--limit", type=int, default=0, help="only the first N records (a short trial)")
    ap.add_argument("--photographs", action="store_true", help="send each object's photograph (direct route; off by default, as on the live agent route)")
    ap.add_argument("--no-data-quality", action="store_true", help="skip the five known data-quality records (no date-flag check)")
    ap.add_argument("--timeout", type=float, default=180.0, help="seconds per Folio call before it counts as an error (default 180)")
    ap.add_argument("--golden", default=GOLDEN, help=argparse.SUPPRESS)
    ap.add_argument("--curated", default=CURATED, help=argparse.SUPPRESS)
    ap.add_argument("--cost-doc", default=COST_DOC, help=argparse.SUPPRESS)
    ap.add_argument("--out", help="the score file (default eval\\golden_set_score.json; the dry run writes golden_set_score-dry-run.json)")
    a = ap.parse_args(argv)
    if a.check:
        return check(a)
    if a.rescore:
        return rescore(a)
    models = [m.strip() for m in a.models.split(",") if m.strip()]
    if not models or len(set(models)) != len(models):
        print("give one or more different models, e.g. --models gpt-5.4,gpt-5.4-mini"); return 2
    golden = load_golden(a.golden)
    for w in golden["warnings"]:
        print(f"  note: {w}")
    if golden["problems"]:
        for p in golden["problems"]:
            print(f"  PROBLEM: {p}")
        print("nothing run - see python golden_set_run.py --check"); return 1
    folio_mod = folio_module()
    curated = None if a.no_data_quality else load_curated(a.curated, list(DATA_QUALITY))
    for w in (curated or {}).get("warnings", []):
        print(f"  note: {w} - the date flags will not be measured on the missing ones")
    plan = build_plan(golden, curated, folio_mod.FIELDS_IN, not a.no_data_quality, a.limit)
    prices = read_prices(a.cost_doc)
    if a.dry_run:
        folio = StubFolio(models, folio_mod.FIELDS_OUT)
        return run_models(folio, plan, models, golden, curated, a.out or DRY_OUT, "dry-run", prices)
    folio = LiveFolio(photographs=a.photographs, timeout=a.timeout)
    return run_models(folio, plan, models, golden, curated, a.out or OUT, "live", prices)


if __name__ == "__main__":
    sys.exit(main())
