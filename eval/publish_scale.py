r"""publish_scale.py - publishing at scale: the withdrawal time five times and at volume, then the boundary test (tracker L-09, 19-23 Oct 2026).

  M8  a decision that takes a work out of the public set -> its public copy is gone from the public index: <= 60 s, 5 of 5 runs.
  M9  afterwards no work is public without a Published event justified by today's gate: 0 leaks (public_index_check.py --verify's rule).

One run: the works are taken out - Decide again -> Undetermined with the reason "M8 test", written as the Workbench writes it (the rights
officer's persona, the codes from the rights rule's own licences(), the Workbench's writer rule); the public index is read every 2 s until
each copy is gone (seconds per work); the works are put back - Decide again -> the status each had - and the index is read until each copy
is back. The publishing sequence does the rest by itself, as for any decision. After the runs: the M9 check.
The script never writes the public index (only the sequence does) and never touches a real work unless --real N is given and confirmed.

Dev box, from <repo>\eval (the event store and the public index are private):
    python publish_scale.py --dry-run --each 5     what it would do - reads the store and the index, writes nothing
    python publish_scale.py --each 5               five single runs: one work out and back per run (M8 5 of 5)
    python publish_scale.py --batch 20             one run, up to 20 works out and back together (at volume)
    python publish_scale.py --restore              puts back anything the last run took out (reads publish_scale.json)
    python publish_scale.py --selftest             the offline checks (tests\test_publish_scale.py: fake store, fake index)
Options: --real N (real public works too, up to N - lists them and asks first) · --poll 2 · --timeout 180 · --gap 5 · --busy-ok · --out FILE
Works used by default: the labelled synthetic test records (SYN-...) that are public, current, and free of licences, waiting requests,
the demonstration pool and the evaluation set. Fewer than asked: the run takes what there is and says so; --each uses them in turn.
Interrupted (Ctrl+C or an error): what this run took out is put back at once; if the window was closed, --restore does it.
Not during the panel, a demonstration or a guide evaluation run: a work out is absent from the visitor page and the guide for up to a minute.
"""
from __future__ import annotations
import argparse, datetime, json, os, re, statistics, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
for _p in (os.path.join(REPO, "data"), os.path.join(REPO, "src", "functions"), os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from load_events import now_iso, current_record                                        # noqa: E402 - the data scripts' clock and record (no Azure at import)
import publishing                                                                       # noqa: E402 - the sequence's own rule (decide)
import cachet_v0 as cachet                                                              # noqa: E402 - the rights rule's licences() and deposit reading
import public_index_check as pic                                                        # noqa: E402 - the M9 tool: its index client, public_docs, events_for
from seed_museum_history import JULIEN, POOL_FILE, EVAL_FILE, _refs_from, by_object, latest, meta_of   # noqa: E402 - the persona as the Workbench signs it

VERSION = "publish-scale-v1.0.1-2026-10-19"   # v1.0.1 (unit 42): Decide again carries the photograph's holder and clearing, as Workbench v5.40
# v1.0 line kept: VERSION = "publish-scale-v1.0-2026-10-14"
OUT = os.path.join(HERE, "publish_scale.json")
TESTS = os.path.join(HERE, "tests", "test_publish_scale.py")
TARGET_S = 60
TEST_PREFIX = "SYN-"
OUT_STATUS = "UNDETERMINED"
# what the Workbench's Confirm override and Decide again may set (main.py v5.29 DECISION_STATUSES) - the test compares the two
DECISION_STATUSES = ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "UNDETERMINED", "QUARANTINE_IMAGE_RIGHTS", "PENDING_OOC_6_MONTHS", "LICENSED_PUBLIC", "ORPHAN")
LICENCE_TYPES = ("LicenceRequested", "LicenceAssessed", "LicenceIssued", "LicenceDeclined", "LicenceRevoked")
OUT_STATES = ("taking_out", "out", "gone", "putting_back")       # a work in one of these may still be out - --restore looks at it
NOT_RUN = ("planned", "skipped", "not_taken_out")
MAX_EACH, MAX_BATCH, MAX_REAL = 20, 40, 40
SETTLE_S = 8          # after the sequence's Unpublished, before the put-back: its run has finished, so the put-back goes through the timer like any new decision
REASON_OUT = "M8 test (eval/publish_scale.py, run {run}): taken out of the public set to time its withdrawal - the same test puts it back."
REASON_BACK = "M8 test (eval/publish_scale.py, run {run}): put back - {status}, the decision before the test."
UNREACHABLE = ("on the dev box, signed in (az login), the reads are those of ..\\data\\public_index_check.py --verify - "
               "if that one fails too, the sign-in or a role is the cause")
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _seq(e: dict | None) -> int:
    return int((e or {}).get("seq") or 0)


