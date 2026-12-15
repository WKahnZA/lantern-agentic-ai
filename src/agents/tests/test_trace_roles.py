"""Offline checks for: Trace v1.2 states each link's role as its quote says it.
No network, no model: every model answer is written here, every source is the provenance set's own text.
Run: python src\\agents\\tests\\test_trace_roles.py

The judge of 22 Oct (eval/judge_trace.py on Trace v1.1's 26 kept links, gpt-5.4): 22 supported, 4 not supported, all wrong_role
(STAGED/52c-trace-roles/INPUTS.md): two MNR attributions given as deposits, a stay in someone's villa given as ownership, the arrival
at the commission de la récupération artistique given as a restitution. Measurement plan M13 (c): links correct >= 90 %.

  R  the closed list: v1.0's eight roles first, then what was missing; one line each in the prompt; old names mapped; the judge's list
     and the page's labels the same
  J  the judge's four links: each comes out with the quote's role (MNR attribution, location, recovery), never the reader's wrong one
  C  cue words in both directions: an MNR attribution given as a deposit or an owner, a location given as an owner, a recovery given
     as a restitution, a seller given as the buyer and the reverse, a deposit given as an ownership, a recovery body given as an owner,
     a restitution, the making; correct roles left alone
  N  no clear cue: « role not stated in the quote » (None) - never the reader's guess
  S  the counts: the payload's roles, the note, the host's ROLES line, trace_eval's ROLES line; the leads and the written form
"""
import contextlib, io, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
AGENTS = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(AGENTS))
for _p in (AGENTS, os.path.join(REPO, "data"), os.path.join(REPO, "eval"), os.path.join(REPO, "src", "workbench")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _k in ("TRACE_MODEL", "TRACE_AGENT_NAME", "TRACE_ENABLED", "TRACE_SOURCES", "APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY", "APIM_MODELS_URL"):
    os.environ.pop(_k, None)
for _m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[_m] = None
import trace_v0 as T                 # noqa: E402
import trace_model as TM             # noqa: E402

ok = fail = 0


def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond)
    print(("ok   " if cond else "FAIL ") + name)


SET = {c["id"]: c for c in json.load(open(os.path.join(REPO, "eval", "provenance_set.json"), encoding="utf-8"))["chains"]}
TEXTS = {"P2": {"text": SET["P2"]["record"]["history"], "cite": {"kind": "museum_record", "ref": "MNR00566", "field": "history"}, "found_in": "record", "lead": None},
         "P3": {"text": SET["P3"]["record"]["history"], "cite": {"kind": "museum_record", "ref": "MNR00523", "field": "history"}, "found_in": "record", "lead": None},
         "P4": {"text": SET["P4"]["record"]["history"], "cite": {"kind": "museum_record", "ref": "P4", "field": "history"}, "found_in": "record", "lead": None},
         "P5": {"text": SET["P5"]["record"]["former_owners"], "cite": {"kind": "museum_record", "ref": "P5", "field": "former_owners"}, "found_in": "record", "lead": None},
         "X1": {"text": "Le tableau est acheté 4 500 RM à Rudolf Holzapfel, de Paris, le 15 octobre 1941. Il est restitué à la famille Lévy en 1950. "
                        "Il est conservé au musée de Lyon. Il est attribué au musée de Rennes en 1951. Il est vendu par Paul Martin et acquis par Paul Martin "
                        "en 1952. Collection Jean Dupont, Paris, 1930. Il est sold to John Smith in 1960.",
                "cite": {"kind": "museum_record", "ref": "X1", "field": "history"}, "found_in": "record", "lead": None}}


def acc0():
    return {"dropped": 0, "dropped_why": {}, "suggestions_dropped": 0}


def link(sid, holder, role, quote, date=None, how=None):
    a = acc0()
    m = TM.keep_link({"holder": holder, "role": role, "date": date, "how": how, "source": sid, "quote": quote}, TEXTS, a)
    return m, a


# ---------------------------------------------------------------- R  the closed list
check("R1 the version is Trace v1.2 (trace-v1.2-2026-10-22), the prompt v1.2; the v1.1 lines kept "
      "[52d: rewritten on purpose - Trace v1.2.1 and the prompt v1.2.1 lead (a holder written with its article), the v1.2 lines kept] "
      "[52e: rewritten on purpose - Trace v1.2.2 and the prompt v1.2.2 lead (a deposit and a restitution say which side), the v1.2.1 lines kept]",
      T.VERSION == "trace-v1.2.2-2026-10-22" and TM.PROMPT_VERSION == "trace-prompt-v1.2.2-2026-10-22"
      and '# v1.2.1 line kept: VERSION = "trace-v1.2.1-2026-10-22"' in open(os.path.join(AGENTS, "trace_v0.py"), encoding="utf-8").read()
      and '# v1.2.1 line kept: PROMPT_VERSION = "trace-prompt-v1.2.1-2026-10-22"' in open(os.path.join(AGENTS, "trace_model.py"), encoding="utf-8").read()
      and '# v1.2 line kept: VERSION = "trace-v1.2-2026-10-22"' in open(os.path.join(AGENTS, "trace_v0.py"), encoding="utf-8").read()
      and '# v1.2 line kept: PROMPT_VERSION = "trace-prompt-v1.2-2026-10-22"' in open(os.path.join(AGENTS, "trace_model.py"), encoding="utf-8").read()
      and '# v1.1 line kept: VERSION = "trace-v1.1-2026-10-21"' in open(os.path.join(AGENTS, "trace_v0.py"), encoding="utf-8").read()
      and '# v1.1 line kept: PROMPT_VERSION = "trace-prompt-v1.1-2026-10-21"' in open(os.path.join(AGENTS, "trace_model.py"), encoding="utf-8").read())
