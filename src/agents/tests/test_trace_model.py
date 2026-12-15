"""Offline checks for Trace v1.0's model step (unit 52, 21 Oct 2026): trace_model.py, trace_v0.research() and the host's switch.
No network, no model: every model answer is recorded (eval/trace_model_recorded.json, or written here), every source is a fake.
Run: python src\\agents\\tests\\test_trace_model.py

  A off = Trace v0.4 exactly: assess gives v0.4's payload, the refactor too B rule 1 in code: a quote must be in its text, the holder
  and the date in the quote; any other value too - every drop counted
  C  names are proposals; D  suggestions come from the fixed list, at most 3 a gap or flag, never links
  E  the provenance set read with the recorded answers: nothing invented, the flags kept, the grade never stronger
  F  leads: 5 names an object at most, 2 rounds, every query logged, a silent source a deferral, another object never read
  G  fallbacks: an error, a refusal, an answer that is not JSON, a time-out - v0.4's result as it is, runtime "rules", the reason
  H  the routes: the gateway, then direct as its fallback (52b: no Foundry agent - Alex, 21 Oct 13:23); runtime says which
     (57: the production design restores the agent route behind TRACE_AGENT_NAME, off in the demo - test_trace_agent.py checks it)
  I  the host v0.8.0: off writes what v0.7.6 wrote; on writes the reading; a lead's silent source schedules the retry
  J  (52b) the origin first: documented under rule 1, or an explicit first gap the rules count like any gap
  K  (52b) the chain in the profession's written form: earliest first, ; or . as the sources allow, dealers in parentheses, notes
  L  (52b) the worker runs in the caller's context: the host's run span is current there (one Trace run, one trace - F-14)
  M  (52b) the switch script: three switches (Cachet's part of 53 dropped)
"""
import copy, hashlib, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS)
sys.path.insert(0, os.path.join(REPO, "data"))
for _k in ("TRACE_MODEL", "TRACE_AGENT_NAME", "TRACE_ENABLED", "TRACE_SOURCES", "TRACE_REASONING_EFFORT", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY",
           "SOURCES_VIA_GATEWAY", "FOLIO_AGENT_NAME", "FOLIO_AGENT_ID", "FOUNDRY_PROJECT_ENDPOINT", "APPLICATIONINSIGHTS_CONNECTION_STRING"):
    os.environ.pop(_k, None)
for _m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[_m] = None          # never a real client, installed or not
import trace_v0 as T                 # noqa: E402
import trace_model as TM             # noqa: E402

ok = fail = 0


def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond)
    print(("ok   " if cond else "FAIL ") + name)


FIX = {"ref": "SYN-0003", "title": "Portrait de femme au châle bleu", "author": "Attribué à VALCOURT Étienne de (fictional painter, 1665–1741)", "date": "vers 1710",
       "history": "Collection Rosenval (fictional), Paris, jusqu'en 1938 ; [aucune trace 1938–1946] ; galerie Dumont (fictional), Paris, 1947 ; achat par l'État, 1952"}
NAT = {"ref": "M9", "holder": "musée X", "citation": {"ref": "M9", "url": "https://www.pop.culture.gouv.fr/notice/joconde/M9", "licence": "Licence Ouverte 2.0"},
       "record": {"title": "Portrait de femme au châle bleu", "author": "VALCOURT Étienne de", "history": "Collection Rosenval, Paris, jusqu'en 1938 ; vente Drouot, 1947"}}


def consult_ok(q, title=None):
    return {"candidates": [{"ref": "M9", "title": "Portrait de femme au châle bleu", "author": "VALCOURT Étienne de", "source": "joconde"}],
            "consulted": [{"source": "joconde", "status": "ok", "at": "t"}]}


def consult_down(q, title=None):
    return {"candidates": [], "consulted": [{"source": "joconde", "status": "unavailable", "at": "t", "error": "HTTP 503"}]}


def consult_none(q, title=None):
    return {"candidates": [], "consulted": [{"source": "joconde", "status": "ok", "at": "t"}]}


def bm(title, author, cands, record=None):
    return next((c for c in cands if c["title"] == title), None)


def fetch_ok(c):
    return NAT


SET = json.load(open(os.path.join(REPO, "eval", "provenance_set.json"), encoding="utf-8"))
REC = json.load(open(os.path.join(REPO, "eval", "trace_model_recorded.json"), encoding="utf-8"))


