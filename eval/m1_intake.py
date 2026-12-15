r"""m1_intake.py - the objects for M1: cataloguing an object that arrives with NO record (16 Oct 2026; design note

Alex, 15 Oct 15:54: "the 5x claim is an object with no record and manual cataloguing - don't forget that part". This script makes
those objects: copies of works already in the store, registered as NEW test objects with no catalogue record. What arrives with each
one is set by --inputs (one value for the whole set; the brief: the Cataloguing Agent "proposes metadata from images and archives"):
  archive (b, the default) - the photograph (its embedded metadata stripped), the inventory number, the measurements, AND the object's
          archive entry: its line in the regulatory inventory (arrêté du 25 mai 2004, annexe 1.a), built from the work's own register-type
          fields only - designation, materials and techniques, measurements, author and date as registered, mode and date of acquisition
          - never its description, subject, inscriptions, history, keywords, normalised fields, holder or seller; the number is this
          museum's (the work's own number is a key to its notice). The person sees it beside the photograph; Folio reads it as its notice.
  photo   (a) - the photograph, the inventory number and the measurements only.
The assisted half gets Folio's proposal before the session; the manual half gets nothing. Each work's own records (its national-catalogue
notice and the museum's copy, one reference in the stand-in collection) and every test object of the set are held back from Folio's
lookups (FOLIO_WITHHOLD, folio_tools.py v0.1.1).

On the dev box, from <repo>\eval:
  python m1_intake.py plan --n 6        draw 6 pairs + 2 spares, read-only; writes sessions\M1-intake-<date>.json, which is SEALED:
                                        it holds the held-back records - never open it in front of the person timed
                                        (--inputs photo for (a); the default is archive, (b))
  python m1_intake.py plan --n 6 --assisted-only
                                        all with Folio - 8 test objects, not 14; no by-hand half (the by-hand time is the museum's
                                        own figure). The paired draw above is unchanged
  python m1_intake.py register <set>    3 events per object (ObjectRegistered, MetadataImported, MediaAttached) and the photograph
                                        copied with its metadata stripped; no assistant is asked; a second run writes nothing
  python m1_intake.py propose <set>     Folio on the assisted half only (folio_v0.py, photograph read, hold-back on, direct route);
                                        Folio's own seconds are printed - they belong to M7, never to M1's timed time. v1.2: they
                                        are kept beside the set (<set>-folio.json) for the score, which shows them beside the review
                                        time and never in it; each line also counts Bar v2's eleven fields
  python m1_intake.py status <set>      read-only: ready or not, object by object (v1.2: an assisted-only set is ready with no
                                        by-hand half)
  python m1_intake.py selftest          offline checks - no store, no network, nothing of the machine's
<set> may be a bare file name (eval\sessions). (--set B draws a second, separate set; Alex: one sitting, 6 + 6, no second run.)
"""
from __future__ import annotations
import argparse, datetime, io, json, os, random, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
SESSIONS = os.path.join(HERE, "sessions")
AGENTS = os.path.join(REPO, "src", "agents")
VERSION = "m1-intake-v1.2-2026-10-16"   # v1.2: plan --assisted-only (n works + the spares, all with Folio; the paired draw unchanged);
# propose keeps Folio's own seconds beside the set (<set>-folio.json) and counts Bar v2's eleven fields; status ready without a by-hand half
# v1.1: --inputs archive (default) | photo - the archive entry (register line)
POOL_FILE = os.path.join(REPO, "data", "demo", "demo-set.json")
EVAL_FILE = os.path.join(REPO, "data", "eval", "echo_questions.json")
OPEN_LICENCE_FILE = os.path.join(REPO, "data", "curated", "images_open_licence.json")
EXAMPLE_REF = "M1111160009707"   # the design note's worked example (Boilly, Petit Palais PDUT1983) - read in the note, so never drawn
IMAGES_ACCOUNT_URL = os.environ.get("IMAGES_ACCOUNT_URL", "https://stmuseumdemo002.blob.core.windows.net")
IMAGES_CONTAINER = os.environ.get("IMAGES_CONTAINER", "images")
MUSEUM = "Musée National des Arts Réunis"
ACTOR = {"type": "system", "id": "m1-intake", "display": "Mise en place du test M1 (m1_intake.py)"}
# the collection's mix (curation sheet: 200 · 86 · 80 · 80 · 60) - the pairs follow it, so both halves meet the same kinds of object
GROUPS = (("peinture", 200), ("arts graphiques", 86), ("sculpture", 80), ("arts décoratifs", 80), ("archéologie et antiquités", 60))
# v1.1 - the archive entry: the object's line in the regulatory inventory (arrêté du 25 mai 2004, annexe 1.a), from the work's own
# register-type fields, as registered. Field -> the arrêté's heading. Never: description, subject, inscriptions, history, former owners,
# keywords, school or period indexing, normalised fields, the holder, the depositor, the donor or seller, the work's own inventory number.
REGISTER_HEADINGS = (("inventory", "Numéro d'inventaire"), ("designation", "Désignation"), ("technique", "Matières ou matériaux ; techniques"),
                     ("dimensions", "Mesures"), ("author", "Auteur"), ("date", "Date ou époque"), ("acquisition_mode", "Mode d'acquisition"),
                     ("acquisition_date", "Date de l'acte d'acquisition"))
# the mode clause of Joconde's « Statut juridique » (owner ; mode ; holder) -> the mode itself; first match wins (folded, no accents)
ACQUISITION_MODES = (("achat par préemption", ("preemption",)), ("achat en vente publique", ("achat en vente publique", "achat a la vente", "vente publique")),
                     ("achat", ("achat", "acquis")), ("dation", ("dation",)), ("legs", ("legs",)), ("don", ("don",)), ("dépôt", ("depot",)),
                     ("échange", ("echange",)), ("saisie", ("saisie",)), ("attribution", ("attribution",)), ("affectation", ("affectation",)),
                     ("transfert de propriété", ("transfert",)), ("fouilles", ("fouille",)), ("découverte", ("decouverte",)),
                     ("récolte", ("recolte",)), ("collecte", ("collecte",)), ("commande", ("commande",)))
INPUTS = ("archive", "photo")
BAR_PROPOSAL = {"title": "title_display", "author": "author_display", "date": "date_normalised", "technique": "technique",
                "dimensions": "dimensions", "description": "description", "keywords": "keywords"}
# v1.2 - Bar v2, the basic catalogue record: Folio's eleven proposal fields (folio_v0.FIELDS_OUT, in its order) under the record's names
BAR_V2_PROPOSAL = {"title": "title_display", "author": "author_display", "date": "date_normalised", "technique": "technique",
                   "dimensions": "dimensions", "period": "period", "school": "school", "subject": "subject",
                   "inscription": "inscription", "description": "description", "keywords": "keywords"}
DESIGNS = ("paired", "assisted-only")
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


def refs_from(path: str, keys=("ref", "objectId", "id")) -> set:
    """References listed in a JSON file (a list, or {objects|questions|refs: [...]}); none when the file is absent."""
    try:
        data = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if isinstance(data, dict):
        data = data.get("objects") or data.get("questions") or data.get("refs") or list(data.keys())
    out = set()
    for item in data or []:
        if isinstance(item, str):
            out.add(item)
        elif isinstance(item, dict):
            r = next((item[k] for k in keys if item.get(k)), None)
            if r:
                out.add(str(r))
    return out


def by_object(events) -> dict:
    out: dict = {}
    for e in events:
        out.setdefault(str(e.get("objectId")), []).append(e)
    for evs in out.values():
        evs.sort(key=lambda e: int(e.get("seq") or 0))
    return out


def current_record(evs: list) -> dict:
    """The record as it stands: the latest validated record_after, else the imported record (load_events.current_record's rule)."""
    imp = next((e for e in evs if e.get("type") == "MetadataImported"), None)
    rec = dict(((imp or {}).get("payload") or {}).get("record") or {})
    for e in evs:
        if e.get("type") == "RecordValidated" and (e.get("payload") or {}).get("record_after"):
            rec = dict(e["payload"]["record_after"])
    return rec


def group_of(rec: dict) -> str | None:
    g = str(rec.get("group") or "").strip().lower()
    if g in dict(GROUPS):
        return g
    d = (str(rec.get("domain") or "") + " " + g).lower()
    for name, keys in (("peinture", ("peinture",)), ("arts graphiques", ("dessin", "estampe", "arts graphiques", "photographie", "gravure")),
                       ("sculpture", ("sculpture",)), ("archéologie et antiquités", ("archéolog", "antiquit")),
                       ("arts décoratifs", ("arts décoratifs", "mobilier", "céramique", "orfèvrerie", "textile", "verre", "bijou"))):
        if any(k in d for k in keys):
            return name
    return None


def with_unit(dimensions: str) -> str:
    """The measurement as taken at intake carries its unit (the arrêté's « Mesures (avec précision des unités de mesure) »)."""
    d = re.sub(r"\s+", " ", str(dimensions or "")).strip()
    return d if not d or re.search(r"\b(mm|cm|m|kg|g)\b\.?", d) else d + " cm"


