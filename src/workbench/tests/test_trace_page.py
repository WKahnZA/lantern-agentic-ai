"""Offline checks for the Workbench's provenance section with Trace v1.0's reading (unit 52, Workbench v5.42.1, 21 Oct 2026).
The section's new block (object.html, between its v5.42.1 markers) is rendered on events written by Trace v1.0 itself, run here with
recorded model answers: what the model read (each link with its quote), the names to confirm, the leads, where to look next
(suggestions, never links), the fallback's reason; an older event shows nothing new. Both languages.
Run: python src\\workbench\\tests\\test_trace_page.py"""
import html as _html
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
WB = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(WB))
sys.path.insert(0, os.path.join(WB, "app"))
sys.path.insert(0, os.path.join(REPO, "src", "agents"))
for _k in ("TRACE_MODEL", "TRACE_AGENT_NAME", "APIM_GATEWAY_URL"):
    os.environ.pop(_k, None)
for _m in ("azure.search.documents", "azure.ai.projects"):
    sys.modules[_m] = None
import i18n                    # noqa: E402
import trace_v0 as T           # noqa: E402
import trace_model as TM       # noqa: E402
from jinja2 import Environment, FileSystemLoader   # noqa: E402

ok = fail = 0


def check(name, cond):
    global ok, fail
    ok += bool(cond); fail += (not cond)
    print(("ok   " if cond else "FAIL ") + name)


SRC = open(os.path.join(WB, "app", "templates", "object.html"), encoding="utf-8").read()
m = re.search(r"(\{# ---- v5\.42\.1 BEGIN.*?#\}.*?\{# ---- v5\.42\.1 END #\})", SRC, re.S)
check("the object page holds one v5.42.1 block, inside the provenance section (#trace), before the research history",
      m is not None and SRC.count("v5.42.1 BEGIN") == 1 and SRC.index('<div class="trace" id="trace">') < SRC.index("v5.42.1 BEGIN") < SRC.index("t('prov.history')"))
env = Environment(loader=FileSystemLoader(os.path.join(WB, "app", "templates")), autoescape=True)
tpl = env.from_string(m.group(1) if m else "")


def render(pv, lang):
    return _html.unescape(tpl.render(pv=pv, lang=lang, t=lambda k, **kw: i18n.t(lang, k, **kw), L=lambda kind, code: i18n.label(kind, code, lang)))


def raw(pv, lang):
    return tpl.render(pv=pv, lang=lang, t=lambda k, **kw: i18n.t(lang, k, **kw), L=lambda kind, code: i18n.label(kind, code, lang))


SET = json.load(open(os.path.join(REPO, "eval", "provenance_set.json"), encoding="utf-8"))
REC = json.load(open(os.path.join(REPO, "eval", "trace_model_recorded.json"), encoding="utf-8"))
EMPTY = {"links": [], "names": [], "suggestions": []}


def reader_of(answers, runtime="model:gpt-5.4", route="gateway"):
    box = list(answers)

    def reader(msg, tools):
        a = box.pop(0) if len(box) > 1 else box[0]
        return (a if isinstance(a, str) else json.dumps(a, ensure_ascii=False)), {"input_tokens": 100, "output_tokens": 20}, route, runtime
    return reader


none = lambda q, title=None: {"candidates": [], "consulted": [{"source": "joconde", "status": "ok", "n": 0}]}
p4rec = next(c["record"] for c in SET["chains"] if c["id"] == "P4")
ans = json.loads(REC["answers"]["PROV-TEST-P4"][0])
ans["links"].append({"holder": "Paul Rosenberg", "role": "owner", "date": "1938", "source": "S1", "quote": "Paul Rosenberg, 1938"})   # planted: dropped
pv4 = T.research(dict(p4rec), consult=none, best_match=lambda *a, **k: None, fetch=lambda c: None, reader=reader_of([ans, EMPTY]), budget_s=90)
en, fr = render(pv4, "en"), render(pv4, "fr")
check("[en] what the model read: its title and route, each kept link with its holder, role, date, how and verbatim quote, against the link it clarifies",
      "Read by the model" in en and "by the model gpt-5.4" in en and "Martin Fabiani" in en and "sale" in en and "le 4 décembre 1941" in en and "adjugé" in en
      and "Il figure à la vente Fénéon, Paris, Hôtel Drouot" in en and "clarifies link 1" in en)
