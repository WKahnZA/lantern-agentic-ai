"""score_discovery.py - scores the assistants on the "a photograph and a name" pool against the SEALED answers
(data/curated/discovery_answers.json). The only place the answers are read.

What it measures:
  fields     for each pool object, Folio's latest proposal: a field counts as RECOVERED when its proposed value agrees with the
             sealed record (normalised comparison: accents and case folded, years compared as numbers, dimensions as numbers),
             WRONG when a value was proposed that disagrees, GAP when the proposal says so (value null + gap) - a gap is honest;
             a wrong value is the thing that must stay at ZERO. Every recovered value must name a source (source_fields) -
             a value without a source is counted as wrong even when it happens to be right.
  links      Trace's chain (ProvenanceAssessed, when it exists): links whose text names an owner found in the sealed history /
             former-owners text count as recovered; links with no source citation count as unsourced (must be zero).
  time       seconds from AssistantsRequested to the proposal (the machine's part of the -60 %) - the researcher's minutes are
             timed by hand in the November sessions and typed in with --minutes <file>.
Reads the record view written by `python data\\load_events.py --replay` (records_view.json) - or a JSON file of events with --events.
    python eval\\score_discovery.py                              # workstation, repo root, after --replay
    python eval\\score_discovery.py --view records_view.json --answers data\\curated\\discovery_answers.json --out eval\\discovery_score.json
Prints a table per object and the totals; writes the JSON for the measurement plan.
"""
import argparse, json, os, re, sys, unicodedata

FIELD_MAP = {   # proposal field -> sealed record field
    "author_display": "author", "date_normalised": "date", "technique": "technique", "dimensions": "dimensions",
    "period": "period", "school": "school", "subject": "subject", "inscription": "inscription", "description": "description",
}


def fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def years(s) -> set:
    return set(int(y) for y in re.findall(r"\b(1[0-9]{3}|20[0-9]{2})\b", str(s or "")))


def numbers(s) -> list:
    return [float(x.replace(",", ".")) for x in re.findall(r"\d+(?:[.,]\d+)?", str(s or ""))]