check("R2 the closed list keeps v1.0's eight roles first and in order (the page and the judge read them), then adds seller, buyer, "
      "inheritance, MNR attribution, location, recovery, maker and commission - 16 in all, each once [52e: rewritten on purpose - deposit "
      "and restitution each become their two sides, in their places: received_on_deposit and deposited, returned and received_back; 18 in all]",
      TM.ROLES[:10] == ("owner", "dealer", "sale", "gift", "bequest", "received_on_deposit", "deposited", "seizure", "returned", "received_back")
      and set(TM.ROLES[10:]) == {"seller", "buyer", "inheritance", "mnr_attribution", "location", "recovery", "maker", "commission"}
      and len(TM.ROLES) == len(set(TM.ROLES)) == 18 and "deposit" not in TM.ROLES and "restitution" not in TM.ROLES)
check("R3 every role is defined in one line in the prompt, under ROLES, and the prompt says a role is the quote's words, null when not said",
      set(TM.ROLE_LINES) == set(TM.ROLES) and all("\n" not in v and f"- {k}: {v}" in TM.INSTRUCTIONS for k, v in TM.ROLE_LINES.items())
      and "ROLES (the holder's part, as the quote says it; one line each)" in TM.INSTRUCTIONS
      and "or null when the quote does not say it" in TM.INSTRUCTIONS and "never what you know or infer" in TM.INSTRUCTIONS)
check("R4 the prompt sets the four turns of the judge's cases apart: an MNR attribution is neither a deposit nor an ownership; a house is a "
      "location; the commission de la récupération artistique is recovery, not restitution",
      "neither a deposit nor an ownership" in TM.INSTRUCTIONS and "is a location, not an ownership" in TM.INSTRUCTIONS
      and "is recovery, not restitution" in TM.INSTRUCTIONS and "never an ownership, never a deposit" in TM.ROLE_LINES["mnr_attribution"])
m, a = link("P2", "musée Calvet d'Avignon", "custody", "puis déposé au musée Calvet d'Avignon en 1953", "en 1953")
m2, a2 = link("P2", "musée Calvet d'Avignon", "witness", "puis déposé au musée Calvet d'Avignon en 1953", "en 1953")
m3, a3 = link("P2", "musée Calvet d'Avignon", "role not stated", "puis déposé au musée Calvet d'Avignon en 1953", "en 1953")
check("R5 an old or other name is mapped onto the list (custody -> deposit), not counted as a drop; a name off the list is dropped and "
      "counted as in v1.0 (and the quote's role is then given); « not stated » from the reader is no drop "
      "[52e: rewritten on purpose - custody -> received_on_deposit, the side « déposé au » gives]",
      m["role_model"] == "received_on_deposit" and m["role"] == "received_on_deposit" and a["dropped"] == 0
      and m2["role_model"] is None and m2["role"] == "received_on_deposit" and a2["dropped_why"] == {"role not on the list": 1}
      and m3["role_model"] is None and a3["dropped"] == 0)
import judge_trace as jt            # noqa: E402
check("R6 the judge (judge-trace v1.2) lists every role of Trace's list, read from it, each of Trace's four sides with the line Trace's "
      "prompt gives it; it keeps v1.1's deposit and restitution for older files and says a null role is not stated - never a failure on its "
      "own; the roles of its four cases are glossed [52f: rewritten on purpose - the judge reads Trace's list (brief 52f, item 1); 52e's R6 "
      "pinned judge-trace v1.1 and its own 16 roles: those 16 are kept, in the same order, as ROLES_V11]",
      jt.VERSION.startswith("judge-trace-v1.2-") and len(jt.ROLES) == 20 and set(TM.ROLES) <= set(jt.ROLES)
      and set(jt.ROLES) - set(TM.ROLES) == {"deposit", "restitution"} and jt.ROLES[:16] == jt.ROLES_V11
      and set(TM.ROLES) == (set(jt.ROLES_V11) - {"deposit", "restitution"}) | {"received_on_deposit", "deposited", "returned", "received_back"}
      and all(f"{r}: {TM.ROLE_LINES[r]}" in jt.SYSTEM for r in ("received_on_deposit", "deposited", "returned", "received_back"))
      and "never a failure on its own" in jt.SYSTEM and all(k in jt.SYSTEM for k in ("mnr_attribution:", "location:", "recovery:", "deposit:")))
from app import i18n                 # noqa: E402
check("R7 the page has a label for every role in French and English, and « role not stated in the quote » for none",
      all(i18n.t(l, f"trm.role.{r}") != f"trm.role.{r}" for r in TM.ROLES for l in ("fr", "en"))
      and i18n.t("en", "trm.role.none") == "role not stated in the quote" and i18n.t("fr", "trm.role.none") == "rôle non indiqué par la citation"
      and i18n.t("en", "trm.role.mnr_attribution").startswith("MNR attribution") and i18n.t("fr", "trm.role.location") == "lieu")

