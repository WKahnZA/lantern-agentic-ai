"""Offline checks for F-16 (unit 27, 16 Oct 2026): eval/provenance_set.json and eval/trace_eval.py - the provenance test set and
its scorer, Trace (src/agents/trace_core.py) called as its own tests call it, never changed.
Run: python eval/tests/test_trace_eval.py
No Azure, no network, no store, no settings: sockets are blocked and every attempt is counted (the last lines say how many).
The live path is exercised with a stand-in for the national catalogue; every file it writes is in a temporary folder, removed.
"""
from __future__ import annotations
import socket

ATTEMPTS: list[str] = []


def _blocked(*a, **k):
    ATTEMPTS.append(repr(a[:2])[:80])
    raise OSError("network blocked in test_trace_eval.py")


socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked

import contextlib, copy, io, json, os, re, shutil, sys, tempfile, types   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
for _p in (EVAL, os.path.join(REPO, "data"), os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import trace_eval as te                       # noqa: E402
import trace_core as trace                      # noqa: E402

OK = FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global OK, FAIL
    if cond:
        OK += 1
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f" - {detail}" if detail else ""))


def quiet(fn, *a, **k):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = fn(*a, **k)
    return r, buf.getvalue()


# 1. the set: five chains, from where they say, with what the scorer needs
doc = te.load_set()
chains = doc["chains"]
check("the set holds five chains", len(chains) == 5)
check("one is the contested fixture SYN-0003", chains[0]["kind"] == "fixture" and chains[0]["record"]["ref"] == "SYN-0003")
pub = [c for c in chains if c["kind"] == "public_record"]
check("four are public records with a notice address", len(pub) == 4 and all(te.POP_NOTICE.match(c["source"]["url"]) for c in pub))
check("each public record names its base and the day it was read", all(c["source"].get("base") and c["source"].get("read") for c in pub))
check("every expected owner and date is in the record's own text",
      all(all(te.ms.mentions(te.mi.norm(o), te.mi.norm(" ".join(str(c["record"].get(k) or "") for k in te.OWN_FIELDS))) for o in c["expected"]["owners"])
          and all(str(d) in " ".join(str(c["record"].get(k) or "") for k in te.OWN_FIELDS) for d in c["expected"]["dates"]) for c in chains))
check("the 1933-1945 flag applies to four chains; the fifth is the control",
      [c["expected"]["flag_1933_1945"] for c in chains] == [True, True, True, True, False])
check("the fixture is the museum's own, with its 1938-1946 gap", "1938–1946" in chains[0]["record"]["history"])

# 2. the dry run: a stub Trace proves the scorer (nothing invented, owners and dates found, every flag missed by design)
stub = te.evaluate(doc, "stub")
s = stub["summary"]
check("stub: nothing invented", s["invented"] == 0)
check("stub: every owner found", s["owners"] == "25 of 25", s["owners"])
check("stub: every date found", s["dates"] == "22 of 22", s["dates"])
check("stub: no flag (it has no rules) - 0 of 4 where one applies", s["flagged_where_applies"] == "0 of 4" and s["false_flags"] == "0 of 1")
check("stub: the missed flags are named as a failure mode", any(m["mode"].startswith("1933-1945 not flagged") and m["count"] == 4 for m in stub["failure_modes"]))

# 3. Trace's real rules, the national catalogue answered by a stand-in: the scorer reads what Trace does
off = te.evaluate(doc, "offline")
check("offline: Trace runs on all five", not any(r.get("error") for r in off["rows"]))
check("offline: Trace invents nothing (a never-fail)", off["summary"]["invented"] == 0)
check("offline: every citation resolves to the record's own field", off["summary"]["citations"].split(" of ")[0] == off["summary"]["citations"].split(" of ")[1])
check("offline: each outcome agrees with what Trace raised",
      all((r["flag_outcome"] in ("flagged", "missed")) == r["flag_applies"] and (r["flag_outcome"] in ("flagged", "false_flag")) == r["flagged"] for r in off["rows"]))
check("offline: a flag names its reason", all(r["flag_why"] for r in off["rows"] if r["flagged"]))
check("offline: no national record was matched (the stand-in finds nothing)", all(r["national_match"] is None for r in off["rows"]))

# 4. the invented check
c0 = chains[0]
pay = copy.deepcopy(off["rows"][0]["payload"])
pay["chain"].append({"text": "Collection Durand, Paris, 1939", "years": [1939], "source": {"kind": "museum_record", "ref": "SYN-0003", "field": "history"}})
check("a passage not in its field is invented", len(te.score_chain(c0, pay, {})["invented"]) == 1)
pay = copy.deepcopy(off["rows"][0]["payload"])
pay["chain"][0] = dict(pay["chain"][0], years=[1939])
check("a year not in the cited field is invented", any("years not in" in i["why"] for i in te.score_chain(c0, pay, {})["invented"]))
pay = copy.deepcopy(off["rows"][0]["payload"])
pay["chain"].append({"text": "Galerie Dumont", "years": [], "source": {}})
check("a link without a source is invented", any("without a source" in i["why"] for i in te.score_chain(c0, pay, {})["invented"]))

