"""trace_v0.py - Trace, the provenance research assistant (L2: recommends, never decides) - v0 scaffold, 5 Oct 2026.

What v0 does, deterministically (v1.0, 21 Oct 2026: the model-based reading of free text is trace_model.py, behind TRACE_MODEL -
research() below; with the switch off nothing here changes):
  1 gather     the museum's own text: history, former owners, acquisition, inscriptions (the primary sources - grade 'assuré')
  2 search     the national catalogue by what the object IS - title + maker (trace_sources.consult; never a reference)
  3 match      one record, same title and maker (trace_sources.best_match) - a near miss is a gap, never a guess
  4 chain      links from the texts: each ';'-separated passage of a history / former-owners field is one link, with its source
               sentence, its source (museum record = assuré · national record = probable, cited) and its years
  5 gaps       years between consecutive dated links wider than GAP_YEARS; the 1933-1945 window flagged when a gap or a watch term
               (saisie, spoliation, vente forcée, aryanisation, confiscation, MNR, ERR) touches it
  6 grade      assuré · probable · incomplet - the object's grade is its weakest link
  7 unavailable (design note §2b): a source that did not answer is recorded as NOT CONSULTED with the time - never as 'not found';
               the chain is still delivered from the museum's text, marked 'unverified externally'; the host schedules the retries
               (TRACE_RETRY_SCHEDULE, default 1h,24h,24h; the demo uses 1m,2m,5m) and after the last one the curator gets the
               'Try the research again' button. Nothing here invents an owner: no link without a source sentence.
Events (payload shapes the Workbench and the scorer read): ProvenanceAssessed {chain, gaps, grade, watch, sources_consulted,
  external_status, image_used, version} · ProvenanceDeferred {attempt, source, reason, retry_after, final}.
  v1.0, with TRACE_MODEL on: ProvenanceAssessed also carries runtime, model_status, model_version, model_links (each with its
  quote), name_proposals, leads, suggestions, dropped, rules_only and model_usage (trace_model.py); v1.1 adds origin and
  standard_text; older events stay as they are.
Try by hand (dev box):  python src\\agents\\trace_v0.py --title "Lion au serpent" --author "Barye" --history "Commande de l'Etat, 1835 ; dépôt au musée, 1902"
"""
import argparse, datetime, json, os, re