# ---------------------------------------------------------------- J the judge's four links
J = [("P2", "musée du Louvre (département des Peintures)", "deposit",
      "Le tableau est attribué au musée du Louvre (département des Peintures) par l'Office des Biens et Intérêts Privés en 1950", "en 1950",
      "attribué au musée du Louvre (département des Peintures) par l'Office des Biens et Intérêts Privés en 1950", "mnr_attribution"),
     ("P3", "Friedrich Welz", "owner", "dans la villa de Friedrich Welz à Sankt Gilgen en 1943", "en 1943", None, "location"),
     ("P3", "commission de la récupération artistique", "restitution",
      "arrive au siège de la commission de la récupération artistique le 21 novembre 1947", "le 21 novembre 1947", None, "recovery"),
     ("P3", "musée du Louvre (département des Peintures)", "deposit",
      "attribué au musée du Louvre (département des Peintures) par l'Office des Biens et Intérêts Privés en 1950", "en 1950",
      "attribué au musée du Louvre (département des Peintures) par l'Office des Biens et Intérêts Privés en 1950", "mnr_attribution")]
got = []
for sid, holder, role, quote, date, how, want in J:
    m, a = link(sid, holder, role, quote, date, how)
    got.append((m, a, role, want))
for i, (m, a, role, want) in enumerate(got, 1):
    check(f"J{i} the judge's link {i} ({m and m['holder']}, read as {role}) passes rule 1 and takes the quote's role: {want} "
          f"(cue « {m and m['role_cue']} »), the reader's role kept beside it, counted as corrected [52e: rewritten on purpose - the "
          f"reader's old name kept under its new one: {TM.ROLE_ALIASES.get(role, role)}]",
          m is not None and a["dropped"] == 0 and m["role"] == want and m["role_model"] == TM.ROLE_ALIASES.get(role, role)
          and m["role_check"] == "corrected")
check("J5 none of the four keeps the role the judge rejected (deposit, owner, restitution), and none becomes an ownership",
      all(m["role"] != role and m["role"] != "owner" for m, _, role, _ in got))

# ---------------------------------------------------------------- C  cue words in both directions
C = [  # (text, holder, the reader's role, quote, date, the quote's role, what the case is)
    ("P2", "musée du Louvre (département des Peintures)", "owner",
     "Le tableau est attribué au musée du Louvre (département des Peintures) par l'Office des Biens et Intérêts Privés en 1950", "en 1950",
     "mnr_attribution", "an MNR attribution given as an ownership"),
    ("P3", "Rudolf Holzapfel", "buyer", "Le tableau est acheté 4 500 RM à Rudolf Holzapfel, de Paris, le 15 octobre 1941", "le 15 octobre 1941",
     "seller", "a seller given as the buyer (« acheté … à X »)"),
    ("P3", "Friedrich Welz", "seller",
     "Le tableau est acheté 4 500 RM à Rudolf Holzapfel, de Paris, le 15 octobre 1941, par Friedrich Welz (numéro 406) (1)", "le 15 octobre 1941",
     "buyer", "a buyer given as the seller (« acheté … par X »)"),
    ("P2", "Hans Wendland", "buyer", "acquis 62 000 RM le 30 mars 1944 chez Hans Wendland, Paris, par Walter Andreas Hofer, Berlin (1)", "le 30 mars 1944",
     "seller", "« acquis … chez X »: X sold"),
    ("P2", "Aloys Miedl", "dealer", "Il est vendu 80 000 RM le 28 mars 1944 [sic] au marchand Aloys Miedl, Amsterdam", "le 28 mars 1944",
     "buyer", "« vendu … au marchand X »: X bought (a dealer by the quote's word)"),
    ("P4", "Martin Fabiani", "sale", "et est adjugé 140.000 F à Martin Fabiani (1)", None, "buyer", "« adjugé … à X »: X bought (the number's point no sentence end)"),
    ("P3", "Mobilier national", "owner", "Le tableau est déposé au Mobilier national de 1964 (4) à 1975 (5)", "de 1964 (4) à 1975 (5)",
     "received_on_deposit", "a deposit received given as an ownership [52e: rewritten on purpose - was deposit]"),
    ("P5", "musée de Vendôme", "owner", "Fonds National d'Art Contemporain (PFH-388) avec dépôt en 1872 au musée de Vendôme", "en 1872",
     "received_on_deposit", "« dépôt … au X »: X received it on deposit [52e: rewritten on purpose - was deposit]"),
    ("P2", "Central Collecting Point de Munich", "owner", "Le tableau arrive au Central Collecting Point de Munich le 22 avril 1947", "le 22 avril 1947",
     "recovery", "a recovery body given as an owner"),
    ("P2", "Office des Biens et Intérêts Privés", "owner",
     "Le tableau est attribué au musée du Louvre (département des Peintures) par l'Office des Biens et Intérêts Privés en 1950", "en 1950",
     "recovery", "the Office des biens et intérêts privés given as an owner"),
    ("X1", "famille Lévy", "restitution", "Il est restitué à la famille Lévy en 1950", "en 1950", "received_back",
     "« restitué à X »: X received it back [52e: rewritten on purpose - was a restitution left alone; the old name now reads as returned]"),
    ("P2", "Walter Andreas Hofer", "buyer", "acquis 62 000 RM le 30 mars 1944 chez Hans Wendland, Paris, par Walter Andreas Hofer, Berlin (1)", "le 30 mars 1944",
     "buyer", "a buyer left alone"),
    ("P4", "Félix Fénéon", "owner", "puis appartient à Félix Fénéon, Paris", None, "owner", "an owner left alone (« appartient à »)"),
    ("P4", "Albert Charpentier", "owner", "Ensuite il fait partie de la collection du docteur Albert Charpentier", None, "owner", "« la collection du docteur X »: an owner"),
    ("P4", "Seurat", "owner", "Le tableau figure dans l'atelier de Seurat à la mort du peintre en 1891", "en 1891", "maker", "« dans l'atelier de X »: the maker"),
    ("P4", "Hôtel Drouot", "dealer", "Il figure à la vente Fénéon, Paris, Hôtel Drouot, le 4 décembre 1941", "le 4 décembre 1941", "sale", "a sale room"),
    ("P5", "Fonds National d'Art Contemporain", None, "Fonds National d'Art Contemporain (PFH-388) avec dépôt en 1872 au musée de Vendôme", "en 1872",
     "owner", "the museum's own field « anciens propriétaires »: an owner, when the quote says no other part"),
    ("X1", "Jean Dupont", "dealer", "Collection Jean Dupont, Paris, 1930", "1930", "owner", "« Collection X »: an owner"),
    ("X1", "John Smith", "seller", "sold to John Smith in 1960", "in 1960", "buyer", "English: « sold to X » - X bought"),
    ("P2", "Heinrich Hoffmann", "owner", "puis déposé par Heinrich Hoffmann, Munich, au Führerbau lors de la débâcle allemande", None,
     "deposited", "« déposé par X »: X deposited the work [52e: rewritten on purpose - was deposit, whichever side of the deposit]"),
]
res_c = [(link(sid, h, r, q, d)[0], r, want, what) for sid, h, r, q, d, want, what in C]
for i, (m, r, want, what) in enumerate(res_c, 1):
    check(f"C{i} {what}: {m and m['holder']} -> {want}" + (" (left alone)" if r == want else f" (read as {r})"),
          m is not None and m["role"] == want and m["role_check"] == ("kept" if r == want else "corrected"))

