r"""m13_intake.py - the objects for M13: provenance research, timed as a person's review of Trace's chain (16 Oct 2026, v1.0; design
note docs/design-notes/m13-lean-session-2026-10-16.md, option B, as decided on 15 Oct at 23:39 - assisted only).

What is timed: only the person's review of Trace's chain, which is assembled before the object's page is opened.
Trace's own seconds are shown beside it; there is no by-hand half. The comparison is the museum's stated figure, at least 2 h an object
for the same job - a graded chain from the records Trace reads (measurement plan, M13): -60 % = a review median of 48 min or less.
The score is eval/m13_score.py; the stopwatch is timed_sessions.py run, unchanged.

The objects: a small SEALED set of works from OUTSIDE the collection (other museums in the national catalogue), drawn by seed with
make_discovery_pool.py's rules (photograph, named maker, dated, public domain, a chain to find) and M13's own: at least two previous
owners and at least three dates, one work per museum. Each becomes a NEW test object with no provenance in its record: the photograph
(its metadata stripped), title, maker, date, technique, dimensions and a test inventory number (MNAR 2026.P.k). Held back, in the
sealed set file only: the history, former owners, acquisition, legal status, deposit, inscriptions, description, the work's own
inventory number and its notice's reference and address - they are the answer the score reads.

Owners and dates are counted with Trace's own passage split (trace_v0.split_links, one passage per « ; ») on the national record's
owner field, « Ancienne appartenance » (one previous owner per passage), and on its acquisition date. The free-text history is not
counted: in the records read for this build it was as often a note or an essay as a chain (000PE001301 « seconde esquisse pour le
tableau inv 4884 »; 01370006395, an essay with some twenty years in it). Trace still reads it, and the person still checks it.

Laptop, in the REPO folder's eval (where the national extract is; pandas and pyarrow, as for make_discovery_pool.py):
  python m13_intake.py plan             draw 8 + 2 spares (and 4 in reserve), read-only; prints counts and kinds, never a title;
                                        writes sessions\M13-intake-<date>.json, SEALED - never open it in front of the person timed
  python m13_intake.py swap <set> <k>   The seal check found that work k (slot or inventory number) is not an ownership
                                        history: the next work in reserve takes its place - only before anything is registered
Dev box, in <repo>\eval (after the push and the pull):
  python m13_intake.py register <set>   3 events per object and its photograph from the national catalogue, metadata stripped;
                                        no assistant is asked; a second run writes nothing
  python m13_intake.py research <set>   Trace on every test object, through the agent host; waits for the chains; counts only
  python m13_intake.py status <set>     read-only pre-flight: held back, chain, record found, source answered, no decision yet
  python m13_intake.py sitting <set>    the stopwatch's plan, sessions\M13-plan-<date>.json, for timed_sessions.py run
  python m13_intake.py card             the bar for Trace's chain, read once before the sitting
  python m13_intake.py selftest         offline checks - no store, no network, nothing of the machine's
<set> may be a bare file name (eval\sessions).
"""
from __future__ import annotations
import argparse, datetime, glob, io, json, os, random, re, sys, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
SESSIONS = os.path.join(HERE, "sessions")
AGENTS, DATA = os.path.join(REPO, "src", "agents"), os.path.join(REPO, "data")
for _p in (DATA, AGENTS, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import trace_v0 as trace                                                    # noqa: E402  Trace's own split and years (stdlib only)
from m1_intake import (clean_photo, make_thumb, ref_of, object_events, AzureBlobs,   # noqa: E402
                       FakeContainer, FakeBlobs, _jpeg)

VERSION = "m13-intake-v1.0-2026-10-16"
MUSEUM = "Musée National des Arts Réunis"
ACTOR = {"type": "system", "id": "m13-intake", "display": "Mise en place du test M13 (m13_intake.py)"}
WORKBENCH = os.environ.get("WORKBENCH_URL", "https://ca-workbench-museum-demo-frc.yourenv-00000000.francecentral.azurecontainerapps.io")
POOL = "m13-sealed"                         # the stopwatch's pool name for this set (its 'manual_pool' column, kept for the record)
N, SPARES, RESERVE, SEED = 8, 2, 4, 13      # 8 timed + 2 spares (the note's 4 + 4 + 2, all with Trace since 23:39); seed 13, not December's 34
MIN_OWNERS, MIN_DATES = 2, 3
# the collection's mix (curation sheet: 200 · 86 · 80 · 80 · 60), as for M1
GROUPS = (("peinture", 200), ("arts graphiques", 86), ("sculpture", 80), ("arts décoratifs", 80), ("archéologie et antiquités", 60))
GIVEN = ("title", "author", "date", "technique", "dimensions")              # what the person and Trace see (note §1, "Given")
RECORD_KEYS = {"inventory", "has_image", "museum_name", *GIVEN}             # the only keys a test object's record may carry
SEALED_FIELDS = ("ref", "inventory", "museum_name", "city", "domain", "denomination", "history", "former_owners", "acquisition",
                 "legal_status", "deposit", "inscription", "description", "subject", "period", "epoch", "author_note", "school",
                 "discovery", "exhibitions", "bibliography", "comments", "location", "updated")
NOTICE_URL = "https://www.pop.culture.gouv.fr/notice/joconde/{ref}"
# words before or around a name in the owner field - « Collection privée, Delsarte », « Aumale duc d' » - never the name itself
OWNER_SKIP = {"collection", "collections", "coll", "privee", "prive", "particuliere", "particulier", "ancienne", "ancien", "galerie",
              "musee", "vente", "famille", "succession", "heritiers", "heritier", "maison", "atelier", "fonds", "chez", "don", "legs",
              "achat", "depot", "inconnu", "inconnue", "anonyme", "identifie", "non", "m", "mme", "mlle", "mr", "dr", "duc", "duchesse",
              "comte", "comtesse", "baron", "baronne", "marquis", "marquise", "prince", "princesse", "vicomte", "vicomtesse", "abbe",
              "mgr", "monseigneur", "sir", "lord", "lady", "roi", "reine", "de", "du", "des", "la", "le", "les", "et", "van", "von",
              "der", "den", "di", "da", "del", "y"}
CARD = (
    "M13 - the bar for Trace's chain (read once, before the first object)",
    "  timed: your review, from the open page to Read or Flag recorded. Trace's chain was made before; its seconds are not in it.",
    "  the source: the national catalogue only - open the record Trace cites. Not the web, not another database, not the",
    "    Workbench's search or queue.",
    "  the bar, one line per link: who · when (a year, a range or « undated ») · how (commission, purchase, sale, gift, bequest,",
    "    inheritance, deposit, seizure, restitution, entry, or « not stated ») · source (record and field) · grade.",
    "  grades, Trace's rule: from the national record « probable »; a gap or an unsourced passage « incomplet »; the object's",
    "    grade is its weakest link. Then the gaps over 25 years (making to first owner included), 1933-45 marked.",
    "  a passage that is not about ownership is not a link. Nothing invented.",
    "  Read: the chain meets the bar as Trace wrote it.",
    "  Flag: it does not. Write each correction in the note, separated by « ; »: who, when, how, source.",
    "  Trace found no record, or the wrong one: research it yourself in the national catalogue, inside the timing, then",
    "    Flag with the chain in the note.",
    "  never press « Try the research again »: its seconds would be timed. Recognised the work? Type r in the stopwatch's note.",
)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ----------------------------------------------------------------------------- small helpers
def in_sessions(path: str) -> str:
    """A bare file name is looked up in eval/sessions when it is not in the folder the command runs in."""
    if path and not os.path.exists(path) and os.path.exists(os.path.join(SESSIONS, os.path.basename(path))):
        return os.path.join(SESSIONS, os.path.basename(path))
    return path


def s(v) -> str:
    return "" if v is None or (isinstance(v, float) and v != v) else str(v).strip()


def norm(text) -> str:
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def evs_of(evs, etype) -> list:
    return [e for e in evs if e.get("type") == etype]


def latest(evs, etype) -> dict | None:
    return max(evs_of(evs, etype), key=lambda e: int(e.get("seq") or 0), default=None)


def by_person(e) -> bool:
    return isinstance(e.get("actor"), dict) and e["actor"].get("type") == "person"


# ----------------------------------------------------------------------------- owners and dates, Trace's way
_PARENS = re.compile(r"\([^()]*\)")


def owner_name(passage: str) -> str:
    """The owner one passage of « Ancienne appartenance » names, as the catalogue writes it, surname first: « Fould Achille (1882) »
    -> fould; « Collection privée, Schoeller André, ( (?)) » -> schoeller; « Moreau-Nélaton Etienne » -> moreau nelaton. Empty when
    the passage names nobody (« inconnu », a bare year)."""
    t = str(passage or "")
    for _ in range(3):                                         # nested brackets: « ( (?)) »
        t = _PARENS.sub(" ", t)
    for raw in re.findall(r"[^\W\d_][\w'’-]*", t):
        w = norm(re.split(r"['’]", raw)[-1])                  # d'Aumale -> aumale; l'Etat -> etat
        if w and w not in OWNER_SKIP and len(w.replace(" ", "")) >= 3:
            return w
    return ""


def owners_of(rec: dict) -> list[dict]:
    """The previous owners: one per passage of the owner field (Trace's split), each named once."""
    out = []
    for p in trace.split_links(s(rec.get("former_owners"))):
        name = owner_name(p)
        if name and name not in {o["name"] for o in out}:
            out.append({"text": p, "name": name, "years": trace.years_in(p)})
    return out


def chain_dates(rec: dict) -> list[int]:
    """The dates of the chain: the years in the owner field and the acquisition date, passage by passage (Trace's split)."""
    ys = set()
    for field in ("former_owners", "acquisition"):
        for p in trace.split_links(s(rec.get(field))):
            ys |= set(trace.years_in(p))
    return sorted(ys)


def qualifies(rec: dict) -> tuple[bool, str]:
    if len(owners_of(rec)) < MIN_OWNERS:
        return False, "fewer than two previous owners"
    if len(chain_dates(rec)) < MIN_DATES:
        return False, "fewer than three dates"
    return True, "ok"


# ----------------------------------------------------------------------------- what is never drawn
def refs_in(path: str) -> set:
    """National-catalogue references in a JSON file: a list of records (« ref »), discovery answers (« joconde_ref »), or an M13 set
    (each object's sealed « ref » and every work swapped out). None when the file is absent."""
    try:
        data = json.load(open(path, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return set()
    items = data.get("objects") or data.get("records") or [] if isinstance(data, dict) else data
    out = set()
    for it in items or []:
        if isinstance(it, str):
            out.add(it)
        elif isinstance(it, dict):
            r = it.get("joconde_ref") or (it.get("sealed") or {}).get("ref") or it.get("ref")
            if r:
                out.add(s(r))
    if isinstance(data, dict):
        out |= {s(x.get("out")) for x in data.get("swapped") or [] if isinstance(x, dict) and x.get("out")}
    return out


def m13_sets(folder: str) -> list[str]:
    return sorted(glob.glob(os.path.join(folder, "M13-intake-*.json")))


def used_numbers(folder: str, year: int) -> set:
    """Test inventory numbers MNAR <year>.P.k already given by an earlier M13 set - a second set never reuses one."""
    pat = re.compile(rf"^MNAR {year}\.P\.(\d+)$")
    out = set()
    for path in m13_sets(folder):
        try:
            for o in json.load(open(path, encoding="utf-8")).get("objects", []):
                m = pat.match(s(o.get("inventory")))
                if m:
                    out.add(int(m.group(1)))
        except (OSError, ValueError):
            pass
    return out


# ----------------------------------------------------------------------------- 1 plan (laptop, read-only)
def quotas(n: int) -> dict:
    """n works shared out like the collection (largest remainder; ties in GROUPS order)."""
    total = sum(w for _g, w in GROUPS)
    raw = {g: n * w / total for g, w in GROUPS}
    q = {g: int(v) for g, v in raw.items()}
    for g in sorted(raw, key=lambda g: (-(raw[g] - q[g]), [x for x, _w in GROUPS].index(g)))[: n - sum(q.values())]:
        q[g] += 1
    return q


def draw(records: list, n: int = N, spares: int = SPARES, reserve: int = RESERVE, seed: int = SEED, exclude: set = frozenset(),
         name: str = "M13-intake", year: int = 2026, used: set = frozenset()) -> dict:
    """The sealed set: n works to time, spares and a reserve - one per museum, the collection's mix of kinds, by seed."""
    import make_discovery_pool as mdp                           # its rules: other museums, photograph, named maker, public domain, dated
    why, ok = {}, []
    for r in records:
        good, reason = mdp.eligible(r, exclude)
        if good:
            good, reason = qualifies(r)
        why[reason] = why.get(reason, 0) + 1
        if good:
            ok.append(r)
    ok.sort(key=lambda r: s(r.get("ref")))                     # the extract's row order never decides
    rng = random.Random(seed)
    rng.shuffle(ok)
    pool = {g: [r for r in ok if mdp.group_of(s(r.get("domain"))) == g] for g, _w in GROUPS}
    taken: set = set()

    def take(g):
        while pool[g]:
            r = pool[g].pop(0)
            m = norm(r.get("museum_name"))
            if m and m not in taken:
                taken.add(m)
                return r
        return None
    q, chosen, short = quotas(n), {}, 0
    for g, _w in GROUPS:                                       # a kind with too few works passes its share to the next one
        want, got = q[g] + short, []
        while len(got) < want and (r := take(g)) is not None:
            got.append(r)
        chosen[g], short = got, want - len(got)
    order = [chosen[g][i] for i in range(max([len(v) for v in chosen.values()] + [0])) for g, _w in GROUPS if i < len(chosen[g])]
    extra = []
    for g, _w in GROUPS:                                       # spares, then the reserve: the commonest kind first
        while len(extra) < spares + reserve and (r := take(g)) is not None:
            extra.append(r)
    roles = [("timed", i + 1) for i in range(len(order))] + [("spare", 0)] * min(spares, len(extra)) + [("reserve", 0)] * max(0, len(extra) - spares)
    nums = [k for k in range(1, 100000) if k not in used][: len(roles)]
    rng.shuffle(nums)
    objects = []
    for (role, slot), r, k in zip(roles, order + extra, nums):
        inv = f"MNAR {year}.P.{k}"
        sealed = {f: s(r.get(f)) for f in SEALED_FIELDS if s(r.get(f))}
        sealed["pop_url"] = NOTICE_URL.format(ref=s(r.get("ref")))
        objects.append({"slot": slot, "role": role, "group": mdp.group_of(s(r.get("domain"))), "inventory": inv, "ref": ref_of(inv),
                        "given": {f: s(r.get(f)) for f in GIVEN if s(r.get(f))}, "sealed": sealed,
                        "answer": {"owners": owners_of(r), "dates": chain_dates(r)}})
    return {"kind": "m13_intake_set", "SEALED": "the national catalogue's records of these works - the answers; never open it in front of the person timed",
            "version": VERSION, "set": name, "made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "seed": seed, "n": n,
            "spares": spares, "reserve": reserve, "design": "assisted only (15 Oct 23:39): only the review of Trace's chain is timed",
            "rule": f"make_discovery_pool.eligible + at least {MIN_OWNERS} previous owners (« Ancienne appartenance », Trace's split) and "
                    f"{MIN_DATES} dates (owner field and acquisition date) + one work per museum",
            "records_read": len(records), "qualifying": len(ok), "museums_qualifying": len({norm(r.get("museum_name")) for r in ok}),
            "why": why, "short": short, "objects": objects, "swapped": []}


def print_set(st: dict) -> None:
    """Counts, kinds and the new inventory numbers - never a title, a maker, a museum or a reference."""
    roles = {}
    for o in st["objects"]:
        roles[o["role"]] = roles.get(o["role"], 0) + 1
    print(f"{st['set']} - {roles.get('timed', 0)} to time + {roles.get('spare', 0)} spares + {roles.get('reserve', 0)} in reserve - seed {st['seed']} - {st['version']}")
    print(f"  design: {st['design']}")
    print(f"  qualifying works outside the collection: {st['qualifying']} in {st['museums_qualifying']} museums (of {st['records_read']} records read)")
    print("  " + " · ".join(f"{k} {v}" for k, v in sorted(st["why"].items(), key=lambda kv: -kv[1])))
    for o in sorted(st["objects"], key=lambda o: ({"timed": 0, "spare": 1, "reserve": 2}[o["role"]], o["slot"])):
        label = f"slot {o['slot']}" if o["role"] == "timed" else o["role"]
        print(f"  {label:8} {o['group'] or '-':26} {o['inventory']:16} owners {len(o['answer']['owners'])} · dates {len(o['answer']['dates'])}")
    if st.get("short"):
        print(f"  WARNING: {st['short']} work(s) short - fewer qualifying museums than asked; say so beside the result")


def default_paths() -> dict:
    """Where the laptop keeps the extract and the corpus list: the REPO folder, or the Downloads copy push.ps1 reads."""
    home = os.path.expanduser("~")
    alt = os.path.join(home, "Downloads", "LanternData", "data")
    first = lambda *ps: next((p for p in ps if os.path.exists(p)), ps[0])
    return {"parquet": first(os.path.join(DATA, "raw", "joconde.parquet"), os.path.join(alt, "raw", "joconde.parquet")),
            "corpus": first(os.path.join(DATA, "curated", "joconde_candidates_500.json"), os.path.join(alt, "curated", "joconde_candidates_500.json")),
            "discovery": first(os.path.join(DATA, "curated", "discovery_answers.json"), os.path.join(alt, "curated", "discovery_answers.json"))}


def plan(a) -> int:
    paths = default_paths()
    if a.source_json:
        records = json.load(open(a.source_json, encoding="utf-8-sig"))
    else:
        parquet = a.parquet or paths["parquet"]
        if not os.path.exists(parquet):
            print(f"{parquet} not found - the national extract is on the laptop: run python data\\joconde_curate.py once, or pass --parquet")
            return 1
        import make_discovery_pool as mdp
        records = mdp.load_parquet(parquet)
    name = f"M13-intake-{datetime.date.today():%Y-%m-%d}" + (f"-{a.set}" if a.set else "")
    out = os.path.join(SESSIONS, name + ".json")
    if os.path.exists(out) and not a.force:
        print(f"{name}.json exists - use it (a new draw would not match what is registered), or add --force before anything is registered")
        return 1
    exclude = refs_in(paths["corpus"]) | refs_in(paths["discovery"])
    for p in m13_sets(SESSIONS):
        exclude |= refs_in(p)
    st = draw(records, a.n, a.spares, a.reserve, a.seed, exclude, name, datetime.date.today().year, used_numbers(SESSIONS, datetime.date.today().year))
    print(f"left out before the draw: {len(exclude)} references (the collection's corpus, December's discovery pool, earlier M13 sets)")
    need = a.n + a.spares
    have = sum(1 for o in st["objects"] if o["role"] in ("timed", "spare"))
    if have < need:
        print_set(st)
        print(f"NOT WRITTEN: {have} works in distinct museums qualify, {need} are needed (a smaller --n, or option A)")
        return 1
    os.makedirs(SESSIONS, exist_ok=True)
    json.dump(st, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print_set(st)
    print(f"\nwritten: {name}.json in eval\\sessions - SEALED: never open it in front of the person timed")
    print("next: a person reads the drawn records once (the seal check) and names any work to swap; then the push, and on the dev box:")
    print(f'  $set = "{name}.json"\n  python m13_intake.py register $set')
    return 0


def swap_object(st: dict, key: str, why: str = "not an ownership history (seal check)") -> dict:
    """Work `key` (a slot number or an inventory number) gives its place to the next work in reserve - of its own kind when there is
    one. The place keeps its slot and inventory number; the work swapped out is recorded, sealed. Returns what changed (no title)."""
    target = next((o for o in st["objects"] if o["role"] in ("timed", "spare") and
                   ((key.isdigit() and o["role"] == "timed" and o["slot"] == int(key)) or key in (o["inventory"], o["ref"]))), None)
    if target is None:
        raise KeyError(f"no timed slot or spare called {key}")
    reserve = [o for o in st["objects"] if o["role"] == "reserve"]
    if not reserve:
        raise LookupError("the reserve is empty - draw again with --force before anything is registered")
    new = next((o for o in reserve if o["group"] == target["group"]), reserve[0])
    st["swapped"].append({"inventory": target["inventory"], "out": target["sealed"].get("ref"), "in": new["sealed"].get("ref"), "why": why,
                          "at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M")})
    for k in ("group", "given", "sealed", "answer"):
        target[k] = new[k]
    st["objects"].remove(new)
    return {"inventory": target["inventory"], "slot": target["slot"], "role": target["role"], "group": target["group"], "reserve_left": len(reserve) - 1}


def swap(a) -> int:
    path = in_sessions(a.set_file); st = json.load(open(path, encoding="utf-8"))
    try:
        d = swap_object(st, a.key, a.why)
    except (KeyError, LookupError) as ex:
        print(str(ex).strip("'")); return 1
    json.dump(st, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    where = f"slot {d['slot']}" if d["role"] == "timed" else d["role"]
    print(f"{d['inventory']} ({where}): the next work in reserve takes its place ({d['group']}) - {d['reserve_left']} left in reserve")
    return 0


# ----------------------------------------------------------------------------- 2 register (dev box, writes to the store)
def registration_events(o: dict, set_name: str, photo: dict | None, ts=now_iso) -> list:
    """The three events of one test object: the work as it arrives with no provenance - the given fields only."""
    ref = o["ref"]
    def ev(seq, etype, payload):
        return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": etype, "ts": ts(), "actor": ACTOR, "payload": payload, "writtenBy": VERSION}
    record = {"inventory": o["inventory"], **{f: o["given"][f] for f in GIVEN if o["given"].get(f)}, "has_image": bool(photo), "museum_name": MUSEUM}
    out = [ev(1, "ObjectRegistered", {"ref": ref, "inventory": o["inventory"], "museum": "MNAR", "domain": None, "source": "intake", "isSynthetic": True,
                                      "isStandIn": False, "m13": {"set": set_name, "slot": o["slot"], "role": o["role"]},
                                      "note": "objet de test M13 : une œuvre d'un autre musée, enregistrée sans historique - photographie, titre, auteur, date, technique et mesures seulement"}),
           ev(2, "MetadataImported", {"record": record, "source": "intake", "scope": "RESEARCH-ONLY", "screen_flags": [], "provenance_watch": [],
                                      "rights_status": "NOT_CLEARED", "isSynthetic": True, "isStandIn": False, "source_museum": None, "source_record": None, "archive_note": ""})]
    if photo:
        out.append(ev(3, "MediaAttached", {"blob": photo["blob"], "thumb": photo["thumb"], "bytes": photo["bytes"], "content_type": "image/jpeg",
                                           "credit": "photographie du catalogue national - crédit conservé dans le dossier scellé du test M13", "licence": "",
                                           "metadata_stripped": True}))
    return out


def photo_from_catalogue(o: dict) -> bytes:
    """The work's photograph, from the national catalogue's notice (mirror_images.py's own routes) - dev box only (internet)."""
    import requests
    import mirror_images as mi
    session = requests.Session(); session.headers["User-Agent"] = mi.UA
    ref = o["sealed"]["ref"]
    urls = mi.urls_from_api(session, ref) or mi.urls_from_pop(session, o["sealed"].get("pop_url") or NOTICE_URL.format(ref=ref), ref)
    if not urls:
        raise FileNotFoundError("no image address in the national catalogue")
    data, _ext = mi.download(session, urls[0])
    return data


def store_photo(blobs, fetch, o: dict) -> dict:
    """Written only under the test object's own name, its metadata stripped - no copy under the work's own reference, no manifest."""
    data = clean_photo(fetch(o))
    blobs.write(f"{o['ref']}/original.jpg", data)
    thumb = make_thumb(data)
    if thumb:
        blobs.write(f"{o['ref']}/thumb.jpg", thumb)
    return {"blob": f"{o['ref']}/original.jpg", "thumb": bool(thumb), "bytes": len(data)}


def register_set(st: dict, container, blobs, fetch=photo_from_catalogue, log=print) -> dict:
    done = {"registered": 0, "already": 0, "failed": 0}
    for o in st["objects"]:
        if o["role"] not in ("timed", "spare"):
            continue                                            # the reserve is never registered
        if object_events(container, o["ref"]):
            done["already"] += 1; log(f"  {o['inventory']:16} already registered - nothing written"); continue
        try:
            photo = store_photo(blobs, fetch, o)
        except Exception as ex:
            done["failed"] += 1; log(f"  {o['inventory']:16} NOT registered - photograph: {type(ex).__name__}: {str(ex)[:120]} (a spare takes its place)"); continue
        for e in registration_events(o, st["set"], photo):
            container.create_item(e)                            # create, never upsert - the ledger is append-only
        done["registered"] += 1
        log(f"  {o['inventory']:16} {o['role']:6} {'slot ' + str(o['slot']) if o['slot'] else '':7} registered (3 events, photograph {photo['bytes'] // 1024} KB, metadata stripped)")
    return done


def register(a) -> int:
    path = in_sessions(a.set_file); st = json.load(open(path, encoding="utf-8"))
    from load_events import get_container
    print(f"{st['set']} - registering the test objects ({VERSION}); no assistant is asked")
    d = register_set(st, get_container(create=False), AzureBlobs())
    print(f"registered {d['registered']} · already there {d['already']} · failed {d['failed']}")
    print("next, from this folder:\n  python m13_intake.py research $set")
    return 1 if d["failed"] > st.get("spares", 0) else 0


# ----------------------------------------------------------------------------- 3 research (dev box: Trace through the agent host)
def open_request(evs: list) -> bool:
    """An AssistantsRequested the host has not answered yet (the host's own rule: newer than its last answer)."""
    req = latest(evs, "AssistantsRequested")
    done = max([int(e.get("seq") or 0) for e in evs if e.get("type") in ("AssistantsCompleted", "MetadataProposed")] + [0])
    return bool(req) and int(req.get("seq") or 0) > done


def request_event(ref: str, evs: list, ts=now_iso) -> dict:
    seq = max([int(e.get("seq") or 0) for e in evs] + [0]) + 1
    return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": "AssistantsRequested", "ts": ts(), "actor": ACTOR,
            "payload": {"for": "trace", "reason": "M13 : la recherche de Trace, avant la séance (aucune personne ne l'a demandée)", "after": "m13_setup"},
            "writtenBy": VERSION}


def trace_result(evs: list) -> dict:
    """What Trace delivered, in counts: the latest chain, whether one national record matched, whether the source answered, and
    Trace's own seconds (the host's AssistantsCompleted for that run)."""
    pa = latest(evs, "ProvenanceAssessed")
    if not pa:
        return {"chain": False}
    p = pa.get("payload") or {}
    done = min((e for e in evs_of(evs, "AssistantsCompleted") if int(e.get("seq") or 0) > int(pa.get("seq") or 0)
                and ((e.get("payload") or {}).get("for") == "trace" or "trace" in ((e.get("payload") or {}).get("ran") or []))),
               key=lambda e: int(e.get("seq") or 0), default=None)
    secs = ((((done or {}).get("payload") or {}).get("timings_s")) or {}).get("trace_s")
    return {"chain": True, "assessed_seq": int(pa.get("seq") or 0), "links": len(p.get("chain") or []), "found": bool(p.get("national_match")),
            "answered": p.get("external_status") == "ok", "external": p.get("external_status"), "trace_s": secs}


def person_touched(evs: list) -> list[str]:
    """A person's decision or request on a test object - it is then no longer usable for a first review."""
    return sorted({e["type"] for e in evs if by_person(e) and e.get("type") in
                   ("ProvenanceReviewed", "RecordValidated", "RecordEdited", "AssistantsRequested", "Withdrawn", "ObjectStatusChanged")})


def research_set(st: dict, container, wait_s: float = 240, poll_s: float = 5, sleep=time.sleep, clock=time.monotonic, log=print) -> list[dict]:
    rows, waiting = [], []
    for o in st["objects"]:
        if o["role"] not in ("timed", "spare"):
            continue
        row = {"ref": o["ref"], "inventory": o["inventory"], "role": o["role"], "slot": o["slot"]}
        evs = object_events(container, o["ref"])
        tr = trace_result(evs)
        if not evs:
            row["state"] = "not registered"
        elif person_touched(evs):
            row["state"] = "a person decided or asked already - not usable"
        elif open_request(evs):
            row["state"] = "asked already - waiting"; waiting.append(row)
        elif tr["chain"] and tr["external"] != "unavailable":
            row.update(tr, state="chain already there")
        else:                                                   # no chain yet, or the source did not answer last time
            container.create_item(request_event(o["ref"], evs))
            row["state"] = "asked"; waiting.append(row)
        rows.append(row)
    deadline = clock() + wait_s
    while waiting and clock() < deadline:
        sleep(poll_s)
        still = []
        for row in waiting:
            evs = object_events(container, row["ref"])
            if not open_request(evs) and trace_result(evs)["chain"]:
                row.update(trace_result(evs), state="chain")
            else:
                still.append(row)
        waiting = still
    for row in waiting:
        row["state"] = "no chain yet"
    for row in rows:
        if row.get("chain"):
            secs = f"{row['trace_s']:.1f} s" if isinstance(row.get("trace_s"), (int, float)) else "not recorded"
            log(f"  {row['inventory']:16} {row['role']:6} {row['state']:20} {row['links']} links · record found: {'yes' if row['found'] else 'no'}"
                f" · source answered: {'yes' if row['answered'] else 'NO (' + str(row['external']) + ')'} · Trace {secs}")
        else:
            log(f"  {row['inventory']:16} {row['role']:6} {row['state']}")
    return rows


def research(a) -> int:
    path = in_sessions(a.set_file); st = json.load(open(path, encoding="utf-8"))
    from load_events import get_container
    print(f"{st['set']} - Trace on the test objects, through the agent host (Trace alone: no Folio, Loupe or Cachet) - {VERSION}")
    rows = research_set(st, get_container(create=False), wait_s=a.wait)
    late = [r for r in rows if r["state"] == "no chain yet"]
    down = [r for r in rows if r.get("chain") and not r.get("answered")]
    print(f"chains {sum(1 for r in rows if r.get('chain'))} · record found {sum(1 for r in rows if r.get('found'))} · source did not answer {len(down)} · no chain yet {len(late)}")
    if late:
        print("  no chain yet: is the agent host running with TRACE_ENABLED=1? (python ..\\src\\agents\\host.py --pending) - then research again")
    if down:
        print("  the source did not answer: run research again when the national catalogue answers")
    print("next, from this folder:\n  python m13_intake.py status $set")
    return 1 if late or down else 0


# ----------------------------------------------------------------------------- 4 status (read-only)
def status_rows(st: dict, by_obj: dict) -> tuple[list[dict], dict]:
    rows, ready = [], {"timed": 0, "spare": 0}
    for o in st["objects"]:
        if o["role"] not in ("timed", "spare"):
            continue
        evs = by_obj.get(o["ref"], [])
        reg = next((e for e in evs_of(evs, "ObjectRegistered") if ((e.get("payload") or {}).get("m13") or {}).get("set") == st["set"]), None)
        imp = latest(evs, "MetadataImported")
        rec = ((imp or {}).get("payload") or {}).get("record") or {}
        blob = json.dumps([e for e in evs if e.get("type") in ("ObjectRegistered", "MetadataImported", "MediaAttached")], ensure_ascii=False)   # what the set-up wrote - Trace citing the record is the point
        leaks = [k for k in rec if k not in RECORD_KEYS]
        keys = [x for x in (o["sealed"].get("ref"), o["sealed"].get("inventory")) if x and len(x) >= 4]
        held = bool(imp) and not leaks and rec.get("inventory") == o["inventory"] and not any(k in blob for k in keys)
        tr = trace_result(evs)
        touched = person_touched(evs)
        state = ("not registered" if not reg else "no photograph" if not evs_of(evs, "MediaAttached") else
                 "HELD-BACK DATA IN THE RECORD - not usable" if not held else "a person decided or asked already - not usable" if touched else
                 "Trace is still working - status again in a minute" if open_request(evs) else "no chain yet - run research" if not tr["chain"] else
                 "the source did not answer - run research again" if not tr["answered"] else "ready")
        ok = state == "ready"
        ready[o["role"]] += ok
        rows.append({"ref": o["ref"], "inventory": o["inventory"], "role": o["role"], "slot": o["slot"], "state": state, "ready": ok,
                     "held_back": held, "links": tr.get("links"), "found": tr.get("found"), "answered": tr.get("answered"), "trace_s": tr.get("trace_s")})
    return rows, ready


def status(a) -> int:
    path = in_sessions(a.set_file); st = json.load(open(path, encoding="utf-8"))
    from load_events import get_container
    c = get_container(create=False)
    rows, ready = status_rows(st, {o["ref"]: object_events(c, o["ref"]) for o in st["objects"] if o["role"] in ("timed", "spare")})
    print(f"{st['set']} - {VERSION}")
    for r in rows:
        where = f"slot {r['slot']}" if r["role"] == "timed" else "spare"
        extra = (f" · held back: ok · {r['links']} links · record found: {'yes' if r['found'] else 'no'} · source answered: yes · no decision yet"
                 if r["ready"] else "")
        print(f"  {r['inventory']:16} {where:7} {r['state']}{extra}")
    print(f"ready: {ready['timed']} of {st['n']} to time, {ready['spare']} spare(s)")
    if ready["timed"] + ready["spare"] >= st["n"]:
        print("next, from this folder:\n  python m13_intake.py sitting $set")
        return 0
    print(f"NOT READY - {st['n']} objects are needed: see the lines above")
    return 1


# ----------------------------------------------------------------------------- 5 sitting (the stopwatch's plan) and the card
def sitting_plan(st: dict, by_obj: dict, workbench: str = WORKBENCH) -> dict:
    """The plan timed_sessions.py run reads: every object with Trace, in slot order; a ready spare only in place of an object that is
    not ready. The title shown is the inventory number."""
    rows, _ready = status_rows(st, by_obj)
    ok = {r["ref"] for r in rows if r["ready"]}
    spares = [o for o in st["objects"] if o["role"] == "spare" and o["ref"] in ok]
    chosen = []
    for o in sorted((x for x in st["objects"] if x["role"] == "timed"), key=lambda x: x["slot"]):
        if o["ref"] in ok:
            chosen.append((o, o["slot"]))
        elif spares:
            chosen.append((spares.pop(0), o["slot"]))
    objects = [{"order": i + 1, "mode": "assisted", "ref": o["ref"], "title": o["inventory"], "photo": True, "slot": slot,
                "spare": o["role"] == "spare", "url": f"{workbench}/objects/{o['ref']}#lane-prov"} for i, (o, slot) in enumerate(chosen)]
    return {"measure": "M13", "version": VERSION, "made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "seed": st.get("seed"),
            "manual_pool": POOL, "set": st["set"], "inputs": None, "valid_for_claim": True, "n": st["n"], "short": st["n"] - len(objects),
            "design": "assisted only (15 Oct 23:39): the review of Trace's chain is timed; no by-hand half", "objects": objects}


def sitting(a) -> int:
    path = in_sessions(a.set_file); st = json.load(open(path, encoding="utf-8"))
    from load_events import get_container
    c = get_container(create=False)
    p = sitting_plan(st, {o["ref"]: object_events(c, o["ref"]) for o in st["objects"] if o["role"] in ("timed", "spare")})
    out = a.out or os.path.join(SESSIONS, f"M13-plan-{datetime.date.today():%Y-%m-%d}.json")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(p, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for o in p["objects"]:
        print(f"  {o['order']:2} with Trace  {o['ref']:18} slot {o['slot']}" + ("  (spare)" if o["spare"] else ""))
    print(f"design: {p['design']}")
    if p["short"]:
        print(f"WARNING: {p['short']} object(s) short of {st['n']} - say so beside the result")
    shown = os.path.basename(out) if os.path.dirname(os.path.abspath(out)) == os.path.abspath(SESSIONS) else out
    print(f"plan written: {shown}")
    print(f'next, from the eval folder:\n  python m13_intake.py card\n  $plan = "{shown}"\n  python timed_sessions.py run $plan --person "<name>"')
    return 0 if not p["short"] else 1


def card(_a=None) -> int:
    for line in CARD:
        print(line)
    return 0


# ----------------------------------------------------------------------------- self-test (offline)
REAL = (   # three national-catalogue records read for this build on POP (16 Oct 2026); the provenance fields verbatim, Licence Ouverte 2.0
    {"ref": "000PE018724", "museum_name": "musée Condé", "domain": "peinture", "title": "AMOURS PORTANT LES ATTRIBUTS DE CERES", "author": "BAUDRY Paul",
     "date": "1858", "technique": "peinture à l'huile, toile", "dimensions": "101 H ; 180 L", "image": "oui",
     "history": "commandé par le premier ministre Achille Fould pour son hôtel particulier de la rue du faubourg Saint-Honoré à Paris en 1858, puis mis en place "
                "sur la voussure de l'hôtel du duc d'Aumale à Paris ; numéros d'inventaire des autres éléments : no 537, no 538, no 539 (1) à no 539 (12)",
     "former_owners": "Fould Achille (1882) ; Aumale duc d'", "acquisition": "1886 ; 1897",
     "legal_status": "propriété privée Personne morale, Interdiction de prêt et de dépôt, donation sous réserve d'usufruit, Chantilly, musée Condé"},
    {"ref": "000PE001301", "museum_name": "musée du Louvre", "domain": "peinture", "title": "Le Radeau de la Méduse", "author": "Géricault Théodore (1791-1824)",
     "date": "1818", "technique": "peinture à l'huile, toile", "dimensions": "H. 65, l. 83", "image": "oui", "history": "seconde esquisse pour le tableau inv 4884",
     "former_owners": "Géricault Théodore (vente Géricault 1824) ; Moreau-Nélaton Etienne", "acquisition": "1906",
     "legal_status": "propriété de l'Etat ; interdiction de prêt et de dépôt ; donation ; musée du Louvre département des Peintures"},
    {"ref": "01370006395", "museum_name": "musée des beaux-arts", "city": "Dijon", "domain": "sculpture", "title": "Lion au serpent",
     "author": "Barye Antoine-Louis (1795-1875)", "date": "1845", "technique": "bronze", "dimensions": "Hauteur (en cm) 26 ; Largeur (en cm) 35.5 ; Profondeur (en cm) 18",
     "image": "oui", "history": "Cette sculpture du 'Michel-Ange des fauves', comme le surnommait Roger Ballu, en 1840, est une réduction de la pièce qui l'a rendu "
                               "célèbre (...) Le présent exemplaire semble avoir été offert en 1854 par ses élèves à François Delsarte (1811-1871)",
     "former_owners": "Collection privée, Delsarte ; Collection privée, Schoeller André, ( (?)) ; Collection privée, Prat Michel ; Collection privée, Granville Pierre et Kathleen, 1968",
     "acquisition": "1969 acquis ; 1976 entrée matérielle", "legal_status": "propriété de la commune ; donation ; Dijon ; musée des beaux-arts",
     "inscription": "A M. Fçois DELSARTE ses Elèves RECONNAISSANTS 1854", "inventory": "DG 757"},
)
KINDS = (("peinture", 9), ("dessin", 4), ("sculpture", 4), ("céramique", 4), ("archéologie", 3))


def fake_records() -> list[dict]:
    """REAL + 24 made-up works of the same shape in 24 museums, and the works no draw may take."""
    recs, k = [dict(r) for r in REAL], 0
    for dom, cnt in KINDS:
        for i in range(cnt):
            k += 1
            recs.append({"ref": f"FAKE{k:04d}", "museum_name": f"musée d'essai {k}", "domain": dom, "title": f"Œuvre d'essai {k}", "author": f"PEINTRE{k} Jean (1801-1870)",
                         "date": str(1830 + k), "technique": "huile sur toile", "dimensions": f"H. {40 + k} ; L. {50 + k}", "image": "oui", "inventory": f"INV {k}",
                         "history": f"collection Dupont{k}, Lyon ; vente Drouot, Paris, {1880 + k} ; don au musée", "former_owners": f"Dupont{k} Louis ({1870 + k}) ; Martin{k} Paul",
                         "acquisition": f"{1900 + k} ; {1950 + k}", "legal_status": "propriété de la commune ; don", "description": f"Une scène {k}"})
    bad = [{"ref": "BAD-ANON", "author": "anonyme"}, {"ref": "BAD-NOIMG", "image": "non"}, {"ref": "BAD-RIGHTS", "artist_under_rights": "oui"},
           {"ref": "BAD-UNDATED", "date": ""}, {"ref": "BAD-ONEOWNER", "former_owners": "Seul Pierre (1901)"},
           {"ref": "BAD-TWODATES", "former_owners": "Un Pierre ; Deux Paul", "acquisition": "1901 ; 1902"},
           {"ref": "BAD-AUGUSTINS", "museum_name": "musée des Augustins"}, {"ref": "BAD-CORPUS"}, {"ref": "BAD-POOL"}, {"ref": "BAD-EARLIER"},
           {"ref": "BAD-SAMEMUSEUM", "museum_name": "musée d'essai 1"}]
    for b in bad:
        base = dict(recs[4], museum_name=f"musée {b['ref']}")
        base.update(b)
        recs.append(base)
    return recs


def selftest() -> int:
    import contextlib
    ok = fail = 0
    def check(name, cond):
        nonlocal ok, fail
        ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)
    person = {"type": "person", "id": "w@demo", "display": "W"}
    # ---------------------------------------------------------------- owners and dates, on the three real records
    baudry, radeau, dijon = REAL
    check("owners: one per passage of « Ancienne appartenance », surname first - Fould, Aumale; Géricault, Moreau-Nélaton; Delsarte, Schoeller, Prat, Granville",
          [o["name"] for o in owners_of(baudry)] == ["fould", "aumale"] and [o["name"] for o in owners_of(radeau)] == ["gericault", "moreau nelaton"]
          and [o["name"] for o in owners_of(dijon)] == ["delsarte", "schoeller", "prat", "granville"])
    check("owners: a passage naming nobody is not an owner (« inconnu », a bare year, brackets only)",
          owner_name("inconnu") == "" and owner_name("(1912)") == "" and owner_name("( (?))") == "" and owner_name("Orléans Henri d', duc d'Aumale") == "orleans")
    check("dates: the owner field and the acquisition date, Trace's split - the history's essay years never count",
          chain_dates(baudry) == [1882, 1886, 1897] and chain_dates(radeau) == [1824, 1906] and chain_dates(dijon) == [1968, 1969, 1976])
    check("rule: two owners and three dates - Baudry and Dijon qualify, the Radeau sketch (two dates) does not, a work with no owner field does not",
          qualifies(baudry)[0] and qualifies(dijon)[0] and qualifies(radeau) == (False, "fewer than three dates")
          and qualifies(dict(dijon, former_owners="")) == (False, "fewer than two previous owners"))
    # ---------------------------------------------------------------- the draw
    recs = fake_records()
    st = draw(recs, 8, 2, 4, 13, exclude={"BAD-CORPUS", "BAD-POOL", "BAD-EARLIER"}, name="M13-intake-2026-10-22", year=2026, used={1, 2, 3})
    refs = [o["sealed"]["ref"] for o in st["objects"]]
    museums = [norm(o["sealed"]["museum_name"]) for o in st["objects"]]
    check("draw: 8 to time, 2 spares, 4 in reserve; one work per museum", [o["role"] for o in st["objects"]].count("timed") == 8
          and [o["role"] for o in st["objects"]].count("spare") == 2 and [o["role"] for o in st["objects"]].count("reserve") == 4 and len(set(museums)) == 14)
    check("draw: never a stand-in museum's work, the corpus, December's pool, an earlier M13 set, an anonymous, undated, imageless or in-copyright work, nor one short of owners or dates",
          not any(r.startswith("BAD-") and r != "BAD-SAMEMUSEUM" for r in refs) and "000PE018724" not in refs and "000PE001301" not in refs
          and not ({"BAD-SAMEMUSEUM", "FAKE0001"} <= set(refs)))
    check("draw: the reasons are counted (26 qualify: the real Dijon record and 25 made-up ones; two stand-in museums; two with two dates; one with one owner)",
          st["qualifying"] == 26 and st["museums_qualifying"] == 25 and st["why"].get("stand-in museum", 0) == 2
          and st["why"].get("fewer than three dates") == 2 and st["why"].get("fewer than two previous owners") == 1 and st["why"].get("in corpus or no ref") == 3)
    by_slot = sorted((o for o in st["objects"] if o["role"] == "timed"), key=lambda o: o["slot"])
    check("draw: the collection's mix (3 paintings, 2 drawings or prints, 1 sculpture, 1 decorative art, 1 antiquity), kinds interleaved so both blocks share it",
          quotas(8) == {"peinture": 3, "arts graphiques": 2, "sculpture": 1, "arts décoratifs": 1, "archéologie et antiquités": 1}
          and [o["group"] for o in by_slot] == ["peinture", "arts graphiques", "sculpture", "arts décoratifs", "archéologie et antiquités", "peinture", "arts graphiques", "peinture"])
    st2 = draw(recs, 8, 2, 4, 13, exclude={"BAD-CORPUS", "BAD-POOL", "BAD-EARLIER"}, name="x", year=2026, used={1, 2, 3})
    st3 = draw(list(reversed(recs)), 8, 2, 4, 13, exclude={"BAD-CORPUS", "BAD-POOL", "BAD-EARLIER"}, name="x", year=2026, used={1, 2, 3})
    st4 = draw(recs, 8, 2, 4, 14, exclude={"BAD-CORPUS", "BAD-POOL", "BAD-EARLIER"}, name="x", year=2026, used={1, 2, 3})
    nums = sorted(int(o["inventory"].rsplit(".", 1)[1]) for o in st["objects"])
    check("draw: deterministic by seed whatever the extract's row order; another seed draws another set",
          refs == [o["sealed"]["ref"] for o in st2["objects"]] == [o["sealed"]["ref"] for o in st3["objects"]] and refs != [o["sealed"]["ref"] for o in st4["objects"]])
    check("draw: test inventory numbers MNAR 2026.P.k after those an earlier set used (1-3 taken -> 4-17), in a shuffled order; ids the Workbench's own form",
          nums == list(range(4, 18)) and [int(o["inventory"].rsplit(".", 1)[1]) for o in st["objects"]] != list(range(4, 18))
          and all(o["ref"] == o["inventory"].replace(" ", "-") for o in st["objects"]))
    o_d = draw([dijon], 1, 0, 0, 13, name="x")["objects"][0]
    check("draw: each object carries the given fields only, and the sealed record with its answer (the real Dijon record: four owners, three dates)",
          all(set(o["given"]) <= set(GIVEN) for o in st["objects"]) and o_d["given"] == {"title": "Lion au serpent", "author": "Barye Antoine-Louis (1795-1875)",
                                                                                         "date": "1845", "technique": "bronze", "dimensions": dijon["dimensions"]}
          and "history" in o_d["sealed"] and o_d["sealed"]["inventory"] == "DG 757" and [x["name"] for x in o_d["answer"]["owners"]] == ["delsarte", "schoeller", "prat", "granville"]
          and o_d["answer"]["dates"] == [1968, 1969, 1976] and o_d["sealed"]["pop_url"].endswith("/01370006395") and o_d["group"] == "sculpture")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        print_set(st)
    shown = buf.getvalue()
    check("the printed draw shows kinds, counts and the new inventory numbers - never a title, maker, museum or reference",
          "MNAR 2026.P." in shown and not any(x in shown for x in ("Lion", "Barye", "Dijon", "essai", "PEINTRE", "01370006395", "FAKE", "Dupont")))
    short = draw(recs[:6], 8, 2, 4, 13, name="x")
    check("draw: too few qualifying museums - the shortfall is said, nothing is invented", short["short"] > 0 and sum(1 for o in short["objects"] if o["role"] == "timed") < 8)
    # ---------------------------------------------------------------- swap (the seal check)
    sw = json.loads(json.dumps(st))
    t3 = next(o for o in sw["objects"] if o["slot"] == 3)
    old_ref, inv3 = t3["sealed"]["ref"], t3["inventory"]
    d = swap_object(sw, "3")
    check("swap: slot 3 keeps its place and inventory number, takes the next work in reserve (its own kind when there is one); the work out is recorded, sealed",
          t3["inventory"] == inv3 and t3["sealed"]["ref"] != old_ref and sw["swapped"][0]["out"] == old_ref and d["reserve_left"] == 3
          and sum(1 for o in sw["objects"] if o["role"] == "reserve") == 3 and old_ref in refs_in_set(sw))
    spare_inv = next(o["inventory"] for o in sw["objects"] if o["role"] == "spare")
    swap_object(sw, spare_inv); swap_object(sw, "1"); swap_object(sw, "2")
    try:
        swap_object(sw, "4"); empty = False
    except LookupError:
        empty = True
    check("swap: a spare by its inventory number; an empty reserve is said, never filled with a guess", empty and len(sw["swapped"]) == 4)
    # ---------------------------------------------------------------- register
    store, blobs = FakeContainer(), FakeBlobs()
    fetched = []
    def fetch(o):
        fetched.append(o["ref"])
        if o["slot"] == 8:
            raise FileNotFoundError("no image address in the national catalogue")
        return _jpeg(f"{o['given'].get('title')} {o['sealed'].get('museum_name')} {o['sealed'].get('ref')}")
    lines = []
    dreg = register_set(st, store, blobs, fetch, log=lines.append)
    regs = [e for e in store.created if e["type"] == "ObjectRegistered"]
    imps = [e for e in store.created if e["type"] == "MetadataImported"]
    check("register: the 10 timed and spare objects, never the reserve; three events each, created never upserted, by the set-up's system actor; no assistant asked",
          dreg == {"registered": 9, "already": 0, "failed": 1} and len(store.created) == 27 and len(fetched) == 10
          and all(e["actor"] == ACTOR and e["id"] == f"{e['objectId']}:{e['seq']:04d}" for e in store.created)
          and not any(e["type"] == "AssistantsRequested" for e in store.created))
    check("register: the record is what the person is given - inventory number, title, maker, date, technique, dimensions, photograph - and nothing held back",
          all(set(e["payload"]["record"]) <= RECORD_KEYS for e in imps) and all(e["payload"]["scope"] == "RESEARCH-ONLY" and e["payload"]["source_record"] is None for e in imps)
          and all(e["payload"]["isSynthetic"] and e["payload"]["m13"]["set"] == "M13-intake-2026-10-22" for e in regs))
    alltext = json.dumps(store.created, ensure_ascii=False)
    check("register: no history, former owner, acquisition, legal status, inscription, description, notice reference or address, nor the work's own number in any event",
          not any(x in alltext for x in ("Delsarte", "Granville", "1969 acquis", "propriété de la commune", "DG 757", "01370006395", "pop.culture", "Dupont", "Drouot", "INV ")))
    check("register: each photograph under the test object's own name only, metadata stripped; one that cannot be fetched leaves its object unregistered (a spare takes its place)",
          all(n.split("/")[0] in {o["ref"] for o in st["objects"]} for n in blobs.written) and not any(n.startswith(("0137", "FAKE")) for n in blobs.written)
          and all(b"Lion" not in v and b"essai" not in v for v in blobs.written.values()) and any("NOT registered" in l for l in lines))
    n_before = len(store.created)
    d2 = register_set(st, store, blobs, fetch, log=lines.append)
    check("register twice: nothing written the second time", d2["already"] == 9 and len(store.created) == n_before)
    # ---------------------------------------------------------------- research, through a fake host
    sealed_of = {o["ref"]: o for o in st["objects"]}
    def host_answers():
        """The agent host as it answers {for: trace}: Trace finds the work's own national record and cites it (reference and address)."""
        for ref in sorted({e["objectId"] for e in store.items}):
            evs = sorted([e for e in store.items if e["objectId"] == ref], key=lambda e: e["seq"])
            if open_request(evs):
                seq, o = evs[-1]["seq"], sealed_of[ref]
                cite = {"kind": "national_catalogue", "ref": o["sealed"]["ref"], "url": o["sealed"]["pop_url"], "field": "former_owners"}
                chain = [{"text": x["text"], "source": cite, "grade": "probable"} for x in o["answer"]["owners"]]
                store.create_item({"id": f"{ref}:{seq + 1:04d}", "objectId": ref, "seq": seq + 1, "type": "ProvenanceAssessed", "ts": "t", "actor": {"type": "agent", "id": "trace"},
                                   "payload": {"chain": chain, "gaps": [], "grade": "probable", "national_match": {"ref": o["sealed"]["ref"], "citation": {"url": o["sealed"]["pop_url"]}},
                                               "external_status": "ok", "unverified_externally": False}})
                store.create_item({"id": f"{ref}:{seq + 2:04d}", "objectId": ref, "seq": seq + 2, "type": "AssistantsCompleted", "ts": "t", "actor": {"type": "agent", "id": "agent-host"},
                                   "payload": {"ran": ["trace"], "for": "trace", "timings_s": {"trace_s": 2.5}}})
    t = [0.0]
    def clock(): return t[0]
    def sleep(x):
        t[0] += x
        host_answers()
    out = []
    rows = research_set(st, store, wait_s=60, poll_s=5, sleep=sleep, clock=clock, log=out.append)
    asked = [e for e in store.created if e["type"] == "AssistantsRequested"]
    check("research: one request for Trace alone per registered object, by the set-up's actor ({for: trace}); Trace's seconds and its counts collected",
          len(asked) == 9 and all(e["payload"]["for"] == "trace" and e["actor"] == ACTOR for e in asked)
          and sum(1 for r in rows if r.get("state") == "chain") == 9
          and all(r.get("trace_s") == 2.5 and r["links"] == len(sealed_of[r["ref"]]["answer"]["owners"]) for r in rows if r.get("chain")))
    check("research: lines show counts only - never a title, an owner or a passage", out and not any(x in " ".join(out) for x in ("Dupont", "Lion", "essai")))
    rows2 = research_set(st, store, wait_s=0, sleep=sleep, clock=clock, log=lambda *x: None)
    check("research twice: a chain already there is not asked for again", len([e for e in store.created if e["type"] == "AssistantsRequested"]) == 9
          and all(r["state"] in ("chain already there", "not registered") for r in rows2))
    # ---------------------------------------------------------------- status and the stopwatch's plan
    by = {}
    for e in store.items:
        by.setdefault(e["objectId"], []).append(e)
    srows, ready = status_rows(st, by)
    check("status: 7 to time and 2 spares ready (slot 8's photograph failed): held back, a chain, the source answered, no decision yet",
          ready == {"timed": 7, "spare": 2} and sum(1 for r in srows if r["state"] == "not registered") == 1)
    p = sitting_plan(st, by, workbench="https://wb.test")
    check("sitting: the stopwatch's plan - measure M13, every object with Trace, in slot order, a spare in place of slot 8, the inventory number as its title, the provenance lane opened",
          p["measure"] == "M13" and p["manual_pool"] == POOL and p["valid_for_claim"] and len(p["objects"]) == 8 and p["short"] == 0
          and all(o["mode"] == "assisted" for o in p["objects"]) and [o["slot"] for o in p["objects"]] == list(range(1, 9)) and p["objects"][-1]["spare"]
          and all(o["title"].startswith("MNAR 2026.P.") and o["url"] == f"https://wb.test/objects/{o['ref']}#lane-prov" for o in p["objects"]))
    r1 = p["objects"][0]["ref"]; seq = max(e["seq"] for e in by[r1])
    by_d = dict(by); by_d[r1] = by[r1] + [{"objectId": r1, "seq": seq + 1, "type": "ProvenanceReviewed", "actor": person, "payload": {"outcome": "no_objection"}}]
    r2 = p["objects"][1]["ref"]; seq2 = max(e["seq"] for e in by[r2])
    by_d[r2] = by[r2] + [{"objectId": r2, "seq": seq2 + 1, "type": "AssistantsRequested", "actor": person, "payload": {"for": "trace"}}]
    srows_d, ready_d = status_rows(st, by_d)
    check("status: an object a person already read, or asked Trace about, is no longer usable", ready_d["timed"] == 5
          and sum(1 for r in srows_d if r["state"].startswith("a person")) == 2)
    leak = json.loads(json.dumps(by)); r3 = p["objects"][2]["ref"]
    next(e for e in leak[r3] if e["type"] == "MetadataImported")["payload"]["record"]["history"] = "vente 1912"
    check("status: a held-back field in a test object's record makes it unusable", status_rows(st, leak)[1]["timed"] == 6)
    down = json.loads(json.dumps(by)); r4 = p["objects"][3]["ref"]
    next(e for e in down[r4] if e["type"] == "ProvenanceAssessed")["payload"]["external_status"] = "unavailable"
    check("status: a chain made while the source did not answer is not ready (research again); no record found but the source answered is ready",
          status_rows(st, down)[1]["timed"] == 6)
    with contextlib.redirect_stdout(io.StringIO()) as cbuf:
        card()
    check("the card: the five parts of a line, Trace's grades, gaps over 25 years, the one source, Read and Flag, never 'Try the research again', r",
          all(x in cbuf.getvalue() for x in ("who · when", "probable", "incomplet", "25 years", "national catalogue only", "Read:", "Flag:", "Try the research again", "Type r"))
          and max(len(x) for x in CARD) <= 130)
    global SESSIONS
    keep = SESSIONS
    folder = os.path.join(HERE, "sessions", "_m13_selftest")
    SESSIONS = folder
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "M13-intake-2026-10-22.json")
        json.dump(sw, open(path, "w", encoding="utf-8"), ensure_ascii=False)
        used = used_numbers(folder, 2026)
        again = draw(recs, 8, 2, 4, 13, exclude=refs_in(path) | {"BAD-CORPUS", "BAD-POOL", "BAD-EARLIER"}, name="x", year=2026, used=used)
        check("files: a bare set name finds eval/sessions; an earlier set's numbers and works (the swapped-out ones too) are never drawn again",
              in_sessions("M13-intake-2026-10-22.json") == path and used == {int(o["inventory"].rsplit(".", 1)[1]) for o in sw["objects"]}
              and refs_in(path) >= {o["sealed"]["ref"] for o in sw["objects"]} | {x["out"] for x in sw["swapped"]}
              and again["objects"] and not ({o["sealed"]["ref"] for o in again["objects"]} & refs_in(path))
              and not ({int(o["inventory"].rsplit(".", 1)[1]) for o in again["objects"]} & used))
    finally:
        SESSIONS = keep
        for f in glob.glob(os.path.join(folder, "*.json")):
            os.remove(f)
        if os.path.isdir(folder):
            os.rmdir(folder)
    print(f"\n{ok} ok, {fail} failed")
    return 1 if fail else 0


def refs_in_set(st: dict) -> set:
    """The references an in-memory set holds (what refs_in reads from its file)."""
    return {o["sealed"].get("ref") for o in st["objects"]} | {x.get("out") for x in st.get("swapped") or []}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("--n", type=int, default=N); p.add_argument("--spares", type=int, default=SPARES)
    p.add_argument("--reserve", type=int, default=RESERVE); p.add_argument("--seed", type=int, default=SEED)
    p.add_argument("--set", default="", help="a letter for a second person's set (B) - scored beside the first, never pooled")
    p.add_argument("--parquet", default=""); p.add_argument("--source-json", default="", help="a JSON list of records with the curated field names (instead of the Parquet)")
    p.add_argument("--force", action="store_true")
    x = sub.add_parser("swap"); x.add_argument("set_file"); x.add_argument("key", help="a slot number or an inventory number")
    x.add_argument("--why", default="not an ownership history (seal check)")
    for name in ("register", "status"):
        x = sub.add_parser(name); x.add_argument("set_file")
    x = sub.add_parser("research"); x.add_argument("set_file"); x.add_argument("--wait", type=float, default=240, help="seconds to wait for the host")
    x = sub.add_parser("sitting"); x.add_argument("set_file"); x.add_argument("--out", default="")
    sub.add_parser("card"); sub.add_parser("selftest")
    a = ap.parse_args()
    return {"plan": plan, "swap": swap, "register": register, "research": research, "status": status, "sitting": sitting,
            "card": card, "selftest": lambda _a: selftest()}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