VERSION = "trace-v1.2.2-2026-10-22"   # v1.2.2 (22 Oct 2026, unit 52e - 52d's live re-measure, 17:00: the judge found 26 of 29 links supported, 89.6 %, M13 (c)'s 90 % missed by one link; the three not supported were roles): with TRACE_MODEL on, a deposit and a restitution say which side the holder is on - received_on_deposit or deposited, returned or received_back (trace_model.ROLES, 18; the rules check reads « déposé au X », « déposé par Y », « restitué par X », « restitué à Y »); the prompt v1.2.2 gives INPUTS.md's three cases as its examples. TRACE_MODEL stays off until Alex's re-measure.
# v1.2.1 line kept: VERSION = "trace-v1.2.1-2026-10-22"   # v1.2.1 (22 Oct 2026, unit 52d - 52c's live re-measure: known links 16 of 25, 8 of the 9 "holder not in the quote" drops a holder written with a leading article, « le musée du Louvre » against the quote's « au musée du Louvre »): with TRACE_MODEL on, rule 1 tolerates ONE leading article - the link kept with the holder as the quote writes it, and counted (trace_model.keep_link, holder_article_dropped); the prompt v1.2.1 asks for the holder as the quote writes it. TRACE_MODEL stays off until Alex's re-measure.
# v1.2 line kept: VERSION = "trace-v1.2-2026-10-22"   # v1.2 (22 Oct 2026, unit 52c): with TRACE_MODEL on, every link's role comes from a closed list (trace_model.ROLES, one line each in the prompt) and a rule checks it against the quote's own words - the quote's role, or « role not stated in the quote »; never a role the quote does not support (the judge of 22 Oct: 4 of 26 kept links had the wrong role, all in the MNR chains). TRACE_MODEL off = v0.4 exactly, as before.
# v1.1 line kept: VERSION = "trace-v1.1-2026-10-21"   # v1.1 (21 Oct 2026, unit 52b): with TRACE_MODEL on, the chain begins with the object's origin when a text states it (else an explicit first gap, "origin not documented", counted by the rules like any gap) and is written in the profession's form (standard_text, French and English); the model is called through the gateway only (no Foundry agent - Alex, 21 Oct 13:23)
# v1.0 line kept: VERSION = "trace-v1.0-2026-10-21"   # v1.0 (21 Oct 2026, unit 52): a model READS the texts Trace gathered and proposes links (each with its verbatim quote), name variants, leads and where to look next - trace_model.py; the code keeps only what it finds in a cited text, v0.4's rules decide on the merged chain (the grade can only stay or get weaker); OFF unless TRACE_MODEL is on (research() below) - off = v0.4 exactly
# v0.4 line kept: VERSION = "trace-v0.4-2026-10-20"   # v0.4 (20 Oct 2026, F-16 live: one miss, one false flag): a passage dated in 1933-1945 is flagged (a sale at Drouot in 1941 carried no watch term and left no gap); the inventory is read for the national recovered-works series (MNR, OAR, RFR); a holding in deposit is continuous custody, not a gap (a work deposited 1872-2008 was read as a gap)
# v0.3 line kept: VERSION = "trace-v0.3-2026-10-16"   # v0.3 (unit 14): the sources added on the Workbench's Sources page are consulted too - each matched on its own (the national match unchanged), its passages cited and marked "from a source on trial" while it is on trial; its silence is noted, never deferred
# v0.2 line kept: VERSION = "trace-v0.2-2026-10-06"   # v0.1: the national catalogue searched on the title alone · v0.2: several national records of one title and maker = no match (a person decides)
ACTOR = {"type": "agent", "id": "trace", "display": "Trace - assistant de recherche de provenance (niveau 2)"}
GAP_YEARS = 25
WATCH_TERMS = ("saisie", "saisi", "spoliation", "spolié", "vente forcée", "aryanisation", "confisqué", "confiscation", "mnr", "err ", "jeu de paume", "récupération artistique")
WINDOW = (1933, 1945)        # v0.4: the years whose changes of hands a person must read (the Washington Principles' period)
RECOVERED_SERIES = re.compile(r"\b(MNR|OAR|RFR)\s*\d", re.I)   # v0.4: inventories of the national recovered-works series (Rose-Valland)
CUSTODY = re.compile(r"\bd[ée]p[ôo]t\b|\bd[ée]pos[ée]e?s?\b|\ben d[ée]p[ôo]t\b", re.I)   # v0.4: a deposit is continuous custody until its next dated change
RETRY_SCHEDULE = os.environ.get("TRACE_RETRY_SCHEDULE", "1h,24h,24h")


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def years_in(s):
    return sorted(set(int(y) for y in re.findall(r"\b(1[0-9]{3}|20[0-9]{2})\b", s or "")))


def split_links(text: str) -> list[str]:
    """One link per passage: the catalogue's own punctuation (;) separates owners and transfers; a bracketed gap note stays a passage."""
    if not text:
        return []
    parts = [p.strip(" .") for p in re.split(r"\s*;\s*", text) if p and p.strip(" .")]
    return parts


def _words(s: str) -> set:
    return {w for w in re.sub(r"[^\w]+", " ", (s or "").lower()).split() if len(w) > 3 and w not in ("paris", "fictional", "collection", "galerie", "vente", "musée", "jusqu")}


def same_passage(a: str, b: str) -> bool:
    """Two passages say the same thing when they share the owner's name and the year(s): most of the shorter one's words
    (names, years) appear in the other - '(fictional)', 'Paris' and the catalogue's filler words do not count."""
    wa, wb = _words(a), _words(b)
    if not wa or not wb:
        return False
    small, big = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
    return len(small & big) / len(small) >= 0.7


