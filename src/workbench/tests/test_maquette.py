"""Offline tests of Maquette v0 (src/workbench/app/maquette.py) - loan feasibility and groupings over the read model; no Azure, no model.
Run from the repo root:  python src\\workbench\\tests\\test_maquette.py
The fixture is the design note's shortlist: Dutch landscape prints for a loan to a partner in the region - one incomplete provenance,
one deposit, one contested, one on loan, one in copyright, one work on paper, and "condition unknown" on every row."""
import os, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__)); APP = os.path.join(os.path.dirname(HERE), "app")
sys.path.insert(0, APP)
import maquette as M   # noqa: E402
# G-36 (16 Oct 2026): the fictional tariff the checks are written against, whatever the machine holds - the museum's real
# app/data/loan-tariff.json, where it exists, replaces it in the app and turned 3 checks red.
M.TARIFF_FILE = os.path.join(HERE, "no-such-dir", "loan-tariff.json")

TODAY = datetime.date(2026, 10, 7)
PD = {"rights_status": "PUBLIC_DOMAIN", "exhibition_code": "EXHIBIT_FREE", "metadata_licence_code": "TEXT_PUBLISHABLE"}


def rec(ref, title, author="Berchem, Nicolaes (1620-1683)", date="1650", domain="arts graphiques", technique="eau-forte", school="Pays-Bas", description="Paysage pastoral avec vaches et bergers", status="PUBLISHED", rights=PD, **kw):
    r = {"objectId": ref, "status": status, "rights_decision": dict(rights) if rights else None,
         "record": {"title": title, "author": author, "date": date, "domain": domain, "technique": technique, "school": school, "description": description}}
    r.update(kw); return r


RECS = [
    rec("P1", "Paysage avec vaches", description="Paysage pastoral hollandais, vaches au bord d'une rivière"),
    rec("P2", "Le berger et son troupeau", provenance={"grade": "incomplet", "touches_1933_1945": False}),
    rec("P3", "Paysage italien", rights={"rights_status": "BLOCKED_DEPOT", "exhibition_code": "EXHIBIT_NEEDS_DEPOSITOR"}),
    rec("P4", "Vue de Haarlem", provenance={"grade": "complet", "touches_1933_1945": True}),
    rec("P5", "Troupeau au gué", provenance_reviewed={"outcome": "flagged"}),
    rec("P6", "Paysage au moulin", domain="peinture", technique="huile sur toile", collection={"collection_status": "ON_LOAN", "until": "2027-02-14"}),
    rec("P7", "Composition pastorale", author="Martin, Paul (1920-1990)", date="1950", rights={"rights_status": "IN_COPYRIGHT", "exhibition_code": "EXHIBIT_NEEDS_RIGHTS_HOLDER"}),
    rec("P8", "Paysage hollandais", status="IMPORTED", rights=None),
    rec("P9", "Portrait d'homme", author="Anonyme", domain="peinture", technique="huile sur bois", school="France", description="Portrait en buste, fond sombre"),
    rec("P10", "Paysage avec bergers", domain="peinture", technique="huile sur toile", provenance_watch=["saisie"]),
    {"objectId": "INFO-0001", "status": "PUBLISHED", "record": {"record_type": "info", "title": "Horaires", "description": "paysage"}},
]