# 5. citations
check("a museum link to an empty field does not resolve",
      not te.resolves({"source": {"kind": "museum_record", "ref": "SYN-0003", "field": "deposit"}}, c0["record"], False, {})[0])
check("a malformed notice address does not resolve",
      not te.resolves({"source": {"kind": "national_catalogue", "ref": "X", "url": "https://example.org/x"}}, c0["record"], False, {})[0])
check("a notice address resolves without opening it in the dry runs",
      te.resolves({"source": {"kind": "national_catalogue", "ref": "M0277000411", "url": "https://www.pop.culture.gouv.fr/notice/joconde/M0277000411"}}, c0["record"], False, {})[0])
saved = te.http_status
te.http_status = lambda url, timeout=10.0: 404 if url.endswith("BAD") else 200
try:
    cache = {}
    good = te.resolves({"source": {"kind": "national_catalogue", "ref": "A", "url": "https://www.pop.culture.gouv.fr/notice/joconde/A"}}, c0["record"], True, cache)
    bad = te.resolves({"source": {"kind": "national_catalogue", "ref": "BAD", "url": "https://www.pop.culture.gouv.fr/notice/joconde/BAD"}}, c0["record"], True, cache)
    check("--check-links: an address that answers 200 resolves, a 404 does not", good[0] and not bad[0] and "404" in bad[1])
finally:
    te.http_status = saved

# 6. the live path, with a stand-in for trace_sources: a national record is matched, kept, and its links checked verbatim
nat = {"ref": "M0277000411", "title": "La Joconde", "author": "ALEXANDRE Léon", "date": "1871",
       "history": "Copie partielle, commandée par l'Etat, d'après l'original du Louvre (Inv 779)",
       "former_owners": "Fonds National d'Art Contemporain (PFH-388) avec dépôt en 1872 au musée de Vendôme ; Collection X, Paris, 1880",
       "acquisition": "2008", "holder": "Vendôme ; musée de Vendôme"}


class _Src:
    name = "joconde"
    def fetch(self, ref):
        return dict(nat) if ref == nat["ref"] else None
    def cite(self, rec):
        return {"source": "joconde", "ref": rec["ref"], "url": f"https://www.pop.culture.gouv.fr/notice/joconde/{rec['ref']}"}


fake = types.ModuleType("trace_sources")
fake.QUICK_RETRIES_S = ()
fake.consult = lambda q, retries=(), title=None: {"candidates": [{"ref": nat["ref"], "title": "La Joconde", "author": "ALEXANDRE Léon", "source": "joconde"}],
                                                   "consulted": [{"source": "joconde", "status": "ok"}]}
fake.best_match = lambda title, author, cands, record=None: cands[0] if cands and "ALEXANDRE" in str(author) else None
fake.source_for = lambda name: _Src()
real = sys.modules.get("trace_sources")
sys.modules["trace_sources"] = fake
try:
    live = te.evaluate({"chains": [chains[4]], "version": doc["version"]}, "live")
finally:
    if real is not None:
        sys.modules["trace_sources"] = real
    else:
        sys.modules.pop("trace_sources", None)
row = live["rows"][0]
check("live: the matched national record is named", row.get("national_match") == "M0277000411", str(row.get("national_match")))
check("live: its new passage joins the chain as a link from another record", row["links_from_other_records"] >= 1)
check("live: a passage copied from the fetched record is not invented", not row["invented"], json.dumps(row["invented"])[:200])
pay = copy.deepcopy(row["payload"])
for l in pay["chain"]:
    if (l.get("source") or {}).get("kind") == "national_catalogue":
        l["text"] = "Collection Yvain, Lyon, 1912"
rec = {("joconde", "M0277000411"): nat}
check("live: a national link that is not in the fetched record is invented", len(te.score_chain(chains[4], pay, rec)["invented"]) >= 1)

# 7. the §3 rows and the command line
rows = te.md_rows(off["failure_modes"], "offline", "16 Oct")
check("§3 rows have the table's six columns", rows and all(r.count("|") == 7 for r in rows))
check("§3: a clean run says so in one row", te.md_rows([], "live", "16 Oct")[0].count("none — every target met") == 1)
tmp = tempfile.mkdtemp(prefix="trace_eval_test_")
try:
    out = os.path.join(tmp, "te.json")
    sys.argv = ["trace_eval.py", "--stub", "--out", out, "--md"]
    rc, text = quiet(te.main)
    check("--stub writes its file and says DRY RUN", rc == 0 and os.path.exists(out) and "DRY RUN" in text)
    check("--stub prints the §3 rows", "measurement plan §3 rows" in text)
    sys.argv = ["trace_eval.py", "--stub", "--check-links"]
    rc, text = quiet(te.main)
    check("--check-links is refused without --live", rc == 2)
    sys.argv = ["trace_eval.py", "selftest"]
    rc, text = quiet(te.main)
    check("the scorer's own selftest passes", rc == 0 and "0 failed" in text, text[-200:])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"{OK} ok, {FAIL} failed")
print(f"network attempts: {len(ATTEMPTS)}")
sys.exit(1 if FAIL or ATTEMPTS else 0)