# ----------------------------------------------------------------------------- the decision, as the Workbench's Decide again writes it
def decide_again(prev_ev: dict | None, status: str, reason: str, record: dict, actor: dict = JULIEN) -> dict:
    """The payload of the Workbench's Decide again (main.decide_rights, action override, v5.29+): the decision it replaces read as the
    Workbench reads it, then keep_deposit (the deposit clause, the place, the donor's loan ban and their notes) and licence_codes (the
    codes and the statement, here from cachet_v0.licences - "one rule for the rule's decisions and a person's").
    tests/test_publish_scale.py compares it, field by field, with the Workbench's own code."""
    if status not in cachet.RS:
        raise ValueError(f"Decide again to {status} cannot be written here (no statement in cachet_v0.RS)")
    prev = {**(((prev_ev or {}).get("payload")) or {}), "seq": (prev_ev or {}).get("seq")}
    payload = {"rights_status": status, "rule": "override",
               "rule_version": prev.get("rule_version"), "confirmed_from_seq": prev.get("seq"), "previous_status": prev.get("rights_status"),
               "basis": {"decided_by_person": True, "previous_rule": prev.get("rule")}, "needs_human": False, "escalate_to": None,
               "rightsstatements_uri": prev.get("rightsstatements_uri"),
               "attribution": prev.get("attribution"),
               "note": reason, "note_en": reason, "role": actor.get("roles")}
    clause = cachet.deposit_clause(record)
    if clause:
        payload["basis"]["deposit"] = clause
        payload["note"] = f"{payload['note']} Dépôt : « {clause} » — mention à reproduire dans la documentation ; prêt à un tiers et licences de reproduction " \
                          "commerciale : accord du propriétaire (Code du patrimoine L. 451-9 et s.)."
        payload["note_en"] = f"{payload['note_en']} Deposit: « {clause} » — quote this credit in the documentation; an onward loan and commercial reproduction " \
                             "licences need the owner's agreement (Heritage Code L. 451-9 ff.)."
    place = cachet.placed_at(record)
    if place:
        payload["basis"]["placed_at"] = place
        if clause:
            payload["note"] = f"{payload['note']} Déposé à : {place} — placée hors les murs ; à rappeler avant tout prêt."
            payload["note_en"] = f"{payload['note_en']} Placed at: {place} — held elsewhere; to be recalled before any loan."
        else:
            payload["note"] = f"{payload['note']} Déposé à : {place} — œuvre du musée placée hors les murs ; un prêt relève du musée seul, après rappel de l'œuvre."
            payload["note_en"] = f"{payload['note_en']} Placed at: {place} — the museum's own work, held elsewhere; a loan is the museum's own decision, once the work is recalled."
    ban = cachet.loan_ban_clause(record)
    if ban:
        payload["basis"]["loan_prohibited"] = ban
        payload["note"] = f"{payload['note']} Prêt interdit : « {ban} » — conditions de la donation."
        payload["note_en"] = f"{payload['note_en']} Loans forbidden: « {ban} » — the donor's conditions."
    d = cachet.licences(cachet.Decision(status, "override", dict(payload["basis"])), record, False, None)
    payload["metadata_licence_code"] = d.metadata_licence_code
    payload["media_licence_code"] = d.media_licence_code
    payload["rightsstatements_uri"] = d.rightsstatements_uri
    payload["exhibition_code"] = d.exhibition_code
    payload["media_rights_holder"] = d.media_rights_holder              # v1.0.1 (unit 42): the photograph's holder and clearing, as the Workbench
    payload["media_cleared"] = d.media_cleared                          # v5.40 writes them (cachet_v0 v0.6)
    return payload


def media_of(evs: list[dict]):
    """v1.0.1 (unit 42): the latest MediaAttached payload (None = no photograph) - what the Workbench's media_of and Cachet's latest_record read."""
    media = [e for e in evs if e.get("type") == "MediaAttached"]
    return dict(max(media, key=lambda e: int(e.get("seq") or 0)).get("payload") or {}) if media else None


def decision_event(ref: str, seq: int, payload: dict, actor: dict, ts: str) -> dict:
    return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "RightsDetermined", "ts": ts, "actor": actor,
            "payload": payload, "writtenBy": VERSION}


def write_decision(container, ref: str, payload: dict, actor: dict = JULIEN, ts=now_iso) -> dict:
    """The Workbench's writer rule (main.write_event; data/redecide_rights.write_request): the object's next number read from the
    store, create - never upsert (the ledger is append-only, Z2) - and a number taken by a concurrent writer retried once."""
    rows = container.query_items("SELECT c.seq FROM c WHERE c.objectId = @o", parameters=[{"name": "@o", "value": ref}],
                                 enable_cross_partition_query=True)
    seq = max([_seq(r) for r in rows] + [0]) + 1
    for attempt in (0, 1):
        ev = decision_event(ref, seq + attempt, payload, actor, ts())
        try:
            container.create_item(ev)
            return ev
        except Exception as ex:
            if attempt == 1 or "Conflict" not in type(ex).__name__ + str(ex):
                raise


def ours(rd: dict | None, run: str, phase: str) -> bool:
    """A decision this script wrote in run `run`: phase 'out' (taken out) or 'back' (put back)."""
    if not rd or not str(rd.get("writtenBy") or "").startswith("publish-scale"):
        return False
    words = f"run {run}): " + ("taken out" if phase == "out" else "put back")
    return words in str((rd.get("payload") or {}).get("note") or "")


# ----------------------------------------------------------------------------- the stores: the index is only read; the ledger only through the writer above
class PublicIndex:
    """The PUBLIC index, read with public_index_check.py's client (Search Index Data Reader). Nothing here writes it."""
    def __init__(self):
        self._sc = None

    def _client(self):
        if self._sc is None:
            self._sc = pic.search_client()
        return self._sc

    def public_docs(self) -> list[dict]:
        return pic.public_docs()

    def present(self, refs: list[str]) -> set[str]:
        if not refs:
            return set()
        vals = "|".join(str(r).replace("'", "''") for r in refs)
        res = self._client().search(search_text="*", filter=f"search.in(objectId, '{vals}', '|')", select=["id", "objectId"], top=len(refs) + 10)
        return {d.get("objectId") for d in res}


def read_ledger(container) -> dict[str, list[dict]]:
    """Every event, by object, in order - as the Workbench and seed_museum_history.py read the ledger."""
    return by_object(list(container.query_items("SELECT * FROM c", enable_cross_partition_query=True)))


def m9(index, container, by: dict | None = None) -> dict:
    """The boundary test, public_index_check.py --verify's rule: a public document is justified when its object is public by its events
    (a Published newer than any Unpublished) and the sequence would leave it (nothing) or refresh it (republish); else it is a LEAK."""
    docs = index.public_docs()
    by = read_ledger(container) if by is None else by
    leaks, ok = [], 0
    for d in docs:
        dec = publishing.decide(by.get(d.get("objectId"), []))
        if dec["is_public"] and dec["action"] in ("nothing", "republish"):
            ok += 1
        else:
            leaks.append({"ref": d.get("objectId"), "action": dec["action"], "why": dec["why"]})
    return {"public_docs": len(docs), "justified": ok, "leaks": leaks}