def link_from(passage: str, source: dict, grade: str) -> dict:
    ys = years_in(passage)
    kind = ("gap_note" if re.search(r"\[.*\]|aucune trace|lacune|inconnu", passage, re.I) else
            "acquisition" if re.search(r"achat|acquis|don |legs|dation|dépôt|commande|entrée", passage, re.I) else
            "sale" if re.search(r"vente|adjug|enchères|galerie|marchand", passage, re.I) else "ownership")
    watch = [t.strip() for t in WATCH_TERMS if t in passage.lower()]
    watch += [f"daté {y} (1933-1945)" for y in ys if WINDOW[0] <= y <= WINDOW[1]]   # v0.4: a passage dated in the window is read by a person
    return {"text": passage, "kind": kind, "years": ys, "from": ys[0] if ys else None, "to": ys[-1] if ys else None,
            "source": source, "grade": "incomplet" if kind == "gap_note" else grade, "watch": watch}


def build_chain(notice: dict, national: dict | None, others: list | None = None) -> tuple[list, list, list]:
    """Links from the museum's own text first (assuré), then from the matched national record (probable, cited) when the museum's
    text has nothing on a period. Returns (chain, gaps, watch_hits).
    v0.3 (unit 14): `others` - records matched in sources added on the Sources page - add their passages the same way (probable, cited),
    with the source's name and, while it is on trial, trial=True: the Workbench says "from a source on trial"."""
    chain = []
    own = {"kind": "museum_record", "ref": notice.get("ref") or notice.get("inventory"), "field": None}
    for field in ("history", "former_owners", "acquisition", "inscription"):
        for p in split_links(str(notice.get(field) or "")):
            chain.append(link_from(p, dict(own, field=field), "assuré"))
    if national and national.get("record"):
        cite = national.get("citation") or {}
        nsrc = {"kind": "national_catalogue", "ref": cite.get("ref") or national.get("ref"), "url": cite.get("url"), "holder": national.get("holder"), "licence": cite.get("licence")}
        own_links = list(chain)
        for field in ("history", "former_owners", "acquisition"):
            for p in split_links(str(national["record"].get(field) or "")):
                if not any(same_passage(p, l["text"]) for l in own_links):   # the same passage in both texts is one link, the museum's
                    chain.append(link_from(p, dict(nsrc, field=field), "probable"))
    for other in others or []:                                          # v0.3: a source added on the Sources page
        if not other or not other.get("record"):
            continue
        cite = other.get("citation") or {}
        osrc = {"kind": "external_source", "source": cite.get("source"), "label": cite.get("label") or other.get("holder"), "trial": bool(cite.get("trial")),
                "ref": cite.get("ref") or other.get("ref"), "url": cite.get("url"), "holder": other.get("holder"), "licence": cite.get("licence")}
        known = list(chain)
        for field in ("history", "former_owners", "acquisition"):
            for p in split_links(str(other["record"].get(field) or "")):
                if not any(same_passage(p, l["text"]) for l in known):
                    chain.append(link_from(p, dict(osrc, field=field), "probable"))
    return chain_rules(chain, notice)


