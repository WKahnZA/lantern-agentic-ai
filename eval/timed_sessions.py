r"""timed_sessions.py - the timed sessions behind the two headline numbers (12 Oct 2026, night build; tracker L-05 / F-10 and L-07 / M13).

  v1.3:
      the bar - every reviewed record must meet Bar v2, the basic catalogue record (Folio's eleven fields in the national catalogue's
      form); it is the default, and --bar 7 keeps the uploaded seven-field design runnable (v1.2's card, word for word). The bar is saved
      in the plan and in every row; a session that mixes bars is not a result yet. A box with no letter or digit (« — ») is empty.
      the assisted-only design (Alex, 15 Oct 23:39) - only the person's review and correction of Folio's waiting proposal is timed,
      and it is read against the museum's own figure (MUSEUM_FIGURE: here the stated working assumption, 30 min an object, 15-60): one
      neutral line each at 15 (strict), 30 (working assumption) and 60 min, strict first; --pass-at only names the line the summary calls
      the headline (30 by default). Folio's own seconds (<set>-folio.json), an end-to-end figure and the quality (Bar v2 on every record,
      the museum's own notice) are shown beside the review time, never in it. A set with no by-hand object plans assisted only by itself.

  M1  cataloguing five times faster - minutes to catalogue an object that arrives with NO record (v1.2, 16 Oct 2026; Alex 15 Oct 15:54):
      by hand from nothing (its photograph, inventory number and measurements), and with Folio's proposal in front of the cataloguer;
      the same seven-field bar both halves. Pass: assisted median <= manual median / 5. Objects: eval/m1_intake.py (design note
      docs/design-notes/m1-no-record-test-2026-10-15.md). What arrives is the set's --inputs, the same for both halves: (b) archive
      (the default) adds the object's archive entry - its inventory register line - beside the photograph; (a) photo, without it.
  M13 provenance research time down at least 60 % - minutes to a graded ownership chain for one object: by hand from the museum's own
      texts, and reviewing Trace's chain (the curator's Read / Flag included). Pass: assisted median <= 40 % of manual.
Same person, same kind of object, both halves; the halves alternate in blocks (A B B A) so practice favours neither.

Three steps, from <repo>\eval (dev box for 1 and 3; the timer runs anywhere Python runs). File names may be bare: they are
looked up in eval\sessions.
  1. python timed_sessions.py pick --measure M1                 choose the objects (read-only), write sessions\M1-plan-<date>.json
       v1.3: --bar 7 for the uploaded seven-field bar (Bar v2 is the default); --assisted-only takes the half with Folio of a paired
       set, or M13's unread chains (a set drawn with m1_intake.py plan --assisted-only is planned so by itself)
  2. python timed_sessions.py run M1-plan-<date>.json --person "Alex"
       the stopwatch: Enter when the object's page is open (start), Enter when it is validated (stop); p pause/resume, s abandon,
       q abandon and quit (v1.2: q while an object runs no longer saves it as done). Each M1 object prints the bar card (the one for
       its inputs: with the archive entry, title, author, date and technique may come from it); under a minute is flagged and asks why. Every object is saved as it finishes (sessions\M1-<date>-<person>.csv).
  3. python timed_sessions.py score M1-<date>-Alex.csv --check-events
       medians per half, the ratio with a 90 % interval; --check-events confirms each timed object was validated by the person in the
       store during its timing, checks the bar field by field, and compares each record with the held-back one (M1). PASS / NOT MET and
       the slide sentence only when the test was sound - otherwise "not a result yet" and the reasons (v1.2).
       v1.3, assisted only: the museum's figure needs no flag; --baseline-min, --baseline-range and --baseline-label give a museum's
       own figure; --pass-at 15|30|60 names the headline line (30 by default); M13 adds the owners check, --sealed <owners.json>
  python timed_sessions.py selftest                              offline checks of all three (no store, no network)
Objects (pick): M1 (v1.2, --manual-pool intake, the default) = the test objects m1_intake.py registered - manual: no proposal, never
validated; assisted: Folio's proposal waiting. The v1.1 pools (fresh, carried) stay for the record: records that already exist do not test
the x5 claim, and a plan made from them says so. M13 manual = carried-over objects with a history text and no Trace chain; M13 assisted =
objects with a Trace chain nobody has read yet. Never the demonstration pool, never fixtures, information entries or the discovery pool.
"""
from __future__ import annotations
import argparse, csv, datetime, json, os, random, re, statistics, sys, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
SESSIONS = os.path.join(HERE, "sessions")
VERSION = "timed-sessions-v1.3-2026-10-16"   # v1.3 (16 Oct): Bar v2 by default (--bar 7 keeps the uploaded design); the assisted-only
# design scored against the museum's own figure (MUSEUM_FIGURE), one neutral line per baseline, strict first, --pass-at names the headline;
# Folio's seconds, end to end and the quality beside the review time; a placeholder (« — ») is never a value; the fewest per half is the set's n
# v1.2 (16 Oct): M1 = objects that arrive with no record (m1_intake.py's intake pool); the inputs
# (archive entry or not) read from the set, printed, saved with each row and never mixed in one result; the bar card
# per object; a flag under a minute; q while an object runs abandons it; "next:" lines that run from the eval folder with bare names; the store
# check reads the bar field by field and the held-back records (copy check); PASS / NOT MET only for a sound test
# v1.1 (15 Oct): --manual-pool auto|fresh|carried - the M1 manual half can come from records carried over
# from the previous catalogue that the rights rule left unpublished, re-catalogued through the Workbench's correction form (v5.34 has no way to
# validate an object that has no proposal, and the 12 Oct seeding sent every never-catalogued record to the assistants); the evaluation set excluded
WORKBENCH = os.environ.get("WORKBENCH_URL", "https://ca-workbench-museum-demo-frc.yourenv-00000000.francecentral.azurecontainerapps.io")
POOL_FILE = os.path.join(REPO, "data", "demo", "demo-set.json")
EVAL_FILE = os.path.join(REPO, "data", "eval", "echo_questions.json")
CATALOGUE_FIELDS = ("title", "author", "date", "technique", "dimensions", "description", "keywords")
# v1.2 - the M1 bar, the same in both halves (design note m1-no-record-test-2026-10-15.md, section 1), printed with every M1 object
BAR_CARD = (("title", "the kind of object, then what the photograph shows; a proper title only if the object carries one"),
            ("author", "the name a signature or mark gives, as it reads - otherwise « anonyme »; a style is not a source"),
            ("date", "a date written on the object - otherwise empty, with the reason (« non daté »)"),
            ("technique", "material and technique, as far as the photograph shows them - otherwise empty, with the reason"),
            ("dimensions", "the intake measurement, with its unit"),
            ("description", "one or two sentences of what is visible; inscriptions quoted with their place"),
            ("keywords", "three: the kind of object, the subject, one more"))
RULE_CARD = ("only this page - the photograph, the inventory number, the measurements, and what you know",
             "no searching: not the queue, not the national catalogue, not the web; recognised the work? type r in the note")
# v1.2 - (b) the same bar when the object arrives with its archive entry (its inventory register line): what the entry gives is a source
BAR_CARD_ARCHIVE = (("title", "the designation the archive entry gives (kind of object : title); otherwise the kind, then what the photograph shows"),
                    ("author", "the name the archive entry gives, as registered, or a signature or mark as it reads - otherwise « anonyme »"),
                    ("date", "the date the archive entry or the object gives - otherwise empty, with the reason (« non daté »)"),
                    ("technique", "materials and technique as the archive entry gives them, or as the photograph shows - otherwise empty, with the reason"),
                    ("dimensions", "the intake measurement, with its unit"),
                    ("description", "one or two sentences of what is visible; inscriptions quoted with their place (the entry has no description)"),
                    ("keywords", "three: the kind of object, the subject, one more"))
RULE_CARD_ARCHIVE = ("only this page - the photograph, the inventory number, the measurements, the archive entry beside them, and what you know",
                     RULE_CARD[1])
INPUTS = {"archive": "(b) the photograph, the inventory number, the measurements and the archive entry (its inventory register line)",
          "photo": "(a) the photograph, the inventory number and the measurements only"}
NEW_COLUMNS = ("flag", "pool", "set", "inputs")   # v1.2 - added at the end of the timings file
MEASURES = {"M1": {"name": "cataloguing an object that arrives with no record", "done": "RecordValidated", "target": "assisted <= manual / 5"},
            "M13": {"name": "a graded provenance chain", "done": "ProvenanceReviewed", "target": "assisted <= 40 % of manual (time down >= 60 %)"}}
# v1.3 - Bar v2, the basic catalogue record (design note m1-bar-v2-2026-10-16.md, 1b.3): Folio's eleven proposal fields (folio_v0.FIELDS_OUT,
# in its order) under the record's own names (i18n.PROPOSAL_TO_RECORD) - the default bar; --bar 7 keeps the uploaded design (v1.2's card)
BARS = {"v2": "Bar v2 - the basic catalogue record: Folio's eleven fields in the national catalogue's form",
        "7": "the seven-field bar - the uploaded design (15 Oct), kept runnable with --bar 7"}
BAR_V2_FIELDS = ("title", "author", "date", "technique", "dimensions", "period", "school", "subject", "inscription", "description", "keywords")
PROPOSAL_FIELD_V2 = {"title": "title_display", "author": "author_display", "date": "date_normalised", "technique": "technique",
                     "dimensions": "dimensions", "period": "period", "school": "school", "subject": "subject", "inscription": "inscription",
                     "description": "description", "keywords": "keywords"}
OPTIONAL_V2 = ("date", "period", "school", "technique", "subject")      # may stay empty with a reason (the person's, or Folio's declared gap)
GIVEN_GATE = {"date": ("date", "period"), "technique": ("technique",)}  # (b): what the register line gives is never a gap (the date, so the period)
NO_INSCRIPTION = "aucune inscription visible"
BAR_V2_CARD_ARCHIVE = (("title", "the designation the archive entry gives (kind of object : title); otherwise the kind, then what the photograph shows"),
                       ("author", "the museum's form, NAME Forenames (life dates): as the archive entry registers it, or a signature - otherwise « anonyme »"),
                       ("date", "the date the archive entry or the object gives - otherwise empty, with the reason (« non daté »)"),
                       ("technique", "materials and techniques in standard form (« peinture à l'huile, toile »), from the entry or the photograph"),
                       ("dimensions", "the intake measurement, with its unit"),
                       ("period", "the century, or part of it, that follows from the date (« 1er quart 19e siècle ») - otherwise the entry's, or the reason"),
                       ("school", "the school or country where it applies (« France »), from the author or a mark - otherwise empty, with the reason"),
                       ("subject", "what is represented, indexed (« portrait (fillette, en pied) ; paysage ») - nothing figured: empty, with the reason"),
                       ("inscription", "every inscription, signature or mark on the photograph, with its place - otherwise « aucune inscription visible »"),
                       ("description", "a short paragraph (3-5 sentences): subject and composition, notable details, visible condition; no history"),
                       ("keywords", "five to eight: the kind of object, the subject, the technique, the period, a motif"))
BAR_V2_CARD = (("title", "the kind of object, then what the photograph shows; a proper title only if the object carries one"),
               ("author", "the museum's form, NAME Forenames: the name a signature or mark gives, life dates only if you know them - otherwise « anonyme »; a style is not a source"),
               ("date", "a date written on the object - otherwise empty, with the reason (« non daté »)"),
               ("technique", "materials and techniques in standard form (« peinture à l'huile, toile »), as far as the photograph shows them - otherwise empty, with the reason"),
               BAR_V2_CARD_ARCHIVE[4],
               ("period", "the century, or part of it, that follows from the date (« 1er quart 19e siècle ») - otherwise empty, with the reason (a style is not a source)"),
               ) + BAR_V2_CARD_ARCHIVE[6:]
DESIGNS = {"paired": "paired - the same person by hand and with Folio, in blocks (by hand, with Folio, with Folio, by hand)",
           "assisted-only": "assisted only - only the person's review and correction of Folio's waiting proposal is timed; no by-hand half "
                            "(the by-hand time is the museum's own figure, read at the score)"}
NEW_COLUMNS_V13 = ("bar", "design")   # v1.3 - added at the end of the timings file
# v1.3 - the museum's own figure (Alex, 15 Oct 23:39: "in a real POC the customer would have these timings"): a parameter the customer
# supplies in a proof of concept (score --baseline-min / --baseline-range / --baseline-label); here the stated working assumption, no source
# needed. One label, word for word. The tool never chooses the pass line: one neutral line per baseline, strict first.
MUSEUM_LABEL = ("manual time: the museum's own figure (supplied in a proof of concept; here the stated working assumption), "
                "not measured in this session")
MUSEUM_FIGURE = {
    "M1": {"minutes": 30.0, "range": (15.0, 60.0), "target": "x5", "need": lambda b: b / 5, "by_hand": lambda m: 5 * m,
           "source": "the stated working assumption (15 Oct 22:44): \"15 min/object: aggressive / very fast basic cataloguing benchmark"
                     " · 30-60 min/object: reasonable working assumption\"",
           "words": "a working assumption of 30 minutes an object (15 at the strict end); your figure replaces it"},
    "M13": {"minutes": 120.0, "range": (120.0, 120.0), "target": "-60 %", "need": lambda b: 0.4 * b, "by_hand": lambda m: m / 0.4,
            "source": "the stated working assumption (2 Oct): at least 2 hours an object for the same job (a graded chain from the records Trace reads)",
            "words": "a working assumption of 2 hours an object; your figure replaces it"}}
M13_SCOPE = ("scope: the research timed is in the national catalogue, the one source Trace consults; the museum's figure may cover "
             "wider archive research")
NOTICE_FIELDS = ("author", "date", "technique", "inscription", "subject")   # read against the museum's own notice: agrees, differs or missed
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ----------------------------------------------------------------------------- 1 pick (read-only)
def object_state(evs: list[dict]) -> dict:
    st = {"real": True, "info": False, "imported": False, "record": {}, "proposed": False, "validated": False, "left": False,
          "trace": False, "trace_read": False, "has_image": False, "title": "", "carried": False, "by_person": False, "public": False,
          "m1": None, "asked": False}
    for e in sorted(evs, key=lambda e: int(e.get("seq") or 0)):
        t, p = e.get("type"), e.get("payload") or {}
        if t == "ObjectRegistered":
            st["real"] = not (p.get("isSynthetic") or p.get("isDiscovery"))
            st["m1"] = p.get("m1") or st["m1"]                  # v1.2: a test object of m1_intake.py (set, half, pair, spare)
        elif t == "AssistantsRequested": st["asked"] = True
        elif t == "MetadataImported":
            st["imported"] = True; st["record"] = p.get("record") or {}
            st["info"] = (st["record"].get("record_type") == "info")
            st["real"] = st["real"] and not (p.get("isSynthetic") or p.get("isDiscovery"))
        elif t == "MetadataProposed": st["proposed"] = True
        elif t in ("RecordValidated", "RecordEdited"):
            st["validated"] = True
            if (e.get("actor") or {}).get("type") == "person": st["by_person"] = True
            elif t == "RecordValidated" and p.get("decision") == "carried_over": st["carried"] = True
        elif t == "Published": st["public"] = True
        elif t in ("Unpublished", "Withdrawn", "RightsRevoked"): st["public"] = False
        elif t == "ObjectStatusChanged" and (p.get("status") or "").lower() not in ("", "in_collection", "on_loan"): st["left"] = True
        elif t == "ProvenanceAssessed": st["trace"] = True; st["trace_read"] = False
        elif t == "ProvenanceReviewed": st["trace_read"] = True
        elif t == "MediaAttached": st["has_image"] = True
    rec = st["record"]
    st["has_image"] = st["has_image"] or bool(rec.get("has_image"))
    st["title"] = str(rec.get("title") or "")
    st["richness"] = sum(1 for k in ("author", "date", "technique", "description", "history", "dimensions") if rec.get(k))
    return st


def intake_sets(by_obj: dict) -> list:
    """v1.2 - the sets of test objects m1_intake.py registered."""
    return sorted({(object_state(evs).get("m1") or {}).get("set") for evs in by_obj.values()} - {None})


def pick_set(sets: list, letter: str = "") -> str | None:
    """pick_set."""
    mine = [x for x in sets if (x.endswith("-" + letter) if letter else not re.search(r"-[A-Z]$", x))]
    return max(mine) if mine else None