# ----------------------------------------------------------------------------- which works
def kind_of(ref: str, evs: list[dict]) -> str | None:
    """synthetic: a labelled test record (SYN-...); real: a work of the collection; None: anything else (practical information, an
    intake test record, the discovery pool)."""
    m = meta_of(evs)
    reg = (next((e for e in evs if e.get("type") == "ObjectRegistered"), {}) or {}).get("payload") or {}
    if m["record_type"] != "object" or reg.get("isDiscovery"):
        return None
    if m["synthetic"]:
        return "synthetic" if ref.startswith(TEST_PREFIX) else None
    return "real"


def used_before(evs: list[dict]) -> bool:
    return any(e.get("type") == "RightsDetermined" and str(e.get("writtenBy") or "").startswith("publish-scale") for e in evs)


def why_not(ref: str, evs: list[dict], public_ids: set[str], protected: set[str], kind: str) -> str | None:
    """None when the work can be taken out and put back cleanly; else the reason, in a few words."""
    d = publishing.decide(evs)
    if not d["is_public"]:
        return f"not public ({d['why']})"
    if ref not in public_ids:
        return "no copy in the public index"
    if d["action"] != "nothing":
        return f"the sequence has work to do on it ({d['action']}: {d['why']})"
    rd = latest(evs, "RightsDetermined")
    status = ((rd or {}).get("payload") or {}).get("rights_status")
    if not rd or status not in DECISION_STATUSES or status not in cachet.RS or status == OUT_STATUS:
        return f"its rights status {status} is not one Decide again can set back"
    if ref in protected:
        return "in the demonstration pool or the evaluation set"
    if any(e.get("type") in LICENCE_TYPES for e in evs):
        return "licences on it (the agent host withdraws open licences while the rights block)"
    req = max([_seq(e) for e in evs if e.get("type") == "AssistantsRequested"] + [0])
    done = max([_seq(e) for e in evs if e.get("type") in ("AssistantsCompleted", "MetadataProposed")] + [0])
    if req > done:
        return "a request is waiting for the agent host"
    actor = rd.get("actor") if isinstance(rd.get("actor"), dict) else {}
    if kind == "real" and actor.get("type") != "agent" and not used_before(evs):
        return "a person's own decision stands on it (its note would be replaced on screen)"
    return None


def choose(by: dict, public_ids: set[str], protected: set[str], mode: str, n: int, real_n: int) -> dict:
    """The works for the runs: the synthetic test records first, then - only with --real N - up to N real works, those this test used
    before first, so repeated sessions touch the same few. --batch: one round of up to n works; --each: n rounds of one, in turn."""
    syn, real, skipped, real_skipped = [], [], [], {}
    for ref in sorted(by):
        kind = kind_of(ref, by[ref])
        if kind is None or (kind == "real" and not real_n):
            continue
        why = why_not(ref, by[ref], public_ids, protected, kind)
        if why:
            if kind == "synthetic":
                skipped.append({"ref": ref, "why": why})
            elif ref in public_ids:
                real_skipped[why] = real_skipped.get(why, 0) + 1
            continue
        (syn if kind == "synthetic" else real).append(ref)
    real.sort(key=lambda r: (not used_before(by[r]), r))
    distinct = syn[:n] + real[:min(real_n, max(0, n - len(syn[:n])))]
    rounds = ([distinct] if distinct else []) if mode == "batch" else ([[distinct[i % len(distinct)]] for i in range(n)] if distinct else [])
    return {"synthetic_public": syn, "real_available": len(real), "skipped": skipped, "real_skipped": real_skipped,
            "works": distinct, "rounds": rounds, "reused": mode == "each" and 0 < len(distinct) < n}


# ----------------------------------------------------------------------------- the record of a run (written after every step)
def save(path: str, state: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    for attempt in range(5):                                     # Windows: a scanner holding the file a moment
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.2)


def load(path: str) -> dict | None:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def still_out(state: dict | None) -> list[dict]:
    return [w for w in (state or {}).get("works") or [] if w.get("state") in OUT_STATES]


def shown(path: str) -> str:
    try:
        return os.path.relpath(path, REPO)
    except ValueError:
        return path


def local_hms(ts: str | None) -> str:
    try:
        return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone().strftime("%H:%M:%S")
    except (TypeError, ValueError):
        return "--:--:--"


def secs_between(a: str | None, b: str | None) -> float | None:
    try:
        ta = datetime.datetime.fromisoformat(str(a).replace("Z", "+00:00")); tb = datetime.datetime.fromisoformat(str(b).replace("Z", "+00:00"))
        return round((tb - ta).total_seconds(), 1)
    except (TypeError, ValueError):
        return None


def sec(x) -> str:
    return "-" if x is None else f"{x} s"


def refs_text(refs: list[str], most: int = 10) -> str:
    return ", ".join(refs[:most]) + (f" and {len(refs) - most} more" if len(refs) > most else "")


class Ctx:
    """What a run needs - the live stores by default, fakes in the offline tests."""
    def __init__(self, a, container, index, clock, sleep, ts, say=print):
        self.a, self.container, self.index, self.clock, self.sleep, self.ts, self.say = a, container, index, clock, sleep, ts, say
        self.state: dict = {}

    def save(self):
        if not self.a.dry_run:
            save(self.a.out, self.state)