def chain_rules(chain: list, notice: dict) -> tuple[list, list, list]:
    """watch terms and the recovered-works inventory. build_chain ends with it (the same code, moved); trace_model runs it on the
    merged chain (v0.4's links + the links the model found by following leads)."""
    # order by first year when known; undated links keep their place at the end
    dated = sorted([l for l in chain if l["from"]], key=lambda l: l["from"])
    chain = dated + [l for l in chain if not l["from"]]
    gaps = []
    for a, b in zip(dated, dated[1:]):
        start, end = (a["to"] or a["from"]), b["from"]
        if CUSTODY.search(a["text"]):        # v0.4: held in deposit from that year until the next dated change - continuous custody, not a gap
            continue
        if end - start > GAP_YEARS:
            gaps.append({"from": start, "to": end, "years": end - start, "touches_1933_1945": start <= 1945 and end >= 1933})
    made = years_in(str(notice.get("date") or ""))
    if dated and made and dated[0]["from"] - made[0] > GAP_YEARS:
        gaps.insert(0, {"from": made[0], "to": dated[0]["from"], "years": dated[0]["from"] - made[0], "touches_1933_1945": made[0] <= 1945 and dated[0]["from"] >= 1933, "note": "between the making and the first known owner"})
    watch = {w for l in chain for w in l["watch"]}
    inv = RECOVERED_SERIES.search(str(notice.get("inventory") or ""))
    if inv:                                  # v0.4: an inventory of the recovered-works series is a 1933-1945 question by definition
        watch.add(f"inventaire {inv.group(1).upper()}")
    return chain, gaps, sorted(watch)


def years_agree(notice: dict, cand: dict) -> bool:
    """v0.3: a match from an added source must not contradict the museum's own date - when both give years and they share none, it is
    another cast, print or copy of the model (a museum's « Lion au serpent » of 1835 is not another collection's cast of 1832)."""
    ours, theirs = set(years_in(str(notice.get("date") or ""))), set(years_in(str(cand.get("date") or "")))
    return not (ours and theirs) or bool(ours & theirs)


def grade_of(chain: list, gaps: list, external_status: str) -> str:
    if not chain:
        return "incomplet"
    worst = "assuré"
    if gaps or any(l["grade"] == "incomplet" for l in chain):
        worst = "incomplet"
    elif any(l["grade"] == "probable" for l in chain) or external_status != "ok":
        worst = "probable"
    return worst


def default_hooks(consult=None, best_match=None, fetch=None):
    """The search, the match and the fetch assess() uses - trace_sources' own unless a test (or research()) passes its own.
    v1.0: moved out of assess() unchanged, so research() can keep each record it fetches for the model to read."""
    if consult is None or best_match is None:
        import trace_sources as ts
        consult = consult or (lambda q, title=None: ts.consult(q, retries=ts.QUICK_RETRIES_S, title=title))   # the extract is searched on the title alone; v0.1.1 (12 Oct night): the quick retries come from trace_sources (2, 10, 30 s - unchanged), so a test can switch them off
        best_match = best_match or ts.best_match
        if fetch is None:
            def fetch(cand):
                src = ts.source_for(cand.get("source"))      # v0.3: a built-in, or a source added on the Sources page
                rec = ts.timed_read(cand, src) if hasattr(ts, "timed_read") else src.fetch(cand["ref"])   # 52b: within the source's time on this work; its time in its line of the search log
                return {"ref": cand["ref"], "record": rec, "citation": src.cite(rec) if rec else None, "holder": (rec or {}).get("holder") or cand.get("holder")} if rec else None
    return consult, best_match, fetch


def assess(notice: dict, image_description: str | None = None, consult=None, best_match=None, fetch=None) -> dict:
    """The whole run for one object -> the ProvenanceAssessed payload (and the deferral it implies, if any).
    consult / best_match / fetch default to trace_sources; tests inject fakes.
    52b (Trace's brief item 6): the search - every source's search and record read - keeps to TRACE_SEARCH_BUDGET_S (default 20 s)
    with the model off; each source to TRACE_SOURCE_TIMEOUT_S (trace_sources). The budget ends with assess(): the model's leads
    (TRACE_MODEL on) keep to the model's own 90 s."""
    try:
        import trace_sources as _ts
    except Exception:                                    # pragma: no cover - the module is beside this one
        _ts = None
    if _ts is not None and not hasattr(_ts, "begin_search"):   # an older module, or a test's stand-in
        _ts = None
    if _ts:
        _ts.begin_search()
    try:
        return _assess(notice, image_description, consult, best_match, fetch)
    finally:
        if _ts:
            _ts.end_search()


