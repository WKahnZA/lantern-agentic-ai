"""test_configure.py - configure.py and lantern.settings.json, offline. Run: python infra/tests/test_configure.py"""
import json, os, shutil, sys, tempfile
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, ROOT)
import configure as C

results = []
def check(name, ok):
    results.append(bool(ok))
    print(("ok  " if ok else "FAIL") + "  " + name)

data = json.load(open(os.path.join(ROOT, "lantern.settings.json"), encoding="utf-8"))
S, A = data["settings"], data["applied"]
check("the shipped settings are the names the files use (settings = applied)", S == A)
check("the shipped settings pass Azure's naming rules", C.problems(S) == [])
texts = []
for p in C.files():
    try:
        texts.append(open(p, encoding="utf-8").read())
    except (UnicodeDecodeError, OSError):
        pass
blob = "\n".join(texts)
missing = [k for k, v in A.items() if v not in blob]
check("every applied name is used somewhere, so configure.py can find it" + (f" (missing: {missing})" if missing else ""), not missing)

bad = dict(S, storageAccount="St_Museum", keyVault="kv--x", visitorApp="Ca-Visitor")
msgs = C.problems(bad)
check("names Azure would refuse are reported, one line each", len(msgs) == 3 and any("storageAccount" in m for m in msgs))
check("one name used for two settings is reported", any("more than one" in m for m in C.problems(dict(S, keyVault=S["redis"]))))
pairs = C.mapping({"a": "rg-x", "b": "ca-visitor-x", "c": "same"}, {"a": "rg-y", "b": "ca-guide-y", "c": "same"})
check("only the changed names are mapped, the longest first", pairs == [("ca-visitor-x", "ca-guide-y"), ("rg-x", "rg-y")])
t, n = C.replace_all("az containerapp show -n ca-visitor-x -g rg-x; pe-rg-x; rg-x2; xrg-x; ca-visitor-x--0000046; https://ca-visitor-x.env",
                     [("ca-visitor-x", "ca-guide-y"), ("rg-x", "rg-y")])
check("a name is replaced where it stands as a name, never inside a longer word",
      t == "az containerapp show -n ca-guide-y -g rg-y; pe-rg-y; rg-x2; xrg-x; ca-guide-y--0000046; https://ca-guide-y.env" and n == 5)

tmp = tempfile.mkdtemp()
try:
    os.makedirs(os.path.join(tmp, "infra"))
    open(os.path.join(tmp, "infra", "a.ps1"), "w", encoding="utf-8", newline="").write('$rg = "rg-museum-demo"\r\n$app = "ca-visitor-museum-demo-frc"\r\n')
    open(os.path.join(tmp, "pic.png"), "wb").write(b"rg-museum-demo")
    new = dict(S, resourceGroup="rg-lantern-test", visitorApp="ca-guide-test")
    json.dump({"settings": new, "applied": S}, open(os.path.join(tmp, "lantern.settings.json"), "w", encoding="utf-8"))
    C.ROOT, C.SETTINGS = tmp, os.path.join(tmp, "lantern.settings.json")
    rc_check = C.main(["--check"])
    unchanged = open(os.path.join(tmp, "infra", "a.ps1"), encoding="utf-8", newline="").read().count("rg-museum-demo") == 1
    rc = C.main([])
    after = open(os.path.join(tmp, "infra", "a.ps1"), encoding="utf-8", newline="").read()
    rec = json.load(open(os.path.join(tmp, "lantern.settings.json"), encoding="utf-8"))
    check("--check changes nothing", rc_check == 0 and unchanged)
    check("apply: the new names in the scripts, line ends kept", rc == 0 and after == '$rg = "rg-lantern-test"\r\n$app = "ca-guide-test"\r\n')
    check("apply: binary files untouched", open(os.path.join(tmp, "pic.png"), "rb").read() == b"rg-museum-demo")
    check("apply: the settings file records what it applied", rec["applied"] == new)
    check("a second run finds nothing to change", C.main([]) == 0 and open(os.path.join(tmp, "infra", "a.ps1"), encoding="utf-8", newline="").read() == after)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

failed = results.count(False)
print(f"{len(results) - failed} ok, {failed} failed")
sys.exit(1 if failed else 0)
