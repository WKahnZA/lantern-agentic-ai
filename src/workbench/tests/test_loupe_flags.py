"""test_loupe_flags.py - unit 26 (E-12, 16 Oct 2026): the critic step with confidence flags. Proves, offline and with the code as written,
that Loupe's flags reach the review screen: the agent host's run_loupe (src/agents/host.py) reads a faulty proposal against its record and
writes ProposalChecked with its flags; the Workbench's read model (main.py fold) files the check under the proposal it answers; the object
page's proposal block (object.html) shows Loupe's verdict and every flag, in French and in English.
Run from the repository root:  python src/workbench/tests/test_loupe_flags.py      (needs jinja2; no Azure package, no network)
"""
import datetime, json, os, re, sys, types
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(WB)); AGENTS = os.path.join(ROOT, "src", "agents")
sys.path.insert(0, WB); sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(ROOT, "data"))

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

# the host as test_host loads it: the machine's settings never reach it, no live client, the store stood in
for k in ("TRACE_ENABLED", "TRACE_SOURCES", "SOURCES_VIA_GATEWAY", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY", "FOLIO_READ_IMAGES",
          "FOLIO_WITHHOLD", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "FOUNDRY_PROJECT_ENDPOINT", "LICENSING_ENABLED", "AUTHORITIES_FILE",
          "SEARCH_RESEARCH_ENDPOINT", "SEARCH_RESEARCH_INDEX", "APPLICATIONINSIGHTS_CONNECTION_STRING",
          "LOUPE_JUDGE"):      # unit 53 (21 Oct 2026): the judge's switch never reaches these checks
    os.environ.pop(k, None)
for m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[m] = None
try:
    import load_events  # noqa: F401
except Exception:
    stub = types.ModuleType("load_events")
    stub.get_container = lambda create=False: (_ for _ in ()).throw(RuntimeError("offline"))
    stub.now_iso = lambda: "2026-10-16T21:00:00+00:00"
    sys.modules["load_events"] = stub
import host

REF = "SYN-0009"
WRITTEN = []
class Store:
    def create_item(self, e): WRITTEN.append(e); return e
events = [
    {"objectId": REF, "seq": 1, "type": "ObjectRegistered", "ts": "2026-10-16T08:00:00+00:00", "actor": "loader", "payload": {"inventory": "MNAR 2026.1.9", "museum": "MNAR"}},
    {"objectId": REF, "seq": 2, "type": "MetadataImported", "ts": "2026-10-16T08:00:01+00:00", "actor": "loader",
     "payload": {"record": {"inventory": "MNAR 2026.1.9", "title": "Le Port de Sète au matin", "author": "ARNAL Lucienne (1889-1954)", "date": "1931", "technique": "huile sur toile"}}},
    {"objectId": REF, "seq": 3, "type": "MetadataProposed", "ts": "2026-10-16T08:01:00+00:00", "actor": {"type": "agent", "id": "folio", "display": "Folio"},
     "payload": {"proposal": {
         "title_display": {"value": "Paysage d'hiver", "confidence": 0.9, "source_fields": ["title"]},             # the source title's words are gone
         "date_normalised": {"value": "1975", "confidence": 0.8, "source_fields": ["date"]},                        # after the author's death (1954)
         "technique_display": {"value": "aquarelle", "confidence": 0.4, "source_fields": []},                       # from nothing, and unsure
         "inventory": {"value": "MNAR 2026.1.9", "confidence": 0.99, "source_fields": ["inventory"]}},             # sound: no flag
      "data_quality_flags": []}},
]
checked = host.run_loupe(Store(), REF, events, events[2])
codes = sorted({f["code"] for f in checked["payload"]["flags"]})
check("Loupe writes ONE ProposalChecked, as an assistant, answering the proposal it read", len(WRITTEN) == 1 and checked["type"] == "ProposalChecked"
      and checked["payload"]["checked_seq"] == 3 and checked["actor"]["id"] == "loupe" and checked.get("agent", {}).get("name") == "Loupe")
