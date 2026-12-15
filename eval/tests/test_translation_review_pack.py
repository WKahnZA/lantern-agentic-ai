"""test_translation_review_pack.py - unit 26 (E-38, 16 Oct 2026): the native-review pack is complete and readable in under an hour.
Offline; reads the code, writes one workbook to a temporary folder.  python eval/tests/test_translation_review_pack.py
"""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE)
sys.path.insert(0, EVAL)
import translation_review_pack as T

ok = 0; fails = []
def check(name, cond):
    global ok
    if cond: ok += 1
    else: fails.append(name)

rows = T.extract()
ids = [r[0] for r in rows]
check(f"the code's visitor strings are found ({len(rows)})", len(rows) >= 100)
check("every string has a name of its own (a correction can be traced to one line)", len(ids) == len(set(ids)))
nofr = [r[0] for r in rows if not r[2].get("fr")]
check(f"every string has its French source, except the guide's date forms (French keeps the record's wording): {nofr[:4]}",
      all(i.startswith("echo_core.py:DATE_FMT.") for i in nofr))
check("'s reserves wording is in the pack", any(i.endswith(":RESERVES") for i in ids))
check("the guide's language-detection vocabulary is not (a visitor never sees it)", not any(i.endswith(":_WORDS") for i in ids))
gaps = [(r[0], l) for r in rows for l in T.TARGETS if not r[2].get(l) and not T.by_design(r[0], l)]
check(f"no language is missing a string, except where the code writes it another way: {gaps[:5]}", not gaps)
check("the same code gives the same rows, in the same order", T.extract() == rows)
c = T.counts(rows)
slow = {l: v["minutes"] for l, v in c.items() if v["minutes"] >= 60}
check(f"every language can be reviewed in under an hour at the stated pace: {slow}", not slow and all(v["strings"] > 0 for v in c.values()))

try:
    import openpyxl
except ImportError:
    openpyxl = None
    print("skip: openpyxl is not installed - the workbook checks did not run")
if openpyxl:
    out = os.path.join(tempfile.mkdtemp(), "pack.xlsx")
    T.write_workbook(rows, out)
    wb = openpyxl.load_workbook(out)
    check("one 'Read me' sheet and one sheet per language (11)", wb.sheetnames[0] == "Read me" and len(wb.sheetnames) == 12)
    for l in T.TARGETS:
        ws = wb[[n for n in wb.sheetnames if n.startswith(l + " - ")][0]]
        check(f"[{l}] one row per string, under the header", ws.max_row == len(rows) + 1 and ws["F1"].value == "Your language")
        check(f"[{l}] the reviewer's Status column offers OK / Fix / Unsure", any('"OK,Fix,Unsure"' in (dv.formula1 or "") for dv in ws.data_validations.dataValidation))
        check(f"[{l}] nothing reads MISSING", not any(str(ws.cell(row=i, column=6).value or "").startswith("MISSING") for i in range(2, ws.max_row + 1)))
    ws = wb[[n for n in wb.sheetnames if n.startswith("ar - ")][0]]
    check("Arabic is set right to left", ws["F2"].alignment.horizontal == "right" and ws["F2"].alignment.readingOrder == 2)
    ph_rows = [i for i in range(2, ws.max_row + 1) if "{date}" in str(ws.cell(row=i, column=4).value or "")]
    check("a string with {date} lists it among the placeholders to keep", ph_rows and all("{date}" in str(ws.cell(row=i, column=7).value or "") for i in ph_rows))

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
