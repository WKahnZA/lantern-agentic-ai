"""Offline test of data/stage_collection.py - the collection's starting position (testing approach D-32: no Azure, no model).
Run from the repo root:  python data\\tests\\test_stage_collection.py
Builds a small event store in memory (real-looking records, a fixture, practical information, objects a person touched, the
pool, an open-licence photograph) and checks: who is chosen and who is left alone, the shape of the events, what the sequence's
gate then says, idempotency, and that no measure can mistake a carried-over validation for a person's."""
import json, os, sys, types

HERE = os.path.dirname(os.path.abspath(__file__)); DATA = os.path.dirname(HERE); REPO = os.path.dirname(DATA)
sys.path.insert(0, DATA); sys.path.insert(0, os.path.join(REPO, "src", "agents")); sys.path.insert(0, os.path.join(REPO, "src", "functions"))
# 12 Oct 2026: this test once wrote its fixtures over the REAL demo pool and open-licence list on the dev box (the picture upgrade
# then saw 1 work instead of 60). Every file it writes now lives in a temporary folder, set before the module reads its paths.
import shutil, tempfile               # noqa: E402
TMP = tempfile.mkdtemp(prefix="stage-test-")
os.environ["STAGE_POOL_FILE"] = os.path.join(TMP, "demo-set.json")
os.environ["STAGE_OPEN_LICENCE_FILE"] = os.path.join(TMP, "images_open_licence.json")
os.environ["STAGE_EVIDENCE_DIR"] = TMP
REAL_FILES = [os.path.join(REPO, "data", "demo", "demo-set.json"), os.path.join(REPO, "data", "curated", "images_open_licence.json")]
def _state(p):
    return (os.path.getsize(p), os.path.getmtime(p)) if os.path.exists(p) else None
BEFORE = {p: _state(p) for p in REAL_FILES}
import stage_collection as S          # noqa: E402
import load_events as L               # noqa: E402
import load_info as LI                # noqa: E402
import publishing as P                # noqa: E402

TS = "2026-10-07T03:00:00+00:00"
PERSON = {"type": "person", "id": "margaux@mnar.example", "display": "Margaux Delaunay", "roles": ["Curator"]}


def rec(ref, **kw):
    base = {"ref": ref, "inventory": f"INV {ref[-3:]}", "title": f"Œuvre {ref}", "author": "Dupont, Jean (1801-1870)", "date": "1850",
            "description": "Huile sur toile, paysage.", "domain": "peinture", "group": "peinture", "museum_name": "musée des beaux-arts",
            "museum_key": "mba", "city": "Lyon", "pop_url": f"https://www.pop.culture.gouv.fr/notice/joconde/{ref}", "updated": "2024-03-01",
            "legal_status": "propriété de la commune", "has_image": True}
    base.update(kw)
    return base