# ---------------------------------------------------------------- N  no clear cue: role not stated in the quote
N = [("X1", "musée de Lyon", "owner", "Il est conservé au musée de Lyon", "« conservé au » says where, not whose"),
     ("X1", "musée de Rennes", "deposit", "Il est attribué au musée de Rennes en 1951", "an attribution with no word of the recovery behind it"),
     ("P4", "un officier allemand", "deposit", "Le tableau fait partie d'un lot d’œuvres confiées par un officier allemand en poste à Paris à un soldat de la Wehrmacht, "
            "à la fin de la guerre", "« confiées par X »: entrusted by X - no role of the list"),
     ("X1", "Paul Martin", "owner", "Il est vendu par Paul Martin et acquis par Paul Martin en 1952", "two cues that disagree for one holder"),
     ("P3", "Landesgalerie de Salzbourg", "owner", "celui-ci le revend à la Landesgalerie de Salzbourg (inv. 406)", None)]
res_n = [(link(sid, h, r, q)[0], r, why) for sid, h, r, q, *rest in N for why in [rest[0] if rest else "the buyer, not an owner"]]
for i, (m, r, why) in enumerate(res_n[:4], 1):
    check(f"N{i} {why}: {m and m['holder']} - role not stated in the quote (the reader's {r} is not kept)"
          + (f" [52e: rewritten on purpose - the reader's {r} kept under its new name, {TM.ROLE_ALIASES[r]}]" if r in TM.ROLE_ALIASES else ""),
          m is not None and m["role"] is None and m["role_model"] == TM.ROLE_ALIASES.get(r, r) and m["role_check"] == "not_stated")
m, r, _ = res_n[4]
check("N5 « le revend à X »: X is the buyer, not the owner the reader said", m is not None and m["role"] == "buyer" and m["role_check"] == "corrected")
m, a = link("P3", "Friedrich Welz", "owner",
            "Le tableau est acheté 4 500 RM à Rudolf Holzapfel, de Paris, le 15 octobre 1941, par Friedrich Welz (numéro 406) (1) ; celui-ci le revend à "
            "la Landesgalerie de Salzbourg (inv. 406) ; il est transporté dans la villa de Friedrich Welz à Sankt Gilgen en 1943 (2)", "en 1943")
m_b, a_b = link("P3", "Friedrich Welz", "owner",
                "Le tableau est acheté 4 500 RM à Rudolf Holzapfel, de Paris, le 15 octobre 1941, par Friedrich Welz (numéro 406) (1) ; celui-ci le revend à "
                "la Landesgalerie de Salzbourg (inv. 406) ; il est transporté dans la villa de Friedrich Welz à Sankt Gilgen en 1943 (2)", "le 15 octobre 1941")
check("N6 one quote, two events for one holder: the link's date picks the clause - 1943, Welz's villa (location); 15 October 1941, Welz bought",
      m["role"] == "location" and m_b["role"] == "buyer")
check("N7 never a role the quote does not support: across every case above, a role kept is one the quote's own cue gives",
      all(x[0]["role"] is None or x[0]["role_cue"] for x in res_c + res_n) and all(g[0]["role_cue"] for g in got))

