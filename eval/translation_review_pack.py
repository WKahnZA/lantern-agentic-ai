"""translation_review_pack.py. The native-review pack, regenerated from the code: every string the visitor
sees in a language other than French - the visitor page (src/visitor/app/core.py) and the guide's fixed wording (src/agents/echo_v0.py,
unit 15's reserves wording included) - one sheet per language, French source and English beside it, so that a native speaker reviews a
language in under an hour. Read-only on the code: it only writes the workbook.
    python eval/translation_review_pack.py                                   (writes docs/translation-review/translation-review-pack.xlsx)
    python eval/translation_review_pack.py --out C:\\Temp\\pack.xlsx
    python eval/translation_review_pack.py --counts                          (no workbook: strings and minutes per language)
A string is found by its shape: a dictionary in the code whose keys are language codes (at least six of the twelve). Its name is the
path of keys and the variable it sits in, so a reviewer's correction can be traced back to one line. Re-run it after any wording change:
the same code gives the same rows, in the same order.
"""
import argparse, ast, datetime, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = ["src/visitor/app/core.py", "src/agents/echo_v0.py"]
LANGS = ["fr", "en", "es", "de", "it", "pt", "nl", "zh", "ja", "ko", "ar", "ru"]
TARGETS = [l for l in LANGS if l != "fr"]                     # French is the museum's own wording; every other language is a translation
NAMES = {"en": "English", "es": "Español", "de": "Deutsch", "it": "Italiano", "pt": "Português", "nl": "Nederlands", "zh": "中文",
         "ja": "日本語", "ko": "한국어", "ar": "العربية", "ru": "Русский"}
PLACEHOLDER = re.compile(r"\{[^{}]*\}|%\([a-z_]+\)s|%s|%d")
# A language missing from a table on purpose (the code writes it another way) is said so, not asked for.
BY_DESIGN = {"MONTHS": {"zh", "ja", "ko"}, "CLOCK_MONTHS": {"zh", "ja", "ko"}}
NO_FRENCH = "(no French form in the code: French keeps the record's own wording)"
BY_DESIGN_NOTE = "not used in this language: the code writes dates with numbers (年 月 日 / 년 월 일)"
SECONDS_PER_STRING, SECONDS_PER_WORD = 8.0, 0.3               # a reader checks meaning, register and names: ~200 words a minute, read twice

def _words(s, lang):
    return len(s) / 2.5 if lang in ("zh", "ja", "ko") else len(s.split())    # CJK: about 2.5 characters to a word

def extract(root=ROOT):
    """[(id, where, {lang: text}, is_code)] in file and line order."""
    rows = []
    for rel in SOURCES:
        src = open(os.path.join(root, rel), encoding="utf-8").read()
        tree = ast.parse(src)
        parents = {}
        for p in ast.walk(tree):
            for c in ast.iter_child_nodes(p): parents[c] = p
        def name_of(node):
            path, cur = [], node
            while cur in parents:
                par = parents[cur]
                if isinstance(par, ast.Dict):
                    i = next((i for i, v in enumerate(par.values) if v is cur), None)
                    k = par.keys[i] if i is not None else None
                    if isinstance(k, ast.Constant) and isinstance(k.value, str): path.append(k.value)
                elif isinstance(par, (ast.Assign, ast.AnnAssign)):
                    t = par.targets[0] if isinstance(par, ast.Assign) else par.target
                    path.append(ast.unparse(t)); break
                elif isinstance(par, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    path.append(f"{par.name}()"); break
                cur = par
            return ".".join(reversed(path)) or f"line {node.lineno}"
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Dict) and node.keys and all(isinstance(k, ast.Constant) and isinstance(k.value, str) for k in node.keys)):
                continue
            ks = [k.value for k in node.keys]
            if len(set(ks) & set(LANGS)) < 6 or not set(ks) <= set(LANGS) | {"default"}:
                continue
            if any(isinstance(v, (ast.Set, ast.SetComp)) for v in node.values):
                continue                                       # a vocabulary (the guide's language detection), never shown to a visitor
            texts, code = {}, False
            for k, v in zip(ks, node.values):
                if k not in LANGS: continue
                if isinstance(v, ast.Constant) and isinstance(v.value, str):
                    texts[k] = v.value
                else:
                    texts[k] = ast.get_source_segment(src, v) or ast.unparse(v); code = True
            par = parents.get(node)
            if "fr" not in texts and isinstance(par, ast.Dict):           # INFO_TITLES: the French title is the key itself
                i = next((i for i, v in enumerate(par.values) if v is node), None)
                k = par.keys[i] if i is not None else None
                if isinstance(k, ast.Constant) and isinstance(k.value, str) and not re.fullmatch(r"[a-z_][a-z0-9_]*", k.value):   # a title, not a code key
                    texts["fr"] = k.value
            rows.append((f"{os.path.basename(rel)}:{name_of(node)}", f"{rel}:{node.lineno}", texts, code))
    rows.sort(key=lambda r: (SOURCES.index(r[1].rsplit(":", 1)[0]), int(r[1].rsplit(":", 1)[1])))
    seen = {}
    out = []
    for rid, where, texts, code in rows:                       # the same name twice (two branches of one function): number them
        n = seen.get(rid, 0) + 1; seen[rid] = n
        out.append((rid if n == 1 else f"{rid}#{n}", where, texts, code))
    return out