check("[fr] la même lecture en français : titre, rôle, citation, maillon précisé", "Lecture par le modèle" in fr and "par le modèle gpt-5.4" in fr and "vente" in fr
      and "précise le maillon 1" in fr and "Il figure à la vente Fénéon" in fr)
check("[both] the rule the code applies is said: a link is kept only if its quote is word for word in its source; the rules decide; a person signs",
      "word for word in its source" in en and "mot pour mot dans sa source" in fr and "a person signs" in en and "une personne signe" in fr)
check("[both] the planted invention is not shown; the count dropped is (1 proposal dropped: its text does not hold it)",
      "Paul Rosenberg" not in en and "1 proposal(s) dropped: their text does not hold them." in en and "1 proposition(s) écartée(s)\u00a0: leur texte ne les contient pas." in fr)
check("[both] the name proposal is marked 'to confirm', both names as written with their quotes - never merged",
      "Names to confirm" in en and "to confirm" in en and "Félix Fénéon" in en and "Noms à confirmer" in fr and "à confirmer" in fr)
check("[both] the leads followed, every query shown, with what came back", "Leads followed — every search is logged" in en and "search: <i>Martin Fabiani Ruines à Grandcamp</i>" in en
      and "Pistes suivies — chaque recherche est enregistrée" in fr and "the sources answered; no record of this object under that name" in en)
sug_en = en[en.index("Where to look next"):] if "Where to look next" in en else ""
check("[both] where to look next: badged 'suggestions — not links', each with its kind from the fixed list, what to search and for which flag",
      "suggestions — not links" in en and "Auction sale catalogues and their annotated copies" in sug_en and "vente Fénéon, Hôtel Drouot, 4 décembre 1941, n° 79" in sug_en
      and "for the flag “" in sug_en and "Où chercher ensuite" in fr and "suggestions — pas des maillons" in fr and "Catalogues de ventes aux enchères" in fr)
ol = raw(pv4, "en")
chain_part = ol[ol.index('<ol class="chain model-links">'):ol.index("</ol>")] if '<ol class="chain model-links">' in ol else ""
check("[both] a suggestion is never shown as a link: none inside the model's list of links", chain_part and "vente Fénéon, Hôtel Drouot, 4 décembre 1941, n° 79" not in chain_part
      and "Auction sale catalogues" not in chain_part)

LEAD_NOTICE = {"ref": "L-1", "title": "Nature morte aux pêches", "author": "CHARDIN Jean Siméon", "date": "1760",
               "history": "Collection Durand, Paris, 1900 ; vente Drouot, Paris, 1950"}
LEAD_REC = {"ref": "L77", "title": "Nature morte aux pêches", "author": "CHARDIN", "holder": "Registre", "history": "acquis par Georges Petit en 1938 ; Galerie Charpentier, 1941"}


def consult_lead(q, title=None):
    cands = [{"ref": "L77", "title": "Nature morte aux pêches", "author": "CHARDIN", "date": "1760", "source": "SRC-reg"}] if "Durand" in q else []
    return {"candidates": cands, "consulted": [{"source": "joconde", "status": "ok", "n": 0}, {"source": "SRC-reg", "status": "ok", "n": len(cands), "stored": True, "label": "Registre des ventes", "trial": True}]}


def fetch_lead(c):
    return {"ref": "L77", "record": LEAD_REC, "citation": {"source": "SRC-reg", "ref": "L77", "url": "https://registre.example/L77", "label": "Registre des ventes", "trial": True},
            "holder": "Registre"}


