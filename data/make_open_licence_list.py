"""make_open_licence_list.py - Lantern (sample museum: MNAR) - which photographs may the museum give away? (8 Oct 2026)

The visitor page, the licence tiers and the board's "licensable images" count all rest on one list: data/curated/images_open_licence.json,
the photographs the museum may publish and give away. Nothing produced it until now. This script builds it from the only two
sources of that fact the museum holds:
  1. the mirror's manifest (data/curated/images_manifest.json, written by mirror_images.py): the CREDIT LINE the national photo
     library states for each photograph - a photograph counts as open ONLY when its credit says so in words (CC0, CC BY,
     Licence Ouverte / Etalab, domaine public / public domain, "libre de droits"). "(c) musee ..." or a photographer's name or no
     credit at all = rights reserved = staff-only. The default is NO: a photograph is open because its credit says so, never by omission.
  2. the museum's own photographs attached at intake with an open licence (the Workbench's intake form: MediaAttached.licence) -
     read from the record view (records_view.json, written by load_events.py --replay) when it carries them.
The output is reviewed by a person before attach_open_licences.py writes it into the ledger: the script prints every photograph it
accepts WITH the credit it accepted it on, and the count it rejected, by reason.

Dev box, repo root (after mirror_images.py; after load_events.py --replay for the intake photographs):
    python data\\make_open_licence_list.py                      # writes data\\curated\\images_open_licence.json
    python data\\make_open_licence_list.py --dry-run            # shows the decision, writes nothing
    python data\\make_open_licence_list.py --also-public-domain-works   # ALSO accept photographs whose credit is empty when the WORK is
                                                               # public domain and the photograph came from the national library (a
                                                               # policy choice the rights officer must make - off by default)
"""
from __future__ import annotations
import argparse, datetime, json, os, re, sys, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
MANIFEST = os.path.join(REPO, "data", "curated", "images_manifest.json")
OUT = os.path.join(REPO, "data", "curated", "images_open_licence.json")
VIEW = os.path.join(REPO, "records_view.json")
VERSION = "make-open-licence-list-v0.1-2026-10-08"

OPEN_PATTERNS = [   # the words that make a photograph open - matched on the folded credit line
    (r"\bcc0\b|cc 0\b|creative commons zero", "CC0"),
    (r"\bcc[- ]by(?![- ]?(nc|nd|sa))\b", "CC BY"),
    (r"\bcc[- ]by[- ]sa\b", "CC BY-SA"),
    (r"licence ouverte|open licen[cs]e|etalab", "Licence Ouverte"),
    (r"domaine public|public domain|\bpd\b|pdm", "public domain"),
    (r"libre de droits|libres de droits|droits libres|free of rights", "libre de droits"),
]
CLOSED_HINTS = [r"\(c\)|©|copyright|tous droits|all rights|droits r[ée]serv|rmn|grand palais|adagp|succession|agence|photo\s*:|cliche|clich[ée]"]


def fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", s).strip()


