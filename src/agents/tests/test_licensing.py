"""Offline tests of Cachet v1's licence tiers (src/agents/licensing.py) - no Azure, no model (testing approach D-32).
Run from the repo root:  python src\\agents\\tests\\test_licensing.py
The rights decisions are the rights engine's own (cachet_v0.decide + licences on small records), so the two halves of the agent are
tested together: what the rules decide about rights, and what the licence tiers do with that decision."""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(REPO, "data"))
os.environ.pop("MUSEUM_PHOTO_POLICY", None); os.environ.pop("MUSEUM_STUDIO_CREDIT", None)   # unit 42: the photo policy's default, never the machine's
import licensing as L      # noqa: E402
import cachet_v0 as C      # noqa: E402

TS = "2026-10-08T03:00:00+00:00"
CARD = L.load_rate_card()


def rights(record: dict, synthetic=False, source=None) -> dict:
    from dataclasses import asdict
    return asdict(C.licences(C.decide(record), record, synthetic, source))


PD = rights({"title": "Paysage", "author": "Dupont, Jean (1801-1870)", "date": "1850", "legal_status": "propriété de l'État"})
INC = rights({"title": "Composition", "author": "Martin, Paul (1920-1990)", "date": "1950"})
DEP = rights({"title": "Vase", "author": "Anonyme", "date": "1750", "legal_status": "dépôt de l'État"})
UND = rights({"title": "Portrait", "author": "Anonyme", "date": None})
PERSON = rights({"title": "Portrait de M. X", "domain": "photographie", "author": "Studio Y (1890-1960)", "date": "1930", "description": "photographie d'une personne identifiable"})
INFO = rights({"record_type": "info", "category": "hours", "title": "Horaires"}, synthetic=True)
# 13 Oct 2026 (Cachet v0.5.1): a real musée Condé status - the duc d'Aumale's gift forbids loans; it is no deposit (000PE018875)
CONDE = rights({"title": "Portrait", "author": "CLOUET François (vers 1515-1572)", "date": "1540",
                "legal_status": "propriété privée personne morale ; interdiction de prêt et de dépôt ; donation sous réserve d'usufruit ; Chantilly ; musée Condé"})
# 13 Oct 2026 (Cachet v0.5.2): the deposit field is the Lieu de dépôt - a place. The museum's own work placed at the chamber of commerce
# (00000071827's statuses) and the State's work deposited at the museum (00000083429's), as the stand-in record holds them.
_AUG = {"museum_name": "Musée National des Arts Réunis", "source_museum": "musée des Augustins"}
PLACED = rights({**_AUG, "title": "Paysage", "author": "Dupont, Jean (1801-1870)", "date": "1850",
                 "legal_status": "propriété de la commune ; achat ; Toulouse ; musée des Augustins", "deposit": "dépôt ; Toulouse ; chambre de commerce"})
HERE = rights({**_AUG, "title": "Paysage", "author": "Dupont, Jean (1801-1870)", "date": "1850",
               "legal_status": "propriété de l'Etat ; achat", "deposit": "dépôt ; Toulouse ; musée des Augustins"})


def req(**kw):
    base = {"requester": "Éditions du Nord", "organisation": "publisher", "use": "editorial", "format": "print", "territory": "france", "duration_months": 36}
    base.update(kw); return base