def by_design(rid, lang):
    return lang in BY_DESIGN.get(rid.split(":", 1)[1].split("#")[0], set())

def counts(rows):
    c = {}
    for l in TARGETS:
        have = [r for r in rows if r[2].get(l)]
        absent = [r for r in rows if not r[2].get(l) and by_design(r[0], l)]
        secs = sum(SECONDS_PER_STRING + SECONDS_PER_WORD * (_words(r[2][l], l) + _words(r[2].get("fr", ""), "fr")) for r in have)
        c[l] = {"strings": len(have), "missing": len(rows) - len(have) - len(absent), "by_design": len(absent), "minutes": round(secs / 60, 1)}
    return c

def write_workbook(rows, out_path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook(); info = wb.active; info.title = "Read me"
    c = counts(rows)
    lines = [("Native-review pack - the visitor page and the guide (MNAR)", True),
             (f"Generated {datetime.date.today().isoformat()} from the code by eval/translation_review_pack.py. Sources: {', '.join(SOURCES)}.", False),
             ("One sheet per language. Each row is one string the visitor sees: the French source (the museum's own wording), the English, and your language.", False),
             ("For each row: set Status to OK, Fix or Unsure. For Fix, write the wording you would publish in 'Your wording'. Keep every {placeholder} exactly as it is.", False),
             ("Check: the meaning matches the French; the register is polite and formal; names, numbers and inventory numbers are unchanged; the AI disclosure stays explicit.", False),
             ("Do not change the French or the English columns. Rows marked 'code' contain a little code around the words: review the words only.", False),
             ("", False), ("Language | strings | missing | estimated minutes", True)]
    for l in TARGETS:
        lines.append((f"{NAMES[l]} ({l}) | {c[l]['strings']} | {c[l]['missing']} | {c[l]['minutes']}", False))
    for i, (t, bold) in enumerate(lines, 1):
        cell = info.cell(row=i, column=1, value=t); cell.font = Font(bold=bold)
    info.column_dimensions["A"].width = 150
    head = ["#", "String", "Where in the code", "French (source)", "English", "Your language", "Placeholders to keep", "Status", "Your wording", "Comment"]
    fill = PatternFill("solid", fgColor="DCE6F2")
    for l in TARGETS:
        ws = wb.create_sheet(f"{l} - {NAMES[l]}"[:31])
        ws.append(head)
        for cell in ws[1]: cell.font = Font(bold=True); cell.fill = fill
        dv = DataValidation(type="list", formula1='"OK,Fix,Unsure"', allow_blank=True); ws.add_data_validation(dv)
        n = 0
        for rid, where, texts, code in rows:
            n += 1
            tgt = texts.get(l)
            ph = sorted(set(PLACEHOLDER.findall(texts.get("fr", "") or "")) | set(PLACEHOLDER.findall(tgt or "")))
            ws.append([n, rid + (" (code)" if code else ""), where, texts.get("fr") or NO_FRENCH, texts.get("en", ""), tgt if tgt else (BY_DESIGN_NOTE if by_design(rid, l) else "MISSING - please translate"),
                       " ".join(ph), "", "", ""])
            dv.add(f"H{ws.max_row}")
        for col, w in zip("ABCDEFGHIJ", (5, 34, 26, 60, 60, 60, 18, 9, 50, 30)):
            ws.column_dimensions[col].width = w
        for row in ws.iter_rows(min_row=2):
            for cell in row: cell.alignment = Alignment(wrap_text=True, vertical="top")
            if l == "ar": row[5].alignment = Alignment(wrap_text=True, vertical="top", horizontal="right", readingOrder=2)
        ws.freeze_panes = "D2"
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    wb.save(out_path)
    return c

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(ROOT, "docs", "translation-review", "translation-review-pack.xlsx"))
    ap.add_argument("--counts", action="store_true")
    a = ap.parse_args()
    rows = extract()
    if a.counts:
        print(json.dumps({"strings_in_code": len(rows), "per_language": counts(rows)}, ensure_ascii=False, indent=1)); return 0
    c = write_workbook(rows, a.out)
    print(f"written: {a.out}  ({len(rows)} strings x {len(TARGETS)} languages)")
    for l in TARGETS: print(f"  {l}: {c[l]['strings']} strings, {c[l]['missing']} missing, about {c[l]['minutes']} min")
    return 0

if __name__ == "__main__":
    sys.exit(main())