# ---------------------------------------------------------------- S  the counts, the lines, the leads, the written form
ans = {"links": [{"holder": h, "role": r, "date": d, "how": hw, "source": "S1", "quote": q} for _, h, r, q, d, hw, _ in J[1:4]]
       + [{"holder": "Rudolf Holzapfel", "role": "seller", "date": "le 15 octobre 1941", "source": "S1",
           "quote": "Le tableau est acheté 4 500 RM à Rudolf Holzapfel, de Paris, le 15 octobre 1941"},
          {"holder": "musée du Louvre", "role": "owner", "date": None, "source": "S1",
           "quote": "Le tableau est actuellement conservé au département des peintures du musée du Louvre."}], "names": [], "suggestions": []}


def reader(msg, tools):
    return json.dumps(ans, ensure_ascii=False), {"input_tokens": 100, "output_tokens": 50}, "gateway", "model:gpt-5.4"


notice = dict(SET["P3"]["record"])
base = T.assess(dict(notice), None, consult=lambda q, title=None: {"candidates": [], "consulted": [{"source": "joconde", "status": "ok", "at": "t"}]},
                best_match=lambda *a, **k: None, fetch=lambda c: None)
p = TM.add_reading(notice, base, [], consult=lambda q, title=None: {"candidates": [], "consulted": [{"source": "joconde", "status": "ok", "at": "t"}]},
                   best_match=lambda *a, **k: None, fetch=lambda c: None, reader=reader)
rs = p.get("roles") or {}
check("S1 the payload counts the roles: 5 links checked, 3 corrected (location, recovery, MNR attribution), 1 kept (the seller), 1 not stated "
      "(« conservé au »)", p.get("model_status") == "read" and rs == {"checked": 5, "corrected": 3, "not_stated": 1, "kept": 1})
check("S2 the note says it in both languages", "Roles checked against each quote: 5 link(s); 3 role(s) set to what the quote says; 1 role(s) not stated in the quote."
      in p["note"]["en"] and "Rôles vérifiés sur chaque citation : 5 maillon(s)" in p["note"]["fr"])
check("S3 each link keeps the reader's role and the quote's cue beside the role it shows (for the researcher and the judge)",
      all({"role", "role_model", "role_cue", "role_check"} <= set(x) for x in p["model_links"]))
check("S4 a name whose role the check left unstated is still a lead (a search is not a claim: the reader's role decides it)",
      TM.lead_names([{"holder": "Paul Martin", "role": None, "role_model": "owner", "from": 1952, "to": 1952}], [], set()) == ["Paul Martin"]
      and TM.lead_names([{"holder": "Paul Martin", "role": None, "role_model": None, "from": 1952, "to": 1952}], [], set()) == [])
st = TM.standard_text({"title": "T", "inventory": "R"}, None, [res_c[4][0], res_c[3][0], res_c[11][0]])
check("S5 the written form puts a holder in parentheses where the quote names a dealer (« au marchand Aloys Miedl »), whatever its part in "
      "the sale; not Wendland or Hofer, whose quotes say they sold and bought", "(Aloys Miedl)" in st["en"] and "(Hans Wendland" not in st["en"]
      and "(Walter Andreas Hofer" not in st["en"] and "Drafted by Trace v1.2" in st["en"] and "Rédigé par Trace v1.2" in st["fr"])

import host                          # noqa: E402
check("S6 the agent host v0.8.4 leads (Trace v1.2); its v0.8.3 line kept [46b: rewritten on purpose - v0.8.4, or a later host that keeps its v0.8.4 line]",
      (host.HOST_VERSION.startswith("host-v0.8.4-2026-10-22") or (host.HOST_VERSION.startswith("host-v0.") and '# v0.8.4 line kept: HOST_VERSION = "host-v0.8.4-2026-10-22"' in open(host.__file__, encoding="utf-8").read()))
      and '# v0.8.3 line kept: HOST_VERSION = "host-v0.8.3-2026-10-21"' in open(host.__file__, encoding="utf-8").read())
src = open(host.__file__, encoding="utf-8").read()
check("S7 the host prints a ROLES line after Trace's reading line: links checked, roles corrected, roles not stated",
      "Trace   ROLES   {ref}  links checked {rs.get('checked', 0)} · roles corrected {rs.get('corrected', 0)} · " in src
      and "roles not stated {rs.get('not_stated', 0)}" in src)

import tempfile, shutil              # noqa: E402
import trace_eval as te              # noqa: E402
tmp = tempfile.mkdtemp(prefix="trace_roles_test_")
try:
    out = os.path.join(tmp, "trace_eval-offline-model.json")
    argv = sys.argv
    sys.argv = ["trace_eval.py", "--offline", "--model", "--out", out]
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = te.main()
    sys.argv = argv
    text = buf.getvalue()
    doc = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
finally:
    shutil.rmtree(tmp, ignore_errors=True)
mr = (doc.get("summary") or {}).get("model") or {}
check("S8 trace_eval v1.3 (--offline --model, the recorded answers) prints the ROLES line, and its counts are the links' own "
      "[52d: rewritten on purpose - trace_eval v1.4 (the READING line counts holder_article_dropped), its v1.3 line kept] "
      "[52e: rewritten on purpose - trace_eval v1.5 (the SIDES line), its v1.4 line kept; the two ways of counting now in brackets, so the "
      "version and the lines are checked too]",
      rc == 0 and te.VERSION.startswith("trace-eval-v1.5-") and '# v1.4 line kept: VERSION = "trace-eval-v1.4-2026-10-22"' in open(te.__file__, encoding="utf-8").read()
      and '# v1.3 line kept: VERSION = "trace-eval-v1.3-2026-10-22"' in open(te.__file__, encoding="utf-8").read()
      and "  ROLES links checked " in text and "  SIDES received_on_deposit " in text
      and ((mr.get("roles") or {}).get("checked") == sum(len((r.get("payload") or {}).get("model_links") or []) for r in doc.get("rows") or []
                                                        if isinstance(r, dict)) or (mr.get("roles") or {}).get("checked") == sum(
          int((r.get("roles") or {}).get("checked") or 0) for r in doc.get("rows") or [] if isinstance(r, dict))))