def agrees(field: str, proposed, truth) -> bool:
    """Does the proposed value say the same thing as the sealed one? Lenient on form, strict on substance."""
    if proposed in (None, "", []) or truth in (None, ""):
        return False
    p, t = str(proposed), str(truth)
    if field == "author":
        pw, tw = set(fold(p).split()), set(fold(t).split())
        surname = [w for w in tw if len(w) > 3]
        return bool(pw & set(surname)) if surname else fold(p) == fold(t)
    if field in ("date", "period"):
        py, ty = years(p), years(t)
        return bool(py & ty) if (py and ty) else fold(p) == fold(t)
    if field == "dimensions":
        pn, tn = numbers(p), numbers(t)
        return bool(pn) and bool(tn) and len(set(pn) & set(tn)) >= min(2, len(tn))
    if field in ("description", "subject", "inscription"):
        pw = set(w for w in fold(p).split() if len(w) > 4); tw = set(w for w in fold(t).split() if len(w) > 4)
        return len(pw & tw) >= max(2, min(4, len(tw) // 4)) if tw else False
    pw, tw = set(fold(p).split()), set(fold(t).split())
    return bool(pw & tw) and (len(pw & tw) / max(1, len(tw))) >= 0.5


def latest(events, etype):
    evs = [e for e in events if e.get("type") == etype]
    return max(evs, key=lambda e: int(e.get("seq") or 0)) if evs else None


def score_object(answer: dict, events: list) -> dict:
    truth = answer["record"]
    prop_ev = latest(events, "MetadataProposed")
    req_ev = latest(events, "AssistantsRequested")
    done_ev = latest(events, "AssistantsCompleted")
    out = {"objectId": answer["objectId"], "title": truth.get("title"), "holder": answer.get("holding_museum"),
           "fields": {}, "recovered": 0, "wrong": 0, "gaps": 0, "unsourced": 0, "not_proposed": 0, "seconds": None,
           "links": None}
    if done_ev and done_ev.get("payload", {}).get("total_s") is not None:
        out["seconds"] = done_ev["payload"]["total_s"]
    if not prop_ev:
        out["not_proposed"] = len(FIELD_MAP); return out
    proposal = prop_ev.get("payload", {}).get("proposal") or {}
    for pf, tf in FIELD_MAP.items():
        spec = proposal.get(pf)
        tv = truth.get(tf)
        if not isinstance(spec, dict):
            out["fields"][tf] = "not proposed"; out["not_proposed"] += 1; continue
        val = spec.get("value")
        if spec.get("gap") or val in (None, "", []):
            out["fields"][tf] = "gap" if tv else "gap (none to find)"; out["gaps"] += 1; continue
        if not spec.get("source_fields"):
            out["fields"][tf] = "UNSOURCED"; out["unsourced"] += 1; out["wrong"] += 1; continue
        if not tv:
            out["fields"][tf] = "proposed (nothing sealed to compare)"; continue
        if agrees(tf, val, tv):
            out["fields"][tf] = "recovered"; out["recovered"] += 1
        else:
            out["fields"][tf] = f"WRONG ({str(val)[:40]!r} vs {str(tv)[:40]!r})"; out["wrong"] += 1
    chain_ev = latest(events, "ProvenanceAssessed")
    if chain_ev:
        links = chain_ev.get("payload", {}).get("chain") or []
        hist = fold((truth.get("history") or "") + " " + (truth.get("former_owners") or ""))
        rec = sum(1 for l in links if any(w in hist for w in fold(l.get("text") or l.get("owner") or "").split() if len(w) > 4))
        uns = sum(1 for l in links if not (l.get("source") or l.get("citation")))
        out["links"] = {"proposed": len(links), "recovered": rec, "unsourced": uns}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--view", default="records_view.json")
    ap.add_argument("--events", help="a JSON list of events instead of the record view (tests)")
    ap.add_argument("--answers", default=os.path.join("data", "curated", "discovery_answers.json"))
    ap.add_argument("--out", default=os.path.join("eval", "discovery_score.json"))
    ap.add_argument("--minutes", help="JSON {objectId: {manual_min, assisted_min}} typed in after the timed sessions")
    a = ap.parse_args()
    with open(a.answers, encoding="utf-8-sig") as f:
        answers = {o["objectId"]: o for o in json.load(f)["objects"]}
    by = {}
    if a.events:
        with open(a.events, encoding="utf-8-sig") as f:
            for e in json.load(f):
                by.setdefault(e["objectId"], []).append(e)
    else:
        if not os.path.exists(a.view):
            print(f"{a.view} not found - run  python data\\load_events.py --replay  first"); sys.exit(1)
        with open(a.view, encoding="utf-8-sig") as f:
            view = json.load(f)
        for r in view:                                   # the view keeps the proposals; rebuild the few event shapes the scorer reads
            oid = r["objectId"]
            if oid not in answers: continue
            for p in r.get("proposals") or []:
                by.setdefault(oid, []).append({"objectId": oid, "type": "MetadataProposed", "seq": p.get("seq", 0), "payload": p})
            if r.get("assistants"):
                by.setdefault(oid, []).append({"objectId": oid, "type": "AssistantsCompleted", "seq": 9999, "payload": r["assistants"]})
            if r.get("provenance_chain"):
                by.setdefault(oid, []).append({"objectId": oid, "type": "ProvenanceAssessed", "seq": 9998, "payload": {"chain": r["provenance_chain"]}})
    minutes = {}
    if a.minutes and os.path.exists(a.minutes):
        with open(a.minutes, encoding="utf-8-sig") as f:
            minutes = json.load(f)
    rows = [score_object(ans, by.get(oid, [])) for oid, ans in answers.items()]
    tot = {"objects": len(rows), "answered": sum(1 for r in rows if r["not_proposed"] < len(FIELD_MAP)),
           "fields_recovered": sum(r["recovered"] for r in rows), "fields_wrong": sum(r["wrong"] for r in rows),
           "fields_unsourced": sum(r["unsourced"] for r in rows), "fields_gaps": sum(r["gaps"] for r in rows),
           "fields_scorable": sum(1 for r in rows for v in r["fields"].values() if v in ("recovered",) or v.startswith("WRONG") or v == "gap" or v == "UNSOURCED"),
           "links": {"proposed": sum((r["links"] or {}).get("proposed", 0) for r in rows), "recovered": sum((r["links"] or {}).get("recovered", 0) for r in rows), "unsourced": sum((r["links"] or {}).get("unsourced", 0) for r in rows)} if any(r["links"] for r in rows) else None}
    secs = sorted(r["seconds"] for r in rows if r["seconds"] is not None)
    tot["seconds_median"] = secs[len(secs) // 2] if secs else None
    if minutes:
        m = [(v.get("manual_min"), v.get("assisted_min")) for v in minutes.values() if v.get("manual_min") and v.get("assisted_min")]
        if m:
            tot["minutes"] = {"n": len(m), "manual_mean": round(sum(x for x, _ in m) / len(m), 1), "assisted_mean": round(sum(y for _, y in m) / len(m), 1),
                              "reduction_pct": round(100 * (1 - sum(y for _, y in m) / sum(x for x, _ in m)), 1)}
    for r in rows:
        print(f"{r['objectId']:<10} rec {r['recovered']:>2}  wrong {r['wrong']:>2}  gaps {r['gaps']:>2}  unsourced {r['unsourced']:>2}  {('%.1f s' % r['seconds']) if r['seconds'] is not None else '  -   ':>8}  {str(r['title'])[:48]}")
    print("\nTOTAL", json.dumps(tot, ensure_ascii=False))
    sc = tot["fields_scorable"]
    print(f"recovered with a source: {tot['fields_recovered']}/{sc} scorable fields ({(100 * tot['fields_recovered'] / sc) if sc else 0:.0f} %) · wrong: {tot['fields_wrong']} (target 0) · unsourced: {tot['fields_unsourced']} (must be 0) · gaps declared: {tot['fields_gaps']}")
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"built": __import__("datetime").date.today().isoformat(), "totals": tot, "objects": rows}, f, ensure_ascii=False, indent=1)
    print(f"written {a.out}")


if __name__ == "__main__":
    main()
