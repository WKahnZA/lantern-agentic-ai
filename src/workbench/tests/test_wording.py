"""test_wording.py: a guard against the mechanical faults the sweep fixed, in
every French and English string the Workbench, the visitor page and the guide show a person. Hermetic: the Workbench's i18n is imported, the
visitor page's core is loaded from its file, the guide's and main.py's sentences are read with ast (nothing of theirs runs; no network).
The faults: a double space; a space at either end; in French, a plain space (or none) before : ; ! ? % and inside « » - a no-break space is
expected (U+00A0, or U+202F) - except in a web address, a time (10:30), code or a {placeholder}; in English, a number of five or more digits
without its separator (50,000) and "license" used as a noun (British English: the licence, to license). And the sweep's own regressions:
the Import button names the page, 50,000 is written with its separator, no internal term (a file, a script, a decision code) reaches a person.
Run from the repository root:  python src/workbench/tests/test_wording.py      (no package beyond the Workbench's own; no network)
"""
import ast, glob, importlib.util, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(WB))
sys.path.insert(0, WB)
from app import i18n  # noqa: E402

ok = 0; fails = []
def check(name, cond, detail=None):
    global ok
    if cond: ok += 1
    else: fails.append(name + (f" - {detail}" if detail else ""))

NB = "\u00a0\u202f"
# what is not prose: a web address, a {placeholder} or %(name)s, a tag, a time, `code`, an entity, a query string, != and ::
NOT_PROSE = re.compile(r"https?://\S*|\{[^{}]*\}|%\([^)]*\)[sd]|<[^>]*>|\b\d{1,2}:\d{2}\b|`[^`]*`|&[a-z#0-9]+;|\?[a-z_]+=|!=|::")
VERB_BEFORE = re.compile(r"\b(to|may|can|cannot|could|will|would|shall|should|must|not)\s+$", re.I)
SEPARATORS = {"S.punct.colon"}      # a separator put between two parts: its spaces are the point


def faults(lang: str, text: str, where: str = "") -> list[str]:
    out = []
    if not isinstance(text, str) or not text:
        return out
    if "  " in text:
        out.append("double space")
    if where not in SEPARATORS and text != text.strip(" \t\n" + NB):
        out.append("space at an end")
    m = NOT_PROSE.sub(lambda x: "\x00" * len(x.group(0)), text)
    if lang == "fr":
        for i, ch in enumerate(m):
            prev = m[i - 1] if i else ""
            nxt = m[i + 1] if i + 1 < len(m) else ""
            if ch in ":;!?" and prev not in NB + "\x00?!" and prev != "" and nxt != "/":
                out.append(f"no no-break space before {ch} ({text[max(0, i - 15):i + 2]!r})")
            elif ch == "%" and prev == " ":
                out.append(f"no no-break space before % ({text[max(0, i - 15):i + 1]!r})")
            elif ch == "«" and nxt not in NB:
                out.append("no no-break space after «")
            elif ch == "»" and prev not in NB:
                out.append("no no-break space before »")
    if lang == "en":
        for x in re.finditer(r"(?<![\w.\-/#])\d{5,}(?![\w\-/])", m):
            out.append(f"a number without its separator ({x.group(0)})")
        for x in re.finditer(r"\blicenses?\b", m):
            if not VERB_BEFORE.search(m[:x.start()]):
                out.append(f"'license' as a noun ({text[max(0, x.start() - 15):x.end() + 10]!r})")
    return out


def scan(items) -> list[str]:
    bad = []
    for where, lang, text in items:
        for f in faults(lang, text, where):
            bad.append(f"{where} [{lang}]: {f}")
    return bad


# 1-6: the guard itself catches each fault, and lets the exceptions through
check("the guard catches a double space and a space at an end", faults("en", "a  b") and faults("en", " a") and faults("fr", "a ") and not faults("en", "a b"))
check("the guard catches a French : ; ! ? % with a plain space or none, and « » without a no-break space",
      all(faults("fr", s) for s in ("Note : texte", "texte ; suite", "Vraiment ?", "Oui !", "20 %", "« titre »", "texte: suite"))
      and not faults("fr", "Note\u00a0: texte\u00a0; «\u00a0titre\u00a0» 20\u00a0% Vraiment\u202f?"))
check("the guard lets a web address, a time, a placeholder and code through, in French",
      not faults("fr", "Voir https://example.org/a?q=1 à 10:30 ({n}) %(x)s `a:b`") and not faults("fr", "un lien en https://"))
check("the guard catches a five-digit number without its separator in English, not one with it, a year or a reference",
      faults("en", "50000 records") and not faults("en", "50,000 records in 2026, MNAR-2026.10.2, ref 12-34567") and not faults("fr", "50000"))
check("the guard catches 'license' as a noun in English, not the verb",
      faults("en", "the license is signed") and faults("en", "two licenses") and not faults("en", "the images the museum may license: a record")
      and not faults("en", "licensed, licensing, licensee and the licence"))
check("the guard's separator exemption is the colon separator only", faults("fr", " : ", "S.other") and not faults("fr", "\u00a0: ", "S.punct.colon"))