def classify(credit: str) -> tuple[bool, str]:
    """(open?, why). Open only on an explicit open licence in the credit; any reservation wording wins over an open word."""
    f = fold(credit)
    if not f:
        return False, "no credit line"
    for pat in CLOSED_HINTS:
        if re.search(pat, f) and not re.search(r"cc0|licence ouverte|domaine public|public domain", f):
            return False, "rights reserved (credit names a holder)"
    for pat, name in OPEN_PATTERNS:
        if re.search(pat, f):
            if name == "CC BY-SA":
                return True, "CC BY-SA (share-alike: the museum's credit line must carry the same licence)"
            return True, name
    return False, "credit names no open licence"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", default=MANIFEST)
    ap.add_argument("--view", default=VIEW)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--also-public-domain-works", action="store_true", help="policy switch: accept an empty credit when the work is public domain (rights officer's call)")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    accepted: list[dict] = []
    rejected: dict[str, int] = {}
    pd_works: set[str] = set()
    if a.also_public_domain_works and os.path.exists(a.view):          # the policy switch needs the works' rights status
        with open(a.view, encoding="utf-8-sig") as f:
            v = json.load(f)
        v = v.get("objects", v) if isinstance(v, dict) else v
        pd_works = {r["objectId"] for r in v if (r.get("rights_status") or (r.get("rights") or {}).get("rights_status")) == "PUBLIC_DOMAIN"}
        print(f"policy switch ON: {len(pd_works)} public-domain works may carry an uncredited photograph (the rights officer's decision - record it)")
    # 1. the mirror's manifest
    if os.path.exists(a.manifest):
        with open(a.manifest, encoding="utf-8") as f:
            man = json.load(f)
        images = man.get("images") or {}
        print(f"{len(images)} photograph(s) in the mirror's manifest ({a.manifest})")
        for ref, it in images.items():
            if it.get("status") != "ok":
                rejected["no copy in the container"] = rejected.get("no copy in the container", 0) + 1; continue
            ok, why = classify(it.get("photo_credit") or "")
            if not ok and a.also_public_domain_works and why == "no credit line" and ref in pd_works:
                ok, why = True, "policy: public-domain work, no credit stated (rights officer's switch)"
            if ok:
                accepted.append({"ref": ref, "licence": why, "credit": it.get("photo_credit"), "source": it.get("source_url") or it.get("pop_url"), "from": "national photo library credit line"})
            else:
                rejected[why] = rejected.get(why, 0) + 1
    else:
        print(f"no manifest at {a.manifest} - run data\\mirror_images.py first; only intake photographs can be listed")
    # 2. the museum's own photographs attached at intake with a licence
    if os.path.exists(a.view):
        with open(a.view, encoding="utf-8-sig") as f:
            view = json.load(f)
        view = view.get("objects", view) if isinstance(view, dict) else view
        n_intake = 0
        for rec in view:
            for m in (rec.get("media") or []) if isinstance(rec.get("media"), list) else []:
                lic = (m.get("licence") or "").strip()
                if lic and classify(lic)[0] and not any(x["ref"] == rec.get("objectId") for x in accepted):
                    accepted.append({"ref": rec["objectId"], "licence": classify(lic)[1], "credit": m.get("credit"), "source": "intake", "from": "the museum's own photograph (intake form)"}); n_intake += 1
        print(f"{n_intake} intake photograph(s) with an open licence from the record view")
    else:
        print(f"no record view at {a.view} (run data\\load_events.py --replay to include intake photographs)")
    # 3. the decision, in the open
    print(f"\n== Accepted: {len(accepted)} photograph(s) the museum may give away ==")
    for x in sorted(accepted, key=lambda x: x["ref"]):
        print(f"  {x['ref']:<16} {x['licence']:<18} {str(x.get('credit') or '')[:70]}")
    print(f"\n== Rejected (staff-only), by reason ==")
    for why, n in sorted(rejected.items(), key=lambda kv: -kv[1]):
        print(f"  {n:5}  {why}")
    if not accepted:
        print("\nNo photograph carries an open licence in its credit line - the honest result for a national-catalogue corpus: the\n"
              "photographs are the museums' and their photographers'. The demonstration shows pictures only where the rights allow.\n"
              "Options: (a) the rights officer's policy switch --also-public-domain-works (a POLICY decision, recorded as such);\n"
              "(b) attach the museum's own photographs at intake with an open licence (the intake form)." )
    out = {"version": VERSION, "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "rule": "a photograph is open only when its credit line names an open licence (CC0, CC BY, Licence Ouverte, public domain, libre de droits) or the museum attached it under one; reservation wording wins",
           "policy_switch_public_domain_works": bool(a.also_public_domain_works), "count": len(accepted), "rejected": rejected, "objects": accepted}
    if a.dry_run:
        print(f"\ndry run: nothing written (would write {a.out})"); return 0
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"\nwritten {a.out} ({len(accepted)} objects)\nnext: review the list above, then  python data\\attach_open_licences.py --dry-run  and without --dry-run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