def _assess(notice: dict, image_description: str | None = None, consult=None, best_match=None, fetch=None) -> dict:
    """assess() without the search's budget (52b): v0.4's run, unchanged."""
    consult, best_match, fetch = default_hooks(consult, best_match, fetch)
    title, author = str(notice.get("title") or "").strip(), str(notice.get("author") or "").strip()
    query = " ".join(x for x in (title, author.split("(")[0].strip(), (image_description or "")[:80]) if x).strip()
    if query:
        try:
            res = consult(query, title=title or None)       # the title as the museum wrote it; the maker's name decides the match (5 Oct: a title+maker string found nothing)
        except TypeError:                                  # a one-argument consult (tests, older fakes)
            res = consult(query)
    else:
        res = {"candidates": [], "consulted": []}
    consulted = res.get("consulted") or []
    statuses = [c.get("status") for c in consulted if not c.get("stored")]       # v0.3: the national catalogue's answer, as before
    external_status = "ok" if statuses and all(s == "ok" for s in statuses) else ("unavailable" if "unavailable" in statuses else ("not_connected" if statuses else "no_query"))
    national = None
    stored_names = {c.get("source") for c in consulted if c.get("stored")}
    builtin_cands = [c for c in res.get("candidates") or [] if c.get("source") not in stored_names]   # v0.3: the national match sees what it always saw
    try:
        m = best_match(title, author or None, builtin_cands, record=notice) if title else None   # several records of one title and maker -> None (a person decides)
    except TypeError:                                                                                           # an older fake without the record argument
        m = best_match(title, author or None, builtin_cands) if title else None
    if m and fetch:
        try:
            national = fetch(m)
        except Exception as ex:
            external_status = "unavailable"; consulted.append({"source": m.get("source", "joconde"), "status": "unavailable", "at": now_iso(), "error": type(ex).__name__})
            if type(ex).__name__ == "SourceTimeLimit":          # 52b: the record read ran out of the source's time - not consulted, with its time
                consulted[-1].update(timed_out=True, error=str(ex)[:160])
    others = []                                                      # v0.3: each added source is matched on its own, with the same rule
    for c in [c for c in consulted if c.get("stored") and c.get("status") == "ok"]:
        cands = [x for x in res.get("candidates") or [] if x.get("source") == c.get("source")]
        try:
            om = best_match(title, author or None, cands, record=notice) if (title and cands) else None
        except TypeError:
            om = best_match(title, author or None, cands) if (title and cands) else None
        if om and not years_agree(notice, om):                      # another cast, print or copy of the model: a different object
            om = None
        if om and fetch:
            try:
                got = fetch(om)
            except Exception as ex:
                c.update(status="skipped" if type(ex).__name__ == "TimeLimit" else "unavailable", error=type(ex).__name__); got = None
            if got:
                others.append(dict(got, source=c.get("source"), label=c.get("label"), trial=bool(c.get("trial"))))
    chain, gaps, watch = build_chain(notice, national, others)
    grade = grade_of(chain, gaps, external_status)
    notes_en, notes_fr = [], []
    timed = next((c for c in consulted if not c.get("stored") and c.get("timed_out")), None)     # 52b
    if external_status == "unavailable" and timed:
        lim = timed.get("limit_s")
        within_en = f" within {lim:g} s" if isinstance(lim, (int, float)) else " within its time"
        within_fr = f" dans les {lim:g} s prévues" if isinstance(lim, (int, float)) else " dans le temps prévu"
        notes_en.append(f"The national catalogue did not answer{within_en} - not consulted this time (never 'not found'); the chain rests on the museum's own files and is marked 'unverified externally'.")
        notes_fr.append(f"Le catalogue national n'a pas répondu{within_fr} - non consulté cette fois (jamais « introuvable ») ; la chaîne repose sur les dossiers du musée et porte la mention « non vérifiée à l'extérieur ».")
    elif external_status == "unavailable":
        notes_en.append("The national catalogue could not be reached - not consulted this time; the chain rests on the museum's own files and is marked 'unverified externally'.")
        notes_fr.append("Le catalogue national n'a pas pu être consulté cette fois ; la chaîne repose sur les dossiers du musée et porte la mention « non vérifiée à l'extérieur ».")
    elif national:
        notes_en.append(f"One record in the national catalogue matches this object ({national.get('holder') or 'holder not stated'}, {national.get('ref')}); its ownership passages are added as 'probable' links with that citation.")
        notes_fr.append(f"Une notice du catalogue national correspond à cet objet ({national.get('holder') or 'détenteur non précisé'}, {national.get('ref')}) ; ses passages de provenance sont ajoutés comme maillons « probables » avec cette référence.")
    elif external_status == "ok":
        notes_en.append("No record of this object in the national catalogue (searched by title and maker); the chain rests on the museum's own files.")
        notes_fr.append("Aucune notice de cet objet dans le catalogue national (recherche par titre et auteur) ; la chaîne repose sur les dossiers du musée.")
    for o in others:                                                 # v0.3: a match in a source added on the Sources page
        trial_en = " - from a source on trial" if o.get("trial") else ""
        trial_fr = " - d'une source à l'essai" if o.get("trial") else ""
        notes_en.append(f"One record in {o.get('label') or o.get('source')} matches this object ({o.get('ref')}){trial_en}; its ownership passages are added as 'probable' links with that citation.")
        notes_fr.append(f"Une notice de {o.get('label') or o.get('source')} correspond à cet objet ({o.get('ref')}){trial_fr} ; ses passages de provenance sont ajoutés comme maillons « probables » avec cette référence.")
    for c in [c for c in consulted if c.get("stored") and c.get("status") == "skipped"]:   # the cap (TRACE_ADDED_SOURCES_MAX_S)
        notes_en.append(f"{c.get('label') or c.get('source')} was not asked this time - the time the added sources share on one work ran out (the research is not held up for it).")
        notes_fr.append(f"{c.get('label') or c.get('source')} n'a pas été interrogée cette fois - le temps prévu pour les sources ajoutées sur une œuvre était écoulé (la recherche ne l'attend pas).")
    for c in [c for c in consulted if c.get("stored") and c.get("status") == "unavailable"]:
        notes_en.append(f"{c.get('label') or c.get('source')} did not answer this time - not consulted (a source added on the Sources page; the research is not held up for it).")
        notes_fr.append(f"{c.get('label') or c.get('source')} n'a pas répondu cette fois - non consultée (une source ajoutée sur la page Sources ; la recherche ne l'attend pas).")
    if any(g.get("touches_1933_1945") for g in gaps) or watch:
        notes_en.append("A gap, a watch term or a date touches 1933-1945: a person must read this chain before the object is described publicly.")
        notes_fr.append("Une lacune, un terme de vigilance ou une date touche 1933-1945 : une personne doit lire cette chaîne avant toute description publique.")
    payload = {"chain": chain, "gaps": gaps, "grade": grade, "watch": watch, "sources_consulted": consulted, "external_status": external_status,
               "unverified_externally": external_status != "ok", "national_match": {"ref": national.get("ref"), "holder": national.get("holder"), "citation": national.get("citation")} if national else None,
               "source_matches": [{"ref": o.get("ref"), "holder": o.get("holder"), "citation": o.get("citation"), "source": o.get("source"), "label": o.get("label"),
                                   "trial": bool(o.get("trial"))} for o in others],  # v0.3
               "image_used": bool(image_description), "query": query, "needs_human": True, "version": VERSION,
               "note": {"en": " ".join(notes_en), "fr": " ".join(notes_fr)}}
    return payload