# ----------------------------------------------------------------------------- one run: out, gone, back
def take_out(ctx: Ctx, works: list[dict]) -> None:
    run = ctx.state["run_id"]
    many = len(works) > 3
    for w in works:
        evs = pic.events_for(ctx.container, w["ref"])
        rd = latest(evs, "RightsDetermined")
        d = publishing.decide(evs)
        if not d["is_public"] or d["action"] != "nothing" or not rd:
            w.update(state="skipped", note=f"no longer public and current ({d['action']}: {d['why']})"); ctx.save(); continue
        record, _ = current_record(evs)
        record = {**record, "_media": media_of(evs)}                    # v1.0.1 (unit 42): the photograph, as the Workbench passes it
        status = (rd.get("payload") or {}).get("rights_status")
        payload = decide_again(rd, OUT_STATUS, REASON_OUT.format(run=run), record)
        probe = publishing.decide(evs + [decision_event(w["ref"], max(_seq(e) for e in evs) + 1, payload, JULIEN, ctx.ts())])
        if probe["action"] != "withdraw":
            w.update(state="skipped", note=f"the sequence would not withdraw it ({probe['action']}: {probe['why']})"); ctx.save(); continue
        w.update(state="taking_out", before={"status": status, "rd_id": rd.get("id"), "rd_seq": _seq(rd)})
        ctx.save()                                                     # the intent first: a window closed now still leaves --restore a trace
        ev = write_decision(ctx.container, w["ref"], payload, ts=ctx.ts)
        w["t_out"] = ctx.clock()
        w.update(state="out", out={"event_id": ev["id"], "seq": ev["seq"], "written_utc": ev["ts"]})
        ctx.save()
        if not many:
            ctx.say(f"  {w['ref']:<16} out   {local_hms(ev['ts'])}  Decide again -> {OUT_STATUS} (seq {ev['seq']}) - reading the index until the copy is gone")
    done = [w for w in works if w.get("state") == "out"]
    if many and done:
        ctx.say(f"  {len(done)} works out from {local_hms(done[0]['out']['written_utc'])} to {local_hms(done[-1]['out']['written_utc'])}  "
                f"Decide again -> {OUT_STATUS} - reading the index until the copies are gone")


def wait_index(ctx: Ctx, works: list[dict], want_present: bool, t_key: str, field: str, quiet: bool = False) -> None:
    """Read the public index every --poll seconds until each work's copy is gone (want_present False) or back (True); a work's seconds
    run from its decision to the reading that saw the change - an upper bound, within one poll."""
    pending = [w for w in works if t_key in w]
    many, word = len(pending) > 3, ("back" if want_present else "gone")
    say = (lambda *_: None) if quiet else ctx.say
    t0 = ctx.clock(); t_end = t0 + ctx.a.timeout; told = t0
    while pending:
        t = ctx.clock()
        try:
            seen = ctx.index.present([w["ref"] for w in pending])
        except Exception as ex:                                  # a failed reading is not a result: read again until the timeout
            say(f"  the index could not be read ({type(ex).__name__}: {str(ex)[:120]}) - reading again")
            if ctx.clock() >= t_end:
                break
            ctx.sleep(ctx.a.poll); continue
        changed = [w for w in pending if (w["ref"] in seen) == want_present]
        for w in changed:
            w[field] = round(t - w[t_key], 1); pending.remove(w)
            if not many:
                say(f"  {w['ref']:<16} {word}  after {w[field]:5.1f} s")
        if changed:
            ctx.save(); told = t
            if many:
                lo, hi = min(w[field] for w in changed), max(w[field] for w in changed)
                say(f"  {len(changed)} {word} after {lo:.1f}{'' if lo == hi else f'-{hi:.1f}'} s: {refs_text([w['ref'] for w in changed], 6)}")
        if not pending or ctx.clock() >= t_end:
            break
        if t - told >= 30:
            say(f"  ... {len(pending)} not {word} yet, {t - t0:.0f} s"); told = t
        ctx.sleep(ctx.a.poll)
    for w in pending:
        w[field] = None
        say(f"  {w['ref']:<16} NOT {word} after {ctx.a.timeout:.0f} s")


def wait_ledger(ctx: Ctx, works: list[dict], etype: str, after_key: str, field: str) -> None:
    """Wait for the sequence's own event (Unpublished / Published) newer than our decision - the state the next step starts from - and
    keep its delay after the decision, by the ledger's two timestamps."""
    pending = [w for w in works if (w.get(after_key) or {}).get("seq")]
    t_end = ctx.clock() + min(ctx.a.timeout, 90)
    while pending:
        for w in list(pending):
            try:
                evs = pic.events_for(ctx.container, w["ref"])
            except Exception as ex:
                ctx.say(f"  the ledger could not be read for {w['ref']} ({type(ex).__name__}) - reading again"); continue
            hit = [e for e in evs if e.get("type") == etype and _seq(e) > w[after_key]["seq"]]
            if hit:
                w[field] = {"seq": _seq(hit[0]), "ts": hit[0].get("ts"), "seconds": secs_between(w[after_key]["written_utc"], hit[0].get("ts"))}
                pending.remove(w)
        if not pending or ctx.clock() >= t_end:
            break
        ctx.sleep(ctx.a.poll)
    for w in pending:
        w[field] = None