check(f"the flags a second pair of eyes would raise: {codes}",
      {"title_changed_words", "date_outside_author_life", "no_source", "low_confidence"} <= set(codes))
check("the sound field (inventory) is not flagged", not any(f["field"] == "inventory" for f in checked["payload"]["flags"]))
check("verdict needs_attention", checked["payload"]["verdict"] == "needs_attention")
check("every flag carries its French and English text", all(f.get("fr") and f.get("en") for f in checked["payload"]["flags"]))
try:
    host.write_agent_event(Store(), REF, list(events), "RecordValidated", {"type": "agent", "id": "loupe"}, {}); refused = False
except PermissionError:
    refused = True
check("an assistant may not validate (the allow-list): the check informs, a person decides", refused)

# the Workbench: the read model and the object page's proposal block, as written
from app import i18n
src = open(os.path.join(WB, "app", "main.py"), encoding="utf-8").read()
part = src[src.index("def fold("):src.index("# ----------------------------------------------------------------------------- pages")]
part += "\n" + src[src.index("def intray_lane("):src.index("def _safe_next(")]
part += "\n" + src[src.index("WORKBENCH_EVENTS = ("):src.index("def csrf_token(")] + "\n" + src[src.index("def merged_record("):src.index("def _proposal(")]
part += "\n" + src[src.index("WATCH_TERMS = ("):src.index("def _thumb(")]
part += "\n" + src[src.index("INFO_CATEGORIES = ("):src.index('@app.get("/information/new"')]
ns = {"__builtins__": __builtins__, "os": os, "time": __import__("time"), "datetime": datetime, "_cache": {}, "_lock": None, "json": json, "Any": object,
      "CACHE_SECONDS": 30, "_events": lambda: [], "i18n": i18n, "re": re, "unicodedata": __import__("unicodedata"), "HTTPException": Exception}
exec(part.replace("def read_model", "def _unused_read_model"), ns)
view = ns["fold"]([dict(e) for e in events])[0]
rec = view[REF]
props = rec.get("proposals") or []
check("the read model files Loupe's check under the proposal it answers (seq 3)", 3 in (rec.get("checks") or {}) and any(int(p.get("seq") or 0) == 3 for p in props))
# the page builds each proposal's block exactly so (object_detail: "check": checks.get(int(p.get("seq") or 0)))
line = src[src.index('"check": checks.get(int(p.get("seq") or 0)),'):][:60]
check("object_detail still hands each proposal its check", line.startswith('"check": checks.get(int(p.get("seq") or 0)),'))
block = re.search(r"(\{% if p\.check %\}.*?\{% endif %\})\s*\n", open(os.path.join(WB, "app", "templates", "object.html"), encoding="utf-8").read(), re.S)
check("the object page has the proposal's check block", bool(block))
if block:
    from jinja2 import Environment
    from markupsafe import escape
    env = Environment(autoescape=True); env.filters["ts"] = lambda v, l=None: str(v)[:16]
    tpl = env.from_string(block.group(1))
    p = {"check": rec["checks"][3]}
    for lang in ("fr", "en"):
        html = tpl.render(p=p, t=lambda k, _l=lang: i18n.t(_l, k), lang=lang)
        check(f"[{lang}] the review screen shows Loupe's check and its verdict", str(escape(i18n.t(lang, "check.title"))) in html and str(escape(i18n.t(lang, "check.needs_attention"))) in html
              and "check-needs_attention" in html)
        missing = [f["code"] for f in checked["payload"]["flags"] if str(escape(f[lang])) not in html]
        check(f"[{lang}] every flag reaches the review screen, in this language (missing: {missing})", not missing)
        check(f"[{lang}] flags of a needs_attention verdict are shown as warnings", html.count('class="tag warn"') == len(checked["payload"]["flags"]))

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