check("S9 the F-16 never-fails still hold on the recorded answers with the role check: invented 0, flagged 4 of 4, false flags 0 of 1",
      (doc.get("summary") or {}).get("flagged_where_applies") == "4 of 4" and (doc.get("summary") or {}).get("false_flags") == "0 of 1"
      and mr.get("invented") == 0)


# ---------------------------------------------------------------- E  52e: which side of a deposit and a restitution (INPUTS.md, 22 Oct 17:03)
# The judge of 22 Oct 17:00 (judge-trace v1.1, Trace v1.2.1 with gpt-5.4): 26 of 29 links supported, 89.6 %; the three not supported were
# roles - « deposit » given to the institution that received the work (read by the judge as the depositor), twice, and a party named by
# « restitué par » left with no role. Trace v1.2.2: each side its own role, from the quote's own words.
import hashlib                       # noqa: E402
E1 = [("P2", "Führerbau", "deposit", "puis déposé par Heinrich Hoffmann, Munich, au Führerbau lors de la débâcle allemande", None,
       "received_on_deposit", "déposé … au"),
      ("P4", "République Fédérale d'Allemagne", None, "Le tableau est restitué par la République Fédérale d'Allemagne en 1994", "en 1994",
       "returned", "restitué par"),
      ("P5", "musée de Vendôme", "deposit", "Fonds National d'Art Contemporain (PFH-388) avec dépôt en 1872 au musée de Vendôme", "en 1872",
       "received_on_deposit", "dépôt … au")]
got_e = [(link(sid, h, r, q, d), r, want, cue) for sid, h, r, q, d, want, cue in E1]
check("E1 INPUTS.md's three links take the role INPUTS.md expects, from the quote's own words: Führerbau received_on_deposit (« déposé … au »), "
      "the République Fédérale d'Allemagne returned (« restitué par »), the musée de Vendôme received_on_deposit (« dépôt … au »); none dropped",
      all(m is not None and a["dropped"] == 0 and m["role"] == want and m["role_cue"] == cue for (m, a), r, want, cue in got_e))
check("E2 the reader's roles of 17:00: its « deposit » reads as received_on_deposit and is kept (Führerbau, the musée de Vendôme); the "
      "République Fédérale d'Allemagne, which had no role, gets returned (counted as corrected)",
      [m["role_model"] for (m, _), *_ in got_e] == ["received_on_deposit", None, "received_on_deposit"]
      and [m["role_check"] for (m, _), *_ in got_e] == ["kept", "corrected", "kept"])
m, a = link("P2", "Heinrich Hoffmann", "deposit", E1[0][3])
check("E3 the depositor case 1 names, Heinrich Hoffmann, deposited the work (« déposé par »): one quote, each holder its own side",
      m is not None and m["role"] == "deposited" and m["role_cue"] == "déposé par" and m["role_check"] == "corrected")
X2 = ["Le tableau est déposé au musée de Lyon en 1950", "Le tableau est déposé par Jean Martin au musée de Lyon en 1950",
      "Il est restitué à la famille Lévy en 1950", "Le tableau est restitué par la République Fédérale d'Allemagne en 1994",
      "deposited with the Lyon Museum in 1950", "deposited by John Smith in 1950", "returned by the Federal Republic of Germany in 1994",
      "returned to the Lévy family in 1950", "Heinrich Hoffmann le dépose au Führerbau en 1945",
      "En 1994 la République Fédérale d'Allemagne le restitue à la famille Lévy", "Dépôt du musée du Louvre en 1937"]
TEXTS["X2"] = {"text": " ; ".join(X2), "cite": {"kind": "museum_record", "ref": "X2", "field": "history"}, "found_in": "record", "lead": None}
E4 = [  # (holder, the reader's role, quote, date, the quote's role, what the case is)
    ("musée de Lyon", "deposited", X2[0], "en 1950", "received_on_deposit", "the one that received a deposit given as the depositor"),
    ("Jean Martin", "received_on_deposit", X2[1], "en 1950", "deposited", "the depositor given as the one that received it"),
    ("musée de Lyon", "deposited", X2[1], "en 1950", "received_on_deposit", "the same quote, the other side"),
    ("famille Lévy", "returned", X2[2], "en 1950", "received_back", "the owner who got the work back given as the one that returned it"),
    ("République Fédérale d'Allemagne", "received_back", X2[3], "en 1994", "returned", "the one that returned the work given as the one that got it back"),
    ("Lyon Museum", "deposited", X2[4], "in 1950", "received_on_deposit", "English: deposited with X"),
    ("John Smith", "received_on_deposit", X2[5], "in 1950", "deposited", "English: deposited by X"),
    ("Federal Republic of Germany", "received_back", X2[6], "in 1994", "returned", "English: returned by X"),
    ("Lévy family", "returned", X2[7], "in 1950", "received_back", "English: returned to X"),
    ("Heinrich Hoffmann", "received_on_deposit", X2[8], "en 1945", "deposited", "« X le dépose au Y »: X deposited"),
    ("Führerbau", "deposited", X2[8], "en 1945", "received_on_deposit", "« X le dépose au Y »: Y received it on deposit"),
    ("République Fédérale d'Allemagne", "received_back", X2[9], "En 1994", "returned", "« X le restitue à Y »: X returned"),
    ("famille Lévy", "returned", X2[9], "En 1994", "received_back", "« X le restitue à Y »: Y received it back"),
    ("musée de Lyon", "received_on_deposit", X2[0], "en 1950", "received_on_deposit", "a deposit received left alone"),
    ("famille Lévy", "received_back", X2[2], "en 1950", "received_back", "received back left alone"),
    ("République Fédérale d'Allemagne", "returned", X2[3], "en 1994", "returned", "returned left alone")]
