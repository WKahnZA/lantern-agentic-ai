"""Offline checks for trace_v0.py (no network, no model). Run: python src\\agents\\tests\\test_trace.py"""
import os, sys, datetime
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import trace_v0 as T

ok = fail = 0
def check(name, cond):
    global ok, fail
    ok += cond; fail += (not cond); print(("ok   " if cond else "FAIL ") + name)

FIXTURE = {"ref": "SYN-0003", "title": "Portrait de femme au châle bleu", "author": "Attribué à VALCOURT Étienne de (fictional painter, 1665–1741)", "date": "vers 1710",
           "history": "Collection Rosenval (fictional), Paris, jusqu'en 1938 ; [aucune trace 1938–1946] ; galerie Dumont (fictional), Paris, 1947 ; achat par l'État, 1952"}
NAT = {"ref": "M9", "holder": "musée X", "citation": {"ref": "M9", "url": "https://www.pop.culture.gouv.fr/notice/joconde/M9", "licence": "Licence Ouverte 2.0"},
       "record": {"title": "Portrait de femme au châle bleu", "author": "VALCOURT Étienne de", "history": "Collection Rosenval, Paris, jusqu'en 1938 ; vente Drouot, 1947"}}

def consult_ok(q): return {"candidates": [{"ref": "M9", "title": "Portrait de femme au châle bleu", "author": "VALCOURT Étienne de", "source": "joconde"}], "consulted": [{"source": "joconde", "status": "ok", "at": "t"}]}
def consult_down(q): return {"candidates": [], "consulted": [{"source": "joconde", "status": "unavailable", "at": "t", "error": "HTTP 503"}]}
def consult_none(q): return {"candidates": [{"ref": "M1", "title": "Portrait d'homme", "author": "AUTRE", "source": "joconde"}], "consulted": [{"source": "joconde", "status": "ok", "at": "t"}]}
def bm(title, author, cands):
    return next((c for c in cands if c["title"] == title), None)
def fetch_ok(c): return NAT