def put_back(ctx: Ctx, works: list[dict], by_restore: bool = False) -> None:
    """The reverse decision: Decide again -> the status the work had, as the Workbench writes it - only while this run's take-out is
    still the latest decision; a newer decision by anyone else stands and is reported."""
    run = ctx.state["run_id"]
    many = len(works) > 3
    for w in works:
        if w.get("state") not in OUT_STATES:
            continue
        evs = pic.events_for(ctx.container, w["ref"])
        rd = latest(evs, "RightsDetermined")
        if ours(rd, run, "back"):
            w.update(state="restored" if by_restore else "back_written", back={"event_id": rd.get("id"), "seq": _seq(rd), "written_utc": rd.get("ts")})
            ctx.save(); continue
        if not ours(rd, run, "out"):
            if _seq(rd) == (w.get("before") or {}).get("rd_seq"):
                w.update(state="not_taken_out", note="the take-out never reached the ledger - nothing to put back")
            else:
                who = ((rd or {}).get("actor") or {}).get("display") or ((rd or {}).get("actor") or {}).get("id") or "?"
                w.update(state="left", note=f"a newer decision stands ({((rd or {}).get('payload') or {}).get('rights_status')} by {who}, seq {_seq(rd)}) - not put back")
            ctx.save(); ctx.say(f"  {w['ref']:<16} {w['note']}"); continue
        if ctx.a.dry_run:
            ctx.say(f"  {w['ref']:<16} would be put back: Decide again -> {w['before']['status']}"); continue
        record, _ = current_record(evs)
        record = {**record, "_media": media_of(evs)}                    # v1.0.1 (unit 42): the photograph, as the Workbench passes it
        w["state"] = "putting_back"; ctx.save()
        ev = write_decision(ctx.container, w["ref"], decide_again(rd, w["before"]["status"], REASON_BACK.format(run=run, status=w["before"]["status"]), record), ts=ctx.ts)
        w["t_back"] = ctx.clock()
        w.update(state="restored" if by_restore else "back_written", back={"event_id": ev["id"], "seq": ev["seq"], "written_utc": ev["ts"]})
        ctx.save()
        if not many:
            ctx.say(f"  {w['ref']:<16} put back  {local_hms(ev['ts'])}  Decide again -> {w['before']['status']} (seq {ev['seq']})"
                    + ("" if by_restore else " - reading the index until the copy is back"))
    back = [w for w in works if w.get("t_back") is not None and w.get("state") in ("restored", "back_written")]
    if many and back:
        ctx.say(f"  {len(back)} works put back at {local_hms(back[-1]['back']['written_utc'])}  Decide again -> the status each had"
                + ("" if by_restore else " - reading the index until the copies are back"))


def one_round(ctx: Ctx, works: list[dict]) -> None:
    take_out(ctx, works)
    out = [w for w in works if w.get("state") == "out"]
    wait_index(ctx, out, False, "t_out", "gone_s")
    for w in out:
        if w.get("gone_s") is not None:
            w["state"] = "gone"
    wait_ledger(ctx, [w for w in out if w.get("gone_s") is not None], "Unpublished", "out", "unpublished")
    if any(w.get("gone_s") is not None for w in out):
        ctx.sleep(SETTLE_S)
    put_back(ctx, out)
    back = [w for w in out if w.get("state") == "back_written"]
    wait_index(ctx, back, True, "t_back", "back_s")
    for w in back:
        if w.get("back_s") is not None and w.get("gone_s") is not None:
            w["state"] = "back"
    wait_ledger(ctx, [w for w in back if w.get("back_s") is not None], "Published", "back", "published")
    for w in works:
        w.pop("t_out", None); w.pop("t_back", None)
    ctx.save()


# ----------------------------------------------------------------------------- the table
def verdict(w: dict) -> str:
    st, g, b = w.get("state"), w.get("gone_s"), w.get("back_s")
    if st in NOT_RUN:
        return "not run" + (f" - {w['note']}" if w.get("note") else "")
    if st in OUT_STATES:
        return "STILL OUT - run --restore"
    if st == "left":
        return ("withdrawal yes - " if g is not None and g <= TARGET_S else "") + str(w.get("note"))
    if st == "restored":
        return ("withdrawal yes - " if g is not None and g <= TARGET_S else "") + "interrupted, put back"
    if g is None:
        return f"NO - not gone in {w.get('timeout_s', 0):.0f} s"
    if g > TARGET_S:
        return f"NO - gone after {g:.0f} s"
    if b is None:
        return f"withdrawal yes - NOT back in {w.get('timeout_s', 0):.0f} s"
    if b > TARGET_S:
        return f"withdrawal yes - back after {b:.0f} s"
    return "yes"


def summary(state: dict) -> dict:
    ran = [w for w in state["works"] if w.get("out")]
    gone = [w["gone_s"] for w in ran if w.get("gone_s") is not None]
    back = [w["back_s"] for w in ran if w.get("back_s") is not None]
    within_g = sum(1 for x in gone if x <= TARGET_S)
    within_b = sum(1 for x in back if x <= TARGET_S)
    complete = state.get("state") == "done" and bool(ran)
    met = complete and within_g == len(ran) and (len(ran) >= 5 if state["mode"] == "each" else True)
    return {"timed": len(ran), "gone_within_60s": within_g, "back_within_60s": within_b,
            "gone_median_s": round(statistics.median(gone), 1) if gone else None, "gone_max_s": max(gone) if gone else None,
            "back_median_s": round(statistics.median(back), 1) if back else None, "back_max_s": max(back) if back else None,
            "complete": complete, "m8_met": met}