res_e = [(link("X2", h, r, q, d)[0], r, want, what) for h, r, q, d, want, what in E4]
for i, (m, r, want, what) in enumerate(res_e, 1):
    check(f"E4.{i} {what}: {m and m['holder']} -> {want}" + (" (left alone)" if r == want else f" (read as {r})"),
          m is not None and m["role"] == want and m["role_check"] == ("kept" if r == want else "corrected"))
m, a = link("X2", "musée du Louvre", "deposited", X2[10], "en 1937")
check("E5 never a side the quote does not say: « Dépôt du musée du Louvre » names no side for the Louvre - role not stated in the quote "
      "(the reader's deposited is not kept); « confiées par X » still no role (N3)",
      m is not None and m["role"] is None and m["role_model"] == "deposited" and m["role_check"] == "not_stated")
check("E6 the prompt v1.2.2: each side defined in one line in plain words, the two sides said, and INPUTS.md's three cases as the examples, "
      "each quote as the source writes it",
      TM.ROLE_LINES["received_on_deposit"].startswith("received the work on deposit") and TM.ROLE_LINES["deposited"].startswith("deposited the work")
      and TM.ROLE_LINES["returned"].startswith("returned the work") and TM.ROLE_LINES["received_back"].startswith("received the work back")
      and "custody, not as its owner" in TM.ROLE_LINES["received_on_deposit"] and "held the work until then" in TM.ROLE_LINES["returned"]
      and "A deposit and a restitution each have two sides: give the holder its own side." in TM.INSTRUCTIONS
      and all(q in TM.INSTRUCTIONS for _, _, _, q, *_ in E1)
      and all(x in TM.INSTRUCTIONS for x in ("Führerbau: received_on_deposit", "Heinrich Hoffmann: deposited", "musée de Vendôme: received_on_deposit",
                                              "République Fédérale d'Allemagne: returned")))
check("E7 the old names map onto the new ones: deposit -> received_on_deposit, restitution -> returned (custody, depositary -> "
      "received_on_deposit; depositor -> deposited; received back, returned to -> received_back); « deposited » and « returned » are roles now, "
      "not aliases; every alias names a role of the list",
      TM.ROLE_ALIASES["deposit"] == "received_on_deposit" and TM.ROLE_ALIASES["restitution"] == "returned"
      and TM.ROLE_ALIASES["custody"] == TM.ROLE_ALIASES["depositary"] == "received_on_deposit" and TM.ROLE_ALIASES["depositor"] == "deposited"
      and TM.ROLE_ALIASES["received back"] == TM.ROLE_ALIASES["returned to"] == "received_back"
      and "deposited" not in TM.ROLE_ALIASES and "returned" not in TM.ROLE_ALIASES and set(TM.ROLE_ALIASES.values()) <= set(TM.ROLES))
_doc_e = {"runner": "trace-eval-v1.5-2026-10-22", "_file": "trace_eval-live-model-test.json",
          "rows": [{"id": "P2", "source_ref": "MNR00566", "payload": {"model_links": [
              {"holder": "Führerbau", "role": "received_on_deposit", "date": None, "place": None, "how": "déposé par", "quote": E1[0][3]},
              {"holder": "Heinrich Hoffmann", "role": "deposited", "date": None, "place": "Munich", "how": "déposé par", "quote": E1[0][3]}]}},
                   {"id": "P4", "source_ref": "MNR01006", "payload": {"model_links": [
              {"holder": "République Fédérale d'Allemagne", "role": "returned", "date": "en 1994", "place": None, "how": "est restitué par", "quote": E1[1][3]},
              {"holder": "Félix Fénéon", "role": "owner", "date": None, "place": "Paris", "how": "appartient", "quote": "puis appartient à Félix Fénéon, Paris"}]}}]}
_items_e = jt.items_of([_doc_e])
_v11_e = jt.SYSTEM.replace(", received_on_deposit, deposited, returned, received_back; or null", "; or null", 1)
for _r in ("received_on_deposit", "deposited", "returned", "received_back"):
    _v11_e = _v11_e.replace(f"; {_r}: {TM.ROLE_LINES[_r]}", "", 1)