bm = lambda title, author, cands, record=None: next((c for c in cands if c["title"] == title), None)
a0 = {"links": [{"holder": "Collection Durand", "role": "owner", "date": "1900", "source": "S1", "quote": "Collection Durand, Paris, 1900"}], "names": [], "suggestions": []}
a1 = {"links": [{"holder": "Georges Petit", "role": "dealer", "date": "en 1938", "source": "S2", "quote": "acquis par Georges Petit en 1938"}], "names": [], "suggestions": []}
pvl = T.research(dict(LEAD_NOTICE), consult=consult_lead, best_match=bm, fetch=fetch_lead, reader=reader_of([a0, a1, EMPTY], "foundry-agent:Trace", "foundry-agent"), budget_s=90)
enl, frl = render(pvl, "en"), render(pvl, "fr")
check("[both] a link found by following a lead names the lead and its record (a source on trial); the Foundry route is named",
      "found by following the lead “Collection Durand”" in enl and "Registre des ventes · L77" in enl and "from a source on trial" in enl
      and "by the Foundry agent Trace" in enl and "trouvé en suivant la piste «\u00a0Collection Durand\u00a0»" in frl and "par l'agent Trace de Foundry" in frl)
weaker = dict(pvl, rules_only=dict(pvl["rules_only"], grade="probable"), grade="incomplet")
check("[both] when the lead's links make the grade weaker, the page says so with both grades", "the grade is weaker: probable → incomplete" in render(weaker, "en").lower()
      or ("the grade is weaker" in render(weaker, "en") and "→" in render(weaker, "en")))
check("[both] the read lead says what it found: a record of this object found and read", "a record of this object found and read" in enl and "une notice de cet objet trouvée et lue" in frl)

base = T.assess(dict(p4rec), consult=none, best_match=lambda *a, **k: None, fetch=lambda c: None)
fb = TM.fallback(base, "timeout", None, 90.0, 90.0, [])
check("[en] the fallback: 'Read by the rules alone' and why - the model's reading did not finish within 90 s", "Read by the rules alone" in render(fb, "en")
      and "did not finish within 90 s" in render(fb, "en") and "Read by the model" not in render(fb, "en"))
check("[fr] repli : « Lu par les règles seules » et pourquoi", "Lu par les règles seules" in render(fb, "fr") and "ne s'est pas terminée en 90 s" in render(fb, "fr"))
check("[both] an event written before v1.0, or with the switch off (no runtime): nothing new shows", render(base, "en").strip() == "" and render(base, "fr").strip() == "")
evil = dict(pv4, model_links=[dict(pv4["model_links"][0], quote="<script>alert(1)</script>", holder="<b>x</b>")])
check("[both] a quote is text, never markup (escaped)", "<script>" not in raw(evil, "en") and "&lt;script&gt;" in raw(evil, "en"))

# ---------------------------------------------------------------- the strings and the version line
keys = [k for k in i18n.S if k.startswith("trm.")]
check(f"every string of the block exists in French and English ({len(keys)})", len(keys) >= 40 and all(i18n.S[k].get("fr") and i18n.S[k].get("en") for k in keys))
check("a label for every source kind of the fixed list and every role, in both languages, the same words as the code's list",
      all(i18n.t("en", f"trm.kind.{k}") == v["en"] and i18n.t("fr", f"trm.kind.{k}") == v["fr"] for k, v in TM.SOURCE_KINDS.items())
      and all(i18n.t("fr", f"trm.role.{r}") != f"trm.role.{r}" for r in TM.ROLES + ("none",)))
check("every lead status the code writes has its words", all(i18n.t(l, f"trm.lead.{s}") != f"trm.lead.{s}" for l in ("fr", "en")
                                                             for s in ("found", "known", "nothing", "partial", "deferred", "time")))
