r"""licensing_report.py - new licensing revenue as the system shows it: enablement and tracking (M15) - v1.0, 16 Oct 2026

Alex, 15 Oct: "we can't guarantee income but we can show enablement and tracking". The brief's outcome "new licensing revenue" is a
commitment (decisions log, 15 Oct 22:39); this report shows it with the system's own numbers, READ-ONLY, in four parts:
  (a) licensable assets surfaced  [measured]  objects whose text AND photograph are both clear to license, by the Workbench board's own
      definition (main.py is_licensable over the board's real objects: BOARD_SETS["licensable"]) - the count, the share of the
      collection, and the count added per week, by the Paris date the second condition became true
  (b) licensing activity  [measured]  requests, assessments, licences issued (free / paid, by tier), declined, revoked, the fees at the
      museum's own rate card (fictional, labelled), the median time from request to licence - as the board's licensing tiles count them
  (c) revenue tracked  [measured]  invoices issued (n, net, VAT, total), payments received (n, amount), outstanding - from InvoiceIssued
      and PaymentReceived (Workbench v5.36); while there are none the report says so: not measured, never a zero
  (c2) loans and partnerships  [measured]  (v1.2, unit 42) the money the loan agreements record - fees, costs recovered, loans at no
      charge (LoanTermsRecorded) - and each partnership's income, once at its latest version, with its yearly figure (PartnershipRecorded;
      Workbench v5.40); while nothing is recorded the report says so - tracked, never a zero
  (d) potential at collection scale  [ESTIMATE - never income]  the measured share x 600,000 objects (the brief) x the national photo
      agency's published yield per image per year (measurement plan, M15, with its source), the arithmetic shown; and the payback per
      asset against M10's cost per record catalogued, read from the plan - said plainly while M10 is not measured.
      v1.1 (unit 19) - a SECOND line, labelled an estimate on an assumption: the works whose TEXT is public domain, if the museum
      licenses its OWN photography (it holds its photographers' rights), x 600,000 x the same yield. The first line stays the measured
      share (text AND photograph clear today).
  v1.2 (19 Oct 2026, unit 42) - a real-world figure. The licensable share is held down by photographs, not by rights: a real museum
      photographs its own works. So (a2) [measured] RIGHTS-READY: works the museum may license once it holds a cleared photograph
      (public domain, not a deposit), and those WAITING for a museum photograph, with the PHOTOGRAPH-NEXT list ranked by the signals the
      store holds (published; visitor questions; loan interest); and (d) THREE potential lines - the rights-ready share x the museum's
      PHOTOGRAPHED SHARE (today: an assumption until the museum supplies its figure, --photographed-share; a benchmark coverage; the
      whole collection) x 600,000 x the yield, given as a sourced range (low / base / high). Every figure is rounded DOWN, never up.
Test records (isSynthetic), the practical-information entries and the hidden-answer pool are left out of every figure. The report also
runs the Workbench's own read-model code (main.py's fold and BOARD_SETS, the slice its render test loads) over the same events and says
whether the board's figures agree. Nothing is written to the store; no requester or licensee name is printed or written.

On the dev box, from <repo>\eval:
  python licensing_report.py                   the report, from the event store (read-only: load_events.get_container(create=False))
  python licensing_report.py --json --md       also writes licensing-report-<date>.json and .md (the deck's appendix) in this folder
  python licensing_report.py --events-file F   offline, from an events file (.jsonl, .jsonl.gz or .json); a bare name is also looked
                                               for in data\backup (the nightly export of export_events.py)
  python licensing_report.py selftest          offline checks - no store, no network, nothing of the machine's
  python licensing_report.py --photographed-share 12%    v1.2: the museum's own photographed share (default 8 %, labelled an assumption)
  python licensing_report.py --visitor-events F          v1.2: the guide's AnswerServed events (cited works) from a file, as a signal
Other options: --open-licence FILE (default data\curated\images_open_licence.json) · --plan FILE (docs\measurement-plan.md) ·
  --rate-card FILE · --today YYYY-MM-DD (a Paris date) · --eur-per-usd RATE with --rate-date YYYY-MM-DD (only once M10 is measured in
  dollars: the plan keeps costs in dollars, and a euro figure states its rate and date)
"""
from __future__ import annotations
import argparse, contextlib, datetime, gzip, importlib.util, io, json, os, re, shutil, socket, statistics, sys, threading, time, unicodedata
from decimal import Decimal, ROUND_DOWN, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(HERE)
VERSION = "licensing-report-v1.3-2026-10-26"   # v1.3 (unit 70): request -> licence path by path, each a true median (statistics.median), as the board's two tiles (Workbench v5.42.10)
# v1.2 line kept: VERSION = "licensing-report-v1.2-2026-10-19"   # v1.2 (unit 42): rights-ready, the photograph-next list, three photographed-share lines, a sourced yield range; rounded down
# v1.1 line kept: VERSION = "licensing-report-v1.1-2026-10-16"   # v1.1 (unit 19): (d) gains a second line - the museum's own photography, an ESTIMATE on an assumption
# v1.0 line kept: VERSION = "licensing-report-v1.0-2026-10-16"
PLAN_FILE = os.path.join(REPO, "docs", "measurement-plan.md")
OPEN_LICENCE_FILE = os.path.join(REPO, "data", "curated", "images_open_licence.json")
RATE_CARD_FILE = os.path.join(REPO, "data", "fixtures", "licence-rate-card.json")
WORKBENCH_MAIN = os.path.join(REPO, "src", "workbench", "app", "main.py")
BACKUP_DIR = os.path.join(REPO, "data", "backup")
PAGES_MARK = "# ----------------------------------------------------------------------------- pages"   # main.py: the end of the read model
BRIEF_OBJECTS = 600000            # the brief: "A Paris-based national museum holds 600,000 objects"
CENT = Decimal("0.01")
# measurement plan M15 (2 Oct): "the Rmn-Grand Palais photo agency ... reported EUR 3.5 M revenue in 2022 (+24 % on 2021) on a catalogue of
# ~1.5 million digitised images (Rapport d'activité 2022, p. 97)". The plan is read first; these figures are the check and the fallback.
REF_YIELD = {"revenue_eur": Decimal("3500000"), "images": Decimal("1500000"), "year": "2022", "page": "97",
             "agency": "the Rmn-Grand Palais photo agency"}
OPEN_WORDS = ("cc0", "cc by", "cc-by", "licence ouverte", "open licence", "domaine public", "public domain")   # main.py photograph_open
# v1.2 (unit 42): the museum's photographed share. Until the museum supplies it, the brief's "only 8% digitised with rich metadata" stands
# in for it - an ASSUMPTION, labelled so wherever it is printed.
DEFAULT_PHOTOGRAPHED = Decimal("0.08")
PHOTOGRAPHED_DEFAULT_LABEL = "assumption: the museum supplies its figure (the brief's 8 % digitised with rich metadata stands in)"
# a benchmark coverage: Paris Musées publishes 413,302 works online of collections of about a million (docs/revenue-scenarios v2 sources)
BENCHMARK_COVERAGE = {"share": Decimal("413302") / Decimal("1000000"), "who": "Paris Musées",
                      "basis": "413,302 works online of collections of about 1,000,000 (Paris Musées collections portal)"}
# the yield as a RANGE, EUR per image per year: the base is the plan's M15 (the Rmn-Grand Palais photo agency); low and high are the
# published benchmarks of docs/revenue-scenarios-2026-10-19.md v2 ("The yield, researched"). None = [not found], never a guess.
YIELD_LOW = {"eur": Decimal("3400000") / Decimal("1600000") * Decimal("0.5"), "exact": "3,400,000 ÷ 1,600,000 × 50 %",
             "source": ("GrandPalaisRmn Photo: €3.4 M revenue in 2023 on more than 1.6 million images (Rapport annuel 2023, p. 82), "
                        "× the 50 % share the agency pays the museums (Assemblée nationale, question 58094, JO 20 Jan 2015, p. 365)")}
YIELD_BASE = {"eur": Decimal("181000") / Decimal("125000"), "exact": "181,000 ÷ 125,000",
              "source": ("the Rijksmuseum: €181,000 image revenue in 2012 on 125,000 works online (Pekel, Democratising the Rijksmuseum, "
                         "Europeana Foundation, 2014, pp. 5 and 12) - the closest single national fine-arts museum")}
YIELD_HIGH = None   # the plan's M15 (the Rmn-Grand Palais photo agency, 2022) - read from the plan, REF_YIELD as the fallback
LICENCE_EVENTS = ("LicenceRequested", "LicenceAssessed", "LicenceIssued", "LicenceDeclined", "LicenceRevoked")
INVOICE_EVENTS = ("InvoiceIssued", "PaymentReceived")
LOAN_EVENTS = ("LoanRequested", "LoanAgreed", "LoanDeclined", "LoanTermsRecorded", "PartnershipRecorded")   # v1.2 (unit 42): the loan register and its money
WAIT_TIERS = ("RATE_CARD", "NEEDS_DEPOSITOR", "NEEDS_CONSENT", "NOT_LICENSABLE")                               # main.py licence_requests
TIERS = ("OPEN_ACCESS", "RATE_CARD", "REFERRED", "NEEDS_DEPOSITOR", "NEEDS_CONSENT", "NOT_LICENSABLE")
TIER_WORDS = {"OPEN_ACCESS": "open access", "RATE_CARD": "rate card", "REFERRED": "referred to the rights holder",
              "NEEDS_DEPOSITOR": "referred to the owner", "NEEDS_CONSENT": "blocked until consent", "NOT_LICENSABLE": "not licensable"}
EMPTY_CELLS = ("", "—", "–", "-", "n/a", "na", "none")


# ----------------------------------------------------------------------------- time, money
def utc(ts) -> datetime.datetime | None:
    if not ts:
        return None
    s = re.sub(r"(\.\d{6})\d+", r"\1", str(ts).strip().replace("Z", "+00:00"))
    try:
        d = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    return (d if d.tzinfo else d.replace(tzinfo=datetime.timezone.utc)).astimezone(datetime.timezone.utc)


def paris(d: datetime.datetime) -> datetime.datetime:
    """Paris wall time for a UTC moment: UTC+2 from the last Sunday of March to the last Sunday of October at 01:00 UTC, else UTC+1 (the EU
    rule, as Workbench v5.36's paris_date) - no time-zone database needed (a Windows box has none)."""
    def last_sunday(month):
        x = datetime.datetime(d.year, month, 31, 1, tzinfo=datetime.timezone.utc)
        return x - datetime.timedelta(days=(x.weekday() + 1) % 7)
    return d + datetime.timedelta(hours=2 if last_sunday(3) <= d < last_sunday(10) else 1)


def paris_today() -> str:
    return paris(datetime.datetime.now(datetime.timezone.utc)).date().isoformat()


def week_of(day: datetime.date) -> tuple[str, datetime.date]:
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}", day - datetime.timedelta(days=day.weekday())


def money(value) -> Decimal:
    """An amount to the cent (half up) from what an event holds ("60.00", 60.0, 60) - through str, so 0.1 stays 0.1 (Workbench v5.36's money)."""
    try:
        return Decimal(str(value if value not in (None, "") else "0")).quantize(CENT, rounding=ROUND_HALF_UP)
    except Exception:
        return Decimal("0.00")


def vat_of(net, rate_pct) -> Decimal:
    """VAT = the amount excluding VAT x the rate, to the cent, half up (the rate card's rounding rule; one line, one rate)."""
    return (money(net) * Decimal(str(rate_pct)) / Decimal(100)).quantize(CENT, rounding=ROUND_HALF_UP)


def eur(x, places: int = 2) -> str:
    return "€" + f"{Decimal(x).quantize(CENT if places == 2 else Decimal(1), rounding=ROUND_HALF_UP):,}"


def whole(x) -> str:
    return f"{int(Decimal(x).quantize(Decimal(1), rounding=ROUND_HALF_UP)):,}"


def about(x) -> Decimal:
    x = Decimal(x)
    step = Decimal(1000) if x >= 10000 else Decimal(100) if x >= 1000 else Decimal(10) if x >= 100 else Decimal(1)
    return (x / step).quantize(Decimal(1), rounding=ROUND_DOWN) * step          # v1.2: rounded down, never up


def pct(x, places: int = 1) -> str:
    return f"{(Decimal(x) * 100).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)} %"


def tally(tiers) -> dict:
    """Counts by tier, in the order licensing.py lists the tiers (an unknown tier after them)."""
    out: dict = {}
    for t in tiers:
        out[t or "?"] = out.get(t or "?", 0) + 1
    return {t: out[t] for t in sorted(out, key=lambda t: (TIERS.index(t) if t in TIERS else len(TIERS), t))}


def median_hours(xs):
    """v1.3 (unit 70): the true median of a path's hours (statistics.median), to 0.1 - what the board's time tiles show, each over its own
    licences (Workbench v5.42.10). None when the path has no licence. Before v1.3 this was the board's pct(.., 0.5), the value at rank
    round((n-1)/2): with two licences, the lower one."""
    if not xs:
        return None
    return round(statistics.median(xs), 1)


def _when(ts):
    return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def hours_txt(h) -> str:
    if h is None:
        return "—"
    return f"{h:.1f} h" + (f" ({h / 24:.1f} days)" if h >= 48 else "")


# ----------------------------------------------------------------------------- reading
def read_events_file(path: str) -> list[dict]:
    """Events from a file: JSON Lines (the nightly export, .jsonl.gz or .jsonl), a JSON list, or {"events": [...]}."""
    opener = gzip.open if path.lower().endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8-sig") as f:
        text = f.read()
    s = text.strip()
    if s.startswith("[") or s.startswith("{"):
        try:
            data = json.loads(s)
        except ValueError:
            data = None
        if isinstance(data, list):
            return [e for e in data if isinstance(e, dict)]
        if isinstance(data, dict):
            return [e for e in data.get("events") or [] if isinstance(e, dict)] if "events" in data else [data]
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def find_events_file(name: str) -> str:
    if os.path.exists(name):
        return name
    there = os.path.join(BACKUP_DIR, os.path.basename(name))
    if os.path.exists(there):
        return there
    raise FileNotFoundError(f"{name} (looked here and in data\\backup)")


def read_store(get_container) -> list[dict]:
    """Every event, read-only: the container is opened with create=False and asked one SELECT; Cosmos DB's own fields are dropped."""
    c = get_container(create=False)
    return [{k: v for k, v in e.items() if not k.startswith("_")} for e in c.query_items("SELECT * FROM c", enable_cross_partition_query=True)]


def store_events() -> list[dict]:
    sys.path.insert(0, os.path.join(REPO, "data"))
    from load_events import get_container
    return read_store(get_container)


def read_open_list(path: str) -> dict:
    """The open-licence photograph list as main.py open_licence_refs reads it, and the file's own build time ("built")."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {"refs": set(), "built": None, "status": "not found", "path": path}
    except (OSError, ValueError) as ex:
        return {"refs": set(), "built": None, "status": f"unreadable ({type(ex).__name__})", "path": path}
    items = (data.get("objects") or data.get("refs") or list(data.keys())) if isinstance(data, dict) else data
    refs = set()
    for it in items or []:
        r = it if isinstance(it, str) else (it.get("ref") or it.get("objectId") or it.get("id")) if isinstance(it, dict) else None
        if r:
            refs.add(str(r))
    built = utc(data.get("built")) if isinstance(data, dict) else None
    return {"refs": refs, "built": built, "status": "ok", "path": path}


def read_rate_card(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def card_fee(card: dict, use, fmt, territory, months) -> Decimal | None:
    """src/agents/licensing.price, as written: base by use x format (print when the format is missing), x territory, x term."""
    try:
        tiers = card["tiers"]
        base = tiers.get(use, {}).get(fmt)
        if base is None:
            base = tiers.get(use, {}).get("print", 0.0)
        terr = card["territory_factor"].get(territory, 1.0)
        m = int(months or 0) or card["default_duration_months"]
        term = 1.0 if m <= card["default_duration_months"] else card["long_term_factor"]
        return money(round(float(base) * terr * term, 2))
    except Exception:
        return None


# ----------------------------------------------------------------------------- the measurement plan: M10 and the yield
def _cells(line: str) -> list[str]:
    return [c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]


def _plain(cell: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[*_`]", "", cell or "")).strip()


def m10_cost(cell: str) -> dict:
    """M10's Measured cell -> {measured, amount, currency, text}: a dollar or euro amount per record, or not measured ('—')."""
    c = _plain(cell)
    if c.lower() in EMPTY_CELLS:
        return {"measured": False, "amount": None, "currency": None, "text": c or "—"}
    pats = (r"(\$|€|USD|EUR)\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:/|per|a|an)\s*(?:record|object)",
            r"([0-9]+(?:[.,][0-9]+)?)\s*(\$|€|USD|EUR)\s*(?:/|per|a|an)\s*(?:record|object)")
    for i, p in enumerate(pats):
        m = re.search(p, c, re.I)
        if m:
            sym, amt = (m.group(1), m.group(2)) if i == 0 else (m.group(2), m.group(1))
            cur = "USD" if sym.upper() in ("$", "USD") else "EUR"
            return {"measured": True, "amount": Decimal(amt.replace(",", ".")), "currency": cur, "text": c}
    return {"measured": None, "amount": None, "currency": None, "text": c}


def read_plan(text: str | None, path: str = "") -> dict:
    """M10's Measured cell, M10's scheduled run (section 2) and the M15 yield with its source, from the plan's own words."""
    out = {"path": path, "found": text is not None, "m10": {"measured": False, "amount": None, "currency": None, "text": None, "found": False},
           "m10_when": None, "yield": None}
    if text is None:
        return out
    lines = text.splitlines()
    head = next((_cells(l) for l in lines if l.strip().startswith("| # |") and "Measured" in l), None)
    col = next((i for i, c in enumerate(head or []) if _plain(c).lower() == "measured"), None)
    for l in lines:
        cells = _cells(l) if l.strip().startswith("|") else []
        if cells and _plain(cells[0]) == "M10" and col is not None and len(cells) > col:
            out["m10"] = {**m10_cost(cells[col]), "found": True}
        elif cells and len(cells) > 1 and re.match(r"M10\b", _plain(cells[1])) and out["m10_when"] is None:
            out["m10_when"] = _plain(cells[0])
        elif cells and _plain(cells[0]) == "M15":
            row = " ".join(cells)
            rev = re.search(r"€\s*([0-9]+(?:\.[0-9]+)?)\s*M\b[^|]{0,40}?revenue in (\d{4})", row)
            img = re.search(r"~?\s*([0-9]+(?:\.[0-9]+)?)\s*million (?:digitised )?images", row)
            src = re.search(r"Rapport d[’']activit[ée] (\d{4}),?\s*p\.\s*(\d+)", row)
            if rev and img and src:
                out["yield"] = {"revenue_eur": Decimal(rev.group(1)) * 1000000, "images": Decimal(img.group(1)) * 1000000,
                                "year": rev.group(2), "page": src.group(2),
                                "agency": "the Rmn-Grand Palais photo agency" if "Grand Palais" in row else "the national photo agency"}
    return out