def store():
    sheet = {}; records = {}
    def add(ref, **kw):
        sheet[ref] = {"keep": True, "scope": "PUBLIC", "flags": [], "reason": ""}; records[ref] = rec(ref, **kw)
    add("M0001PD")                                                     # public domain, photograph -> pool-eligible (reserve)
    add("M0002PD")                                                     # public domain, photograph -> pool-eligible (reserve)
    add("M0003PD", has_image=False)                                    # public domain, no photograph -> carried over, publishes
    add("M0004DEP", legal_status="dépôt de l'État", has_image=False)   # deposit -> decided by copyright like any work (13 Oct 2026), publishes
    add("M0005UND", author="Anonyme", date=None, has_image=False)      # undetermined -> rights officer
    add("M0006INC", author="Martin, Paul (1920-1990)", has_image=False)  # in copyright: text publishes
    add("M0007WATCH", history="Saisie en 1942, récupération artistique MNR 1950", has_image=False)  # provenance to read
    add("M0008POOL", has_image=False)                                  # in the demo pool -> untouched
    add("M0009OPEN")                                                   # open-licence photograph -> untouched
    add("M0010PERSON", has_image=False)                                # a person validated it -> untouched
    add("M0011PUBLIC", has_image=False)                                # already public -> untouched
    add("M0012PROP", has_image=False)                                  # an assistant's proposal waiting for the curator -> untouched (v0.1.2)
    events, _ = L.build_events(sheet, records, [])
    for e in events:
        e["ts"] = TS
    fx = json.load(open(os.path.join(REPO, "data", "fixtures", "fixtures.json"), encoding="utf-8"))["fixtures"][0]
    events += L.build_events({fx["ref"]: {"keep": True, "scope": "PUBLIC", "flags": [], "reason": ""}}, {}, [fx])[0]
    info = json.load(open(os.path.join(REPO, "data", "fixtures", "museum-info.json"), encoding="utf-8"))["entries"]
    events += LI.events_for(info[0], ts=TS) + LI.events_for(info[3], ts=TS)   # INFO-0001 (validated below), INFO-0004 (not yet)
    by = S.by_object(events)
    def person_validated(ref, seq):
        r, _ = L.current_record(by[ref])
        return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "RecordValidated", "ts": TS, "actor": PERSON,
                "payload": {"proposal_seq": None, "decision": "validated_as_imported", "record_after": r, "role": ["Curator"]}}
    events.append({"id": "M0012PROP:0003", "objectId": "M0012PROP", "seq": 3, "type": "MetadataProposed", "ts": TS, "actor": {"type": "agent", "id": "folio", "display": "Folio"},
                   "payload": {"proposal": {"title": {"value": "Œuvre M0012PROP"}}}, "agent": {"name": "Folio"}})
    events.append(person_validated("M0010PERSON", 3))
    events.append(person_validated("INFO-0001", 4))
    events.append(person_validated("M0011PUBLIC", 3))
    r11, _ = L.current_record(by["M0011PUBLIC"])
    import cachet_v0 as C
    d = C.licences(C.decide(r11), r11, False, "mba")
    events.append(C.make_event("M0011PUBLIC", by["M0011PUBLIC"] + [events[-1]], d, {"isSynthetic": False, "source_museum": "mba"}))
    events.append({"id": "M0011PUBLIC:0005", "objectId": "M0011PUBLIC", "seq": 5, "type": "Published", "ts": TS, "actor": P.SAGA_ACTOR, "payload": {"corpus_version": "pub-2026-10-05"}})
    return events


def write_side_files():
    os.makedirs(TMP, exist_ok=True)
    json.dump({"objects": [{"ref": "M0008POOL", "prepared": TS}]}, open(S.POOL_FILE, "w", encoding="utf-8"))
    json.dump({"objects": [{"ref": "M0009OPEN", "licence": "CC BY-SA"}]}, open(S.OPEN_LICENCE_FILE, "w", encoding="utf-8"))


def args(**kw):
    a = types.SimpleNamespace(limit=0, reserve=30, info=False, skip_watch=False, rights="all")
    for k, v in kw.items():
        setattr(a, k, v)
    return a