def main():
    checks = []
    def check(name, ok, detail=""):
        checks.append((name, ok)); print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))

    f = M.feasibility(RECS[0], "eu", TODAY)
    check("a published, public-domain print to an EU partner: CONDITIONAL for exposure limits (work on paper) + condition unknown; never GO without a condition report in the demo",
          f["flag"] == "CONDITIONAL" and [r["code"] for r in f["reasons"]] == ["exposure", "condition_unknown"], [r["code"] for r in f["reasons"]])
    f = M.feasibility(rec("X1", "Vase", domain="céramique", technique="terre cuite"), "eu", TODAY)
    check("a published, public-domain ceramic to an EU partner: GO (only the condition note)", f["flag"] == "GO" and [r["code"] for r in f["reasons"]] == ["condition_unknown"])
    check("outside the EU adds the export-formalities flag", "export" in [r["code"] for r in M.feasibility(rec("X1", "Vase", domain="céramique", technique="terre cuite"), "Abu Dhabi", TODAY)["reasons"]])
    check("EU names in French or English are recognised as inside", not M.outside_eu("Allemagne") and not M.outside_eu("Netherlands") and not M.outside_eu("eu") and M.outside_eu("Qatar") and M.outside_eu("United States"))
    check("incomplete provenance -> CONDITIONAL with the grade named", M.feasibility(RECS[1], "eu", TODAY)["flag"] == "CONDITIONAL" and "provenance_incomplete" in [r["code"] for r in M.feasibility(RECS[1], "eu", TODAY)["reasons"]])
    check("deposit -> CONDITIONAL, the depositor's consent", "deposit" in [r["code"] for r in M.feasibility(RECS[2], "eu", TODAY)["reasons"]])
    check("a 1933-1945 gap not yet read -> NO", M.feasibility(RECS[3], "eu", TODAY)["flag"] == "NO" and "provenance_1933_1945" in [r["code"] for r in M.feasibility(RECS[3], "eu", TODAY)["reasons"]])
    check("a 1933-1945 gap READ by a curator with no objection -> no longer NO", M.feasibility(dict(RECS[3], provenance_reviewed={"outcome": "read"}), "eu", TODAY)["flag"] != "NO")
    check("provenance flagged by a curator -> NO", M.feasibility(RECS[4], "eu", TODAY)["flag"] == "NO")
    f6 = M.feasibility(RECS[5], "eu", TODAY)
    check("on loan -> NO, the return date in the reason", f6["flag"] == "NO" and f6["reasons"][0]["code"] == "on_loan" and "2027-02-14" in f6["reasons"][0]["en"])
    check("in copyright -> CONDITIONAL, the rights holder's authorisation", "rights_holder" in [r["code"] for r in M.feasibility(RECS[6], "eu", TODAY)["reasons"]])
    check("not validated, no rights -> CONDITIONAL with both reasons", {"not_validated", "no_rights"} <= {r["code"] for r in M.feasibility(RECS[7], "eu", TODAY)["reasons"]})
    check("a watch term not yet read -> CONDITIONAL", "provenance_unread" in [r["code"] for r in M.feasibility(RECS[9], "eu", TODAY)["reasons"]])
    check("every answer carries both languages and the version", all(r["fr"] and r["en"] for r in f6["reasons"]) and f6["version"] == M.VERSION)
    # v0.2.3 (13 Oct 2026, rule v0.5.1): the musée Condé's « interdiction de prêt et de dépôt » - the donor's conditions forbid any loan
    ban = {"rights_status": "PUBLIC_DOMAIN", "exhibition_code": "EXHIBIT_PROHIBITED", "metadata_licence_code": "TEXT_PUBLISHABLE",
           "basis": {"author_death_year": 1572, "loan_prohibited": "Interdiction de prêt et de dépôt"}}
    fb = M.feasibility(rec("C1", "Portrait", domain="peinture", technique="huile sur bois", rights=ban), "eu", TODAY)
    check("a donor's loan ban (EXHIBIT_PROHIBITED) -> NO, « Prêt interdit (conditions du don) » / 'Loan forbidden (donor's conditions)' with the clause, never 'deposit'",
          fb["flag"] == "NO" and [r["code"] for r in fb["reasons"]] == ["loan_prohibited", "condition_unknown"] and fb["reasons"][0]["severity"] == "no"
          and fb["reasons"][0]["fr"] == "Prêt interdit (conditions du don) : « Interdiction de prêt et de dépôt »."
          and fb["reasons"][0]["en"] == "Loan forbidden (donor's conditions): « Interdiction de prêt et de dépôt ».", fb["reasons"])
    fb2 = M.feasibility(rec("C2", "Portrait", domain="peinture", technique="huile sur bois", rights={"rights_status": "IN_COPYRIGHT", "exhibition_code": "EXHIBIT_PROHIBITED"}), "eu", TODAY)
    check("the ban without its clause on the decision still says NO with the label alone",
          fb2["flag"] == "NO" and fb2["reasons"][0]["fr"] == "Prêt interdit (conditions du don)." and fb2["reasons"][0]["en"] == "Loan forbidden (donor's conditions).", fb2["reasons"][0])
    db = M.dossier([{"ref": "C1", "title": "Portrait", "feasibility": fb}], {"C1": rec("C1", "Portrait", domain="peinture", rights=ban)}, "eu", {"C1": "50000"})
    check("dossier: a work under a loan ban travels nothing, costs nothing and asks for no paperwork", db["travelling"] == 0 and db["rows"][0]["total"] == 0 and not db["rows"][0]["paperwork"])
    # v0.2.4 (13 Oct 2026, rule v0.5.2): the Lieu de dépôt is a place - the museum's own work placed elsewhere is recalled first; it needs no owner's agreement
    placed_pd = {"rights_status": "PUBLIC_DOMAIN", "exhibition_code": "EXHIBIT_FREE", "metadata_licence_code": "TEXT_PUBLISHABLE",
                 "basis": {"author_death_year": 1870, "placed_at": "chambre de commerce, Toulouse"}}
    fp = M.feasibility(rec("A1", "Paysage", domain="peinture", technique="huile sur toile", rights=placed_pd), "eu", TODAY)
    check("a work placed elsewhere (basis.placed_at, rule v0.5.2) -> CONDITIONAL: recalled first, the museum's own decision - not NO, not the owner's agreement",
          fp["flag"] == "CONDITIONAL" and [r["code"] for r in fp["reasons"]] == ["placed_elsewhere", "condition_unknown"] and fp["reasons"][0]["severity"] == "conditional"
          and fp["reasons"][0]["en"] == "Placed elsewhere (chambre de commerce, Toulouse): to be recalled before the loan — the museum's own decision, no owner's agreement."
          and fp["reasons"][0]["fr"] == "Œuvre placée hors les murs (chambre de commerce, Toulouse) : à rappeler avant le prêt — décision du musée seul, sans accord d'un propriétaire.",
          fp["reasons"])
    downing = {"rights_status": "IN_COPYRIGHT", "exhibition_code": "EXHIBIT_NEEDS_RIGHTS_HOLDER", "basis": {"author_death_year": 2007, "placed_at": "chambre de commerce, Toulouse"}}
    fd = M.feasibility(rec("A2", "Nuit blanche, temps bleu", author="Downing Joe (1925-2007)", domain="peinture", technique="huile sur toile", rights=downing), "eu", TODAY)
    check("00000071827 (Downing, in copyright, placed at the chamber of commerce) -> CONDITIONAL: the recall and the rights holder's authorisation, no 'deposit'",
          fd["flag"] == "CONDITIONAL" and {"placed_elsewhere", "rights_holder"} <= {r["code"] for r in fd["reasons"]} and "deposit" not in {r["code"] for r in fd["reasons"]}, fd["reasons"])
    brayer = {"rights_status": "IN_COPYRIGHT", "exhibition_code": "EXHIBIT_NEEDS_DEPOSITOR", "basis": {"author_death_year": 1990, "deposit": "Dépôt de l'Etat"}}
    fbr = M.feasibility(rec("B1", "Paysage de Provence", author="Brayer Yves (1907-1990)", domain="peinture", technique="huile sur toile", rights=brayer), "eu", TODAY)
    check("00000083429 (the State's work deposited here) -> CONDITIONAL on the owner's agreement ('deposit', in the rule's words), no recall",
          fbr["flag"] == "CONDITIONAL" and "deposit" in {r["code"] for r in fbr["reasons"]} and "placed_elsewhere" not in {r["code"] for r in fbr["reasons"]}
          and fbr["reasons"][0]["en"] == "Work received on deposit: the loan needs the owner's agreement (Heritage Code L. 451-9 ff.)."
          and fbr["reasons"][0]["fr"] == "Œuvre reçue en dépôt : le prêt suppose l'accord du propriétaire (Code du patrimoine L. 451-9 et s.).", fbr["reasons"])
    fpb = M.feasibility(rec("C3", "Portrait", domain="peinture", technique="huile sur bois", rights={**ban, "basis": {**ban["basis"], "placed_at": "hôtel de ville, Toulouse"}}), "eu", TODAY)
    check("a donor's loan ban stays NO, even on a work placed elsewhere", fpb["flag"] == "NO" and "loan_prohibited" in {r["code"] for r in fpb["reasons"]}, fpb["reasons"])
    dp = M.dossier([{"ref": "A1", "title": "Paysage", "feasibility": fp}], {"A1": rec("A1", "Paysage", domain="peinture", rights=placed_pd)}, "eu", {"A1": "50000"})
    check("dossier: a work placed elsewhere travels, and its paperwork asks for the recall first",
          dp["travelling"] == 1 and [p["code"] for p in dp["rows"][0]["paperwork"]][:1] == ["placed_elsewhere"]
          and dp["rows"][0]["paperwork"][0]["en"] == "Recall of the work from the institution where it is placed", dp["rows"][0]["paperwork"])
    check('(note)',
          M.VERSION.startswith("maquette-v0.4.0-2026-10-21") and '# v0.3.0 line kept: VERSION = "maquette-v0.3.0-2026-10-20"' in open(M.__file__, encoding="utf-8").read(), M.VERSION)

    rows = M.group("paysages hollandais, vaches et bergers, Berchem", RECS, k=12)
    refs = [r["ref"] for r in rows]
    check("groupings: the Dutch pastoral prints rank first, the French portrait and the information entry are out",
          refs[:3] == ["P1", "P2", "P10"] or (set(refs[:4]) >= {"P1", "P2", "P10"}) and "P9" not in refs and "INFO-0001" not in refs, refs)
    check("the object on loan is not grouped (it cannot be shown)", "P6" not in refs)
    check("each grouped object says why it belongs (author, words, school...)", all(r["why"] for r in rows) and any(k == "author" for k, _ in rows[0]["why"]))
    rows_p = M.group("paysage", RECS, k=12, period=(1600, 1700))
    check("a period filter keeps the 17th-century works only", all(1600 <= M.year_of(next(x for x in RECS if x["objectId"] == r["ref"])["record"]) <= 1700 for r in rows_p) and "P7" not in [r["ref"] for r in rows_p])
    rows_d = M.group("paysage", RECS, k=12, domain="peinture")
    check("a domain filter keeps paintings only", all(r["domain"] == "peinture" for r in rows_d) and rows_d)
    sl = M.shortlist("paysages hollandais, vaches et bergers", RECS, destination="Abu Dhabi", k=12, today=TODAY)
    s = M.summary(sl)
    check("the shortlist carries a feasibility per row and the summary counts GO / CONDITIONAL / NO", all("feasibility" in r for r in sl) and s["total"] == len(sl) and s["GO"] + s["CONDITIONAL"] + s["NO"] == s["total"] and s["NO"] >= 1)
    check("a custom score function (the vector search's plug-in point) replaces the facet scoring", M.group("x", RECS, k=2, score_fn=lambda t, r: (1.0, [("vector", "0.91")]))[0]["why"] == [("vector", "0.91")])
    # v0.2 (8 Oct 2026) - the dossier: paperwork from the conditions, money from the museum's tariff, never a valuation
    by_ref = {r["objectId"]: r for r in RECS}
    d = M.dossier(sl, by_ref, "Abu Dhabi", {sl[0]["ref"]: "120 000"} if sl else {})
    trav = [r for r in d["rows"] if r["travels"]]
    check("dossier: a work the assistant flagged NO travels nothing and costs nothing; the others carry fee, packing, condition report, a shared shipment and shared couriers",
          all(r["total"] == 0 and not r["paperwork"] for r in d["rows"] if not r["travels"]) and all(r["fee"] > 0 and r["packing"] > 0 and r["condition"] > 0 and r["transport"] > 0 and r["courier"] > 0 for r in trav))
    check("dossier: the shipment and the couriers are shared equally across the works that travel (outside the EU: the outside-EU prices)",
          d["zone"] == "outside_eu" and (not trav or abs(sum(r["transport"] for r in trav) - M.TARIFF["transport_per_shipment_eur"]["outside_eu"]) < 0.05 * len(trav)))
    check("dossier: the premium exists only where the curator typed a value - 120 000 at the museum's rate gives 180; the missing values are counted",
          (trav and trav[0]["value"] == 120000.0 and trav[0]["premium"] == 180.0) and all(r["premium"] is None for r in trav[1:]) and d["missing_values"] == max(0, len(trav) - 1))
    check("dossier: the paperwork follows the conditions - export outside the EU, the rights holder where in copyright, the depositor where deposited; condition report, facility report and loan agreement always",
          all("export" in [x["code"] for x in r["paperwork"]] and {"condition", "facility", "agreement"} <= {x["code"] for x in r["paperwork"]} for r in trav)
          and all(("rights_holder" in [x["code"] for x in r["paperwork"]]) == any(x["code"] == "rights_holder" for x in next(q for q in sl if q["ref"] == r["ref"])["feasibility"]["reasons"]) for r in trav))
    check("dossier: the totals add up and the tariff is named as fictional", abs(d["totals"]["total"] - sum(r["total"] for r in d["rows"])) < 0.01 and "fictional" in d["tariff_version"])
    check("category: painting · sculpture · paper · other from domain and technique",
          M.category({"domain": "peinture", "technique": "huile sur toile"}) == "painting" and M.category({"domain": "sculpture", "technique": "bronze"}) == "sculpture"
          and M.category({"domain": "arts graphiques", "technique": "gravure"}) == "paper" and M.category({"domain": "archéologie"}) == "other")
    # v0.2.1 (8 Oct, after the first live run of plan_candidates.py)
    def mk(ref, title, author, desc="", domain="peinture"):
        return {"objectId": ref, "status": "PUBLISHED", "rights_decision": {"rights_status": "PUBLIC_DOMAIN", "exhibition_code": "EXHIBIT_FREE"},
                "record": {"title": title, "author": author, "description": desc, "domain": domain, "date": "1850"}}
    live = [mk("D1", "Autoportrait", "DAURA Pierre (1896-1976)"), mk("D2", "Composition", "DAURA Pierre (1896-1976)"), mk("D3", "Fruits ; Nature morte", "DAURA Pierre (1896-1976)"),
            mk("L1", "Portrait de Pierre Gaxotte", "LIGEY Agnès;LIGEY Pierre"), mk("M1", "Surtout des chasses", "MASCRET Jean;BLONDEAU Pierre"), mk("M2", "Vase des chasses", "LELOY Jean;BARBIN Pierre"),
            mk("P1", "Paysage de Provence", "BRAYER Yves", "Collines et oliviers"), mk("P2", "Paysage avec vaches", "BOUQUET H", "Des vaches au pré sous un ciel bas"),
            mk("P3", "Dans les Abruzzes", "ACHENBACH Oswald", "Paysage de montagne"), mk("P4", "Pré à Bercenay", "CABAT Louis", "Un berger et son troupeau dans un paysage"),
            mk("T1", "Trophée d'armes", "GUIFARD Dominique", "nature morte"), mk("T2", "Trophée d'armes", "GUIFARD Dominique", "nature morte"), mk("T3", "Trophée d'armes", "GUIFARD Dominique", "nature morte"),
            mk("T4", "Trophée d'armes", "GUIFARD Dominique", "nature morte"), mk("T5", "Nature morte aux raisins", "BAVOUX Charles", "nature morte")]
    g = M.group("Pierre Daura", live, k=10)
    check("an artist typed by name: the three Daura works lead and no other 'Pierre' is in the list", [r["ref"] for r in g[:3]] == ["D1", "D2", "D3"] and not any(r["ref"] in ("L1", "M1", "M2") for r in g))
    g = M.group("paysages hollandais, vaches et bergers", live, k=10)
    check("a theme of several words needs two of them: the cows and the shepherd stay, a bare 'paysage' does not", {r["ref"] for r in g} == {"P2", "P4"})
    g = M.group("nature morte", live, k=10)
    check("several versions of one title by one artist count once (two at most): five Trophées d'armes become two, the raisins stay", sum(1 for r in g if r["ref"].startswith("T")) == 3 and any(r["ref"] == "T5" for r in g))
    # v0.3.0: years in the theme, English words, surnames only
    def mk3(ref, title, author, date, domain="peinture", desc="", school="", technique="", period=""):
        return {"objectId": ref, "status": "PUBLISHED", "rights_decision": {"rights_status": "PUBLIC_DOMAIN", "exhibition_code": "EXHIBIT_FREE"},
                "record": {"title": title, "author": author, "date": date, "domain": domain, "description": desc, "school": school, "technique": technique, "period": period}}
    v3 = [mk3("H1", "Portrait d'Henri IV", "POURBUS Frans II", "1610"), mk3("H2", "Buste du roi Henri IV", "DUPRE Guillaume", "1610", domain="sculpture"),
          mk3("H3", "Venise, gondoles", "HARPIGNIES Henri Joseph (1819-1916)", "1880"), mk3("H4", "Chêne", "CHAPU Henri (1833-1891)", "1870", domain="sculpture"),
          mk3("B1", "Chien attaquant un sanglier", "BARYE Antoine-Louis (1795-1875)", "1840", domain="sculpture"),
          mk3("B2", "Lion au serpent", "BARYE Antoine-Louis (1795-1875)", "1835", domain="sculpture"),
          mk3("L1", "Le roi Louis-Philippe", "BARRE Jean-Jacques (1793-1855)", "1835", domain="numismatique"),
          mk3("V1", "La Vache qui s'abreuve", "BERCHEM Nicolaes (1620-1683)", "1650", domain="estampe;arts graphiques", school="Pays-Bas", technique="eau-forte", desc="Paysage pastoral"),
          mk3("V2", "Hugo Grotius", "MIEREVELT Michiel Jansz Van", "1609 avant"), mk3("V3", "Nature morte aux raisins", "BAVOUX Charles", "1890"),
          mk3("V4", "Paysage avec vaches", "BOUQUET H", "1860", desc="Des vaches au pré"),
          mk3("S1", "Assiette à soupe", "manufacture de Sèvres;BARRE Jean Jacques", "1840", domain="céramique"),
          mk3("C1", "Statuette de gentilhomme du XVIIe siècle", "Anonyme", "", domain="sculpture", period="17e siècle")]
    ids = lambda rows: [r["ref"] for r in rows]
    check("v0.3.0 a year in the theme is a period: 1600 -> 1575-1625; 1600-1650 (also with an en dash, or 'entre 1600 et 1650') -> that range; 1600s -> the century; 1620s -> the decade; no year -> none",
          M.theme_period("1600") == (1575, 1625) and M.theme_period("1600-1650") == (1600, 1650) and M.theme_period("1600\u20131650") == (1600, 1650)
          and M.theme_period("entre 1600 et 1650") == (1600, 1650) and M.theme_period("1600s") == (1600, 1699) and M.theme_period("1620s") == (1620, 1629)
          and M.theme_period("paysage") is None, [M.theme_period(x) for x in ("1600", "1600-1650", "1600s", "1620s")])
    check("v0.3.0 '1600' alone lists the works dated 1575-1625, in date order (it found nothing before)", ids(M.group("1600", v3, k=10)) == ["V2", "H1", "H2"], ids(M.group("1600", v3, k=10)))
    check("v0.3.0 the year boxes win over a year in the theme", ids(M.group("1600", v3, k=10, period=(1640, 1660))) == ["V1"])
    check("v0.3.0 a period alone, with no theme, lists the works in it in date order; a domain alone lists that domain; nothing asked lists nothing",
          ids(M.group("", v3, k=10, period=(1600, 1650))) == ["V2", "H1", "H2", "V1"] and set(ids(M.group("", v3, k=10, domain="sculpture"))) == {"H2", "H4", "B1", "B2", "C1"}
          and M.group("", v3, k=10) == [], ids(M.group("", v3, k=10, period=(1600, 1650))))
    g = M.group("landscape", v3, k=10)
    check("v0.3.0 an English word reads in the catalogue's French, and the reason says so: 'landscape' finds the two 'paysage' works, 'paysage (landscape)'",
          set(ids(g)) == {"V1", "V4"} and all(any(k == "words" and "paysage (landscape)" in v for k, v in r["why"]) for r in g), [r["why"] for r in g])
    check("v0.3.0 English phrases and nationalities: 'still life' finds 'nature morte'; 'Dutch landscapes' puts the Dutch print first (school Pays-Bas); '17th century' finds the work of the 17e siecle",
          ids(M.group("still life", v3, k=10)) == ["V3"] and ids(M.group("Dutch landscapes", v3, k=10))[:1] == ["V1"] and "C1" in ids(M.group("17th century", v3, k=10)))
    check("v0.3.0 a first name alone is not an artist: 'Henri IV' finds Henri IV's portrait and bust, not the works of Henri Harpignies or Henri Chapu",
          set(ids(M.group("Henri IV", v3, k=10))) == {"H1", "H2"}, ids(M.group("Henri IV", v3, k=10)))
    check("v0.3.0 'Louis' finds Louis-Philippe, not Antoine-Louis Barye's works; 'Antoine-Louis Barye' and 'Barye' still list Barye's works only",
          ids(M.group("Louis", v3, k=10)) == ["L1"] and set(ids(M.group("Antoine-Louis Barye", v3, k=10))) == {"B1", "B2"} and set(ids(M.group("Barye", v3, k=10))) == {"B1", "B2"})
    check("v0.3.0 a manufactory is known by its place: 'Sèvres' lists the Sèvres plate", ids(M.group("Sèvres", v3, k=10)) == ["S1"], ids(M.group("Sèvres", v3, k=10)))
    check("v0.3.0 a French theme reads as before: 'paysage' finds the two landscapes, the reason in the catalogue's own word", set(ids(M.group("paysage", v3, k=10))) == {"V1", "V4"}
          and all(any(k == "words" and v == "paysage" for k, v in r["why"]) for r in M.group("paysage", v3, k=10)))
    n_ok = sum(1 for _, ok in checks if ok)
    print(f"\n{n_ok}/{len(checks)} checks ok")
    return 0 if n_ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
