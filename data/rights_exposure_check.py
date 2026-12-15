r"""rights_exposure_check.py - Lantern (sample museum: MNAR) - is anything public that a rights decision holds back?

READ-ONLY. Runs on the dev box (the event store is private), like public_index_check.py, and reuses its helpers. Written on the
night of 12-13 Oct 2026 after the rights decision record (ADR-011) found three places where the code and the rules can disagree;
this script answers, from the live ledger, whether any public work is affected today. It changes nothing.

    python data\rights_exposure_check.py              # every document in the PUBLIC index, three questions each
    python data\rights_exposure_check.py --object REF # one object, with the facts behind each answer
    python data\rights_exposure_check.py --selftest   # offline: the three questions on made-up histories (no Azure)

The three questions, per public document:
  A  PHOTOGRAPH  - the public copy shows the photograph (has_image) although the latest rights decision says MEDIA_BLOCKED
                   (for example a depositor's consent that covers the texts only). Publishing reads an open licence on the
                   photograph and does not read MEDIA_BLOCKED (ADR-011, open item 2). Expected: 0. Any hit is a real exposure.
  B  CONFIRMED   - public on a public-domain decision made by the assistant alone, with no rights decision by a person on the
                   object. The rules ask a person to confirm public-domain decisions (CONFIRM_FIRST_PD); publishing does not
                   check it (ADR-011, open item 1). This is a count for Alex's decision, not an exposure by itself.
  C  WITHDRAWN   - public although the object carries a Withdrawn event (ADR-004 / the withdrawal-rule note: no code writes
                   Withdrawn yet, so expected 0).

Roles: your own account (Search Index Data Reader on srch-museum-public-frc; Cosmos data plane) - the same as public_index_check.py.
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))                     # <repo>/data
sys.path.insert(0, HERE)
import public_index_check as pic                       # noqa: E402  (search client, events_for, the endpoint and index names)

VERSION = "rights-exposure-check v1.0 (12 Oct 2026, night)"
CLEARING_PD = "PUBLIC_DOMAIN"


def _latest(evs, etype):
    xs = [e for e in evs if e.get("type") == etype]
    return max(xs, key=lambda e: int(e.get("seq") or 0)) if xs else None


def _actor_type(e):
    return str(((e or {}).get("actor") or {}).get("type") or "")


def classify(doc: dict, evs: list[dict]) -> dict:
    """The three answers for one public document and its events - pure, no Azure (the selftest drives it)."""
    rd = _latest(evs, "RightsDetermined") or {}
    p = rd.get("payload") or {}
    person_rd = [e for e in evs if e.get("type") == "RightsDetermined" and _actor_type(e) == "person"]
    out = {"ref": doc.get("objectId"), "title": str(doc.get("title") or "")[:60], "rights_status": p.get("rights_status"),
           "media_licence_code": p.get("media_licence_code"), "rule": p.get("rule"), "decided_by": _actor_type(rd) or None,
           "has_image": bool(doc.get("has_image")), "findings": []}
    if doc.get("has_image") and p.get("media_licence_code") == "MEDIA_BLOCKED":
        out["findings"].append("A")
    if p.get("rights_status") == CLEARING_PD and _actor_type(rd) != "person" and not person_rd:
        out["findings"].append("B")
    if any(e.get("type") == "Withdrawn" for e in evs):
        out["findings"].append("C")
    return out


def public_docs():
    sc = pic.search_client()
    return list(sc.search(search_text="*", select=["id", "objectId", "title", "rights_status", "has_image", "image_open"], top=1000))


def report(rows: list[dict]):
    total = len(rows)
    for key, label, kind in (("A", "photograph public although the rights decision blocks it", "exposure"),
                             ("B", "public on the assistant's public-domain decision, no person's rights decision", "for decision"),
                             ("C", "public although a withdrawal is recorded", "exposure")):
        hits = [r for r in rows if key in r["findings"]]
        print(f"\n{key}  {label} ({kind}): {len(hits)} of {total}")
        for r in hits[:60]:
            print(f"   {str(r['ref']):18} {str(r['rights_status']):16} {str(r['media_licence_code']):18} by {str(r['decided_by']):7} {r['title']}")
        if len(hits) > 60:
            print(f"   ... and {len(hits) - 60} more")
    a = sum("A" in r["findings"] for r in rows); c = sum("C" in r["findings"] for r in rows)
    print(f"\nCHECK photographs held back by a rights decision are not public: {'OK' if a == 0 else 'FOUND ' + str(a)}")
    print(f"CHECK nothing withdrawn is public: {'OK' if c == 0 else 'FOUND ' + str(c)}")
    print("Read-only: nothing was changed.")


def selftest() -> int:
    P = {"type": "person", "id": "julien@demo"}; A = {"type": "agent", "id": "cachet"}
    def ev(seq, t, payload=None, actor=None): return {"objectId": "X1", "seq": seq, "type": t, "actor": actor or P, "payload": payload or {}}
    pd_agent = ev(5, "RightsDetermined", {"rights_status": "PUBLIC_DOMAIN", "media_licence_code": "MEDIA_SEPARATE"}, A)
    pd_texts_only = ev(5, "RightsDetermined", {"rights_status": "PUBLIC_DOMAIN", "media_licence_code": "MEDIA_BLOCKED"}, A)
    pd_person = ev(7, "RightsDetermined", {"rights_status": "PUBLIC_DOMAIN", "media_licence_code": "MEDIA_SEPARATE"}, P)
    doc_img = {"objectId": "X1", "title": "t", "has_image": True}; doc_txt = {"objectId": "X1", "title": "t", "has_image": False}
    cases = [
        ("A: photograph public against MEDIA_BLOCKED", classify(doc_img, [pd_texts_only])["findings"], ["A", "B"]),
        ("A: same decision, no photograph shown -> no A", classify(doc_txt, [pd_texts_only])["findings"], ["B"]),
        ("B: the assistant's public-domain decision alone", classify(doc_txt, [pd_agent])["findings"], ["B"]),
        ("B: a person decided -> no B", classify(doc_txt, [pd_agent, pd_person])["findings"], []),
        ("C: a withdrawal recorded on a public object", classify(doc_txt, [pd_person, ev(9, "Withdrawn")])["findings"], ["C"]),
    ]
    fails = 0
    for name, got, want in cases:
        ok = got == want; fails += not ok
        print(("ok   " if ok else "FAIL ") + f"{name}  (got {got}, want {want})")
    print(f"\n{len(cases) - fails} ok, {fails} failure(s)")
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description=VERSION)
    ap.add_argument("--object", metavar="REF"); ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(selftest())
    print(VERSION)
    container = pic.get_container(create=False)
    if args.object:
        evs = pic.events_for(container, args.object)
        docs = [d for d in public_docs() if d.get("objectId") == args.object] or [{"objectId": args.object, "has_image": False}]
        r = classify(docs[0], evs)
        print(json.dumps({**r, "in_public_index": bool(docs[0].get("id"))}, ensure_ascii=False, indent=1, default=str))
        return
    docs = public_docs()
    print(f"PUBLIC index {pic.PUBLIC_INDEX}: {len(docs)} document(s)")
    rows = [classify(d, pic.events_for(container, d["objectId"])) for d in docs if d.get("objectId")]
    report(rows)


if __name__ == "__main__":
    main()