check("E8 the judge v1.2 (brief 52f): its instructions are v1.1's with Trace's four sides and their lines added - less those, v1.1's text "
      "byte for byte; the whole, byte for byte, until Trace's lines change - its failure modes and its control links built as before (one "
      "where a chain allows it: P4's; P2's two holders share one quote), then the two side controls in a call of their own; it reads the new "
      "names as Trace writes them - each link's role goes into its input unchanged [52f: rewritten on purpose - 52e's E8 pinned judge-trace "
      "v1.1: its prompt's md5 8b79421c..., no received_on_deposit in it, controls [0, 1]]",
      jt.VERSION.startswith("judge-trace-v1.2-") and hashlib.md5(_v11_e.encode("utf-8")).hexdigest() == "8b79421c94613f60f9795703a1b11568"
      and hashlib.md5(jt.SYSTEM.encode("utf-8")).hexdigest() == "d003c0bfd9322bbae489fa510877e489"
      and sorted(jt.FAILURE_MODES) == ["how_misread", "merged_events", "not_a_holder", "other", "wrong_date", "wrong_place", "wrong_role"]
      and "received_on_deposit: " + TM.ROLE_LINES["received_on_deposit"] in jt.SYSTEM
      and [l["role"] for it in _items_e for l in it["links"] if not l["control"]] == ["received_on_deposit", "deposited", "returned", "owner"]
      and [sum(1 for l in it["links"] if l["control"]) for it in _items_e] == [0, 1, 2] and _items_e[-1]["id"] == "sides")
check("E9 the page names each side in French and in English (four labels, all different); the two old labels stay for the results stored "
      "before Trace v1.2.2",
      all(i18n.t(l, f"trm.role.{r}") != f"trm.role.{r}" for r in ("received_on_deposit", "deposited", "returned", "received_back") for l in ("fr", "en"))
      and len({i18n.t("fr", f"trm.role.{r}") for r in ("received_on_deposit", "deposited", "returned", "received_back")}) == 4
      and len({i18n.t("en", f"trm.role.{r}") for r in ("received_on_deposit", "deposited", "returned", "received_back")}) == 4
      and i18n.t("en", "trm.role.received_on_deposit") == "received the work on deposit (custody, not ownership)"
      and i18n.t("fr", "trm.role.returned") == "a restitué l'œuvre (la détenait jusque-là)"
      and i18n.t("fr", "trm.role.deposit") == "dépôt" and i18n.t("en", "trm.role.restitution") == "restitution")
# trace_eval v1.5 on the provenance set, offline, the model's answers stood in by INPUTS.md's links (and the depositor case 1 names)
_ans_e = {}
for pid, picks in (("P2", [("Führerbau", "deposit", None), ("Heinrich Hoffmann", None, None)]), ("P4", [("République Fédérale d'Allemagne", None, "en 1994")]),
                   ("P5", [("musée de Vendôme", "deposit", "en 1872")])):
    rec = SET[pid]["record"]
    tx, _ = TM.texts_for(rec, {}, [])
    q = [x for x in E1 if x[0] == pid][0][3]
    sid = [k for k, v in tx.items() if q in v["text"]][0]
    _ans_e[rec["ref"]] = [json.dumps({"links": [{"holder": h, "role": r, "date": d, "source": sid, "quote": q} for h, r, d in picks],
                                      "names": [], "suggestions": []}, ensure_ascii=False)]
_tmp_e = tempfile.mkdtemp(prefix="trace_52e_")
try:
    _ap = os.path.join(_tmp_e, "answers.json"); _op = os.path.join(_tmp_e, "trace_eval-offline-model.json")
    with open(_ap, "w", encoding="utf-8") as f_:
        json.dump({"about": "52e: INPUTS.md's links as the model gave them on 22 Oct 17:00", "kind": "a test's answers", "answers": _ans_e}, f_, ensure_ascii=False)
    _argv, _buf = sys.argv, io.StringIO()
    sys.argv = ["trace_eval.py", "--offline", "--model", "--answers", _ap, "--out", _op]
    with contextlib.redirect_stdout(_buf):
        _rc_e = te.main()
    sys.argv = _argv
    _txt_e = _buf.getvalue()
    _de = json.load(open(_op, encoding="utf-8")) if os.path.exists(_op) else {}
finally:
    shutil.rmtree(_tmp_e, ignore_errors=True)
_me = (_de.get("summary") or {}).get("model") or {}
_sides_e = [ln.strip() for ln in _txt_e.splitlines() if ln.startswith("      side: ")]
check("E10 trace_eval v1.5, offline, INPUTS.md's links replayed through the new rule: a side line for each (Führerbau and the musée de Vendôme "
      "received_on_deposit, Heinrich Hoffmann deposited, the République Fédérale d'Allemagne returned), the SIDES line counts them; invented 0",
      _rc_e == 0 and te.SIDE_ROLES == ("received_on_deposit", "deposited", "returned", "received_back") and set(te.SIDE_ROLES) <= set(TM.ROLES)
      and sorted(_sides_e) == sorted(["side: Führerbau - received_on_deposit (déposé … au)", "side: Heinrich Hoffmann - deposited (déposé par)",
                                      "side: République Fédérale d'Allemagne - returned (restitué par)", "side: musée de Vendôme - received_on_deposit (dépôt … au)"])
      and "  SIDES received_on_deposit 2 · deposited 1 · returned 1 · received_back 0 " in _txt_e
      and _me.get("sides") == {"received_on_deposit": 2, "deposited": 1, "returned": 1, "received_back": 0} and _me.get("invented") == 0)

print(f"\n{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
