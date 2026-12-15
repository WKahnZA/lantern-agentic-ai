"""Offline checks for eval/publish_scale.py - no Azure, no network, no real file.
Run: python eval/tests/test_publish_scale.py        (or: python eval/publish_scale.py --selftest)

A fake event store and a fake public index, and a fake publishing sequence that runs function_app.py's timer and orchestration
(every 30 s, 20 starts per tick, one run per object, the read-again after acting) with the sequence's REAL rules
(publishing.fold_candidates, decide, public_document). Pins: the decision is the Workbench's Decide again (compared with the
Workbench's own code, read from src/workbench/app/main.py); the writer rule; the timing (5 single runs, a batch beyond one tick, a
sequence that does not answer); the restore after an interruption, a closed window and a newer decision; real works refused without
--real and its confirmation; a dry run writes nothing; the boundary test is public_index_check.py --verify's rule.
Every file it writes is in a temporary folder; the real eval/publish_scale.json, data/demo and data/eval are never opened.
"""
from __future__ import annotations
import ast, contextlib, datetime, io, json, os, re, shutil, sys, tempfile, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
for _p in (EVAL, os.path.join(REPO, "data"), os.path.join(REPO, "src", "functions"), os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import publish_scale as ps                    # noqa: E402
import publishing                             # noqa: E402
import public_index_check as pic              # noqa: E402
import cachet_v0 as cachet                    # noqa: E402
from public_doc import record_to_doc          # noqa: E402
MAIN = os.path.join(REPO, "src", "workbench", "app", "main.py")
FIXTURES = os.path.join(REPO, "data", "fixtures", "fixtures.json")

results: list[bool] = []
def check(name: str, cond, detail="") -> None:
    results.append(bool(cond))
    print(("ok   " if cond else "FAIL ") + name + (f"  -- {str(detail)[:600]}" if detail and not cond else ""))


# ----------------------------------------------------------------------------- the fakes
class Conflict(Exception):
    pass


class Killed(BaseException):
    """A closed window: nothing in the script may catch it."""


class FakeContainer:
    """The event store as the scripts query it: the four query shapes they use, create (never upsert), a conflict on a taken id."""
    def __init__(self):
        self.items: dict[str, dict] = {}
        self.created: list[str] = []
        self.before_create = None                       # a hook: raise from inside a write (before it lands)
        self.after_create = None                        # a hook: raise once the write has landed

    def add(self, ev: dict) -> None:                    # the world's own writers (setup, the sequence, a person)
        self.items[ev["id"]] = json.loads(json.dumps(ev))

    def events(self, ref: str) -> list[dict]:
        return sorted((dict(e) for e in self.items.values() if e["objectId"] == ref), key=lambda e: e["seq"])

    def next_seq(self, ref: str) -> int:
        return max([e["seq"] for e in self.items.values() if e["objectId"] == ref] + [0]) + 1

    def query_items(self, query, parameters=None, partition_key=None, enable_cross_partition_query=False):
        p = {x["name"]: x["value"] for x in (parameters or [])}
        q = " ".join(query.split()); evs = [json.loads(json.dumps(e)) for e in self.items.values()]
        if q == "SELECT * FROM c":
            return evs
        if q == "SELECT * FROM c WHERE c.objectId = @id":
            return [e for e in evs if e["objectId"] == p["@id"]]
        if q == "SELECT c.seq FROM c WHERE c.objectId = @o":
            return [{"seq": e["seq"]} for e in evs if e["objectId"] == p["@o"]]
        if q == "SELECT * FROM c WHERE ARRAY_CONTAINS(@t, c.type)":
            return [e for e in evs if e["type"] in p["@t"]]
        raise AssertionError(f"a query the store does not know: {q}")

    def create_item(self, body):
        if self.before_create:
            hook, self.before_create = self.before_create, None
            raise hook
        if body["id"] in self.items:
            raise Conflict("(Conflict) Entity with the specified id already exists")
        self.items[body["id"]] = json.loads(json.dumps(body))    # what Cosmos keeps: JSON
        self.created.append(body["id"])
        if self.after_create:
            hook, self.after_create = self.after_create, None
            raise hook
        return body


class FakeIndex:
    def __init__(self):
        self.docs: dict[str, dict] = {}

    def public_docs(self) -> list[dict]:
        return [{"id": d["id"], "objectId": d["objectId"], "title": d.get("title") or "", "rights_status": d.get("rights_status") or "",
                 "corpus_version": d.get("corpus_version") or ""} for d in self.docs.values()]

    def present(self, refs) -> set:
        return {r for r in refs if r in self.docs}


class ReadOnlyIndex:
    """What the script is given: reading only - it has no way to write the public index."""
    def __init__(self, idx: FakeIndex):
        self.public_docs, self.present = idx.public_docs, idx.present


class FakeSequence:
    """function_app.py, condensed: a timer every 30 s (on the clock's multiples of 30) runs fold_candidates and starts at most 20 runs,
    never two on one object, never an answered decision again; a run takes `run_s` seconds, then decides, acts (copy + Published, or
    removal + Unpublished, or PublicationBlocked), reads the decision again and continues as new (at most two more rounds)."""
    def __init__(self, world, run_s=4.0, tick=30.0, starts=20, down=False):
        self.w, self.run_s, self.tick, self.starts, self.down = world, run_s, tick, starts, down
        self.next_tick = (int(world.t // tick) + 1) * tick
        self.handled, self.inflight, self.running, self.done = set(), {}, [], set()
        self.started = 0

    def advance(self, t: float) -> None:
        while True:
            fin = min(self.running, key=lambda r: r[0])[0] if self.running else None
            nxt = min(x for x in (self.next_tick, fin) if x is not None)
            if nxt > t:
                return
            if fin is not None and fin <= self.next_tick:
                job = min(self.running, key=lambda r: r[0]); self.running.remove(job); self.finish(*job)
            else:
                at = self.next_tick; self.next_tick += self.tick
                if not self.down:
                    self.scan(at)

    def scan(self, now: float) -> None:
        rows = [{"objectId": e["objectId"], "type": e["type"], "seq": e["seq"], "ts": e["ts"],
                 **({"doc_schema": e["payload"]["doc_schema"]} if "doc_schema" in (e.get("payload") or {}) else {})}
                for e in self.w.store.items.values() if e["type"] in publishing.DECISION_TYPES + publishing.SAGA_TYPES]
        started = 0
        for c in publishing.fold_candidates(rows):
            if started >= self.starts:
                break
            iid = f"pub-{c['ref']}-{c['seq']}"
            if iid in self.handled or iid in self.done:
                continue
            if c["ref"] in self.inflight:
                continue
            self.inflight[c["ref"]] = iid; self.running.append((now + self.run_s, c["ref"], iid, 0)); started += 1; self.started += 1

    def write(self, ref, etype, payload, now):
        self.w.store.add({"id": f"{ref}:{self.w.store.next_seq(ref):04d}", "objectId": ref, "seq": self.w.store.next_seq(ref), "type": etype,
                          "ts": self.w.iso(now), "actor": publishing.SAGA_ACTOR, "payload": payload, "writtenBy": publishing.SAGA_VERSION})

    def finish(self, now, ref, iid, rnd) -> None:
        evs = self.w.store.events(ref)
        d = publishing.decide(evs)
        if d["action"] in ("publish", "republish"):
            doc = publishing.public_document(ref, evs, record_to_doc)
            self.w.index.docs[ref] = doc
            self.write(ref, "Published", publishing.published_payload(ref, d, doc, iid, self.w.iso(now)), now)
        elif d["action"] == "withdraw":
            self.w.index.docs.pop(ref, None)
            self.write(ref, "Unpublished", publishing.unpublished_payload(ref, d, publishing.safe_key(ref), iid, self.w.iso(now)), now)
        else:
            if not d.get("ready"):
                self.write(ref, "PublicationBlocked", publishing.blocked_payload(ref, d, iid, self.w.iso(now)), now)
            self.done.add(iid); self.inflight.pop(ref, None); return
        after = publishing.decide(self.w.store.events(ref))
        if after["action"] != "nothing" and rnd < 2:
            self.running.append((now + self.run_s, ref, iid, rnd + 1)); return
        self.done.add(iid); self.inflight.pop(ref, None)


class World:
    BASE = datetime.datetime(2026, 10, 19, 12, 0, 0, tzinfo=datetime.timezone.utc)

    def __init__(self, t0=1000.0, **seq_kw):
        self.t = float(t0); self.store = FakeContainer(); self.index = FakeIndex(); self.seq = FakeSequence(self, **seq_kw)
        self.hooks: list[tuple[float, BaseException]] = []
        self.sleeps = 0

    def iso(self, t=None) -> str:
        return (self.BASE + datetime.timedelta(seconds=self.t if t is None else t)).isoformat()

    def clock(self) -> float:
        return self.t

    def ts(self) -> str:
        return self.iso()

    def sleep(self, s: float) -> None:
        self.sleeps += 1
        self.t += s; self.seq.advance(self.t)
        for h in list(self.hooks):
            if self.t >= h[0]:
                self.hooks.remove(h); raise h[1]

    def run_for(self, s: float) -> None:
        end = self.t + s
        while self.t < end:
            self.sleep(1.0)


# ----------------------------------------------------------------------------- the collection, as events
SYSTEM = {"type": "system", "id": "loader", "display": "Dataset loader (load_events.py)"}
AGENT = {"type": "agent", "id": "cachet", "display": "Cachet - assistant droits et licences (niveau 3)"}
MARGAUX = {"type": "person", "id": "margaux@demo", "display": "Margaux Delaunay", "roles": ["Curator"], "mode": "simulated"}
with open(FIXTURES, encoding="utf-8") as _f:
    FX = {f["ref"]: f for f in json.load(_f)["fixtures"]}
MNAR = "Musée National des Arts Réunis"


def real_record(ref, title, legal="propriété de l'Etat ; achat", deposit="", source="musée des Augustins", **more):
    return {"ref": ref, "title": title, "author": "VERNET Claude-Joseph (1714-1789)", "date": "1770", "domain": "peinture", "group": "peinture",
            "museum_name": MNAR, "museum_key": MNAR + " — Paris", "source_museum": source, "legal_status": legal, "deposit": deposit,
            "inventory": f"INV {ref}", "pop_url": f"https://pop.example/{ref}", **more}


def add_object(world: World, ref: str, record: dict, synthetic=False, status="PUBLIC_DOMAIN", validated=True, public=True, info=False,
               decided_by=AGENT, extra=()) -> None:
    def ev(etype, payload, actor=SYSTEM):
        seq = world.store.next_seq(ref)
        world.store.add({"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": etype, "ts": world.iso(world.t - 3600 + seq), "actor": actor, "payload": payload})
    ev("ObjectRegistered", {"ref": ref, "inventory": record.get("inventory"), "museum": MNAR, "isSynthetic": synthetic, "isStandIn": not synthetic,
                            **({"record_type": "info"} if info else {})})
    ev("MetadataImported", {"record": dict(record, **({"record_type": "info"} if info else {})), "isSynthetic": synthetic, "scope": "PUBLIC",
                            "provenance_watch": [], "rights_status": "NOT_CLEARED", "source_museum": None if synthetic else record.get("source_museum")})
    if status:
        d = cachet.licences(cachet.Decision(status, "R4", {}), record, synthetic, None)
        ev("RightsDetermined", {"rights_status": status, "rule": "R4", "rule_version": cachet.RULE_VERSION, "basis": {}, "needs_human": False,
                                "metadata_licence_code": d.metadata_licence_code, "media_licence_code": d.media_licence_code,
                                "rightsstatements_uri": d.rightsstatements_uri, "exhibition_code": d.exhibition_code,
                                "attribution": cachet.ATTRIBUTION_SYN if synthetic else "Source : base Joconde (test)", "decidedBy": "cachet"}, decided_by)
    if validated:
        ev("RecordValidated", {"decision": "accepted_as_is", "record_after": dict(record, **({"record_type": "info"} if info else {}))}, MARGAUX)
    for etype, payload in extra:
        ev(etype, payload)
    if public:
        evs = world.store.events(ref)
        d = publishing.decide(evs)
        assert d["action"] == "publish", (ref, d)
        doc = publishing.public_document(ref, evs, record_to_doc)
        world.index.docs[ref] = doc
        ev("Published", publishing.published_payload(ref, d, doc, f"pub-{ref}-setup", world.iso()), publishing.SAGA_ACTOR)


def syn(n: int) -> str:
    return f"SYN-{n:04d}"


def syn_record(n: int) -> dict:
    base = FX.get(syn(n)) or dict(FX["SYN-0006"], ref=syn(n), title=f"Objet d'essai {n}", inventory=f"MNAR 2026.9.{n}")
    return dict(base, ref=syn(n))


def run(world: World, argv: list[str], tmp: str, ask=None, pool=(), evalset=()):
    """main() on the fakes; the record, the pool and the evaluation set in the temporary folder - never the real ones."""
    pool_f, eval_f = os.path.join(tmp, "demo-set.json"), os.path.join(tmp, "echo_questions.json")
    json.dump({"objects": [{"ref": r} for r in pool]}, open(pool_f, "w", encoding="utf-8"))
    json.dump([{"ref": r} for r in evalset], open(eval_f, "w", encoding="utf-8"))
    lines: list[str] = []
    asked: list[str] = []
    def _ask(prompt=""):
        asked.append(prompt)
        return ask(prompt) if ask else ""
    out = os.path.join(tmp, "publish_scale.json")
    code = ps.main(argv + ["--out", out], container=world.store, index=ReadOnlyIndex(world.index), clock=world.clock, sleep=world.sleep,
                   ts=world.ts, ask=_ask, pool_file=pool_f, eval_file=eval_f, say=lines.append)
    state = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else None
    return code, lines, state, asked


def mine(world: World) -> list[dict]:
    return [e for e in world.store.items.values() if str(e.get("writtenBy") or "").startswith("publish-scale")]


def by_type(world: World, ref: str, etype: str) -> list[dict]:
    return [e for e in world.store.events(ref) if e["type"] == etype]


TMP = tempfile.mkdtemp(prefix="publish-scale-test-")
def tmpdir(name: str) -> str:
    d = os.path.join(TMP, name); os.makedirs(d, exist_ok=True); return d


try:
    # ------------------------------------------------------------------------- 1 the decision is the Workbench's Decide again
    src = open(MAIN, encoding="utf-8").read(); tree = ast.parse(src)
    FUNCS = {"_fold", "states_deposit", "_clauses", "_field", "_key", "holding_museum", "_names_one_of", "deposit_place", "deposit_received",
             "_owner_credit", "_names_depositor", "deposit_clause", "placed_at", "loan_ban_clause", "keep_deposit", "licence_codes",
             "photo_policy", "studio_credit", "photo_rights"}                       # unit 42 (Workbench v5.40): the photograph's rights
    CONSTS = {"DECISION_STATUSES", "RIGHTS_TEXT_OK", "EXHIBITION", "RS_URI", "PERSONAS", "PHOTO_HOLDERS", "PHOTO_POLICIES", "PHOTO_OPEN_WORDS"}
    body = [n for n in tree.body if (isinstance(n, ast.FunctionDef) and n.name in FUNCS)
            or (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in CONSTS for t in n.targets))]
    wb: dict = {"re": re, "unicodedata": unicodedata, "os": os}
    exec(compile(ast.Module(body=body, type_ignores=[]), MAIN, "exec"), wb)
    fn = lambda name: next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)
    assigned = lambda f, name: next(n.value for n in ast.walk(f) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets))
    route_payload = assigned(fn("decide_rights"), "payload")
    writer_actor = assigned(fn("write_event"), "actor")
    login_user = next(n.value for n in ast.walk(fn("login")) if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)
                      and isinstance(n.targets[0].slice, ast.Constant) and n.targets[0].slice.value == "user" and isinstance(n.value, ast.Dict))
    expr = lambda node, names: eval(compile(ast.Expression(node), MAIN, "eval"), dict(names))
    check("all of the Workbench's pieces found in main.py: Decide again's payload, keep_deposit, licence_codes, the writer's actor, the persona login",
          FUNCS <= set(wb) and CONSTS <= set(wb) and isinstance(route_payload, ast.Dict) and isinstance(writer_actor, ast.Dict))
    session = expr(login_user, {"p": wb["PERSONAS"]["julien"], "persona": "julien"})
    check("the actor is the Workbench's own for the rights officer's persona (Julien Costa, RightsOfficer, simulated sign-in)",
          expr(writer_actor, {"user": session}) == ps.JULIEN, (expr(writer_actor, {"user": session}), ps.JULIEN))
    check("Decide again's statuses are the Workbench's (DECISION_STATUSES)", tuple(wb["DECISION_STATUSES"]) == ps.DECISION_STATUSES, wb["DECISION_STATUSES"])

    def workbench_payload(prev_ev, status, reason, record):
        prev = {**prev_ev["payload"], "seq": prev_ev["seq"], "ts": prev_ev["ts"], "actor": prev_ev["actor"], "by_person": prev_ev["actor"].get("type") == "person"}
        p = expr(route_payload, {"new_status": status, "action": "override", "prev": prev, "reason": reason, "user": session})
        wb["keep_deposit"](p, record); wb["licence_codes"](p, record)
        return p
    grid = {"SYN-0004 (a deposit received)": FX["SYN-0004"], "SYN-0006 (happy path)": FX["SYN-0006"], "SYN-0007 (a third party's photograph)": FX["SYN-0007"],
            "SYN-0005 (image rights)": FX["SYN-0005"],
            "a work placed elsewhere": real_record("R1", "Paysage", legal="propriété de la commune ; achat ; Toulouse ; musée des Augustins", deposit="dépôt ; Toulouse ; chambre de commerce"),
            "the State's work deposited here": real_record("R2", "Paysage de Provence", legal="propriété de l'Etat ; achat", deposit="dépôt ; Toulouse ; musée des Augustins"),
            "a donor's loan ban": real_record("R3", "Portrait", legal="propriété privée personne morale ; interdiction de prêt et de dépôt ; Chantilly ; musée Condé", source="musée Condé"),
            "a plain work": real_record("R4", "Marine")}
    diffs = []
    for label, rec in grid.items():
        for before in ("PUBLIC_DOMAIN", "IN_COPYRIGHT", "QUARANTINE_IMAGE_RIGHTS", "LICENSED_PUBLIC", "PENDING_OOC_6_MONTHS"):
            prev_ev = {"seq": 7, "ts": "2026-10-14T10:00:00+00:00", "actor": AGENT,
                       "payload": {"rights_status": before, "rule": "R4", "rule_version": cachet.RULE_VERSION, "attribution": "Source : test",
                                   "rightsstatements_uri": cachet.RS[before]}}
            out = ps.decide_again(prev_ev, "UNDETERMINED", ps.REASON_OUT.format(run="r1"), rec)
            want = workbench_payload(prev_ev, "UNDETERMINED", ps.REASON_OUT.format(run="r1"), rec)
            out_ev = {"seq": 8, "ts": "2026-10-14T10:01:00+00:00", "actor": ps.JULIEN, "payload": out}
            back = ps.decide_again(out_ev, before, ps.REASON_BACK.format(run="r1", status=before), rec)
            want_back = workbench_payload(out_ev, before, ps.REASON_BACK.format(run="r1", status=before), rec)
            if out != want or back != want_back:
                diffs.append((label, before, {k: (out.get(k), want.get(k)) for k in set(out) | set(want) if out.get(k) != want.get(k)},
                              {k: (back.get(k), want_back.get(k)) for k in set(back) | set(want_back) if back.get(k) != want_back.get(k)}))
    check(f"the take-out and the put-back are, field by field, what the Workbench's Decide again writes ({len(grid)} records x 5 statuses: deposit, place, loan ban, photographs)",
          not diffs, diffs[:2])
    # unit 42: a museum photograph under the studio-owned policy - the put-back keeps its holder and clearing, as the Workbench writes them
    _old42 = os.environ.get("MUSEUM_PHOTO_POLICY"); os.environ["MUSEUM_PHOTO_POLICY"] = "studio-owned"
    try:
        rec42 = {**real_record("R5", "Vue du port"), "_media": {"rights_holder": "museum", "credit": "Atelier MNAR"}}
        out42 = {"seq": 8, "ts": "2026-10-14T10:01:00+00:00", "actor": ps.JULIEN, "payload": ps.decide_again(None, "UNDETERMINED", ps.REASON_OUT.format(run="r1"), rec42)}
        back42 = ps.decide_again(out42, "PUBLIC_DOMAIN", ps.REASON_BACK.format(run="r1", status="PUBLIC_DOMAIN"), rec42)
        want42 = workbench_payload(out42, "PUBLIC_DOMAIN", ps.REASON_BACK.format(run="r1", status="PUBLIC_DOMAIN"), rec42)
    finally:
        if _old42 is None: os.environ.pop("MUSEUM_PHOTO_POLICY", None)
        else: os.environ["MUSEUM_PHOTO_POLICY"] = _old42
    check('a museum photograph is cleared again on the put-back (holder museum, cleared), field by field as the Workbench v5.40 writes it',
          back42 == want42 and back42["media_rights_holder"] == "museum" and back42["media_cleared"] is True and out42["payload"]["media_cleared"] is False
          and ps.media_of([{"type": "MediaAttached", "seq": 2, "payload": {"a": 1}}, {"type": "MediaAttached", "seq": 3, "payload": {"b": 2}}]) == {"b": 2} and ps.media_of([]) is None)
    syn4_out = ps.decide_again({"seq": 5, "payload": {"rights_status": "PUBLIC_DOMAIN", "rule": "R4"}}, "UNDETERMINED", ps.REASON_OUT.format(run="x"), FX["SYN-0004"])
    check("the take-out blocks the text and the photograph, says undetermined, keeps the deposit's credit and its travel rule, and says 'M8 test'",
          syn4_out["metadata_licence_code"] == "TEXT_BLOCKED" and syn4_out["media_licence_code"] == "MEDIA_BLOCKED" and syn4_out["rights_status"] == "UNDETERMINED"
          and syn4_out["rightsstatements_uri"].endswith("/UND/1.0/") and syn4_out["basis"].get("deposit") and syn4_out["exhibition_code"] == "EXHIBIT_NEEDS_DEPOSITOR"
          and syn4_out["note"].startswith("M8 test") and syn4_out["note_en"].startswith("M8 test"), syn4_out)

    # ------------------------------------------------------------------------- 2 the sequence's rule reads it as intended
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    evs = w.store.events("SYN-0006"); rd = [e for e in evs if e["type"] == "RightsDetermined"][-1]
    out_ev = ps.decision_event("SYN-0006", 6, ps.decide_again(rd, "UNDETERMINED", "M8 test", syn_record(6)), ps.JULIEN, w.ts())
    d_out = publishing.decide(evs + [out_ev])
    unp = {"id": "SYN-0006:0007", "objectId": "SYN-0006", "seq": 7, "type": "Unpublished", "ts": w.ts(), "payload": {}}
    back_ev = ps.decision_event("SYN-0006", 8, ps.decide_again(out_ev, "PUBLIC_DOMAIN", "M8 test back", syn_record(6)), ps.JULIEN, w.ts())
    d_back = publishing.decide(evs + [out_ev, unp, back_ev])
    check("publishing.decide: the take-out -> withdraw (rights_UNDETERMINED); the put-back after the Unpublished -> publish",
          d_out["action"] == "withdraw" and "rights_UNDETERMINED" in d_out["blocked_by"] and d_back["action"] == "publish", (d_out["why"], d_back["why"]))

    # ------------------------------------------------------------------------- 3 the writer rule (redecide_rights.write_request's, the Workbench's)
    class SeqContainer:
        def __init__(self, seqs, conflicts=0):
            self.seqs, self.conflicts, self.created, self.upserts = seqs, conflicts, [], 0
        def query_items(self, query, parameters=None, enable_cross_partition_query=False, partition_key=None):
            return [{"seq": s} for s in self.seqs]
        def create_item(self, body):
            if self.conflicts:
                self.conflicts -= 1; raise RuntimeError("(Conflict) Entity with the specified id already exists")
            self.created.append(body)
        def upsert_item(self, body):
            self.upserts += 1
    sc = SeqContainer([1, 2, 3, 5]); e = ps.write_decision(sc, "SYN-0006", {"rights_status": "UNDETERMINED"}, ts=lambda: "T")
    check("one RightsDetermined at the object's next number, the persona as actor, written by this script, create only",
          sc.created == [e] and e["seq"] == 6 and e["id"] == "SYN-0006:0006" and e["type"] == "RightsDetermined" and e["actor"] == ps.JULIEN
          and e["writtenBy"] == ps.VERSION and sc.upserts == 0, e)
    sc2 = SeqContainer([1, 2, 3], conflicts=1); e2 = ps.write_decision(sc2, "SYN-0006", {}, ts=lambda: "T")
    try:
        ps.write_decision(SeqContainer([1], conflicts=2), "SYN-0006", {}, ts=lambda: "T"); raised = False
    except RuntimeError:
        raised = True
    check("a number taken by a concurrent writer: the next one, once; a second collision is raised, never written over",
          e2["seq"] == 5 and len(sc2.created) == 1 and raised)

    # ------------------------------------------------------------------------- 4 which works
    w = World()
    add_object(w, "SYN-0006", syn_record(6), synthetic=True)                                        # public, free -> used
    add_object(w, "SYN-0009", syn_record(9), synthetic=True, validated=False, public=False)         # no curator's signature
    add_object(w, "SYN-0010", syn_record(10), synthetic=True, extra=[("LicenceRequested", {"use": "education"})])
    add_object(w, "SYN-0011", syn_record(11), synthetic=True, extra=[("AssistantsRequested", {"for": "cachet"})])
    add_object(w, "SYN-0012", syn_record(12), synthetic=True)                                       # in the pool (below)
    add_object(w, "MNAR-2026.10.2", real_record("MNAR-2026.10.2", "Lion au serpent"), synthetic=True)   # an intake test record, not SYN-
    add_object(w, "INFO-0001", {"ref": "INFO-0001", "title": "Horaires", "description": "x"}, synthetic=True, status="LICENSED_PUBLIC", info=True)
    add_object(w, "M0001", real_record("M0001", "Marine"))                                          # a real work
    by = ps.read_ledger(w.store); ids = {d["objectId"] for d in w.index.public_docs()}
    pick = ps.choose(by, ids, {"SYN-0012"}, "each", 5, 0)
    why = {s["ref"]: s["why"] for s in pick["skipped"]}
    check("only the labelled test records (SYN-) that are public, current and free: not the unvalidated, the licensed, the one awaiting the host, the pool's",
          pick["synthetic_public"] == ["SYN-0006"] and why.get("SYN-0009", "").startswith("not public") and why.get("SYN-0010", "").startswith("licences")
          and why.get("SYN-0011", "").startswith("a request is waiting") and why.get("SYN-0012", "").startswith("in the demonstration pool"), (pick["synthetic_public"], why))
    check("never real works, practical information or an intake test record without --real; five runs on the one work, in turn",
          pick["works"] == ["SYN-0006"] and pick["rounds"] == [["SYN-0006"]] * 5 and pick["reused"] and pick["real_available"] == 0
          and "M0001" not in why and "INFO-0001" not in why and "MNAR-2026.10.2" not in why, pick)
    pick_r = ps.choose(by, ids, {"SYN-0012"}, "batch", 3, 1)
    check("--real 1 with --batch 3: the one test record first, then at most 1 real work (the intake record and information never)",
          pick_r["works"] == ["SYN-0006", "M0001"] and pick_r["rounds"] == [["SYN-0006", "M0001"]], pick_r["works"])

    # ------------------------------------------------------------------------- 5 timing: five single runs (M8 5 of 5)
    w = World(t0=1000.0)
    add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    add_object(w, "M0001", real_record("M0001", "Marine"))
    code, lines, st, asked = run(w, ["--each", "5"], tmpdir("each5"))
    rows = st["works"] if st else []
    gone = [r.get("gone_s") for r in rows]; back = [r.get("back_s") for r in rows]
    check("--each 5 with one test record public: five runs, all on it, said plainly; no question asked (no real work)",
          code == 0 and [r["ref"] for r in rows] == ["SYN-0006"] * 5 and not asked and "used in turn" in st["works_note"], (code, st and st["works_note"], lines[-12:]))
    check("each copy gone within one tick plus the run (<= 36 s by a 2 s reading) and back the same way; every row 'yes'; M8 5 of 5 MET",
          all(g is not None and 0 < g <= 36 for g in gone) and all(b is not None and 0 < b <= 36 for b in back)
          and all(ps.verdict(r) == "yes" for r in rows) and st["summary"]["m8_met"] and any("5 of 5: MET" in x for x in lines), (gone, back))
    check("the runs meet the 30 s timer at different points (the gap's spread): the times differ", len(set(gone)) >= 3, gone)
    mine5 = sorted(mine(w), key=lambda e: e["seq"])
    check("ten decisions in the ledger, all Julien Costa's with the reason 'M8 test', alternately Undetermined and Public domain; nothing on the real work",
          len(mine5) == 10 and all(e["actor"] == ps.JULIEN and "M8 test" in e["payload"]["note"] for e in mine5)
          and [e["payload"]["rights_status"] for e in mine5] == ["UNDETERMINED", "PUBLIC_DOMAIN"] * 5 and all(e["objectId"] == "SYN-0006" for e in mine5))
    check("the sequence answered each: five Unpublished and five Published, each time read back from the ledger with its delay",
          len(by_type(w, "SYN-0006", "Unpublished")) == 5 and len(by_type(w, "SYN-0006", "Published")) == 6
          and all((r.get("unpublished") or {}).get("seconds") is not None and (r.get("published") or {}).get("seconds") is not None for r in rows))
    check("each put-back waits for the sequence's Unpublished and 8 s more, so it goes through the timer like a rights officer's later decision",
          all(ps.secs_between(r["unpublished"]["ts"], r["back"]["written_utc"]) >= ps.SETTLE_S for r in rows), [(r["unpublished"]["ts"], r["back"]["written_utc"]) for r in rows])
    check("everything back: the copy public, the gate as before (decide: nothing), M9 after: 2 public, 0 leaks, the same count as before",
          "SYN-0006" in w.index.docs and publishing.decide(w.store.events("SYN-0006"))["action"] == "nothing"
          and st["m9_after"]["public_docs"] == 2 and not st["m9_after"]["leaks"] and st["m9_before"]["public_docs"] == 2 and not ps.still_out(st), st.get("m9_after"))
    check("the table: run, work, status, out at, gone (s), ledger (s), back (s), within 60 s?; the last line says where the record is and to paste the table",
          any(x.startswith("run  work") or "within 60 s?" in x for x in lines) and lines[-1].startswith("written ") and lines[-1].endswith("publish_scale.json - keep the table")
          and re.search(r"^\s+1  SYN-0006\s+PUBLIC_DOMAIN\s+\d\d:\d\d:\d\d\s+\d+\.\d\s+\d+\.\d\s+\d+\.\d  yes$", "\n".join(lines), re.M)
          and any(x.startswith("gone/back: the public index read every 2 s") for x in lines), lines[-14:])

    # ------------------------------------------------------------------------- 6 timing at volume: 25 together, 20 starts per tick
    w = World(t0=991.0)                                    # one second after a tick: the worst case for the first 20, a full extra tick for the rest
    for i in range(1, 26):
        add_object(w, syn(100 + i), syn_record(100 + i), synthetic=True)
    code, lines, st, _ = run(w, ["--batch", "25"], tmpdir("batch25"))
    g = sorted(r["gone_s"] for r in st["works"])
    late = [r for r in st["works"] if r["gone_s"] > 60]
    check("--batch 25: the sequence takes 20 per tick - 20 gone within the minute (about 33 s), 5 a tick later (about 63 s) and marked NO",
          len(st["works"]) == 25 and sum(1 for x in g if x <= 36) == 20 and len(late) == 5 and all(60 < r["gone_s"] <= 66 for r in late)
          and all(ps.verdict(r).startswith("NO - gone after") for r in late) and not st["summary"]["m8_met"]
          and any("20 of 25 works gone within 60 s" in x and "NOT every one" in x for x in lines), (g, lines[-6:]))
    check("a batch reports its progress in groups (one line per reading that saw a change), not one line per work",
          any(re.match(r"  20 gone after 3\d\.\d s: SYN-01", x) for x in lines) and any(re.match(r"  5 gone after 6\d\.\d s: ", x) for x in lines)
          and any(x.startswith("  25 works out from ") for x in lines) and not any(x.startswith("  SYN-0101 ") for x in lines), [x for x in lines if x.startswith("  ")][:8])
    check("all 25 back and the ledger answered; a measured miss is a result, not a fault (exit 0, as the other eval runners); M9 after: 25 public, 0 leaks",
          all(r["state"] == "back" for r in st["works"]) and code == 0 and st["m9_after"]["public_docs"] == 25 and not st["m9_after"]["leaks"], (code, st["m9_after"]))
    w = World()
    for i in (6, 9, 10):
        add_object(w, syn(i), syn_record(i), synthetic=True)
    code, lines, st, _ = run(w, ["--batch", "20"], tmpdir("batch20"))
    check("--batch 20 with three test records public: the batch takes 3 and says so plainly",
          code == 0 and len(st["works"]) == 3 and "20 asked, 3 available" in st["works_note"] and "the batch took 3, not 20" in st["works_note"], st and st["works_note"])

    # ------------------------------------------------------------------------- 7 a sequence that does not answer
    w = World(down=True); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    code, lines, st, _ = run(w, ["--each", "1", "--timeout", "40"], tmpdir("down"))
    r = st["works"][0]; last = [e for e in w.store.events("SYN-0006") if e["type"] == "RightsDetermined"][-1]
    check("the sequence silent: a line every 30 s while waiting, 'NO - not gone in 40 s', and the decision is still put back (Public domain again, by this test); exit 1",
          r["gone_s"] is None and ps.verdict(r) == "NO - not gone in 40 s" and last["payload"]["rights_status"] == "PUBLIC_DOMAIN"
          and ps.ours(last, st["run_id"], "back") and code == 1 and not ps.still_out(st) and any(x.startswith("  ... 1 not gone yet, 30 s") for x in lines), (r, code, lines[-14:]))

    w = World(down=True); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    code, lines, st, _ = run(w, ["--each", "3", "--timeout", "20"], tmpdir("down3"))
    check("... with --each 3 the runs after the silent one are not started (said, and the record says stopped); nothing is left out",
          code == 1 and st["state"] == "stopped" and [x["state"] for x in st["works"][1:]] == ["skipped", "skipped"] and len(mine(w)) == 2
          and any("the remaining runs are not started" in x for x in lines) and not ps.still_out(st) and "not complete" in "\n".join(lines), (code, [x["state"] for x in st["works"]]))

    class FlakyIndex(ReadOnlyIndex):
        def __init__(self, idx, fail_at):
            super().__init__(idx); self.calls, self.fail_at, self._present = 0, fail_at, idx.present
            self.present = self._flaky
        def _flaky(self, refs):
            self.calls += 1
            if self.calls in self.fail_at:
                raise RuntimeError("ServiceRequestError: connection reset")
            return self._present(refs)
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    d = tmpdir("flaky"); pool_f, eval_f = os.path.join(d, "p.json"), os.path.join(d, "e.json")
    open(pool_f, "w").write("{}"); open(eval_f, "w").write("[]")
    lines = []
    code = ps.main(["--each", "1", "--out", os.path.join(d, "publish_scale.json")], container=w.store, index=FlakyIndex(w.index, {2, 9}), clock=w.clock,
                   sleep=w.sleep, ts=w.ts, ask=lambda p="": "", pool_file=pool_f, eval_file=eval_f, say=lines.append)
    st = json.load(open(os.path.join(d, "publish_scale.json"), encoding="utf-8"))
    check("a reading of the index that fails (a dropped connection) is read again, not taken as a result: the run completes, gone and back timed",
          code == 0 and st["works"][0]["state"] == "back" and st["works"][0]["gone_s"] and st["works"][0]["back_s"]
          and sum("could not be read" in x for x in lines) == 2, (code, lines[-12:]))

    # ------------------------------------------------------------------------- 8 interrupted (Ctrl+C), a closed window, a newer decision, a lost write
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    w.hooks.append((w.t + 6, KeyboardInterrupt()))
    code, lines, st, _ = run(w, ["--each", "3"], tmpdir("ctrlc"))
    r1 = st["works"][0]
    check("Ctrl+C while the copy is going: put back at once (restored), the later runs never start, exit 130, the record says interrupted",
          code == 130 and r1["state"] == "restored" and [x["state"] for x in st["works"][1:]] == ["planned", "planned"] and st["state"] == "interrupted"
          and any(x.startswith("interrupted") for x in lines), (code, [x["state"] for x in st["works"]]))
    w.run_for(40)
    check("... and the sequence brings the copy back by itself; the gate as before", "SYN-0006" in w.index.docs and publishing.decide(w.store.events("SYN-0006"))["action"] == "nothing")
    n_before = len(w.store.created)
    code2, lines2, st2, _ = run(w, ["--restore"], tmpdir("ctrlc"))
    check("--restore afterwards: nothing left out, nothing written; it reads the index and confirms the copy put back is public again, 0 leaks",
          code2 == 0 and len(w.store.created) == n_before and any("nothing left out" in x for x in lines2) and st2["works"][0]["copy_back"]
          and any("copy back in the public index" in x for x in lines2) and not st2["m9_after_restore"]["leaks"], lines2)
    code3, lines3, _, _ = run(w, ["--restore"], tmpdir("ctrlc"))
    check("... and a second --restore has nothing left to do", code3 == 0 and any("nothing to put back" in x for x in lines3), lines3)

    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    w.hooks.append((w.t + 6, Killed()))
    d = tmpdir("killed")
    try:
        run(w, ["--each", "2"], d); killed = False
    except Killed:
        killed = True
    st = json.load(open(os.path.join(d, "publish_scale.json"), encoding="utf-8"))
    check("a closed window while the copy is going: the record already says the work is out, with the status it had",
          killed and st["works"][0]["state"] == "out" and st["works"][0]["before"]["status"] == "PUBLIC_DOMAIN" and len(ps.still_out(st)) == 1, st["works"][0])
    n_before = len(w.store.created)
    code, lines, _, _ = run(w, ["--each", "5"], d)
    check("a new run refuses while the last one has a work out (writes nothing) and names --restore",
          code == 2 and len(w.store.created) == n_before and any("--restore" in x for x in lines), lines[-3:])
    code, lines, st, _ = run(w, ["--restore"], d)
    lastrd = [e for e in w.store.events("SYN-0006") if e["type"] == "RightsDetermined"][-1]
    check("--restore: Decide again back to Public domain (the Workbench's payload), waits for the copy, then the boundary test - 0 leaks, exit 0",
          code == 0 and st["works"][0]["state"] == "restored" and lastrd["payload"]["rights_status"] == "PUBLIC_DOMAIN" and ps.ours(lastrd, st["run_id"], "back")
          and st["works"][0].get("restored_back_s") is not None and "SYN-0006" in w.index.docs and not st["m9_after_restore"]["leaks"], (code, lines[-6:]))
    n_before = len(w.store.created)
    code, lines, _, _ = run(w, ["--restore"], d)
    check("--restore twice: nothing more is written", code == 0 and len(w.store.created) == n_before and any("nothing to put back" in x for x in lines))

    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    w.hooks.append((w.t + 6, Killed()))
    d = tmpdir("newer")
    try:
        run(w, ["--each", "1"], d)
    except Killed:
        pass
    rd = [e for e in w.store.events("SYN-0006") if e["type"] == "RightsDetermined"][-1]
    w.store.add(ps.decision_event("SYN-0006", w.store.next_seq("SYN-0006"),
                                  dict(ps.decide_again(rd, "IN_COPYRIGHT", "Réclamation reçue", syn_record(6)), note="Réclamation reçue"), ps.JULIEN, w.ts()))
    w.store.items[f"SYN-0006:{w.store.next_seq('SYN-0006') - 1:04d}"]["writtenBy"] = "workbench v5.34"
    n_before = len(w.store.created)
    code, lines, st, _ = run(w, ["--restore"], d)
    check("--restore after a person decided again meanwhile: that decision stands - nothing written, the reason said",
          len(w.store.created) == n_before and st["works"][0]["state"] == "left" and "a newer decision stands (IN_COPYRIGHT by Julien Costa" in st["works"][0]["note"], st["works"][0])

    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    w.store.before_create = Killed()
    d = tmpdir("lost")
    try:
        run(w, ["--each", "1"], d)
    except Killed:
        pass
    code, lines, st, _ = run(w, ["--restore"], d)
    check("a window closed during the take-out's write, before it landed: --restore finds the decision unchanged and writes nothing",
          not mine(w) and st["works"][0]["state"] == "not_taken_out" and code == 0, st["works"][0])
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    w.store.after_create = Killed()
    d = tmpdir("landed")
    try:
        run(w, ["--each", "1"], d)
    except Killed:
        pass
    st0 = json.load(open(os.path.join(d, "publish_scale.json"), encoding="utf-8"))
    code, lines, st, _ = run(w, ["--restore"], d)
    check("... closed just after it landed (the record still says 'taking out'): --restore finds this run's take-out and puts it back",
          st0["works"][0]["state"] == "taking_out" and st["works"][0]["state"] == "restored" and len(mine(w)) == 2 and code == 0, (st0["works"][0]["state"], st["works"][0]["state"]))

    # ------------------------------------------------------------------------- 9 real works: never without --real and its confirmation
    w = World(); add_object(w, "M0001", real_record("M0001", "Marine")); add_object(w, "M0002", real_record("M0002", "Paysage"))
    add_object(w, "M0003", real_record("M0003", "Portrait"))
    code, lines, st, asked = run(w, ["--each", "5"], tmpdir("real0"))
    check("only real works public and no --real: nothing to run, nothing written, no record, no question (exit 2)",
          code == 2 and not w.store.created and st is None and not asked and any("nothing to run" in x for x in lines), lines[-3:])
    code, lines, st, asked = run(w, ["--each", "2", "--real", "2"], tmpdir("real-no"), ask=lambda p: "yes")
    check("--real 2 answered anything but 'REAL 2': stopped, nothing written; the question listed the two works and said a person's decision stands",
          code == 2 and not w.store.created and st is None and asked == ["type REAL 2 to go on (anything else stops) > "]
          and any("M0001" in x for x in lines) and any("will not" in x for x in lines), (code, asked, lines[-6:]))
    code, lines, st, asked = run(w, ["--each", "2", "--real", "2"], tmpdir("real-yes"), ask=lambda p: "REAL 2")
    touched = {e["objectId"] for e in mine(w)}
    check("--real 2 confirmed: exactly two real works out and back (never the third), the record says real and confirmed",
          code == 0 and touched == {"M0001", "M0002"} and all(r["kind"] == "real" and r["state"] == "back" for r in st["works"]) and "real, confirmed" in st["works_note"],
          (code, touched, st and st["works_note"]))
    w2_pick = ps.choose(ps.read_ledger(w.store), {d["objectId"] for d in w.index.public_docs()}, set(), "each", 1, 1)
    check("a later --real session takes the real works this test used before first (so the same few carry its decisions)", w2_pick["works"] == ["M0001"], w2_pick["works"])

    # ------------------------------------------------------------------------- 10 a dry run writes nothing
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    snap_store, snap_index = json.dumps(w.store.items, sort_keys=True), json.dumps(w.index.docs, sort_keys=True, default=str)
    code, lines, st, asked = run(w, ["--dry-run", "--each", "5"], tmpdir("dry"))
    check("--dry-run: the plan, the decision as it would be written, the M9 count - and nothing written: no event, no record, the index unchanged, no question",
          code == 0 and not w.store.created and st is None and json.dumps(w.store.items, sort_keys=True) == snap_store and not asked
          and json.dumps(w.index.docs, sort_keys=True, default=str) == snap_index and any("DRY RUN" in x for x in lines)
          and any(x.startswith("as written (actor Julien Costa") for x in lines) and lines[-1].startswith("dry run: nothing written") and w.sleeps == 0, lines[-4:])
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True); w.hooks.append((w.t + 6, Killed()))
    d = tmpdir("dry-restore")
    try:
        run(w, ["--each", "1"], d)
    except Killed:
        pass
    n_before = len(w.store.created); rec_before = open(os.path.join(d, "publish_scale.json"), encoding="utf-8").read()
    code, lines, st, _ = run(w, ["--restore", "--dry-run"], d)
    check("--restore --dry-run: says what it would put back and writes nothing (the record untouched)",
          code == 0 and len(w.store.created) == n_before and open(os.path.join(d, "publish_scale.json"), encoding="utf-8").read() == rec_before
          and any("would be put back" in x for x in lines), lines[-3:])

    # ------------------------------------------------------------------------- 11 a busy sequence, a leak before, the previous record kept
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    add_object(w, "M0009", real_record("M0009", "Nature morte"), public=False)          # validated and cleared, not yet published: the sequence's own work
    code, lines, st, _ = run(w, ["--each", "1"], tmpdir("busy"))
    check("the sequence has work of its own: the run waits (exit 2, nothing written) and says how to check (--pending)",
          code == 2 and not w.store.created and st is None and any("--pending" in x for x in lines), lines[-4:])
    code, lines, st, _ = run(w, ["--each", "1", "--busy-ok"], tmpdir("busy"))
    check("--busy-ok: measured anyway and said beside the result", code in (0, 1) and any(x.startswith("measured with --busy-ok") for x in lines) and st["busy_ok"], lines[-6:])
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    w.index.docs["M0404"] = {"id": "M0404", "objectId": "M0404", "title": "x", "rights_status": "PUBLIC_DOMAIN", "corpus_version": "pub-2026-10-19"}
    code, lines, st, _ = run(w, ["--each", "1"], tmpdir("leak"))
    check("a leak before the test: the run waits and names it (not the test's)", code == 2 and not w.store.created and any("LEAK M0404" in x for x in lines), lines[-5:])

    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True)
    d = tmpdir("twice")
    _, _, st1, _ = run(w, ["--each", "1"], d)
    _, lines, st2, _ = run(w, ["--batch", "1"], d)
    kept = os.path.join(d, f"publish_scale-{st1['run_id']}.json")
    check("a second run keeps the first one's record (publish_scale-<run>.json) - no measured run is overwritten",
          os.path.exists(kept) and json.load(open(kept, encoding="utf-8"))["run_id"] == st1["run_id"] and st2["run_id"] != st1["run_id"]
          and st2["mode"] == "batch", (os.listdir(d), lines[-2:]))

    class DeadStore(FakeContainer):
        def query_items(self, *a, **k):
            raise RuntimeError("ClientAuthenticationError: DefaultAzureCredential failed to retrieve a token")
    d = tmpdir("dead")
    lines = []
    code = ps.main(["--each", "5", "--out", os.path.join(d, "publish_scale.json")], container=DeadStore(), index=ReadOnlyIndex(FakeIndex()),
                   clock=lambda: 0.0, sleep=lambda s: None, ts=lambda: "2026-10-19T12:00:00+00:00", ask=lambda p="": "",
                   pool_file=os.path.join(d, "none.json"), eval_file=os.path.join(d, "none2.json"), say=lines.append)
    check("a dev box that cannot read the store (not signed in): one plain message, exit 2, nothing written, no record",
          code == 2 and any("could not read the event store or the public index" in x for x in lines) and any("az login" in x for x in lines)
          and not os.path.exists(os.path.join(d, "publish_scale.json")), lines)

    # ------------------------------------------------------------------------- 12 M9 is public_index_check.py --verify's rule
    w = World(); add_object(w, "SYN-0006", syn_record(6), synthetic=True); add_object(w, "M0001", real_record("M0001", "Marine"))
    w.index.docs["M0404"] = {"id": "M0404", "objectId": "M0404", "title": "orphan copy", "rights_status": "PUBLIC_DOMAIN", "corpus_version": "pub-2026-10-19"}
    rd = [e for e in w.store.events("M0001") if e["type"] == "RightsDetermined"][-1]
    w.store.add(ps.decision_event("M0001", w.store.next_seq("M0001"), ps.decide_again(rd, "UNDETERMINED", "x", real_record("M0001", "Marine")), ps.JULIEN, w.ts()))
    ours9 = ps.m9(ReadOnlyIndex(w.index), w.store)
    real_pd, real_gc = pic.public_docs, pic.get_container
    buf = io.StringIO()
    try:
        pic.public_docs, pic.get_container = w.index.public_docs, (lambda create=False: w.store)
        argv0 = sys.argv; sys.argv = ["public_index_check.py", "--verify"]
        with contextlib.redirect_stdout(buf):
            pic.main()
    finally:
        pic.public_docs, pic.get_container = real_pd, real_gc; sys.argv = argv0
    m = re.search(r"(\d+) public document\(s\) justified by a Published event and today's gate; LEAKS: (\d+)", buf.getvalue())
    check("M9: the same count as public_index_check.py --verify on the same store and index (a copy with no events and one the gate withdraws are leaks)",
          m and (int(m.group(1)), int(m.group(2))) == (ours9["justified"], len(ours9["leaks"])) == (1, 2)
          and {lk["ref"] for lk in ours9["leaks"]} == {"M0404", "M0001"}, (buf.getvalue()[-300:], ours9))

    # ------------------------------------------------------------------------- 13 the switches
    bad = []
    for argv in (["--each", "0"], ["--each", "21"], ["--batch", "41"], ["--real", "41", "--each", "1"], ["--restore", "--real", "2"], [], ["--each", "1", "--batch", "1"],
                 ["--each", "1", "--poll", "0"]):
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                ps.args_of(argv)
            bad.append(argv)
        except SystemExit as ex:
            if ex.code != 2:
                bad.append(argv)
    a = ps.args_of(["--each", "5"])
    check("the switches: one of --each/--batch/--restore/--selftest; limits on N and --real; defaults poll 2 s, timeout 180 s, the record eval/publish_scale.json",
          not bad and a.poll == 2.0 and a.timeout == 180.0 and a.real == 0 and not a.dry_run and a.out == os.path.join(EVAL, "publish_scale.json"), bad)
    check("times shown in the dev box's own clock (HH:MM:SS); a missing time shows dashes",
          re.fullmatch(r"\d\d:\d\d:\d\d", ps.local_hms("2026-10-19T12:00:00+00:00")) and ps.local_hms(None) == "--:--:--")
finally:
    shutil.rmtree(TMP, ignore_errors=True)

failures = results.count(False)
print(f"\n{len(results)} checks, {failures} failures")
sys.exit(1 if failures else 0)