# ----------------------------------------------------------------------------- the board's own reading, replicated
def by_object(events) -> dict:
    out: dict = {}
    for e in events:
        if isinstance(e, dict) and e.get("objectId") is not None:
            out.setdefault(str(e["objectId"]), []).append(e)
    for evs in out.values():
        evs.sort(key=lambda e: int(e.get("seq") or 0))
    return out


def apply(rec: dict, e: dict) -> None:
    """One event into the record - the lines of main.py fold() that the board's licensing and revenue figures read."""
    t, p = e.get("type"), e.get("payload", {}) or {}
    flat = lambda: {"type": t, "seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), **p}
    if t == "ObjectRegistered":
        rec.update({"isSynthetic": p.get("isSynthetic"), "record_type": p.get("record_type") or "object", "isDiscovery": bool(p.get("isDiscovery"))})
    elif t == "MetadataImported":
        rec.update({"record": p.get("record") or {}, "status": "IMPORTED"})
    elif t == "MetadataProposed":
        if rec.get("status") not in ("VALIDATED", "PUBLISHED", "WITHDRAWN"):
            rec["status"] = "PROPOSED"
    elif t == "RecordValidated":
        rec["status"] = "PUBLISHED" if rec.get("status") == "PUBLISHED" else "VALIDATED"
        if p.get("record_after"):
            rec["record"] = p.get("record_after")
    elif t == "RightsDetermined":
        rec["rights_decision"] = {**p, "seq": e.get("seq"), "ts": e.get("ts")}
    elif t in LICENCE_EVENTS:
        rec.setdefault("licence_events", []).append(flat())
    elif t in INVOICE_EVENTS:
        rec.setdefault("invoice_events", []).append(flat())
    elif t == "MediaAttached":
        if p.get("licence"):
            rec["photo_licence"] = p.get("licence")
        rec["has_photo"] = True                                          # v1.2: a photograph is attached (Workbench v5.40: its holder too)
        rec["photo_rights_holder"] = p.get("rights_holder") or None
    elif t in LOAN_EVENTS:                                               # v1.2: loan interest (a signal for the photograph-next list) and the money agreed
        rec.setdefault("loan_events", []).append(flat())
        if t == "LoanRequested":
            rec["loan_requests"] = int(rec.get("loan_requests") or 0) + 1
    elif t == "Published":
        rec["status"] = "PUBLISHED"
    elif t in ("RightsRevoked", "Unpublished", "Withdrawn"):
        rec["status"] = "WITHDRAWN"
    elif t == "ObjectStatusChanged":
        if (p.get("collection_status") or "IN_COLLECTION") != "IN_COLLECTION" and rec.get("status") == "PUBLISHED" and not p.get("keep_public"):
            rec["status"] = "WITHDRAWN"


def fold_object(ref: str, evs: list[dict]) -> dict:
    rec = {"objectId": ref, "status": "REGISTERED"}
    for e in evs:
        apply(rec, e)
    return rec


def is_info(rec: dict) -> bool:
    return (rec.get("record_type") or (rec.get("record") or {}).get("record_type")) == "info"


def photograph_open(rec: dict, open_refs) -> bool:
    """main.py photograph_open: on the open-licence list; or the museum's own photograph cleared; or a photograph licence naming an open one."""
    if rec["objectId"] in open_refs:
        return True
    rd = rec.get("rights_decision") or {}
    if rd.get("media_licence_code") == "MEDIA_SEPARATE" and rd.get("media_cleared"):
        return True
    lic = str(((rec.get("intake") or {}).get("photo") or {}).get("licence") or rec.get("photo_licence") or "").lower()
    return any(k in lic for k in OPEN_WORDS)


def rights_ready(rec: dict) -> bool:
    """v1.2 - main.py rights_ready (Workbench v5.40): the museum may license the work once it holds a cleared photograph of it - the rights
    decision in force is public domain and the work is not a deposit (a paid licence on a deposit is the owner's)."""
    rd = rec.get("rights_decision") or {}
    return rd.get("rights_status") == "PUBLIC_DOMAIN" and not (rd.get("basis") or {}).get("deposit")


def parse_share(text) -> Decimal:
    """v1.2 - the museum's photographed share: "0.12", "12" or "12%" -> 0.12; it must lie between 0 and 1 (0 and 100 %)."""
    t = str(text).strip().replace(",", ".")
    if t.endswith("%"):
        v = Decimal(t[:-1].strip()) / 100
    else:
        v = Decimal(t)
        if v > 1:                                                         # "12" means 12 %
            v = v / 100
    if not (0 <= v <= 1):
        raise ValueError(f"{text!r} is not a share between 0 and 100 %")
    return v


def read_visitor(path: str | None, store: bool = False) -> dict:
    """v1.2 - the guide's citations: from a file of its events, or (in store mode) the visitor-events container where a deployment keeps
    them (the production templates' container; the demonstration logs them to Log Analytics instead). Read-only; never an error."""
    if path:
        try:
            return {"status": f"read from {os.path.basename(path)}", "cited": citations(read_events_file(find_events_file(path)))}
        except Exception as ex:
            return {"status": f"not read ({type(ex).__name__}: {str(ex)[:80]})", "cited": {}}
    if not store:
        return {"status": "not read (no visitor events given)", "cited": {}}
    try:
        sys.path.insert(0, os.path.join(REPO, "data"))
        import load_events as le
        from azure.cosmos import CosmosClient
        c = (CosmosClient(le.ENDPOINT, credential=le.credential()).get_database_client(le.DATABASE)
             .get_container_client(os.environ.get("VISITOR_EVENTS_CONTAINER", "visitor-events")))
        rows = list(c.query_items("SELECT c.type, c.payload FROM c WHERE c.type = 'AnswerServed'", enable_cross_partition_query=True))
        return {"status": "read from the visitor-events container", "cited": citations(rows)}
    except Exception as ex:
        return {"status": f"not read (no visitor-events container here: {type(ex).__name__}; the guide logs its events to Log Analytics)", "cited": {}}


def citations(events) -> dict:
    """v1.2 - how often the guide cited each work: AnswerServed events (payload.cited) in the store, or read from the visitor events."""
    out: dict = {}
    for e in events or []:
        if isinstance(e, dict) and e.get("type") == "AnswerServed":
            for ref in ((e.get("payload") or {}).get("cited") or []):
                out[str(ref)] = out.get(str(ref), 0) + 1
    return out


def down(x) -> Decimal:
    """v1.2 - a figure rounded DOWN to the euro (or the object): never rounded up."""
    return Decimal(x).quantize(Decimal(1), rounding=ROUND_DOWN)


def eur_down(x) -> str:
    return "€" + f"{int(down(x)):,}"


# ----------------------------------------------------------------------------- v1.2: the money on loans - main.py v5.40, replicated
def partnerships_of(recs) -> dict:
    """main.py partnerships_index(): each partnership at its highest version (then the later record time), whatever the copies - its income once."""
    best: dict = {}
    for r in recs:
        for e in (r or {}).get("loan_events") or []:
            if e.get("type") != "PartnershipRecorded" or not e.get("partnership_id"):
                continue
            pid, key = str(e["partnership_id"]), (int(e.get("version") or 0), str(e.get("recorded_at") or e.get("ts") or ""))
            if pid not in best or key > best[pid][0]:
                best[pid] = (key, e)
    return {pid: e for pid, (_, e) in best.items()}


def loans_of(rec: dict) -> list[dict]:
    """main.py loan_requests(), the keys the money reads: each request, whether a person agreed it, its latest terms and its partnership (agreed only)."""
    evs = rec.get("loan_events") or []
    decided = {int(e.get("request_seq") or 0): e for e in evs if e["type"] in ("LoanAgreed", "LoanDeclined")}
    terms: dict = {}
    for e in evs:
        if e["type"] == "LoanTermsRecorded":
            k = int(e.get("request_seq") or 0)
            if k not in terms or int(e.get("seq") or 0) > int(terms[k].get("seq") or 0):
                terms[k] = e
    member = {(str(x.get("ref")), int(x.get("request_seq") or 0)): p for p in partnerships_of([rec]).values() for x in (p.get("members") or [])}
    out = []
    for e in evs:
        if e["type"] != "LoanRequested":
            continue
        seq = int(e.get("seq") or 0)
        agreed = (decided.get(seq) or {}).get("type") == "LoanAgreed"
        out.append({"seq": seq, "borrower": e.get("borrower"), "agreed": agreed, "terms": terms.get(seq) if agreed else None,
                    "partnership": member.get((str(rec.get("objectId")), seq)) if agreed else None})
    return out


def _plus_years(d, n: int):
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(year=d.year + n, day=28)


def period_years(p_from, p_to):
    """main.py period_years(): whole years, then the days left over the length of the year they fall in; None without two dates."""
    try:
        start, end = datetime.date.fromisoformat(str(p_from)), datetime.date.fromisoformat(str(p_to)) + datetime.timedelta(days=1)
    except (TypeError, ValueError):
        return None
    if end <= start:
        return None
    n = 0
    while _plus_years(start, n + 1) <= end:
        n += 1
    rest_from, next_year = _plus_years(start, n), _plus_years(start, n + 1)
    return Decimal(n) + Decimal((end - rest_from).days) / Decimal((next_year - rest_from).days)


def per_year_eur(amount, p_from, p_to) -> str | None:
    """main.py per_year_eur(): the amount over the period's calendar years, rounded DOWN to the cent."""
    years = period_years(p_from, p_to)
    return f"{(money(amount) / years).quantize(CENT, rounding=ROUND_DOWN):.2f}" if years else None


def loans_money(real: list[dict]) -> dict:
    """(c2): the money the loan agreements record and each partnership's income (once), beside the licences. Recorded amounts only: while
    nothing is recorded every amount is None - the report says 'tracked', never a zero."""
    agreed = [(r, q) for r in real for q in loans_of(r) if q["agreed"]]
    withm = [(r, q) for r, q in agreed if q["terms"]]
    by_basis = lambda b: sum((money(q["terms"].get("amount_eur")) for _, q in withm if q["terms"].get("basis") == b), Decimal("0.00"))
    inp = [(r, q) for r, q in agreed if q["partnership"]]
    ptn: dict = {}
    for _, q in inp:
        ptn.setdefault(str(q["partnership"].get("partnership_id")), q["partnership"])
    rows = [{"partnership_id": pid, "version": int(p.get("version") or 0), "name": p.get("name") or "", "partner": p.get("partner") or "",
             "period_from": p.get("period_from"), "period_to": p.get("period_to"), "income_eur": f"{money(p.get('income_eur')):.2f}",
             "per_year_eur": per_year_eur(p.get("income_eur"), p.get("period_from"), p.get("period_to")), "loans": len(p.get("members") or []),
             "agreement_url": p.get("agreement_url")} for pid, p in sorted(ptn.items())]
    income = sum((money(x["income_eur"]) for x in rows), Decimal("0.00"))
    status = "measured" if (withm or rows) else ("no_terms" if agreed else "no_agreed_loans")
    return {"label": "measured" if status == "measured" else "tracked - nothing recorded yet", "status": status,
            "message": None if status == "measured" else (f"{len(agreed)} agreed loan(s), none with its terms recorded, and no partnership" if agreed else "no loan agreed yet"),
            "agreed": len(agreed), "terms_recorded": len(withm), "terms_missing": len(agreed) - len(withm),
            "no_charge": sum(1 for _, q in withm if q["terms"].get("basis") == "no-charge"),
            "fees_eur": f"{by_basis('fee'):.2f}" if withm else None, "cost_recovered_eur": f"{by_basis('cost-recovery'):.2f}" if withm else None,
            "partnerships": rows, "partnership_loans": len(inp), "partnership_income_eur": f"{income:.2f}" if rows else None,
            "partnership_per_year_eur": (f"{sum((money(x['per_year_eur']) for x in rows), Decimal('0.00')):.2f}" if rows and all(x["per_year_eur"] for x in rows) else None),
            "basis": "recorded amounts only, from the signed agreements (Workbench v5.40: LoanTermsRecorded, PartnershipRecorded); a partnership's income counts once, at its latest version"}


def is_licensable(rec: dict, open_refs) -> bool:
    """main.py is_licensable: the record text publishable (public domain) AND the photograph clear."""
    return (rec.get("rights_decision") or {}).get("rights_status") == "PUBLIC_DOMAIN" and photograph_open(rec, open_refs)


def universe(recs: dict) -> dict:
    """main.py board_universe: the collection is every object but the information entries and the hidden-answer pool; its real objects
    are those that are not test records."""
    infos = [r for r in recs.values() if is_info(r)]
    pool = [r for r in recs.values() if r.get("isDiscovery") and not is_info(r)]
    coll = [r for r in recs.values() if not is_info(r) and not r.get("isDiscovery")]
    return {"infos": infos, "pool": pool, "collection": coll, "real": [r for r in coll if not r.get("isSynthetic")],
            "test": [r for r in coll if r.get("isSynthetic")]}


def licensable_since(ref: str, evs: list[dict], open_refs, list_from) -> dict:
    """When the object last became licensable: its own events replayed in order, the board's rule after each one; the open-licence list
    (a file, not an event) counts from its build time. {since, ever, now, by_list}."""
    on_list = ref in open_refs
    active = on_list and list_from is None
    rec = {"objectId": ref}
    st = {"now": False, "since": None, "ever": False, "by_list": False}

    def step(at, by_list):
        x = is_licensable(rec, {ref} if active else ())
        if x and not st["now"]:
            st["since"], st["by_list"] = at, by_list
        if not x:
            st["since"], st["by_list"] = None, False
        st["ever"] = st["ever"] or x
        st["now"] = x

    for e in evs:
        at = utc(e.get("ts"))
        if on_list and not active and at is not None and at >= list_from:
            active = True
            step(list_from, True)
        if e.get("type") in ("RightsDetermined", "MediaAttached"):
            apply(rec, e)
        step(at, False)
    if on_list and not active:
        active = True
        step(list_from, True)
    return st


def licence_requests(rec: dict) -> list[dict]:
    """main.py licence_requests: each request with the assistant's assessment and the person's (or the assistant's) decision."""
    evs = rec.get("licence_events") or []
    assessed = {int(e.get("request_seq") or 0): e for e in evs if e["type"] == "LicenceAssessed"}
    decided = {int(e.get("request_seq") or 0): e for e in evs if e["type"] in ("LicenceIssued", "LicenceDeclined")}
    revoked = {e.get("licence_id") for e in evs if e["type"] == "LicenceRevoked"}
    out = []
    for e in evs:
        if e["type"] != "LicenceRequested":
            continue
        seq = int(e.get("seq") or 0); a = assessed.get(seq); d = decided.get(seq)
        out.append({"seq": seq, "ts": e.get("ts"), "use": e.get("use"), "format": e.get("format"), "territory": e.get("territory"),
                    "duration_months": e.get("duration_months"), "assessment": a, "decision": d, "revoked": bool(d and d.get("licence_id") in revoked),
                    "waits": bool(a) and not d and not a.get("issued_by_rule") and a.get("tier") in WAIT_TIERS and bool(a.get("needs_human"))})
    return out


def licence_rows(recs: list[dict]) -> list[dict]:
    """main.py _licence_rows: one row per request; issued or not, the hours from request to licence, the fee (to the cent)."""
    out = []
    for r in recs:
        for q in licence_requests(r):
            d = q["decision"]; issued = bool(d and d["type"] == "LicenceIssued"); hours = None
            if issued:
                try:
                    a, b = _when(q["ts"]), _when(d["ts"])
                    if b >= a:
                        hours = (b - a).total_seconds() / 3600
                except Exception:
                    pass
            out.append({"ref": r["objectId"], "q": q, "d": d, "issued": issued, "hours": hours, "fee": money(d.get("fee_eur")) if issued else None})
    return out


def invoices_of(rec: dict, today: str) -> list[dict]:
    """Workbench v5.36 invoices_of: each invoice with its payments, what is paid, the balance, the received share excluding VAT (paid x net /
    total) and its state: paid · overdue · part · due."""
    evs = rec.get("invoice_events") or []
    pays: dict = {}
    for e in evs:
        if e["type"] == "PaymentReceived":
            pays.setdefault(e.get("invoice_no"), []).append(e)
    out = []
    for e in evs:
        if e["type"] != "InvoiceIssued":
            continue
        net, vat, total = money(e.get("net")), money(e.get("vat")), money(e.get("total"))
        ps = sorted(pays.get(e.get("invoice_no"), []), key=lambda p: (str(p.get("date") or ""), int(p.get("seq") or 0)))
        paid = sum((money(p.get("amount")) for p in ps), Decimal("0.00"))
        balance = max(total - paid, Decimal("0.00"))
        received_net = (min(paid, total) * net / total).quantize(CENT, rounding=ROUND_HALF_UP) if total > 0 else Decimal("0.00")
        state = ("paid" if total > 0 and balance == 0 else "overdue" if str(e.get("due_date") or "9999-12-31") < today
                 else "part" if paid > 0 else "due")
        out.append({"no": e.get("invoice_no"), "seq": int(e.get("invoice_seq") or 0), "licence_id": e.get("licence_id"), "net": net, "vat": vat,
                    "total": total, "vat_rate": str(e.get("vat_rate") if e.get("vat_rate") is not None else ""), "currency": e.get("currency") or "EUR",
                    "vat_status": (e.get("vat_basis") or {}).get("status"), "due_date": e.get("due_date"), "paid": paid, "balance": balance,
                    "received_net": received_net, "state": state, "payments": len(ps)})
    return out


# ----------------------------------------------------------------------------- the report
def compute(events: list[dict], open_list: dict | None = None, plan: dict | None = None, card: dict | None = None,
            today: str | None = None, eur_per_usd=None, rate_date: str | None = None, source: dict | None = None,
            photographed=None, visitor: dict | None = None) -> dict:
    today = today or paris_today()
    open_list = open_list or {"refs": set(), "built": None, "status": "not given", "path": None}
    open_refs, list_from = open_list["refs"], open_list["built"]
    plan = plan or read_plan(None)
    objs = by_object(events)
    recs = {ref: fold_object(ref, evs) for ref, evs in objs.items()}
    U = universe(recs)
    real, test = U["real"], U["test"]
    notes = []
    R = {"report": "licensing-report", "version": VERSION, "today_paris": today,
         "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
         "source": {**(source or {"kind": "events"}), "events": len(events), "objects": len(recs)},
         "left_out": {"test_records": len(test), "information_entries": len(U["infos"]), "pool_objects": len(U["pool"]),
                      "test_record_events": sum(len(objs[r["objectId"]]) for r in test)},
         "open_licence_list": {"path": open_list.get("path"), "status": open_list["status"], "objects": len(open_refs),
                               "built": list_from.strftime("%Y-%m-%dT%H:%M:%SZ") if list_from else None}}

    # (a) licensable assets surfaced
    lic = sorted(r["objectId"] for r in real if is_licensable(r, open_refs))
    lic_set = set(lic)
    published = sorted(ref for ref in lic if recs[ref].get("status") == "PUBLISHED")
    pd_text = sum(1 for r in real if (r.get("rights_decision") or {}).get("rights_status") == "PUBLIC_DOMAIN")
    n_coll = len(real)
    share = (Decimal(len(lic)) / Decimal(n_coll)) if n_coll else None
    since, lost, by_list, undated, disagree = {}, [], [], [], []
    for r in real:
        ref = r["objectId"]
        st = licensable_since(ref, objs[ref], open_refs, list_from)
        if st["now"] != (ref in lic_set):
            disagree.append(ref)
        if ref in lic_set:
            if st["since"] is None:
                undated.append(ref)
            else:
                since[ref] = st["since"]
                if st["by_list"]:
                    by_list.append(ref)
        elif st["ever"]:
            lost.append(ref)
    weeks = []
    if since:
        added: dict = {}
        for ref, at in since.items():
            k, _ = week_of(paris(at).date())
            added[k] = added.get(k, 0) + 1
        first = min(paris(at).date() for at in since.values())
        last = max(datetime.date.fromisoformat(today), max(paris(at).date() for at in since.values()))
        day, total = week_of(first)[1], 0
        while day <= last:
            k, monday = week_of(day)
            total += added.get(k, 0)
            weeks.append({"week": k, "from": monday.isoformat(), "to": (monday + datetime.timedelta(days=6)).isoformat(),
                          "added": added.get(k, 0), "total": total})
            day += datetime.timedelta(days=7)
    if disagree:
        notes.append(f"{len(disagree)} object(s) where the replay's final state differs from the fold: {', '.join(disagree[:5])}")
    if open_list["status"] != "ok":
        notes.append(f"open-licence list {open_list['status']} ({open_list.get('path')}): the photograph test relies on the ledger alone "
                     f"(MediaAttached licences, cleared photographs) - the Workbench reads its own copy beside the app")
    elif list_from is None and open_refs:
        notes.append("the open-licence list carries no build time: its objects are dated by their other condition")
    R["a_licensable"] = {
        "label": "measured", "count": len(lic), "collection": n_coll,
        "share": None if share is None else f"{len(lic)}/{n_coll}", "share_pct": None if share is None else str((share * 100).quantize(CENT, rounding=ROUND_HALF_UP)),
        "published": len(published), "public_domain_text": pd_text, "weekly": weeks, "lost": len(lost), "lost_refs": sorted(lost),
        "dated_by_open_list": len(by_list), "undated": len(undated), "refs": lic,
        "definition": ("main.py is_licensable (Workbench board, BOARD_SETS['licensable']): the rights decision in force is PUBLIC_DOMAIN AND the "
                       "photograph is clear - the object is on the open-licence list, or its own photograph is cleared (MEDIA_SEPARATE + "
                       "media_cleared), or its photograph's licence names CC0, CC BY, Licence Ouverte or the public domain; over the "
                       "collection's real objects (no test records, information entries or pool)")}

    # (a2) v1.2 - rights-ready, waiting for a museum photograph, and the photograph-next list
    ready = [r for r in real if rights_ready(r)]
    waiting = [r for r in ready if r["objectId"] not in lic_set]
    pd_deposits = sum(1 for r in real if (r.get("rights_decision") or {}).get("rights_status") == "PUBLIC_DOMAIN" and not rights_ready(r))
    visitor = visitor or {"status": "not read", "cited": {}}
    cited = dict(citations(events)); [cited.__setitem__(k, cited.get(k, 0) + v) for k, v in (visitor.get("cited") or {}).items()]
    def signals(r):
        return {"published": r.get("status") == "PUBLISHED", "visitor_questions": cited.get(r["objectId"], 0), "loan_requests": int(r.get("loan_requests") or 0)}
    ranked = sorted(waiting, key=lambda r: (-int(signals(r)["published"]), -signals(r)["visitor_questions"], -signals(r)["loan_requests"], r["objectId"]))
    ready_share = (Decimal(len(ready)) / Decimal(n_coll)) if n_coll else None
    R["a2_rights_ready"] = {
        "label": "measured by the system", "rights_ready": len(ready), "collection": n_coll,
        "share": None if ready_share is None else f"{len(ready)}/{n_coll}",
        "share_pct": None if ready_share is None else str((ready_share * 100).quantize(CENT, rounding=ROUND_DOWN)),
        "licensable_now": len(lic), "waiting_for_photograph": len(waiting), "waiting_refs": sorted(r["objectId"] for r in waiting),
        "public_domain_deposits": pd_deposits, "with_a_photograph_not_cleared": sum(1 for r in waiting if r.get("has_photo")),
        "visitor_questions": {"status": visitor.get("status"), "cited_works": len(cited)},
        "photograph_next": [{"objectId": r["objectId"], "title": str((r.get("record") or {}).get("title") or "")[:80], **signals(r),
                             "has_photo": bool(r.get("has_photo")), "photo_rights_holder": r.get("photo_rights_holder")} for r in ranked],
        "definition": ("rights-ready = main.py rights_ready (Workbench v5.40): the rights decision in force is PUBLIC_DOMAIN and the work is not "
                       "a deposit; waiting = rights-ready and not licensable today (no cleared photograph). The photograph-next list ranks the "
                       "waiting works: published first, then the guide's citations, then loan requests, then the reference")}

    # (b) licensing activity
    rows = licence_rows(real)
    test_rows = licence_rows(test)
    assessed = [x for x in rows if x["q"]["assessment"]]
    issued = [x for x in rows if x["issued"]]
    free = [x for x in issued if x["fee"] == 0]
    paid = [x for x in issued if x["fee"] > 0]
    by_tier_assessed = tally(x["q"]["assessment"].get("tier") for x in assessed)
    by_tier_issued = tally(x["d"].get("tier") for x in issued)
    in_force = [x for x in issued if not x["q"]["revoked"]]
    fees = sum((x["fee"] for x in in_force), Decimal("0.00"))
    oa_h = [x["hours"] for x in rows if x["hours"] is not None and x["d"].get("issued_by_rule")]       # v1.3: issued by the assistant (open access)
    rc_h = [x["hours"] for x in rows if x["hours"] is not None and not x["d"].get("issued_by_rule")]   # v1.3: signed by a person (rate card)
    repriced = {"checked": 0, "agree": 0, "differ": []}
    if card:
        for x in paid:
            q = x["q"]
            fee = card_fee(card, q.get("use"), q.get("format"), q.get("territory"), q.get("duration_months"))
            if fee is None:
                continue
            repriced["checked"] += 1
            if fee == x["fee"]:
                repriced["agree"] += 1
            else:
                repriced["differ"].append({"licence_id": x["d"].get("licence_id"), "fee": f"{x['fee']:.2f}", "card": f"{fee:.2f}"})
    R["b_activity"] = {
        "label": "measured (fees at the museum's own rate card - fictional, labelled)",
        "requests": len(rows), "assessed": len(assessed), "not_assessed": len(rows) - len(assessed),
        "assessed_by_tier": by_tier_assessed,
        "issued": len(issued), "issued_free": len(free), "issued_paid": len(paid), "issued_by_tier": by_tier_issued,
        "issued_by_assistant": sum(1 for x in issued if x["d"].get("issued_by_rule")),
        "issued_by_person": sum(1 for x in issued if not x["d"].get("issued_by_rule")),
        "declined": sum(1 for x in rows if not x["issued"] and x["d"] and x["d"]["type"] == "LicenceDeclined"),
        "revoked": sum(1 for x in rows if x["q"]["revoked"]), "waiting_for_a_person": sum(1 for x in rows if x["q"]["waits"]),
        "fees_eur": f"{fees:.2f}", "fees_note": "excl. VAT, licences in force (a revoked licence is not counted), at the museum's rate card",
        "fees_repriced_at_rate_card": {"checked": repriced["checked"], "agree": repriced["agree"], "differ": repriced["differ"],
                                       "rate_card": (card or {}).get("version")},
        "hours_by_assistant": median_hours(oa_h), "n_by_assistant": len(oa_h),          # v1.3 (unit 70): path by path, as the board's two tiles
        "hours_by_person": median_hours(rc_h), "n_by_person": len(rc_h),
        "hours_method": "path by path - issued by the assistant, signed by a person - each the true median of its own licences (statistics.median, to 0.1 h), as the board's two tiles (Workbench v5.42.10); no figure over both paths",
        "test_record_requests_left_out": len(test_rows)}

    # (c) revenue tracked
    inv = [(r, i) for r in real for i in invoices_of(r, today)]
    pay_events = [e for r in real for e in (r.get("invoice_events") or []) if e["type"] == "PaymentReceived"]
    test_inv = sum(1 for r in test for e in (r.get("invoice_events") or []) if e["type"] == "InvoiceIssued")
    wb_versions = sorted({m.group(1) for e in events for m in [re.match(r"workbench (v[0-9.]+)", str(e.get("writtenBy") or ""))] if m},
                         key=lambda v: [int(x) for x in v[1:].split(".") if x.isdigit()])
    invoiced_ids = {i["licence_id"] for _, i in inv}
    no_invoice = [x for x in paid if not x["q"]["revoked"] and x["d"].get("licence_id") not in invoiced_ids]
    no_invoice_fees = sum((x["fee"] for x in no_invoice), Decimal("0.00"))
    all_seq = sorted(int((e.get("payload") or {}).get("invoice_seq") or 0) for e in events if e.get("type") == "InvoiceIssued")
    seen = set(all_seq)
    dups = sorted({s for s in all_seq if all_seq.count(s) > 1})
    gaps = [s for s in range(1, (max(all_seq) if all_seq else 0) + 1) if s not in seen]
    numbering = {"invoices_all": len(all_seq), "first": all_seq[0] if all_seq else None, "last": all_seq[-1] if all_seq else None,
                 "duplicates": dups, "gaps": gaps, "continuous": bool(all_seq) and not dups and not gaps and all_seq[0] == 1,
                 "on_test_records": test_inv}
    if not inv and not pay_events:
        live = any(v for v in wb_versions if [int(x) for x in v[1:].split(".") if x.isdigit()] >= [5, 36]) or test_inv > 0
        msg = ("invoicing is live (Workbench v5.36 has written to the store), but no invoice or payment is recorded on the collection yet"
               if live else "no InvoiceIssued or PaymentReceived event in the store yet - the invoicing build (Workbench v5.36) is not live")
        R["c_revenue"] = {"label": "not measured yet", "status": "no_invoice_events", "message": msg, "invoices": None, "net_eur": None,
                          "vat_eur": None, "total_eur": None, "payments": None, "received_eur": None, "outstanding_eur": None,
                          "overdue_eur": None, "received_excl_vat_eur": None,
                          "paid_licences_without_invoice": len(no_invoice), "paid_licences_without_invoice_eur": f"{no_invoice_fees:.2f}",
                          "workbench_versions_seen": wb_versions, "numbering": numbering}
    else:
        tot = lambda key: sum((i[key] for _, i in inv), Decimal("0.00"))
        known = {(r["objectId"], i["no"]) for r, i in inv}
        unmatched = [e for r in real for e in (r.get("invoice_events") or []) if e["type"] == "PaymentReceived" and (r["objectId"], e.get("invoice_no")) not in known]
        vat_bad, rates, statuses = [], {}, set()
        for _, i in inv:
            rates[i["vat_rate"] or "?"] = rates.get(i["vat_rate"] or "?", 0) + 1
            statuses.add(i["vat_status"] or "?")
            try:
                ok = vat_of(i["net"], i["vat_rate"]) == i["vat"] and i["net"] + i["vat"] == i["total"]
            except Exception:
                ok = False
            if not ok:
                vat_bad.append(i["no"])
        overdue = [i for _, i in inv if i["state"] == "overdue"]
        R["c_revenue"] = {
            "label": "measured", "status": "measured", "message": None, "invoices": len(inv), "net_eur": f"{tot('net'):.2f}",
            "vat_eur": f"{tot('vat'):.2f}", "total_eur": f"{tot('total'):.2f}", "vat_rates": rates, "vat_status": sorted(statuses),
            "payments": len(pay_events), "received_eur": f"{sum((money((e or {}).get('amount')) for e in pay_events), Decimal('0.00')):.2f}",
            "outstanding_eur": f"{tot('balance'):.2f}", "overdue_invoices": len(overdue),
            "overdue_eur": f"{sum((i['balance'] for i in overdue), Decimal('0.00')):.2f}",
            "received_excl_vat_eur": f"{tot('received_net'):.2f}", "settled": sum(1 for _, i in inv if i["state"] == "paid"),
            "currencies": sorted({i["currency"] for _, i in inv}), "vat_check": {"checked": len(inv), "agree": len(inv) - len(vat_bad), "differ": vat_bad},
            "unmatched_payments": len(unmatched), "paid_licences_without_invoice": len(no_invoice),
            "paid_licences_without_invoice_eur": f"{no_invoice_fees:.2f}", "workbench_versions_seen": wb_versions, "numbering": numbering}

    # (c2) v1.2 (unit 42, brief step 8): loans and partnerships, beside the licences - tracked; a figure only once something is recorded
    R["c2_loans"] = loans_money(real)

    # (d) potential at collection scale - an estimate
    y = plan.get("yield")
    y_src = "measurement plan M15" if y else "built-in reference (the plan's M15 figures were not found)"
    if y and (y["revenue_eur"] != REF_YIELD["revenue_eur"] or y["images"] != REF_YIELD["images"]):
        notes.append(f"the plan's yield figures ({y['revenue_eur']} / {y['images']}) differ from this script's reference (3,500,000 / 1,500,000): the plan's are used")
    y = y or dict(REF_YIELD)
    high = y["revenue_eur"] / y["images"]                                 # v1.2: the plan's M15 yield is the range's HIGH
    per_image = YIELD_BASE["eur"]                                         # v1.2: the headline uses the BASE (docs/licensing-yield-benchmarks-2026-10-19.md)
    yl = {"low": YIELD_LOW["eur"], "base": per_image, "high": high}
    source_txt = (f"{y['agency']}: €{(y['revenue_eur'] / 1000000).normalize():f} M revenue in {y['year']} on ~{(y['images'] / 1000000).normalize():f} "
                  f"million images (Rapport d'activité {y['year']}, p. {y['page']})")
    D = {"label": "ESTIMATE - not income", "collection_objects": BRIEF_OBJECTS, "collection_source": "the brief: 600,000 objects",
         "yield_eur_per_image_year": f"{per_image.quantize(CENT, rounding=ROUND_DOWN)}", "yield_exact": YIELD_BASE["exact"],
         "yield_source": YIELD_BASE["source"], "yield_read_from": "built-in, sourced (v1.2 range: base)",
         "yield_range": {"low": {"eur": f"{yl['low'].quantize(Decimal('0.0001'), rounding=ROUND_DOWN)}", "exact": YIELD_LOW["exact"], "source": YIELD_LOW["source"]},
                         "base": {"eur": f"{per_image.quantize(Decimal('0.0001'), rounding=ROUND_DOWN)}", "exact": YIELD_BASE["exact"], "source": YIELD_BASE["source"]},
                         "high": {"eur": f"{high.quantize(Decimal('0.0001'), rounding=ROUND_DOWN)}", "exact": f"{y['revenue_eur']}/{y['images']}",
                                  "source": source_txt, "read_from": y_src}},
         "brief_reference": "the brief: comparable institutions earn EUR 10-15 million a year from licensing and partnerships (the brief's figure, not computed here)"}
    if share is None:
        D.update({"status": "not computed", "message": "no collection in the events read", "arithmetic": []})
    else:
        at_scale = share * BRIEF_OBJECTS
        potential = at_scale * per_image
        D.update({"status": "computed", "share": f"{len(lic)}/{n_coll}", "share_pct": str((share * 100).quantize(CENT, rounding=ROUND_HALF_UP)),
                  "objects_at_scale": str(down(at_scale)), "objects_at_scale_about": str(about(at_scale)),
                  "potential_eur_year": str(down(potential)), "potential_eur_year_about": str(about(potential)),
                  "arithmetic": [f"share: {len(lic)} ÷ {n_coll} = {pct(share, 2)}",
                                 f"at collection scale: {len(lic)} ÷ {n_coll} × {BRIEF_OBJECTS:,} objects = {int(down(at_scale)):,} licensable objects",
                                 f"yield (base): {YIELD_BASE['exact']} = €{per_image.quantize(Decimal('0.001'), rounding=ROUND_DOWN)} per image per year "
                                 f"(range: low €{yl['low'].quantize(Decimal('0.0001'), rounding=ROUND_DOWN)}, high €{high.quantize(Decimal('0.0001'), rounding=ROUND_DOWN)})",
                                 f"potential: {len(lic)} ÷ {n_coll} × {BRIEF_OBJECTS:,} × {YIELD_BASE['exact']} = "
                                 f"{eur_down(potential)} a year (about {eur_down(about(potential))}); low {eur_down(at_scale * yl['low'])}, high {eur_down(at_scale * high)}"],
                  "potential_eur_year_low": str(down(at_scale * yl["low"])), "potential_eur_year_high": str(down(at_scale * high))})
        # v1.2 (unit 42): THREE lines - the rights-ready share x the museum's photographed share x 600,000 x the yield (a range)
        p_today = Decimal(str(photographed)) if photographed is not None else DEFAULT_PHOTOGRAPHED
        p_label = "the museum's figure (supplied)" if photographed is not None else PHOTOGRAPHED_DEFAULT_LABEL
        lines = []
        for key, share_p, label, basis in (
                ("today", p_today, "ESTIMATE on a stated assumption", p_label),
                ("benchmark", BENCHMARK_COVERAGE["share"], "ESTIMATE - benchmark coverage", f"{BENCHMARK_COVERAGE['who']}: {BENCHMARK_COVERAGE['basis']}"),
                ("whole", Decimal(1), "ESTIMATE - the whole collection photographed", "every rights-ready work photographed by the museum")):
            works = ready_share * share_p * BRIEF_OBJECTS
            eur_y = {k: (None if v is None else works * v) for k, v in yl.items()}
            lines.append({"line": key, "label": label, "photographed_share": f"{share_p}", "photographed_pct": str((share_p * 100).quantize(Decimal("0.0001"), rounding=ROUND_DOWN)).rstrip("0").rstrip("."),
                          "photographed_basis": basis, "works_at_scale": str(down(works)),
                          "eur_year": {k: (None if v is None else str(down(v))) for k, v in eur_y.items()},
                          "arithmetic": f"{len(ready)} ÷ {n_coll} rights-ready × {pct(share_p, 2)} photographed × {BRIEF_OBJECTS:,} = {int(down(works)):,} works; "
                                        f"× {YIELD_BASE['exact']} (base) = {eur_down(eur_y['base'])} a year"
                                        + (f"; low {eur_down(eur_y['low'])}" if eur_y["low"] is not None else "; low [not found]")
                                        + (f"; high {eur_down(eur_y['high'])}" if eur_y["high"] is not None else "; high [not found]")})
        D["photographed"] = {"label": "ESTIMATE on stated assumptions - never income", "rights_ready_share": f"{len(ready)}/{n_coll}",
                             "rights_ready_label": "measured by the system", "photographed_label": p_label,
                             "yield_eur_per_image_year": {k: (None if v is None else f"{Decimal(v).quantize(CENT, rounding=ROUND_DOWN)}") for k, v in yl.items()},
                             "yield_sources": {"low": YIELD_LOW["source"], "base": YIELD_BASE["source"], "high": source_txt},
                             "lines": lines}
    m10 = plan.get("m10") or {}
    pb = {"m10_cell": m10.get("text"), "m10_when": plan.get("m10_when"), "plan_found": plan.get("found")}
    if not plan.get("found"):
        pb.update({"status": "not_computed", "message": "the measurement plan was not found - M10 unknown; payback not computed"})
    elif not m10.get("found"):
        pb.update({"status": "not_computed", "message": "M10's row was not found in the plan - payback not computed"})
    elif m10.get("measured") is False:
        when = f", scheduled for {plan['m10_when']}" if plan.get("m10_when") else ""
        pb.update({"status": "not_measured", "message": f"not computed - M10 (cost per record catalogued) is not measured yet "
                                                       f"(the plan's Measured cell: \"{m10.get('text')}\"{when})"})
    elif m10.get("measured") is None:
        pb.update({"status": "not_computed", "message": f"M10's Measured cell reads \"{m10.get('text')}\" - no cost per record could be read; payback not computed"})
    else:
        cost, conv = m10["amount"], None
        if m10["currency"] == "USD":
            if not eur_per_usd:
                pb.update({"status": "needs_rate", "message": f"M10 is ${cost} per record, in dollars as the plan keeps costs; give --eur-per-usd and "
                                                            f"--rate-date (a euro figure states its rate and date) to compare it with the yield in euros"})
                cost = None
            else:
                rate = Decimal(str(eur_per_usd))
                conv = f"${cost} × {rate} €/$ ({rate_date or 'date not given'})"
                cost = (cost * rate)
        if cost is not None:
            years = cost / per_image
            cost4 = cost.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            pb.update({"status": "computed", "cost_per_record_eur": f"{cost4}", "conversion": conv,
                       "payback_years_per_licensable_asset": f"{years.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP)}",
                       "payback_days_per_licensable_asset": f"{int(down(years * 365)):,}",
                       "message": f"a catalogued record costs €{cost4.normalize():f} (M10{', ' + conv if conv else ''}); a licensable one "
                                  f"returns €{per_image.quantize(Decimal('0.001'), rounding=ROUND_DOWN)} a year at the base yield: payback in about {int(down(years * 365)):,} days"})
            if share:
                loaded = cost / share / per_image
                pb.update({"payback_days_all_records": f"{int(down(loaded * 365)):,}",
                           "message_all_records": f"counting every record catalogued (only {pct(share)} become licensable): about {int(down(loaded * 365)):,} days"})
    D["payback"] = pb
    R["d_potential"] = D
    R["notes"] = notes
    R["slide_sentence"] = slide_sentence(R)
    return R


def slide_sentence(R: dict) -> str:
    a, b, c, d = R["a_licensable"], R["b_activity"], R["c_revenue"], R["d_potential"]
    if not a["collection"]:
        return "(no collection in the events read)"
    s = (f"Rights cleared, revenue tracked: {a['count']:,} of the {a['collection']:,} works in the collection ({pct(Decimal(a['share_pct']) / 100)}) "
         f"can be licensed today, image and text; {b['issued']:,} licences issued, {b['issued_paid']:,} of them paid")
    if c["status"] == "measured":
        s += (f", {eur(c['net_eur'])} invoiced and {eur(c['received_excl_vat_eur'])} received (excl. VAT) — every euro traceable "
              f"to the work and the licence.")
    else:
        s += f" ({eur(b['fees_eur'])} at our rate card); invoicing and payment tracking start with the first paid licence after go-live."
    if d.get("status") == "computed":
        s += (f" At a published museum yield (the Rijksmuseum's, about €1.44 an image a year), the same share of a 600,000-object collection "
              f"is worth about {eur_down(d['potential_eur_year_about'])} a year — the opportunity the system opens, not income we promise.")
    ph = d.get("photographed") or {}
    if ph.get("lines"):
        t = ph["lines"][0]
        s += (f" Rights-ready today: {R['a2_rights_ready']['rights_ready']:,} of {a['collection']:,} works; once the museum photographs "
              f"{t['photographed_pct']} % of the collection, about {eur_down(Decimal(t['eur_year']['base']))} a year ({ph['photographed_label']}).")
    return s


# ----------------------------------------------------------------------------- the Workbench's own code, as a check
def load_module(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod                     # dataclasses look their module up while the class is built
    spec.loader.exec_module(mod)
    return mod


def load_workbench(main_path: str = WORKBENCH_MAIN) -> tuple[dict, str]:
    """main.py's read model (fold, board_universe, BOARD_SETS, licence_requests, is_licensable ...) without FastAPI: the source between
    'def fold(' and the pages marker, executed in one namespace - the slice src/workbench/tests/render_test.py loads."""
    with open(main_path, encoding="utf-8") as f:
        src = f.read()
    part = src[src.index("def fold("):src.index(PAGES_MARK)].replace("def read_model", "def _unused_read_model")
    i18n = load_module("_licensing_report_wb_i18n", os.path.join(os.path.dirname(main_path), "i18n.py"))
    ns = {"__builtins__": __builtins__, "__name__": "workbench_read_model", "os": os, "time": time, "datetime": datetime, "json": json,
          "re": re, "unicodedata": unicodedata, "threading": threading, "Any": object, "_cache": {}, "_lock": threading.Lock(),
          "CACHE_SECONDS": 30, "_events": lambda: [], "i18n": i18n, "HTTPException": Exception}
    exec(compile(part, main_path, "exec"), ns)
    m = re.search(r'^VERSION = "(v[0-9.]+)', src, re.M)
    return ns, (m.group(1) if m else "?")


def workbench_figures(ns: dict, events: list[dict], open_refs) -> dict:
    """The board's licensing figures by main.py's own code: the licensable sets over the board's universe as it is, the activity tiles over
    the same universe with the test records taken out (the v5.35 activity tiles count every object of the collection)."""
    ns["_open_refs"] = set(open_refs)
    evs = json.loads(json.dumps(events, default=str))
    evs.sort(key=lambda e: (str(e.get("objectId")), int(e.get("seq") or 0)))
    view, per_obj, counts = ns["fold"](evs)
    u_all = ns["board_universe"](view, per_obj, counts)
    u = ns["board_universe"]({k: v for k, v in view.items() if not v.get("isSynthetic")}, per_obj, counts)
    S = lambda key, uu: ns["board_rows"](key, uu)
    refs = lambda key, uu: sorted(x["rec"]["objectId"] for x in S(key, uu))
    lic_rows = S("licences", u)
    f = {"collection": len(u_all["real"]), "licensable": refs("licensable", u_all), "licensable_published": refs("licensable-public", u_all),
         "public_domain_text": len(S("lic-pd", u_all)), "requests": len(lic_rows), "waiting": len(S("licences-waiting", u)),
         "issued_by_assistant": len(S("licences-open", u)), "issued_by_person": len(S("licences-card", u)),
         "declined": len(S("licences-declined", u)), "revoked": sum(1 for x in lic_rows if x["q"]["revoked"]),
         "fees_eur": round(sum(x["fee"] for x in S("licence-fees", u)), 2),
         "board_requests_with_test_records": len(S("licences", u_all))}
    if "licence-hours-assistant" in ns["BOARD_SETS"]:                     # v1.3 (unit 70): Workbench v5.42.10's time per path, test records out
        f["hours_by_assistant"] = median_hours([x["hours"] for x in S("licence-hours-assistant", u)])
        f["hours_by_person"] = median_hours([x["hours"] for x in S("licence-hours-person", u)])
    if "lic-ready" in ns["BOARD_SETS"]:                                   # v1.2 (unit 42): Workbench v5.40's rights-ready tile
        f["ready_waiting"] = refs("lic-ready", u_all)
    if "loan-money" in ns["BOARD_SETS"]:                                  # v1.2 (unit 42): Workbench v5.40's money on loans, test records out
        lm = ns["loan_money"](u)
        f.update({"loan_terms_recorded": lm["terms_recorded"], "loan_fees_eur": lm["fees_eur"], "loan_cost_recovered_eur": lm["cost_recovered_eur"],
                  "partnership_count": lm["partnership_count"], "partnership_income_eur": lm["partnership_income_eur"]})
    if "licence-revenue" in ns["BOARD_SETS"]:
        inv = S("licence-revenue", u_all)
        f.update({"invoices": len(inv), "invoiced_eur": f"{sum((x['inv']['net'] for x in inv), Decimal('0.00')):.2f}",
                  "received_excl_vat_eur": f"{sum((x['inv']['received_net'] for x in inv), Decimal('0.00')):.2f}"})
    return f


def board_check(R: dict, events: list[dict], open_refs, main_path: str = WORKBENCH_MAIN) -> dict:
    try:
        ns, version = load_workbench(main_path)
    except Exception as ex:
        return {"status": "unavailable", "version": None, "reason": f"{type(ex).__name__}: {ex}"[:240], "figures": []}
    try:
        f = workbench_figures(ns, events, open_refs)
    except Exception as ex:
        return {"status": "unavailable", "version": version, "reason": f"{type(ex).__name__}: {ex}"[:240], "figures": []}
    a, b, c = R["a_licensable"], R["b_activity"], R["c_revenue"]
    pairs = [("collection (real objects)", a["collection"], f["collection"]),
             ("licensable objects (the same references)", a["refs"], f["licensable"]),
             ("licensable and published", a["published"], len(f["licensable_published"])),
             ("public domain (text)", a["public_domain_text"], f["public_domain_text"]),
             ("licence requests", b["requests"], f["requests"]), ("waiting for a person", b["waiting_for_a_person"], f["waiting"]),
             ("issued by the assistant", b["issued_by_assistant"], f["issued_by_assistant"]),
             ("issued by a person", b["issued_by_person"], f["issued_by_person"]), ("declined", b["declined"], f["declined"]),
             ("revoked", b["revoked"], f["revoked"]), ("fees at the rate card", b["fees_eur"], f"{f['fees_eur']:.2f}")]
    if "hours_by_assistant" in f:                                         # v1.3 (unit 70): the board's two time tiles
        pairs += [("hours, request to licence issued by the assistant (median)", b["hours_by_assistant"], f["hours_by_assistant"]),
                  ("hours, request to licence signed by a person (median)", b["hours_by_person"], f["hours_by_person"])]
    if "ready_waiting" in f and R.get("a2_rights_ready"):
        pairs += [("rights-ready, waiting for a museum photograph (the same references)", R["a2_rights_ready"]["waiting_refs"], f["ready_waiting"])]
    if "invoices" in f:
        pairs += [("invoices (test records out)", c["invoices"] or 0, f["invoices"]),
                  ("invoiced, excl. VAT", c["net_eur"] or "0.00", f["invoiced_eur"]),
                  ("received, excl. VAT (pro rata)", c["received_excl_vat_eur"] or "0.00", f["received_excl_vat_eur"])]
    if "loan_terms_recorded" in f and R.get("c2_loans"):
        l2 = R["c2_loans"]
        pairs += [("agreed loans with terms recorded", l2["terms_recorded"], f["loan_terms_recorded"]), ("loan fees recorded", l2["fees_eur"], f["loan_fees_eur"]),
                  ("costs recovered on loans", l2["cost_recovered_eur"], f["loan_cost_recovered_eur"]), ("partnerships", len(l2["partnerships"]), f["partnership_count"]),
                  ("partnership income recorded", l2["partnership_income_eur"], f["partnership_income_eur"])]
    figs = [{"figure": n, "report": x, "board": y, "agree": x == y} for n, x, y in pairs]
    return {"status": "agree" if all(g["agree"] for g in figs) else "mismatch", "version": version, "reason": None, "figures": figs,
            "board_requests_with_test_records": f["board_requests_with_test_records"]}


# ----------------------------------------------------------------------------- output
def console(R: dict) -> list[str]:
    a, b, c, d = R["a_licensable"], R["b_activity"], R["c_revenue"], R["d_potential"]
    src, lo = R["source"], R["left_out"]
    L = [f"== Licensing revenue - what the system shows (M15) · {R['version']} ==",
         f"Source: {src.get('label', src.get('kind'))} - {src['events']:,} events, {src['objects']:,} objects; Paris date {R['today_paris']}",
         f"Left out of every figure: {lo['test_records']} test record(s), {lo['information_entries']} information entr(ies), {lo['pool_objects']} pool object(s)",
         f"Open-licence list: {R['open_licence_list']['status']}, {R['open_licence_list']['objects']} object(s)"
         + (f", built {R['open_licence_list']['built']}" if R['open_licence_list']['built'] else ""), ""]
    L.append("(a) Licensable assets surfaced  [measured]")
    if not a["collection"]:
        L.append("  no collection in the events read")
    else:
        L.append(f"  Licensable now: {a['count']:,} of {a['collection']:,} objects ({pct(Decimal(a['share_pct']) / 100)}) - text AND photograph clear")
        L.append(f"  Of which published: {a['published']:,} · public domain, text only: {a['public_domain_text']:,}")
        if a["weekly"]:
            L.append("  Added per week (the Paris date the second condition became true):")
            for w in a["weekly"]:
                L.append(f"    {w['week']}  from {datetime.date.fromisoformat(w['from']).strftime('%d %b %Y')}   added {w['added']:>4}   total {w['total']:>5}")
        if a["lost"]:
            L.append(f"  Licensable once, not now: {a['lost']} (counted in no week)")
        if a["dated_by_open_list"]:
            L.append(f"  Dated by the open-licence list's build time (not a ledger event): {a['dated_by_open_list']}")
        if a["undated"]:
            L.append(f"  Licensable but undated (no readable time stamp): {a['undated']}")
    r2 = R.get("a2_rights_ready")
    if r2 and r2["collection"]:                                           # v1.2 (unit 42)
        L += ["", "(a2) Rights-ready, waiting for a museum photograph  [measured by the system]"]
        L.append(f"  Rights-ready: {r2['rights_ready']:,} of {r2['collection']:,} works ({r2['share_pct']} %) - public domain, not a deposit")
        L.append(f"  Licensable now: {r2['licensable_now']:,} · waiting for a museum photograph: {r2['waiting_for_photograph']:,}"
                 f" (of which with a photograph not cleared: {r2['with_a_photograph_not_cleared']:,}) · public-domain deposits (the owner licenses): {r2['public_domain_deposits']:,}")
        L.append(f"  Photograph next (published first, then the guide's citations, then loan requests) - visitor questions {r2['visitor_questions']['status']}:")
        for x in r2["photograph_next"][:20]:
            L.append(f"    {x['objectId']:<16} {('published' if x['published'] else ''):<10} questions {x['visitor_questions']:>3}  loans {x['loan_requests']:>2}  {x['title'][:50]}")
        if len(r2["photograph_next"]) > 20:
            L.append(f"    ... {len(r2['photograph_next']) - 20:,} more (the JSON holds the whole list)")
    L += ["", "(b) Licensing activity  [measured · fees at the museum's own rate card, fictional]"]
    if not b["requests"]:
        L.append("  no licence request yet")
    else:
        L.append(f"  Requests {b['requests']} · assessed by Cachet {b['assessed']} · not yet assessed {b['not_assessed']}")
        L.append("    assessed as: " + " · ".join(f"{TIER_WORDS.get(t, t)} {n}" for t, n in b["assessed_by_tier"].items()))
        L.append(f"  Licences issued {b['issued']}: free {b['issued_free']} · paid {b['issued_paid']}")
        L.append("    by tier: " + " · ".join(f"{TIER_WORDS.get(t, t)} {n}" for t, n in b["issued_by_tier"].items())
                 + f"  (by the assistant {b['issued_by_assistant']}, signed by a person {b['issued_by_person']})")
        L.append(f"  Declined {b['declined']} · revoked {b['revoked']} · waiting for a person {b['waiting_for_a_person']}")
        rp = b["fees_repriced_at_rate_card"]
        L.append(f"  Fees at the rate card: {eur(b['fees_eur'])} excl. VAT (licences in force)"
                 + (f"; {rp['agree']} of {rp['checked']} paid fees = today's card" if rp["checked"] else ""))
        if b["n_by_assistant"] or b["n_by_person"]:                       # v1.3 (unit 70): path by path, as the board's two tiles
            L.append(f"  Request to licence, median: issued by the assistant {hours_txt(b['hours_by_assistant'])} (n {b['n_by_assistant']}) · "
                     f"signed by a person {hours_txt(b['hours_by_person'])} (n {b['n_by_person']}) - each path its own, as the board's two tiles")
    if b["test_record_requests_left_out"]:
        L.append(f"  Left out: {b['test_record_requests_left_out']} request(s) on test records")
    L += ["", f"(c) Revenue tracked  [{c['label']}]"]
    if c["status"] != "measured":
        L.append(f"  NOT MEASURED YET - {c['message']}.")
        L.append("  Nothing is shown as zero: there is nothing to count yet.")
        if c["paid_licences_without_invoice"]:
            L.append(f"  Paid licences signed so far: {c['paid_licences_without_invoice']} ({eur(c['paid_licences_without_invoice_eur'])} excl. VAT at the rate card), not invoiced")
    else:
        rates = ", ".join(f"{k} %" for k in c["vat_rates"])
        conf = "" if c["vat_status"] == ["CONFIRMED"] else ", rate to confirm"
        L.append(f"  Invoices issued {c['invoices']}: net {eur(c['net_eur'])} + VAT {eur(c['vat_eur'])} = {eur(c['total_eur'])} (VAT {rates}{conf})")
        L.append(f"  Payments received {c['payments']}: {eur(c['received_eur'])}")
        L.append(f"  Outstanding {eur(c['outstanding_eur'])} · overdue {eur(c['overdue_eur'])} ({c['overdue_invoices']} invoice(s))")
        L.append(f"  Received excl. VAT (pro rata, as the board's tile): {eur(c['received_excl_vat_eur'])} · settled {c['settled']} of {c['invoices']}")
        if c["paid_licences_without_invoice"]:
            L.append(f"  Paid licences with no invoice: {c['paid_licences_without_invoice']} ({eur(c['paid_licences_without_invoice_eur'])}) - 'Issue the invoice' on each")
        nb = c["numbering"]
        num = (f"numbering {nb['first']}-{nb['last']} continuous" if nb["continuous"] else
               f"numbering: gaps {nb['gaps'][:5]} duplicates {nb['duplicates'][:5]}") + (f" ({nb['on_test_records']} on test records)" if nb["on_test_records"] else "")
        vc = c["vat_check"]
        L.append(f"  Checks: VAT to the cent {vc['agree']} of {vc['checked']}" + (f" (differ: {', '.join(vc['differ'][:5])})" if vc["differ"] else "")
                 + f" · {num}" + (f" · payments with no invoice {c['unmatched_payments']}" if c["unmatched_payments"] else ""))
    l2 = R.get("c2_loans")
    if l2:
        L += ["", f"(c2) Loans and partnerships, beside the licences  [{l2['label']}]"]
        if l2["status"] != "measured":
            L.append(f"  TRACKED - {l2['message']}. Nothing is shown as zero: no agreement has recorded any money yet.")
        else:
            L.append(f"  Agreed loans {l2['agreed']}: terms recorded on {l2['terms_recorded']} ({l2['no_charge']} at no charge), not yet on {l2['terms_missing']}")
            L.append(f"  Loan fees {eur(l2['fees_eur'])} · costs recovered {eur(l2['cost_recovered_eur'])}" if l2["fees_eur"] is not None else "  Loan fees and costs: no terms recorded yet")
            if l2["partnerships"]:
                L.append(f"  Partnerships {len(l2['partnerships'])} ({l2['partnership_loans']} loan(s)): income {eur(l2['partnership_income_eur'])} over their periods"
                         + (f" - {eur(l2['partnership_per_year_eur'])} a year" if l2["partnership_per_year_eur"] else ""))
                for p in l2["partnerships"][:10]:
                    L.append(f"    {p['partnership_id']}  {p['name'][:40]} · {p['partner'][:30]} · {p['period_from']} to {p['period_to']} · {eur(p['income_eur'])}"
                             + (f" ({eur(p['per_year_eur'])} a year)" if p["per_year_eur"] else "") + f" · {p['loans']} loan(s) · v{p['version']}")
            else:
                L.append("  Partnerships: none recorded yet")
    L += ["", "(d) Potential at collection scale  [ESTIMATE - not income]"]
    if d["status"] != "computed":
        L.append(f"  not computed - {d.get('message')}")
    else:
        L += ["  " + s for s in d["arithmetic"]]
        L.append(f"  source: {d['yield_source']} - {d['yield_read_from']}")
        ph = d.get("photographed")
        if ph:                                                       # v1.2 (unit 42): the three photographed-share lines
            L.append(f"  If the museum photographs its works  [{ph['label']}] - rights-ready {ph['rights_ready_share']} ({ph['rights_ready_label']})")
            for x in ph["lines"]:
                L.append(f"    {x['line']:<9} {x['photographed_pct']:>7} % photographed ({x['photographed_basis']})  [{x['label']}]")
                L.append(f"              {x['arithmetic']}")
            ys = ph["yield_sources"]
            L.append(f"    yield sources - low: {ys['low']}; base: {ys['base']}; high: {ys['high']}")
            L.append("    open access instead (the alternative): image fees on public-domain works about €0; paid services remain (docs/revenue-scenarios-2026-10-19.md v2)")
    pb = d["payback"]
    L.append(f"  Payback per asset: {pb['message']}")
    if pb.get("message_all_records"):
        L.append(f"    {pb['message_all_records']}")
    L.append(f"  {d['brief_reference']}")
    bc = R.get("board_check")
    if bc:
        L.append("")
        if bc["status"] == "agree":
            L.append(f"Board check: the Workbench's own code (main.py {bc['version']}) on the same events agrees - {len(bc['figures'])} of {len(bc['figures'])} figures")
        elif bc["status"] == "mismatch":
            L.append(f"Board check: MISMATCH with the Workbench's own code (main.py {bc['version']}) - do not use these numbers; keep this output")
            L += [f"  {g['figure']}: report {g['report'] if not isinstance(g['report'], list) else len(g['report'])} · board "
                  f"{g['board'] if not isinstance(g['board'], list) else len(g['board'])}" for g in bc["figures"] if not g["agree"]]
        else:
            L.append(f"Board check: not run - {bc['reason']} (the replica was proven equal on fixtures by: python licensing_report.py selftest)")
        if bc.get("board_requests_with_test_records") not in (None, b["requests"]):
            L.append(f"  Note: the board's licence tiles also count test records: {bc['board_requests_with_test_records']} requests there, {b['requests']} here")
    for n in R["notes"]:
        L.append(f"Note: {n}")
    L += ["", "Slide sentence: " + R["slide_sentence"]]
    return L


def markdown(R: dict) -> str:
    a, b, c, d = R["a_licensable"], R["b_activity"], R["c_revenue"], R["d_potential"]
    lo = R["left_out"]
    M = [f"# Licensing revenue — what the system shows (M15)", "",
         f"_Generated {R['generated_utc']} (Paris date {R['today_paris']}) by `eval/licensing_report.py` ({R['version']}) from "
         f"{R['source'].get('label', R['source'].get('kind'))}: {R['source']['events']:,} events. Left out of every figure: {lo['test_records']} test record(s), "
         f"{lo['information_entries']} practical-information entr(ies), {lo['pool_objects']} hidden-answer pool object(s). **Measured** = counted from "
         f"the museum's own events. **ESTIMATE** = a published yield applied to a measured share — never income._", "",
         "## (a) Licensable assets surfaced — measured", ""]
    if not a["collection"]:
        M.append("No collection in the events read.")
    else:
        M += ["| Measure | Value |", "|---|---|",
              f"| Licensable now (text AND photograph clear) | **{a['count']:,}** of {a['collection']:,} objects (**{pct(Decimal(a['share_pct']) / 100)}**) |",
              f"| … of which published | {a['published']:,} |", f"| Public domain, text only | {a['public_domain_text']:,} |",
              f"| Licensable once, not now | {a['lost']:,} |", ""]
        if a["weekly"]:
            M += ["Added per week — by the Paris date the second condition became true:", "", "| Week | From | Added | Total |", "|---|---|---:|---:|"]
            M += [f"| {w['week']} | {w['from']} | {w['added']} | {w['total']} |" for w in a["weekly"]]
            M.append("")
        M.append(f"Definition — the Workbench board's own: {a['definition']}.")
    r2 = R.get("a2_rights_ready")
    if r2 and r2["collection"]:                                           # v1.2 (unit 42)
        M += ["", "## (a2) Rights-ready, waiting for a museum photograph — measured by the system", "",
              f"- **Rights-ready:** {r2['rights_ready']:,} of {r2['collection']:,} works ({r2['share_pct']} %): public domain, not a deposit.",
              f"- **Licensable now:** {r2['licensable_now']:,} · **waiting for a museum photograph:** {r2['waiting_for_photograph']:,} · public-domain deposits (the owner licenses): {r2['public_domain_deposits']:,}.",
              f"- **Photograph next** (published first, then the guide's citations, then loan requests; visitor questions {r2['visitor_questions']['status']}):", "",
              "| Work | Published | Visitor questions | Loan requests |", "|---|---|---|---|"]
        M += [f"| {x['objectId']} {x['title'][:40]} | {'yes' if x['published'] else ''} | {x['visitor_questions']} | {x['loan_requests']} |" for x in r2["photograph_next"][:20]]
    M += ["", "## (b) Licensing activity — measured (fees at the museum's own rate card, fictional)", ""]
    if not b["requests"]:
        M.append("No licence request yet.")
    else:
        rp = b["fees_repriced_at_rate_card"]
        M += ["| Measure | Value |", "|---|---|",
              f"| Requests · assessed · not yet assessed | {b['requests']} · {b['assessed']} · {b['not_assessed']} |",
              "| Assessed as | " + " · ".join(f"{TIER_WORDS.get(t, t)} {n}" for t, n in b["assessed_by_tier"].items()) + " |",
              f"| Licences issued — free · paid | {b['issued']} — {b['issued_free']} · {b['issued_paid']} |",
              "| Issued by tier | " + " · ".join(f"{TIER_WORDS.get(t, t)} {n}" for t, n in b["issued_by_tier"].items())
              + f" (by the assistant {b['issued_by_assistant']}, signed by a person {b['issued_by_person']}) |",
              f"| Declined · revoked · waiting for a person | {b['declined']} · {b['revoked']} · {b['waiting_for_a_person']} |",
              f"| Fees at the rate card, licences in force (excl. VAT) | {eur(b['fees_eur'])}"
              + (f" — {rp['agree']} of {rp['checked']} paid fees equal today's card" if rp["checked"] else "") + " |",
              f"| Request to licence, median — issued by the assistant · signed by a person | {hours_txt(b['hours_by_assistant'])} (n {b['n_by_assistant']}) · "
              f"{hours_txt(b['hours_by_person'])} (n {b['n_by_person']}) — each path its own, as the board's two tiles |"]
    M += ["", f"## (c) Revenue tracked — {c['label']}", ""]
    if c["status"] != "measured":
        M.append(f"**Not measured yet:** {c['message']}. Nothing is shown as zero — there is nothing to count yet.")
        if c["paid_licences_without_invoice"]:
            M.append(f"Paid licences signed so far: {c['paid_licences_without_invoice']} ({eur(c['paid_licences_without_invoice_eur'])} excl. VAT at the rate card), not invoiced.")
    else:
        conf = "" if c["vat_status"] == ["CONFIRMED"] else " — rate to confirm"
        M += ["| Measure | Value |", "|---|---|",
              f"| Invoices issued | {c['invoices']} — net {eur(c['net_eur'])} + VAT {eur(c['vat_eur'])} = **{eur(c['total_eur'])}** (VAT "
              + ", ".join(f"{k} %" for k in c["vat_rates"]) + f"{conf}) |",
              f"| Payments received | {c['payments']} — {eur(c['received_eur'])} |",
              f"| Outstanding · of which overdue | {eur(c['outstanding_eur'])} · {eur(c['overdue_eur'])} ({c['overdue_invoices']} invoice(s)) |",
              f"| Received excl. VAT (pro rata, as the board's tile) | {eur(c['received_excl_vat_eur'])} — settled {c['settled']} of {c['invoices']} |",
              f"| Paid licences with no invoice | {c['paid_licences_without_invoice']} ({eur(c['paid_licences_without_invoice_eur'])}) |",
              f"| VAT to the cent · numbering | {c['vat_check']['agree']} of {c['vat_check']['checked']} · "
              + ("continuous" if c["numbering"]["continuous"] else f"gaps {c['numbering']['gaps']} duplicates {c['numbering']['duplicates']}") + " |"]
    l2 = R.get("c2_loans")
    if l2:
        M += ["", f"## (c2) Loans and partnerships, beside the licences — {l2['label']}", ""]
        if l2["status"] != "measured":
            M.append(f"**Tracked** — {l2['message']}. Nothing is shown as zero: no agreement has recorded any money yet.")
        else:
            M += ["| Figure | Recorded |", "|---|---|",
                  f"| Agreed loans with terms recorded | {l2['terms_recorded']} of {l2['agreed']} ({l2['no_charge']} at no charge) |",
                  f"| Loan fees | {eur(l2['fees_eur']) if l2['fees_eur'] is not None else 'no terms recorded yet'} |",
                  f"| Costs recovered | {eur(l2['cost_recovered_eur']) if l2['cost_recovered_eur'] is not None else 'no terms recorded yet'} |",
                  f"| Partnership income, over their periods | {eur(l2['partnership_income_eur']) if l2['partnership_income_eur'] else 'none recorded yet'}"
                  + (f" ({eur(l2['partnership_per_year_eur'])} a year)" if l2["partnership_per_year_eur"] else "") + " |"]
            if l2["partnerships"]:
                M += ["", "| Partnership | Partner | Period | Income | A year | Loans |", "|---|---|---|---|---|---|"]
                M += [f"| {p['name'][:40]} ({p['partnership_id']}, v{p['version']}) | {p['partner'][:30]} | {p['period_from']} to {p['period_to']} | {eur(p['income_eur'])} | "
                      f"{eur(p['per_year_eur']) if p['per_year_eur'] else '—'} | {p['loans']} |" for p in l2["partnerships"][:20]]
        M.append(f"\n_{l2['basis']}._")
    M += ["", "## (d) Potential at collection scale — ESTIMATE, not income", ""]
    if d["status"] == "computed":
        M += [f"- {s}" for s in d["arithmetic"]]
        o = None
        ph = d.get("photographed")
        if ph:  # v1.2
            M += ["", f"**If the museum photographs its works ({ph['label']}).** Rights-ready share {ph['rights_ready_share']} ({ph['rights_ready_label']}).", "",
                  "| Line | Photographed | Basis | Low | Base | High |", "|---|---|---|---|---|---|"]
            M += [f"| {x['line']} | {x['photographed_pct']} % | {x['photographed_basis']} [{x['label']}] | {eur_down(Decimal(x['eur_year']['low']))} | "
                  f"**{eur_down(Decimal(x['eur_year']['base']))}** | {eur_down(Decimal(x['eur_year']['high']))} |" for x in ph["lines"]]
            M += ["", f"Yield, € per image a year (gross): low {ph['yield_eur_per_image_year']['low']} ({ph['yield_sources']['low']}); "
                      f"base {ph['yield_eur_per_image_year']['base']} ({ph['yield_sources']['base']}); high {ph['yield_eur_per_image_year']['high']} ({ph['yield_sources']['high']}). "
                      "Figures rounded down, never up. Open access instead: image fees on public-domain works about €0, paid services remain."]
        if o:  # v1.1
            M += ["", f"**Second line — with the museum's own photography ({o['label']}).** Assumption: {o['assumption']}.", ""]
            M += [f"- {s}" for s in o["arithmetic"]]
            M.append("")
    else:
        M.append(f"Not computed — {d.get('message')}.")
    M += [f"- Source: {d['yield_source']} — read from the {d['yield_read_from']}.", f"- Payback per asset: {d['payback']['message']}."]
    if d["payback"].get("message_all_records"):
        M.append(f"- {d['payback']['message_all_records']}.")
    M += [f"- {d['brief_reference'][0].upper() + d['brief_reference'][1:]}.", "",
          "## Slide sentence", "", f"> {R['slide_sentence']}", ""]
    bc = R.get("board_check")
    if bc:
        if bc["status"] == "agree":
            M.append(f"_Board check: the Workbench's own code (main.py {bc['version']}) on the same events gives the same figures — {len(bc['figures'])} of {len(bc['figures'])}._")
        elif bc["status"] == "mismatch":
            M.append(f"_Board check: MISMATCH with main.py {bc['version']} — these numbers are not for the deck until it is explained._")
        else:
            M.append(f"_Board check not run ({bc['reason']}); the definition was proven equal on fixtures by the script's self-test._")
    for n in R["notes"]:
        M.append(f"_Note: {n}._")
    return "\n".join(M) + "\n"


# ----------------------------------------------------------------------------- self-test (offline, hermetic)
SYSTEM = {"type": "system", "id": "loader", "display": "loader"}
CACHET = {"type": "agent", "id": "cachet", "display": "Cachet"}
OFFICER = {"type": "person", "id": "officer@demo", "display": "Rights Officer Fixture", "roles": ["RightsOfficer"]}
FIX_NAMES = ("Rights Officer Fixture", "Fixture Requester SARL", "Fixture Licensee SAS")


class _Obj:
    def __init__(self, ref: str, out: list):
        self.ref, self.out, self.seq = ref, out, 0

    def add(self, typ: str, ts: str, actor=None, wb=None, **payload) -> int:
        self.seq += 1
        e = {"id": f"{self.ref}:{self.seq:04d}", "objectId": self.ref, "seq": self.seq, "type": typ, "ts": ts, "actor": actor or SYSTEM, "payload": payload}
        if wb:
            e["writtenBy"] = wb
        self.out.append(e)
        return self.seq


def fixture_events(invoices: bool = True) -> list[dict]:
    """A small collection with every branch: the photograph clear second, the text second, both at once, licensable again after a
    re-decision, lost, an open licence revoked, a free licence, paid licences with and without an invoice, a part payment, an overdue
    invoice, a request not yet assessed, a referral, a test record with its own licence and invoice, an information entry, a pool object."""
    out: list = []
    V36 = "workbench v5.36" if invoices else None

    def obj(ref, synthetic=False, rtype=None, pool=False):
        o = _Obj(ref, out)
        o.add("ObjectRegistered", "2026-09-20T08:00:00Z", SYSTEM, inventory=ref, museum="MNAR", isSynthetic=synthetic, isStandIn=not synthetic,
              **({"record_type": rtype} if rtype else {}), **({"isDiscovery": True} if pool else {}))
        o.add("MetadataImported", "2026-09-20T08:00:01Z", SYSTEM, record={"title": f"Œuvre {ref}", **({"record_type": rtype} if rtype else {})})
        return o

    def rights(o, ts, status="PUBLIC_DOMAIN", by=CACHET, cleared=False):
        o.add("RightsDetermined", ts, by, rights_status=status, rule="R4", metadata_licence_code="TEXT_PUBLISHABLE" if status != "UNDETERMINED" else "TEXT_BLOCKED",
              media_licence_code="MEDIA_SEPARATE" if status == "PUBLIC_DOMAIN" else "MEDIA_BLOCKED", media_cleared=cleared, needs_human=True)

    def photo(o, ts, licence="CC0"):
        o.add("MediaAttached", ts, SYSTEM, licence=licence, credit="Paris Musées / Petit Palais", source="images_open_licence.json", existing_image=True)

    def request(o, ts, use, fmt="web", territory="france", months=36):
        return o.add("LicenceRequested", ts, OFFICER, requester="Fixture Requester SARL", organisation="Fixture Requester SARL", use=use, format=fmt,
                     territory=territory, duration_months=months, purpose="fixture", channel="workbench")

    def assess(o, ts, rq, tier, fee=0.0, rule=False, human=True):
        o.add("LicenceAssessed", ts, CACHET, tier=tier, licence_code=tier, fee_eur=fee, currency="EUR", issued_by_rule=rule, needs_human=human, request_seq=rq)

    def issue(o, ts, rq, tier, fee, rule):
        lid = f"LIC-{o.ref}-{o.seq + 1:04d}"
        o.add("LicenceIssued", ts, CACHET if rule else OFFICER, licence_id=lid, tier=tier, licence_code=tier, fee_eur=fee, currency="EUR",
              request_seq=rq, issued_by_rule=rule, licensee=None if rule else {"name": "Fixture Licensee SAS", "kind": "company"})
        return lid

    def invoice(o, ts, n, lid, net, vat, total, issued_on, due):
        if invoices:
            o.add("InvoiceIssued", ts, OFFICER, V36, invoice_no=f"MNAR-LIC-{n:06d}", invoice_seq=n, series="MNAR-LIC", issue_date=issued_on,
                  service_date=issued_on, due_date=due, licence_id=lid, buyer={"name": "Fixture Licensee SAS", "kind": "company"}, currency="EUR",
                  net=net, vat_rate="20", vat=vat, total=total, vat_basis={"basis": "CGI art. 278", "status": "TO_CONFIRM"}, nature="services", payment_days=30)

    def pay(o, ts, n, lid, amount, date):
        if invoices:
            o.add("PaymentReceived", ts, OFFICER, V36, invoice_no=f"MNAR-LIC-{n:06d}", invoice_seq=n, licence_id=lid, amount=amount, currency="EUR",
                  date=date, method="transfer", reference="VIR-FIXTURE", form_id=f"form-{n}-{date}", balance_after="0.00")

    a1 = obj("A1")                                                        # photograph second (week 41)
    rights(a1, "2026-10-01T10:00:00Z"); photo(a1, "2026-10-09T11:39:00Z"); a1.add("Published", "2026-10-10T09:00:00Z", SYSTEM)
    r = request(a1, "2026-10-12T09:00:00Z", "personal"); assess(a1, "2026-10-12T09:00:20Z", r, "OPEN_ACCESS", 0.0, True, False)
    issue(a1, "2026-10-12T09:00:30Z", r, "OPEN_ACCESS", 0.0, True)                                       # free, by the assistant: no invoice
    r = request(a1, "2026-10-13T08:00:00Z", "catalogue", "print"); assess(a1, "2026-10-13T08:00:20Z", r, "RATE_CARD", 40.0)
    issue(a1, "2026-10-13T12:00:00Z", r, "RATE_CARD", 40.0, False)                                      # paid, signed before v5.36: no invoice
    r = request(a1, "2026-10-15T08:00:00Z", "editorial", "print"); assess(a1, "2026-10-15T08:00:20Z", r, "RATE_CARD", 60.0)
    lid = issue(a1, "2026-10-16T10:00:00Z", r, "RATE_CARD", 60.0, False)
    invoice(a1, "2026-10-16T10:00:01Z", 1, lid, "60.00", "12.00", "72.00", "2026-10-16", "2026-11-15")
    pay(a1, "2026-10-20T09:00:00Z", 1, lid, "72.00", "2026-10-20")                                     # paid in full

    s1 = obj("SYN-0001", synthetic=True)                                  # a test record: licensable, licensed, invoiced - left out
    rights(s1, "2026-10-01T10:00:00Z"); photo(s1, "2026-10-09T11:39:00Z")
    r = request(s1, "2026-10-16T09:00:00Z", "catalogue", "print"); assess(s1, "2026-10-16T09:00:20Z", r, "RATE_CARD", 40.0)
    lid = issue(s1, "2026-10-16T11:00:00Z", r, "RATE_CARD", 40.0, False)
    invoice(s1, "2026-10-16T11:00:01Z", 2, lid, "40.00", "8.00", "48.00", "2026-10-16", "2026-11-15")
    pay(s1, "2026-10-22T09:00:00Z", 2, lid, "48.00", "2026-10-22")

    a2 = obj("A2")                                                        # on the open-licence list; text second (week 42)
    rights(a2, "2026-10-13T16:00:00Z", by=OFFICER)
    r = request(a2, "2026-10-14T09:00:00Z", "catalogue"); assess(a2, "2026-10-14T09:00:20Z", r, "RATE_CARD", 30.0)
    lid = issue(a2, "2026-10-14T15:00:00Z", r, "RATE_CARD", 30.0, False)
    r = request(a2, "2026-10-15T09:00:00Z", "advertising", "high_resolution", "eu", 48); assess(a2, "2026-10-15T09:00:20Z", r, "RATE_CARD", 1575.0)
    a2.add("LicenceDeclined", "2026-10-15T17:00:00Z", OFFICER, request_seq=r, tier="RATE_CARD", reason="usage refusé")
    invoice(a2, "2026-10-16T15:00:00Z", 3, lid, "30.00", "6.00", "36.00", "2026-10-16", "2026-11-15")   # 'Issue the invoice' - unpaid, overdue

    a3 = obj("A3")                                                        # the museum's own photograph cleared: both at once (week 42)
    rights(a3, "2026-10-14T09:00:00Z", by=OFFICER, cleared=True); a3.add("Published", "2026-10-14T10:00:00Z", SYSTEM)
    r = request(a3, "2026-10-16T08:00:00Z", "commercial", "web", "world"); assess(a3, "2026-10-16T08:00:20Z", r, "RATE_CARD", 360.0)
    lid = issue(a3, "2026-10-17T14:00:00Z", r, "RATE_CARD", 360.0, False)
    invoice(a3, "2026-10-17T14:00:01Z", 4, lid, "360.00", "72.00", "432.00", "2026-10-17", "2026-11-16")
    pay(a3, "2026-10-21T08:00:00Z", 4, lid, "100.00", "2026-10-21")                                    # part paid, due today: not overdue
    request(a3, "2026-10-17T16:00:00Z", "personal")                                                     # not assessed yet

    a4 = obj("A4")                                                        # licensable, re-decided, licensable again (week 42)
    rights(a4, "2026-10-01T10:00:00Z"); photo(a4, "2026-10-02T10:00:00Z")
    r = request(a4, "2026-10-05T09:00:00Z", "education"); assess(a4, "2026-10-05T09:00:20Z", r, "OPEN_ACCESS", 0.0, True, False)
    lid = issue(a4, "2026-10-05T09:00:36Z", r, "OPEN_ACCESS", 0.0, True)
    rights(a4, "2026-10-13T16:30:00Z", "UNDETERMINED")
    a4.add("LicenceRevoked", "2026-10-13T16:31:00Z", CACHET, licence_id=lid, reason="rights_blocked")       # the open licence withdrawn
    rights(a4, "2026-10-15T11:00:00Z", by=OFFICER)

    a5 = obj("A5")                                                        # in copyright: referred, not licensable
    rights(a5, "2026-10-01T10:00:00Z", "IN_COPYRIGHT"); photo(a5, "2026-10-09T11:39:00Z")
    r = request(a5, "2026-10-15T10:00:00Z", "editorial"); assess(a5, "2026-10-15T10:00:20Z", r, "REFERRED", 0.0, False, False)

    a6 = obj("A6")                                                        # a third party's photograph: not licensable; waits for a person
    rights(a6, "2026-10-01T10:00:00Z"); photo(a6, "2026-10-09T11:39:00Z", "© Studio Exemple")
    r = request(a6, "2026-10-15T11:00:00Z", "editorial"); assess(a6, "2026-10-15T11:00:20Z", r, "NOT_LICENSABLE", 0.0, False, True)

    a7 = obj("A7")                                                        # licensable once, not now
    rights(a7, "2026-10-01T10:00:00Z"); photo(a7, "2026-10-09T11:39:00Z"); rights(a7, "2026-10-13T16:30:00Z", "UNDETERMINED")
    a8 = obj("A8")                                                        # "libre de droits" is not one of the board's open words
    rights(a8, "2026-10-01T10:00:00Z"); photo(a8, "2026-10-09T11:39:00Z", "libre de droits")
    a9 = obj("A9")                                                        # a bare RightsRevoked leaves the decision in force: still licensable
    rights(a9, "2026-10-01T10:00:00Z"); photo(a9, "2026-10-09T11:39:00Z"); a9.add("Published", "2026-10-10T09:00:00Z", SYSTEM)
    a9.add("RightsRevoked", "2026-10-12T09:00:00Z", SYSTEM, reason="fixture")
    a10 = obj("A10")                                                      # on the list, decided before the list was built (week 41, by the list)
    rights(a10, "2026-10-01T10:00:00Z")
    obj("A11")                                                            # no decision
    a12 = obj("A12")                                                      # 22:30 UTC on Sunday 4 Oct is Monday 5 Oct in Paris: week 41
    rights(a12, "2026-09-30T10:00:00Z"); photo(a12, "2026-10-04T22:30:00Z")
    info = obj("INFO-0001", rtype="info")
    rights(info, "2026-10-01T10:00:00Z", "LICENSED_PUBLIC")
    pool = obj("POOL-0001", pool=True)
    rights(pool, "2026-10-01T10:00:00Z"); photo(pool, "2026-10-09T11:39:00Z")
    return out


FIX_OPEN_LIST = {"version": "make-open-licence-list-v0.1-2026-10-08", "built": "2026-10-08T06:00:00Z",
                 "objects": [{"ref": "A2", "licence": "CC0"}, {"ref": "A10", "licence": "CC0"}, {"ref": "POOL-0001", "licence": "CC0"}]}
FIX_PLAN_ROWS = (
    "| # | Measure | Why (which claim it carries) | How it is measured | Target (proposed) | Measured | Where it lands |\n"
    "|---|---|---|---|---|---|---|\n"
    "| M10 | **Cost per unit of business value** — $ per record catalogued | A5 | Azure cost analysis | $ per record **≤ 0.10** | {m10} | slide 12 |\n"
    "| M15 | **Licensing revenue** | brief | (b) Yield `[public]`: the Rmn-Grand Palais photo agency — which licenses the national museums' images — "
    "reported **€3.5 M revenue in 2022 (+24 % on 2021) on a catalogue of ~1.5 million digitised images** (Rapport d'activité 2022, p. 97) → "
    "**≈ €2.3 per image per year** | (b) ≈ €280,000 | **1 Oct:** 51 of 501 | slide 12 |\n\n"
    "| When | Run | Produces | Owner |\n|---|---|---|---|\n| 20 Nov | M10 cost from the bill | slide 12 measured column | Alex |\n")


def selftest() -> int:
    ok = fail = 0

    def check(name, cond):
        nonlocal ok, fail
        ok += bool(cond); fail += (not cond)
        print(("ok   " if cond else "FAIL ") + name)

    attempts = []
    saved = (socket.socket.connect, socket.socket.connect_ex, socket.create_connection, socket.getaddrinfo)

    def refuse(what):
        def f(*a, **k):
            attempts.append(what)
            raise ConnectionRefusedError("the self-test refuses the network")
        return f
    socket.socket.connect, socket.socket.connect_ex = refuse("connect"), refuse("connect_ex")
    socket.create_connection, socket.getaddrinfo = refuse("create_connection"), refuse("getaddrinfo")
    scratch = os.path.join(HERE, ".licensing_report_selftest")

    def remove(path):
        for _ in range(5):                      # a virus scanner (or a network drive) can hold a fresh file for a moment
            shutil.rmtree(path, ignore_errors=True)
            if not os.path.exists(path):
                return
            time.sleep(0.4)
    try:
        remove(scratch)
        os.makedirs(scratch, exist_ok=True)
        _selftest_body(check, scratch)
    finally:
        socket.socket.connect, socket.socket.connect_ex, socket.create_connection, socket.getaddrinfo = saved
        remove(scratch)
    check("hermetic: no network call attempted during the self-test", not attempts)
    check("hermetic: the Azure SDK was never imported", not any(m == "azure" or m.startswith("azure.") for m in sys.modules))
    print(f"\n{ok} checks ok, {fail} failed  ({VERSION})")
    return 1 if fail else 0


def _refuses(f) -> bool:
    try:
        f()
    except ValueError:
        return True
    return False


def _selftest_body(check, scratch: str) -> None:
    D = Decimal
    ev = fixture_events(True)
    ol = {"refs": {x["ref"] for x in FIX_OPEN_LIST["objects"]}, "built": utc(FIX_OPEN_LIST["built"]), "status": "ok", "path": "fixture"}
    plan_dash = read_plan(FIX_PLAN_ROWS.format(m10="—"), "fixture")
    card = read_rate_card(RATE_CARD_FILE)
    R = compute(ev, ol, plan_dash, card, "2026-11-16", source={"kind": "events", "label": "the fixture"})
    a, b, c, d = R["a_licensable"], R["b_activity"], R["c_revenue"], R["d_potential"]

    # (a)
    check("(a) licensable now: A1 A10 A12 A2 A3 A4 A9 - 7 of the 12 real objects", a["refs"] == ["A1", "A10", "A12", "A2", "A3", "A4", "A9"] and a["collection"] == 12)
    check("(a) left out: the test record (9 events), the information entry and the pool object",
          R["left_out"] == {"test_records": 1, "information_entries": 1, "pool_objects": 1, "test_record_events": 9})
    check("(a) share 7/12 = 58.33 %; of which published 2 (A1, A3); public domain text 9", a["share_pct"] == "58.33" and a["published"] == 2 and a["public_domain_text"] == 9)
    wk = {w["week"]: (w["added"], w["total"]) for w in a["weekly"]}
    check("(a) per week: W41 +4 (photograph second, the list's build time, 22:30 UTC Sunday = Monday in Paris), W42 +3 (text second, both at once, again)",
          wk.get("2026-W41") == (4, 4) and wk.get("2026-W42") == (3, 7))
    check("(a) the weeks run on to today with measured zeros (W43-W47), and add up to today's count",
          [w["week"] for w in a["weekly"]] == ["2026-W41", "2026-W42", "2026-W43", "2026-W44", "2026-W45", "2026-W46", "2026-W47"]
          and a["weekly"][-1]["total"] == a["count"] and all(w["added"] == 0 for w in a["weekly"][2:]))
    check("(a) A4 counts once, in the week it became licensable again; A7 (licensable once) is lost, in no week", a["lost_refs"] == ["A7"])
    check("(a) A10 is dated by the open-licence list's build time (its decision came first)", a["dated_by_open_list"] == 1 and a["undated"] == 0)
    st = licensable_since("A12", by_object(ev)["A12"], ol["refs"], ol["built"])
    check("(a) Paris date: 2026-10-04 22:30 UTC is 5 Oct in Paris (CEST), week 41", paris(st["since"]).date().isoformat() == "2026-10-05"
          and week_of(paris(st["since"]).date())[0] == "2026-W41")
    check("(a) Paris date at the DST edges (25 Oct 00:59 UTC = 02:59 CEST; 01:00 UTC = 02:00 CET; 29 Mar 00:59 UTC = 01:59 CET)",
          paris(utc("2026-10-25T00:59:00Z")).strftime("%d %H:%M") == "25 02:59" and paris(utc("2026-10-25T01:00:00Z")).strftime("%d %H:%M") == "25 02:00"
          and paris(utc("2026-03-29T00:59:00Z")).strftime("%H:%M") == "01:59" and paris(utc("2026-03-29T01:00:00Z")).strftime("%H:%M") == "03:00")
    check("(a) 'libre de droits' alone does not clear a photograph (the board's words), A8 not licensable", "A8" not in a["refs"])

    # the board's own definition, proven on the fixture
    try:
        ns, version = load_workbench(WORKBENCH_MAIN)
        loaded = True
    except Exception as ex:
        ns, version, loaded = None, str(ex), False
    check(f"board: the Workbench's read model loads from main.py ({version})", loaded)
    if loaded:
        f = workbench_figures(ns, ev, ol["refs"])
        check("board: BOARD_SETS['licensable'] gives the same 7 references as the report", f["licensable"] == a["refs"])
        check("board: BOARD_SETS['licensable-public'] and 'lic-pd' agree (2 and 9)", len(f["licensable_published"]) == a["published"] and f["public_domain_text"] == a["public_domain_text"])
        mism = 0
        for ref, evs in by_object(ev).items():
            for k in range(1, len(evs) + 1):
                part = json.loads(json.dumps(evs[:k]))
                ns["_open_refs"] = set(ol["refs"])
                wb = ns["fold"](part)[0][ref].get("licensable")
                mine = is_licensable(fold_object(ref, evs[:k]), ol["refs"])
                mism += (bool(wb) != bool(mine))
        check(f"board: after every event of every fixture object, is_licensable agrees with main.py's fold (0 differences of {len(ev)})", mism == 0)
        bc = board_check(R, ev, ol["refs"], WORKBENCH_MAIN)
        check(f"board: all {len(bc['figures'])} compared figures agree with main.py's own code (activity with the test records out)", bc["status"] == "agree")
        check("board: the v5.35-style tiles count the test record's request too (11 there, 10 here) - and the report says so",
              bc["board_requests_with_test_records"] == 11 and any("also count test records" in l for l in console({**R, "board_check": bc})))
    # (b)
    check("(b) requests 10 · assessed 9 · not yet assessed 1", (b["requests"], b["assessed"], b["not_assessed"]) == (10, 9, 1))
    check("(b) assessed as: open access 2 · rate card 5 · referred 1 · not licensable 1",
          b["assessed_by_tier"] == {"OPEN_ACCESS": 2, "RATE_CARD": 5, "REFERRED": 1, "NOT_LICENSABLE": 1})
    check("(b) issued 6: free 2 (open access, by the assistant) · paid 4 (rate card, signed)",
          (b["issued"], b["issued_free"], b["issued_paid"], b["issued_by_assistant"], b["issued_by_person"]) == (6, 2, 4, 2, 4)
          and b["issued_by_tier"] == {"OPEN_ACCESS": 2, "RATE_CARD": 4})
    check("(b) declined 1 · revoked 1 (the open licence after the re-decision) · waiting for a person 1", (b["declined"], b["revoked"], b["waiting_for_a_person"]) == (1, 1, 1))
    check("(b) fees at the rate card €490.00 (40 + 60 + 30 + 360; the free and the revoked count nothing)", b["fees_eur"] == "490.00")
    rp = b["fees_repriced_at_rate_card"]
    check("(b) the 4 paid fees are today's rate card (licensing.price re-applied)", card is not None and rp["checked"] == 4 and rp["agree"] == 4)
    check("(b) request -> licence path by path, each its own true median as the board's two tiles: issued by the assistant 0.0 h (n 2), signed by a person 16.0 h (n 4: 4, 6, 26 and 30 h - the mean of the middle two); no figure over both paths",
          b["hours_by_assistant"] == 0.0 and b["n_by_assistant"] == 2 and b["hours_by_person"] == 16.0 and b["n_by_person"] == 4
          and not any(k.startswith("median_hours") for k in b))
    check("(b) the test record's request is left out (1)", b["test_record_requests_left_out"] == 1)
    try:
        licmod = load_module("_licensing_report_licensing", os.path.join(REPO, "src", "agents", "licensing.py"))
        combos = [(u, f, t, m) for u in ("editorial", "catalogue", "commercial", "advertising", "film_tv", "personal", "unknown")
                  for f in ("web", "print", "high_resolution", None) for t in ("france", "eu", "world", "mars") for m in (0, 12, 36, 48)]
        same = bool(card) and all(card_fee(card, *c) == money(licmod.price(card, *c)[0]) for c in combos)
    except Exception:
        combos, same = [], False
    check(f"(b) the rate-card pricing here is src/agents/licensing.price's, on {len(combos)} combinations", same)
    if card:
        card2 = json.loads(json.dumps(card)); card2["tiers"]["catalogue"]["print"] = 45
        rp2 = compute(ev, ol, plan_dash, card2, "2026-11-16")["b_activity"]["fees_repriced_at_rate_card"]
        check("(b) a fee that is no longer the card's is named (catalogue print 40.00 vs 45.00)", rp2["agree"] == 3 and rp2["differ"][0]["card"] == "45.00")
    # (c)
    check("(c) invoices 3 (the test record's left out): net 450.00 + VAT 90.00 = 540.00", c["status"] == "measured" and
          (c["invoices"], c["net_eur"], c["vat_eur"], c["total_eur"]) == (3, "450.00", "90.00", "540.00"))
    check("(c) payments 2: 172.00 · outstanding 368.00 · overdue 36.00 (1) · settled 1",
          (c["payments"], c["received_eur"], c["outstanding_eur"], c["overdue_eur"], c["overdue_invoices"], c["settled"]) == (2, "172.00", "368.00", "36.00", 1, 1))
    check("(c) received excl. VAT pro rata 143.33 (60.00 + 100.00 x 360/432 = 83.33)", c["received_excl_vat_eur"] == "143.33")
    check("(c) a part payment due today is not overdue; due yesterday is", {i["no"]: i["state"] for r in [fold_object("A3", by_object(ev)["A3"]), fold_object("A2", by_object(ev)["A2"])]
                                                                          for i in invoices_of(r, "2026-11-16")} == {"MNAR-LIC-000004": "part", "MNAR-LIC-000003": "overdue"})
    check("(c) the free licence produces no invoice and is not flagged; the paid licence signed before v5.36 is (1, €40.00)",
          c["paid_licences_without_invoice"] == 1 and c["paid_licences_without_invoice_eur"] == "40.00")
    check("(c) VAT to the cent on 3 of 3 invoices; numbering 1-4 continuous, one on a test record",
          c["vat_check"] == {"checked": 3, "agree": 3, "differ": []} and c["numbering"]["continuous"] and c["numbering"]["on_test_records"] == 1)
    R0 = compute(fixture_events(False), ol, plan_dash, card, "2026-11-16", source={"kind": "events", "label": "the fixture"})
    c0 = R0["c_revenue"]
    check("(c) no invoice events yet: 'not measured', every amount null - never a zero",
          c0["status"] == "no_invoice_events" and all(c0[k] is None for k in ("invoices", "net_eur", "vat_eur", "total_eur", "payments", "received_eur", "outstanding_eur")))
    check("(c) ... and it says so plainly, with the paid licences not yet invoiced (4, €490.00)", "not live" in c0["message"]
          and c0["paid_licences_without_invoice"] == 4 and c0["paid_licences_without_invoice_eur"] == "490.00")
    out0 = "\n".join(console(R0))
    check("(c) the console says NOT MEASURED YET and shows no revenue amount", "NOT MEASURED YET" in out0 and "Invoices issued" not in out0 and "€0.00" not in out0)
    md0 = markdown(R0)
    check("(c) the appendix says 'Not measured yet' and the slide sentence makes no revenue claim", "Not measured yet" in md0 and "invoiced and" not in R0["slide_sentence"])
    ev_t = [e for e in fixture_events(True) if not (e["type"] in INVOICE_EVENTS and e["objectId"] != "SYN-0001")]
    ct = compute(ev_t, ol, plan_dash, card, "2026-11-16")["c_revenue"]
    check("(c) an invoice on a test record only: the collection's revenue is still not measured, and the build is seen live",
          ct["status"] == "no_invoice_events" and ct["invoices"] is None and "invoicing is live" in ct["message"])
    bad = []
    b1 = _Obj("B1", bad); b1.add("ObjectRegistered", "2026-10-16T08:00:00Z", isSynthetic=False)
    b1.add("InvoiceIssued", "2026-10-16T09:00:00Z", invoice_no="MNAR-LIC-000001", invoice_seq=1, licence_id="L1", net="33.33", vat_rate="20", vat="6.66", total="39.99", due_date="2026-11-15")
    b1.add("PaymentReceived", "2026-10-17T09:00:00Z", invoice_no="MNAR-LIC-000009", invoice_seq=9, licence_id="L9", amount="10.00", date="2026-10-17")
    b2 = _Obj("B2", bad); b2.add("ObjectRegistered", "2026-10-16T08:00:00Z", isSynthetic=False)
    b2.add("InvoiceIssued", "2026-10-16T10:00:00Z", invoice_no="MNAR-LIC-000001", invoice_seq=1, licence_id="L2", net="10.00", vat_rate="20", vat="2.00", total="12.00", due_date="2026-11-15")
    b2.add("InvoiceIssued", "2026-10-16T11:00:00Z", invoice_no="MNAR-LIC-000004", invoice_seq=4, licence_id="L3", net="10.01", vat_rate="5.5", vat="0.55", total="10.56", due_date="2026-11-15")
    b3 = _Obj("B3", bad); b3.add("ObjectRegistered", "2026-10-16T08:00:00Z", isSynthetic=False)
    rq = b3.add("LicenceRequested", "2026-10-16T08:00:00Z", use="editorial", format="print", territory="france", duration_months=36)
    b3.add("LicenceAssessed", "2026-10-16T08:00:10Z", tier="RATE_CARD", fee_eur=60.0, issued_by_rule=False, needs_human=True, request_seq=rq)
    b3.add("LicenceIssued", "2026-10-16T09:00:00Z", licence_id="LIC-B3-0004", tier="RATE_CARD", fee_eur=60.0, request_seq=rq, issued_by_rule=False)
    b3.add("LicenceRevoked", "2026-10-16T10:00:00Z", licence_id="LIC-B3-0004", reason="fixture")
    rq = b3.add("LicenceRequested", "2026-10-16T11:00:00Z", use="editorial", format="web", territory="france", duration_months=36)
    b3.add("LicenceAssessed", "2026-10-16T11:00:10Z", tier="NOT_LICENSABLE", fee_eur=0.0, issued_by_rule=False, needs_human=False, request_seq=rq)
    Rb = compute(bad, None, plan_dash, None, "2026-10-20")
    cb = Rb["c_revenue"]
    check("(b) a revoked paid licence counts no fee and asks for no invoice; an answer that needs no person does not wait (as the board)",
          (Rb["b_activity"]["fees_eur"], Rb["b_activity"]["revoked"], Rb["b_activity"]["issued_paid"], cb["paid_licences_without_invoice"],
           Rb["b_activity"]["waiting_for_a_person"]) == ("0.00", 1, 1, 0, 0)
          and (not loaded or board_check(Rb, bad, set(), WORKBENCH_MAIN)["status"] == "agree"))
    check("(c) a VAT that is off by a cent is named (33.33 at 20 % is 6.67, not 6.66); 10.01 at 5.5 % = 0.55 passes", cb["vat_check"]["differ"] == ["MNAR-LIC-000001"] and cb["vat_check"]["agree"] == 2)
    check("(c) numbering: the duplicate 1 and the gap 2-3 are named; a payment for no known invoice is counted apart",
          cb["numbering"]["duplicates"] == [1] and cb["numbering"]["gaps"] == [2, 3] and not cb["numbering"]["continuous"] and cb["unmatched_payments"] == 1)
    check("VAT with Decimal to the cent: 60.00 -> 12.00; 33.33 -> 6.67; 10.01 at 5.5 % -> 0.55; 0.05 at 10 % -> 0.01; 1.005 -> 1.01",
          (vat_of("60.00", "20"), vat_of("33.33", "20"), vat_of("10.01", "5.5"), vat_of("0.05", "10"), money("1.005")) == (D("12.00"), D("6.67"), D("0.55"), D("0.01"), D("1.01")))
    check("money: 0.1 + 0.2 = 0.30 exactly (a float would not), total = net + VAT", money(0.1) + money(0.2) == D("0.30") and 0.1 + 0.2 != 0.3
          and money("360.00") + vat_of("360.00", "20") == D("432.00"))
    # (d)
    check("(d) v1.2 share 7/12 x 600,000 = 350,000 objects x the base yield (181,000 / 125,000 = €1.448) = €506,800 a year, about €506,000 (rounded down); low €371,875, high €816,666 - never rounded up",
          d["objects_at_scale"] == "350000" and d["yield_eur_per_image_year"] == "1.44" and d["potential_eur_year"] == "506800" and d["potential_eur_year_about"] == "506000"
          and d["potential_eur_year_low"] == "371875" and d["potential_eur_year_high"] == "816666")
    check("(d) the 1 Oct count reproduces the artifact fix: 51/501 x 600,000 = 61,078 x €2.333 = €142,515", whole(D(51) / D(501) * BRIEF_OBJECTS) == "61,078"
          and whole(D(51) / D(501) * BRIEF_OBJECTS * D(3500000) / D(1500000)) == "142,515")
    ph = d.get("photographed") or {}
    L3 = {x["line"]: x for x in ph.get("lines", [])}
    check("(d) v1.2 three lines on the rights-ready share 9/12: today 8 % x 600,000 = 36,000 works -> low €38,250 / base €52,128 / high €83,999 (83,999.99, never rounded up)",
          L3["today"]["works_at_scale"] == "36000" and L3["today"]["eur_year"] == {"low": "38250", "base": "52128", "high": "83999"} and L3["today"]["photographed_pct"] == "8")
    check("(d) v1.2 the benchmark line: Paris Musées 413,302 of 1,000,000 = 41.3302 % -> 185,985 works, base €269,307; the whole collection -> 450,000 works, base €651,600, high €1,050,000",
          L3["benchmark"]["photographed_pct"] == "41.3302" and L3["benchmark"]["works_at_scale"] == "185985" and L3["benchmark"]["eur_year"]["base"] == "269307"
          and L3["whole"]["works_at_scale"] == "450000" and L3["whole"]["eur_year"] == {"low": "478125", "base": "651600", "high": "1050000"})
    check("(d) v1.2 each line labelled as in the deck: the rights-ready share measured by the system, the photographed share an assumption until the museum supplies it, the yield an estimate with three sources",
          ph["rights_ready_label"] == "measured by the system" and ph["photographed_label"].startswith("assumption: the museum supplies its figure")
          and L3["today"]["label"] == "ESTIMATE on a stated assumption" and L3["benchmark"]["label"] == "ESTIMATE - benchmark coverage"
          and "Rijksmuseum" in ph["yield_sources"]["base"] and "50 %" in ph["yield_sources"]["low"] and "Rapport d'activité 2022, p. 97" in ph["yield_sources"]["high"]
          and ph["label"].startswith("ESTIMATE"))
    sup = compute(ev, ol, plan_dash, card, "2026-11-16", photographed=parse_share("12%"))["d_potential"]["photographed"]["lines"][0]
    check("(d) v1.2 the museum's own figure replaces the assumption: --photographed-share 12% -> 54,000 works, base €78,192, labelled as supplied",
          sup["photographed_pct"] == "12" and sup["works_at_scale"] == "54000" and sup["eur_year"]["base"] == "78192" and sup["photographed_basis"] == "the museum's figure (supplied)")
    check("(d) v1.2 the share parser: 0.12, 12, 12% and 12,5 % read; 140 % refused",
          parse_share("0.12") == D("0.12") and parse_share("12") == D("0.12") and parse_share("12%") == D("0.12") and parse_share("12,5 %") == D("0.125")
          and _refuses(lambda: parse_share("140%")))
    a2 = R["a2_rights_ready"]
    check("(a2) v1.2 rights-ready 9 of 12 (public domain, no deposit), 7 licensable now, 2 waiting for a museum photograph (A6, A8), measured by the system",
          a2["rights_ready"] == 9 and a2["share"] == "9/12" and a2["licensable_now"] == 7 and a2["waiting_refs"] == ["A6", "A8"] and a2["label"] == "measured by the system")
    extra = [{"objectId": "ANS-1", "seq": 1, "type": "AnswerServed", "ts": "2026-11-10T10:00:00Z", "actor": {"type": "agent", "id": "echo"}, "payload": {"cited": ["A6", "A6x"]}},
             {"objectId": "ANS-2", "seq": 1, "type": "AnswerServed", "ts": "2026-11-10T10:01:00Z", "actor": {"type": "agent", "id": "echo"}, "payload": {"cited": ["A6"]}},
             {"objectId": "A8", "seq": 90, "type": "LoanRequested", "ts": "2026-11-11T10:00:00Z", "actor": {"type": "person", "id": "x"}, "payload": {"borrower": "B"}}]
    nx = compute(ev + extra, ol, plan_dash, card, "2026-11-16")["a2_rights_ready"]["photograph_next"]
    nx2 = compute(ev + extra + [{"objectId": "A8", "seq": 91, "type": "Published", "ts": "2026-11-12T10:00:00Z", "actor": {"type": "system", "id": "saga"}, "payload": {}}],
                  ol, plan_dash, card, "2026-11-16")["a2_rights_ready"]["photograph_next"]
    check("(a2) v1.2 photograph next: the guide's citations rank A6 (2 questions) before A8 (a loan request); published ranks first (A8 once published)",
          [(x["objectId"], x["visitor_questions"], x["loan_requests"]) for x in nx] == [("A6", 2, 0), ("A8", 0, 1)] and [x["objectId"] for x in nx2] == ["A8", "A6"])
    # (c2) v1.2 (unit 42, brief step 8): loans and partnerships, beside the licences
    HC = {"type": "person", "id": "head@demo", "display": "Head of Collections Fixture", "roles": ["HeadOfCollections"]}
    le = lambda ref, n, t, **p: {"objectId": ref, "seq": n, "type": t, "ts": f"2026-11-12T10:{n:02d}:00Z", "actor": HC if n > 2 else SYSTEM, "payload": p}
    reg = lambda ref: [le(ref, 1, "ObjectRegistered", inventory=ref, museum="MNAR"), le(ref, 2, "MetadataImported", record={"title": f"Œuvre {ref}"})]
    tm = lambda ref, n, basis, amt: le(ref, n, "LoanTermsRecorded", request_seq=3, basis=basis, amount_eur=amt, partner="MBA Lyon", period_from="2027-01-10",
                                       period_to="2027-04-30", agreement_url="https://x.sharepoint.com/c.pdf")
    pt = lambda ref, n, v, members, income: le(ref, n, "PartnershipRecorded", partnership_id="PTN-1", version=v, name="Paysages", partner="MBA Lyon",
                                               period_from="2027-01-01", period_to="2029-12-31", income_eur=income, agreement_url="https://x.sharepoint.com/p.pdf",
                                               members=[{"ref": r, "request_seq": 3} for r in members], recorded_at=f"2026-11-12T10:{n:02d}:00Z")
    req = lambda ref: [le(ref, 3, "LoanRequested", borrower="MBA Lyon", country="France"), le(ref, 4, "LoanAgreed", request_seq=3, borrower="MBA Lyon")]
    loans = (reg("L1") + req("L1") + [tm("L1", 5, "fee", "2500.00"), tm("L1", 6, "fee", "3000.50"), pt("L1", 7, 1, ["L1", "L2"], "450000.00"), pt("L1", 8, 2, ["L1", "L3"], "600000.00")]
             + reg("L2") + req("L2") + [tm("L2", 5, "cost-recovery", "1200.00"), pt("L2", 7, 1, ["L1", "L2"], "450000.00"), pt("L2", 8, 2, ["L1", "L3"], "600000.00")]
             + reg("L3") + req("L3") + [pt("L3", 8, 2, ["L1", "L3"], "600000.00")]
             + reg("L4") + [le("L4", 3, "LoanRequested", borrower="X"), le("L4", 4, "LoanDeclined", request_seq=3, reason="r"), tm("L4", 5, "fee", "999.00")])
    RL = compute(ev + loans, ol, plan_dash, card, "2026-11-16")
    c2, c20 = RL["c2_loans"], R["c2_loans"]
    check("(c2) nothing recorded is never a zero: the fixture has no loan, so the report says 'tracked' and every amount is None",
          c20["status"] == "no_agreed_loans" and all(c20[k] is None for k in ("fees_eur", "cost_recovered_eur", "partnership_income_eur", "partnership_per_year_eur"))
          and any("TRACKED - no loan agreed yet" in l for l in console(R)) and "**Tracked** — no loan agreed yet" in markdown(R))
    check("(c2) recorded money only: fees 3000.50 (the later terms replace the earlier) and costs recovered 1200.00 on 2 of 3 agreed loans; a declined request's terms count nothing",
          (c2["status"], c2["agreed"], c2["terms_recorded"], c2["terms_missing"], c2["fees_eur"], c2["cost_recovered_eur"], c2["no_charge"]) == ("measured", 3, 2, 1, "3000.50", "1200.00", 0))
    check("(c2) a partnership counts once, at its latest version: 600000.00 over 2027-2029 = 200000.00 a year (calendar years: the leap day changes nothing), 2 loans",
          [(p["partnership_id"], p["version"], p["income_eur"], p["per_year_eur"], p["loans"]) for p in c2["partnerships"]] == [("PTN-1", 2, "600000.00", "200000.00", 2)]
          and (c2["partnership_income_eur"], c2["partnership_per_year_eur"], c2["partnership_loans"]) == ("600000.00", "200000.00", 2))
    check("(c2) the yearly figure rounds down to the cent and needs two dates in order",
          per_year_eur("1000.00", "2027-01-01", "2027-01-03") == "121666.66" and per_year_eur("1", "2027-01-03", "2027-01-01") is None and per_year_eur("1", "", "2027-01-01") is None)
    if loaded:
        bl = board_check(RL, ev + loans, ol["refs"], WORKBENCH_MAIN)
        named = {g["figure"]: g for g in bl["figures"]}
        check(f"(c2) board: the loan money agrees with Workbench v5.40's own code - {len(bl['figures'])} figures, the 5 loan ones included",
              bl["status"] == "agree" and all(k in named for k in ("agreed loans with terms recorded", "loan fees recorded", "costs recovered on loans", "partnerships", "partnership income recorded"))
              and named["partnership income recorded"]["board"] == "600000.00")
        check("(c2) the replicas agree with main.py: the yearly figure on 6 periods, and each object's terms and partnership",
              all(per_year_eur(a, f, t) == ns["per_year_eur"](a, f, t) for a, f, t in (("600000.00", "2027-01-01", "2029-12-31"), ("1000.00", "2027-01-10", "2027-04-30"),
                  ("100.00", "2028-02-29", "2029-02-27"), ("5", "2027-01-01", "2027-01-01"), ("5", "2027-02-01", "2027-01-01"), ("5", None, "2027-01-01")))
              and all([((q["terms"] or {}).get("amount_eur"), (q["partnership"] or {}).get("version")) for q in loans_of(fold_object(r, by_object(loans)[r]))]
                      == [((q.get("terms") or {}).get("amount_eur"), (q.get("partnership") or {}).get("version"))
                          for q in ns["loan_requests"](ns["fold"](sorted(by_object(loans)[r], key=lambda e: int(e["seq"])))[0][r])] for r in ("L1", "L2", "L3", "L4")))
    check("(c2) the console and the markdown show the loan money and the partnership, beside the licences, before the estimate",
          any("Loan fees €3,000.50 · costs recovered €1,200.00" in l for l in console(RL)) and "| Paysages (PTN-1, v2) | MBA Lyon | 2027-01-01 to 2029-12-31 | €600,000.00 | €200,000.00 | 2 |" in markdown(RL)
          and markdown(RL).index("## (c2)") < markdown(RL).index("## (d)"))
    dep = [{"objectId": "A6", "seq": 95, "type": "RightsDetermined", "ts": "2026-11-12T11:00:00Z", "actor": {"type": "agent", "id": "cachet"},
            "payload": {"rights_status": "PUBLIC_DOMAIN", "rule": "R4", "basis": {"deposit": "dépôt de l'Etat"}, "media_licence_code": "MEDIA_SEPARATE"}}]
    a2d = compute(ev + dep, ol, plan_dash, card, "2026-11-16")["a2_rights_ready"]
    check("(a2) v1.2 a public-domain deposit is not rights-ready (a paid licence is the owner's): counted apart",
          a2d["rights_ready"] == 8 and a2d["public_domain_deposits"] == 1 and "A6" not in a2d["waiting_refs"])
    own = [{"objectId": "A8", "seq": 96, "type": "RightsDetermined", "ts": "2026-11-12T12:00:00Z", "actor": {"type": "agent", "id": "cachet"},
            "payload": {"rights_status": "PUBLIC_DOMAIN", "rule": "R4", "basis": {}, "media_licence_code": "MEDIA_SEPARATE", "media_cleared": True, "media_rights_holder": "museum"}}]
    a2o = compute(ev + own, ol, plan_dash, card, "2026-11-16")
    check("(a2) v1.2 a museum photograph cleared by Cachet v0.6 makes the work licensable: it leaves the waiting list and joins (a)",
          "A8" in a2o["a_licensable"]["refs"] and a2o["a2_rights_ready"]["waiting_refs"] == ["A6"])
    check("(a2) v1.2 visitor questions: read from a file of the guide's events, or said not read - never an error",
          read_visitor(None)["status"].startswith("not read") and read_visitor(os.path.join(scratch, "no-such.jsonl"))["status"].startswith("not read"))
    check("(d) labelled an ESTIMATE, not income; the base yield sourced (the Rijksmuseum, Pekel 2014); the plan's M15 (Rmn-Grand Palais, Rapport d'activité 2022, p. 97) read as the HIGH",
          d["label"] == "ESTIMATE - not income" and "Rijksmuseum" in d["yield_source"] and "Rapport d'activité 2022, p. 97" in d["yield_range"]["high"]["source"]
          and d["yield_range"]["high"]["read_from"] == "measurement plan M15" and d["yield_range"]["low"]["eur"] == "1.0625" and d["yield_range"]["base"]["eur"] == "1.4480")
    check("(d) M10 '—': not measured, payback not computed, the plan's date (20 Nov) given", d["payback"]["status"] == "not_measured"
          and d["payback"]["message"].startswith("not computed") and "20 Nov" in d["payback"]["message"] and "payback_days_per_licensable_asset" not in d["payback"])
    p_eur = compute(ev, ol, read_plan(FIX_PLAN_ROWS.format(m10="**20 Nov:** €0.07 per record (the bill)")), None, "2026-11-16")["d_potential"]["payback"]
    check("(d) M10 €0.07 per record: payback 0.07 / 1.448 = 0.048 years, 17 days (17.6, rounded down); 30 days counting every record", p_eur["status"] == "computed"
          and p_eur["payback_days_per_licensable_asset"] == "17" and p_eur["payback_days_all_records"] == "30")
    p_usd = compute(ev, ol, read_plan(FIX_PLAN_ROWS.format(m10="$0.08 per record catalogued")), None, "2026-11-16")["d_potential"]["payback"]
    check("(d) M10 in dollars without a rate: not converted, says what it needs", p_usd["status"] == "needs_rate" and "--eur-per-usd" in p_usd["message"])
    p_usd2 = compute(ev, ol, read_plan(FIX_PLAN_ROWS.format(m10="$0.08 per record catalogued")), None, "2026-11-16", "0.90", "2026-11-20")["d_potential"]["payback"]
    check("(d) M10 $0.08 at 0.90 €/$ (dated): €0.072, about 18 days (18.1, rounded down)", p_usd2["status"] == "computed" and p_usd2["cost_per_record_eur"] == "0.0720"
          and "2026-11-20" in p_usd2["conversion"] and p_usd2["payback_days_per_licensable_asset"] == "18")
    p_txt = compute(ev, ol, read_plan(FIX_PLAN_ROWS.format(m10="see the cost note")), None, "2026-11-16")["d_potential"]["payback"]
    check("(d) an M10 cell with no readable cost: said so, nothing computed", p_txt["status"] == "not_computed" and "see the cost note" in p_txt["message"])
    p_none = compute(ev, ol, read_plan(None), None, "2026-11-16")["d_potential"]
    check("(d) no plan: the reference yield is used and labelled; M10 unknown", p_none["yield_read_from"].startswith("built-in") and p_none["payback"]["status"] == "not_computed")
    try:
        with open(PLAN_FILE, encoding="utf-8") as fh:
            real_plan = read_plan(fh.read(), PLAN_FILE)
    except OSError:
        real_plan = read_plan(None)
    check("the repository's measurement plan parses: M10's Measured cell read; the yield is €3.5 M on 1.5 M images (2022, p. 97)",
          ((not os.path.exists(PLAN_FILE)) or (real_plan["m10"]["found"] and real_plan["yield"] is not None and real_plan["yield"]["revenue_eur"] == REF_YIELD["revenue_eur"]
          and real_plan["yield"]["images"] == REF_YIELD["images"] and real_plan["yield"]["page"] == "97")))
    empty = compute([], None, plan_dash, None, "2026-10-16")
    check("an empty store: nothing divided by zero, (d) not computed, (c) not measured", empty["a_licensable"]["share_pct"] is None
          and empty["d_potential"]["status"] == "not computed" and empty["c_revenue"]["status"] == "no_invoice_events")
    # reading: the store (faked) and the files
    calls = []

    class FakeContainer:
        def query_items(self, query, **kw):
            calls.append(("query", query, kw.get("enable_cross_partition_query")))
            return [dict(e, _rid="x", _etag="y") for e in ev[:3]]

        def __getattr__(self, name):
            calls.append(("write", name))
            raise AssertionError(f"the report may not call {name}")

    def fake_get_container(create=True):
        calls.append(("get_container", create))
        return FakeContainer()
    got = read_store(fake_get_container)
    check("store: get_container(create=False), one SELECT * FROM c across partitions, no write; Cosmos fields dropped",
          calls == [("get_container", False), ("query", "SELECT * FROM c", True)] and got == ev[:3])
    import inspect
    try:
        le = load_module("_licensing_report_load_events", os.path.join(REPO, "data", "load_events.py"))
        sig_ok = "create" in inspect.signature(le.get_container).parameters
    except Exception:
        sig_ok = False
    check("store: data/load_events.py's get_container takes create (imported without touching Azure)", sig_ok)
    p_jsonl, p_gz, p_json, p_wrap = (os.path.join(scratch, n) for n in ("e.jsonl", "events-2026-10-16.jsonl.gz", "e.json", "w.json"))
    with open(p_jsonl, "w", encoding="utf-8") as fh:
        fh.write("\n".join(json.dumps(e, ensure_ascii=False) for e in ev) + "\n")
    with gzip.open(p_gz, "wt", encoding="utf-8") as fh:
        fh.write("\n".join(json.dumps(e, ensure_ascii=False) for e in ev) + "\n")
    with open(p_json, "w", encoding="utf-8") as fh:
        json.dump(ev, fh, ensure_ascii=False)
    with open(p_wrap, "w", encoding="utf-8") as fh:
        json.dump({"events": ev}, fh, ensure_ascii=False)
    check("events file: .jsonl, .jsonl.gz (the nightly export), a JSON list and {events: [...]} read the same",
          read_events_file(p_jsonl) == ev and read_events_file(p_gz) == ev and read_events_file(p_json) == ev and read_events_file(p_wrap) == ev)
    with open(p_jsonl + "1", "w", encoding="utf-8") as fh:
        fh.write(json.dumps(ev[0]) + "\n")
    check("events file: a one-line JSON Lines file is one event", read_events_file(p_jsonl + "1") == ev[:1])
    global BACKUP_DIR
    saved_backup, BACKUP_DIR = BACKUP_DIR, scratch
    try:
        found = find_events_file("events-2026-10-16.jsonl.gz")
    finally:
        BACKUP_DIR = saved_backup
    check("events file: a bare name is found in data\\backup", os.path.samefile(found, p_gz))
    # the command line, end to end, from files
    p_list, p_plan, p_js, p_md = (os.path.join(scratch, n) for n in ("open.json", "plan.md", "r.json", "r.md"))
    with open(p_list, "w", encoding="utf-8") as fh:
        json.dump(FIX_OPEN_LIST, fh)
    with open(p_plan, "w", encoding="utf-8") as fh:
        fh.write(FIX_PLAN_ROWS.format(m10="—"))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = main(["--events-file", p_jsonl, "--open-licence", p_list, "--plan", p_plan, "--today", "2026-11-16", "--json", p_js, "--md", p_md])
    text = buf.getvalue()
    check("command line: --events-file --json --md exits 0 and writes both files", code == 0 and os.path.exists(p_js) and os.path.exists(p_md))
    with open(p_js, encoding="utf-8") as fh:
        J = json.load(fh)
    with open(p_md, encoding="utf-8") as fh:
        MD = fh.read()
    check("--json: the four parts, each labelled (measured / ESTIMATE - not income), the same numbers",
          J["a_licensable"]["label"] == "measured" and J["d_potential"]["label"] == "ESTIMATE - not income" and J["a_licensable"]["count"] == 7
          and J["c_revenue"]["net_eur"] == "450.00" and J["b_activity"]["fees_eur"] == "490.00")
    check("--md: the deck's appendix carries the four parts, the estimate's label and source, the slide sentence",
          all(s in MD for s in ("## (a)", "## (a2)", "## (b)", "## (c)", "## (d)", "ESTIMATE, not income", "Rapport d'activité 2022, p. 97", "Rijksmuseum", "## Slide sentence",
                                "| today | 8 % |", "**€52,128**")))
    check("no personal data: no requester, licensee or officer name in the console, the JSON or the appendix",
          not any(n in blob for n in FIX_NAMES for blob in (text, json.dumps(J, ensure_ascii=False), MD)))
    check("console: the estimate is labelled, the arithmetic shown in exact factors, the board check reported",
          "[ESTIMATE - not income]" in text and "7 ÷ 12 × 600,000 × 181,000 ÷ 125,000 = €506,800 a year" in text and "Board check:" in text
          and "(a2) Rights-ready, waiting for a museum photograph  [measured by the system]" in text and "9 ÷ 12 rights-ready × 8.00 % photographed × 600,000 = 36,000 works" in text)
    s = R["slide_sentence"]
    check("slide sentence: the measured numbers and the estimate, the estimate called 'not income'",
          "7 of the 12 works" in s and "€450.00 invoiced" in s and "about €506,000 a year" in s and "not income we promise" in s
          and "Rights-ready today: 9 of 12 works" in s and "8 % of the collection, about €52,128 a year" in s)


# ----------------------------------------------------------------------------- main
def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", default="report", choices=("report", "selftest"))
    ap.add_argument("--events-file")
    ap.add_argument("--json", nargs="?", const="", default=None, metavar="FILE")
    ap.add_argument("--md", nargs="?", const="", default=None, metavar="FILE")
    ap.add_argument("--open-licence", default=OPEN_LICENCE_FILE)
    ap.add_argument("--plan", default=PLAN_FILE)
    ap.add_argument("--rate-card", default=RATE_CARD_FILE)
    ap.add_argument("--today", help="the Paris date to read 'overdue' and the current week against (default: today)")
    ap.add_argument("--eur-per-usd", help="only when M10 is measured in dollars: the rate, with --rate-date")
    ap.add_argument("--rate-date")
    ap.add_argument("--photographed-share", help="v1.2: the museum's photographed share (0.12, 12 or 12%%); default 8%% labelled an assumption")
    ap.add_argument("--visitor-events", help="v1.2: a file of the guide's events (.jsonl, .jsonl.gz or .json): AnswerServed citations as a signal")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    today = a.today or paris_today()
    try:
        if a.events_file:
            path = find_events_file(a.events_file)
            events, source = read_events_file(path), {"kind": "events-file", "path": path, "label": f"the events file {os.path.basename(path)}"}
        else:
            events, source = store_events(), {"kind": "store", "label": "the event store (read-only)"}
    except FileNotFoundError as ex:
        print(f"not found: {ex}"); return 1
    except Exception as ex:
        print(f"could not read the events ({type(ex).__name__}: {str(ex)[:200]})")
        print("on the dev box: az login, then again - or offline: python licensing_report.py --events-file <last night's export>")
        return 1
    try:
        with open(a.plan, encoding="utf-8") as fh:
            plan = read_plan(fh.read(), a.plan)
    except OSError:
        plan = read_plan(None, a.plan)
    open_list = read_open_list(a.open_licence)
    try:
        photographed = parse_share(a.photographed_share) if a.photographed_share else None
    except ValueError as ex:
        print(f"--photographed-share: {ex}"); return 1
    visitor = read_visitor(a.visitor_events, store=not a.events_file)
    R = compute(events, open_list, plan, read_rate_card(a.rate_card), today, a.eur_per_usd, a.rate_date, source, photographed, visitor)
    R["board_check"] = board_check(R, events, open_list["refs"])
    print("\n".join(console(R)))
    written = []
    if a.json is not None:
        p = a.json or f"licensing-report-{today}.json"
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(R, fh, ensure_ascii=False, indent=1, default=str)
        written.append(p)
    if a.md is not None:
        p = a.md or f"licensing-report-{today}.md"
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(markdown(R))
        written.append(p)
    print("\n" + (f"written: {', '.join(written)}" if written else "next: python licensing_report.py --json --md   (the files for the deck's appendix)"))
    return 2 if R["board_check"]["status"] == "mismatch" else 0


if __name__ == "__main__":
    sys.exit(main())