def model_on() -> bool:
    """v1.0 (unit 52): TRACE_MODEL on the agent host - 1 / true / yes / on. Read at each run, so -Set TRACE_MODEL=off (a new
    revision) or a test's setting takes effect without an import."""
    return os.environ.get("TRACE_MODEL", "").strip().lower() in ("1", "true", "yes", "on")


def source_times(payload: dict) -> str:
    """52b (Trace's brief item 6): each source's time on this work, for Trace's line in the host's log - 'joconde 3.21 s · Archives X
    1.02 s (time limit 15 s)'. Empty when no source carries a time (a test's fake, an older event)."""
    parts = []
    for c in (payload or {}).get("sources_consulted") or []:
        if isinstance(c, dict) and isinstance(c.get("s"), (int, float)):
            cut = c.get("timed_out") or c.get("read_timed_out")
            lim = c.get("limit_s")
            parts.append(f"{c.get('label') or c.get('source')} {c['s']:.2f} s"
                         + (f" (time limit {lim:g} s)" if cut and isinstance(lim, (int, float)) else (" (time limit)" if cut else "")))
    return " · ".join(parts)


def research(notice: dict, image_description: str | None = None, consult=None, best_match=None, fetch=None, reader=None,
             budget_s: float | None = None) -> dict:
    """then trace_model.add_reading() - the model reads, the code keeps only what it finds in a cited text, v0.4's rules decide on
    the merged chain. Any model error, refusal or time-out (90 s) returns assess()'s payload as it is, with runtime "rules" and
    the reason. The host calls this only when model_on(); `reader` and `budget_s` are for the tests (recorded answers)."""
    consult, best_match, fetch = default_hooks(consult, best_match, fetch)
    fetched = []                                          # (candidate, what fetch returned) - the records the model reads too

    def keep(cand):
        got = fetch(cand)
        if got:
            fetched.append((cand, got))
        return got
    payload = assess(notice, image_description, consult=consult, best_match=best_match, fetch=keep if fetch else None)
    import trace_model
    return trace_model.add_reading(notice, payload, fetched, consult=consult, best_match=best_match, fetch=fetch, reader=reader, budget_s=budget_s)