def acquisition_mode(legal_status) -> str | None:
    """The mode of acquisition as the legal status registers it (« propriété de … ; achat ; Paris, musée … »), reduced to the mode itself:
    the owner's, the museum's and any seller's or depositor's names are left out - they name the work's holder, a key to its notice."""
    for clause in [c.strip() for c in re.split(r"[;\n]", str(legal_status or "")) if c.strip()]:
        f = norm(clause)
        if f.startswith(("propriete", "interdiction", "musee")):
            continue
        for mode, keys in ACQUISITION_MODES:
            if any(f.startswith(k) or (k in f and f.startswith(("achat", "acquis"))) for k in keys):
                return mode
    return None


def register_entry(imported: dict, inventory: str) -> dict:
    """The archive entry of one work: its line in the museum's inventory register, from the IMPORTED record's register-type fields as
    registered (never a later validation, never a catalogue field). `inventory` is this museum's number for the object."""
    clean = lambda v: re.sub(r"\s+", " ", str(v or "")).strip()
    deno, title = clean(imported.get("denomination")), clean(imported.get("title"))
    entry = {"inventory": inventory,
             "designation": f"{deno} : {title}" if deno and title else (title or deno),
             "technique": clean(imported.get("technique")),
             "dimensions": clean(imported.get("dimensions")),
             "author": clean(imported.get("author")),
             "date": clean(imported.get("date")) or clean(imported.get("epoch")) or clean(imported.get("period")),
             "acquisition_mode": acquisition_mode(imported.get("legal_status")) or "",
             "acquisition_date": clean(imported.get("acquisition"))}
    return {k: v for k, v in entry.items() if v}


def imported_record(evs: list) -> dict:
    """The record exactly as imported (the source catalogue's own fields) - what the archive entry is built from."""
    imp = next((e for e in evs if e.get("type") == "MetadataImported"), None)
    return dict(((imp or {}).get("payload") or {}).get("record") or {})


def facts(evs: list) -> dict:
    """What the draw needs to know about one stored object."""
    reg = next((e for e in evs if e.get("type") == "ObjectRegistered"), {}) or {}
    imp = next((e for e in evs if e.get("type") == "MetadataImported"), {}) or {}
    rp, ip = reg.get("payload") or {}, imp.get("payload") or {}
    rec = current_record(evs)
    public = False
    for e in evs:
        if e.get("type") == "Published": public = True
        elif e.get("type") in ("Unpublished", "Withdrawn", "RightsRevoked"): public = False
    last = next((e for e in reversed(evs) if e.get("type") == "ObjectStatusChanged"), None)
    left = bool(last) and str((last.get("payload") or {}).get("collection_status") or "IN_COLLECTION").upper() not in ("IN_COLLECTION", "ON_LOAN")
    return {"synthetic": bool(rp.get("isSynthetic") or ip.get("isSynthetic") or rp.get("isDiscovery") or ip.get("isDiscovery")),
            "info": str(rec.get("record_type") or rp.get("record_type") or "").lower() == "info" or str((evs[0] if evs else {}).get("objectId", "")).startswith("INFO-"),
            "imported": bool(imp), "record": rec, "m1": rp.get("m1"),
            "has_image": bool(rec.get("has_image")) or any(e.get("type") == "MediaAttached" for e in evs),
            "person": any(isinstance(e.get("actor"), dict) and e["actor"].get("type") == "person" for e in evs),
            "public": public, "left": left,
            "watch": bool(ip.get("provenance_watch")) or any((e.get("payload") or {}).get("watch") for e in evs if e.get("type") == "ProvenanceAssessed"),
            "sensitive": any("SENSITIVE" in str(x).upper() for x in (ip.get("screen_flags") or [])),
            "inventory": str(rp.get("inventory") or rec.get("inventory") or "")}


def quotas(n: int) -> dict:
    """n pairs shared out like the collection (largest remainder; ties in GROUPS order)."""
    total = sum(w for _g, w in GROUPS)
    raw = {g: n * w / total for g, w in GROUPS}
    q = {g: int(v) for g, v in raw.items()}
    for g in sorted(raw, key=lambda g: (-(raw[g] - q[g]), [x for x, _w in GROUPS].index(g)))[: n - sum(q.values())]:
        q[g] += 1
    return q


def next_acquisition(by_obj: dict, year: int) -> int:
    """The museum's next free acquisition number this year (arrêté, annexe 2: year.acquisition.item)."""
    pat = re.compile(rf"^MNAR[\s-]*{year}\.(\d+)\.")
    nums = [int(m.group(1)) for ref, evs in by_obj.items() for m in [pat.match(facts(evs)["inventory"]) or pat.match(ref)] if m]
    return max(nums + [0]) + 1


def ref_of(inventory: str) -> str:
    """The Workbench's own rule (main.py _new_ref): letters, digits, dots and dashes."""
    return re.sub(r"[^A-Za-z0-9.-]+", "-", inventory.strip()).strip("-")[:40]


# ----------------------------------------------------------------------------- the photograph, without what it says about itself
_KEEP_APP = {0xE0: b"", 0xE2: b"ICC_PROFILE\x00", 0xEE: b"Adobe"}   # JFIF; the colour profile; Adobe's colour transform - nothing else


def strip_jpeg_metadata(data: bytes) -> bytes:
    """Every APPn segment but JFIF, the ICC colour profile and Adobe's colour transform, and every comment, leave the copy - EXIF, XMP and
    IPTC carry titles, makers, museums and credits. The image data are copied byte for byte. Raises ValueError on anything but a JPEG."""
    if data[:2] != b"\xff\xd8":
        raise ValueError("not a JPEG")
    out, i, n = bytearray(b"\xff\xd8"), 2, len(data)
    while i < n - 1:
        if data[i] != 0xFF:
            raise ValueError(f"not a JPEG marker at byte {i}")
        while i < n - 1 and data[i + 1] == 0xFF:              # fill bytes
            i += 1
        marker = data[i + 1]
        if marker == 0xDA:                                     # start of scan: the image data, to the end, untouched
            out += data[i:]
            return bytes(out)
        if marker == 0xD9:
            out += data[i:i + 2]
            return bytes(out)
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            out += data[i:i + 2]; i += 2; continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        seg = data[i:i + 2 + length]
        drop = marker == 0xFE or (0xE0 <= marker <= 0xEF and not (marker in _KEEP_APP and seg[4:4 + len(_KEEP_APP[marker])] == _KEEP_APP[marker]))
        if not drop:
            out += seg
        i += 2 + length
    return bytes(out)


def clean_photo(data: bytes) -> bytes:
    """A JPEG without its metadata: stripped as it is, or re-encoded with Pillow when it is not a JPEG (Pillow writes no metadata)."""
    try:
        return strip_jpeg_metadata(data)
    except ValueError:
        from PIL import Image                                   # a PNG or another format: re-encode (needs Pillow)
        im = Image.open(io.BytesIO(data)); buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=88)
        return buf.getvalue()