def main():
    checks = []
    def check(name, ok, detail=""):
        checks.append((name, ok)); print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))

    # --- the tiers
    a = L.assess(req(use="education", format="high_resolution"), PD, True, CARD)
    check("open access: public domain + open photograph + non-commercial use -> free, issued by the assistant, no person needed",
          a.tier == "OPEN_ACCESS" and a.fee_eur == 0 and a.issued_by_rule and not a.needs_human and L.CREDIT_LINE in a.terms_en)
    a = L.assess(req(use="editorial", format="print"), PD, True, CARD)
    check("rate card: the same image, editorial print -> a draft at 60 EUR, 36 months, France, the rights officer signs",
          a.tier == "RATE_CARD" and a.fee_eur == 60.0 and a.duration_months == 36 and a.territory == "france" and a.needs_human and not a.issued_by_rule, (a.tier, a.fee_eur))
    a = L.assess(req(use="commercial", format="print", territory="world", duration_months=60), PD, True, CARD)
    check("rate card: commercial print, world, 60 months -> 350 x 2.0 x 1.5 = 1050 EUR", a.fee_eur == 1050.0, a.fee_eur)
    a = L.assess(req(use="advertising", format="web", territory="eu"), PD, True, CARD)
    check("rate card: advertising web EU -> 400 x 1.4 = 560 EUR", a.fee_eur == 560.0, a.fee_eur)
    a = L.assess(req(use="editorial"), PD, False, CARD)
    check("public domain but the photograph is a reserved staff copy -> not licensable, the reason names the photograph, a person is told",
          a.tier == "NOT_LICENSABLE" and "photograph" in a.reason_en and a.needs_human)
    pd_cleared = dict(PD, media_cleared=True)
    check("public domain with the museum's own photograph cleared -> licensable like an open one",
          L.assess(req(use="personal"), pd_cleared, False, CARD).tier == "OPEN_ACCESS" and L.assess(req(use="catalogue", format="print"), pd_cleared, False, CARD).fee_eur == 40.0)
    a = L.assess(req(), INC, True, CARD)
    check("in copyright -> referred to the rights holder's society, no licence, no person needed (the answer is the referral)",
          a.tier == "REFERRED" and "ADAGP" in a.reason_en and not a.needs_human)
    a = L.assess(req(), DEP, True, CARD)
    check("deposit + editorial request -> NEEDS_DEPOSITOR: referred to the owner, a person acts",
          a.tier == "NEEDS_DEPOSITOR" and a.needs_human and "referred to the owner" in a.reason_en, (a.tier, a.reason_en))
    a = L.assess(req(use="education", format="high_resolution"), DEP, True, CARD)
    check("deposited public-domain work + open photograph + educational use -> OPEN_ACCESS, issued by the assistant (a deposit changes nothing here)",
          DEP["rights_status"] == "PUBLIC_DOMAIN" and bool(DEP["basis"].get("deposit")) and a.tier == "OPEN_ACCESS" and a.issued_by_rule, (DEP["rights_status"], a.tier))
    old_dep = {"rights_status": "BLOCKED_DEPOT", "rule": "R1", "metadata_licence_code": "TEXT_BLOCKED", "media_licence_code": "MEDIA_BLOCKED"}
    check("an old decision (BLOCKED_DEPOT, before 13 Oct) still goes to the owner, whatever the use",
          {L.assess(req(use=u), old_dep, True, CARD).tier for u in ("education", "editorial", "commercial")} == {"NEEDS_DEPOSITOR"})
    check("a donor's loan ban (musée Condé, rule v0.5.1) changes no licence: no deposit on the decision, the rate card and open access as for any public-domain work",
          CONDE["exhibition_code"] == "EXHIBIT_PROHIBITED" and "deposit" not in CONDE["basis"] and bool(CONDE["basis"].get("loan_prohibited"))
          and L.assess(req(use="commercial", format="print", territory="world", duration_months=60), CONDE, True, CARD).tier == "RATE_CARD"
          and L.assess(req(use="education", format="high_resolution"), CONDE, True, CARD).tier == "OPEN_ACCESS",
          (CONDE["exhibition_code"], CONDE["basis"], L.assess(req(use="commercial"), CONDE, True, CARD).tier))
    check("the museum's own work placed elsewhere (rule v0.5.2) licenses as any of its works: no deposit on the decision, the rate card and open access",
          PLACED["basis"].get("placed_at") == "chambre de commerce, Toulouse" and "deposit" not in PLACED["basis"] and PLACED["exhibition_code"] == "EXHIBIT_FREE"
          and L.assess(req(use="commercial", format="print", territory="world", duration_months=60), PLACED, True, CARD).tier == "RATE_CARD"
          and L.assess(req(use="education", format="high_resolution"), PLACED, True, CARD).tier == "OPEN_ACCESS",
          (PLACED["basis"], PLACED["exhibition_code"], L.assess(req(use="commercial"), PLACED, True, CARD).tier))
    check("the State's work deposited at the museum (rule v0.5.2: the Lieu de dépôt is the museum itself) -> an editorial request goes to the owner",
          HERE["basis"].get("deposit") == "Dépôt de l'Etat" and L.assess(req(), HERE, True, CARD).tier == "NEEDS_DEPOSITOR"
          and L.assess(req(use="education", format="high_resolution"), HERE, True, CARD).tier == "OPEN_ACCESS",
          (HERE["basis"], L.assess(req(), HERE, True, CARD).tier))
    check("undetermined -> not licensable until a decision", L.assess(req(), UND, True, CARD).tier == "NOT_LICENSABLE")
    check("no rights decision at all -> not licensable", L.assess(req(), None, True, CARD).tier == "NOT_LICENSABLE")
    check("identifiable person -> blocked until consent", L.assess(req(), PERSON, True, CARD).tier == "NEEDS_CONSENT", PERSON.get("rights_status"))
    check("practical information -> nothing to license, no person needed", L.assess(req(), INFO, False, CARD).tier == "NOT_LICENSABLE" and not L.assess(req(), INFO, False, CARD).needs_human)
    check("every assessment names the rule version and the basis (status, use, format, territory, photograph)",
          all(k in L.assess(req(), PD, True, CARD).basis for k in ("rights_status", "use", "format", "territory", "open_licence_photograph")) and a.rule_version == L.RULE_VERSION)

    # --- the events
    evs = [{"id": "M1:0001", "objectId": "M1", "seq": 1, "type": "ObjectRegistered", "ts": TS, "actor": {"type": "system"}, "payload": {}},
           {"id": "M1:0002", "objectId": "M1", "seq": 2, "type": "MetadataImported", "ts": TS, "actor": {"type": "system"}, "payload": {"record": {"title": "Paysage"}}},
           {"id": "M1:0003", "objectId": "M1", "seq": 3, "type": "RightsDetermined", "ts": TS, "actor": C.ACTOR, "payload": PD},
           {"id": "M1:0004", "objectId": "M1", "seq": 4, "type": "LicenceRequested", "ts": TS, "actor": {"type": "person", "id": "julien@demo"}, "payload": req(use="education")},
           {"id": "M1:0005", "objectId": "M1", "seq": 5, "type": "LicenceRequested", "ts": TS, "actor": {"type": "person", "id": "julien@demo"}, "payload": req(use="commercial", format="print")}]
    pend = L.pending_requests({"M1": evs})
    check("two requests, none answered -> both pending, oldest first", [e["seq"] for _, e in pend] == [4, 5])
    a4 = L.assess(evs[3]["payload"], L.latest_rights(evs), True, CARD); e6 = L.assessed_event("M1", 6, 4, a4, TS); evs.append(e6)
    check("the assessment event carries the tier, the request it answers and the agent actor",
          e6["type"] == "LicenceAssessed" and e6["payload"]["tier"] == "OPEN_ACCESS" and e6["payload"]["request_seq"] == 4 and e6["actor"]["id"] == "cachet")
    e7 = L.issued_event("M1", 7, 4, a4, TS); evs.append(e7)
    check("open access is issued by the assistant: a licence id, zero fee, issued_by_rule", e7["type"] == "LicenceIssued" and e7["payload"]["licence_id"] == "LIC-M1-0007" and e7["payload"]["fee_eur"] == 0 and e7["payload"]["issued_by_rule"])
    a5 = L.assess(evs[4]["payload"], L.latest_rights(evs), True, CARD); e8 = L.assessed_event("M1", 8, 5, a5, TS); evs.append(e8)
    try:
        L.issued_event("M1", 9, 5, a5, TS); refused = False
    except ValueError:
        refused = True
    check("a rate-card licence cannot be issued by the assistant (a person signs)", refused and a5.tier == "RATE_CARD")
    check("after the assessments nothing is pending for the assistant", L.pending_requests({"M1": evs}) == [])
    # a person issues the commercial one (the Workbench's event shape)
    evs.append({"id": "M1:0009", "objectId": "M1", "seq": 9, "type": "LicenceIssued", "ts": TS, "actor": {"type": "person", "id": "julien@demo", "display": "Julien Costa"},
                "payload": {"licence_id": "LIC-M1-0009", "tier": "RATE_CARD", "licence_code": a5.licence_code, "fee_eur": a5.fee_eur, "currency": "EUR", "terms": a5.terms, "request_seq": 5, "issued_by_rule": False}})
    reg = L.fold_licences(evs)
    check("the register: 2 requests, 2 issued, no open request, fees = the commercial licence only (350)",
          len(reg["requests"]) == 2 and len(reg["issued"]) == 2 and reg["open_requests"] == 0 and reg["fees_eur"] == 350.0, (reg["open_requests"], reg["fees_eur"]))
    # rights revoked: the open licence goes, the paid one is a contract and stays (flagged)
    evs.append({"id": "M1:0010", "objectId": "M1", "seq": 10, "type": "RightsRevoked", "ts": TS, "actor": {"type": "person", "id": "julien@demo"}, "payload": {"reason": "new evidence"}})
    rev = L.revocations(evs, TS)
    check("after RightsRevoked: exactly the open-access licence is revoked, by the assistant, with the reason", len(rev) == 1 and rev[0]["payload"]["licence_id"] == "LIC-M1-0007" and rev[0]["payload"]["reason"] == "rights_revoked")
    evs += rev
    check("revocation is idempotent (a second pass writes nothing)", L.revocations(evs, TS) == [])
    reg = L.fold_licences(evs)
    check("the register after revocation: the open licence marked revoked, fees unchanged (the contract stands)",
          any(i["revoked"] for i in reg["issued"]) and reg["fees_eur"] == 350.0 and len(reg["revoked"]) == 1)
    # a blocking rights decision (13 Oct: an undetermined one - a deposit no longer blocks) revokes open licences too
    evs2 = [e for e in evs if e["type"] not in ("RightsRevoked", "LicenceRevoked")]
    evs2.append({"id": "M1:0010", "objectId": "M1", "seq": 10, "type": "RightsDetermined", "ts": TS, "actor": {"type": "person"}, "payload": UND})
    check("a later blocking rights decision revokes the open licence with reason rights_blocked", [r["payload"]["reason"] for r in L.revocations(evs2, TS)] == ["rights_blocked"])
    evs3 = [e for e in evs if e["type"] not in ("RightsRevoked", "LicenceRevoked")]
    evs3.append({"id": "M1:0010", "objectId": "M1", "seq": 10, "type": "RightsDetermined", "ts": TS, "actor": C.ACTOR, "payload": DEP})
    check("a later decision recording a deposit (public domain) revokes nothing: open access is unaffected by a deposit", L.revocations(evs3, TS) == [])
    check("open requests count only what waits for a person: before any assessment both requests are open; once the open-access one is issued by rule only the commercial one waits",
          L.fold_licences(evs[:5])["open_requests"] == 2 and L.fold_licences(evs[:7])["open_requests"] == 1 and L.fold_licences(evs[:9])["open_requests"] == 0)

    # --- the rate card is labelled fictional
    check("the rate card says it is fictional and names the legal cap", "FICTIONAL" in CARD["notice"] and "L. 324-2" in CARD["notice"])

    # --- v0.3 (19 Oct 2026, unit 42): who holds the photograph's rights, and the museum's policy
    museum = {"blob": "X/original.jpg", "rights_holder": "museum", "credit": "Atelier MNAR", "licence": ""}
    def pd_with(media, policy):
        old = os.environ.get("MUSEUM_PHOTO_POLICY"); os.environ["MUSEUM_PHOTO_POLICY"] = policy
        try:
            rec = {"title": "Paysage", "author": "Dupont, Jean (1801-1870)", "date": "1850", "legal_status": "propriété de l'État", "_media": media}
            return rights(rec)
        finally:
            if old is None: os.environ.pop("MUSEUM_PHOTO_POLICY", None)
            else: os.environ["MUSEUM_PHOTO_POLICY"] = old
    own = pd_with(museum, "studio-owned"); case = pd_with(museum, "case-by-case")
    edu, com = {"use": "education", "format": "web"}, {"use": "commercial", "format": "print", "territory": "france", "duration_months": 12}
    check("v0.3 the four holders and the default policy are named; an unknown setting is case by case",
          L.PHOTO_HOLDERS == ("museum", "open_licence", "third_party", "unknown") and L.photo_policy({"MUSEUM_PHOTO_POLICY": "x"}) == "case-by-case"
          and L.photo_policy({"MUSEUM_PHOTO_POLICY": "studio-owned"}) == "studio-owned")
    check("v0.3 a museum-owned photograph of a public-domain work under studio-owned: free for education (the assistant issues it), a rate-card draft for commercial use",
          L.assess(edu, own, False).tier == "OPEN_ACCESS" and L.assess(edu, own, False).issued_by_rule and L.assess(com, own, False).tier == "RATE_CARD"
          and L.assess(com, own, False).needs_human)
    check("v0.3 ...licensed as an image service: the terms say so (Directive (EU) 2019/790, art. 14), in French and English",
          all("2019/790, art. 14" in t for t in (L.assess(com, own, False).terms, L.assess(com, own, False).terms_en))
          and "service d'image" in L.assess(com, own, False).terms and "image service" in L.assess(com, own, False).terms_en)
    check("v0.3 under case-by-case the museum's photograph is not licensable until a person clears it",
          L.assess(com, case, False).tier == "NOT_LICENSABLE" and L.assess(edu, case, False).tier == "NOT_LICENSABLE")
    check("v0.3 restrictions kept: in copyright referred, a deposit's paid licence the owner's, an identifiable person's consent first - whatever the photograph",
          L.assess(com, INC, False).tier == "REFERRED" and L.assess(com, DEP, True).tier == "NEEDS_DEPOSITOR" and L.assess(com, PERSON, True).tier == "NEEDS_CONSENT")
    check("v0.3 an open licence's photograph keeps its wording (no image-service sentence); the basis names the holder",
          "2019/790" not in L.assess(com, PD, True).terms and L.assess(com, own, False).basis["photo_rights_holder"] == "museum" and L.RULE_VERSION.startswith("licensing-policy-v0.3"))

    n_ok = sum(1 for _, ok in checks if ok)
    print(f"\n{n_ok}/{len(checks)} checks ok")
    return 0 if n_ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