def table(state: dict) -> list[str]:
    lines = [f"== M8 withdrawal time - publishing at scale - {VERSION} - run {state['run_id']} ({state['mode']} {state['asked']}) ==",
             f"{'run':>3}  {'work':<16} {'status':<15} {'out at':>8}  {'gone (s)':>8}  {'ledger (s)':>10}  {'back (s)':>8}  within 60 s?"]
    fmt = lambda x, n=8: f"{x:{n}.1f}" if isinstance(x, (int, float)) else f"{'-':>{n}}"
    for w in state["works"]:
        lines.append(f"{w['run']:>3}  {w['ref']:<16} {str((w.get('before') or {}).get('status') or '-'):<15} "
                     f"{local_hms((w.get('out') or {}).get('written_utc')):>8}  {fmt(w.get('gone_s'))}  {fmt((w.get('unpublished') or {}).get('seconds'), 10)}  "
                     f"{fmt(w.get('back_s'))}  {verdict(w)}")
    lines.append(f"gone/back: the public index read every {state.get('poll_s', 2):g} s after the decision; ledger: the decision's and the sequence's "
                 "Unpublished timestamps (the plan's two events)")
    s = state["summary"]; n = s["timed"]
    if state["mode"] == "each":
        lines.append(f"M8 withdrawal: {s['gone_within_60s']} of {n} runs gone within 60 s (median {sec(s['gone_median_s'])}, slowest {sec(s['gone_max_s'])})"
                     f" - target <= 60 s, 5 of 5: " + ("MET" if s["m8_met"] else "NOT MET" if s["complete"] and n >= 5 else
                                                     "not complete - not a 5 of 5" if not s["complete"] else "fewer than 5 runs - not a 5 of 5"))
    else:
        lines.append(f"M8 at volume: {s['gone_within_60s']} of {n} works gone within 60 s in one batch (median {sec(s['gone_median_s'])}, slowest {sec(s['gone_max_s'])})"
                     + (" - every one within the minute" if s["m8_met"] else " - NOT every one within the minute" if s["complete"] else " - not complete"))
    lines.append(f"republication: {s['back_within_60s']} of {n} {'runs' if state['mode'] == 'each' else 'works'} back within 60 s"
                 f" (median {sec(s['back_median_s'])}, slowest {sec(s['back_max_s'])})")
    lines.append("works: " + state["works_note"])
    if state.get("busy_ok") and (state.get("pending_before") or (state.get("m9_before") or {}).get("leaks")):
        lines.append(f"measured with --busy-ok: the sequence had {len(state.get('pending_before') or [])} object(s) of its own to act on and the boundary test "
                     f"{len((state.get('m9_before') or {}).get('leaks') or [])} leak(s) before the run")
    m = state.get("m9_after")
    if m:
        before = (state.get("m9_before") or {}).get("public_docs")
        lines.append(f"M9 boundary test (after): {m['public_docs']} public document(s), {m['justified']} justified by a Published event and today's gate; "
                     f"LEAKS: {len(m['leaks'])}" + (f" (before: {before})" if before is not None and before != m["public_docs"] else ""))
        for lk in m["leaks"][:20]:
            lines.append(f"  LEAK {lk['ref']}: the sequence would {lk['action']} ({lk['why']})")
    out = sorted({w["ref"] for w in still_out(state)})
    if out:
        lines.append(f"STILL OUT: {', '.join(out)} - python publish_scale.py --restore")
    left = sorted({w["ref"] for w in state["works"] if w.get("state") == "left"})
    if left:
        lines.append(f"LEFT AS DECIDED SINCE (a newer decision by someone else stands): {', '.join(left)}")
    return lines