def fingerprint(p):
    q = dict(p); q.pop("version", None)
    return hashlib.md5(json.dumps(q, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def reader_of(answers, usage=None, route="gateway", runtime="model:gpt-5.4", seen=None):
    """A recorded model: each call returns the next answer (the last one again when they run out)."""
    box = list(answers)

    def reader(msg, tools):
        if seen is not None:
            seen.append({"msg": msg, "tools": sorted(tools)})
        a = box.pop(0) if len(box) > 1 else box[0]
        a = a(msg, tools) if callable(a) else a
        return (a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)), (usage or {"input_tokens": 1200, "output_tokens": 400}), route, runtime
    return reader


EMPTY = {"links": [], "names": [], "suggestions": []}

# ---------------------------------------------------------------- A  off = Trace v0.4 exactly
V04 = {"fixture_ok": "a7058bbeab347055f3e1aa7f3519088c", "fixture_down": "ddcadc2a24dad748286ba1a0331ffd0d", "P1": "44d29916b50c08589c4ecdc087800e3e",
       "P2": "58c98b5ffc5f79c4507f6b6e27cae1ed", "P3": "71bccd4bcc7b581e8fdd56d3cf5402e0", "P4": "9d7b84d746145b7c9778ba63d9ab21fe", "P5": "0cc43a3ed9e361d9e8b079294e909ee8"}
cases = {"fixture_ok": (FIX, consult_ok, "a woman in a blue shawl"), "fixture_down": (FIX, consult_down, None)}
for c in SET["chains"]:
    cases[c["id"]] = (c["record"], consult_none, None)
got = {k: fingerprint(T.assess(dict(n), img, consult=cons, best_match=bm, fetch=fetch_ok)) for k, (n, cons, img) in cases.items()}
check("A1 off: assess() gives Trace v0.4's payload, field for field, on the fixture (found, source down) and the five chains of the provenance set "
      "(fingerprints taken with v0.4's own code on 21 Oct; only the version line differs)", got == V04)
check("A2 the version is Trace v1.1 (trace-v1.1-2026-10-21) [52b: rewritten on purpose - v1.0's line kept] [52c: rewritten on purpose - Trace v1.2 leads, v1.1's line kept] "
      "[52d: rewritten on purpose - Trace v1.2.1 leads, v1.2's line kept] [52e: rewritten on purpose - Trace v1.2.2 leads, v1.2.1's line kept]; "
      "the switch is off by default and read at each run",
      T.VERSION == "trace-v1.2.2-2026-10-22" and '# v1.2.1 line kept: VERSION = "trace-v1.2.1-2026-10-22"' in open(os.path.join(AGENTS, "trace_v0.py"), encoding="utf-8").read() and '# v1.2 line kept: VERSION = "trace-v1.2-2026-10-22"' in open(os.path.join(AGENTS, "trace_v0.py"), encoding="utf-8").read()
      and '# v1.1 line kept: VERSION = "trace-v1.1-2026-10-21"' in open(os.path.join(AGENTS, "trace_v0.py"), encoding="utf-8").read()
      and '# v1.0 line kept: VERSION = "trace-v1.0-2026-10-21"' in open(os.path.join(AGENTS, "trace_v0.py"), encoding="utf-8").read()
      and T.model_on() is False and TM.on() is False)
os.environ["TRACE_MODEL"] = "on"; _on = T.model_on(); os.environ["TRACE_MODEL"] = "0"; _off = T.model_on(); os.environ.pop("TRACE_MODEL")
check("A3 TRACE_MODEL=on turns it on, 0 turns it off - no restart of the module", _on is True and _off is False)
p0 = T.assess(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok)
ch, gp, wt = T.chain_rules(list(p0["chain"]), FIX)
check("A4 chain_rules (the rules moved out of build_chain) gives v0.4's gaps and watch terms on v0.4's own chain", gp == p0["gaps"] and wt == p0["watch"] and ch == p0["chain"])
check("A5 an off payload has none of v1.0's fields (runtime, model_links ...): the Workbench shows it as before",
      not any(k in p0 for k in ("runtime", "model_links", "leads", "suggestions", "name_proposals", "dropped", "model_status")))

# ---------------------------------------------------------------- B  rule 1, in code
texts = {"S1": {"text": "Il figure à la vente Fénéon, Paris, Hôtel Drouot, le 4 décembre 1941 (Me A. Bellier), et est adjugé\n140.000 F à Martin Fabiani (1).",
                "cite": {"kind": "museum_record", "ref": "R", "field": "history"}, "found_in": "record", "lead": None},
         "S2": {"text": "Collection l'État ; dépôt 1952", "cite": {"kind": "museum_record", "ref": "R", "field": "acquisition"}, "found_in": "record", "lead": None}}


def acc0():
    return {"dropped": 0, "dropped_why": {}, "suggestions_dropped": 0}


a = acc0()
good = TM.keep_link({"holder": "Martin Fabiani", "role": "sale", "place": "Paris", "date": "le 4 décembre 1941", "year_from": 1941, "year_to": 1941, "how": "adjugé",
                     "source": "S1", "quote": "Il figure à la vente Fénéon, Paris, Hôtel Drouot, le 4 décembre 1941 (Me A. Bellier), et est adjugé 140.000 F à Martin Fabiani"}, texts, a)
check("B1 a link whose quote is in its text (a line break in the text, a space in the quote: whitespace-normalised), with its holder and date in the quote, is kept with every value "
      "[52c: rewritten on purpose - the role is the quote's (« adjugé … à Martin Fabiani »: buyer), the reader's « sale » kept beside it]",
      good is not None and good["holder"] == "Martin Fabiani" and good["from"] == 1941 and good["place"] == "Paris" and good["how"] == "adjugé" and good["role"] == "buyer"
      and good["role_model"] == "sale" and a["dropped"] == 0)
a = acc0()
nbsp = TM.keep_link({"holder": "Martin\u00a0Fabiani", "date": "le 4\u00a0décembre 1941", "source": "S1", "quote": "le 4\u00a0décembre 1941 (Me A. Bellier), et est adjugé 140.000 F à Martin Fabiani"}, texts, a)
check("B2 no-break spaces count as spaces (the French typography of a quote never drops it)", nbsp is not None and a["dropped"] == 0)
a = acc0()
r = [TM.keep_link({"holder": "Martin Fabiani", "date": "1941", "source": "S1", "quote": "adjugé 140 000 F à Martin Fabiani, 1941"}, texts, a),
     TM.keep_link({"holder": "Paul Rosenberg", "date": "le 4 décembre 1941", "source": "S1", "quote": "Hôtel Drouot, le 4 décembre 1941"}, texts, a),
     TM.keep_link({"holder": "Martin Fabiani", "date": "le 5 décembre 1941", "source": "S1", "quote": "adjugé\n140.000 F à Martin Fabiani"}, texts, a),
     TM.keep_link({"holder": "Martin Fabiani", "source": "S9", "quote": "Martin Fabiani"}, texts, a),
     TM.keep_link("not a link", texts, a)]
check("B3 dropped and counted: a quote not in its text (one character changed), a holder not in the quote, a date not in the quote, a text Trace never gave, a malformed entry",
      r == [None] * 5 and a["dropped"] == 5 and a["dropped_why"] == {"quote not in its source": 1, "holder not in the quote": 1, "date not in the quote": 1,
                                                                       "cites no text Trace gave": 1, "not a link": 1})
a = acc0()
und = TM.keep_link({"holder": "Martin Fabiani", "date": None, "source": "S1", "quote": "adjugé 140.000 F à Martin Fabiani"}, texts, a)
check("B4 a link with no date stays undated - no year, no gap closed (a gap stays a gap)", und is not None and und["years"] == [] and und["from"] is None and a["dropped"] == 0)
a = acc0()
vals = TM.keep_link({"holder": "Martin Fabiani", "role": "witness", "place": "Lyon", "how": "acheté", "date": "le 4 décembre 1941", "year_from": 1940, "year_to": "x",
                     "source": "S1", "quote": "le 4 décembre 1941 (Me A. Bellier), et est adjugé 140.000 F à Martin Fabiani"}, texts, a)
check("B5 a value the quote does not hold is dropped and counted, the link kept: a role off the list, a place, how, a year not in the date, a year that is not one "
      "[52c: rewritten on purpose - « buyer » is on the list now, so the role off it is « witness »; the role shown is then the quote's, buyer]",
      vals is not None and vals["role"] == "buyer" and vals["role_model"] is None and vals["place"] is None and vals["how"] is None and vals["from"] == 1941 and a["dropped"] == 5
      and a["dropped_why"] == {"role not on the list": 1, "place not in the quote": 1, "how not in the quote": 1, "year not in the date": 1, "a year that is not a year": 1})
a = acc0()
case = TM.keep_link({"holder": "l'état", "date": "1952", "source": "S2", "quote": "Collection l'État ; dépôt 1952"}, texts, a)
check("B6 the holder is matched without case (l'état in l'État); the years the rules use are the code's own reading of the date", case is not None and case["from"] == 1952 and a["dropped"] == 0)

# ---------------------------------------------------------------- C  names - D  suggestions
a = acc0()
names = TM.keep_names([{"variants": [{"name": "Félix Fénéon", "source": "S1", "quote": "la vente Fénéon"}, {"name": "Fénéon", "source": "S1", "quote": "la vente Fénéon"}], "why": "x"},
                       {"variants": [{"name": "Fénéon", "source": "S1", "quote": "la vente Fénéon"}, {"name": "F. Fénéon", "source": "S2", "quote": "F. Fénéon"}], "why": "y"},
                       {"variants": [{"name": "Martin Fabiani", "source": "S1", "quote": "Martin Fabiani"}, {"name": "M. Fabiani", "source": "S1", "quote": "Martin Fabiani"}]}], texts, a)
check("C1 a name variant whose quote is not in its text, or whose name is not in its quote, is dropped and counted; a proposal needs two distinct names that pass",
      names == [] and a["dropped"] == 3 and a["dropped_why"] == {"name variant not in its source": 3})
a = acc0()
names = TM.keep_names([{"variants": [{"name": "Fénéon", "source": "S1", "quote": "la vente Fénéon"}, {"name": "Martin Fabiani", "source": "S1", "quote": "à Martin Fabiani"}], "why": "z"}], texts, a)
check("C2 a proposal is shown as one, unconfirmed (never merged): both names as written, each with its quote", len(names) == 1 and names[0]["confirmed"] is False
      and [v["name"] for v in names[0]["variants"]] == ["Fénéon", "Martin Fabiani"])
a = acc0(); sg = {}
tg = TM.targets_for([{"from": 1938, "to": 1946, "touches_1933_1945": True}], ["daté 1941 (1933-1945)"])
TM.keep_suggestions([{"for": "G1", "kind": "auction_catalogue", "search_for": "vente 1941"}, {"for": "G1", "kind": "dealer_archive", "search_for": "Dumont"},
                     {"for": "G1", "kind": "museum_archive", "search_for": "dossier"}, {"for": "G1", "kind": "err_database", "search_for": "Rosenval"},
                     {"for": "G1", "kind": "astrology", "search_for": "x"}, {"for": "G9", "kind": "lost_art", "search_for": "x"},
                     {"for": "W1", "kind": "auction_catalogue", "search_for": "vente 1941"}, {"for": "W1", "kind": "auction_catalogue", "search_for": "Vente 1941"}], tg, sg, a)
check("D1 suggestions: at most 3 a gap or flag (the first ones), a kind from the fixed list, a gap or flag the rules found, no repeat - the rest dropped and counted apart",
      [s["kind"] for s in sg["G1"]] == ["auction_catalogue", "dealer_archive", "museum_archive"] and len(sg["W1"]) == 1 and a["suggestions_dropped"] == 4
      and all(s["suggestion"] is True for s in sg["G1"]) and a["dropped"] == 0)
check("D2 the fixed list of source kinds is in the code and in the instructions the model reads (12 kinds)",
      len(TM.SOURCE_KINDS) == 12 and all(f"- {k}:" in TM.INSTRUCTIONS for k in TM.SOURCE_KINDS))
check("D3 the instructions carry the rules the code enforces (verbatim quotes, holder and date in the quote, a gap stays a gap, no judgement) and the JSON shape",
      all(x in TM.INSTRUCTIONS for x in ("copied exactly, character for character", "The holder and the date must appear in the quote", "A gap stays a gap",
                                         "Do not judge whether a transfer was lawful", '"links": [', '"names": [', '"suggestions": [')))
check("D4 (52b) the instructions ask for the origin when a text states it, with its quote, and never inferred; the JSON shape has it",
      all(x in TM.INSTRUCTIONS for x in ("4. ORIGIN.", "never infer it from the maker's name or the object's date", '"origin": {"kind":'))
      and all(k in TM.INSTRUCTIONS for k in TM.ORIGIN_KINDS) and TM.PROMPT_VERSION == "trace-prompt-v1.2.2-2026-10-22"   # [52c: rewritten on purpose - the prompt v1.2 (the roles) leads] [52d: rewritten on purpose - v1.2.1 (the holder as the quote writes it) leads, v1.2's line kept] [52e: rewritten on purpose - v1.2.2 (which side of a deposit or a restitution) leads, v1.2.1's line kept]
      and '# v1.2 line kept: PROMPT_VERSION = "trace-prompt-v1.2-2026-10-22"' in open(os.path.join(AGENTS, "trace_model.py"), encoding="utf-8").read()
      and '# v1.1 line kept: PROMPT_VERSION = "trace-prompt-v1.1-2026-10-21"' in open(os.path.join(AGENTS, "trace_model.py"), encoding="utf-8").read())

# ---------------------------------------------------------------- E  the provenance set with the recorded answers
results = {}
for c in SET["chains"]:
    rec = dict(c["record"])
    p = T.research(rec, consult=consult_none, best_match=lambda *a, **k: None, fetch=lambda cand: None,
                   reader=reader_of(REC["answers"][rec["ref"]] + [EMPTY]), budget_s=90)
    results[c["id"]] = (c, p)


def invented(c, p):
    out = []
    own = {f: str(c["record"].get(f) or "") for f in TM.OWN_FIELDS}
    for m in p.get("model_links") or []:
        body = own.get(m["source"].get("field"), "")
        if TM.ws(m["quote"]) not in TM.ws(body) or TM.fold(m["holder"]) not in TM.fold(m["quote"]) or (m["date"] and TM.fold(m["date"]) not in TM.fold(m["quote"])):
            out.append(m["quote"][:60])
    return out


check("E1 the five chains read: runtime model:gpt-5.4, status read, the prompt's version recorded", all(p["runtime"] == "model:gpt-5.4" and p["model_status"] == "read"
      and p["model_version"] == f"{TM.DEPLOYMENT} · {TM.PROMPT_VERSION}" for _, p in results.values()))
check("E2 invented 0: every kept link's quote is in the field it cites, its holder and its date in the quote (re-checked here, apart from the code that kept it)",
      all(invented(c, p) == [] for c, p in results.values()) and sum(len(p["model_links"]) for _, p in results.values()) == 28)
flag = {k: bool(p["watch"]) or any(g.get("touches_1933_1945") for g in p["gaps"]) for k, (c, p) in results.items()}
check("E3 the rules still flag 4 of 4 where 1933-1945 applies and raise no false flag on the control (P5)", flag == {"P1": True, "P2": True, "P3": True, "P4": True, "P5": False})
_plain = lambda gs: [{k: v for k, v in g.items() if k != "origin"} for g in gs]   # 52b: v0.4's gap between the making and the first owner may be marked as the origin's
check("E4 the grade is never stronger than the rules' alone (rules_only), and v0.4's gaps all stay [52b: rewritten on purpose - a gap may carry the origin's mark]",
      all(TM.GRADE_RANK[p["grade"]] >= TM.GRADE_RANK[p["rules_only"]["grade"]] and all(g in _plain(p["gaps"]) for g in T.assess(dict(c["record"]), consult=consult_none,
          best_match=lambda *a, **k: None, fetch=lambda cand: None)["gaps"]) for c, p in results.values()))
p4 = results["P4"][1]
check("E5 a reading of a text v0.4 read is shown against the link it clarifies (P4: one passage, eight readings of it) and does not move the rules",
      all(m["found_in"] == "record" and m["reads"] == 0 for m in p4["model_links"]) and p4["grade"] == p4["rules_only"]["grade"] and p4["watch"] == T.assess(dict(results["P4"][0]["record"]),
          consult=consult_none, best_match=lambda *a, **k: None, fetch=lambda cand: None)["watch"])
check("E6 P4: Martin Fabiani (a sale in 1941, in the window) is the first lead; an undated link stays undated (Albert Charpentier, no year)",
      p4["leads"][0]["name"] == "Martin Fabiani" and next(m for m in p4["model_links"] if m["holder"] == "Albert Charpentier")["from"] is None)
check("E7 a name proposal from the recorded answer (Félix Fénéon / Fénéon) is shown for a person to confirm", [v["name"] for v in p4["name_proposals"][0]["variants"]] == ["Félix Fénéon", "Fénéon"])
_v04 = {k: T.assess(dict(c["record"]), consult=consult_none, best_match=lambda *a, **k: None, fetch=lambda cand: None) for k, (c, _) in results.items()}
check("E8 the suggestions are listed apart from the chain and from the model's links, each for a gap or flag the rules found",
      sum(len(p["suggestions"]) for _, p in results.values()) == 10
      and all(s["for"] in TM.targets_for(_v04[k]["gaps"], _v04[k]["watch"]) for k, (_, p) in results.items() for s in p["suggestions"])
      and not any("suggestion" in m for _, p in results.values() for m in p["model_links"]))
check("E9 the payload carries what the Workbench shows: model links (with quotes), names, leads, suggestions, the dropped count and its reasons, tokens, seconds",
      all(all(k in p for k in ("model_links", "name_proposals", "leads", "suggestions", "dropped", "dropped_why", "model_usage", "model_seconds", "rules_only", "model_route"))
          for _, p in results.values()) and results["P2"][1]["model_usage"] == {"calls": 1, "input_tokens": 1200, "output_tokens": 400})
check("E10 the event's note says what the model did, in both languages, and that the rules decide [52b: and the origin]",
      "Read with the model (model:gpt-5.4): 8 link(s) kept" in p4["note"]["en"] and "Lu avec le modèle (model:gpt-5.4) : 8 maillon(s) gardé(s)" in p4["note"]["fr"]
      and "The rules decide the grade." in p4["note"]["en"] and "Origin: documented (its maker: Seurat)." in p4["note"]["en"]
      and "Origine : documentée (son auteur : Seurat)." in p4["note"]["fr"])

planted = json.loads(REC["answers"]["PROV-TEST-P3"][0])
planted["links"].append({"holder": "Paul Rosenberg", "role": "owner", "date": "1938", "source": "S1", "quote": "Le tableau appartient à Paul Rosenberg en 1938"})
planted["links"].append({"holder": "Friedrich Welz", "role": "dealer", "date": "1942", "source": "S1", "quote": "par Friedrich Welz (numéro 406)"})
p3x = T.research(dict(results["P3"][0]["record"]), consult=consult_none, best_match=lambda *a, **k: None, fetch=lambda cand: None,
                 reader=reader_of([planted, EMPTY]), budget_s=90)
check("E11 two planted inventions (an owner the text never names; a date the quote does not hold) are dropped and counted; nothing else changes",
      len(p3x["model_links"]) == 7 and p3x["dropped"] == 2 and p3x["dropped_why"] == {"quote not in its source": 1, "date not in the quote": 1}
      and not any(m["holder"] == "Paul Rosenberg" for m in p3x["model_links"]) and p3x["grade"] == results["P3"][1]["grade"])

# ---------------------------------------------------------------- F  leads
LEAD_NOTICE = {"ref": "L-1", "title": "Nature morte aux pêches", "author": "CHARDIN Jean Siméon", "date": "1760",
               "history": "Collection Durand, Paris, 1900 ; vente Drouot, Paris, 1950"}
LEAD_ANSWER = {"links": [{"holder": "Collection Durand", "role": "owner", "place": "Paris", "date": "1900", "source": "S1", "quote": "Collection Durand, Paris, 1900"},
                         {"holder": "vente Drouot", "role": "sale", "place": "Paris", "date": "1950", "source": "S1", "quote": "vente Drouot, Paris, 1950"}],
               "names": [], "suggestions": []}
LEAD_REC = {"ref": "L77", "title": "Nature morte aux pêches", "author": "CHARDIN", "holder": "Registre", "history": "acquis par Georges Petit en 1938 ; Galerie Charpentier, 1941",
            "former_owners": "", "acquisition": ""}
calls = []


def consult_lead(q, title=None):
    calls.append((q, title))
    cands = [{"ref": "L77", "title": "Nature morte aux pêches", "author": "CHARDIN", "date": "1760", "source": "SRC-reg", "holder": "Registre"},
             {"ref": "X1", "title": "Portrait d'homme", "author": "CHARDIN", "source": "SRC-reg"}] if "Durand" in q else []
    return {"candidates": cands, "consulted": [{"source": "joconde", "status": "ok", "n": 0}, {"source": "SRC-reg", "status": "ok", "n": len(cands), "stored": True, "label": "Registre des ventes", "trial": True}]}


def fetch_lead(cand):
    return {"ref": cand["ref"], "record": LEAD_REC, "citation": {"source": "SRC-reg", "ref": cand["ref"], "url": "https://registre.example/L77", "label": "Registre des ventes", "trial": True},
            "holder": "Registre"} if cand["ref"] == "L77" else None


ROUND1 = {"links": [{"holder": "Georges Petit", "role": "dealer", "date": "en 1938", "source": "S2", "quote": "acquis par Georges Petit en 1938"},
                    {"holder": "Galerie Charpentier", "role": "dealer", "date": "1941", "source": "S2", "quote": "Galerie Charpentier, 1941"}], "names": [], "suggestions": []}
seen_msgs = []
pl = T.research(dict(LEAD_NOTICE), consult=consult_lead, best_match=bm, fetch=fetch_lead, reader=reader_of([LEAD_ANSWER, ROUND1, EMPTY], seen=seen_msgs), budget_s=90)
lead_names = [e["name"] for e in pl["leads"]]
check("F1 each named owner, dealer or sale is searched with the object's title, every query logged (name, query, round, by the code)",
      lead_names[:2] == ["Collection Durand", "vente Drouot"] and pl["leads"][0]["query"] == "Collection Durand Nature morte aux pêches"
      and pl["leads"][0]["by"] == "code" and pl["leads"][0]["round"] == 1 and ("Collection Durand Nature morte aux pêches", None) in calls)
check("F2 a record that is this object (same title and maker, in an added source) is fetched and read in the next round; another object's record is never read",
      pl["leads"][0]["status"] == "found" and [f["ref"] for f in pl["leads"][0]["found"]] == ["L77"] and "X1" not in json.dumps(pl["leads"])
      and len(seen_msgs) == 2 and "acquis par Georges Petit en 1938" in seen_msgs[1]["msg"] and "Collection Durand, Paris, 1900" not in seen_msgs[1]["msg"])
lead_links = [m for m in pl["model_links"] if m["found_in"] == "lead"]
check("F3 links read in a lead's record are kept under rule 1, cite that record (a source on trial) and name the lead",
      [m["holder"] for m in lead_links] == ["Georges Petit", "Galerie Charpentier"] and all(m["source"]["kind"] == "external_source" and m["source"]["trial"] is True
                                                                                       and m["lead"] == "Collection Durand" and m["grade"] == "probable" for m in lead_links))
check("F4 the rules run on the merged chain: a lead's link dated 1938 and 1941 brings the 1933-1945 watch; v0.4's gap 1900-1950 stays a gap; the grade only weakens",
      "daté 1938 (1933-1945)" in pl["watch"] and "daté 1941 (1933-1945)" in pl["watch"] and any(g["from"] == 1900 and g["to"] == 1950 for g in pl["gaps"])
      and pl["rules_only"]["grade"] == "incomplet" and pl["grade"] == "incomplet" and "must read this chain" in pl["note"]["en"])
check("F5 round 2 searches the names round 1 found (Georges Petit, Galerie Charpentier); at most 5 names, at most 2 rounds",
      [e["round"] for e in pl["leads"]] == [1, 1, 2, 2] and len(pl["leads"]) <= TM.LEADS_MAX and max(e["round"] for e in pl["leads"]) <= TM.ROUNDS_MAX)
many = {"links": [{"holder": f"Owner {i}", "role": "owner", "date": str(1900 + i), "source": "S1", "quote": f"Owner {i}, {1900 + i}"} for i in range(8)], "names": [], "suggestions": []}
mnot = {"ref": "M-8", "title": "Vase", "author": "X", "history": " ; ".join(f"Owner {i}, {1900 + i}" for i in range(8))}
calls.clear()
pm = T.research(dict(mnot), consult=consult_lead, best_match=bm, fetch=fetch_lead, reader=reader_of([many, EMPTY]), budget_s=90)
check("F6 eight owners named: five searched, never more (the cap holds for the code and the model together)", len(pm["leads"]) == 5
      and len([q for q, _ in calls if q.startswith("Owner")]) == 5)


def consult_flaky(q, title=None):
    return {"candidates": [], "consulted": [{"source": "joconde", "status": "unavailable", "error": "HTTP 503", "n": 0},
                                            {"source": "SRC-reg", "status": "unavailable", "stored": True, "n": 0}]}


pd = T.research(dict(LEAD_NOTICE), consult=lambda q, title=None: (consult_none(q) if q.startswith("Nature") else consult_flaky(q)), best_match=bm, fetch=fetch_lead,
                reader=reader_of([LEAD_ANSWER, EMPTY]), budget_s=90)
check("F7 a source that does not answer during a lead is a deferral, never 'not found': the lead says so, the event is marked unverified and names the source, so the host retries",
      pd["leads"][0]["status"] == "deferred" and pd["external_status"] == "unavailable" and pd["unverified_externally"] is True
      and any(c.get("lead") == "Collection Durand" and c["status"] == "unavailable" for c in pd["sources_consulted"]) and "is retried" in pd["note"]["en"])
pq = T.research(dict(LEAD_NOTICE), consult=lambda q, title=None: (consult_none(q) if q.startswith("Nature") else
                {"candidates": [], "consulted": [{"source": "joconde", "status": "ok", "n": 0}, {"source": "SRC-reg", "status": "unavailable", "stored": True, "n": 0}]}),
                best_match=bm, fetch=fetch_lead, reader=reader_of([LEAD_ANSWER, EMPTY]), budget_s=90)
check("F8 an added source's silence is noted, never a deferral (v0.3's rule): status partial, the research is not held up", pq["leads"][0]["status"] == "partial"
      and pq["external_status"] == "ok")
TM_clock = {"now": 0.0}
pt = TM.add_reading(dict(LEAD_NOTICE), T.assess(dict(LEAD_NOTICE), consult=consult_none, best_match=bm, fetch=fetch_lead), [], consult=consult_lead, best_match=bm,
                    fetch=fetch_lead, reader=reader_of([lambda m, t: (TM_clock.update(now=75.0), LEAD_ANSWER)[1], EMPTY]), budget_s=90, clock=lambda: TM_clock["now"])
check("F9 a lead is not searched when the time left is short (a first reading that took 75 s of the 90): logged 'time', never 'not found', no source asked",
      [e["status"] for e in pt["leads"]] == ["time", "time"] and all(e["consulted"] == [] for e in pt["leads"]) and pt["model_status"] == "read")
seen_tools = []


def model_tools_answer(msg, tools):
    seen_tools.append(tools["search_sources"]("Collection Durand"))
    seen_tools.append(tools["read_record"]("SRC-reg", "L77"))
    sid = seen_tools[-1]["texts"][0]["id"]
    return {"links": [{"holder": "Georges Petit", "role": "dealer", "date": "en 1938", "source": sid, "quote": "acquis par Georges Petit en 1938"}], "names": [], "suggestions": []}


calls.clear()
pmt = T.research(dict(LEAD_NOTICE), consult=consult_lead, best_match=bm, fetch=fetch_lead, reader=reader_of([model_tools_answer, EMPTY]), budget_s=90)
check("F10 the model's own tools: search_sources and read_record run here, under the same log and cap ('asked by the model'); a record read by the model is quoted and checked like any other",
      pmt["leads"][0]["by"] == "model" and pmt["leads"][0]["name"] == "Collection Durand" and seen_tools[0]["records_of_this_object"][0]["ref"] == "L77"
      and any(m["holder"] == "Georges Petit" and m["found_in"] == "lead" for m in pmt["model_links"]) and sum(1 for q, _ in calls if q.startswith("Collection Durand")) == 1)
bad_read = TM.Research(LEAD_NOTICE, {}, set(), consult_lead, bm, fetch_lead, 1e9, time.monotonic, {"on": False})
check("F11 read_record refuses a record no search marked as this object (the model cannot read another object's history)",
      "error" in bad_read.tools()["read_record"]("SRC-reg", "X1"))

# ---------------------------------------------------------------- G  fallbacks: v0.4's result as it is, with the reason
base = T.assess(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok)


def boom(msg, tools):
    raise ConnectionError("the gateway answered 503")


def strip_model(p):
    q = {k: v for k, v in p.items() if k not in ("runtime", "model_status", "model_reason", "model_error", "model_tried", "model_version", "model_seconds", "model_note", "note")}
    return q


pe = T.research(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok, reader=boom, budget_s=90)
check("G1 a model error: v0.4's assessment as it is (chain, gaps, grade, watch, sources), runtime 'rules', status fallback, the reason and the error recorded",
      strip_model(pe) == {k: v for k, v in base.items() if k != "note"} and pe["runtime"] == "rules" and pe["model_status"] == "fallback" and pe["model_reason"] == "error"
      and "ConnectionError" in pe["model_error"] and pe["note"]["en"].startswith(base["note"]["en"]) and "The model did not answer" in pe["note"]["en"])
pj = T.research(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok, reader=reader_of(["I cannot help with that.", "Still no JSON."]), budget_s=90)
check("G2 an answer that is not the JSON asked for (once, then again after one retry): the rules' result, reason not_json", pj["model_reason"] == "not_json" and pj["runtime"] == "rules")
pj2 = T.research(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok, reader=reader_of(["not json", {"links": [], "names": [], "suggestions": []}]), budget_s=90)
check("G3 one retry when the answer is not JSON: the second answer counts", pj2["model_status"] == "read" and pj2["model_usage"]["calls"] == 2)


def refused(msg, tools):
    raise RuntimeError("Error code: 400 - {'error': {'code': 'content_filter', 'message': 'The response was filtered'}}")


pr = T.research(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok, reader=refused, budget_s=90)
check("G4 a refusal (the content filter): the rules' result, reason refused, said in both languages", pr["model_reason"] == "refused" and "declined" in pr["model_note"]["en"]
      and "refusé" in pr["model_note"]["fr"])


def slow(msg, tools):
    time.sleep(1.5)
    return json.dumps(EMPTY), {}, "gateway", "model:gpt-5.4"


t0 = time.monotonic()
ps = T.research(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok, reader=slow, budget_s=0.3)
waited = time.monotonic() - t0
check("G5 a time-out: the rules' result is written at the end of the budget (the model is not waited for), marked 'the model's reading did not finish'",
      ps["model_reason"] == "timeout" and ps["runtime"] == "rules" and "did not finish within 0.3 s" in ps["model_note"]["en"] and waited < 1.2
      and strip_model(ps) == {k: v for k, v in base.items() if k != "note"})
check("G6 the production budget is 90 s an object; the French note says it too", TM.BUDGET_S == 90.0
      and "ne s'est pas terminée en 90 s" in TM.fallback(base, "timeout", None, 90.0, 90.0, [])["model_note"]["fr"])
check("G7 a host without the model's packages: reason unavailable, never a crash", TM.classify(ImportError("No module named 'agent_framework'")) == "unavailable"
      and TM.classify(ConnectionRefusedError("connection refused")) == "error")

# ---------------------------------------------------------------- H  the routes
orig_call = TM.call_route
log = []


def fake_call(route, msg, tools):
    log.append(route)
    if route in fail_routes:
        raise RuntimeError(f"{route} down")
    return json.dumps(EMPTY), {"input_tokens": 10, "output_tokens": 5}


TM.call_route = fake_call
try:
    os.environ["APIM_GATEWAY_URL"] = "https://apim.example"   # 57: TRACE_AGENT_NAME unset, as in the demo (set, it adds the agent route first: test_trace_agent)
    fail_routes = set()
    r1 = TM.ModelReader()
    a1 = r1("m", {})
    fail_routes = {"gateway"}; log.clear()
    r2 = TM.ModelReader()
    a2 = r2("m", {}); a2b = r2("m", {}); log2 = list(log)
    os.environ.pop("APIM_GATEWAY_URL"); fail_routes = set(); log.clear()
    r3 = TM.ModelReader(); a3 = r3("m", {})
finally:
    TM.call_route = orig_call
    os.environ.pop("TRACE_AGENT_NAME", None); os.environ.pop("APIM_GATEWAY_URL", None)
check("H1 (52b, rewritten on purpose) through the gateway, then direct; with TRACE_AGENT_NAME unset (the demo) no Foundry agent route, and trace_agent is not even loaded; runtime model:<deployment> [57: rewritten on purpose - the production design restores the agent route behind TRACE_AGENT_NAME, off in the demo]",
      [r for r, _ in r1.routes] == ["gateway", "direct"] and a1[2:] == ("gateway", f"model:{TM.DEPLOYMENT}")
      and "trace_agent" not in sys.modules and os.path.exists(os.path.join(AGENTS, "trace_agent.py")))
check("H2 (52b, rewritten on purpose) the gateway fails: direct answers; the failed route is not tried again for the same object",
      a2[2:] == ("direct", f"model:{TM.DEPLOYMENT}") and log2 == ["gateway", "direct", "direct"] and r2.failed[0][0] == "gateway")
check("H3 no gateway set (the dev box): direct by identity, the only route", [r for r, _ in r3.routes] == ["direct"] and a3[2] == "direct")
check("H4 the gateway route uses the staff key on the gateway's /models (as Folio's client); no identity token on that hop",
      'kwargs["api_key"] = key' in open(os.path.join(AGENTS, "trace_model.py"), encoding="utf-8").read() and 'endpoint = f"{gateway}/models" if gateway else AOAI_ENDPOINT'
      in open(os.path.join(AGENTS, "trace_model.py"), encoding="utf-8").read())
check("H5 the tokens a framework run reports are read (usage_details), never guessed",
      TM.usage_of(type("R", (), {"usage_details": {"input_token_count": 900, "output_token_count": 120}})()) == {"input_tokens": 900, "output_tokens": 120}
      and TM.usage_of(object()) == {"input_tokens": None, "output_tokens": None})

# ---------------------------------------------------------------- I  the host v0.8.0
try:
    import load_events  # noqa: F401
except Exception:
    import types
    stub = types.ModuleType("load_events")
    stub.get_container = lambda create=False: (_ for _ in ()).throw(RuntimeError("offline"))
    stub.now_iso = lambda: "2026-10-21T00:00:00+00:00"
    sys.modules["load_events"] = stub
import host  # noqa: E402
import folio_v0  # noqa: E402


class FakeContainer:
    def __init__(self):
        self.items = []

    def create_item(self, ev):
        self.items.append(ev)

    def query_items(self, *a, **k):
        return []


host.TRACE_ENABLED = True
_orig = (folio_v0.notice_for, T.default_hooks, TM.call_route)
folio_v0.notice_for = lambda c, ref: (dict(FIX), [])
T.default_hooks = lambda consult=None, best_match=None, fetch=None: (consult or consult_ok, best_match or bm, fetch or fetch_ok)   # the host passes none; research() passes its own
try:
    fc = FakeContainer()
    ev_off = host.run_trace(fc, "SYN-0003", [], None)
    os.environ["TRACE_MODEL"] = "1"
    rec_answer = {"links": [{"holder": "galerie Dumont (fictional)", "role": "dealer", "date": "1947", "source": "S1", "quote": "galerie Dumont (fictional), Paris, 1947"}],
                  "names": [], "suggestions": []}
    TM.call_route = lambda route, msg, tools: (json.dumps(rec_answer), {"input_tokens": 50, "output_tokens": 20})
    fc2 = FakeContainer()
    import contextlib as _ctx, io as _io                                    # 52c: the host's printed lines, read back for I3b
    _on_buf = _io.StringIO()
    with _ctx.redirect_stdout(_on_buf):
        ev_on = host.run_trace(fc2, "SYN-0003", [], None)
    _on_out = _on_buf.getvalue()
    print(_on_out, end="")
    TM.call_route = (lambda route, msg, tools: (_ for _ in ()).throw(TimeoutError("read timed out")))
    fc3 = FakeContainer()
    ev_fb = host.run_trace(fc3, "SYN-0003", [], None)
    T.default_hooks = lambda consult=None, best_match=None, fetch=None: (consult or (lambda q, title=None: consult_ok(q) if q.startswith("Portrait") else consult_flaky(q)),
                                                                         best_match or bm, fetch or fetch_ok)
    TM.call_route = lambda route, msg, tools: (json.dumps(rec_answer), {"input_tokens": 50, "output_tokens": 20})
    fc4 = FakeContainer()
    host.run_trace(fc4, "SYN-0003", [], None)
    os.environ["APIM_GATEWAY_URL"] = "https://apim.example"; line_gw = host.provenance_reading()
    os.environ["TRACE_AGENT_NAME"] = "Trace"; line_ag = host.provenance_reading()        # 57: the agent route's line (52b: a leftover name changed nothing)
finally:
    folio_v0.notice_for, T.default_hooks, TM.call_route = _orig
    for k in ("TRACE_MODEL", "APIM_GATEWAY_URL", "TRACE_AGENT_NAME"):
        os.environ.pop(k, None)
line_off = host.provenance_reading()
host.TRACE_ENABLED = False
line_trace_off = host.provenance_reading()
check("I1 host v0.8.0 (unit 52), first or kept under a later host; its v0.7.6 line kept [52 and 53 merged, 21 Oct: rewritten on purpose - v0.8.1 leads]", (host.HOST_VERSION.startswith("host-v0.8.0-") or "# v0.8.0 line kept: HOST_VERSION = \"host-v0.8.0-2026-10-21\"" in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()) and "# v0.7.6 line kept: HOST_VERSION = \"host-v0.7.6-2026-10-16\""
      in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read())
check("I1b 52b: the agent host v0.8.2 leads (its image carries Trace v1.1); the v0.8.1 (unit 53) and v0.8.0 (unit 52) lines kept [57: rewritten on purpose - v0.8.3 leads, its v0.8.2 line kept] "
      "[52c: rewritten on purpose - v0.8.4 leads (Trace v1.2), its v0.8.3 line kept] [46b: rewritten on purpose - v0.8.4, or a later host that keeps its v0.8.4 line]",
      (host.HOST_VERSION.startswith("host-v0.8.4-2026-10-22") or (host.HOST_VERSION.startswith("host-v0.") and '# v0.8.4 line kept: HOST_VERSION = "host-v0.8.4-2026-10-22"' in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()))
      and '# v0.8.3 line kept: HOST_VERSION = "host-v0.8.3-2026-10-21"' in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()
      and '# v0.8.2 line kept: HOST_VERSION = "host-v0.8.2-2026-10-21"' in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read() and '# v0.8.1 line kept: HOST_VERSION = "host-v0.8.1-2026-10-21"' in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()
      and '# v0.8.0 line kept: HOST_VERSION = "host-v0.8.0-2026-10-21"' in open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read())
check("I2 TRACE_MODEL off: the host writes what v0.7.6 wrote - Trace by the rules, no v1.0 field",
      ev_off["agent"] == {"name": "Trace", "model": "rules"} and "runtime" not in ev_off["payload"] and fingerprint({k: v for k, v in ev_off["payload"].items() if k != "via"})
      == fingerprint(T.assess(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok)))
check("I3 TRACE_MODEL on: the event carries the reading (runtime model:gpt-5.4, the kept link with its quote) and the agent names the rules and the model",
      ev_on["payload"]["runtime"] == f"model:{TM.DEPLOYMENT}" and ev_on["payload"]["model_links"][0]["quote"] == "galerie Dumont (fictional), Paris, 1947"
      and ev_on["agent"]["runtime"] == f"model:{TM.DEPLOYMENT}" and ev_on["agent"]["model"].startswith("rules + ") and ev_on["type"] == "ProvenanceAssessed")
_on_lines = _on_out.splitlines()
_i_read = next((i for i, l in enumerate(_on_lines) if l.startswith("  Trace   reading SYN-0003  runtime model:")), -1)
check("I3b (52c) the host prints a ROLES line right after Trace's reading line: links checked, roles corrected, roles not stated (galerie Dumont: a « galerie » is a dealer, as the model said)",
      _i_read >= 0 and _i_read + 1 < len(_on_lines)
      and _on_lines[_i_read + 1] == "  Trace   ROLES   SYN-0003  links checked 1 · roles corrected 0 · roles not stated 0"
      and ev_on["payload"]["roles"] == {"checked": 1, "corrected": 0, "not_stated": 0, "kept": 1})
check("I4 the model fails on the host: v0.4's result is written, runtime rules, the reason in the event; no deferral is invented",
      ev_fb["payload"]["runtime"] == "rules" and ev_fb["payload"]["model_status"] == "fallback" and ev_fb["agent"] == {"name": "Trace", "model": "rules", "runtime": "rules"}
      and [e["type"] for e in fc3.items] == ["ProvenanceAssessed"])
check("I5 a lead's silent national catalogue on the host: ProvenanceAssessed, then ProvenanceDeferred naming the source - the retry schedule, never 'not found'",
      [e["type"] for e in fc4.items] == ["ProvenanceAssessed", "ProvenanceDeferred"] and "joconde" in fc4.items[1]["payload"]["source"])
check("I6 the start-up line says how Trace reads: ' (rules)' while the switch is off; by the model via the gateway; nothing while Trace is off [52b: rewritten on purpose - no agent line] [57: rewritten on purpose - the production design restores the agent route behind TRACE_AGENT_NAME, off in the demo]: with TRACE_AGENT_NAME, the agent then the model",
      line_off == " (rules)" and line_gw == " (read by the model via the gateway)" and line_ag == " (read by foundry-agent:Trace, then the model)" and line_trace_off == "")
_hsrc = open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()
check("I7 the start-up line keeps what register-agents.ps1 and test_host read ('cataloguing agent ... · telemetry ...')",
      'cataloguing agent {cataloguing_route()} · telemetry {traces}"' in _hsrc and "{provenance_reading()}" in _hsrc)
_df = open(os.path.join(AGENTS, "Dockerfile"), encoding="utf-8").read()
check("I8 the host image carries trace_model.py (the 6 Oct lesson: a module left out crashed the host) [52b: rewritten on purpose - no agent module] [57: rewritten on purpose - the production design restores the agent route behind TRACE_AGENT_NAME, off in the demo]: and trace_agent.py",
      "COPY src/agents/trace_model.py src/agents/trace_agent.py /app/src/agents/" in _df)
check("I9 nothing a visitor touches is changed: the guide and the visitor page do not import Trace's model step",
      "trace_model" not in open(os.path.join(AGENTS, "echo_v0.py"), encoding="utf-8").read()
      and not any("trace_model" in open(os.path.join(dp, f), encoding="utf-8").read() for dp, _, fs in os.walk(os.path.join(REPO, "src", "visitor")) for f in fs if f.endswith(".py")))

# ---------------------------------------------------------------- J  (52b) the origin first
res_j = {k: p for k, (c, p) in results.items()}
check("J1 a stated origin is kept under rule 1, with its kind, holder, date and how as written (P4: the maker, Seurat, en 1891; P5: a commission by l'Etat)",
      res_j["P4"]["origin"]["documented"] is True and res_j["P4"]["origin"]["kind"] == "maker" and res_j["P4"]["origin"]["holder"] == "Seurat"
      and res_j["P4"]["origin"]["date"] == "en 1891" and res_j["P4"]["origin"]["from"] == 1891 and res_j["P4"]["origin"]["how"] == "figure dans l'atelier"
      and res_j["P5"]["origin"]["kind"] == "commission" and res_j["P5"]["origin"]["holder"] == "l'Etat" and res_j["P5"]["origin"]["date"] is None)
og = lambda p: [g for g in p["gaps"] if g.get("origin")]
check("J2 no stated origin: an explicit first gap 'origin not documented' (P2 and P3: from the unknown making to the first known date)",
      res_j["P2"]["origin"] == {"documented": False} and res_j["P2"]["gaps"][0] == {"from": None, "to": 1944, "years": None, "touches_1933_1945": True,
      "note": "origin not documented", "origin": "not documented"} and og(res_j["P3"])[0]["to"] == 1941 and res_j["P3"]["gaps"][0]["origin"] == "not documented")
check("J3 when v0.4 already has its gap between the making and the first owner, that gap is marked as the origin's - not doubled (P1: 1710 -> 1938)",
      len(og(res_j["P1"])) == 1 and og(res_j["P1"])[0]["from"] == 1710 and og(res_j["P1"])[0]["note"] == "between the making and the first known owner"
      and len(res_j["P1"]["gaps"]) == len(T.assess(dict(results["P1"][0]["record"]), consult=consult_none, best_match=lambda *a, **k: None, fetch=lambda c: None)["gaps"]))
check("J4 the origin gap can weaken the grade, never strengthen it: P3 assuré by the rules -> incomplet; P4 and P5 (documented) keep the rules' grade",
      res_j["P3"]["rules_only"]["grade"] == "assuré" and res_j["P3"]["grade"] == "incomplet" and res_j["P4"]["grade"] == res_j["P4"]["rules_only"]["grade"]
      and res_j["P5"]["grade"] == res_j["P5"]["rules_only"]["grade"] == "assuré"
      and "The grade is weaker than the rules' alone (assuré → incomplet): the origin is not documented." in res_j["P3"]["note"]["en"])
a = acc0()
o_bad = [TM.keep_origin({"kind": "maker", "holder": "Seurat", "date": "1885", "source": "S1", "quote": "Le tableau figure dans l'atelier de Seurat"}, texts, a),
         TM.keep_origin({"kind": "maker", "holder": "Martin Fabiani", "source": "S1", "quote": "Paul Rosenberg, 1938"}, texts, a),
         TM.keep_origin({"kind": "creator", "holder": "Martin Fabiani", "source": "S1", "quote": "adjugé 140.000 F à Martin Fabiani"}, texts, a),
         TM.keep_origin({"kind": "first_owner", "holder": "Martin Fabiani", "date": "1885", "source": "S1", "quote": "adjugé 140.000 F à Martin Fabiani"}, texts, a)]
check("J5 an origin that fails rule 1 is dropped and counted (a quote not in its text, a holder not in the quote, a kind off the list, a date not in the quote); none proposed is no drop",
      o_bad == [None] * 4 and a["dropped_why"] == {"origin not in its source": 4} and TM.keep_origin(None, texts, a) is None and a["dropped"] == 4)
check("J6 the control (P5) is still clear: its stated origin adds no gap, so no false 1933-1945 flag",
      not res_j["P5"]["watch"] and not any(g.get("touches_1933_1945") for g in res_j["P5"]["gaps"]))
mod = TM.merge({"title": "Vase", "date": "1960", "history": "x"}, {"chain": [{"text": "Don, 1970", "years": [1970], "from": 1970, "to": 1970, "watch": [], "grade": "assuré",
               "source": {"kind": "museum_record", "field": "history"}, "kind": "acquisition"}], "gaps": [], "watch": [], "grade": "assuré", "external_status": "ok",
               "note": {"en": "", "fr": ""}}, {"R": TM.Research({}, {}, set(), None, None, None, 1e9, lambda: 0, {"on": False}), "links": [], "names": [], "suggestions": {},
               "targets": {}, "dropped": 0, "dropped_why": {}, "suggestions_dropped": 0, "calls": 1, "routes": ["gateway"], "runtimes": ["model:gpt-5.4"],
               "usage": {"input_tokens": None, "output_tokens": None}, "unread_at_end": [], "origin": None}, 1.0)
check("J7 the origin gap of a work made after 1945 does not touch 1933-1945 (made 1960, first known 1970): no flag, the grade still weaker",
      mod["gaps"][0]["origin"] == "not documented" and mod["gaps"][0]["touches_1933_1945"] is False and mod["grade"] == "incomplet" and not mod["watch"])

# ---------------------------------------------------------------- K  (52b) the profession's written form
st2, st4, st5 = res_j["P2"]["standard_text"], res_j["P4"]["standard_text"], res_j["P5"]["standard_text"]
body = lambda txt: txt.split("\n\n")[1]
check("K1 earliest first, the origin first and once (P4: Seurat 1891 before Charpentier; the origin's own link not repeated)",
      body(st4["en"]).startswith("Seurat, en 1891 — figure dans l'atelier [1]. Albert Charpentier [1].") and body(st4["en"]).count("Seurat") == 1
      and body(st4["en"]).index("Martin Fabiani") < body(st4["en"]).index("musées de l'État de Berlin") < body(st4["en"]).index("musée d'Orsay"))
check("K2 no stated origin: the text opens with it, in each language (P2)", body(st2["en"]).startswith("Origin not documented. ")
      and body(st2["fr"]).startswith("Origine non documentée. "))
check("K3 a semicolon only where the entry's quote names the previous holder (P2: Wendland then Hofer, one sentence), else a full stop (Hofer then Miedl: not stated) "
      "[52c: rewritten on purpose - Wendland's quote says he sold (« acquis … chez »), so no dealer's parentheses]",
      "Hans Wendland, Paris, le 30 mars 1944 — acquis [1]; Walter Andreas Hofer, Berlin, le 30 mars 1944 — acquis [1]. (Aloys Miedl, Amsterdam)" in body(st2["en"]))
check("K4 dealers and sales in parentheses; owners not [52c: rewritten on purpose - the parentheses follow the quote: Miedl is « le marchand » of his quote; "
      "Wendland sold (« acquis … chez ») and Fabiani bought (« adjugé … à »), so neither is parenthesised; Hofer bought]",
      "(Hans Wendland" not in st2["en"] and "(Aloys Miedl, Amsterdam)" in st2["en"]
      and "Martin Fabiani, Paris, le 4 décembre 1941" in st4["en"] and "(Martin Fabiani" not in st4["en"] and "(Walter Andreas Hofer" not in st2["en"])
check("K5 every entry's source as a numbered note, one number a source (P5: history [1], former owners [2]), in each language",
      "[1] Museum record PROV-TEST-P5, field “history”." in st5["en"] and "[2] Museum record PROV-TEST-P5, field “former owners”." in st5["en"]
      and "[1] Notice du musée PROV-TEST-P5, champ «\u00a0historique\u00a0»." in st5["fr"] and st5["notes"] == 2 and st5["entries"] == 3)
check("K6 the French text puts a no-break space before its semicolons; the English does not (P5: the deposit is direct)",
      "en 1872 [2]\u00a0; musée de Vendôme" in st5["fr"] and "en 1872 [2]; musée de Vendôme" in st5["en"])
check("K7 the text says its own format and that a researcher checks it (the AAM format asks a museum to explain its format)",
      all(x in st4["en"] for x in ("Key: earliest first;", "dealers and sales in parentheses", "a researcher checks it")) and "Clé\u00a0: du plus ancien" in st4["fr"])
check("K8 nothing in the text that rule 1 did not keep: every entry's holder is a kept link's or the origin's (the planted owner of E11 absent)",
      "Paul Rosenberg" not in p3x["standard_text"]["en"] and all(m["holder"] in p3x["standard_text"]["en"] for m in p3x["model_links"]))
check("K9 off, or the model's reading did not count: no written form (the page stays as before)", "standard_text" not in base and "standard_text" not in pe
      and "origin" not in base and "origin" not in pe)

# ---------------------------------------------------------------- L  (52b) one Trace run, one trace
import contextvars                                                             # noqa: E402
_span = contextvars.ContextVar("test_span", default=None)
seen_span = []


def span_reader(msg, tools):
    seen_span.append(_span.get())
    return json.dumps(EMPTY), {}, "gateway", f"model:{TM.DEPLOYMENT}"


_tok = _span.set("run-span-1")
try:
    T.research(dict(FIX), None, consult=consult_ok, best_match=bm, fetch=fetch_ok, reader=span_reader, budget_s=30)
finally:
    _span.reset(_tok)
check("L1 the worker runs in a copy of the caller's context: the host's run span (app telemetry's current span) is current in the model calls, so they carry its traceparent",
      seen_span == ["run-span-1"] and "contextvars.copy_context()" in open(os.path.join(AGENTS, "trace_model.py"), encoding="utf-8").read())

# ---------------------------------------------------------------- M  (52b) the switch script: three switches
import re as _re                                                                # noqa: E402
sw = open(os.path.join(REPO, "infra", "assistant-switches.ps1"), encoding="utf-8").read()
sw_code = "\n".join((_re.sub(r"'[^']*'", "''", ln).split("#")[0]) for ln in sw.split("#>", 1)[1].splitlines())
names = {}
for m_ in _re.finditer(r"\$(?:script:|global:|env:)?([A-Za-z_]\w*)", sw_code):
    names.setdefault(m_.group(1).lower(), set()).add(m_.group(1))
check("M1 assistant-switches.ps1 v1.1 shows three switches on their apps - TRACE_MODEL and LOUPE_JUDGE (agent host), MAQUETTE_MODEL (Workbench); no CACHET_READ",
      all(f'"{n}"' in sw for n in ("TRACE_MODEL", "LOUPE_JUDGE", "MAQUETTE_MODEL")) and "CACHET_READ" not in sw and '"MAQUETTE_MODEL" = @{ app = "workbench"' in sw
      and 'host = "ca-agents-museum-demo-frc"' in sw and 'workbench = "ca-workbench-museum-demo-frc"' in sw)
check("M2 -Set NAME=on|off changes one switch with --set-env-vars (on = 1, off = 0); anything else refused; without -Set it only reads",
      "if ($Set -notmatch '^([A-Za-z_]+)=(on|off)$')" in sw and '--set-env-vars "$switchName=$newValue"' in sw and sw_code.count("az containerapp update") == 1)
check("M3 Windows PowerShell 5.1 rules: no names that differ only by case, braces balanced, ASCII only",
      not [v for v in names.values() if len(v) > 1] and sw_code.count("{") == sw_code.count("}") and all(ord(c) < 128 for c in sw))
ra = open(os.path.join(REPO, "infra", "register-agents.ps1"), encoding="utf-8").read()
check("M4 register-agents.ps1 is v2 again (Folio's only): no -Assistant, no TRACE_AGENT_NAME [57: rewritten on purpose - the production design restores the agent route behind TRACE_AGENT_NAME, off in the demo]: v4 - -Assistant Folio|Trace|Maquette, Folio by default, v2's Folio steps unchanged",
      '[ValidateSet("Folio", "Trace", "Maquette")][string]$Assistant = "Folio"' in ra and "TRACE_AGENT_NAME" in ra
      and "FOLIO_AGENT_NAME=$agent" in ra and "register-agents.ps1 - v4 (21 October 2026, unit 57)" in ra)

# ---- N. 52b, Trace's brief item 6: where Trace's time goes, in the host's log ----
check("N1 52b each source's time for Trace's log line - 'joconde 3.21 s · Archives X 1.02 s (time limit 15 s)'; nothing when no source carries a time",
      T.source_times({"sources_consulted": [{"source": "joconde", "s": 3.21}, {"source": "x", "label": "Archives X", "s": 1.02, "timed_out": True, "limit_s": 15.0}]})
      == "joconde 3.21 s · Archives X 1.02 s (time limit 15 s)" and T.source_times({"sources_consulted": [{"source": "joconde", "status": "ok"}]}) == "")
_hs = open(os.path.join(AGENTS, "host.py"), encoding="utf-8").read()
check("N2 52b the host's two Trace lines end with each source's time (' · sources joconde 3.21 s'); nothing added when no source carries one",
      _hs.count("+ _trace_sources_line(tr))") == 2 and host._trace_sources_line({"payload": {"sources_consulted": [{"source": "joconde", "s": 3.21}]}}) == " · sources joconde 3.21 s"
      and host._trace_sources_line({"payload": {}}) == "" and host._trace_sources_line(None) == "")

# ---------------------------------------------------------------- O (52d) a holder written with its article: rule 1 tolerates one, nothing more
# INPUTS.md of unit 52d: the nine links Trace v1.2 dropped as "holder not in the quote" in 52c's live re-measure (22 Oct 14:4x), with
# the model's holder and its quote exactly as printed by Alex at 14:58. The texts here hold those quotes (the museum's own fields).
TX52D = {"P2": {"text": "puis déposé par Heinrich Hoffmann, Munich, au Führerbau lors de la débâcle allemande ; Le tableau arrive au Central "
                        "Collecting Point de Munich le 22 avril 1947. Le tableau est attribué au musée du Louvre (département des Peintures) par "
                        "l'Office des Biens et Intérêts Privés en 1950, puis déposé au musée Calvet d'Avignon en 1953.",
                "cite": {"kind": "museum_record", "ref": "MNR00566", "field": "history"}, "found_in": "record", "lead": None},
         "P3": {"text": "celui-ci le revend à la Landesgalerie de Salzbourg (inv. 406) ; il est attribué au musée du Louvre (département des "
                        "Peintures) par l'Office des Biens et Intérêts Privés en 1950. Le tableau est déposé au Mobilier national de 1964 (4) à "
                        "1975 (5). Le tableau est actuellement conservé au département des peintures du musée du Louvre.",
                "cite": {"kind": "museum_record", "ref": "MNR00523", "field": "history"}, "found_in": "record", "lead": None},
         "P4": {"text": "le prélat les remit au représentant des musées de l'État de Berlin en 1972 (n° 17 de la liste)",
                "cite": {"kind": "museum_record", "ref": "MNR01006", "field": "history"}, "found_in": "record", "lead": None}}
NINE = [("P2", "le Führerbau", "puis déposé par Heinrich Hoffmann, Munich, au Führerbau lors de la débâcle allemande", "Führerbau"),
        ("P2", "le Central Collecting Point de Munich", "Le tableau arrive au Central Collecting Point de Munich le 22 avril 1947",
         "Central Collecting Point de Munich"),
        ("P2", "le musée du Louvre (département des Peintures)", "Le tableau est attribué au musée du Louvre (département des Peintures) par "
         "l'Office des Biens et Intérêts Privés en 1950", "musée du Louvre (département des Peintures)"),
        ("P2", "le musée Calvet d'Avignon", "puis déposé au musée Calvet d'Avignon en 1953", "musée Calvet d'Avignon"),
        ("P3", "Friedrich Welz", "celui-ci le revend à la Landesgalerie de Salzbourg", None),
        ("P3", "le musée du Louvre (département des Peintures)", "il est attribué au musée du Louvre (département des Peintures) par l'Office des "
         "Biens et Intérêts Privés en 1950", "musée du Louvre (département des Peintures)"),
        ("P3", "Le Mobilier national", "Le tableau est déposé au Mobilier national de 1964 (4) à 1975 (5)", "Mobilier national"),
        ("P3", "le département des peintures du musée du Louvre", "Le tableau est actuellement conservé au département des peintures du musée du Louvre",
         "département des peintures du musée du Louvre"),
        ("P4", "le représentant des musées de l'État de Berlin", "le prélat les remit au représentant des musées de l'État de Berlin en 1972",
         "représentant des musées de l'État de Berlin")]
a52d = acc0()
got52d = [TM.keep_link({"holder": h, "role": "owner", "source": sid, "quote": q}, TX52D, a52d) for sid, h, q, _ in NINE]
check("O1 (52d) INPUTS.md's nine: the eight holders written with a leading article (« le », « Le ») against the quote's « au » are kept, each "
      "with the holder as the QUOTE writes it - no article; Welz, named in his quote only by a pronoun (« celui-ci »), is still dropped",
      [m["holder"] if m else None for m in got52d] == [w for *_, w in NINE] and all(m is None or m["holder"] in m["quote"] for m in got52d))
check("O2 (52d) the tolerated ones are counted apart (holder_article_dropped 8), never as drops: one drop, Welz's, 'holder not in the quote'",
      a52d.get("holder_article_dropped") == 8 and a52d["dropped"] == 1 and a52d["dropped_why"] == {"holder not in the quote": 1})
check("O3 (52d) the kept holders go through rule 2 as the quote writes them: the Louvre's two MNR attributions, the Mobilier national's and "
      "Calvet's deposits, the Collecting Point's recovery (INPUTS.md: « role mnr_attribution », « deposit ») [52e: rewritten on purpose - "
      "the two deposits are received_on_deposit: « déposé au »]",
      [got52d[i]["role"] for i in (2, 5, 6, 3, 1)] == ["mnr_attribution", "mnr_attribution", "received_on_deposit", "received_on_deposit", "recovery"])
txc = {"X1": {"text": "Acquis de Le Corbusier en 1950 par la galerie Louis Carré ; l’Office des Biens et Intérêts Privés l'attribue en 1951.",
              "cite": {"kind": "museum_record", "ref": "X1", "field": "history"}, "found_in": "record", "lead": None}}
a = acc0()
corb = TM.keep_link({"holder": "Le Corbusier", "date": "en 1950", "source": "X1", "quote": "Acquis de Le Corbusier en 1950"}, txc, a)
check("O4 (52d) « Le Corbusier » - a name that is an article and a noun - is found whole first, so it is never cut; nothing tolerated",
      corb is not None and corb["holder"] == "Le Corbusier" and a.get("holder_article_dropped", 0) == 0 and a["dropped"] == 0)
a = acc0()
alone = [TM.keep_link({"holder": h, "source": "X1", "quote": "par la galerie Louis Carré"}, txc, a) for h in ("la", "La", "le", "les", "l'", "L’")]
check("O5 (52d) an article alone is never a holder - even one its quote holds (« la » in « par la galerie »): each dropped, 'holder not in the quote'",
      alone == [None] * 6 and a["dropped"] == 6 and a["dropped_why"] == {"holder not in the quote": 6} and a.get("holder_article_dropped", 0) == 0)
a = acc0()
still = [TM.keep_link({"holder": "le musée Picasso", "source": "X1", "quote": "par la galerie Louis Carré"}, txc, a),
         TM.keep_link({"holder": "la galerie Maeght", "source": "X1", "quote": "par la galerie Louis Carré"}, txc, a)]
check("O6 (52d) a holder not in its quote even without its article is still dropped - rule 1's guarantee does not change",
      still == [None, None] and a["dropped_why"] == {"holder not in the quote": 2} and a.get("holder_article_dropped", 0) == 0)
a = acc0()
once = [TM.keep_link({"holder": "la la galerie Louis Carré", "source": "X1", "quote": "par la galerie Louis Carré"}, txc, a),
        TM.keep_link({"holder": "L’Office des Biens et Intérêts Privés", "source": "X1", "quote": "l’Office des Biens et Intérêts Privés l'attribue en 1951"}, txc, a),
        TM.keep_link({"holder": "l'Office des Biens et Intérêts Privés", "source": "X1", "quote": "l’Office des Biens et Intérêts Privés l'attribue en 1951"}, txc, a),
        TM.keep_link({"holder": "LA GALERIE LOUIS CARRÉ", "source": "X1", "quote": "par la galerie Louis Carré"}, txc, a)]
check("O7 (52d) one article, nothing more: « la la galerie » loses one (« la galerie Louis Carré », as the quote has it); an article in any case, "
      "the apostrophe straight or typographic; a holder found whole keeps the model's writing (rule 1 as before, case aside)",
      [m["holder"] if m else None for m in once] == ["la galerie Louis Carré", "L’Office des Biens et Intérêts Privés", "Office des Biens et Intérêts Privés",
                                                     "LA GALERIE LOUIS CARRÉ"]
      and a.get("holder_article_dropped") == 2 and a["dropped"] == 0)
check("O8 (52d) the words: without_article() takes one leading le, la, les or l' (any case) and nothing else - not « Leroy », « Lafayette », "
      "« Lesage », « au », « du »; quote_form() gives the quote's own characters",
      [TM.without_article(x) for x in ("le Führerbau", "Les Amis du Louvre", "L'État", "l’Office", "Leroy", "Lafayette", "Lesage", "au musée", "du Louvre", "le")]
      == ["Führerbau", "Amis du Louvre", "État", "Office", None, None, None, None, None, None]
      and TM.quote_form("Le tableau est déposé au Mobilier national de 1964", "MOBILIER NATIONAL") == "Mobilier national"
      and TM.quote_form("déposé au Mobilier national", "musée") is None)
check("O9 (52d) the prompt v1.2.1: the holder copied as the quote writes it, with no leading article - INPUTS.md's example (« au musée Calvet "
      "d'Avignon » gives « musée Calvet d'Avignon »); a holder the quote names only by a pronoun is left out or quoted where it is named "
      "[52e: rewritten on purpose - v1.2.2 may lead, keeping v1.2.1's line]",
      "with no leading article" in TM.INSTRUCTIONS and "« musée Calvet d'Avignon », never « le musée Calvet d'Avignon »" in TM.INSTRUCTIONS
      and "A holder the quote names only by a pronoun (« celui-ci », « il », « elle ») is not in that quote" in TM.INSTRUCTIONS
      and "exactly as the text writes it" in TM.INSTRUCTIONS and (TM.PROMPT_VERSION.startswith("trace-prompt-v1.2.1-")
      or (TM.PROMPT_VERSION.startswith("trace-prompt-v1.2.2-") and '# v1.2.1 line kept: PROMPT_VERSION = "trace-prompt-v1.2.1-2026-10-22"' in open(TM.__file__, encoding="utf-8").read())))
# the whole reading, end to end, on the provenance set's own records (INPUTS.md's quotes are in them, field « history », text S1): the model's
# answers stood in by INPUTS.md's links, holders written with their article as the model wrote them
SET52D = {c["id"]: c for c in json.load(open(os.path.join(REPO, "eval", "provenance_set.json"), encoding="utf-8"))["chains"]}
ANS52D = {pid: {"links": [{"holder": h, "role": "owner", "source": "S1", "quote": q} for sid, h, q, _ in NINE if sid == pid], "names": [],
                "suggestions": []} for pid in ("P2", "P3", "P4")}
_no_consult = lambda q, title=None: {"candidates": [], "consulted": [{"source": "joconde", "status": "ok", "at": "t"}]}
pay52d = {}
for pid in ("P2", "P3", "P4"):
    rec = dict(SET52D[pid]["record"])
    b0 = T.assess(dict(rec), None, consult=_no_consult, best_match=lambda *a_, **k_: None, fetch=lambda c: None)
    pay52d[pid] = TM.add_reading(rec, b0, [], consult=_no_consult, best_match=lambda *a_, **k_: None, fetch=lambda c: None,
                                 reader=lambda msg, tools, _p=pid: (json.dumps(ANS52D[_p], ensure_ascii=False), {"input_tokens": 10, "output_tokens": 5},
                                                                    "gateway", "model:gpt-5.4"))
check("O10 (52d) the reading's counts: holder_article_dropped in the payload (P2 4, P3 3, P4 1), never in « dropped » (P3: Welz only); the kept "
      "holders as their quotes write them, each in its quote",
      [pay52d[p].get("holder_article_dropped") for p in ("P2", "P3", "P4")] == [4, 3, 1] and [pay52d[p].get("dropped") for p in ("P2", "P3", "P4")] == [0, 1, 0]
      and all(not m["holder"].lower().startswith(("le ", "la ", "les ", "l'")) and TM.fold(m["holder"]) in TM.fold(m["quote"])
              for p in pay52d.values() for m in p.get("model_links") or [])
      and sum(len(p.get("model_links") or []) for p in pay52d.values()) == 8)
sys.path.insert(0, os.path.join(REPO, "eval"))
import contextlib as _ctx52d, io as _io52d, shutil as _sh52d, tempfile as _tf52d   # noqa: E402
import trace_eval as TE                                                              # noqa: E402
_tmp52d = _tf52d.mkdtemp(prefix="trace_52d_")
try:
    _ans52d = os.path.join(_tmp52d, "answers.json")
    with open(_ans52d, "w", encoding="utf-8") as f_:
        json.dump({"about": "52d: INPUTS.md's links as the model wrote them on 22 Oct (with their article)", "kind": "a test's answers",
                   "answers": {SET52D[pid]["record"]["ref"]: [json.dumps(ANS52D[pid], ensure_ascii=False)] for pid in ("P2", "P3", "P4")}}, f_, ensure_ascii=False)
    _out52d = os.path.join(_tmp52d, "trace_eval-offline-model.json")
    _argv52d, _buf52d = sys.argv, _io52d.StringIO()
    sys.argv = ["trace_eval.py", "--offline", "--model", "--answers", _ans52d, "--out", _out52d]
    with _ctx52d.redirect_stdout(_buf52d):
        _rc52d = TE.main()
    sys.argv = _argv52d
    _txt52d = _buf52d.getvalue()
    _doc52d = json.load(open(_out52d, encoding="utf-8")) if os.path.exists(_out52d) else {}
finally:
    _sh52d.rmtree(_tmp52d, ignore_errors=True)
_m52d = (_doc52d.get("summary") or {}).get("model") or {}
_read52d = [ln for ln in _txt52d.splitlines() if ln.startswith("  READING ")]
check("O11 (52d) trace_eval v1.4, offline, INPUTS.md's links replayed: the READING line counts holder_article_dropped 8; the known links the "
      "eight bring back are counted (6: the Collecting Point, the Louvre twice, Calvet, the Mobilier national, the musées de l'État de Berlin); "
      "invented 0 - every kept holder is in its quote [52e: rewritten on purpose - trace_eval v1.5 may run it]",
      _rc52d == 0 and (TE.VERSION.startswith("trace-eval-v1.4-") or TE.VERSION.startswith("trace-eval-v1.5-")) and len(_read52d) == 1 and " · holder_article_dropped 8 " in _read52d[0]
      and _m52d.get("holder_article_dropped") == 8 and _m52d.get("known_links") == "6 of 25" and _m52d.get("invented") == 0)

print(f"{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