def deferral(attempt: int, source: str, reason: str, schedule: str = RETRY_SCHEDULE, now: datetime.datetime | None = None) -> dict:
    """The ProvenanceDeferred payload for one failed external step. attempt 1..n follows the schedule; after the last one,
    final=True and the Workbench shows 'Try the research again'."""
    steps = [s.strip() for s in schedule.split(",") if s.strip()]
    now = now or datetime.datetime.now(datetime.timezone.utc)
    final = attempt > len(steps)
    retry_after = None
    if not final:
        step = steps[attempt - 1]; n, unit = int(step[:-1]), step[-1]
        delta = {"m": datetime.timedelta(minutes=n), "h": datetime.timedelta(hours=n), "d": datetime.timedelta(days=n)}[unit]
        retry_after = (now + delta).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"attempt": attempt, "source": source, "reason": reason, "retry_after": retry_after, "final": final, "schedule": schedule, "version": VERSION,
            "note": {"en": (f"The {source} could not be reached ({reason}); the research is retried automatically" + (f" at {retry_after} UTC." if retry_after else "") if not final else
                            f"The {source} could not be reached since the first attempt ({attempt} attempts). The chain rests on the museum's own files; a curator may try the research again."),
                     "fr": (f"La source « {source} » n'a pas répondu ({reason}) ; la recherche est relancée automatiquement" + (f" à {retry_after} UTC." if retry_after else "") if not final else
                            f"La source « {source} » n'a pas répondu depuis la première tentative ({attempt} tentatives). La chaîne repose sur les dossiers du musée ; un conservateur peut relancer la recherche.")}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--title", required=True); ap.add_argument("--author", default=""); ap.add_argument("--date", default="")
    ap.add_argument("--history", default=""); ap.add_argument("--former-owners", default=""); ap.add_argument("--image", default="", help="what the photograph shows (Folio's image_seen)")
    a = ap.parse_args()
    out = assess({"title": a.title, "author": a.author, "date": a.date, "history": a.history, "former_owners": a.former_owners}, a.image or None)
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