# ----------------------------------------------------------------------------- main
def args_of(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--each", type=int, metavar="N", help="N single runs, one work each (5 = M8's 5 of 5)")
    g.add_argument("--batch", type=int, metavar="N", help="one run with up to N works together (at volume)")
    g.add_argument("--restore", action="store_true", help="put back anything the last run took out (reads --out)")
    g.add_argument("--selftest", action="store_true", help="the offline checks (tests/test_publish_scale.py)")
    ap.add_argument("--dry-run", action="store_true", help="read the store and the index, print what would be done, write nothing")
    ap.add_argument("--real", type=int, default=0, metavar="N", help="also real public works, up to N (lists them and asks first)")
    ap.add_argument("--poll", type=float, default=2.0, help="seconds between two readings of the public index (default 2)")
    ap.add_argument("--timeout", type=float, default=180.0, help="seconds to wait for a copy to go or come back (default 180)")
    ap.add_argument("--gap", type=float, default=5.0, help="--each: seconds between runs, plus a spread so the runs meet the 30 s timer at different points")
    ap.add_argument("--busy-ok", action="store_true", help="run even if the sequence has work of its own or the boundary test finds a leak first (said beside the result)")
    ap.add_argument("--out", default=OUT, help="the run's record (default eval/publish_scale.json)")
    a = ap.parse_args(argv)
    for name, top in (("each", MAX_EACH), ("batch", MAX_BATCH)):
        v = getattr(a, name)
        if v is not None and not 1 <= v <= top:
            ap.error(f"--{name} takes 1 to {top}")
    if not 0 <= a.real <= MAX_REAL:
        ap.error(f"--real takes 0 to {MAX_REAL}")
    if a.restore and a.real:
        ap.error("--restore puts back what the last run took out; --real does not apply")
    if a.poll <= 0 or a.timeout <= 0 or a.gap < 0:
        ap.error("--poll and --timeout must be above 0, --gap 0 or more")
    return a


def restore(ctx: Ctx) -> int:
    try:
        state = load(ctx.a.out)
    except (OSError, ValueError) as ex:
        ctx.say(f"{shown(ctx.a.out)} cannot be read ({type(ex).__name__}) - look at it: it lists the works and the status each had"); return 2
    if state is None:
        ctx.say(f"no {shown(ctx.a.out)} - nothing to put back"); return 0
    ctx.state = state
    out = still_out(state)
    unseen = [w for w in state.get("works") or [] if w.get("state") == "restored" and not w.get("copy_back") and w not in out]
    ctx.say(f"{VERSION} - restore - run {state.get('run_id')} ({state.get('mode')} {state.get('asked')}) - {len(out)} work(s) possibly out"
            + (f", {len(unseen)} put back earlier to confirm" if unseen else "") + (" - DRY RUN" if ctx.a.dry_run else ""))
    if not out and not unseen:
        ctx.say("nothing to put back - every work of the last run is back or was left with its reason"); return 0
    if out:
        put_back(ctx, out, by_restore=True)
    else:
        ctx.say("nothing left out - reading the index for the copies put back earlier")
    if ctx.a.dry_run:
        ctx.say("dry run: nothing written"); return 0
    watch = [w for w in out if w.get("state") == "restored"] + unseen
    for w in watch:
        w["t_back"] = ctx.clock()
    wait_index(ctx, watch, True, "t_back", "restored_back_s", quiet=True)
    for w in state.get("works") or []:
        w.pop("t_back", None); w.pop("t_out", None)
    for w in watch:
        w["copy_back"] = w.get("restored_back_s") is not None
    state["restored_utc"] = ctx.ts()
    state["m9_after_restore"] = m9(ctx.index, ctx.container)
    ctx.save()
    for w in out + unseen:
        ctx.say(f"  {w['ref']:<16} {w['state']:<14} " + ("copy back in the public index" if w.get("copy_back")
                                                          else "copy not back yet - the sequence publishes it on a coming tick" if w["state"] == "restored"
                                                          else str(w.get("note") or "")))
    m = state["m9_after_restore"]
    ctx.say(f"M9 boundary test: {m['public_docs']} public document(s), {m['justified']} justified; LEAKS: {len(m['leaks'])}")
    ctx.say(f"written {shown(ctx.a.out)} - keep this")
    return 0 if not still_out(state) and not m["leaks"] and all(w.get("copy_back") for w in watch) else 1


def main(argv=None, *, container=None, index=None, clock=time.monotonic, sleep=time.sleep, ts=now_iso, ask=input,
         pool_file=POOL_FILE, eval_file=EVAL_FILE, say=print) -> int:
    a = args_of(argv)
    if a.selftest:
        import runpy
        try:
            runpy.run_path(TESTS, run_name="__main__")
        except SystemExit as ex:
            return int(ex.code or 0)
        return 0
    if container is None:
        from load_events import get_container
        container = get_container(create=False)
    index = index or PublicIndex()
    ctx = Ctx(a, container, index, clock, sleep, ts, say)
    if a.restore:
        try:
            return restore(ctx)
        except Exception as ex:
            say(f"stopped: {type(ex).__name__}: {str(ex)[:200]} - {UNREACHABLE}; the record still lists what is out - run --restore again"); return 1

    mode, n = ("each", a.each) if a.each else ("batch", a.batch)
    try:
        last = load(a.out)
    except (OSError, ValueError) as ex:
        say(f"{shown(a.out)} cannot be read ({type(ex).__name__}) - works may be out; look at it, or move it away, before a new run"); return 2
    if still_out(last):
        say(f"the last run ({last.get('run_id')}) may have left {len(still_out(last))} work(s) out: {', '.join(w['ref'] for w in still_out(last))}")
        if not a.dry_run:
            say("first: python publish_scale.py --restore"); return 2
    try:
        by = read_ledger(container)
        docs = index.public_docs()
    except Exception as ex:
        say(f"could not read the event store or the public index: {type(ex).__name__}: {str(ex)[:200]}")
        say(f"{UNREACHABLE} - nothing was written"); return 2
    public_ids = {d.get("objectId") for d in docs}
    protected = _refs_from(pool_file) | _refs_from(eval_file)
    pending = sorted(ref for ref, evs in by.items() if publishing.decide(evs)["action"] != "nothing")
    m9_before = m9(index, container, by)
    pick = choose(by, public_ids, protected, mode, n, a.real)
    syn, works = pick["synthetic_public"], pick["works"]
    real_used = [r for r in works if r not in syn]
    say(f"{VERSION} - {mode} {n}{' - DRY RUN, nothing is written' if a.dry_run else ''}")
    say(f"public index: {len(docs)} document(s) · event store: {sum(len(v) for v in by.values())} events, {len(by)} objects")
    say(f"the publishing sequence: {len(pending)} object(s) of its own to act on now" + (f" - {', '.join(pending[:8])}{' ...' if len(pending) > 8 else ''}" if pending else "")
        + " (it starts 20 runs every 30 s)")
    say(f"M9 before: {m9_before['public_docs']} public document(s), {m9_before['justified']} justified; LEAKS: {len(m9_before['leaks'])}")
    for lk in m9_before["leaks"][:10]:
        say(f"  LEAK {lk['ref']}: the sequence would {lk['action']} ({lk['why']})")
    say(f"synthetic test records ({TEST_PREFIX}...) public and free to use: {len(syn)}" + (f" - {refs_text(syn, 20)}" if syn else ""))
    for s in pick["skipped"]:
        say(f"  not used: {s['ref']:<10} {s['why']}")
    if a.real:
        say(f"real works allowed: up to {a.real} - {pick['real_available']} public and free to use" + (f"; not used: {pick['real_skipped']}" if pick["real_skipped"] else ""))
    else:
        say("real works: never (no --real)")
    if not works:
        say("nothing to run: no work is public and free to use" + ("" if a.real else
            f" - a {TEST_PREFIX} test record goes public only once a curator validates it in the Workbench (each one's reason is above); or --real N (asks first)"))
        return 2
    kinds = " + ".join(x for x in (f"{len(syn[:n])} synthetic test record(s)" if syn else "", f"{len(real_used)} real - asks first" if real_used else "") if x)
    if mode == "batch" and len(works) < n:
        works_note = f"{n} asked, {len(works)} available ({kinds}) - the batch took {len(works)}, not {n}"
    elif pick["reused"]:
        works_note = (f"{n} runs on {len(works)} work(s) used in turn ({', '.join(works)}) - only {len(works)} public and free to use ({kinds})")
    else:
        works_note = f"{len(works)} work(s) ({kinds}): {refs_text(works)}"
    say("plan: " + works_note)
    if mode == "batch" and len(works) > 20:
        say("  the sequence starts 20 runs every 30 s - works beyond the 20th wait one tick; that is part of what this measures")
    titles = {ref: str((meta_of(by[ref])["record"].get("title") or ""))[:60] for ref in works}
    in_runs = {ref: [i for i, rnd in enumerate(pick["rounds"], 1) if ref in rnd] for ref in works}
    listed = works if a.dry_run else works[:5]
    for ref in listed:
        st = ((latest(by[ref], "RightsDetermined") or {}).get("payload") or {}).get("rights_status")
        runs = in_runs[ref]
        when = f"run {runs[0]}" if len(runs) == 1 else f"runs {', '.join(map(str, runs))}"
        say(f"  {when}: {ref:<16} {st:<15} « {titles[ref]} » -> Decide again {OUT_STATUS} (the sequence would withdraw it), then back to {st}")
    if len(works) > len(listed):
        say(f"  ... {len(works) - len(listed)} more work(s), the same way")
    per_round = 2 * (15 + 8) + SETTLE_S + (a.gap + 11 if mode == "each" else 60 if len(works) > 20 else 0)
    say(f"time: about {max(1, round(len(pick['rounds']) * per_round / 60 + 0.4))} minute(s) - each way waits for the sequence's 30 s timer (15 s on average) and its run")
    busy = False
    if pending and not a.busy_ok:
        say(f"WAIT: the sequence has {len(pending)} object(s) of its own to act on - the times would include its queue; run again when "
            "..\\data\\public_index_check.py --pending shows none, or add --busy-ok to measure anyway")
        busy = True
    if m9_before["leaks"] and not a.busy_ok:
        say("WAIT: a leak BEFORE the test is not the test's - look at it first (..\\data\\public_index_check.py --verify), or add --busy-ok")
        busy = True
    ex_payload = decide_again(latest(by[works[0]], "RightsDetermined"), OUT_STATUS, REASON_OUT.format(run="<run>"), meta_of(by[works[0]])["record"])
    say(f"as written (actor {JULIEN['display']}, {', '.join(JULIEN['roles'])}, {JULIEN['mode']} sign-in): RightsDetermined "
        + json.dumps({k: ex_payload[k] for k in ("rights_status", "rule", "metadata_licence_code", "media_licence_code", "exhibition_code", "note")}, ensure_ascii=False))
    if a.dry_run:
        say("dry run: nothing written - the same command without --dry-run runs it"); return 0
    if busy:
        return 2
    if real_used:
        say(f"\n--real {a.real}: these {len(real_used)} REAL work(s) - seen by visitors - leave the public index for up to a minute each, then come back:")
        for ref in real_used:
            say(f"  {ref:<16} « {titles[ref]} »")
        say("Each gets two rights decisions in Julien Costa's name with the reason \"M8 test\". A person's decision stands: the rights rule will not")
        say("re-decide these works again (redecide_rights.py skips them) and rights_counts.py counts them as decided by a person.")
        if str(ask(f"type REAL {len(real_used)} to go on (anything else stops) > ")).strip() != f"REAL {len(real_used)}":
            say("stopped - nothing written"); return 2
        works_note = works_note.replace(f"{len(real_used)} real - asks first", f"{len(real_used)} real, confirmed")

    if last is not None and os.path.exists(a.out):
        keep = os.path.join(os.path.dirname(os.path.abspath(a.out)), f"publish_scale-{last.get('run_id') or 'previous'}.json")
        os.replace(a.out, keep)
        say(f"the previous record kept as {shown(keep)}")
    stamp = re.sub(r"[^0-9]", "", ts())[:14]
    ctx.state = {"version": VERSION, "run_id": f"{stamp[:8]}-{stamp[8:]}", "mode": mode, "asked": n, "started_utc": ts(), "state": "running",
                 "publishing_sequence_rules": publishing.SAGA_VERSION, "timer_s": 30, "starts_per_tick": 20, "poll_s": a.poll, "timeout_s": a.timeout,
                 "busy_ok": bool(a.busy_ok), "pending_before": pending, "m9_before": m9_before, "works_note": works_note,
                 "targets": {"synthetic_public": syn, "real_used": real_used, "reused": pick["reused"], "skipped": pick["skipped"]},
                 "works": [{"run": i, "ref": ref, "kind": "real" if ref in real_used else "synthetic", "title": titles[ref], "state": "planned", "timeout_s": a.timeout}
                           for i, rnd in enumerate(pick["rounds"], 1) for ref in rnd]}
    ctx.save()
    say(f"\nrun {ctx.state['run_id']} started - its record: {shown(a.out)}")
    code = 0
    try:
        for i, rnd in enumerate(pick["rounds"], 1):
            if mode == "each" and i > 1:
                ctx.sleep(a.gap + (i * 7) % 23)
            say(f"-- run {i} of {len(pick['rounds'])}")
            this = [w for w in ctx.state["works"] if w["run"] == i]
            one_round(ctx, this)
            if mode == "each" and any(w.get("out") and w.get("gone_s") is None for w in this) and i < len(pick["rounds"]):
                for w in ctx.state["works"]:
                    if w["run"] > i:
                        w.update(state="skipped", note="not started - the sequence did not answer the run before")
                ctx.save()
                say(f"the sequence did not take the copy away in {a.timeout:.0f} s - the remaining runs are not started "
                    "(runbook: 'The publishing sequence does nothing')")
                ctx.state["state"] = "stopped"
                break
        if ctx.state["state"] == "running":
            ctx.state["state"] = "done"
    except (Exception, KeyboardInterrupt) as ex:
        interrupted = isinstance(ex, KeyboardInterrupt)
        say("")
        say(f"{'interrupted' if interrupted else 'stopped by an error: ' + type(ex).__name__ + ': ' + str(ex)[:200]} - putting back what this run took out")
        ctx.state["state"] = "interrupted" if interrupted else "error"
        try:
            put_back(ctx, still_out(ctx.state), by_restore=True)
        except Exception as ex2:
            say(f"  could not put everything back ({type(ex2).__name__}: {str(ex2)[:160]}) - python publish_scale.py --restore")
        code = 130 if interrupted else 1
    for w in ctx.state["works"]:
        w.pop("t_out", None); w.pop("t_back", None)
    ctx.state["finished_utc"] = ts()
    ctx.state["summary"] = summary(ctx.state)
    if code == 0:
        ctx.state["m9_after"] = m9(index, container)
    ctx.save()
    say("")
    for line in table(ctx.state):
        say(line)
    if code:
        say("what was put back returns on the sequence's next tick (30 s); check: python publish_scale.py --restore")
    elif still_out(ctx.state) or ctx.state["m9_after"]["leaks"] or any(
            w.get("state") == "left" or (w.get("out") and (w.get("gone_s") is None or w.get("back_s") is None)) for w in ctx.state["works"]):
        code = 1
    say(f"written {shown(a.out)} - keep the table")
    return code


if __name__ == "__main__":
    sys.exit(main())