main_src = open(os.path.join(WB, "app", "main.py"), encoding="utf-8").read()
ver = re.search(r'^VERSION = "([^"]+)"', main_src, re.M).group(1)
check("the version line names v5.42.2 first (or right after v5.42.3, 24b part K's licence lane), then v5.42.1, in French with their no-break spaces; v5.41.4 follows",
      (ver.startswith("v5.42.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet")
       or re.match(r"v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None
       or re.match(r"v5\.42\.4 · 21 Oct 2026 · en production seulement[^·]*· v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None
       or re.match(r"v5\.42\.7 · 23 Oct 2026 · Nouvel objet \(unité 61\)[^·]*· v5\.42\.6 · 22 Oct 2026 · la recherche de provenance \(unité 52e\)[^·]*· v5\.42\.5 · 22 Oct 2026 · la recherche de provenance \(unité 52c\)[^·]*· v5\.42\.4 · 21 Oct 2026 · en production seulement[^·]*· v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None   # 61
       or re.match(r"v5\.42\.8 · 23 Oct 2026 · les licences \(unité 66\)[^·]*· v5\.42\.7 · 23 Oct 2026 · Nouvel objet \(unité 61\)[^·]*· v5\.42\.6 · 22 Oct 2026 · la recherche de provenance \(unité 52e\)[^·]*· v5\.42\.5 · 22 Oct 2026 · la recherche de provenance \(unité 52c\)[^·]*· v5\.42\.4 · 21 Oct 2026 · en production seulement[^·]*· v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None   # 61   # 66: v5.42.8 may lead, then v5.42.7
       or re.match(r"v5\.42\.9 · 26 Oct 2026 · les licences \(unité 68\)[^·]*· v5\.42\.8 · 23 Oct 2026 · les licences \(unité 66\)[^·]*· v5\.42\.7 · 23 Oct 2026 · Nouvel objet \(unité 61\)[^·]*· v5\.42\.6 · 22 Oct 2026 · la recherche de provenance \(unité 52e\)[^·]*· v5\.42\.5 · 22 Oct 2026 · la recherche de provenance \(unité 52c\)[^·]*· v5\.42\.4 · 21 Oct 2026 · en production seulement[^·]*· v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None   # 61   # 68: v5.42.9 may lead, then v5.42.8
       or re.match(r"v5\.42\.10 · 26 Oct 2026 · les licences \(unité 70\)[^·]*· v5\.42\.9 · 26 Oct 2026 · les licences \(unité 68\)[^·]*· v5\.42\.8 · 23 Oct 2026 · les licences \(unité 66\)[^·]*· v5\.42\.7 · 23 Oct 2026 · Nouvel objet \(unité 61\)[^·]*· v5\.42\.6 · 22 Oct 2026 · la recherche de provenance \(unité 52e\)[^·]*· v5\.42\.5 · 22 Oct 2026 · la recherche de provenance \(unité 52c\)[^·]*· v5\.42\.4 · 21 Oct 2026 · en production seulement[^·]*· v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None   # 61   # 70: v5.42.10 may lead, then v5.42.9
       or re.match(r"v5\.42\.11 · 26 Oct 2026 · le nom Lantern \(unité 74\)[^·]*· v5\.42\.10 · 26 Oct 2026 · les licences \(unité 70\)[^·]*· v5\.42\.9 · 26 Oct 2026 · les licences \(unité 68\)[^·]*· v5\.42\.8 · 23 Oct 2026 · les licences \(unité 66\)[^·]*· v5\.42\.7 · 23 Oct 2026 · Nouvel objet \(unité 61\)[^·]*· v5\.42\.6 · 22 Oct 2026 · la recherche de provenance \(unité 52e\)[^·]*· v5\.42\.5 · 22 Oct 2026 · la recherche de provenance \(unité 52c\)[^·]*· v5\.42\.4 · 21 Oct 2026 · en production seulement[^·]*· v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None   # 61   # 74: v5.42.11 may lead, then v5.42.10
       or re.match(r"v5\.42\.6 · 22 Oct 2026 · la recherche de provenance \(unité 52e\)[^·]*· v5\.42\.5 · 22 Oct 2026 · la recherche de provenance \(unité 52c\)[^·]*· v5\.42\.4 · 21 Oct 2026 · en production seulement[^·]*· v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None
       or re.match(r"v5\.42\.5 · 22 Oct 2026 · la recherche de provenance \(unité 52c\)[^·]*· v5\.42\.4 · 21 Oct 2026 · en production seulement[^·]*· v5\.42\.3 · 21 Oct 2026 · la voie des licences [^·]*· v5\.42\.2 · 21 Oct 2026 · la recherche de provenance commence par l'origine de l'objet", ver) is not None)
      and " · v5.42.1 · 21 Oct 2026 · Trace lit les textes de provenance" in ver and "\u00a0: sur la fiche" in ver and " · v5.41.4 · 21 Oct 2026 · " in ver)
check("the read model passes Trace's new fields through to the page unchanged (ProvenanceAssessed: **payload)",
      'prov = {"seq": e.get("seq"), "ts": e.get("ts"), "actor": e.get("actor"), "agent": e.get("agent"), **p}' in main_src)

# ---------------------------------------------------------------- 52b (Workbench v5.42.2): the origin first, the written form, the origin gap
check("[en] the origin, documented: its kind, holder and date, with its quote (P4: with its maker, Seurat)",
      "<b>Origin</b>: with its maker — <b>Seurat</b> · en 1891" in en and "Le tableau figure dans l'atelier de Seurat" in en)
check("[fr] l'origine documentée, avec sa citation", "<b>Origine</b>\u00a0: chez son auteur — <b>Seurat</b> · en 1891" in fr)
pv2 = T.research(dict(next(c["record"] for c in SET["chains"] if c["id"] == "P2")), consult=none, best_match=lambda *a, **k: None, fetch=lambda c: None,
                 reader=reader_of([REC["answers"]["PROV-TEST-P2"][0], EMPTY]), budget_s=90)
en2, fr2 = render(pv2, "en"), render(pv2, "fr")
check("[both] the origin not documented: said in the section, in each language (P2)", "<b>Origin</b>: not documented — the chain begins with a gap" in en2
      and "<b>Origine</b>\u00a0: non documentée — la chaîne commence par une lacune" in fr2)
check("[both] the chain in the profession's written form, in a text box to copy, with its copy button; in the page's language",
      "The provenance in the profession's written form" in en and 'class="prov-standard-text" readonly' in raw(pv4, "en") and "Copy the text" in en
      and pv4["standard_text"]["en"] in en and pv4["standard_text"]["fr"] in fr and "Copier le texte" in fr and "La provenance rédigée selon l'usage de la profession" in fr)
check("[both] a fallback shows no written form (nothing the model read)", "prov-standard" not in raw(fb, "en"))
G = re.search(r'(<ul class="gaps">.*?</ul>)', SRC, re.S)
check("the gaps list handles the origin gap (marked v5.42.2)", G is not None and "v5.42.2 (unit 52b): the origin gap" in G.group(1))
gt = env.from_string("{% set pv = pv %}" + (G.group(1) if G else ""))
gl = lambda pv, lang: _html.unescape(gt.render(pv=pv, t=lambda k, **kw: i18n.t(lang, k, **kw)))
check("[both] the gaps list: 'Origin not documented: … → 1944' for an origin gap with no start (P2), in each language",
      "Origin not documented: … → 1944" in gl(pv2, "en") and "Origine non documentée\u00a0: … → 1944" in gl(pv2, "fr"))
p1rec = next(c["record"] for c in SET["chains"] if c["id"] == "P1")
pv1 = T.research(dict(p1rec), consult=none, best_match=lambda *a, **k: None, fetch=lambda c: None, reader=reader_of([REC["answers"]["SYN-0003"][0], EMPTY]), budget_s=90)
check("[both] v0.4's gap between the making and the first owner keeps its line and gains the origin's mark (P1: 1710 → 1938)",
      "1710 → 1938" in gl(pv1, "en") and "origin not documented" in gl(pv1, "en") and "origine non documentée" in gl(pv1, "fr"))
p1_v04 = T.assess(dict(p1rec), consult=none, best_match=lambda *a, **k: None, fetch=lambda c: None)
old_line = i18n.t("en", "prov.gap.line", a=1710, b=1938, y=228) + " — " + i18n.t("en", "prov.gap.making")
check("[both] an older event's gaps render as before (v0.4's P1: its line and its note, no origin mark)",
      old_line in gl(p1_v04, "en") and "origin not documented" not in gl(p1_v04, "en") and "origine non documentée" not in gl(p1_v04, "fr"))

# ---- 52b, Trace's brief items 5 and 6 (16:40): the pass's time said plainly; each source's time ----
HD = re.search(r"(\{% elif rec\.assistants_completed %\}\{# v5\.42\.2 \(unit 52b, brief item 5\).*?</p>\{% endif %\})", SRC, re.S)
check("item 5: the object page's time line is marked v5.42.2", HD is not None)
ht = env.from_string("{% if rec.assistants_working %}working" + (HD.group(1) if HD else "{% endif %}"))
hl = lambda ac, lang: _html.unescape(ht.render(rec={"assistants_working": False, "assistants_completed": ac}, lang=lang, t=lambda k, **kw: i18n.t(lang, k, **kw)))
full = {"ran": ["folio", "loupe", "cachet", "trace"], "timings_s": {"folio_s": 16.2, "loupe_s": 0.01, "cachet_s": 0.02, "trace_s": 32.1}, "total_s": 48.4}
check("[en] item 5: Folio's time - what the curator waits for - apart from the whole pass's, with Trace's research (MNAR 2026.21.1: 16.2 s, 48.4 s, 32.1 s)",
      "Folio's proposal in 16.2 s — the part you wait for · the whole pass of the assistants in 48.4 s, of which 32.1 s for Trace's provenance research, after the proposal" in hl(full, "en")
      and "answered in 48.4" not in hl(full, "en"))
check("[fr] item 5: the same in French, with the decimal comma",
      "proposition de Folio en 16,2 s — c'est elle que vous attendez · passage complet des assistants en 48,4 s, dont 32,1 s pour la recherche de provenance de Trace, après la proposition" in hl(full, "fr"))
check("[both] item 5: a pass without Trace gives Folio's time and the whole pass's; a research-only pass gives Trace's; an older event keeps its line",
      "Folio's proposal in 8.2 s — the part you wait for · the whole pass of the assistants in 8.4 s" in hl({"timings_s": {"folio_s": 8.2}, "total_s": 8.4}, "en")
      and "of which" not in hl({"timings_s": {"folio_s": 8.2}, "total_s": 8.4}, "en")
      and "Trace's provenance research answered in 32.1 s" in hl({"for": "trace", "timings_s": {"trace_s": 32.1}, "total_s": 32.2}, "en")
      and "la recherche de provenance de Trace a répondu en 32,1 s" in hl({"for": "trace", "timings_s": {"trace_s": 32.1}, "total_s": 32.2}, "fr")
      and "the assistants answered in 12.0 s" in hl({"total_s": 12.0}, "en"))
check("[en] item 5: a time is never shown shorter than it was - one decimal, rounded up (16.25 s -> 16.3; 16.31 s -> 16.4; 0 s -> 0.0)",
      "Folio's proposal in 16.3 s" in hl({"timings_s": {"folio_s": 16.25, "trace_s": 0.0}, "total_s": 16.31}, "en")
      and "in 16.4 s, of which 0.0 s for" in hl({"timings_s": {"folio_s": 16.25, "trace_s": 0.0}, "total_s": 16.31}, "en"))
CS = re.search(r"(\{% if pv\.sources_consulted %\}<p class=\"small muted consulted\">.*?</p>\{% endif %\})", SRC, re.S)
check('item 6: the sources consulted line is marked v5.42.2', CS is not None and "v5.42.2 (unit 52b, brief item 6)" in CS.group(1))
ct = env.from_string(CS.group(1) if CS else "")
cl = lambda cons, lang: _html.unescape(ct.render(pv={"sources_consulted": cons}, lang=lang, t=lambda k, **kw: i18n.t(lang, k, **kw)))
_ok = [{"source": "joconde", "label": "Joconde", "status": "ok", "s": 3.21}]
_cut = [{"source": "joconde", "label": "Joconde", "status": "unavailable", "timed_out": True, "limit_s": 15.0, "s": 15.0}]
check("[both] item 6: each source's time, rounded up ('Joconde — answered in 3.3 s' / 'a répondu en 3,3 s'); an older line without a time as before",
      "Joconde — answered in 3.3 s" in cl(_ok, "en") and "Joconde — a répondu en 3,3 s" in cl(_ok, "fr")
      and "joconde — answered" in cl([{"source": "joconde", "status": "ok"}], "en") and " in " not in cl([{"source": "joconde", "status": "ok"}], "en"))
check("[both] item 6: a source out of its time is 'not consulted' with its time - never 'not found'",
      "Joconde — no answer within the 15.0 s allowed — not consulted this time" in cl(_cut, "en")
      and "Joconde — pas de réponse dans les 15,0 s prévues — non consultée cette fois" in cl(_cut, "fr")
      and "no answer within the time allowed — not consulted this time" in cl([dict(_cut[0], limit_s=None)], "en")
      and "not found" not in cl(_cut, "en"))

print(f"{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)