p = T.assess(FIXTURE, None, consult=consult_ok, best_match=bm, fetch=fetch_ok)
check("chain: one link per passage of the museum's history, in year order, each with its source sentence and 'assuré'", len([l for l in p["chain"] if l["source"]["kind"] == "museum_record"]) == 4 and p["chain"][0]["text"].startswith("Collection Rosenval") and all(l["text"] for l in p["chain"]) and p["chain"][0]["grade"] == "assuré")
check("gap note '[aucune trace 1938–1946]' is a link graded 'incomplet', and the 1933-1945 window is flagged", any(l["kind"] == "gap_note" and l["grade"] == "incomplet" for l in p["chain"]) and "1933-1945" in p["note"]["en"])
check("the national record adds only passages the museum's text does not have, as 'probable' with the citation", [l for l in p["chain"] if l["source"]["kind"] == "national_catalogue"] and all(l["grade"] == "probable" and l["source"]["url"].endswith("/M9") for l in p["chain"] if l["source"]["kind"] == "national_catalogue") and sum(1 for l in p["chain"] if l["text"].lower().startswith("collection rosenval")) == 1)
check("grade is the weakest link: a gap -> 'incomplet'; external status ok; national match recorded", p["grade"] == "incomplet" and p["external_status"] == "ok" and p["national_match"]["ref"] == "M9" and p["needs_human"] is True)
check("the making-to-first-owner gap is counted (vers 1710 -> 1938)", p["gaps"] and p["gaps"][0].get("note") == "between the making and the first known owner" and p["gaps"][0]["from"] == 1710)
q = T.assess(FIXTURE, None, consult=consult_down, best_match=bm, fetch=fetch_ok)
check("unavailable source: chain still delivered from the museum's text, marked unverified externally, status 'unavailable', never 'no record'", len(q["chain"]) == 4 and q["unverified_externally"] is True and q["external_status"] == "unavailable" and "not consulted this time" in q["note"]["en"] and "No record" not in q["note"]["en"])
r = T.assess(FIXTURE, "a woman in a blue shawl", consult=consult_none, best_match=bm, fetch=fetch_ok)
check("no matching record: a near miss is not used; the note says no record, the chain rests on the museum's files; the picture went into the query", r["national_match"] is None and "No record of this object" in r["note"]["en"] and r["image_used"] is True and "blue shawl" in r["query"])
clean = T.assess({"title": "Lion au serpent", "author": "BARYE Antoine-Louis", "date": "1835", "history": "Commande de l'Etat, 1835 ; dépôt au musée, 1902"}, None, consult=consult_none, best_match=bm, fetch=fetch_ok)
check("a clean chain with a 67-year gap between dated links -> gap listed, grade incomplet; no watch", clean["gaps"] and clean["gaps"][0]["years"] == 67 and clean["grade"] == "incomplet" and clean["watch"] == [])
tight = T.assess({"title": "X", "author": "Y", "date": "1900", "history": "Achat par le musée, 1902 ; exposé 1910"}, None, consult=consult_none, best_match=bm, fetch=fetch_ok)
check("no gap wider than 25 years and the source ok -> grade 'assuré'", tight["grade"] == "assuré" and tight["gaps"] == [])
w = T.assess({"title": "X", "author": "Y", "history": "Saisie en 1941 ; MNR 1950 ; dépôt 1952"}, None, consult=consult_none, best_match=bm, fetch=fetch_ok)
check("watch terms (saisie, MNR) collected and the person-must-read note set", "saisie" in w["watch"] and "mnr" in w["watch"] and "A gap, a watch term or a date touches 1933-1945" in w["note"]["en"])   # [v0.4: rewritten on purpose - a date counts too]
now = datetime.datetime(2026, 10, 5, 14, 2, tzinfo=datetime.timezone.utc)
d1 = T.deferral(1, "national catalogue", "HTTP 503", "1h,24h,24h", now); d2 = T.deferral(2, "national catalogue", "HTTP 503", "1h,24h,24h", now); d4 = T.deferral(4, "national catalogue", "HTTP 503", "1h,24h,24h", now)
check("deferrals follow the schedule 1 h, 24 h, 24 h; the fourth is final with the 'try again' wording", d1["retry_after"] == "2026-10-05T15:02:00Z" and d2["retry_after"] == "2026-10-06T14:02:00Z" and d1["final"] is False and d4["final"] is True and d4["retry_after"] is None and "try the research again" in d4["note"]["en"])
demo = T.deferral(1, "national catalogue", "x", "1m,2m,5m", now)
check("the demonstration schedule (1m,2m,5m) is a setting", demo["retry_after"] == "2026-10-05T14:03:00Z")
check("no link without a source sentence: every link carries text and a source", all(l["text"] and l["source"] for l in p["chain"] + q["chain"] + clean["chain"]))
# ---- v0.4 (20 Oct 2026, F-16 live: MNR01006 missed, M0277000411 a false flag)
p4 = T.assess({"title": "Ruines à Grandcamp", "author": "SEURAT Georges", "date": "1885 (vers)", "inventory": "MNR 1006",
               "history": "Le tableau figure dans l'atelier de Seurat à la mort du peintre en 1891. Il figure à la vente Fénéon, Paris, Hôtel Drouot, le 4 décembre 1941, et est adjugé à Martin Fabiani. Il est revendu peu après l'achat."},
              None, consult=consult_none, best_match=bm, fetch=fetch_ok)
check("v0.4 a passage dated in 1933-1945 is flagged even with no watch word and no gap (the Fénéon sale, Drouot, 1941)",
      "daté 1941 (1933-1945)" in p4["watch"] and "A gap, a watch term or a date touches 1933-1945" in p4["note"]["en"])
check("v0.4 an inventory of the recovered-works series is a 1933-1945 question by definition (MNR 1006; OAR, RFR too)",
      "inventaire MNR" in p4["watch"] and "inventaire OAR" in T.assess({"title": "X", "author": "Y", "inventory": "OAR 145", "history": "Sans date connue"}, None, consult=consult_none, best_match=bm, fetch=fetch_ok)["watch"])
p5 = T.assess({"title": "La Joconde", "author": "ALEXANDRE Léon", "date": "1871", "inventory": "2008.5.1 ; 742 ; D 1872.5.1 ; PFH-388",
               "history": "Copie partielle, commandée par l'Etat, d'après l'original du Louvre (Inv 779)",
               "former_owners": "Fonds National d'Art Contemporain (PFH-388) avec dépôt en 1872 au musée de Vendôme", "acquisition": "2008"},
              None, consult=consult_none, best_match=bm, fetch=fetch_ok)
check("v0.4 a holding in deposit is continuous custody, not a gap: deposited 1872, next change 2008 - no gap touches 1933-1945, no flag",
      not any(g.get("touches_1933_1945") for g in p5["gaps"]) and p5["watch"] == [] and "touches 1933-1945" not in p5["note"]["en"])
check("v0.4 a gap after a link that is not a deposit is still a gap (Commande 1835 -> dépôt 1902: 67 years)", clean["gaps"] and clean["gaps"][0]["years"] == 67)

print(f"\n{ok} ok, {fail} failed"); sys.exit(1 if fail else 0)