def candidates(by_obj: dict, measure: str, exclude: set, manual_pool: str = "fresh", set_name: str | None = None) -> dict:
    """manual_pool (M1): "intake" (v1.2, the default) = the test objects of one m1_intake.py set - an object that arrived with no record:
    manual = no proposal, never validated, assistants never asked; assisted = Folio's proposal waiting, never validated. "fresh" and
    "carried" (v1.0, v1.1) take records that already exist - kept for the record, they do not test the x5 claim (15 Oct 15:54)."""
    out = {"manual": [], "assisted": []}
    if measure == "M1" and manual_pool == "intake":
        for ref, evs in sorted(by_obj.items()):
            st = object_state(evs); m1 = st.get("m1") or {}
            if ref in exclude or not m1 or m1.get("set") != set_name or st["validated"] or st["left"] or st["asked"] or not st["has_image"]:
                continue
            if m1.get("half") == "manual" and not st["proposed"]: out["manual"].append((ref, st))
            elif m1.get("half") == "assisted" and st["proposed"]: out["assisted"].append((ref, st))
        return out
    for ref, evs in sorted(by_obj.items()):
        if ref in exclude: continue
        st = object_state(evs)
        if not st["real"] or st["info"] or not st["imported"] or st["left"]: continue
        if measure == "M1":
            if manual_pool == "carried" and st["carried"] and not st["by_person"] and not st["proposed"] and not st["public"] \
                    and st["record"].get("title") and st["richness"] >= 2:
                out["manual"].append((ref, st)); continue
            if st["validated"]: continue
            if manual_pool == "carried":
                if st["proposed"]: out["assisted"].append((ref, st))
                continue
            if not st["proposed"] and st["record"].get("title") and st["richness"] >= 2: out["manual"].append((ref, st))
            elif st["proposed"]: out["assisted"].append((ref, st))
        else:
            if st["record"].get("history") and not st["trace"]: out["manual"].append((ref, st))
            elif st["trace"] and not st["trace_read"]: out["assisted"].append((ref, st))
    return out