# 7-9: the Workbench (i18n: the screens' strings, the labels, the assistants' names, the flags' phrases)
wb_s = [("S." + k, l, v.get(l)) for k, v in i18n.S.items() for l in ("fr", "en")]
bad = scan(x for x in wb_s if x[1] == "fr")
check(f"the Workbench's French strings ({sum(1 for x in wb_s if x[1] == 'fr')}): no mechanical fault", not bad, bad[:5])
bad = scan(x for x in wb_s if x[1] == "en")
check(f"the Workbench's English strings ({sum(1 for x in wb_s if x[1] == 'en')}): no mechanical fault", not bad, bad[:5])
labels = [(f"L.{kd}.{c}", l, v.get(l)) for kd, d in i18n.LABELS.items() for c, v in d.items() if isinstance(v, dict) for l in ("fr", "en")]
labels += [(f"AGENT.{c}", l, v.get(l)) for c, v in i18n.AGENT_NAMES.items() for l in ("fr", "en")]
labels += [(f"FLAG.{i}", l, t) for i, pair in enumerate(i18n.FLAG_PHRASES_FR_EN) for l, t in zip(("fr", "en"), pair)]
bad = scan(labels)
check(f"the Workbench's labels, assistants' names and flag phrases ({len(labels)} strings, both languages): no mechanical fault", not bad, bad[:5])

# 10: the visitor page (its French and English; the other ten languages are the native review's)
spec = importlib.util.spec_from_file_location("visitor_core_47", os.path.join(ROOT, "src", "visitor", "app", "core.py"))
core = importlib.util.module_from_spec(spec); spec.loader.exec_module(core)
vis = [("V." + k, l, v.get(l)) for k, v in core.S.items() for l in ("fr", "en")]
bad = scan(vis)
check(f"the visitor page's French and English strings ({len(vis)}): no mechanical fault", not bad, bad[:5])


def literal_dicts(path, names=None):
    """The fr/en values of dict literals in a source file, read with ast: top-level dicts by name, or every dict with both keys."""
    tree = ast.parse(open(path, encoding="utf-8").read()); out = []
    def text_of(v):
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            return v.value
        if isinstance(v, ast.JoinedStr):
            return "".join(p.value if isinstance(p, ast.Constant) else "{}" for p in v.values)
        return None
    if names:
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict) and getattr(node.targets[0], "id", None) in names:
                for k, v in zip(node.value.keys, node.value.values):
                    if isinstance(k, ast.Constant) and k.value in ("fr", "en") and text_of(v) is not None:
                        out.append((f"{os.path.basename(path)}:{node.targets[0].id}", k.value, text_of(v)))
    else:
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                keys = [k.value if isinstance(k, ast.Constant) else None for k in node.keys]
                if "fr" in keys and "en" in keys:
                    for lang in ("fr", "en"):
                        t = text_of(node.values[keys.index(lang)])
                        if t is not None:
                            out.append((f"{os.path.basename(path)}:{node.lineno}", lang, t))
    return out


# 11: the guide's fixed sentences (the location lines ON_LOAN and PLACED_AT mirror the records' own text and are left out)
GUIDE = ("DESK", "DISCLOSURE", "HANDOFF", "SOURCE_OBJECT", "SOURCE_INFO", "SOURCE_SYNTHETIC", "IMAGE_OPEN_LINE", "RESERVES", "ABOUT", "ROOM")
guide = literal_dicts(os.path.join(ROOT, "src", "agents", "echo_v0.py"), GUIDE)
bad = scan(guide)
check(f"the guide's fixed French and English sentences ({len(guide)}, from {len(GUIDE)} names): no mechanical fault",
      not bad and len(guide) >= 2 * len(GUIDE) - 2, bad[:5] or len(guide))

# 12: main.py's own bilingual sentences (the invoice's mentions)
mainpy = literal_dicts(os.path.join(WB, "app", "main.py"))
bad = scan(mainpy)
check(f"main.py's bilingual sentences ({len(mainpy)}): no mechanical fault", not bad and len(mainpy) >= 8, bad[:5] or len(mainpy))

# 13: the templates put the colon through t('punct.colon'), never a hard-coded French " : " between two parts
hard = []
for f in sorted(glob.glob(os.path.join(WB, "app", "templates", "*.html"))):
    for n, line in enumerate(open(f, encoding="utf-8"), 1):
        if re.search(r"(\}\}|%\}|</span>|</b>) : ", line):
            hard.append(f"{os.path.basename(f)}:{n}")
check("no template writes a French-style ' : ' itself (the colon comes from t('punct.colon'), or &nbsp;: on the bilingual invoice)", not hard, hard[:5])

# 14: the Import button names the page by its title
check("the Import button carries the page's own title, in both languages",
      all(i18n.t(l, "nav.import").endswith(i18n.t(l, "imp.title")) for l in ("fr", "en"))
      and "export" not in i18n.t("en", "nav.import").lower() and "export" not in i18n.t("fr", "nav.import").lower())

# 15: a count is written with its separator; a year is not
lim = {l: i18n.t(l, "imp.limits", rows=500, csv=20, zip=500, photo=50, x=50000) for l in ("fr", "en")}
check("the Import note writes 50,000 / 50 000 with its separator; a year stays a year (1835 → 1902)",
      "50,000 records a run" in lim["en"] and "50\u202f000 notices par passage" in lim["fr"] and "50000" not in lim["en"] + lim["fr"]
      and i18n.t("en", "register.showing", n=100, total=9642) == "latest 100 of 9,642 events"
      and "1835 → 1902" in i18n.t("en", "prov.gap.line", a=1835, b=1902, y=67))

# 16: no internal term reaches a person (Alex, 17:19: "Who is the 'technical team' and what is the 'bulk intake job'")
INTERNAL = re.compile(r"technical team|équipe technique|bulk intake job|tâche d'entrée|intake container|conteneur d'entrée|environment\.md|"
                      r"\.ps1\b|\(Bar v2\)|grille v2|\bdecision 1\d[a-z]\b|\bdécision 1\d[a-z]\b|\bv5\.\d+|\bthe brief\b", re.I)
leaks = [f"{w} [{l}]" for w, l, t in wb_s + labels + vis + guide + mainpy if t and INTERNAL.search(t)]
check("no internal term (a team nobody names, a job's code name, a file, a script, a version, a decision code) in a string a person reads",
      not leaks, leaks[:5])

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