def make_thumb(data: bytes) -> bytes | None:
    """A 480 px JPEG (the Workbench's own size); None without Pillow - the Workbench then serves the original."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)); im.thumbnail((480, 480)); buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=82)
        return buf.getvalue()
    except Exception:
        return None


# ----------------------------------------------------------------------------- copy check (the score uses it too)
def norm(text) -> str:
    import unicodedata
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def shared_run(a, b, n: int = 8) -> bool:
    """True when a and b share n words in a row (accents, case and punctuation ignored)."""
    wa, wb = norm(a).split(), norm(b).split()
    if len(wa) < n or len(wb) < n:
        return False
    grams = {tuple(wb[i:i + n]) for i in range(len(wb) - n + 1)}
    return any(tuple(wa[i:i + n]) in grams for i in range(len(wa) - n + 1))


def copy_flags(record: dict, held: dict, given: dict | None = None) -> list[str]:
    """What, in a validated record (or a proposal), reads like the held-back record: the same title; eight words in a row shared with its
    description or history. What the archive entry gave (v1.1, inputs b: the registered designation) is a source, never a flag.
    Flags are read with the person - a match can be honest (a title the object carries)."""
    flags = []
    title_given = bool(norm(held.get("title"))) and norm(held.get("title")) in norm(" ".join(str(v) for v in (given or {}).values()))
    if not title_given and norm(record.get("title")) and norm(record.get("title")) == norm(held.get("title")):
        flags.append("same title as the held-back record")
    text = " ".join(str(record.get(k) or "") for k in ("description", "title"))
    if any(shared_run(text, held.get(k)) for k in ("description", "history") + (() if title_given else ("title",))):
        flags.append("8 words in a row from the held-back record")
    return flags


# ----------------------------------------------------------------------------- 1 plan (read-only)
def draw(by_obj: dict, n: int = 6, spares: int = 2, seed: int = 34, exclude: set = frozenset(), name: str = "M1-intake",
         year: int = 2026, photo_ok=lambda ref: True, inputs: str = "archive", assisted_only: bool = False) -> dict:
    """Choose n pairs (+ spares) of works nobody has handled; a coin toss in each pair; inventory numbers in a shuffled order.
    v1.2 assisted_only: n works in the same mix (one per slot, the slots numbered like the pairs) + the spares, every one with Folio."""
    why: dict = {}
    eligible = {g: [] for g, _w in GROUPS}
    for ref, evs in sorted(by_obj.items()):
        f = facts(evs)
        reason = ("excluded list" if ref in exclude or ref == EXAMPLE_REF else "test or fixture" if f["synthetic"] or f["m1"] else "information" if f["info"]
                  else "not imported" if not f["imported"] else "no photograph" if not f["has_image"] else "no measurements" if not f["record"].get("dimensions")
                  else "handled by a person" if f["person"] else "public" if f["public"] else "left the collection" if f["left"]
                  else "provenance watch or sensitive wording" if f["watch"] or f["sensitive"] else "no kind" if not group_of(f["record"]) else "")
        why[reason or "eligible"] = why.get(reason or "eligible", 0) + 1
        if not reason:
            eligible[group_of(f["record"])].append(ref)
    rng = random.Random(seed)
    for g in eligible:
        rng.shuffle(eligible[g])
    q = quotas(n)
    picked: dict = {g: [] for g in eligible}
    def take(g, k):
        got = []
        while eligible[g] and len(got) < k:
            r = eligible[g].pop(0)
            if photo_ok(r):
                got.append(r)
        return got
    short = 0
    per = 1 if assisted_only else 2                            # v1.2: one work per slot when only the half with Folio is timed
    for g, _w in GROUPS:                                       # a group with too few works passes its pairs to the next one
        want = q[g] + short
        got = take(g, per * want)
        got = got[: len(got) // per * per]
        picked[g] = got; short = want - len(got) // per
    pairs = {g: [picked[g][i:i + per] for i in range(0, len(picked[g]), per)] for g in picked}
    order = [(g, pairs[g][i]) for i in range(max(len(v) for v in pairs.values()) if pairs else 0) for g, _w in GROUPS if i < len(pairs[g])]
    objects = []
    for k, (g, works) in enumerate(order, 1):
        if assisted_only:
            objects.append({"half": "assisted", "pair": k, "spare": False, "group": g, "original": works[0]})
            continue
        a, b = works
        man, ass = (a, b) if rng.random() < 0.5 else (b, a)
        objects += [{"half": "manual", "pair": k, "spare": False, "group": g, "original": man}, {"half": "assisted", "pair": k, "spare": False, "group": g, "original": ass}]
    spare_pool = []
    for g, _w in GROUPS:                                       # spares from the commonest kind first
        spare_pool += take(g, spares - len(spare_pool))
    for j, r in enumerate(spare_pool[:spares]):
        g = group_of(facts(by_obj[r])["record"])
        objects.append({"half": "assisted" if assisted_only or j % 2 else "manual", "pair": 0, "spare": True, "group": g, "original": r})
    acq = next_acquisition(by_obj, year)
    items = list(range(1, len(objects) + 1)); rng.shuffle(items)
    for o, k in zip(objects, items):
        o["inventory"] = f"MNAR {year}.{acq}.{k}"; o["ref"] = ref_of(o["inventory"])
        rec = facts(by_obj[o["original"]])["record"]
        o["dimensions"] = with_unit(rec.get("dimensions"))
        o["held_back"] = {k2: rec.get(k2) for k2 in ("title", "author", "date", "technique", "dimensions", "description", "inscriptions", "inscription", "subject",
                                                     "denomination", "domain", "history", "pop_url", "source_record", "source_museum") if rec.get(k2)}
        o["archive"] = register_entry(imported_record(by_obj[o["original"]]), o["inventory"]) if inputs == "archive" else {}
    return {"kind": "m1_intake_set", "SEALED": "holds the held-back records - never open it in front of the person timed", "version": VERSION,
            "set": name, "inputs": inputs, "design": "assisted-only" if assisted_only else "paired",
            "made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "seed": seed, "n": n, "spares": spares,
            "acquisition": f"MNAR {year}.{acq}", "eligible": why.get("eligible", 0),
            "why": why, "pairs_short": short, "objects": objects}


def used_originals(folder: str) -> set:
    """Works already drawn for an earlier set (set B never reuses set A's works)."""
    out = set()
    try:
        names = [x for x in os.listdir(folder) if x.startswith("M1-intake-") and x.endswith(".json")]
    except OSError:
        return out
    for x in names:
        try:
            out |= {o.get("original") for o in json.load(open(os.path.join(folder, x), encoding="utf-8")).get("objects", [])}
        except (OSError, ValueError):
            pass
    return out - {None}


def print_set(s: dict) -> None:
    alone = s.get("design") == "assisted-only"                  # v1.2: one object per slot, all with Folio
    if alone:
        print(f"{s['set']} - {s['n']} works with Folio + {s['spares']} spares - seed {s['seed']} - acquisition {s['acquisition']} - {s['version']}")
        print("  design: assisted only - every object gets Folio's proposal and only the person's review is timed; no by-hand half "
              "(the by-hand time is the museum's own figure)")
    else:
        print(f"{s['set']} - {s['n']} pairs + {s['spares']} spares - seed {s['seed']} - acquisition {s['acquisition']} - {s['version']}")
    kinds = {}
    for o in s["objects"]:
        kinds.setdefault((o["pair"], o["group"]), {})[o["half"]] = o["inventory"]
    print("  inputs: " + ("(b) the photograph, the inventory number, the measurements and the archive entry (register line)" if s.get("inputs", "archive") == "archive"
                          else "(a) the photograph, the inventory number and the measurements only"))
    if s.get("inputs", "archive") == "archive":
        have = [sum(1 for o in s["objects"] if (o.get("archive") or {}).get(k)) for k, _h in REGISTER_HEADINGS]
        print("  archive entries: " + " · ".join(f"{h} {c}/{len(s['objects'])}" for (_k, h), c in zip(REGISTER_HEADINGS, have)))
    print("  " + " · ".join(f"{k} {v}" for k, v in sorted(s["why"].items(), key=lambda kv: -kv[1])))
    if alone:
        for o in sorted(s["objects"], key=lambda o: (o["spare"], o["pair"], o["inventory"])):
            label = "spare " if o["spare"] else f"slot {o['pair']}"
            print(f"  {label:7} {o['group']:26} with Folio {o['inventory']}")
    else:
        for (pair, g), h in sorted(kinds.items(), key=lambda kv: (kv[0][0] == 0, kv[0][0])):
            label = f"pair {pair}" if pair else "spare "
            print(f"  {label:7} {g:26} by hand {h.get('manual', '-'):16} with Folio {h.get('assisted', '-')}")
    if s.get("pairs_short"):
        print(f"  WARNING: {s['pairs_short']} {'work' if alone else 'pair'}(s) short - fewer works than asked; say so beside the result")


def plan(a) -> int:
    sys.path.insert(0, os.path.join(REPO, "data"))
    from load_events import get_container
    container = get_container(create=False)
    by_obj = by_object(container.query_items("SELECT * FROM c", enable_cross_partition_query=True))
    name = f"M1-intake-{datetime.date.today():%Y-%m-%d}" + (f"-{a.set}" if a.set else "")
    out = os.path.join(SESSIONS, name + ".json")
    if os.path.exists(out) and not a.force:
        print(f"{name}.json exists - use it (a new draw would not match what is registered), or add --force before anything is registered")
        return 1
    blobs = None if a.no_photo_check else AzureBlobs()
    exclude = refs_from(POOL_FILE) | refs_from(EVAL_FILE) | refs_from(OPEN_LICENCE_FILE) | used_originals(SESSIONS)
    s = draw(by_obj, a.n, a.spares, a.seed, exclude, name, datetime.date.today().year,
             photo_ok=(lambda ref: bool(blobs.names(f"{ref}/original"))) if blobs else (lambda ref: True), inputs=a.inputs,
             assisted_only=getattr(a, "assisted_only", False))
    os.makedirs(SESSIONS, exist_ok=True)
    json.dump(s, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print_set(s)
    print(f"\nwritten: {name}.json in eval\\sessions - SEALED (the held-back records): do not open it in front of the person timed")
    if s["design"] == "assisted-only":
        print(f"design: assisted only - {len(s['objects'])} test objects ({s['n']} + {s['spares']} spares), all with Folio")
    print(f'next, from this folder:\n  $set = "{name}.json"\n  python m1_intake.py register $set')
    return 0


# ----------------------------------------------------------------------------- 2 register (writes to the store)
class AzureBlobs:
    """The museum's images container through the dev box's identity: names, read, write."""
    def __init__(self):
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import ContainerClient
        self.cc = ContainerClient(IMAGES_ACCOUNT_URL, IMAGES_CONTAINER, credential=DefaultAzureCredential(process_timeout=90))

    def names(self, prefix: str) -> list:
        return [b.name for b in self.cc.list_blobs(name_starts_with=prefix)]

    def read(self, name: str) -> bytes:
        return self.cc.get_blob_client(name).download_blob().readall()

    def write(self, name: str, data: bytes, content_type: str = "image/jpeg") -> None:
        from azure.storage.blob import ContentSettings
        self.cc.upload_blob(name, data, overwrite=True, content_settings=ContentSettings(content_type=content_type))


def object_events(container, ref: str) -> list:
    rows = list(container.query_items("SELECT * FROM c WHERE c.objectId = @id", parameters=[{"name": "@id", "value": ref}], enable_cross_partition_query=True))
    return sorted(rows, key=lambda e: int(e.get("seq") or 0))


def now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def registration_events(o: dict, set_name: str, photo: dict | None, ts=now_iso, design: str = "paired") -> list:
    """The three events of one test object - what arrives with an object, and nothing else (no title, maker, date or text).
    v1.2: the test marker also says the set's design (paired, or assisted-only: no by-hand half)."""
    ref = o["ref"]
    def ev(seq, etype, payload):
        return {"id": f"{ref}:{seq:04d}", "objectId": ref, "seq": seq, "type": etype, "ts": ts(), "actor": ACTOR, "payload": payload, "writtenBy": VERSION}
    record = {"inventory": o["inventory"], "dimensions": o["dimensions"], "has_image": bool(photo), "museum_name": MUSEUM}
    if o.get("archive"):
        record["register_entry"] = dict(o["archive"])            # v1.1 (b): an archive beside the photograph - never catalogue fields of the record
    out = [ev(1, "ObjectRegistered", {"ref": ref, "inventory": o["inventory"], "museum": "MNAR", "domain": None, "source": "intake", "isSynthetic": True,
                                      "isStandIn": False, "m1": {"set": set_name, "half": o["half"], "pair": o["pair"], "spare": o["spare"],
                                                                                    "inputs": "archive" if o.get("archive") else "photo",
                                                                                    "design": design},
                                      "note": "objet de test M1 : un objet qui arrive sans notice - photographie, numéro d'inventaire et mesures seulement"}),
           ev(2, "MetadataImported", {"record": record, "source": "intake", "scope": "RESEARCH-ONLY", "screen_flags": [], "provenance_watch": [],
                                      "rights_status": "NOT_CLEARED", "isSynthetic": True, "isStandIn": False, "source_museum": None, "source_record": None, "archive_note": ""})]
    if photo:
        out.append(ev(3, "MediaAttached", {"blob": photo["blob"], "thumb": photo["thumb"], "bytes": photo["bytes"], "content_type": "image/jpeg",
                                           "credit": "photographie d'entrée - crédit conservé dans le dossier du test M1", "licence": "", "metadata_stripped": True}))
    return out


def copy_photo(blobs, original: str, ref: str) -> dict:
    """The original's photograph (and its thumbnail) under the test object's name, without its metadata."""
    names = sorted(blobs.names(f"{original}/original"))
    if not names:
        raise FileNotFoundError(f"no photograph for this work in the images container")
    data = clean_photo(blobs.read(names[0]))
    blobs.write(f"{ref}/original.jpg", data)
    thumb = None
    if blobs.names(f"{original}/thumb.jpg"):
        thumb = clean_photo(blobs.read(f"{original}/thumb.jpg"))
    thumb = thumb or make_thumb(data)
    if thumb:
        blobs.write(f"{ref}/thumb.jpg", thumb)
    return {"blob": f"{ref}/original.jpg", "thumb": bool(thumb), "bytes": len(data)}


def slot_label(s: dict, o: dict) -> str:
    """'pair k' in a paired set; v1.2: 'slot k' in an assisted-only set (one object per slot); 'spare' either way."""
    return "spare" if o["spare"] else ("slot " if s.get("design") == "assisted-only" else "pair ") + str(o["pair"])


def register_set(s: dict, container, blobs, log=print) -> dict:
    done = {"registered": 0, "already": 0, "failed": 0}
    for o in s["objects"]:
        if object_events(container, o["ref"]):
            done["already"] += 1; log(f"  {o['inventory']:16} already registered - nothing written"); continue
        try:
            photo = copy_photo(blobs, o["original"], o["ref"])
        except Exception as ex:
            done["failed"] += 1; log(f"  {o['inventory']:16} NOT registered - photograph: {type(ex).__name__}: {str(ex)[:120]} (a spare takes its place)"); continue
        for e in registration_events(o, s["set"], photo, design=s.get("design") or "paired"):
            container.create_item(e)                            # create, never upsert - the ledger is append-only
        done["registered"] += 1
        log(f"  {o['inventory']:16} {o['half']:8} {slot_label(s, o):7} registered (3 events, photograph {photo['bytes'] // 1024} KB, metadata stripped"
            + (f", archive entry: {len(o['archive'])} of {len(REGISTER_HEADINGS)} headings)" if o.get("archive") else ")"))
    return done


def register(a) -> int:
    path = in_sessions(a.set_file); s = json.load(open(path, encoding="utf-8"))
    sys.path.insert(0, os.path.join(REPO, "data"))
    from load_events import get_container
    print(f"{s['set']} - registering {len(s['objects'])} test objects ({VERSION}); no assistant is asked")
    d = register_set(s, get_container(create=False), AzureBlobs())
    print(f"registered {d['registered']} · already there {d['already']} · failed {d['failed']}")
    print(f'next, from this folder:\n  python m1_intake.py propose $set')
    return 1 if d["failed"] > s.get("spares", 0) else 0


# ----------------------------------------------------------------------------- 3 propose (Folio on the assisted half, before the session)
def folio_env(s: dict, base: dict | None = None) -> dict:
    """Folio's run for the test: the photograph read, every work's own records held back, the direct route (as the M2 runner), UTF-8 output."""
    env = dict(os.environ if base is None else base)
    env["FOLIO_WITHHOLD"] = ",".join(sorted({o["original"] for o in s["objects"]} | {o["ref"] for o in s["objects"]}))   # v1.1: + the set's own test objects
    env["FOLIO_READ_IMAGES"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    for k in ("FOLIO_AGENT_NAME", "FOLIO_AGENT_ID"):
        env.pop(k, None)
    return env


def run_folio(ref: str, env: dict) -> tuple[int, str, float]:
    t0 = time.monotonic()
    try:
        p = subprocess.run([sys.executable, "folio_v0.py", "--ref", ref], cwd=AGENTS, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    except subprocess.TimeoutExpired:
        return 124, "Folio did not answer within 300 s", round(time.monotonic() - t0, 1)
    return p.returncode, (p.stdout or "") + (p.stderr or ""), round(time.monotonic() - t0, 1)


def bar_fields(proposal: dict, bar: dict = BAR_PROPOSAL) -> list[str]:
    """The bar's fields the proposal gives a value (a declared gap is not one); v1.2: bar=BAR_V2_PROPOSAL counts Bar v2's eleven."""
    out = []
    for f, pf in bar.items():
        spec = proposal.get(pf)
        val = spec.get("value") if isinstance(spec, dict) else spec
        if val not in (None, "", []):
            out.append(f)
    return out


def propose_set(s: dict, container, runner=run_folio, base_env=None, log=print) -> list[dict]:
    env = folio_env(s, base_env)
    rows = []
    for o in sorted((x for x in s["objects"] if x["half"] == "assisted"), key=lambda x: (x["spare"], x["pair"])):
        evs = object_events(container, o["ref"])
        row = {"ref": o["ref"], "inventory": o["inventory"], "status": ""}
        if not evs:
            row["status"] = "not registered"
        elif any(e.get("type") == "RecordValidated" for e in evs):
            row["status"] = "already validated - not used"
        elif any(e.get("type") == "MetadataProposed" for e in evs):
            row["status"] = "proposal already there"
        else:
            code, out, secs = runner(o["ref"], env)
            evs = object_events(container, o["ref"])
            prop = next((e for e in reversed(evs) if e.get("type") == "MetadataProposed"), None)
            p = ((prop or {}).get("payload") or {}).get("proposal") or {}
            values = {f: (p.get(pf) or {}).get("value") if isinstance(p.get(pf), dict) else p.get(pf) for f, pf in BAR_PROPOSAL.items()}
            values["keywords"] = " ; ".join(values["keywords"]) if isinstance(values.get("keywords"), list) else values.get("keywords")
            row.update(status="proposed" if code == 0 and prop else f"FAILED (exit {code})", seconds=secs, held_back=out.count("held-back record(s) left out"),
                       photograph=("Folio saw:" in out), fields=bar_fields(p) if prop else [], archive=bool(((prop or {}).get("payload") or {}).get("archive_entry")),
                       bar_v2=bar_fields(p, BAR_V2_PROPOSAL) if prop else [],
                       copy=copy_flags({k: v for k, v in values.items() if v}, o["held_back"], o.get("archive")) if prop else [],
                       tail=[l for l in out.strip().splitlines()[-3:]] if code != 0 or not prop else [])
        rows.append(row)
        if "seconds" in row:
            log(f"  {o['inventory']:16} {row['status']:9} Folio {row['seconds']:5.1f} s (process included; M7, not M1) · photograph read: {'yes' if row['photograph'] else 'NO'}"
                f" · bar fields proposed {len(row['fields'])} of 7 ({', '.join(row['fields']) or 'none'}) · Bar v2 {len(row['bar_v2'])} of 11"
                f" · held back {row['held_back']} time(s)"
                + ((" · archive entry read: " + ("yes" if row["archive"] else "NO")) if o.get("archive") else "")
                + (f" · COPY CHECK: {'; '.join(row['copy'])}" if row["copy"] else ""))
            for l in row.get("tail") or []:
                log(f"      | {l[:150]}")
        else:
            log(f"  {o['inventory']:16} {row['status']}")
    return rows


def folio_file(set_path: str) -> str:
    """v1.2 - where Folio's own seconds are kept: beside the set file, <set>-folio.json."""
    return re.sub(r"\.json$", "", set_path) + "-folio.json"


def folio_seconds(s: dict, rows: list, old: dict | None = None) -> dict:
    """v1.2 - Folio's own seconds per test object (process included), for the score to show BESIDE the person's review time, never in it
    (protocol of 12 Oct: the proposal is waiting before the record is opened; the seconds are M7's subject). A second run keeps what an
    earlier run measured for an object whose proposal was already there."""
    kept = dict(((old or {}).get("objects")) or {})
    for r in rows:
        if "seconds" in r:
            kept[r["ref"]] = {"inventory": r["inventory"], "seconds": r["seconds"], "status": r["status"],
                              "bar_fields_of_7": len(r.get("fields") or []), "bar_v2_fields_of_11": len(r.get("bar_v2") or [])}
    return {"kind": "m1_folio_seconds", "set": s["set"], "version": VERSION, "design": s.get("design") or "paired",
            "note": "Folio's own seconds (process included) - shown beside the review time by timed_sessions.py score, never added to it; M7's subject",
            "objects": kept}


def propose(a) -> int:
    path = in_sessions(a.set_file); s = json.load(open(path, encoding="utf-8"))
    sys.path.insert(0, os.path.join(REPO, "data"))
    from load_events import get_container
    n = sum(1 for o in s["objects"] if o["half"] == "assisted")
    print(f"{s['set']} - Folio on " + (f"all {n} test objects (assisted only, spares included)" if s.get("design") == "assisted-only" else f"the assisted half ({n} objects, spare included)")
          + f" - photograph read, direct route ({VERSION})")
    if s.get("design") == "assisted-only":
        print("  design: assisted only - every test object of the set gets Folio's proposal")
    print(f"  hold-back armed: the {len({o['original'] for o in s['objects']})} works' own records and the set's {len(s['objects'])} test objects are left out of every Folio lookup (FOLIO_WITHHOLD, this process only)")
    print("  inputs: " + ("(b) the archive entry is read as Folio's notice (folio_v0 v0.6.0 + register entry); the photograph rule 11 unchanged" if s.get("inputs", "archive") == "archive"
                          else "(a) the photograph and the measurements only"))
    rows = propose_set(s, get_container(create=False))
    fpath = folio_file(path)
    try:
        old = json.load(open(fpath, encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    json.dump(folio_seconds(s, rows, old), open(fpath, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"  Folio's own seconds kept beside the set: {os.path.basename(fpath)} (the score shows them beside the review time, never in it)")
    bad = [r for r in rows if r["status"].startswith("FAILED") or (r.get("status") == "proposed" and not r.get("photograph"))
           or (r.get("status") == "proposed" and s.get("inputs", "archive") == "archive" and not r.get("archive"))]
    print(f"proposed {sum(1 for r in rows if r['status'] == 'proposed')} · already there {sum(1 for r in rows if r['status'] == 'proposal already there')} · problems {len(bad)}")
    if bad:
        print("  a FAILED object, or one where Folio did not read the photograph (or, in (b), its archive entry), is not used: its spare takes its place")
    print("next, from this folder:\n  python m1_intake.py status $set")
    return 1 if any(r["status"].startswith("FAILED") for r in rows) else 0


# ----------------------------------------------------------------------------- 4 status (read-only)
def status_rows(s: dict, by_obj: dict) -> tuple[list[dict], dict]:
    rows, ready = [], {"manual": 0, "assisted": 0}
    for o in s["objects"]:
        evs = by_obj.get(o["ref"], [])
        reg = any(e.get("type") == "ObjectRegistered" for e in evs)
        photo = any(e.get("type") == "MediaAttached" for e in evs)
        props = sum(1 for e in evs if e.get("type") == "MetadataProposed")
        valid = any(e.get("type") == "RecordValidated" for e in evs)
        asked = any(e.get("type") == "AssistantsRequested" for e in evs)
        ok = reg and photo and not valid and not asked and ((props == 0) if o["half"] == "manual" else (props >= 1))
        state = ("not registered" if not reg else "no photograph" if not photo else "validated (used)" if valid else "assistants asked - not usable" if asked
                 else "ready" if ok else ("has a proposal - not usable by hand" if o["half"] == "manual" else "no proposal yet"))
        ready[o["half"]] += ok
        rows.append({"inventory": o["inventory"], "half": o["half"], "pair": o["pair"], "spare": o["spare"], "state": state, "ready": ok})
    return rows, ready


def status(a) -> int:
    path = in_sessions(a.set_file); s = json.load(open(path, encoding="utf-8"))
    sys.path.insert(0, os.path.join(REPO, "data"))
    from load_events import get_container
    c = get_container(create=False)
    by_obj = {o["ref"]: object_events(c, o["ref"]) for o in s["objects"]}
    rows, ready = status_rows(s, by_obj)
    print(f"{s['set']} - {VERSION}")
    for r in rows:
        print(f"  {r['inventory']:16} {r['half']:8} {slot_label(s, r):7} {r['state']}")
    print(f"ready: {ready['manual']} by hand with no proposal, {ready['assisted']} with Folio's proposal waiting (spares included)")
    ok, line = ready_for(s, ready)
    if ok:
        print(f"next, from this folder:\n  {line}")
        return 0
    print(line)
    return 1


def ready_for(s: dict, ready: dict) -> tuple[bool, str]:
    """Ready or not, and the next line. v1.2: an assisted-only set needs no by-hand half - only its n with Folio's proposal waiting."""
    need = s["n"]
    if s.get("design") == "assisted-only":
        if ready["assisted"] >= need:
            return True, "python timed_sessions.py pick --measure M1 --assisted-only"
        return False, f"NOT READY - the set needs {need} with Folio's proposal waiting (assisted only: no by-hand half): see the lines above"
    if ready["manual"] >= need and ready["assisted"] >= need:
        return True, "python timed_sessions.py pick --measure M1"
    return False, f"NOT READY - each half needs {need}: see the lines above"


# ----------------------------------------------------------------------------- self-test (offline)
class FakeContainer:
    def __init__(self, events=()): self.items = [dict(e) for e in events]; self.created = []
    def query_items(self, query, parameters=None, enable_cross_partition_query=None, **kw):
        if parameters:
            ref = parameters[0]["value"]
            return [dict(e) for e in self.items if e.get("objectId") == ref]
        return [dict(e) for e in self.items]
    def create_item(self, e):
        if any(x.get("id") == e["id"] for x in self.items):
            raise RuntimeError("Conflict")
        self.items.append(dict(e)); self.created.append(e)
    def upsert_item(self, e):
        raise AssertionError("the ledger is append-only: never upsert")


class FakeBlobs:
    def __init__(self, files=None): self.files = dict(files or {}); self.written = {}
    def names(self, prefix): return sorted(n for n in self.files if n.startswith(prefix))
    def read(self, name): return self.files[name]
    def write(self, name, data, content_type="image/jpeg"): self.files[name] = data; self.written[name] = data


def _jpeg(text: str) -> bytes:
    """A tiny JPEG-shaped byte string with an EXIF block, an XMP block and a comment carrying `text`, a colour profile, and image data."""
    seg = lambda m, body: bytes([0xFF, m]) + (len(body) + 2).to_bytes(2, "big") + body
    return (b"\xff\xd8" + seg(0xE0, b"JFIF\x00\x01\x01") + seg(0xE1, b"Exif\x00\x00" + text.encode()) + seg(0xE1, b"http://ns.adobe.com/xap/1.0/\x00" + text.encode())
            + seg(0xE2, b"ICC_PROFILE\x00sRGB") + seg(0xED, b"Photoshop 3.0\x00" + text.encode()) + seg(0xFE, text.encode()) + seg(0xDB, b"\x00" * 65)
            + seg(0xC0, b"\x08\x00\x10\x00\x10\x01\x01\x11\x00") + seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\x34\xff\x00\x56" + b"\xff\xd9")


# v1.2 - the paired draw of the self-test's fixture as v1.1 made it (seed 34): original:half+pair:item - the paired draw must not move
PAIRED_V11_FINGERPRINT = ("PEI2:m1:13;PEI3:a1:1;GRA3:m2:14;GRA2:a2:8;SCU3:m3:4;SCU1:a3:9;DEC2:m4:2;DEC3:a4:6;ARC1:m5:7;ARC2:a5:12;"
                          "PEI6:m6:5;PEI7:a6:11;PEI1:m0:10;PEI0:a0:3")


def selftest() -> int:
    import tempfile
    ok = fail = 0
    def check(name, cond):
        nonlocal ok, fail
        ok += bool(cond); fail += (not cond); print(("ok   " if cond else "FAIL ") + name)
    person = {"type": "person", "id": "w", "display": "W"}
    def obj(ref, group="peinture", seq0=1, extra=(), reg=None, rec=None, imp=None):
        r = {"title": f"Titre {ref}", "author": "BOILLY Louis Léopold (1761-1845)", "date": "En 1807", "dimensions": "H. 65 ; L. 54,5", "group": group,
             "description": f"Une fillette debout dans un paysage de collines avec un chapeau à rubans bleus {ref}", "has_image": True,
             "inventory": f"PDUT-{ref}", "denomination": "tableau", "technique": "huile sur toile", "period": "1er quart 19e siècle",
             "legal_status": "propriété de la commune ; achat en vente publique ; Paris, musée du Petit Palais", "acquisition": "1999",
             "subject": "portrait (jeune fille, capeline)", "inscription": "signé et daté en bas à gauche : L.Boilly 1807", "history": "vente Tajan, Paris, 1999",
             "former_owners": "collection X", "school": "France", "deposit": "Paris, Petit Palais", **(rec or {})}
        evs = [{"objectId": ref, "seq": 1, "type": "ObjectRegistered", "ts": "t", "actor": {"type": "system"}, "payload": {"inventory": f"INV {ref}", **(reg or {})}},
               {"objectId": ref, "seq": 2, "type": "MetadataImported", "ts": "t", "actor": {"type": "system"}, "payload": {"record": r, "provenance_watch": [], "screen_flags": [], **(imp or {})}}]
        return evs + [dict(e, objectId=ref, seq=3 + i) for i, e in enumerate(extra)]
    evs = []
    for g, k, tag in (("peinture", 8, "PEI"), ("arts graphiques", 4, "GRA"), ("sculpture", 4, "SCU"), ("arts décoratifs", 4, "DEC"), ("archéologie et antiquités", 4, "ARC")):
        for i in range(k):
            evs += obj(f"{tag}{i}", g)
    bad = {"P-PERSON": dict(extra=[{"type": "RecordValidated", "actor": person, "payload": {}}]), "P-PUBLIC": dict(extra=[{"type": "Published", "actor": {"type": "system"}, "payload": {}}]),
           "P-SYN": dict(reg={"isSynthetic": True}), "P-NOIMG": dict(rec={"has_image": False}), "P-NODIM": dict(rec={"dimensions": ""}),
           "P-WATCH": dict(imp={"provenance_watch": ["1942"]}), "P-GONE": dict(extra=[{"type": "ObjectStatusChanged", "actor": {"type": "system"}, "payload": {"collection_status": "STOLEN"}}]),
           "P-POOL": {}, EXAMPLE_REF: {}, "INFO-0001": dict(rec={"record_type": "info"}), "P-M1": dict(reg={"m1": {"set": "x"}})}
    for ref, kw in bad.items():
        evs += obj(ref, "peinture", **kw)
    evs += obj("OLD", "peinture", reg={"inventory": "MNAR 2026.39.4", "isSynthetic": True})
    by = by_object(evs)
    s = draw(by, 6, 2, 34, exclude={"P-POOL"}, name="M1-intake-2026-10-16")
    chosen = {o["original"] for o in s["objects"]}
    check("draw: only works nobody has handled - never a person's decision, public, a test object, no photograph or measurements, a watch term, gone, the pool, information, the worked example",
          not (chosen & set(bad)) and len(chosen) == 14)
    pairs = {}
    for o in s["objects"]:
        pairs.setdefault(o["pair"], []).append(o)
    check("draw: 6 pairs in the collection's mix (2 paintings, 1 drawing or print, 1 sculpture, 1 decorative art, 1 antiquity), each pair one kind, one by hand and one with Folio; 2 spares, one per half",
          quotas(6) == {"peinture": 2, "arts graphiques": 1, "sculpture": 1, "arts décoratifs": 1, "archéologie et antiquités": 1}
          and all(len(v) == 2 and {x["half"] for x in v} == {"manual", "assisted"} and len({x["group"] for x in v}) == 1 for k, v in pairs.items() if k)
          and sorted(x["half"] for x in pairs[0]) == ["assisted", "manual"] and all(x["spare"] for x in pairs[0]) and quotas(10)["peinture"] == 4)
    check("draw: the first three pairs and the last three carry the same mix as far as it goes (blocks 1-2 against 3-4)",
          [pairs[k][0]["group"] for k in range(1, 7)] == ["peinture", "arts graphiques", "sculpture", "arts décoratifs", "archéologie et antiquités", "peinture"])
    s2 = draw(by, 6, 2, 34, exclude={"P-POOL"}, name="M1-intake-2026-10-16")
    invs = sorted(int(o["inventory"].rsplit(".", 1)[1]) for o in s["objects"])
    check("draw: deterministic (seed 34); the next free acquisition number (2026.39 taken -> 2026.40), items 1-14 in a shuffled order, ids the Workbench's own form",
          [o["original"] for o in s["objects"]] == [o["original"] for o in s2["objects"]] and s["acquisition"] == "MNAR 2026.40" and invs == list(range(1, 15))
          and [int(o["inventory"].rsplit(".", 1)[1]) for o in s["objects"]] != list(range(1, 15)) and all(o["ref"] == o["inventory"].replace(" ", "-") for o in s["objects"]))
    check("draw: the measurement as taken at intake carries its unit; the sealed set keeps each work's own record for the copy check",
          all(o["dimensions"] == "H. 65 ; L. 54,5 cm" for o in s["objects"]) and with_unit("H. 12 cm ; L. 3") == "H. 12 cm ; L. 3" and with_unit("") == ""
          and all(o["held_back"]["title"] == f"Titre {o['original']}" for o in s["objects"]))
    s3 = draw(by, 6, 2, 34, exclude={"P-POOL"}, name="x", photo_ok=lambda ref: ref not in {"PEI0", "GRA0"})
    check("draw: a work whose photograph is missing from the images container is passed over", not ({o["original"] for o in s3["objects"]} & {"PEI0", "GRA0"}) and len(s3["objects"]) == 14)
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        print_set(s)
    check("the printed draw names kinds and the new inventory numbers - never a work's title or its own reference",
          "Titre" not in buf.getvalue() and not any(o["original"] in buf.getvalue() for o in s["objects"]) and "MNAR 2026.40." in buf.getvalue())
    photo = _jpeg("Boilly Portrait de Mademoiselle Petit Palais")
    clean = strip_jpeg_metadata(photo)
    check("the photograph loses its EXIF, XMP, IPTC and comments - the title, maker and museum they carry - and keeps its image data, JFIF and colour profile",
          b"Boilly" not in clean and b"Petit Palais" not in clean and clean.startswith(b"\xff\xd8\xff\xe0") and b"ICC_PROFILE" in clean
          and clean.endswith(b"\x12\x34\xff\x00\x56\xff\xd9") and len(clean) < len(photo))
    try:
        strip_jpeg_metadata(b"\x89PNG...."); png_raises = False
    except ValueError:
        png_raises = True
    check("a file that is not a JPEG is never copied as it is (it is re-encoded, or refused)", png_raises)
    store = FakeContainer(evs)
    blobs = FakeBlobs({f"{r}/original.jpg": photo for r in by} | {f"{r}/thumb.jpg": photo for r in by})
    lines = []
    d = register_set(s, store, blobs, log=lines.append)
    regs = [e for e in store.created if e["type"] == "ObjectRegistered"]
    imps = [e for e in store.created if e["type"] == "MetadataImported"]
    check("register: three events per object in order (registered, imported, photograph attached), created never upserted, by the set-up's system actor - and no assistant asked",
          d == {"registered": 14, "already": 0, "failed": 0} and len(store.created) == 42 and [e["type"] for e in store.created[:3]] == ["ObjectRegistered", "MetadataImported", "MediaAttached"]
          and all(e["actor"] == ACTOR and e["id"] == f"{e['objectId']}:{e['seq']:04d}" for e in store.created) and not any(e["type"] == "AssistantsRequested" for e in store.created))
    check("register: the record is what arrives with an object - inventory number, measurements, photograph - no title, maker, date, text or source; a test object, never public (research-only scope), marked with its set, half and pair",
          all(set(e["payload"]["record"]) == {"inventory", "dimensions", "has_image", "museum_name", "register_entry"} for e in imps)
          and all(e["payload"]["scope"] == "RESEARCH-ONLY" and e["payload"]["source_record"] is None for e in imps)
          and all(e["payload"]["isSynthetic"] and e["payload"]["m1"]["set"] == "M1-intake-2026-10-16" and e["payload"]["m1"]["half"] in ("manual", "assisted") for e in regs))
    check("register: each photograph (and thumbnail) copied under the test object's own name, its metadata stripped",
          all(f"{o['ref']}/original.jpg" in blobs.written and f"{o['ref']}/thumb.jpg" in blobs.written and b"Boilly" not in blobs.written[f"{o['ref']}/original.jpg"] for o in s["objects"]))
    n_before = len(store.created)
    d2 = register_set(s, store, blobs, log=lines.append)
    check("register twice: nothing written the second time", d2["already"] == 14 and len(store.created) == n_before)
    calls = []
    def fake_runner(ref, env):
        calls.append((ref, dict(env)))
        store.create_item({"id": f"{ref}:0004", "objectId": ref, "seq": 4, "type": "MetadataProposed", "ts": "t", "actor": {"type": "agent", "id": "folio"},
                           "payload": {"archive_entry": True, "proposal": {"title_display": {"value": None, "gap": True}, "author_display": {"value": None, "gap": True},
                                                    "technique": {"value": "huile sur toile"}, "dimensions": {"value": "H. 65 ; L. 54,5 cm"},
                                                    "description": {"value": "Une fillette debout."}, "keywords": {"value": ["portrait", "jeune fille", "capeline"]}}}})
        return 0, "  Folio saw: a girl\n  Folio tools: 1 held-back record(s) left out of the national-catalogue search (M1 test)\nevent written: x", 12.5
    base = {"PATH": "x", "FOLIO_AGENT_NAME": "Folio", "FOLIO_AGENT_ID": "asst_1", "FOLIO_WITHHOLD": "stale"}
    rows = propose_set(s, store, runner=fake_runner, base_env=base, log=lines.append)
    assisted = {o["ref"] for o in s["objects"] if o["half"] == "assisted"}
    env0 = calls[0][1] if calls else {}
    check("propose: Folio runs on the assisted half only (spare included), never on a by-hand object",
          {c[0] for c in calls} == assisted and len(calls) == 7 and all(r["status"] == "proposed" for r in rows))
    check("propose: the photograph read; every work's own records (14) and the set's own test objects (14) held back; the direct route (the agent's name and id removed)",
          env0.get("FOLIO_READ_IMAGES") == "1" and env0.get("FOLIO_WITHHOLD") == ",".join(sorted(chosen | {o["ref"] for o in s["objects"]}))
          and "FOLIO_AGENT_NAME" not in env0 and "FOLIO_AGENT_ID" not in env0
          and env0.get("PYTHONIOENCODING") == "utf-8")
    check("propose: Folio's own seconds, the photograph read, the hold-back firing and the bar fields proposed are reported for each object",
          all(r["seconds"] == 12.5 and r["photograph"] and r["held_back"] == 1 and r["fields"] == ["technique", "dimensions", "description", "keywords"] and r["copy"] == []
              and r["archive"] for r in rows))
    calls.clear()
    rows2 = propose_set(s, store, runner=fake_runner, base_env=base, log=lines.append)
    check("propose twice: an object that already has its proposal is not proposed again", calls == [] and all(r["status"] == "proposal already there" for r in rows2))
    by2 = by_object(store.items)
    srows, ready = status_rows(s, by2)
    check("status: 7 by hand with no proposal and 7 with Folio's proposal waiting - ready", ready == {"manual": 7, "assisted": 7} and all(r["state"] == "ready" for r in srows))
    m_ref = next(o["ref"] for o in s["objects"] if o["half"] == "manual")
    by2[m_ref] = by2[m_ref] + [{"objectId": m_ref, "seq": 9, "type": "RecordValidated", "actor": person, "payload": {}}]
    check("status: a by-hand object already validated is no longer ready (it was used)", status_rows(s, by2)[1]["manual"] == 6)
    held = {"title": "Portrait de Mademoiselle Athénaïs d'Albenas", "description": "Ce gracieux portrait fixe les traits de la fille de Jean-Joseph d'Albenas, officier au régiment de Touraine"}
    check("copy check: the same title, or eight words in a row from the held-back record, is flagged; an honest record is not",
          copy_flags({"title": "portrait de mademoiselle athenais d albenas"}, held) == ["same title as the held-back record"]
          and copy_flags({"title": "Tableau : portrait de fillette", "description": "ce gracieux portrait fixe les traits de la fille de Jean-Joseph"}, held) == ["8 words in a row from the held-back record"]
          and copy_flags({"title": "Tableau : portrait de fillette en pied", "description": "Fillette debout en robe blanche, tenant une capeline."}, held) == [])
    # ---------------------------------------------------------------- v1.1: the inputs switch and the archive entry
    o1 = s["objects"][0]; e1 = o1["archive"]
    check("v1.1 (b) is the default: the set and every test object say so; the archive entry is in the record, never as its catalogue fields",
          s["inputs"] == "archive" and all(e["payload"]["m1"]["inputs"] == "archive" for e in regs)
          and all(not ({"title", "author", "date", "technique", "description", "keywords"} & set(e["payload"]["record"])) for e in imps)
          and all(e["payload"]["record"]["register_entry"] == next(o["archive"] for o in s["objects"] if o["ref"] == e["objectId"]) for e in imps))
    check("v1.1 the archive entry is the register line: this museum's number, the designation (kind : title), materials and techniques, measurements, author and date as registered, the mode and date of acquisition",
          [k for k, _h in REGISTER_HEADINGS if k in e1] == [k for k, _h in REGISTER_HEADINGS] and e1["inventory"] == o1["inventory"]
          and e1["designation"] == f"tableau : Titre {o1['original']}" and e1["technique"] == "huile sur toile" and e1["dimensions"] == "H. 65 ; L. 54,5"
          and e1["author"] == "BOILLY Louis Léopold (1761-1845)" and e1["date"] == "En 1807" and e1["acquisition_mode"] == "achat en vente publique" and e1["acquisition_date"] == "1999")
    leak = json.dumps([o["archive"] for o in s["objects"]], ensure_ascii=False)
    check("v1.1 never in the entry: the description, subject, inscription, history, former owners, school or period indexing, the holder or depositor, the seller, the work's own inventory number",
          not any(x in leak for x in ("fillette debout", "portrait (jeune", "signé et daté", "Tajan", "collection X", "France", "1er quart", "Petit Palais", "propriété", "PDUT-")))
    carried = obj("CAR0", "peinture", extra=[{"type": "RecordValidated", "actor": {"type": "system", "id": "migration"},
                                             "payload": {"decision": "carried_over", "record_after": {"title": "TITRE NORMALISÉ", "technique": "autre", "dimensions": "x"}}}])
    check("v1.1 the entry comes from the record AS IMPORTED (register-type fields), never from a later validation",
          register_entry(imported_record(carried), "MNAR 2026.40.99")["designation"] == "tableau : Titre CAR0" and register_entry(imported_record(carried), "MNAR 2026.40.99")["technique"] == "huile sur toile")
    check("v1.1 the mode of acquisition is the legal status's mode clause only - owner, museum and names left out",
          [acquisition_mode(x) for x in ("propriété de l'Etat ; achat ; Paris, musée du Louvre",
                                          "propriété de l'Institut de France ; legs ; Chantilly ; musée Condé ; interdiction de prêt et de dépôt",
                                          "dépôt de l'Etat ; Toulouse, musée des Augustins", "propriété de la commune ; don manuel de Mme X ; Toulouse",
                                          "propriété de la Ville de Paris ; achat par préemption en vente publique", "propriété de la commune ; Paris, Petit Palais", "")]
          == ["achat", "legs", "dépôt", "don", "achat par préemption", None, None])
    sa = draw(by, 6, 2, 34, exclude={"P-POOL"}, name="M1-intake-2026-10-16-a", inputs="photo")
    store_a = FakeContainer(evs); blobs_a = FakeBlobs({f"{r}/original.jpg": photo for r in by})
    with contextlib.redirect_stdout(io.StringIO()):
        register_set(sa, store_a, blobs_a, log=lambda *x: None)
    imps_a = [e for e in store_a.created if e["type"] == "MetadataImported"]
    check("v1.1 (a) --inputs photo: no archive entry anywhere - the record is inventory number, measurements, photograph; the marker says photo",
          sa["inputs"] == "photo" and all(o["archive"] == {} for o in sa["objects"]) and all(set(e["payload"]["record"]) == {"inventory", "dimensions", "has_image", "museum_name"} for e in imps_a)
          and all(e["payload"]["m1"]["inputs"] == "photo" for e in store_a.created if e["type"] == "ObjectRegistered"))
    held_b = {"title": "Portrait de Mademoiselle Athénaïs d'Albenas", "description": "Ce gracieux portrait fixe les traits de la fille de Jean-Joseph d'Albenas, officier au régiment de Touraine"}
    given_b = {"designation": "tableau : Portrait de Mademoiselle Athénaïs d'Albenas", "author": "Boilly Louis Léopold (1761-1845)"}
    check("v1.1 copy check: what the archive entry gives (the registered designation) is a source, never a flag; the held-back description still is",
          copy_flags({"title": "Portrait de Mademoiselle Athénaïs d'Albenas"}, held_b, given_b) == []
          and copy_flags({"title": "x", "description": "portrait de mademoiselle athenais d albenas debout dans un paysage"}, dict(held_b, description="tout autre texte"), given_b) == []
          and copy_flags({"title": "Portrait de Mademoiselle Athénaïs d'Albenas"}, held_b, {}) == ["same title as the held-back record"]
          and copy_flags({"description": "ce gracieux portrait fixe les traits de la fille de Jean-Joseph"}, held_b, given_b) == ["8 words in a row from the held-back record"])
    buf2 = io.StringIO()
    with contextlib.redirect_stdout(buf2):
        print_set(s)
    check("v1.1 the printed draw says the inputs and how complete the entries are, by heading - never a value",
          "inputs: (b)" in buf2.getvalue() and "Désignation 14/14" in buf2.getvalue() and "Titre" not in buf2.getvalue() and "Boilly" not in buf2.getvalue().replace("BOILLY", "Boilly") )
    d = tempfile.mkdtemp()
    global SESSIONS
    keep = SESSIONS; SESSIONS = d
    try:
        json.dump(s, open(os.path.join(d, "M1-intake-2026-10-16.json"), "w", encoding="utf-8"))
        check("a bare set name finds eval/sessions; set B never reuses set A's works",
              in_sessions("M1-intake-2026-10-16.json") == os.path.join(d, "M1-intake-2026-10-16.json") and used_originals(d) == chosen
              and not ({o["original"] for o in draw(by, 3, 0, 7, exclude=used_originals(d) | {"P-POOL"}, name="B")["objects"]} & chosen))
    finally:
        SESSIONS = keep
    # ---------------------------------------------------------------- v1.2: the assisted-only draw (Alex, 15 Oct 23:39: only the review is timed)
    sx = draw(by, 6, 2, 34, exclude={"P-POOL"}, name="M1-intake-2026-10-16", assisted_only=True)
    slots = sorted((o for o in sx["objects"] if not o["spare"]), key=lambda o: o["pair"])
    check("v1.2 plan --assisted-only: 6 works in the collection's mix and 2 spares, all with Folio - 8 test objects, not 14; the set says so (and --n 4 is one painting, one drawing or print, one sculpture, one decorative art)",
          sx["design"] == "assisted-only" and len(sx["objects"]) == 8 and all(o["half"] == "assisted" for o in sx["objects"])
          and [o["group"] for o in slots] == ["peinture", "arts graphiques", "sculpture", "arts décoratifs", "archéologie et antiquités", "peinture"]
          and [o["pair"] for o in slots] == list(range(1, 7)) and sum(o["spare"] for o in sx["objects"]) == 2
          and len({o["original"] for o in sx["objects"]}) == 8 and not ({o["original"] for o in sx["objects"]} & set(bad))
          and sorted(int(o["inventory"].rsplit(".", 1)[1]) for o in sx["objects"]) == list(range(1, 9))
          and quotas(4) == {"peinture": 1, "arts graphiques": 1, "sculpture": 1, "arts décoratifs": 1, "archéologie et antiquités": 0})
    fingerprint = ";".join(f"{o['original']}:{o['half'][0]}{o['pair']}:{o['inventory'].rsplit('.', 1)[1]}" for o in s["objects"])
    check("v1.2 the paired draw is unchanged: the same works, halves, pairs and inventory numbers as v1.1 for seed 34; the set says paired",
          s["design"] == "paired" and fingerprint == PAIRED_V11_FINGERPRINT)
    store_x = FakeContainer(evs); blobs_x = FakeBlobs({f"{r}/original.jpg": photo for r in by})
    with contextlib.redirect_stdout(io.StringIO()):
        dx = register_set(sx, store_x, blobs_x, log=lambda *x: None)
    regs_x = [e for e in store_x.created if e["type"] == "ObjectRegistered"]
    bufx = io.StringIO()
    with contextlib.redirect_stdout(bufx):
        print_set(sx)
    check("v1.2 register (assisted only): 8 objects, 3 events each, every marker 'assisted' and 'assisted-only'; the printed draw says 'design: assisted only', by kind, never a work's title or reference",
          dx == {"registered": 8, "already": 0, "failed": 0} and len(store_x.created) == 24
          and all(e["payload"]["m1"]["half"] == "assisted" and e["payload"]["m1"]["design"] == "assisted-only" for e in regs_x)
          and all(e["payload"]["m1"]["design"] == "paired" for e in regs)
          and "design: assisted only" in bufx.getvalue() and "by hand " not in bufx.getvalue() and bufx.getvalue().count("with Folio MNAR 2026.40.") == 8
          and "Titre" not in bufx.getvalue() and not any(o["original"] in bufx.getvalue() for o in sx["objects"]))
    calls.clear(); lines.clear()
    def fake_runner_x(ref, env):
        calls.append((ref, dict(env)))
        store_x.create_item({"id": f"{ref}:0004", "objectId": ref, "seq": 4, "type": "MetadataProposed", "ts": "t", "actor": {"type": "agent", "id": "folio"},
                                "payload": {"archive_entry": True, "proposal": {"title_display": {"value": None, "gap": True}, "inscription": {"value": None, "gap": True},
                                                                               "technique": {"value": "huile sur toile"}, "dimensions": {"value": "H. 65 ; L. 54,5 cm"},
                                                                               "description": {"value": "Une fillette debout."}, "keywords": {"value": ["portrait", "jeune fille", "capeline"]}}}})
        return 0, "  Folio saw: a girl\n  Folio tools: 1 held-back record(s) left out of the national-catalogue search (M1 test)\nevent written: x", 12.5
    rows_x = propose_set(sx, store_x, runner=fake_runner_x, base_env=base, log=lines.append)
    fx = folio_seconds(sx, rows_x)
    fx2 = folio_seconds(sx, propose_set(sx, store_x, runner=fake_runner_x, base_env=base, log=lines.append), fx)
    check("v1.2 propose (assisted only): Folio on all 8; its own seconds kept per object for <set>-folio.json beside the set (shown beside the review time, never in it); Bar v2 counted of 11; a second run keeps them",
          len(calls) == 8 and folio_file(os.path.join("sessions", "M1-intake-2026-10-16.json")) == os.path.join("sessions", "M1-intake-2026-10-16-folio.json")
          and set(fx["objects"]) == {o["ref"] for o in sx["objects"]} and all(v["seconds"] == 12.5 and v["bar_v2_fields_of_11"] == 4 for v in fx["objects"].values())
          and fx2["objects"] == fx["objects"] and "never added" in fx["note"] and fx["design"] == "assisted-only"
          and sum("Bar v2 4 of 11" in x for x in lines) == 8)
    _rows_x, ready_x = status_rows(sx, by_object(store_x.items))
    ok_x, line_x = ready_for(sx, ready_x)
    ok_p, line_p = ready_for(s, {"manual": 0, "assisted": 8})
    check("v1.2 status (assisted only): 0 by hand and 8 with Folio's proposal waiting is ready, next 'pick --measure M1 --assisted-only'; a paired set without its by-hand half is not",
          ready_x == {"manual": 0, "assisted": 8} and ok_x and line_x == "python timed_sessions.py pick --measure M1 --assisted-only"
          and not ok_p and line_p.startswith("NOT READY - each half needs 6"))
    print(f"\n{ok} ok, {fail} failed")
    return 1 if fail else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("--n", type=int, default=6); p.add_argument("--spares", type=int, default=2)
    p.add_argument("--seed", type=int, default=34); p.add_argument("--set", default="", help="a letter for a second person's set (B)")
    p.add_argument("--force", action="store_true"); p.add_argument("--no-photo-check", action="store_true")
    p.add_argument("--inputs", choices=INPUTS, default="archive",
                   help="what arrives with each object: archive (b, default) = photograph, inventory number, measurements and the archive entry; photo (a) = without the entry")
    p.add_argument("--assisted-only", action="store_true",
                   help="v1.2: n works in the same mix + the spares, all with Folio (8 objects for n = 6); no by-hand half")
    for name in ("register", "propose", "status"):
        x = sub.add_parser(name); x.add_argument("set_file")
    sub.add_parser("selftest")
    a = ap.parse_args()
    return {"plan": plan, "register": register, "propose": propose, "status": status, "selftest": lambda _a: selftest()}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