def main():
    write_side_files()
    events = store(); by = S.by_object(events)
    checks = []
    def check(name, ok, detail=""):
        checks.append((name, ok)); print(("ok   " if ok else "FAIL ") + name + (f"  {detail}" if detail and not ok else ""))

    # 1. the split today reads the store with the sequence's gate
    sp = S.split(by)
    check("today: the public object is public", sp["object"]["public"] == 1)
    check("today: the person's validated object waits for rights", sp["object"]["validated — rights to decide"] == 1)
    check("today: nine objects are fresh, one waits for the curator with a proposal", sp["object"]["fresh (imported)"] == 9 and sp["object"]["proposed — waiting for the curator"] == 1, dict(sp["object"]))
    check("today: the fixture is counted apart", sum(sp["fixture"].values()) == 1)
    check("today: INFO-0001 is ready for the sequence, INFO-0004 fresh", sp["info"]["ready — the sequence publishes next"] == 1 and sp["info"]["fresh (imported)"] == 1, dict(sp["info"]))

    # 2. who is chosen, who is left alone (reserve 1 so one pool-eligible object stays fresh)
    chosen, skipped = S.choose(by, args(reserve=1))
    check("chosen: the right six objects", chosen == ["M0002PD", "M0003PD", "M0004DEP", "M0005UND", "M0006INC", "M0007WATCH"], chosen)
    check("untouched: fixture, pool, open licence, person, info, reserve, a pending proposal", all(skipped[k] >= 1 for k in (
        "fixture (the scripted stories)", "in the demo pool", "open-licence photograph (kept for the stage)", "a person already touched it",
        "practical information (use --info)", "reserved for the demo pool (--reserve)", "an assistant's proposal is waiting for the curator (the demo pool)")), dict(skipped))
    check("v0.1.2 the object with a pending proposal is never chosen", "M0012PROP" not in chosen)
    check("the already-public object is never chosen", "M0011PUBLIC" not in chosen)
    chosen_w, _ = S.choose(by, args(reserve=1, skip_watch=True))
    check("--skip-watch leaves the watch record alone", "M0007WATCH" not in chosen_w and len(chosen_w) == 5)
    chosen_i, _ = S.choose(by, args(reserve=1, info=True))
    check("--info adds the unvalidated entry only", "INFO-0004" in chosen_i and "INFO-0001" not in chosen_i)
    chosen_l, sk_l = S.choose(by, args(reserve=1, limit=2))
    check("--limit caps deterministically", chosen_l == ["M0002PD", "M0003PD"] and sk_l["beyond --limit"] == 4)
    chosen_r, _ = S.choose(by, args(reserve=0))
    check("--reserve 0 takes the pool-eligible ones too", "M0001PD" in chosen_r and "M0002PD" in chosen_r)

    # 3. the events
    evs = S.staged_events("M0003PD", by["M0003PD"], "all", TS)
    v, r = evs[0], evs[1]
    check("validation: carried over by the migration actor, not a person", v["type"] == "RecordValidated" and v["actor"]["type"] == "system" and v["actor"]["id"] == "migration")
    check("validation: decision carried_over with the basis stated", v["payload"]["decision"] == "carried_over" and v["payload"]["carried_over"] is True
          and v["payload"]["basis"]["source_record"].endswith("M0003PD") and "Joconde" in v["payload"]["basis"]["previous_catalogue"])
    check("validation: record_after is the stand-in record (holder MNAR, source kept)", v["payload"]["record_after"]["museum_name"] == L.DEMO_INSTITUTION
          and v["payload"]["record_after"]["source_museum"] == "musée des beaux-arts")
    check("rights: the Rights agent's own event (actor, rule version, PUBLIC_DOMAIN R4)", r["type"] == "RightsDetermined" and r["actor"]["id"] == "cachet"
          and r["payload"]["rule"] == "R4" and r["payload"]["rights_status"] == "PUBLIC_DOMAIN" and r["payload"]["rule_version"].startswith("cachet-policy"))
    check("sequence numbers continue without a gap", [e["seq"] for e in evs] == [3, 4] and v["id"] == "M0003PD:0003")
    evs_dep = S.staged_events("M0004DEP", by["M0004DEP"], "all", TS)
    check("deposit (13 Oct): decided by copyright - PUBLIC_DOMAIN R4, the deposit recorded, a loan needs the owner",
          evs_dep[1]["payload"]["rights_status"] == "PUBLIC_DOMAIN" and evs_dep[1]["payload"]["rule"] == "R4" and evs_dep[1]["payload"]["basis"].get("deposit") == "Dépôt de l'État"
          and evs_dep[1]["payload"]["exhibition_code"] == "EXHIBIT_NEEDS_DEPOSITOR", evs_dep[1]["payload"].get("rights_status"))
    check("--rights publishable writes no decision for an undetermined object", len(S.staged_events("M0005UND", by["M0005UND"], "publishable", TS)) == 1)
    check("--rights none writes only the validation", len(S.staged_events("M0003PD", by["M0003PD"], "none", TS)) == 1)
    evs_info = S.staged_events("INFO-0004", by["INFO-0004"], "all", TS)
    check("info: website actor, no second rights decision (R0 already there)", len(evs_info) == 1 and "site web" in evs_info[0]["actor"]["display"])

    # 4. what the sequence then does - read with its own gate
    new, after, actions = S.simulate(by, chosen, "all")
    check("sequence: publishes the public-domain, deposited and in-copyright texts (4)", actions["publish"] == 4, dict(actions))
    check("sequence: the deposit is not blocked at rights (13 Oct)", actions["blocked: rights_BLOCKED_DEPOT"] == 0, dict(actions))
    check("sequence: undetermined blocked at rights", actions["blocked: rights_UNDETERMINED"] == 1, dict(actions))
    check("sequence: watch record waits for a reader", actions["blocked: provenance_unread"] == 1, dict(actions))
    check("after: split moves to the lanes", after["object"]["ready — the sequence publishes next"] == 4 and after["object"]["validated — rights blocked (officer)"] == 1
          and after["object"]["validated — provenance to read"] == 1 and after["object"]["fresh (imported)"] == 3, dict(after["object"]))
    g = P.gate(by["M0003PD"] + new["M0003PD"])
    check("gate: validated_seq and rights_seq are the new events", g["ready"] and g["validated_seq"] == 3 and g["rights_seq"] == 4)
    doc_rec = P.current_record(by["M0003PD"] + new["M0003PD"])
    check("the public copy would be built from the carried-over record", doc_rec.get("title") == "Œuvre M0003PD" and doc_rec.get("museum_name") == L.DEMO_INSTITUTION)

    # 5. idempotent: after the run, nothing is left to carry
    by2 = {ref: by[ref] + new.get(ref, []) for ref in by}
    chosen2, skipped2 = S.choose(by2, args(reserve=1))
    check("second run finds nothing to carry over", chosen2 == [] and skipped2["already validated"] == 6, (chosen2, dict(skipped2)))

    # 6. the measures cannot mistake it for a person's decision
    check("no carried-over event has a person actor", all(e["actor"].get("type") != "person" for evs_ in new.values() for e in evs_))
    check("decision value is none the Workbench counts as accepted / edited / returned", all(e["payload"]["decision"] not in ("accepted_as_is", "edited", "accepted", "correction", "returned")
          for evs_ in new.values() for e in evs_ if e["type"] == "RecordValidated"))

    # 7. the command line, offline
    import subprocess, tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
        for e in events:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}      # Windows: the child's console code page is not UTF-8
    out = subprocess.run([sys.executable, os.path.join(DATA, "stage_collection.py"), "--plan", "--reserve", "1", "--events-file", f.name],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    check("--plan runs offline and reports the sequence's actions", out.returncode == 0 and "6 objects chosen" in (out.stdout or "") and "plan only: nothing written" in (out.stdout or "")
          and "blocked: rights_UNDETERMINED" in (out.stdout or ""), (out.stdout or "")[-800:] + (out.stderr or "")[-800:])
    out2 = subprocess.run([sys.executable, os.path.join(DATA, "stage_collection.py"), "--events-file", f.name],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    check("--status alone writes nothing and shows the table", out2.returncode == 0 and "The collection today" in (out2.stdout or "") and "chosen" not in (out2.stdout or ""), (out2.stdout or "")[-400:] + (out2.stderr or "")[-400:])
    os.unlink(f.name)

    # 8. the real files are never touched
    check("the real demo pool and open-licence list are untouched (12 Oct: this test once overwrote them on the dev box)",
          all(_state(p) == BEFORE[p] for p in REAL_FILES) and S.POOL_FILE.startswith(TMP) and S.OPEN_LICENCE_FILE.startswith(TMP))
    shutil.rmtree(TMP, ignore_errors=True)

    n_ok = sum(1 for _, ok in checks if ok)
    print(f"\n{n_ok}/{len(checks)} checks ok")
    return 0 if n_ok == len(checks) else 1


if __name__ == "__main__":
    sys.exit(main())
