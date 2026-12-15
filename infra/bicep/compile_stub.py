"""compile_stub.py - unit 23 (16 Oct 2026). Writes roles.resolved.json with PLACEHOLDER ids so `bicep build` can compile in CI,
where there is no Azure sign-in. COMPILE ONLY: a deployment needs resolve-roles.ps1 (the real ids, resolved by name). Refuses to
overwrite a file that resolve-roles.ps1 wrote.

    python compile_stub.py            writes the stub (or keeps a real file)
    python compile_stub.py --check    exit 1 if roles.resolved.json is a stub (the what-if/deploy guard)
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = os.path.join(HERE, "roles.json"); OUT = os.path.join(HERE, "roles.resolved.json")
ZERO = "00000000-0000-0000-0000-000000000000"

def is_stub(path):
    try: return json.load(open(path, encoding="utf-8")).get("stub") is True
    except Exception: return False

def main(argv):
    if "--check" in argv:
        if not os.path.exists(OUT) or is_stub(OUT):
            print("roles.resolved.json is missing or a compile stub: run resolve-roles.ps1 before a what-if or a deployment"); return 1
        print("roles.resolved.json holds resolved ids"); return 0
    if os.path.exists(OUT) and not is_stub(OUT):
        print("roles.resolved.json holds resolved ids - kept"); return 0
    spec = json.load(open(SPEC, encoding="utf-8"))
    stub = {"stub": True, "note": "COMPILE ONLY - placeholder ids; resolve-roles.ps1 writes the real file",
            "roles": {k: ZERO for k in spec["roles"]},
            "policies": {k: f"/providers/Microsoft.Authorization/policyDefinitions/{ZERO}" for k in spec["policies"]}}
    with open(OUT, "w", encoding="utf-8") as f: json.dump(stub, f, indent=2)
    print(f"compile stub written: {len(stub['roles'])} roles, {len(stub['policies'])} policies (placeholders)"); return 0

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