def choose(cands: dict, n: int, seed: int, manual_path: str = "") -> list[dict]:
    rng = random.Random(seed)
    picked = {}
    for mode in ("manual", "assisted"):
        ranked = sorted(cands[mode], key=lambda x: (-int(x[1]["has_image"]), -x[1]["richness"], x[0]))[: max(n * 3, n)]
        picked[mode] = sorted(rng.sample(ranked, min(n, len(ranked))), key=lambda x: x[0])
    half = lambda xs: (xs[: (len(xs) + 1) // 2], xs[(len(xs) + 1) // 2:])
    m1, m2 = half(picked["manual"]); a1, a2 = half(picked["assisted"])
    order = [("manual", x) for x in m1] + [("assisted", x) for x in a1] + [("assisted", x) for x in a2] + [("manual", x) for x in m2]
    return [{"order": i + 1, "mode": mode, "ref": ref, "title": st["title"][:90], "photo": st["has_image"], "url": f"{WORKBENCH}/objects/{ref}" + (manual_path if mode == "manual" else "")}
            for i, (mode, (ref, st)) in enumerate(order)]


def choose_intake(cands: dict, n: int) -> list[dict]:
    """v1.2 - the set is already drawn (pairs, a coin toss in each): its pairs in order, a spare only in place of a missing object of its own
    half; blocks manual · assisted · assisted · manual, the first pairs in blocks 1-2 and the last in blocks 3-4. By hand opens the hand form."""
    picked = {}
    for mode in ("manual", "assisted"):
        regular = sorted((x for x in cands[mode] if not (x[1]["m1"] or {}).get("spare")), key=lambda x: (int((x[1]["m1"] or {}).get("pair") or 0), x[0]))
        spare = sorted((x for x in cands[mode] if (x[1]["m1"] or {}).get("spare")), key=lambda x: x[0])
        picked[mode] = (regular + spare)[:n]
    half = lambda xs: (xs[: (len(xs) + 1) // 2], xs[(len(xs) + 1) // 2:])
    m1, m2 = half(picked["manual"]); a1, a2 = half(picked["assisted"])
    order = [("manual", x) for x in m1] + [("assisted", x) for x in a1] + [("assisted", x) for x in a2] + [("manual", x) for x in m2]
    return [{"order": i + 1, "mode": mode, "ref": ref, "title": st["record"].get("inventory") or ref, "photo": st["has_image"],
             "pair": (st["m1"] or {}).get("pair"), "spare": bool((st["m1"] or {}).get("spare")),
             "inputs": "archive" if isinstance(st["record"].get("register_entry"), dict) and st["record"]["register_entry"] else "photo",
             "url": f"{WORKBENCH}/objects/{ref}" + ("/catalogue" if mode == "manual" else "")} for i, (mode, (ref, st)) in enumerate(order)]


def shown(path: str) -> str:
    """v1.2 - how a file is named in a "next:" line: bare when it lives in eval/sessions (the commands run from the eval folder)."""
    return os.path.basename(path) if os.path.dirname(os.path.abspath(path)) == os.path.abspath(SESSIONS) else path


def _refs(path: str) -> set:
    try:
        data = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    items = data.get("questions") or data.get("objects") or [] if isinstance(data, dict) else data
    return {str(i.get("ref")) for i in items if isinstance(i, dict) and i.get("ref")}


def make_plan(by_obj: dict, a, exclude: set = frozenset(), log=print) -> dict:
    """The plan from the store's objects (pure: no store, no file). v1.2: M1 takes the intake pool by default.
    v1.3: the bar (Bar v2 unless --bar 7) and the design go into the plan; a set with no by-hand object is planned assisted only by itself,
    and --assisted-only takes the half with Folio of a paired set (or M13's unread chains); n is the set's own n."""
    pool, set_name = "fresh", None
    n = a.n
    bar = getattr(a, "bar", None) or "v2"
    alone = bool(getattr(a, "assisted_only", False))
    if a.measure == "M1" and a.manual_pool == "intake":
        sets = intake_sets(by_obj); set_name = pick_set(sets, getattr(a, "set", "") or "")
        pool = "intake"
        log(f"M1 test objects (m1_intake.py): {len(sets)} set(s) - using {set_name or 'none'}")
        if not set_name:
            log("  no set of test objects in the store - run m1_intake.py plan, register and propose first")
        marks = [object_state(evs).get("m1") or {} for evs in by_obj.values()]
        marks = [m for m in marks if m.get("set") == set_name]
        n = n or max([int(m.get("pair") or 0) for m in marks] + [0])
        if set_name and marks and not any(m.get("half") == "manual" for m in marks):
            alone = True
            log("  the set holds no by-hand object - the plan is assisted only by itself")
        elif alone:
            log("  --assisted-only: the half with Folio of a paired set - its by-hand half is not timed")
    elif a.measure == "M1":
        fresh = candidates(by_obj, "M1", exclude, "fresh"); carried = candidates(by_obj, "M1", exclude, "carried")
        log(f"M1 manual pools: fresh {len(fresh['manual'])} (no proposal, never validated) - carried {len(carried['manual'])} (carried over, not public, untouched)")
        n = n or 10
        pool = a.manual_pool if a.manual_pool != "auto" else ("fresh" if len(fresh["manual"]) >= n else "carried")
        log("  VOID FOR M1: these records already exist - they do not test the x5 claim (decision 15 Oct 15:54); the plan is marked so")
    elif alone:
        log(f"  --assisted-only: only {'Trace' if a.measure == 'M13' else 'Folio'}'s waiting {'chains' if a.measure == 'M13' else 'proposals'}"
            " - the by-hand time is the museum's own figure")
    n = n or 10
    c = candidates(by_obj, a.measure, exclude, pool, set_name)
    if alone:
        c["manual"] = []                                        # v1.3: no by-hand half is timed
    log(f"{a.measure} candidates: {len(c['manual'])} for the manual half ({pool}), {len(c['assisted'])} for the assisted half (pool, evaluation set and fixtures excluded)")
    if len(c["assisted"]) < n or (not alone and len(c["manual"]) < n):
        log(f"  fewer than {n} {'with the assistant' if alone else 'in a half'} - the plan takes what there is; say so beside the result")
    objects = choose_intake(c, n) if pool == "intake" else choose(c, n, a.seed, "/correct" if pool == "carried" else "")
    inputs = None
    if pool == "intake":
        found = sorted({o["inputs"] for o in objects})
        inputs = found[0] if len(found) == 1 else "mixed"
        log(f"  inputs: {INPUTS.get(inputs) or 'MIXED (' + ', '.join(found) + ') - both halves must get the same; register one set with one --inputs'}")
    if a.measure == "M1":
        log(f"  bar: {BARS.get(bar, bar)}")
    log(f"  design: {DESIGNS['assisted-only' if alone else 'paired']}")
    return {"measure": a.measure, "version": VERSION, "made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "seed": a.seed,
            "manual_pool": pool, "set": set_name, "inputs": inputs, "valid_for_claim": a.measure != "M1" or pool == "intake",
            "bar": bar if a.measure == "M1" else None, "design": "assisted-only" if alone else "paired", "n": n, "objects": objects}


def pick(a) -> int:
    sys.path.insert(0, os.path.join(REPO, "data"))
    from load_events import get_container
    container = get_container(create=False)
    by_obj = {}
    for e in container.query_items("SELECT * FROM c", enable_cross_partition_query=True):
        by_obj.setdefault(e["objectId"], []).append(e)
    exclude = set()
    if os.path.exists(POOL_FILE):
        exclude |= {o.get("ref") for o in json.load(open(POOL_FILE, encoding="utf-8")).get("objects", [])}
    exclude |= _refs(EVAL_FILE)
    plan = make_plan(by_obj, a, exclude)
    os.makedirs(SESSIONS, exist_ok=True)
    out = a.out or os.path.join(SESSIONS, f"{a.measure}-plan-{datetime.date.today():%Y-%m-%d}.json")
    json.dump(plan, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for o in plan["objects"]:
        slot = "slot" if plan.get("design") == "assisted-only" else "pair"     # v1.3: one object per slot in an assisted-only set
        tag = ("spare" if o.get("spare") else f"{slot} {o['pair']}") if plan["manual_pool"] == "intake" else ("photo" if o["photo"] else "")
        print(f"  {o['order']:2} {o['mode']:8} {o['ref']:18} {tag:7} {o['title'][:60]}")
    print(f"\nplan written: {shown(out)}" + (" (eval\\sessions)" if shown(out) != out else ""))
    print(f'next, from the eval folder:\n  $plan = "{shown(out)}"\n  python timed_sessions.py run $plan --person "<name>"')
    return 0


# ----------------------------------------------------------------------------- 2 run (the stopwatch)
FIELDS_V11 = ["measure", "session_date", "person", "order", "ref", "mode", "title", "started_utc", "stopped_utc", "active_seconds", "paused_seconds", "outcome", "note"]
FIELDS_V12 = FIELDS_V11 + list(NEW_COLUMNS)
FIELDS = FIELDS_V12 + list(NEW_COLUMNS_V13)


def in_sessions(path: str) -> str:
    """v1.1: a bare file name is looked up in eval/sessions when it is not in the folder the command runs in - the plan and the
    timings file can be named without a folder (the operator's chat shows folder\\file as file)."""
    if path and not os.path.exists(path) and os.path.exists(os.path.join(SESSIONS, os.path.basename(path))):
        return os.path.join(SESSIONS, os.path.basename(path))
    return path


def utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def card(o: dict, plan: dict, measure: str) -> list[str]:
    """What the person reads before starting an object (v1.2: the M1 bar card, both halves; v1.3: the plan's bar - Bar v2, or the
    seven-field bar of a plan made with --bar 7 or by v1.2)."""
    lines = []
    if measure == "M1" and plan.get("manual_pool") == "intake":
        archive = (o.get("inputs") or plan.get("inputs")) == "archive"
        v2 = (plan.get("bar") or "7") == "v2"
        count = "eleven" if v2 else "seven"
        if o["mode"] == "manual":
            lines.append(f"   by hand, from nothing: the hand form (the archive entry beside the photograph) - fill the {count} fields to the bar, then Validate"
                         if archive else f"   by hand, from nothing: the hand form - fill the {count} fields to the bar, then Validate")
        elif v2:
            lines.append("   with Folio: choose 'Edit then validate'; check every field against the photograph" + (" and the register line" if archive else "")
                         + ";\n   type the inscriptions (Folio leaves them); replace or clear any « — » left in a box; then Validate -\n"
                         "   never 'Ask the assistants again' or 'Send back': the agent host holds nothing back, and its seconds would be timed")
        else:
            lines.append("   with Folio: review every proposed field to the same bar and fill its gaps (title, author, date ...), then Validate -\n"
                         "   never 'Ask the assistants again' or 'Send back': the agent host holds nothing back, and its seconds would be timed")
        bar_card = (BAR_V2_CARD_ARCHIVE if archive else BAR_V2_CARD) if v2 else (BAR_CARD_ARCHIVE if archive else BAR_CARD)
        lines += [f"     {f:12} {t}" for f, t in bar_card]
        lines += [f"   {x}" for x in (RULE_CARD_ARCHIVE if archive else RULE_CARD)]
        if v2:
            lines.append("   speed is not the only thing measured: a gap, or a fact the archive entry gives left blank, falls below the bar;"
                         if archive else "   speed is not the only thing measured: a gap falls below the bar;")
            lines.append("   whatever differs from the museum's own notice is read before any result")
    elif measure == "M1":
        if o["mode"] == "manual" and plan.get("manual_pool") == "carried":
            lines += ["   by hand: the correction form shows the record's own fields - bring them to the bar from the record and the photograph;",
                      "   reason: M1 manual - Save; the work's page then shows the new validation (nothing public changes: the record is not public)"]
        elif o["mode"] == "manual":
            lines.append("   by hand: the raw record and the photograph only - do not look at any proposal")
        else:
            lines.append("   with Folio: review every proposed field (accept, edit or reject), then validate")
    elif o["mode"] == "manual":
        lines.append("   by hand: the museum's own texts only - write the chain, grade each link, note the gaps")
    else:
        lines.append("   with Trace: read the chain, check each link's source sentence, then Read or Flag")
    return lines


def run(a, read=input, clock=time.monotonic) -> int:
    a.plan = in_sessions(a.plan)
    plan = json.load(open(a.plan, encoding="utf-8"))
    measure = plan["measure"]
    person = re.sub(r"[^A-Za-z0-9_-]+", "_", a.person or "anon")
    os.makedirs(SESSIONS, exist_ok=True)
    out = in_sessions(a.out) if a.out else os.path.join(SESSIONS, f"{measure}-{datetime.date.today():%Y-%m-%d}-{person}.csv")
    done = set()
    if os.path.exists(out):
        rd = csv.DictReader(open(out, encoding="utf-8"))
        if list(rd.fieldnames or []) != FIELDS:                     # v1.2: never append new columns under an older header
            print(f"{shown(out)} was written by an older version of this script - name a new timings file with --out")
            return 1
        done = {r["ref"] for r in rd}
    new = not os.path.exists(out)
    f = open(out, "a", encoding="utf-8", newline=""); w = csv.DictWriter(f, fieldnames=FIELDS)
    if new: w.writeheader(); f.flush()
    pool, set_name = plan.get("manual_pool") or "", plan.get("set") or ""
    print(f"{measure} - {MEASURES[measure]['name']} - {person} - saving to {shown(out)}")
    if measure == "M1" and plan.get("valid_for_claim") is False:
        print("VOID FOR M1: this plan's records already existed - it does not test the x5 claim (15 Oct 15:54)")
    if plan.get("inputs"):
        print(f"inputs, both halves: {INPUTS.get(plan['inputs'], 'MIXED - not one test; register one set with one --inputs')}")
    bar = (plan.get("bar") or "7") if measure == "M1" else ""
    design = plan.get("design") or "paired"
    if bar:
        print(f"bar: {BARS.get(bar, bar)}")
    print(f"design: {DESIGNS.get(design, design)}")
    print("Enter = start (the page is open) / stop (it is validated) · p = pause / resume · s = skip or abandon · q = quit (an object running is abandoned)")
    for o in plan["objects"]:
        if o["ref"] in done: continue
        print(f"\n[{o['order']}/{len(plan['objects'])}] {o['mode'].upper():8} {o['ref']}  {o['title'][:70]}\n   open: {o['url']}")
        for line in card(o, plan, measure):
            print(line)
        row = {"measure": measure, "session_date": f"{datetime.date.today()}", "person": person, "order": o["order"], "ref": o["ref"], "mode": o["mode"],
               "title": o["title"], "pool": pool, "set": set_name, "flag": "", "inputs": o.get("inputs") or plan.get("inputs") or "",
               "bar": bar, "design": design}
        cmd = read("   press Enter when the page is open (s skip, q quit) > ").strip().lower()
        if cmd == "q": break
        if cmd == "s":
            note = read("   why skipped? > ").strip()
            w.writerow({**row, "started_utc": "", "stopped_utc": "", "active_seconds": "", "paused_seconds": "", "outcome": "skipped", "note": note}); f.flush()
            continue
        started, t0, paused, pause_at, quit_after = utc(), clock(), 0.0, None, False
        while True:
            cmd = read("   running - Enter when validated, p pause, s abandon, q abandon and quit > ").strip().lower()
            if cmd == "p":
                if pause_at is None: pause_at = clock(); print("   paused - p again to resume")
                else: paused += clock() - pause_at; pause_at = None; print("   resumed")
                continue
            if pause_at is not None: paused += clock() - pause_at; pause_at = None
            active = round(clock() - t0 - paused, 1)
            outcome = "abandoned" if cmd in ("s", "q") else "done"      # v1.2: q while running abandons the object (v1.1 saved it as done)
            quit_after = cmd == "q"
            quick = outcome == "done" and active < 60
            if quick:
                print("   FLAG: under a minute - it is kept, flagged, and read before any result")
            note = read("   under a minute - say why > " if quick else "   note (optional; r = I recognised the work) > ").strip()
            flags = (["under_1_min"] if quick else []) + (["recognised"] if re.match(r"(r|recogni[sz]ed|reconnu)(\b|$)", note.lower()) else [])
            w.writerow({**row, "started_utc": started, "stopped_utc": utc(), "active_seconds": active, "paused_seconds": round(paused, 1),
                        "outcome": outcome, "note": note, "flag": " ".join(flags)}); f.flush()
            print(f"   {outcome}: {active / 60:.1f} min" + (f"  [{' '.join(flags)}]" if flags else ""))
            break
        if quit_after: break
    f.close()
    print(f"\nsaved {shown(out)}" + (" (eval\\sessions)" if shown(out) != out else ""))
    print(f'next, from the eval folder:\n  $csv = "{shown(out)}"\n  python timed_sessions.py score $csv --check-events')
    return 0


# ----------------------------------------------------------------------------- 3 score
def _median(xs): return statistics.median(xs) if xs else None


def _q(xs, p):
    if not xs: return None
    s = sorted(xs); k = (len(s) - 1) * p; lo = int(k); hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def score_rows(rows: list[dict], measure: str, seed: int = 34) -> dict:
    mins = {m: [float(r["active_seconds"]) / 60 for r in rows if r.get("mode") == m and r.get("outcome") == "done" and r.get("active_seconds")] for m in ("manual", "assisted")}
    man, ass = _median(mins["manual"]), _median(mins["assisted"])
    res = {"measure": measure, "n_manual": len(mins["manual"]), "n_assisted": len(mins["assisted"]),
           "skipped_or_abandoned": sum(1 for r in rows if r.get("outcome") != "done"),
           "manual_median_min": round(man, 1) if man is not None else None, "assisted_median_min": round(ass, 1) if ass is not None else None,
           "manual_iqr": [round(_q(mins["manual"], .25), 1), round(_q(mins["manual"], .75), 1)] if mins["manual"] else None,
           "assisted_iqr": [round(_q(mins["assisted"], .25), 1), round(_q(mins["assisted"], .75), 1)] if mins["assisted"] else None}
    if man and ass:
        ratio = man / ass
        rng = random.Random(seed); boots = []
        if len(mins["manual"]) >= 3 and len(mins["assisted"]) >= 3:
            for _ in range(2000):
                bm = _median([rng.choice(mins["manual"]) for _ in mins["manual"]]); ba = _median([rng.choice(mins["assisted"]) for _ in mins["assisted"]])
                if ba: boots.append(bm / ba)
        ci = [round(_q(boots, .05), 1), round(_q(boots, .95), 1)] if boots else None
        res.update({"times_faster": round(ratio, 1), "times_faster_90ci": ci, "time_down_pct": round(100 * (1 - ass / man), 1)})
        if measure == "M1":
            res["pass"] = ratio >= 5
            ins = {r.get("inputs") for r in rows if r.get("outcome") == "done"}
            given = {"archive": " (from its photograph and its inventory register entry)", "photo": " (from its photograph and measurements only)"}.get(ins.pop() if len(ins) == 1 else "", "")
            bars = {r.get("bar") or "7" for r in rows if r.get("outcome") == "done"}          # v1.3: the sentence names the bar
            named = {"v2": " - to the basic catalogue record (Bar v2: 11 fields)", "7": " - to the seven-field bar"}.get(bars.pop() if len(bars) == 1 else "", "")
            res["sentence"] = (f"Cataloguing an object that arrives with no record{given}: {man:.0f} min by hand, {ass:.1f} min with the assistant - {ratio:.1f} times faster "
                               f"(measured, {len(mins['manual'])} + {len(mins['assisted'])} objects{', 90 % interval ' + str(ci[0]) + '-' + str(ci[1]) + 'x' if ci else ''}; target 5x){named}.")
        else:
            res["pass"] = (1 - ass / man) >= 0.60
            res["sentence"] = (f"Provenance research for one object: {man:.0f} min by hand, {ass:.0f} min reviewing the assistant's chain - "
                               f"time down {100 * (1 - ass / man):.0f} % (measured, {len(mins['manual'])} + {len(mins['assisted'])} objects; target at least 60 %).")
    people = sorted({r.get("person") for r in rows})
    if len(people) > 1:
        res["by_person"] = {p: score_rows([r for r in rows if r.get("person") == p], measure, seed).get("times_faster") for p in people}
    return res


PROPOSAL_FIELD = {"title": "title_display", "author": "author_display", "date": "date_normalised", "technique": "technique",
                  "dimensions": "dimensions", "description": "description", "keywords": "keywords"}


def _text(v) -> str:
    """v1.3 - a box's value as text; a box with no letter or digit (« — », « - », « ? ») is empty: a placeholder is not a value (found the
    night of 15 Oct: the edit page shows a declared gap as « — », and left there it became the record's value - v1.2 counted it as filled)."""
    v = " ; ".join(str(x) for x in v) if isinstance(v, list) else str(v if v is not None else "").strip()
    return v if any(ch.isalnum() for ch in v) else ""


def bar_check(rec: dict, noted=(), bar: str = "7", given: dict | None = None) -> dict:
    """v1.2 - the M1 bar, field by field: ok; noted (date or technique left empty with a reason - the person's, or Folio's declared gap);
    missing; short (fewer than three keywords); no unit (dimensions). « anonyme » is an author.
    v1.3 - bar='v2' reads Bar v2 (design note 1b.3). Never empty: title, author (« anonyme » counts), dimensions (with a unit), inscription
    (« aucune inscription visible » counts), description (20 words at least), keywords (five at least). May stay empty with a reason: date,
    period, school, technique, subject. In (b), what the register line gives (given) is never a gap: its date, so the period, and its
    technique. Under both bars a box with no letter or digit is empty."""
    out = {}
    if bar != "v2":
        for f in CATALOGUE_FIELDS:
            v = _text(rec.get(f))
            if f == "keywords":
                k = len([x for x in re.split(r"[;,]", v) if _text(x)])
                out[f] = "ok" if k >= 3 else ("short" if k else "missing")
            elif f == "dimensions":
                out[f] = "ok" if re.search(r"\b(mm|cm|m)\b", v) else ("no unit" if v else "missing")
            elif v:
                out[f] = "ok"
            else:
                out[f] = "noted" if f in ("date", "technique") and f in noted else "missing"
        return out
    gate = {g for k, fs in GIVEN_GATE.items() if _text((given or {}).get(k)) for g in fs}
    for f in BAR_V2_FIELDS:
        v = _text(rec.get(f))
        if f == "keywords":
            k = len([x for x in re.split(r"[;,]", v) if _text(x)])
            out[f] = "ok" if k >= 5 else ("short" if k else "missing")
        elif f == "dimensions":
            out[f] = "ok" if re.search(r"\b(mm|cm|m)\b", v) else ("no unit" if v else "missing")
        elif f == "description":
            words = len([w for w in v.split() if any(ch.isalnum() for ch in w)])
            out[f] = "ok" if words >= 20 else ("short" if words else "missing")
        elif v:
            out[f] = "ok"
        elif f in gate:
            out[f] = "missing (the register line gives it)"
        else:
            out[f] = "noted" if f in OPTIONAL_V2 and f in noted else "missing"
    return out


def below_bar(bar: dict) -> list[str]:
    """v1.3 - the fields below the bar, as the verdict names them ('date', 'keywords short', 'date missing (the register line gives it)')."""
    return [f if v == "missing" else f"{f} {v}" for f, v in bar.items() if v not in ("ok", "noted")]


def _fold(s) -> str:
    """v1.3 - lower case, accents off, letters, digits and the minus sign only (to read a record against the museum's notice)."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9-]+", " ", s).strip()


_STOP = {"sur", "les", "des", "une", "aux", "avec", "dans", "par", "pour", "est", "son", "ses", "sans", "the", "and", "with", "vers", "dit"}
_GENERIC = {"technique": {"peinture", "technique", "techniques", "materiau", "materiaux", "matiere"}, "inscription": {"inscription", "inscriptions"},
            "subject": {"representation", "sujet"}}
_PARTICLES = {"de", "du", "des", "la", "le", "les", "van", "von", "der", "den", "del", "della", "di", "da", "dit", "dite", "et"}
_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50}


def _words(s, field: str = "") -> set:
    return {w for w in re.findall(r"[a-z]+", _fold(s)) if len(w) >= 3 and w not in _STOP} - _GENERIC.get(field, set())


def _surnames(s) -> list:
    """each name in an author field: (its first word - the surname, as the museum writes NAME Forenames - and all its words); dates out."""
    out = []
    for part in re.split(r"[;/]", re.sub(r"\([^)]*\)", " ", str(s or ""))):
        ws = [w for w in re.findall(r"[a-z]+", _fold(part)) if len(w) >= 3 and w not in _PARTICLES]
        if ws:
            out.append((ws[0], set(ws)))
    return out


def _roman(s: str) -> int:
    total = 0
    for i, ch in enumerate(s):
        v = _ROMAN[ch]
        total += -v if i + 1 < len(s) and _ROMAN[s[i + 1]] > v else v
    return total


def _span(s):
    """the years a date gives, as (first, last): « En 1807 », « 1880-1890 », « Vers -460 », « 460 av. J.-C. », « 19e siècle », « XIXe siècle »."""
    f = _fold(s)
    bc = bool(re.search(r"\bav(ant)? ?j", f))
    years = [int(y) for y in re.findall(r"(?<![0-9])-?[0-9]{3,4}(?![0-9])", f)]
    if years:
        years = [-abs(y) for y in years] if bc else years
        return min(years), max(years)
    cents = [int(c) for c in re.findall(r"\b([0-9]{1,2}) ?(?:e|eme|er)? siecle", f)] + [_roman(c) for c in re.findall(r"\b([ivxl]+) ?(?:e|eme)? siecle", f)]
    if cents:
        lo, hi = min(cents), max(cents)
        return (-hi * 100, -(lo - 1) * 100 - 1) if bc else ((lo - 1) * 100 + 1, hi * 100)
    return None


def _agree(field: str, mine: str, theirs: str) -> bool:
    if field == "author":                                       # the notice's surname (the museum writes NAME Forenames) is in the record's name
        return any(fb in wa for _fa, wa in _surnames(mine) for fb, _wb in _surnames(theirs))
    if field == "date":
        x, y = _span(mine), _span(theirs)
        return (x[0] <= y[1] and y[0] <= x[1]) if x and y else _fold(mine) == _fold(theirs)
    if field == "inscription":                                  # « signé ; daté » against « signature », « date » : the same marks
        if {w[:4] for w in _words(mine, field)} & {w[:4] for w in _words(theirs, field)}:
            return True
    return bool(_words(mine, field) & _words(theirs, field)) or bool(set(re.findall(r"[0-9]{3,4}", mine)) & set(re.findall(r"[0-9]{3,4}", theirs)))


def notice_check(rec: dict, held: dict) -> dict:
    """v1.3 - the reviewed record against the museum's own notice, held back in the sealed set (design note 1b.11): author, date, technique,
    inscription and subject, each 'agrees', 'differs' or 'missed' (the notice has it, the record does not - an inscription left as « aucune
    inscription visible » included). Lenient on form: accents, case, word order, life dates, « En 1807 » against « 1807 ». Every difference
    and every miss is a flag read with the person before any result: a difference can be honest (the notice may be the one that is short)."""
    out = {}
    for f in NOTICE_FIELDS:
        mine = _text(rec.get(f))
        theirs = _text(held.get(f) if f != "inscription" else (held.get("inscription") or held.get("inscriptions")))
        none_mine = not mine or (f == "inscription" and "aucune inscription" in _fold(mine))
        if not theirs:
            out[f] = "agrees" if none_mine else "differs"
        elif none_mine:
            out[f] = "missed"
        else:
            out[f] = "agrees" if _agree(f, mine, theirs) else "differs"
    return out


def noted_gaps(ev: dict, evs: list[dict]) -> set:
    """v1.2 - the fields a validation leaves empty WITH a reason: the hand form's reasons, or the gaps Folio declared in the proposal validated."""
    p = ev.get("payload") or {}
    noted = set((p.get("gaps") or {}).keys())
    if p.get("proposal_seq"):
        prop = next((e for e in evs if e.get("type") == "MetadataProposed" and int(e.get("seq") or 0) == int(p["proposal_seq"])), None)
        spec = ((prop or {}).get("payload") or {}).get("proposal") or {}
        noted |= {f for f, pf in PROPOSAL_FIELD_V2.items() if isinstance(spec.get(pf), dict) and spec[pf].get("gap")}   # v1.3: all eleven
    return noted


def sealed_records(set_name: str | None) -> dict:
    """v1.2 - each test object's held-back record and what its archive entry gave (a source, never a copy), from m1_intake.py's sealed
    set file (the copy check); {} when there is none."""
    if not set_name:
        return {}
    path = in_sessions(set_name if set_name.endswith(".json") else set_name + ".json")
    try:
        return {o["ref"]: {"held": o.get("held_back") or {}, "given": o.get("archive") or {}} for o in json.load(open(path, encoding="utf-8")).get("objects", [])}
    except (OSError, ValueError):
        return {}


def check_events(rows: list[dict], measure: str, events: list[dict], sealed: dict | None = None) -> dict:
    """Each timed object was really validated (M1) / reviewed (M13) in the store between its start and five minutes after its stop;
    for M1, how many catalogue fields the validated record carries (completeness per half - speed bought with gaps would show).
    v1.2 (M1): the validation must be a person's; the bar is read field by field; each record is compared with the held-back one."""
    want = MEASURES[measure]["done"]
    by = {}
    for e in events: by.setdefault(e.get("objectId"), []).append(e)
    seen, fields, per = {"manual": [0, 0], "assisted": [0, 0]}, {"manual": [], "assisted": []}, {}
    try:
        from m1_intake import copy_flags
    except Exception:                                                   # pragma: no cover - the two files ship together
        copy_flags = None
    for r in rows:
        if r.get("outcome") != "done" or not r.get("started_utc"): continue
        mode = r["mode"]; seen[mode][1] += 1
        t0 = r["started_utc"]; t1 = (datetime.datetime.strptime(r["stopped_utc"], "%Y-%m-%dT%H:%M:%SZ") + datetime.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        hits = [e for e in by.get(r["ref"], []) if e.get("type") == want and t0 <= str(e.get("ts") or "")[:20].rstrip("Z") + "Z" <= t1
                and (measure != "M1" or (e.get("actor") or {}).get("type") == "person")]
        if hits:
            seen[mode][0] += 1
            if measure == "M1":
                rec = (hits[-1].get("payload") or {}).get("record_after") or (hits[-1].get("payload") or {}).get("record") or {}
                fields[mode].append(sum(1 for k in CATALOGUE_FIELDS if rec.get(k)))
                bar_id = r.get("bar") or "7"                    # v1.3: each row's own bar; a row with none was written under the seven-field bar
                sv = (sealed or {}).get(r["ref"]) or {}
                bar = bar_check(rec, noted_gaps(hits[-1], by.get(r["ref"], [])), bar_id, sv.get("given"))
                per[r["ref"]] = {"mode": mode, "bar_id": bar_id, "bar": bar,
                                 "below": below_bar(bar) if bar_id == "v2" else [f for f, v in bar.items() if v not in ("ok", "noted")],
                                 "copy": (copy_flags(rec, sealed[r["ref"]]["held"], sealed[r["ref"]]["given"]) if copy_flags and sealed and r["ref"] in sealed else []),
                                 "notice": notice_check(rec, sv.get("held") or {}) if bar_id == "v2" and sv else None}
        elif measure == "M1":
            per[r["ref"]] = {"mode": mode, "bar_id": r.get("bar") or "7", "not_found": True, "below": [], "copy": [], "notice": None}
    out = {"found_in_store": {m: f"{seen[m][0]} of {seen[m][1]}" for m in seen}}
    if measure == "M1":
        out["catalogue_fields_median"] = {m: _median(fields[m]) for m in fields}
        out["bar_met"] = {m: f"{sum(1 for o in per.values() if o['mode'] == m and not o.get('not_found') and not o['below'])} of {seen[m][1]}" for m in seen}
        out["objects"] = per
        out["copy_check"] = "on" if sealed and copy_flags else "off (no sealed set found)"
        notices = [o["notice"] for o in per.values() if o.get("notice")]
        if notices:                                             # v1.3: the museum's own notice, 5 checks an object
            out["notice"] = {"agree": sum(v == "agrees" for n in notices for v in n.values()), "checks": sum(len(n) for n in notices)}
    return out


def set_data(set_name: str | None) -> dict:
    """v1.3 - the set file m1_intake.py wrote (eval/sessions/<set>.json, sealed: read by the score, never shown), or {}."""
    if not set_name:
        return {}
    try:
        data = json.load(open(in_sessions(set_name if set_name.endswith(".json") else set_name + ".json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def folio_seconds(set_name: str | None) -> dict:
    """v1.3 - Folio's own seconds per test object, kept beside the set by m1_intake.py propose (<set>-folio.json); {} when there is none.
    Shown beside the person's review time, never added to it (protocol, 12 Oct: the proposal is waiting before the record is opened; M7)."""
    if not set_name:
        return {}
    try:
        objs = json.load(open(in_sessions(re.sub(r"\.json$", "", set_name) + "-folio.json"), encoding="utf-8")).get("objects") or {}
    except (OSError, ValueError, AttributeError):
        return {}
    out = {}
    for ref, v in objs.items():
        try:
            out[ref] = float(v["seconds"])
        except (TypeError, KeyError, ValueError):
            pass
    return out


def museum_figure(measure: str, minutes=None, span: str = "", label: str = "") -> dict | str:
    """v1.3 - the by-hand figure an assisted-only session is read against: the museum's own, supplied at the score (--baseline-min,
    --baseline-range, --baseline-label) and then named as supplied, else the stated working assumption (MUSEUM_FIGURE). Its lines, strict
    first: the range's low end, the figure, the range's high end. A text instead of a dict is the reason the figure cannot be read."""
    base = MUSEUM_FIGURE[measure]
    label = (label or "").strip()
    supplied = minutes is not None or bool((span or "").strip()) or bool(label)
    m = float(minutes) if minutes is not None else base["minutes"]
    if (span or "").strip():
        parts = [x for x in re.split(r"[^0-9.]+", span.strip()) if x]
        if len(parts) != 2:
            return "--baseline-range takes two numbers of minutes, e.g. 20-80"
        lo, hi = sorted(float(x) for x in parts)
    elif supplied:
        lo = hi = m
    else:
        lo, hi = base["range"]
    if m <= 0 or not lo <= m <= hi:
        return f"the figure ({m:g} min) must be above 0 and inside its range ({lo:g}-{hi:g} min)"
    lines = sorted({lo, m, hi})
    names = {b: f"at {b:g} min" + (" (strict)" if b == lo and lo < m else ((" (the museum's figure)" if supplied else " (working assumption)") if b == m else ""))
             for b in lines}
    return {"measure": measure, "minutes": m, "range": [lo, hi], "lines": lines, "names": names, "supplied": supplied,
            "label": MUSEUM_LABEL if not supplied else
            f"manual time: the museum's own figure (supplied in a proof of concept: {label or 'given at the score'}), not measured in this session",
            "source": base["source"] if not supplied else (label or "supplied at the score"),
            "words": base["words"] if not supplied else f"the museum's own figure of {m:g} minutes an object" + (f" ({lo:g} at the strict end)" if lo < m else "")}


def museum_score(rows: list[dict], measure: str, fig: dict, pass_at: float, folio: dict, sc: dict | None, seed: int = 34) -> dict:
    """v1.3 - the assisted-only design (design note 1b.11): the HEADLINE is the person's review and correction time per object; beside it
    the assistant's own seconds, an end-to-end figure and the quality; then one neutral line per baseline, strict first (ratio, its 90 %
    interval from the timed half alone, the median it needs, MET or NOT MET, N). --pass-at only names the line the summary calls the headline."""
    spec = MUSEUM_FIGURE[measure]
    done = [r for r in rows if r.get("mode") == "assisted" and r.get("outcome") == "done" and r.get("active_seconds")]
    mins = [float(r["active_seconds"]) / 60 for r in done]
    med, n = _median(mins), len(mins)
    out = {"design": "assisted-only", "pass_at": pass_at,
           "figure": {k: fig[k] for k in ("minutes", "range", "lines", "supplied", "label", "source", "words")},
           "headline": {"median_min": round(med, 1) if med is not None else None, "n": n,
                        "iqr": [round(_q(mins, .25), 1), round(_q(mins, .75), 1)] if mins else None}}
    secs = {r["ref"]: folio.get(r["ref"]) for r in done}
    have = [s for s in secs.values() if s is not None]
    out["assistant_seconds"] = {"median_s": round(_median(have), 1) if have else None, "n": len(have),
                                "range_s": [round(min(have), 1), round(max(have), 1)] if have else None,
                                "missing": sorted(ref for ref, s in secs.items() if s is None) if measure == "M1" else []}
    e2e = [float(r["active_seconds"]) / 60 + secs[r["ref"]] / 60 for r in done if secs.get(r["ref"]) is not None]
    out["end_to_end"] = {"median_min": round(_median(e2e), 1) if e2e else None, "n": len(e2e)}
    if measure == "M1" and sc:
        objs = sc.get("objects") or {}
        out["quality"] = {"bar_met": sum(1 for r in done if r["ref"] in objs and not objs[r["ref"]].get("not_found") and not objs[r["ref"]]["below"]),
                          "of": n, "notice_agree": (sc.get("notice") or {}).get("agree"), "notice_checks": (sc.get("notice") or {}).get("checks")}
    rng = random.Random(seed)
    boots = [_median([rng.choice(mins) for _ in mins]) for _ in range(2000)] if n >= 3 else []
    lines = []
    for b in fig["lines"]:
        need = spec["need"](b)
        if measure == "M1":
            value = round(b / med, 1) if med else None
            vals = [b / x for x in boots if x]
        else:
            value = round(100 * (1 - med / b), 1) if med is not None else None
            vals = [100 * (1 - x / b) for x in boots]
        lines.append({"at": b, "name": fig["names"][b], "value": value, "ci": [round(_q(vals, .05), 1), round(_q(vals, .95), 1)] if vals else None,
                      "needs_median_min": round(need, 1), "met": med is not None and med <= need + 1e-9, "n": n})
    out["lines"] = lines
    out["neutral"] = ("×5 " if measure == "M1" else "−60 % ") + " · ".join(f"{x['name']}: {'MET' if x['met'] else 'NOT MET'}" for x in lines)
    head = next(x for x in lines if x["at"] == pass_at)
    out["headline_result"] = "MET" if head["met"] else "NOT MET"
    out["headline_line"] = head["name"]
    out["needs_by_hand_min"] = round(spec["by_hand"](med), 1) if med else None
    if med is None:
        return out
    if measure == "M1":
        bars = {r.get("bar") or "7" for r in done}
        record = "the basic catalogue record (Bar v2: 11 fields)" if bars == {"v2"} else "the seven-field bar"
        q = out.get("quality") or {}
        beside = [f"the assistant's own {out['assistant_seconds']['median_s']:.0f} s" if have else "the assistant's own seconds not recorded",
                  f"{out['end_to_end']['median_min']:.1f} min end to end" if e2e else ""]
        quality = (f"; the record meets {'Bar v2' if bars == {'v2'} else 'the bar'} in {q.get('bar_met')} of {n}" if q else "") + \
                  (f", with {q['notice_agree']} of {q['notice_checks']} checks agreeing with the museum's own notice" if q.get("notice_checks") else "")
        shown_lines = [x for x in lines if x["at"] in (fig["range"][0], fig["minutes"])]
        figures = " and ".join(f"{x['value']:.1f} times faster at {x['at']:g} min" + (f" (90 % interval {x['ci'][0]}-{x['ci'][1]}x)" if x["ci"] else "")
                               for x in shown_lines)
        out["sentence"] = (f"The curator's review and correction of the assistant's waiting proposal, until the record meets {record}: a median of "
                           f"{med:.1f} min an object (N = {n}); beside it, {', '.join(x for x in beside if x)}{quality}. Against {fig['words']}: "
                           f"{figures}, N = {n}; target 5x - {fig['label']}.")
    else:
        x = lines[0]
        out["sentence"] = (f"The curator's review of the assistant's provenance chain for one object (Read or Flag): a median of {med:.0f} min (N = {n}); "
                           f"against {fig['words']}: time down {x['value']:.0f} %" + (f" (90 % interval {x['ci'][0]:.0f}-{x['ci'][1]:.0f} %)" if x["ci"] else "")
                           + f", N = {n}; target at least 60 % - {M13_SCOPE} - {fig['label']}.")
    return out


def _owner_found(owner: str, text_words: set) -> bool:
    words = [w for w in re.findall(r"[a-z]+", _fold(owner)) if len(w) >= 3 and w not in _PARTICLES]
    if not words:
        return True
    return max(words, key=len) in text_words and sum(w in text_words for w in words) * 2 >= len(words)


def owners_check(rows: list[dict], events: list[dict], owners: dict) -> dict:
    """v1.3 (M13, assisted only; design note 1b.11) - every former owner in the sealed answer must be in the chain reviewed (Trace's
    ProvenanceAssessed) or named in the person's Flag (ProvenanceReviewed); one missed is below the bar."""
    by = {}
    for e in events:
        by.setdefault(e.get("objectId"), []).append(e)
    out = {}
    for r in rows:
        if r.get("outcome") != "done":
            continue
        want = owners.get(r["ref"])
        if want is None:
            out[r["ref"]] = {"no_answer": True, "missed": []}
            continue
        text = " ".join(json.dumps(e.get("payload") or {}, ensure_ascii=False) for e in by.get(r["ref"], [])
                        if e.get("type") in ("ProvenanceAssessed", "ProvenanceReviewed"))
        words = set(re.findall(r"[a-z]+", _fold(text)))
        missed = [o for o in want if not _owner_found(o, words)]
        out[r["ref"]] = {"owners": len(want), "found": len(want) - len(missed), "missed": missed}
    return out


def sealed_owners(path: str) -> dict:
    """v1.3 (M13) - the sealed answer: {ref: [owners]} or {"objects": {ref: {"owners": [...]}}}; {} when it cannot be read."""
    try:
        data = json.load(open(in_sessions(path), encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    data = data.get("objects", data) if isinstance(data, dict) else {}
    return {ref: (v.get("owners") if isinstance(v, dict) else v) or [] for ref, v in data.items() if isinstance(v, (dict, list))}


def verdict(res: dict, rows: list[dict], measure: str, reviewed: str = "") -> list[str]:
    """v1.2 - why the output is not yet a result; empty when it is one. A broken test's output is never a finding about the assistant.
    v1.3 - one bar and one design per session; the fewest per half is the set's own n; in the assisted-only design, the timed half alone;
    a difference from the museum's notice and Folio's seconds not recorded are flags; M13 assisted only needs its sealed owners file."""
    reasons = []
    done = [r for r in rows if r.get("outcome") == "done"]
    designs = {r.get("design") or "paired" for r in done}
    alone = designs == {"assisted-only"}
    need = int(res.get("set_n") or 6)
    if len(designs) > 1:
        reasons.append("the design is not one (" + ", ".join(sorted(designs)) + ") - a session is paired or assisted only, never both")
    if measure == "M1":
        pools = {r.get("pool") or "" for r in done}
        if pools != {"intake"}:
            reasons.append("the objects did not arrive with no record (pool: " + ", ".join(sorted(p or "v1.1 or older" for p in pools)) + ") - not a test of the x5 claim")
        ins = {r.get("inputs") or "unknown" for r in done}
        if pools == {"intake"} and ins - {"archive", "photo"} or len(ins) > 1:
            reasons.append("the inputs are not one set's (" + ", ".join(sorted(ins)) + ") - both halves must get the same: with the archive entry, or without it")
        bars = {r.get("bar") or "7" for r in done}
        if len(bars) > 1:
            reasons.append("the bar is not one (" + ", ".join("Bar v2" if b == "v2" else "the seven-field bar" for b in sorted(bars))
                           + ") - a session that mixes bars is not a result yet")
        if alone:
            if res["n_assisted"] < need:
                reasons.append(f"fewer than {need} objects with Folio ({res['n_assisted']}; the fewest is the set's own n, {need})")
        elif min(res["n_manual"], res["n_assisted"]) < need:
            reasons.append(f"fewer than {need} objects in a half ({res['n_manual']} + {res['n_assisted']}; the fewest per half is the set's own n, {need})")
        sc = res.get("store_check")
        if not sc:
            reasons.append("the store was not checked - add --check-events")
        else:
            nf = [r for r, o in sc["objects"].items() if o.get("not_found")]
            if nf:
                reasons.append("not found validated by the person within its timing: " + ", ".join(nf))
            below = {r: o["below"] for r, o in sc["objects"].items() if o.get("below")}
            if below:
                reasons.append("below the bar: " + "; ".join(f"{r} ({', '.join(v)})" for r, v in below.items()) + " - leave out with --exclude and --why, or catalogue again")
    elif measure == "M13" and alone:
        if not res.get("store_check"):
            reasons.append("the store was not checked - add --check-events")
        if res["n_assisted"] < 3:
            reasons.append(f"fewer than 3 chains reviewed ({res['n_assisted']})")
        ow = res.get("owners")
        if ow is None:
            reasons.append("no sealed owners file - M13 assisted only is scored once a sealed file of each object's known former owners exists (--sealed)")
        else:
            missed = {r: o["missed"] for r, o in ow.items() if o.get("missed")}
            if missed:
                reasons.append("below the bar - owners missed in the chain reviewed and in the Flag: " + "; ".join(f"{r} ({', '.join(v)})" for r, v in missed.items()))
            if any(o.get("no_answer") for o in ow.values()):
                reasons.append("no sealed answer for: " + ", ".join(r for r, o in ow.items() if o.get("no_answer")))
    objs = ((res.get("store_check") or {}).get("objects")) or {}
    flags = [f"{r['ref']} {r['flag']}" for r in rows if r.get("flag") and r.get("outcome") == "done"]
    flags += [f"{ref} {', '.join(o['copy'])}" for ref, o in objs.items() if o.get("copy")]
    flags += [f"{ref} the museum's notice: " + ", ".join(f"{f} {v}" for f, v in o["notice"].items() if v != "agrees")
              for ref, o in objs.items() if o.get("notice") and any(v != "agrees" for v in o["notice"].values())]
    if (res.get("assistant_seconds") or {}).get("missing"):
        flags.append("Folio's own seconds were not recorded for " + ", ".join(res["assistant_seconds"]["missing"])
                     + " (m1_intake.py propose keeps them beside the set, <set>-folio.json)")
    if flags and not reviewed:
        reasons.append("flags to read, then record what was decided (--reviewed): " + "; ".join(flags))
    return reasons


def score(a) -> int:
    a.csv = in_sessions(a.csv)
    rows = list(csv.DictReader(open(a.csv, encoding="utf-8")))
    measure = rows[0]["measure"] if rows else "M1"
    excluded = [x.strip() for x in (a.exclude or "").split(",") if x.strip()]
    if excluded and not (a.why or "").strip():
        print("--exclude needs --why: the reason is written beside the result"); return 1
    for r in rows:
        if r.get("ref") in excluded: r["outcome"] = "excluded"
    set_name = next((r.get("set") for r in rows if r.get("set")), None)
    designs = sorted({r.get("design") or "paired" for r in rows if r.get("outcome") == "done"})
    alone = designs == ["assisted-only"]                              # v1.3: the assisted-only design, read against the museum's figure
    fig, pass_at = None, None
    if alone:
        fig = museum_figure(measure, getattr(a, "baseline_min", None), getattr(a, "baseline_range", "") or "", getattr(a, "baseline_label", "") or "")
        if isinstance(fig, str):
            print(fig); return 1
        pass_at = float(a.pass_at) if getattr(a, "pass_at", None) is not None else fig["minutes"]
        if pass_at not in fig["lines"]:
            print("--pass-at names one of the figure's lines: " + ", ".join(f"{b:g}" for b in fig["lines"]) + " (it only chooses the line the summary reads)")
            return 1
    res = score_rows(rows, measure)
    res["set_n"] = int(set_data(set_name).get("n") or 0) or None
    events = None
    if a.check_events or a.events_file:
        if a.events_file:
            events = json.load(open(a.events_file, encoding="utf-8"))
        else:
            sys.path.insert(0, os.path.join(REPO, "data"))
            from load_events import get_container
            refs = sorted({r["ref"] for r in rows})
            c = get_container(create=False); events = []
            for ref in refs:
                events += list(c.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}], enable_cross_partition_query=True))
        res["store_check"] = check_events(rows, measure, events, sealed_records(set_name))
    if alone and measure == "M13":
        owners = sealed_owners(a.sealed) if getattr(a, "sealed", "") else None
        res["owners"] = owners_check(rows, events or [], owners) if owners is not None and events is not None else None
    if alone:
        res.update(museum_score(rows, measure, fig, pass_at, folio_seconds(set_name) if measure == "M1" else {}, res.get("store_check")))
    reasons = verdict(res, rows, measure, a.reviewed or "")
    res["reasons"] = reasons
    res["excluded"] = {"refs": excluded, "why": a.why} if excluded else None
    res["reviewed"] = a.reviewed or None
    if alone:
        res["result"] = res["headline_result"] if res["headline"]["median_min"] is not None and not reasons else "not a result yet"
    else:
        res["result"] = ("PASS" if res.get("pass") else "NOT MET") if res.get("times_faster") and not reasons else "not a result yet"
    print(f"== {measure} - {MEASURES[measure]['name']} - {shown(a.csv)} ==")
    ins = sorted({r.get("inputs") or "unknown" for r in rows if r.get("outcome") == "done"}) if measure == "M1" else []
    if ins:
        res["inputs"] = ins[0] if len(ins) == 1 else ins
    if alone:
        print_museum(res, rows, measure, a, ins)
    else:
        if ins:
            print(f"  inputs: {INPUTS.get(ins[0], ins[0]) if len(ins) == 1 else 'MIXED ' + ', '.join(ins)}")
        if measure == "M1":
            bars = sorted({r.get("bar") or "7" for r in rows if r.get("outcome") == "done"})
            print("  bar: " + (BARS.get(bars[0], bars[0]) if len(bars) == 1 else "MIXED " + ", ".join(bars)))
        print(f"  manual:   {res['n_manual']} timed, median {res['manual_median_min']} min (IQR {res['manual_iqr']})")
        print(f"  assisted: {res['n_assisted']} timed, median {res['assisted_median_min']} min (IQR {res['assisted_iqr']})")
        if res["skipped_or_abandoned"]: print(f"  skipped, abandoned or left out: {res['skipped_or_abandoned']} (reported beside the result)")
        if excluded: print(f"  left out: {', '.join(excluded)} - why: {a.why}")
        if res.get("store_check"):
            sc = res["store_check"]
            print(f"  in the store: validated by the person {sc['found_in_store']}" + (f" · the bar met {sc['bar_met']} · copy check {sc['copy_check']}" if measure == "M1" else "")
                  + (f" · the museum's notice {sc['notice']['agree']} of {sc['notice']['checks']} checks agree" if sc.get("notice") else ""))
        if a.reviewed: print(f"  flags read and recorded: {a.reviewed}")
        if res.get("times_faster") and not reasons:
            print(f"  RESULT: {res['times_faster']} times faster (90 % interval {res['times_faster_90ci']}) - time down {res['time_down_pct']} % - target {MEASURES[measure]['target']} - {res['result']}")
            print(f"  slide: {res['sentence']}")
        else:
            print("  NOT A RESULT YET - read these first:")
            for x in reasons or ["not enough timed objects for a ratio"]:
                print(f"    - {x}")
            if res.get("times_faster"):
                print(f"  (for reading only, not a result: {res['times_faster']}x on these rows)")
        if res.get("by_person"): print(f"  by person (times faster): {res['by_person']}")
    out = a.out or re.sub(r"\.csv$", "-score.json", a.csv)
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"written {shown(out)} - keep this (measurement plan {measure}, slides 14-15 only for a result)")
    return 0


def print_museum(res: dict, rows: list[dict], measure: str, a, ins: list) -> None:
    """v1.3 - the assisted-only score, in the step list's order (return-steps-2026-10-16.md, step 5): the design and the label; the figure;
    what x5 needs on each line; the HEADLINE and what is beside it; the store check and one line per object; one line per baseline, strict
    first; the neutral line; the HEADLINE RESULT the --pass-at line names; the by-hand figure x5 would need; the slide sentence."""
    fig, head, m1 = res["figure"], res["headline"], measure == "M1"
    lo, hi = fig["range"]
    target = "×5" if m1 else "−60 %"
    print(f"  design: {DESIGNS['assisted-only']}")
    print(f"  {fig['label']}")
    print(f"  the figure: {fig['minutes']:g} min an object" + (f" ({lo:g}-{hi:g} min)" if lo < hi else "") + f" - {fig['source']}")
    print(f"  {target} needs a headline median of " + ", ".join(f"{x['needs_median_min']:g} min or less against {x['name'][3:]}" for x in res["lines"])
          + (" - each read on its own line, strict first" if len(res["lines"]) > 1 else "") + f"; the summary reads {res['pass_at']:g} min (--pass-at {res['pass_at']:g})")
    if not m1:
        print(f"  {M13_SCOPE}")
    if ins:
        print(f"  inputs: {INPUTS.get(ins[0], ins[0]) if len(ins) == 1 else 'MIXED ' + ', '.join(ins)}")
    bars = sorted({r.get("bar") or "7" for r in rows if r.get("outcome") == "done"}) if m1 else []
    if bars:
        print("  bar: " + (BARS.get(bars[0], bars[0]) if len(bars) == 1 else "MIXED " + ", ".join(bars)))
    record = "Bar v2" if bars == ["v2"] else "the bar"
    if m1:
        print(f"  HEADLINE - the curator's review and correction time per object, until the record meets {record}: median {head['median_min']} min "
              f"(N = {head['n']}; IQR {'-'.join(str(x) for x in head['iqr']) if head['iqr'] else '-'})")
        print("    Folio's proposal was waiting before each record was opened: the assistant's own seconds are not in this time (protocol, written 12 Oct)")
        fs = res["assistant_seconds"]
        if fs["n"]:
            print(f"    beside it - Folio's own seconds (m1_intake.py propose, process included; M7's subject): median {fs['median_s']:.0f} s "
                  f"(N = {fs['n']}; {fs['range_s'][0]:.0f}-{fs['range_s'][1]:.0f} s)" + (f" - NOT RECORDED for {len(fs['missing'])}: a flag, read before any result" if fs["missing"] else ""))
        else:
            print("    beside it - Folio's own seconds: NOT RECORDED (no <set>-folio.json beside the set) - a flag, read before any result")
        e2e = res["end_to_end"]
        print(f"    beside it - end to end, the curator's time plus Folio's seconds: " + (f"median {e2e['median_min']} min (N = {e2e['n']})" if e2e["n"] else "not available (Folio's seconds not recorded)"))
        q = res.get("quality")
        if q:
            print(f"    beside it - quality: the record meets {record} in {q['bar_met']} of {q['of']} · the museum's notice: "
                  + (f"{q['notice_agree']} of {q['notice_checks']} checks agree" if q.get("notice_checks") else "not read (no sealed set found)"))
        else:
            print("    beside it - quality: not read - the store was not checked (add --check-events)")
    else:
        print(f"  HEADLINE - the curator's review of Trace's chain per object (Read or Flag): median {head['median_min']} min (N = {head['n']}; "
              f"IQR {'-'.join(str(x) for x in head['iqr']) if head['iqr'] else '-'})")
        ow = res.get("owners")
        if ow is not None:
            print(f"    beside it - quality: the owners in the sealed records found {sum(o.get('found', 0) for o in ow.values())} of {sum(o.get('owners', 0) for o in ow.values())}")
    if res["skipped_or_abandoned"]:
        print(f"  skipped, abandoned or left out: {res['skipped_or_abandoned']} (reported beside the result)")
    if res.get("excluded"):
        print(f"  left out: {', '.join(res['excluded']['refs'])} - why: {res['excluded']['why']}")
    sc = res.get("store_check")
    if sc:
        found = sc["found_in_store"].get("assisted")
        print(f"  in the store: validated by the person {found}" if m1 else f"  in the store: reviewed by the person {found}", end="")
        if m1:
            print(f" · the bar met {sc['bar_met'].get('assisted')} · copy check {sc['copy_check']}"
                  + (f" · the museum's notice {sc['notice']['agree']} of {sc['notice']['checks']} checks agree" if sc.get("notice") else ""))
            folio = folio_seconds(next((r.get("set") for r in rows if r.get("set")), None))
            for r in rows:
                if r.get("outcome") != "done" or r.get("mode") != "assisted":
                    continue
                o = sc["objects"].get(r["ref"]) or {}
                mins = float(r["active_seconds"]) / 60
                secs = folio.get(r["ref"])
                bar_txt = "not found validated" if o.get("not_found") else (f"{record} met" if not o.get("below") else f"BELOW {record} ({', '.join(o['below'])})")
                nt = o.get("notice")
                notice_txt = (f"the notice {sum(v == 'agrees' for v in nt.values())} of {len(nt)} agree"
                              + ("" if all(v == "agrees" for v in nt.values()) else " (" + ", ".join(f"{f} {v}" for f, v in nt.items() if v != "agrees") + ")")) if nt else "the notice not read"
                print(f"    {(r.get('title') or r['ref'])[:22]:22} {mins:5.1f} min · {bar_txt} · {notice_txt} · "
                      + (f"Folio {secs:.0f} s · end to end {mins + secs / 60:.1f} min" if secs is not None else "Folio's seconds not recorded"))
        else:
            print()
    if a.reviewed:
        print(f"  flags read and recorded: {a.reviewed}")
    if res["reasons"]:
        print("  NOT A RESULT YET - read these first:")
        for x in res["reasons"]:
            print(f"    - {x}")
        if head["median_min"] is not None:
            print("  (for reading only, not a result: " + " · ".join(
                f"{x['name']} " + (f"{x['value']}x" if m1 else f"time down {x['value']} %") for x in res["lines"]) + ")")
        return
    for x in res["lines"]:
        val = f"{x['value']}x" if m1 else f"time down {x['value']:.0f} %"
        ci = (f"{x['ci'][0]}-{x['ci'][1]}x" if m1 else f"{x['ci'][0]:.0f}-{x['ci'][1]:.0f} %") if x["ci"] else "not computed (fewer than 3 objects)"
        print(f"  {x['name']}: {val} (90 % interval {ci}) - needs a median of {x['needs_median_min']:g} min or less - {'MET' if x['met'] else 'NOT MET'} (N = {x['n']})")
    print(f"  {res['neutral']}")
    name = res["headline_line"]
    print(f"  HEADLINE RESULT (--pass-at {res['pass_at']:g}: {name.replace(' (', ', ').rstrip(')')}): {target} {res['headline_result']}")
    if m1:
        print(f"  ×5 needs a by-hand figure of at least {res['needs_by_hand_min']:g} min")
    else:
        print(f"  −60 % needs a by-hand figure of at least {res['needs_by_hand_min']:g} min")
    print(f"  slide: {res['sentence']}")


# ----------------------------------------------------------------------------- self-test (offline)
def selftest() -> int:
    ok = fail = 0
    def check(name, cond):
        nonlocal ok, fail
        ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)
    def ev(ref, seq, t, payload=None): return {"objectId": ref, "seq": seq, "type": t, "ts": f"2026-10-15T09:{seq:02d}:00Z", "payload": payload or {}}
    rec = {"title": "T", "author": "A", "date": "1900", "description": "d", "history": "h"}
    by = {}
    for i in range(8):                                   # fresh, imported, no proposal -> M1 manual
        by[f"F{i}"] = [ev(f"F{i}", 1, "ObjectRegistered"), ev(f"F{i}", 2, "MetadataImported", {"record": rec})]
    for i in range(8):                                   # proposal waiting -> M1 assisted
        by[f"P{i}"] = [ev(f"P{i}", 1, "ObjectRegistered"), ev(f"P{i}", 2, "MetadataImported", {"record": rec}), ev(f"P{i}", 3, "MetadataProposed")]
    by["V0"] = by["P0"] + [ev("P0", 4, "RecordValidated")]; by["V0"] = [dict(e, objectId="V0") for e in by["V0"]]
    by["S0"] = [ev("S0", 1, "ObjectRegistered", {"isSynthetic": True}), ev("S0", 2, "MetadataImported", {"record": rec})]
    by["D0"] = [ev("D0", 1, "ObjectRegistered", {"isDiscovery": True}), ev("D0", 2, "MetadataImported", {"record": rec})]
    by["I0"] = [ev("I0", 1, "ObjectRegistered"), ev("I0", 2, "MetadataImported", {"record": {"title": "Horaires", "record_type": "info", "description": "x", "date": "2026"}})]
    by["T0"] = [ev("T0", 1, "ObjectRegistered"), ev("T0", 2, "MetadataImported", {"record": rec}), ev("T0", 3, "ProvenanceAssessed")]
    c = candidates(by, "M1", {"P7"})
    check("pick M1: fresh imported records -> manual; waiting proposals -> assisted; validated, fixtures, discovery, information and the pool excluded",
          {r for r, _ in c["manual"]} == {f"F{i}" for i in range(8)} | {"T0"} and {r for r, _ in c["assisted"]} == {f"P{i}" for i in range(7)})
    c13 = candidates(by, "M13", set())
    check("pick M13: a history text and no chain -> manual; an unread Trace chain -> assisted", "T0" in {r for r, _ in c13["assisted"]} and "F0" in {r for r, _ in c13["manual"]})
    def carried(ref, published=False, person=False, proposed=False):
        evs = [ev(ref, 1, "ObjectRegistered"), ev(ref, 2, "MetadataImported", {"record": rec}),
               dict(ev(ref, 3, "RecordValidated", {"decision": "carried_over", "record_after": rec}), actor={"type": "system", "id": "migration"})]
        if published: evs.append(ev(ref, 4, "Published"))
        if person: evs.append(dict(ev(ref, 5, "RecordValidated", {"decision": "correction"}), actor={"type": "person", "id": "m"}))
        if proposed: evs.append(ev(ref, 6, "MetadataProposed"))
        return evs
    byc = {k: v for k, v in by.items() if not k.startswith("F") and k != "T0"}
    byc.update({"C0": carried("C0"), "C1": carried("C1"), "C2": carried("C2", published=True), "C3": carried("C3", person=True), "C4": carried("C4", proposed=True)})
    cc = candidates(byc, "M1", {"P7"}, "carried")
    pc = choose(cc, 2, 34, "/correct")
    check("v1.1 pick M1 --manual-pool carried: carried over, untouched, not public, never proposed -> manual (its correction form); waiting proposals -> assisted",
          {r for r, _ in cc["manual"]} == {"C0", "C1"} and {r for r, _ in cc["assisted"]} == {f"P{i}" for i in range(7)}
          and all(o["url"].endswith("/objects/" + o["ref"] + "/correct") for o in pc if o["mode"] == "manual")
          and all(o["url"].endswith("/objects/" + o["ref"]) for o in pc if o["mode"] == "assisted"))
    plan_objs = choose(c, 4, 34)
    modes = [o["mode"] for o in plan_objs]
    check("the order alternates in blocks A B B A (manual, assisted, assisted, manual), 4 + 4, deterministic",
          modes == ["manual"] * 2 + ["assisted"] * 4 + ["manual"] * 2 and plan_objs == choose(c, 4, 34) and all(o["url"].endswith("/objects/" + o["ref"]) for o in plan_objs))
    import tempfile
    d = tempfile.mkdtemp()
    pf = os.path.join(d, "plan.json"); json.dump({"measure": "M1", "objects": plan_objs}, open(pf, "w", encoding="utf-8"))
    script = iter(["", "p", "p", "", "note x", "s", "no photo"] + ["", "", ""] * 6 + [""] * 10)   # obj 1: start, pause, resume, stop, note; obj 2: skip
    tick = iter(range(0, 10000, 30))
    out = os.path.join(d, "s.csv")
    class A: pass
    a = A(); a.plan = pf; a.person = "Alex W"; a.out = out
    run(a, read=lambda prompt="": next(script), clock=lambda: next(tick))
    rows = list(csv.DictReader(open(out, encoding="utf-8")))
    check("the stopwatch: one row per object, saved as it goes; a pause is not counted; a skip is recorded with its reason",
          len(rows) == 8 and rows[0]["outcome"] == "done" and float(rows[0]["paused_seconds"]) == 30.0 and float(rows[0]["active_seconds"]) == 60.0
          and rows[0]["note"] == "note x" and rows[1]["outcome"] == "skipped" and rows[1]["note"] == "no photo" and all(r["outcome"] == "done" for r in rows[2:]))
    run(a, read=lambda prompt="": "q", clock=lambda: 0)
    check("a second run of the same plan resumes after the objects already timed (nothing timed twice)", len(list(csv.DictReader(open(out, encoding="utf-8")))) == 8)
    def row(mode, sec, person="W", ref="X", outcome="done", s="2026-10-15T09:00:00Z", t="2026-10-15T09:20:00Z"):
        return {"measure": "M1", "mode": mode, "active_seconds": str(sec), "outcome": outcome, "person": person, "ref": ref, "started_utc": s, "stopped_utc": t}
    rows = [row("manual", s) for s in (900, 1200, 1500, 1080, 1320)] + [row("assisted", s) for s in (180, 210, 240, 200, 260)] + [row("manual", 0, outcome="skipped")]
    r = score_rows(rows, "M1")
    check("score M1: medians 20 min by hand and 3.5 min with the assistant -> 5.7 times faster, PASS, an interval, the skip reported, the slide sentence",
          r["manual_median_min"] == 20.0 and r["assisted_median_min"] == 3.5 and r["times_faster"] == 5.7 and r["pass"] and r["times_faster_90ci"] and r["skipped_or_abandoned"] == 1 and "5.7 times faster" in r["sentence"])
    r13 = score_rows([dict(x, measure="M13") for x in [row("manual", 7200), row("manual", 6000), row("assisted", 3600), row("assisted", 3000)]], "M13")
    check("score M13: 110 min by hand, 55 min assisted -> time down 50 %, NOT MET (the target is at least 60 %) - a miss is reported, never rounded up",
          r13["time_down_pct"] == 50.0 and r13["pass"] is False and "time down 50 %" in r13["sentence"])
    evs = [{"objectId": "A1", "type": "RecordValidated", "ts": "2026-10-15T09:10:00Z", "actor": {"type": "person"}, "payload": {"record_after": {"title": "t", "author": "a", "date": "d", "technique": "x"}}},
           {"objectId": "B1", "type": "RecordValidated", "ts": "2026-10-15T11:00:00Z", "actor": {"type": "person"}, "payload": {"record_after": {"title": "t"}}}]
    chk = check_events([row("assisted", 300, ref="A1"), row("manual", 900, ref="B1")], "M1", evs)
    check("store check: a validation inside the timing window counts, one outside does not; completeness counted from the validated record",
          chk["found_in_store"] == {"manual": "0 of 1", "assisted": "1 of 1"} and chk["catalogue_fields_median"]["assisted"] == 4)
    global SESSIONS
    keep = SESSIONS; SESSIONS = d
    try:
        check("v1.1 a bare file name finds eval/sessions (plan.json, s.csv) when it is not in the folder the command runs in",
              in_sessions("plan.json") == os.path.join(d, "plan.json") and in_sessions("s.csv") == os.path.join(d, "s.csv")
              and in_sessions("nowhere.csv") == "nowhere.csv")
    finally:
        SESSIONS = keep
    # ---------------------------------------------------------------- v1.2 (16 Oct 2026): an object that arrives with no record
    def m1obj(ref, half, pair, spare=False, set_name="M1-intake-2026-10-16", proposed=False, validated=False, asked=False, inputs="archive"):
        rec1 = {"inventory": "MNAR 2026.40." + ref[-2:], "dimensions": "H. 65 ; L. 54,5 cm", "has_image": True}
        if inputs == "archive":
            rec1["register_entry"] = {"inventory": rec1["inventory"], "designation": "tableau : Paysage", "technique": "huile sur toile", "dimensions": "H. 65 ; L. 54,5",
                                      "author": "BOILLY Louis Léopold", "date": "1807", "acquisition_mode": "don", "acquisition_date": "1999"}
        out = [ev(ref, 1, "ObjectRegistered", {"isSynthetic": True, "m1": {"set": set_name, "half": half, "pair": pair, "spare": spare, "inputs": inputs}}),
               ev(ref, 2, "MetadataImported", {"record": rec1, "isSynthetic": True}),
               ev(ref, 3, "MediaAttached")]
        if proposed: out.append(ev(ref, 4, "MetadataProposed", {"proposal": {"date_normalised": {"value": None, "gap": True}}}))
        if asked: out.append(ev(ref, 5, "AssistantsRequested"))
        if validated: out.append(dict(ev(ref, 6, "RecordValidated", {"record_after": {}}), actor={"type": "person"}))
        return out
    byi = {}
    for k in range(1, 7):
        byi[f"MAN0{k}"] = m1obj(f"MAN0{k}", "manual", k, asked=(k == 3)); byi[f"ASS0{k}"] = m1obj(f"ASS0{k}", "assisted", k, proposed=True)
    byi.update({"MANSP": m1obj("MANSP", "manual", 0, spare=True), "ASSSP": m1obj("ASSSP", "assisted", 0, spare=True, proposed=True),
                "MANB1": m1obj("MANB1", "manual", 1, set_name="M1-intake-2026-10-16-B"), "OLD01": m1obj("OLD01", "manual", 1, set_name="M1-intake-2026-10-15"),
                "USED1": m1obj("USED1", "manual", 4, validated=True), "ASSNP": m1obj("ASSNP", "assisted", 5)})
    byi.update({k: v for k, v in by.items() if k.startswith(("F", "P"))})
    sets = intake_sets(byi)
    check('v1.2 the sets of test objects.',
          sets == ["M1-intake-2026-10-15", "M1-intake-2026-10-16", "M1-intake-2026-10-16-B"] and pick_set(sets) == "M1-intake-2026-10-16" and pick_set(sets, "B") == "M1-intake-2026-10-16-B")
    ci = candidates(byi, "M1", set(), "intake", "M1-intake-2026-10-16")
    check("v1.2 intake pool: by hand = no proposal, never validated, assistants never asked; with Folio = its proposal waiting; other sets and imported records never",
          {r for r, _ in ci["manual"]} == {"MAN01", "MAN02", "MAN04", "MAN05", "MAN06", "MANSP"} and {r for r, _ in ci["assisted"]} == {f"ASS0{k}" for k in range(1, 7)} | {"ASSSP"})
    class PA: measure = "M1"; manual_pool = "intake"; n = None; seed = 34; set = ""
    logs = []
    plan_i = make_plan(byi, PA(), set(), log=logs.append)
    seq_i = [(o["mode"], o["ref"]) for o in plan_i["objects"]]
    check("v1.2 the plan: 6 + 6 (the set's pairs), blocks manual · assisted · assisted · manual by pair, the spare only in place of the broken object, by hand on the hand form",
          seq_i == [("manual", "MAN01"), ("manual", "MAN02"), ("manual", "MAN04"), ("assisted", "ASS01"), ("assisted", "ASS02"), ("assisted", "ASS03"),
                    ("assisted", "ASS04"), ("assisted", "ASS05"), ("assisted", "ASS06"), ("manual", "MAN05"), ("manual", "MAN06"), ("manual", "MANSP")]
          and all(o["url"].endswith(f"/objects/{o['ref']}/catalogue") for o in plan_i["objects"] if o["mode"] == "manual")
          and all(o["url"].endswith(f"/objects/{o['ref']}") for o in plan_i["objects"] if o["mode"] == "assisted")
          and plan_i["manual_pool"] == "intake" and plan_i["set"] == "M1-intake-2026-10-16" and plan_i["valid_for_claim"] is True)
    check("v1.2 (inputs) the plan reads the set's inputs from the store - (b) the archive entry here - on every object and says so",
          plan_i["inputs"] == "archive" and all(o["inputs"] == "archive" for o in plan_i["objects"]) and any("inputs: (b)" in x for x in logs))
    bya = {f"PH{k}{h[0].upper()}": m1obj(f"PH{k}{h[0].upper()}", h, k, set_name="M1-intake-2026-10-17", proposed=(h == "assisted"), inputs="photo")
           for k in range(1, 7) for h in ("manual", "assisted")}
    plan_a = make_plan(dict(byi, **bya), PA(), set(), log=[].append)
    bym = dict(bya); bym["PH1M"] = m1obj("PH1M", "manual", 1, set_name="M1-intake-2026-10-17", inputs="archive")
    logs_m = []
    plan_m = make_plan(bym, PA(), set(), log=logs_m.append)
    check("v1.2 (inputs) a set registered with --inputs photo plans as (a), its cards without the archive entry; a set with both kinds is MIXED and says so",
          plan_a["set"] == "M1-intake-2026-10-17" and plan_a["inputs"] == "photo" and len(plan_a["objects"]) == 12
          and not any("archive entry" in x for x in card(plan_a["objects"][0], plan_a, "M1"))
          and any("the designation the archive entry gives" in x for x in card(plan_i["objects"][0], plan_i, "M1"))
          and plan_m["inputs"] == "mixed" and any("MIXED" in x for x in logs_m))
    class PC(PA): manual_pool = "carried"
    logs_c = []
    plan_c = make_plan(byc, PC(), {"P7"}, log=logs_c.append)
    check("v1.2 a plan from records that already exist is marked void for the x5 claim, and says so", plan_c["valid_for_claim"] is False and any("VOID FOR M1" in x for x in logs_c))
    keep2 = SESSIONS; SESSIONS = d
    try:
        json.dump(plan_i, open(os.path.join(d, "plan-i.json"), "w", encoding="utf-8"))
        script2 = iter(["", "", "r", "", "", "Enter pressed twice", "", "q", ""])
        times2 = iter([0, 200, 300, 330, 400, 500])
        class B: pass
        b = B(); b.plan = "plan-i.json"; b.person = "Alex"; b.out = None
        import contextlib, io as _io
        buf = _io.StringIO()
        with contextlib.redirect_stdout(buf):
            run(b, read=lambda prompt="": next(script2), clock=lambda: next(times2))
        printed = buf.getvalue()
        out2 = os.path.join(d, f"M1-{datetime.date.today():%Y-%m-%d}-Alex.csv")
        rows2 = list(csv.DictReader(open(out2, encoding="utf-8")))
        check("v1.2 the stopwatch prints the bar card for every object (the seven fields, no searching) and the hand form's address for by hand",
              printed.count("     dimensions   the intake measurement") == 3 and printed.count("no searching") == 3 and "/objects/MAN01/catalogue" in printed
              and "by hand, from nothing" in printed and "with Folio: review every proposed field" not in printed.split("[3/12]")[0])
        check("v1.2 (inputs b) the session says what arrives, both halves; the card names the archive entry beside the photograph; each row saves its inputs",
              "inputs, both halves: (b) the photograph, the inventory number, the measurements and the archive entry" in printed
              and printed.count("the archive entry beside them") == 3 and printed.count("the designation the archive entry gives") == 3
              and all(r["inputs"] == "archive" for r in rows2))
        check("v1.2 under a minute is flagged at once and asks why; 'r' records that the work was recognised; pool and set saved with each row",
              rows2[0]["flag"] == "recognised" and float(rows2[0]["active_seconds"]) == 200.0 and rows2[1]["flag"] == "under_1_min" and rows2[1]["note"] == "Enter pressed twice"
              and "FLAG: under a minute" in printed and all(r["pool"] == "intake" and r["set"] == "M1-intake-2026-10-16" for r in rows2))
        check("v1.2 q while an object runs abandons it and stops the session (v1.1 saved it as done)", len(rows2) == 3 and rows2[2]["outcome"] == "abandoned")
        check("v1.2 the 'next:' lines run from the eval folder: bare file names, no folder inside a command",
              f'$csv = "M1-{datetime.date.today():%Y-%m-%d}-Alex.csv"' in printed and "  python timed_sessions.py score $csv --check-events" in printed
              and "python eval" not in printed and shown(os.path.join(d, "x.json")) == "x.json" and shown(os.path.join("elsewhere", "x.json")) == os.path.join("elsewhere", "x.json")
              and "python eval" not in __import__("inspect").getsource(pick))
        old = os.path.join(d, "old.csv")
        with open(old, "w", encoding="utf-8", newline="") as fo:
            csv.DictWriter(fo, fieldnames=FIELDS_V11).writeheader()
        b2 = B(); b2.plan = "plan-i.json"; b2.person = "W"; b2.out = "old.csv"
        with contextlib.redirect_stdout(_io.StringIO()):
            rc_old = run(b2, read=lambda prompt="": "q", clock=lambda: 0)
        check("v1.2 a timings file written by v1.1 is never appended to under its old header", rc_old == 1 and open(old, encoding="utf-8").read().count("\n") == 1)
    finally:
        SESSIONS = keep2
    bc = bar_check({"title": "Tableau : portrait de fillette", "author": "anonyme", "date": "", "technique": "", "dimensions": "H. 65 ; L. 54,5 cm",
                    "description": "Fillette debout.", "keywords": "portrait ; jeune fille ; capeline"}, {"date"})
    check("v1.2 the bar, field by field: « anonyme » is an author; a date left empty with its reason is noted; an empty technique without one is missing",
          bc == {"title": "ok", "author": "ok", "date": "noted", "technique": "missing", "dimensions": "ok", "description": "ok", "keywords": "ok"}
          and bar_check({"keywords": "a, b", "dimensions": "H. 65"})["keywords"] == "short" and bar_check({"dimensions": "H. 65"})["dimensions"] == "no unit"
          and bar_check({"author": ""}, {"author", "title"})["author"] == "missing")
    t0, t1 = "2026-10-16T09:00:00Z", "2026-10-16T09:20:00Z"
    def vrow(ref, mode, sec, flag="", inputs="archive"): return {"measure": "M1", "mode": mode, "ref": ref, "active_seconds": str(sec), "outcome": "done", "person": "W", "started_utc": t0, "stopped_utc": t1, "flag": flag, "pool": "intake", "set": "S", "inputs": inputs}
    full = {"title": "Tableau : paysage", "author": "anonyme", "date": "1807", "technique": "huile sur toile", "dimensions": "H. 65 ; L. 54,5 cm", "description": "Un paysage.", "keywords": "paysage ; arbre ; peinture"}
    sevs = []
    for k in range(6):
        sevs.append({"objectId": f"M{k}", "seq": 4, "type": "RecordValidated", "ts": "2026-10-16T09:10:00Z", "actor": {"type": "person"},
                     "payload": {"proposal_seq": None, "decision": "catalogued_by_hand", "record_after": dict(full, date=""), "gaps": {"date": "non daté"}}})
        sevs.append({"objectId": f"A{k}", "seq": 4, "type": "MetadataProposed", "ts": "2026-10-16T08:00:00Z", "actor": {"type": "agent"}, "payload": {"proposal": {"date_normalised": {"value": None, "gap": True}}}})
        sevs.append({"objectId": f"A{k}", "seq": 5, "type": "RecordValidated", "ts": "2026-10-16T09:12:00Z", "actor": {"type": "person"},
                     "payload": {"proposal_seq": 4, "decision": "edited", "record_after": dict(full, date="")}})
    srows = [vrow(f"M{k}", "manual", 600 + 30 * k) for k in range(6)] + [vrow(f"A{k}", "assisted", 120 + 6 * k) for k in range(6)]
    sealed = {f"M{k}": {"held": {"title": "Le Moulin", "description": "x"}, "given": {}} for k in range(6)} | {f"A{k}": {"held": {"title": "Tableau : paysage"}, "given": {}} for k in range(1)}
    chk2 = check_events(srows, "M1", sevs, sealed)
    check("v1.2 store check: every validation a person's, the bar met in both halves (the hand form's reason, Folio's declared gap), the copy check against the held-back record",
          chk2["found_in_store"] == {"manual": "6 of 6", "assisted": "6 of 6"} and chk2["bar_met"] == {"manual": "6 of 6", "assisted": "6 of 6"}
          and chk2["objects"]["A0"]["copy"] == ["same title as the held-back record"] and chk2["objects"]["M0"]["copy"] == [] and chk2["copy_check"] == "on")
    given_t = dict(sealed, A0={"held": {"title": "Paysage"}, "given": {"designation": "tableau : Paysage", "author": "BOILLY Louis Léopold"}})
    sevs_t = [dict(e, payload=dict(e["payload"], record_after=dict(full, title="Paysage", date=""))) if e["objectId"] == "A0" and e["type"] == "RecordValidated" else e for e in sevs]
    check("v1.2 (inputs b) a title the archive entry gave is a source, not a copy: no flag; the same title with no entry is flagged",
          check_events(srows, "M1", sevs_t, given_t)["objects"]["A0"]["copy"] == []
          and check_events(srows, "M1", sevs_t, dict(given_t, A0={"held": {"title": "Paysage"}, "given": {}}))["objects"]["A0"]["copy"] == ["same title as the held-back record"])
    sys_evs = [dict(e, actor={"type": "system"}) if e["objectId"] == "M0" else e for e in sevs]
    check("v1.2 store check: a validation that is not a person's does not count", check_events(srows, "M1", sys_evs, sealed)["objects"]["M0"].get("not_found") is True)
    keep3 = SESSIONS; SESSIONS = d
    try:
        csvp = os.path.join(d, "v12.csv"); evp = os.path.join(d, "v12-events.json")
        with open(csvp, "w", encoding="utf-8", newline="") as fo:
            wr = csv.DictWriter(fo, fieldnames=FIELDS); wr.writeheader()
            for r in srows: wr.writerow({k: r.get(k, "") for k in FIELDS})
        json.dump(sevs, open(evp, "w", encoding="utf-8"))
        json.dump({"objects": [{"ref": k, "held_back": v["held"], "archive": v["given"]} for k, v in sealed.items()]}, open(os.path.join(d, "S.json"), "w", encoding="utf-8"))
        class SA: csv = "v12.csv"; check_events = False; events_file = evp; out = None; reviewed = ""; exclude = ""; why = ""
        def scored(**kw):
            a2 = SA()
            for k, v in kw.items(): setattr(a2, k, v)
            with contextlib.redirect_stdout(_io.StringIO()) as o:
                rc = score(a2)
            return rc, json.load(open(os.path.join(d, "v12-score.json"), encoding="utf-8")), o.getvalue()
        rc1, r1, o1 = scored()
        check("v1.2 a flag waiting to be read (here the copy check) makes it 'not a result yet' - no PASS, no NOT MET, no slide sentence",
              rc1 == 0 and r1["result"] == "not a result yet" and any("flags to read" in x for x in r1["reasons"]) and "slide:" not in o1 and "NOT A RESULT YET" in o1)
        rc2, r2, o2 = scored(reviewed="A0: the title is on the object's mount - kept")
        check("v1.2 once the flags are read and recorded, a sound test gives its result and the slide sentence (here 5.2 times faster - PASS)",
              r2["result"] == "PASS" and r2["reasons"] == [] and "slide: Cataloguing an object that arrives with no record" in o2 and r2["reviewed"].startswith("A0:"))
        check("v1.2 (inputs b) the score says what arrived, and the slide sentence names it",
              r2["inputs"] == "archive" and "  inputs: (b) the photograph" in o2 and "no record (from its photograph and its inventory register entry): " in o2
              and sealed_records("S") == sealed)
        with open(csvp, "a", encoding="utf-8", newline="") as fo:
            csv.DictWriter(fo, fieldnames=FIELDS).writerow({k: v for k, v in dict(vrow("A9", "assisted", 40, "under_1_min")).items() if k in FIELDS})
        rc3, r3, _ = scored(reviewed="read")
        check("v1.2 an object below the bar (or never validated by the person) keeps it 'not a result yet' even after review - it is left out with its reason, or done again",
              r3["result"] == "not a result yet" and any("not found validated" in x for x in r3["reasons"]))
        rc4, r4, _ = scored(reviewed="read", exclude="A9")
        rc5, r5, _ = scored(reviewed="read", exclude="A9", why="Enter pressed twice; the object was not catalogued")
        check("v1.2 --exclude needs --why; with it the object is left out, the reason written beside the result",
              rc4 == 1 and r5["result"] == "PASS" and r5["excluded"] == {"refs": ["A9"], "why": "Enter pressed twice; the object was not catalogued"})
        rows_c = list(csv.DictReader(open(csvp, encoding="utf-8")))[:12]
        for r in rows_c: r["pool"] = "carried"
        res_c = score_rows(rows_c, "M1"); res_c["store_check"] = check_events(rows_c, "M1", sevs, {})
        check("v1.2 records that already existed are never a test of the x5 claim, whatever the numbers", any("not a test of the x5 claim" in x for x in verdict(res_c, rows_c, "M1", "read")))
        rows_m = list(csv.DictReader(open(csvp, encoding="utf-8")))[:12]
        rows_m[0]["inputs"] = "photo"
        res_m = score_rows(rows_m, "M1"); res_m["store_check"] = check_events(rows_m, "M1", sevs, {})
        check("v1.2 (inputs) one object timed with other inputs than the rest makes it not a result: both halves get the same inputs",
              any("the inputs are not one set's (archive, photo)" in x for x in verdict(res_m, rows_m, "M1", "read")) and "(from its" not in res_m["sentence"])
    finally:
        SESSIONS = keep3
    # ---------------------------------------------------------------- v1.3 (16 Oct 2026): Bar v2, and the assisted-only design against the museum's figure
    v2rec = {"title": "Tableau : Portrait de Mademoiselle Athénaïs d'Albenas", "author": "BOILLY Louis Léopold (1761-1845)", "date": "1807",
             "period": "1er quart 19e siècle", "school": "France", "technique": "peinture à l'huile, toile", "dimensions": "H. 65 ; L. 54,5 cm",
             "subject": "portrait (fillette, en pied, robe, capeline, ruban) ; paysage (colline)", "inscription": "signé et daté en bas à gauche : L.Boilly 1807",
             "description": ("Fillette debout en robe blanche à taille haute nouée d'un ruban bleu, tenant une capeline à rubans bleus, devant un "
                             "paysage de collines. Signé et daté en bas à gauche. Légères craquelures dans le ciel."),
             "keywords": "portrait ; fillette ; capeline ; paysage ; peinture à l'huile ; 19e siècle"}
    entry = {"inventory": "MNAR 2026.40.1", "designation": "Tableau : Portrait de Mademoiselle Athénaïs d'Albenas", "technique": "peinture à l'huile, toile",
             "dimensions": "H. 65 ; L. 54,5", "author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807", "acquisition_mode": "achat", "acquisition_date": "1999"}
    notice = {"title": "Portrait de Mademoiselle Athénaïs d'Albenas", "author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807",
              "technique": "huile sur toile", "inscription": "signé et daté en bas à gauche : L.Boilly 1807", "subject": "portrait (fillette, en pied) ; paysage",
              "description": "Une fillette en pied."}
    logs3 = []
    plan_v2 = make_plan(byi, PA(), set(), log=logs3.append)
    c_ass = card(next(o for o in plan_v2["objects"] if o["mode"] == "assisted"), plan_v2, "M1")
    check("v1.3 Bar v2 is the default: the plan says so (and paired, n 6, for a paired set) and the card lists its eleven fields in Folio's order",
          VERSION.startswith("timed-sessions-v1.3") and plan_v2["bar"] == "v2" and plan_v2["design"] == "paired" and plan_v2["n"] == 6
          and [x.split()[0] for x in c_ass if x.startswith("     ")] == list(BAR_V2_FIELDS) and any(x.startswith("  bar: Bar v2 - the basic catalogue record") for x in logs3))
    class P7(PA): bar = "7"
    plan_7 = make_plan(byi, P7(), set(), log=[].append)
    c7 = card(next(o for o in plan_7["objects"] if o["mode"] == "manual"), plan_7, "M1")
    check("v1.3 --bar 7 keeps the uploaded design runnable: the plan says bar 7 and the card is v1.2's seven fields, word for word",
          plan_7["bar"] == "7" and [x for x in c7 if x.startswith("     ")] == [f"     {f:12} {t}" for f, t in BAR_CARD_ARCHIVE] and "fill the seven fields" in c7[0]
          and not any("museum's own notice" in x for x in c7))
    ca = card(dict(plan_v2["objects"][0], inputs="photo"), dict(plan_v2, inputs="photo"), "M1")
    check("v1.3 the Bar v2 card, (b) as the step list prints it (the museum's form with life dates, « aucune inscription visible », five to eight keywords); (a) never names the archive entry",
          ("author", "the museum's form, NAME Forenames (life dates): as the archive entry registers it, or a signature - otherwise « anonyme »") in BAR_V2_CARD_ARCHIVE
          and ("keywords", "five to eight: the kind of object, the subject, the technique, the period, a motif") in BAR_V2_CARD_ARCHIVE
          and dict(BAR_V2_CARD_ARCHIVE)["inscription"].endswith("otherwise « aucune inscription visible »")
          and [f for f, _ in BAR_V2_CARD] == list(BAR_V2_FIELDS) and not any("archive entry" in x for x in ca) and "fill the eleven fields" in ca[0])
    check("v1.3 with Folio under Bar v2: 'Edit then validate', check against the photograph and the register line, type the inscriptions, clear any « — », never ask again or send back",
          "choose 'Edit then validate'" in c_ass[0] and "and the register line" in c_ass[0] and "type the inscriptions (Folio leaves them)" in c_ass[0]
          and "replace or clear any « — »" in c_ass[0] and "never 'Ask the assistants again' or 'Send back'" in c_ass[0]
          and any("differs from the museum's own notice" in x for x in c_ass))
    check("v1.3 Bar v2 store check: a full record meets the bar, eleven of eleven; « anonyme » and « aucune inscription visible » are values",
          set(bar_check(v2rec, (), "v2").values()) == {"ok"} and len(bar_check(v2rec, (), "v2")) == 11
          and bar_check(dict(v2rec, author="anonyme", inscription=NO_INSCRIPTION), (), "v2") == bar_check(v2rec, (), "v2"))
    b6 = bar_check(dict(v2rec, date="", period="", school="", technique="", subject=""), set(OPTIONAL_V2), "v2")
    b6b = bar_check(dict(v2rec, title="", author="", inscription="", description="", keywords=""), set(BAR_V2_FIELDS), "v2")
    check("v1.3 Bar v2: date, period, school, technique and subject may stay empty with a reason (the person's, or Folio's declared gap); title, author, inscription, description and keywords never",
          all(b6[f] == "noted" for f in OPTIONAL_V2) and all(b6b[f] == "missing" for f in ("title", "author", "inscription", "description", "keywords"))
          and bar_check(dict(v2rec, school=""), (), "v2")["school"] == "missing")
    b7 = bar_check(dict(v2rec, description="Fillette debout devant un paysage.", keywords="portrait ; fillette ; paysage ; huile", dimensions="H. 65 ; L. 54,5"), (), "v2")
    check("v1.3 Bar v2: a caption is not a description (20 words at least), fewer than five keywords are short, dimensions need their unit",
          b7["description"] == "short" and b7["keywords"] == "short" and b7["dimensions"] == "no unit"
          and below_bar(b7) == ["dimensions no unit", "description short", "keywords short"])
    check("v1.3 a placeholder is not a value: a box left « — » (or '-', '?', '…') is empty under both bars - v1.2 counted it as filled",
          bar_check(dict(v2rec, title="—"), (), "v2")["title"] == "missing" and bar_check(dict(v2rec, inscription=" - "), (), "v2")["inscription"] == "missing"
          and bar_check(dict(v2rec, keywords="— ; —"), (), "v2")["keywords"] == "missing"
          and bar_check({"title": "?", "author": "…", "date": "—", "technique": "x", "dimensions": "H. 65 cm", "description": "d", "keywords": "a ; b ; c"}, {"date"})
          == {"title": "missing", "author": "missing", "date": "noted", "technique": "ok", "dimensions": "ok", "description": "ok", "keywords": "ok"})
    b9 = bar_check(dict(v2rec, date="", period="", technique=""), {"date", "period", "technique"}, "v2", entry)
    b9a = bar_check(dict(v2rec, date="", period="", technique=""), {"date", "period", "technique"}, "v2", {})
    check("v1.3 (b) what the register line gives is never a gap: its date, so the period, and its technique must be in the record, a declared gap or not; in (a) they may be noted",
          b9["date"] == b9["period"] == b9["technique"] == "missing (the register line gives it)" and all(b9a[f] == "noted" for f in ("date", "period", "technique"))
          and below_bar(b9)[0] == "date missing (the register line gives it)")
    pev = {"objectId": "G1", "seq": 4, "type": "MetadataProposed", "payload": {"proposal": {"school": {"value": None, "gap": True}, "subject": {"value": None, "gap": True},
           "inscription": {"value": None, "gap": True}, "period": {"value": None, "gap": True}, "title_display": {"value": "Tableau : x"}}}}
    vev = {"objectId": "G1", "seq": 5, "type": "RecordValidated", "payload": {"proposal_seq": 4, "record_after": {}}}
    ng = noted_gaps(vev, [pev, vev])
    check("v1.3 Folio's declared gaps are read on all eleven fields (school, subject, period ...): a declared gap may stay empty where the bar allows it, never on the inscription",
          ng == {"school", "subject", "inscription", "period"}
          and bar_check(dict(v2rec, school="", subject="", inscription=""), ng, "v2") == dict(bar_check(v2rec, (), "v2"), school="noted", subject="noted", inscription="missing"))
    byx = {f"AX0{k}": m1obj(f"AX0{k}", "assisted", k, set_name="M1-intake-2026-10-18", proposed=True) for k in range(1, 7)}
    byx.update({f"AXSP{k}": m1obj(f"AXSP{k}", "assisted", 0, spare=True, set_name="M1-intake-2026-10-18", proposed=True) for k in (1, 2)})
    logs_x = []
    plan_x = make_plan(byx, PA(), set(), log=logs_x.append)
    keep4 = SESSIONS; SESSIONS = d
    try:
        json.dump(plan_x, open(os.path.join(d, "plan-x.json"), "w", encoding="utf-8"))
        script4 = iter(["", "", "", "", "", "", "q"]); times4 = iter([0, 300, 400, 700])
        class B4: plan = "plan-x.json"; person = "Alex"; out = os.path.join(d, "x13.csv")
        buf4 = _io.StringIO()
        with contextlib.redirect_stdout(buf4):
            run(B4(), read=lambda prompt="": next(script4), clock=lambda: next(times4))
        rows4 = list(csv.DictReader(open(os.path.join(d, "x13.csv"), encoding="utf-8")))
        old12 = os.path.join(d, "old12.csv")
        with open(old12, "w", encoding="utf-8", newline="") as fo:
            csv.DictWriter(fo, fieldnames=FIELDS_V12).writeheader()
        class B5: plan = "plan-x.json"; person = "W"; out = "old12.csv"
        with contextlib.redirect_stdout(_io.StringIO()):
            rc12 = run(B5(), read=lambda prompt="": "q", clock=lambda: 0)
    finally:
        SESSIONS = keep4
    check("v1.3 the stopwatch saves the bar and the design in every row and says both; a timings file of v1.2 (no bar column) is never appended to",
          len(rows4) == 2 and all(r["bar"] == "v2" and r["design"] == "assisted-only" and r["mode"] == "assisted" for r in rows4)
          and "bar: Bar v2 - the basic catalogue record" in buf4.getvalue() and "design: assisted only" in buf4.getvalue()
          and rc12 == 1 and open(old12, encoding="utf-8").read().count("\n") == 1)
    rows_p = [dict(row("manual", s), bar="v2") for s in (900, 1200, 1500, 1080, 1320)] + [dict(row("assisted", s), bar="v2") for s in (180, 210, 240, 200, 260)]
    mixed = [dict(r, pool="intake", inputs="archive", bar=("7" if i == 0 else "v2")) for i, r in enumerate(rows_p)]
    check("v1.3 a session that mixes bars is not a result yet; the paired slide sentence names the bar it was measured to (Bar v2: 11 fields)",
          score_rows(rows_p, "M1")["sentence"].endswith("- to the basic catalogue record (Bar v2: 11 fields).")
          and any("a session that mixes bars is not a result yet" in x for x in verdict(score_rows(mixed, "M1"), mixed, "M1", "read")))
    byx2 = dict(byx, AX03=m1obj("AX03", "assisted", 3, set_name="M1-intake-2026-10-18", proposed=True, validated=True))
    plan_x2 = make_plan(byx2, PA(), set(), log=[].append)
    check("v1.3 pick: a set with no by-hand object is planned assisted only by itself - 6 with Folio by slot, a spare only in place of a used one; the three lines (no by-hand object, bar, design)",
          plan_x["design"] == "assisted-only" and [o["ref"] for o in plan_x["objects"]] == [f"AX0{k}" for k in range(1, 7)]
          and all(o["mode"] == "assisted" for o in plan_x["objects"]) and plan_x["n"] == 6 and plan_x["bar"] == "v2"
          and "  the set holds no by-hand object - the plan is assisted only by itself" in logs_x
          and any(x.startswith("  bar: Bar v2 - ") for x in logs_x) and any(x.startswith("  design: assisted only - ") for x in logs_x)
          and [o["ref"] for o in plan_x2["objects"]] == ["AX01", "AX02", "AX04", "AX05", "AX06", "AXSP1"])
    class PX(PA): assisted_only = True
    logs_px = []
    plan_px = make_plan(byi, PX(), set(), log=logs_px.append)
    class P13(PA): measure = "M13"; assisted_only = True; n = 4
    plan_13 = make_plan(by, P13(), set(), log=[].append)
    check("v1.3 pick --assisted-only takes the half with Folio of a paired set (6 objects; the by-hand half not timed), and M13's unread chains only",
          plan_px["design"] == "assisted-only" and [o["ref"] for o in plan_px["objects"]] == [f"ASS0{k}" for k in range(1, 7)]
          and any("--assisted-only: the half with Folio of a paired set" in x for x in logs_px)
          and plan_13["design"] == "assisted-only" and plan_13["bar"] is None and [o["ref"] for o in plan_13["objects"]] == ["T0"])
    byn4 = {}
    for k in range(1, 5):
        byn4[f"N4M{k}"] = m1obj(f"N4M{k}", "manual", k, set_name="M1-intake-2026-10-19")
        byn4[f"N4A{k}"] = m1obj(f"N4A{k}", "assisted", k, set_name="M1-intake-2026-10-19", proposed=True)
    plan_n4 = make_plan(byn4, PA(), set(), log=[].append)
    rows_n4 = [dict(vrow(f"N4M{k}", "manual", 600), bar="v2") for k in range(4)] + [dict(vrow(f"N4A{k}", "assisted", 120), bar="v2") for k in range(4)]
    res_n4 = score_rows(rows_n4, "M1"); res_n4["store_check"] = {"objects": {}}
    check("v1.3 the fewest objects per half is the set's own n: a set drawn with --n 4 plans 4 + 4, and 4 + 4 is enough for it (6 + 6 when the set's n is unknown)",
          plan_n4["n"] == 4 and len(plan_n4["objects"]) == 8 and not any("fewer than" in x for x in verdict(dict(res_n4, set_n=4), rows_n4, "M1", "read"))
          and any("fewer than 6 objects in a half (4 + 4" in x for x in verdict(res_n4, rows_n4, "M1", "read")))
    fig0 = museum_figure("M1")
    check("v1.3 MUSEUM_FIGURE: the stated working assumption, 30 min an object (15-60), lines at 15 (strict), 30 (working assumption) and 60; one label, word for word",
          MUSEUM_FIGURE["M1"]["minutes"] == 30 and MUSEUM_FIGURE["M1"]["range"] == (15, 60) and fig0["lines"] == [15, 30, 60]
          and [fig0["names"][b] for b in fig0["lines"]] == ["at 15 min (strict)", "at 30 min (working assumption)", "at 60 min"]
          and fig0["label"] == "manual time: the museum's own figure (supplied in a proof of concept; here the stated working assumption), not measured in this session"
          and museum_figure("M13")["lines"] == [120])
    keep5 = SESSIONS; SESSIONS = d
    try:
        refs = [f"X{k}" for k in range(6)]
        json.dump({"kind": "m1_intake_set", "set": "SX", "n": 6, "design": "assisted-only",
                   "objects": [{"ref": r, "held_back": notice, "archive": entry} for r in refs]}, open(os.path.join(d, "SX.json"), "w", encoding="utf-8"))
        json.dump({"kind": "m1_folio_seconds", "set": "SX", "objects": {r: {"seconds": 30 + 2 * k} for k, r in enumerate(refs)}},
                  open(os.path.join(d, "SX-folio.json"), "w", encoding="utf-8"))
        xevs = []
        for r in refs:
            xevs.append({"objectId": r, "seq": 4, "type": "MetadataProposed", "ts": "2026-10-16T08:00:00Z", "actor": {"type": "agent"},
                         "payload": {"proposal": {"inscription": {"value": None, "gap": True}, "school": {"value": None, "gap": True}}}})
            xevs.append({"objectId": r, "seq": 5, "type": "RecordValidated", "ts": "2026-10-16T09:10:00Z", "actor": {"type": "person"},
                         "payload": {"proposal_seq": 4, "decision": "edited", "record_after": dict(v2rec)}})
        def xrow(ref, sec, **kw):
            return dict({"measure": "M1", "session_date": "2026-10-16", "person": "Alex", "order": "1", "mode": "assisted", "ref": ref, "title": "MNAR 2026.40." + ref[1:],
                         "started_utc": t0, "stopped_utc": t1, "active_seconds": str(sec), "paused_seconds": "0", "outcome": "done", "note": "", "flag": "",
                         "pool": "intake", "set": "SX", "inputs": "archive", "bar": "v2", "design": "assisted-only"}, **kw)
        def write_x(rows_, evs_, name="x.csv"):
            with open(os.path.join(d, name), "w", encoding="utf-8", newline="") as fo:
                wr = csv.DictWriter(fo, fieldnames=FIELDS); wr.writeheader()
                for r in rows_: wr.writerow({k: r.get(k, "") for k in FIELDS})
            json.dump(evs_, open(os.path.join(d, name + ".events.json"), "w", encoding="utf-8"))
        def score_x(name="x.csv", **kw):
            class SX_: pass
            ax = SX_(); ax.csv = name; ax.check_events = False; ax.events_file = os.path.join(d, name + ".events.json"); ax.out = None
            ax.reviewed = ""; ax.exclude = ""; ax.why = ""; ax.pass_at = None; ax.baseline_min = None; ax.baseline_range = ""; ax.baseline_label = ""; ax.sealed = ""
            for k, v in kw.items(): setattr(ax, k, v)
            with contextlib.redirect_stdout(_io.StringIO()) as o:
                rc = score(ax)
            outp = os.path.join(d, re.sub(r"\.csv$", "-score.json", name))
            return rc, (json.load(open(outp, encoding="utf-8")) if rc == 0 else None), o.getvalue()
        xrows = [xrow(r, s) for r, s in zip(refs, (270, 290, 300, 310, 330, 350))]
        write_x(xrows, xevs)
        rcx, rx, ox = score_x()
        order = ["  design: assisted only - ", "  " + MUSEUM_LABEL, "  the figure: 30 min an object (15-60 min) - the stated working assumption (15 Oct 22:44): ",
                 "  ×5 needs a headline median of 3 min or less against 15 min (strict), 6 min or less against 30 min (working assumption), 12 min or less against "
                 "60 min - each read on its own line, strict first; the summary reads 30 min (--pass-at 30)",
                 "  HEADLINE - the curator's review and correction time per object, until the record meets Bar v2: median 5.1 min (N = 6; IQR ",
                 "    Folio's proposal was waiting before each record was opened: the assistant's own seconds are not in this time (protocol, written 12 Oct)",
                 "    beside it - Folio's own seconds (", "    beside it - end to end, the curator's time plus Folio's seconds: median 5.7 min (N = 6)",
                 "    beside it - quality: the record meets Bar v2 in 6 of 6 · the museum's notice: 30 of 30 checks agree",
                 "  in the store: validated by the person 6 of 6", "    MNAR 2026.40.0", "  at 15 min (strict): ", "  at 30 min (working assumption): ", "  at 60 min: ",
                 "  ×5 at 15 min (strict): NOT MET · at 30 min (working assumption): MET · at 60 min: MET",
                 "  HEADLINE RESULT (--pass-at 30: at 30 min, working assumption): ×5 MET", "  ×5 needs a by-hand figure of at least 25.4 min", "  slide: The curator's review"]
        lines_x = ox.splitlines()
        pos = [next((i for i, x in enumerate(lines_x) if x.startswith(p)), -1) for p in order]
        check("v1.3 the score of an assisted-only session prints the step list's lines in its order: the design, the one label, the figure, what x5 needs, the HEADLINE "
              "and what is beside it, the store check and a line per object, one line per baseline, the neutral line, the HEADLINE RESULT, the by-hand figure, the slide",
              rcx == 0 and -1 not in pos and pos == sorted(pos) and rx["result"] == "MET" and rx["design"] == "assisted-only")
        ln = {x["at"]: x for x in rx["lines"]}
        check("v1.3 the thresholds: x5 needs a review median of 3 min or less against 15, 6 against 30, 12 against 60; each line its ratio, interval, MET or NOT MET and N = 6",
              [ln[b]["needs_median_min"] for b in (15, 30, 60)] == [3.0, 6.0, 12.0] and [ln[b]["met"] for b in (15, 30, 60)] == [False, True, True]
              and ln[30]["value"] == 5.9 and all(ln[b]["n"] == 6 and ln[b]["ci"] for b in (15, 30, 60))
              and "  at 30 min (working assumption): 5.9x (90 % interval " in ox and "- needs a median of 6 min or less - MET (N = 6)" in ox)
        rc15, r15, o15 = score_x(pass_at=15)
        rc45, _r45, _o45 = score_x(pass_at=45)
        check("v1.3 the verdict is neutral, strict first; --pass-at only names the headline line (30 by default, 15 on request - every line printed either way); nothing reads 'passes only at'",
              rx["neutral"] == "×5 at 15 min (strict): NOT MET · at 30 min (working assumption): MET · at 60 min: MET"
              and rx["headline_result"] == "MET" and r15["headline_result"] == "NOT MET" and r15["result"] == "NOT MET"
              and "HEADLINE RESULT (--pass-at 15: at 15 min, strict): ×5 NOT MET" in o15 and all(f"  at {b} min" in o15 for b in (15, 30, 60))
              and rc45 == 1 and "passes only at" not in ox + o15)
        check("v1.3 the HEADLINE is the curator's review time alone; Folio's own seconds (<set>-folio.json) and the end-to-end figure are beside it, never in it",
              rx["headline"]["median_min"] == 5.1 and rx["assistant_seconds"]["median_s"] == 35.0 and rx["assistant_seconds"]["n"] == 6
              and rx["end_to_end"]["median_min"] == 5.7 and rx["assisted_median_min"] == 5.1 and folio_seconds("SX")["X0"] == 30.0)
        os.replace(os.path.join(d, "SX-folio.json"), os.path.join(d, "SX-folio.off"))
        try:
            _rcn, rn, on = score_x()
        finally:
            os.replace(os.path.join(d, "SX-folio.off"), os.path.join(d, "SX-folio.json"))
        check("v1.3 Folio's seconds not recorded: the score says so, and it is a flag read before any result",
              rn["result"] == "not a result yet" and any("Folio's own seconds were not recorded for X0" in x for x in rn["reasons"])
              and "beside it - Folio's own seconds: NOT RECORDED" in on and "NOT A RESULT YET" in on and "HEADLINE RESULT" not in on)
        check("v1.3 quality beside time: the record meets Bar v2 in 6 of 6, and the museum's own notice agrees on 30 of 30 checks (author, date, technique, inscription, subject: five an object)",
              rx["quality"] == {"bar_met": 6, "of": 6, "notice_agree": 30, "notice_checks": 30} and rx["store_check"]["notice"] == {"agree": 30, "checks": 30})
        nc_form = notice_check({"author": "Louis-Léopold Boilly", "date": "1807", "technique": "huile sur toile", "inscription": "signé et daté en bas à gauche",
                                "subject": "portrait ; paysage"},
                               {"author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807", "technique": "peinture à l'huile, toile",
                                "inscriptions": "signature ; date", "subject": "portrait (fillette)"})
        nc_diff = notice_check({"author": "Louis DAVID", "date": "1785", "technique": "terre cuite", "inscription": NO_INSCRIPTION, "subject": ""},
                               {"author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807", "technique": "huile sur toile", "inscription": "signé en bas à droite",
                                "subject": "portrait"})
        check("v1.3 the museum's notice: form is not a difference (accents, case, word order, life dates, « En 1807 », « signature ; date »); another author, date or "
              "technique differs; an inscription or subject the notice has and the record lacks is missed",
              set(nc_form.values()) == {"agrees"} and nc_diff == {"author": "differs", "date": "differs", "technique": "differs", "inscription": "missed", "subject": "missed"}
              and _span("Vers -460") == (-460, -460) and _span("1880-1890") == (1880, 1890) and _span("XIXe siècle") == (1801, 1900)
              and notice_check({"inscription": NO_INSCRIPTION}, {})["inscription"] == "agrees")
        xevs_d = [dict(e, payload=dict(e["payload"], record_after=dict(v2rec, date="1808"))) if e["objectId"] == "X2" and e["type"] == "RecordValidated" else e for e in xevs]
        write_x(xrows, xevs_d, "xd.csv")
        _rcd, rd, _od = score_x("xd.csv")
        _rcd2, rd2, od2 = score_x("xd.csv", reviewed="X2: the date on the object reads 1808 - kept, the notice to be checked")
        check("v1.3 a difference from the museum's notice is a flag read before any result (here X2's date); once read and recorded (--reviewed), the result is given",
              rd["result"] == "not a result yet" and any("X2 the museum's notice: date differs" in x for x in rd["reasons"])
              and rd["store_check"]["notice"] == {"agree": 29, "checks": 30} and rd2["result"] == "MET" and "flags read and recorded: X2:" in od2)
        xevs_b = [dict(e, payload=dict(e["payload"], record_after={k: v for k, v in v2rec.items() if k not in ("date", "period")}))
                  if e["objectId"] == "X4" and e["type"] == "RecordValidated" else e for e in xevs]
        xevs_b = [dict(e, payload={"proposal": dict(e["payload"]["proposal"], date_normalised={"value": None, "gap": True}, period={"value": None, "gap": True})})
                  if e["objectId"] == "X4" and e["type"] == "MetadataProposed" else e for e in xevs_b]
        write_x(xrows, xevs_b, "xb.csv")
        _rcb, rb, _ob = score_x("xb.csv", reviewed="read")
        check("v1.3 (b) a record that leaves blank what the register line gives (X4's date, so its period - even as Folio's declared gap) is below the bar: no result, even after review",
              rb["result"] == "not a result yet" and rb["quality"]["bar_met"] == 5
              and any("below the bar: X4 (date missing (the register line gives it), period missing (the register line gives it))" in x for x in rb["reasons"]))
        write_x([dict(r, flag="under_1_min", active_seconds="45") if r["ref"] == "X1" else r for r in xrows], xevs, "xq.csv")
        _rcq, rq, _oq = score_x("xq.csv")
        write_x(xrows[:5], xevs, "x5.csv")
        _rc5, r5x, _o5 = score_x("x5.csv", reviewed="read")
        check("v1.3 every gate stays in the assisted-only design: under a minute is a flag read before any result; fewer than the set's n (6) with Folio is not a result",
              rq["result"] == "not a result yet" and any("X1 under_1_min" in x for x in rq["reasons"])
              and r5x["result"] == "not a result yet" and any("fewer than 6 objects with Folio (5; the fewest is the set's own n, 6)" in x for x in r5x["reasons"]))
        _rcm, rm, om = score_x(baseline_min=40, baseline_range="20-80", baseline_label="the museum's cataloguing log, 2025")
        rcm2, _rm2, om2 = score_x(baseline_min=40, baseline_range="20-80", pass_at=30)
        check("v1.3 a museum's own figure at the score (--baseline-min 40 --baseline-range 20-80 --baseline-label ...): lines at 20 (strict), 40 and 80, named as supplied; --pass-at names one of them",
              [x["at"] for x in rm["lines"]] == [20, 40, 80] and rm["lines"][1]["name"] == "at 40 min (the museum's figure)" and rm["pass_at"] == 40
              and "manual time: the museum's own figure (supplied in a proof of concept: the museum's cataloguing log, 2025), not measured in this session" in om
              and "the figure: 40 min an object (20-80 min) - the museum's cataloguing log, 2025" in om and rcm2 == 1 and "--pass-at names one of" in om2)
        sent = rx["sentence"]
        check("v1.3 the slide sentence starts with the headline and what is beside it, gives 15 then 30 min with N, has no single PASS word, names no one, and ends with the label",
              sent.startswith("The curator's review and correction of the assistant's waiting proposal, until the record meets the basic catalogue record (Bar v2: 11 fields): "
                              "a median of 5.1 min an object (N = 6)")
              and "the assistant's own 35 s" in sent and "5.7 min end to end" in sent and "30 of 30 checks agreeing with the museum's own notice" in sent
              and sent.index("at 15 min") < sent.index("at 30 min") and "at 60 min" not in sent and "N = 6; target 5x" in sent
              and "a working assumption of 30 minutes an object (15 at the strict end); your figure replaces it" in sent
              and not re.search(r"\b(PASS|MET|Alex)\b", sent) and sent.endswith(MUSEUM_LABEL + "."))
        _rcx2, rx2, _ox2 = score_x()
        check("v1.3 the 90 % interval comes from the timed half alone (the review median, bootstrapped, seed 34): deterministic, and it brackets each line's ratio",
              rx2["lines"] == rx["lines"] and all(x["ci"][0] <= x["value"] <= x["ci"][1] for x in rx["lines"]) and rx["lines"][0]["ci"][0] < rx["lines"][0]["ci"][1])
        m13rows = [xrow(f"T{k}", s, measure="M13", set="", bar="", inputs="", pool="") for k, s in enumerate((2400, 2700, 3000))]
        m13evs = []
        for k in range(3):
            m13evs.append({"objectId": f"T{k}", "seq": 3, "type": "ProvenanceAssessed", "ts": "2026-10-16T08:00:00Z",
                           "payload": {"chain": [{"owner": "Galerie Georges Petit"}, {"owner": "Paul Rosenberg"}]}})
            m13evs.append({"objectId": f"T{k}", "seq": 4, "type": "ProvenanceReviewed", "ts": "2026-10-16T09:10:00Z", "actor": {"type": "person"},
                           "payload": {"decision": "flag" if k == 0 else "read", "note": "missing: vente Drouot, 1921" if k == 0 else ""}})
        write_x(m13rows, m13evs, "m13.csv")
        json.dump({"T0": ["Paul Rosenberg", "Vente Drouot"], "T1": ["Galerie Georges Petit"], "T2": ["Paul Rosenberg"]}, open(os.path.join(d, "owners.json"), "w", encoding="utf-8"))
        json.dump({"objects": {"T0": {"owners": ["Paul Rosenberg"]}, "T1": {"owners": ["Daniel-Henry Kahnweiler"]}, "T2": {"owners": ["Paul Rosenberg"]}}},
                  open(os.path.join(d, "owners-miss.json"), "w", encoding="utf-8"))
        _rc13, r13x, o13 = score_x("m13.csv", sealed="owners.json")
        _rc13m, r13m, _o13m = score_x("m13.csv", sealed="owners-miss.json")
        _rc13n, r13n, _o13n = score_x("m13.csv")
        check("v1.3 M13 assisted only: 48 min or less against 120 min (time down at least 60 %), the scope line always printed; an owner missing from the chain and the Flag "
              "is below the bar; with no sealed owners file, no result",
              r13x["lines"][0]["needs_median_min"] == 48.0 and r13x["headline"]["median_min"] == 45.0 and r13x["result"] == "MET" and M13_SCOPE in o13
              and r13x["neutral"] == "−60 % at 120 min (working assumption): MET" and r13x["owners"]["T0"]["found"] == 2
              and r13m["result"] == "not a result yet" and any("owners missed" in x and "Kahnweiler" in x for x in r13m["reasons"])
              and r13n["result"] == "not a result yet" and any("no sealed owners file" in x for x in r13n["reasons"]))
    finally:
        SESSIONS = keep5
    print(f"\n{ok} ok, {fail} failed")
    return 1 if fail else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick"); p.add_argument("--measure", choices=list(MEASURES), default="M1")
    p.add_argument("--n", type=int, default=None, help="objects per half (M1 intake: the set's pairs; otherwise 10)")
    p.add_argument("--seed", type=int, default=34); p.add_argument("--out")
    p.add_argument("--manual-pool", choices=["intake", "auto", "fresh", "carried"], default="intake",
                   help="M1: intake (v1.2) = the objects with no record m1_intake.py registered; fresh / carried / auto = records that already exist (void for the x5 claim)")
    p.add_argument("--set", default="", help="M1 intake: a second person's set letter (B); default the newest set without a letter")
    p.add_argument("--bar", choices=["v2", "7"], default="v2", help="v1.3: the bar each record must meet - Bar v2, the basic catalogue record "
                   "(default), or 7, the uploaded seven-field bar")
    p.add_argument("--assisted-only", action="store_true", help="v1.3: time only the review of the assistant's waiting proposal (the half with "
                   "Folio of a paired set; M13's unread chains); a set with no by-hand object is planned so by itself")
    r = sub.add_parser("run"); r.add_argument("plan"); r.add_argument("--person", required=True); r.add_argument("--out")
    s = sub.add_parser("score"); s.add_argument("csv"); s.add_argument("--check-events", action="store_true"); s.add_argument("--events-file"); s.add_argument("--out")
    s.add_argument("--reviewed", default="", help="the flags were read; what was decided (written beside the result)")
    s.add_argument("--exclude", default="", help="objects left out (refs, comma-separated) - needs --why"); s.add_argument("--why", default="")
    s.add_argument("--pass-at", type=float, default=None, help="v1.3, assisted only: the line the summary calls the headline (15, 30 or 60; "
                   "default 30, the working assumption) - every line is printed either way")
    s.add_argument("--baseline-min", type=float, default=None, help="v1.3, assisted only: the museum's own figure, minutes an object")
    s.add_argument("--baseline-range", default="", help="v1.3, assisted only: its range, e.g. 20-80 (strict end first)")
    s.add_argument("--baseline-label", default="", help="v1.3, assisted only: where the museum's figure comes from (named as supplied)")
    s.add_argument("--sealed", default="", help="v1.3, M13 assisted only: the sealed file of each object's known former owners")
    sub.add_parser("selftest")
    a = ap.parse_args()
    return {"pick": pick, "run": run, "score": score, "selftest": lambda _a: selftest()}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
