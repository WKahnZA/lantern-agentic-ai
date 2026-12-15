"""configure.py - puts your Azure names and addresses into every script, template, test and document, from one file.

    1. Edit lantern.settings.json: change the values under "settings" (keep the keys).
    2. python configure.py --check     shows what would change, and where; changes nothing
    3. python configure.py             applies it, then records the names it applied under "applied"

Run it again whenever you change a name: it replaces the names it applied last time with the new ones. It never touches
binary files, the .git folder or this script. The repository ships with the sample environment's names."""
import json, os, re, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SETTINGS = os.path.join(ROOT, "lantern.settings.json")
SKIP_DIRS = {".git", ".venv-local", ".local", "node_modules", "__pycache__"}
SKIP_FILES = {"lantern.settings.json", "configure.py", "publish.ps1"}
BINARY = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".gz", ".zip", ".pdf", ".docx", ".xlsx", ".pptx", ".woff", ".woff2", ".mp4", ".parquet")
# Azure's naming rules, enough to catch a typo before it reaches a deployment
RULES = {
    "storageAccount": (r"[a-z0-9]{3,24}", "3 to 24 lowercase letters and digits"),
    "keyVault": (r"[a-zA-Z](?!.*--)[a-zA-Z0-9-]{1,22}[a-zA-Z0-9]", "3 to 24 letters, digits and single hyphens, starting with a letter"),
    "cosmosAccount": (r"[a-z0-9][a-z0-9-]{1,42}[a-z0-9]", "3 to 44 lowercase letters, digits and hyphens"),
    "workbenchApp": (r"[a-z][a-z0-9-]{0,30}[a-z0-9]", "2 to 32 lowercase letters, digits and hyphens, starting with a letter"),
    "visitorApp": (r"[a-z][a-z0-9-]{0,30}[a-z0-9]", "2 to 32 lowercase letters, digits and hyphens, starting with a letter"),
    "agentsApp": (r"[a-z][a-z0-9-]{0,30}[a-z0-9]", "2 to 32 lowercase letters, digits and hyphens, starting with a letter"),
    "resourceGroup": (r"[\w.()-]{1,89}[\w()-]", "1 to 90 letters, digits, '.', '_', '-', '(' and ')'"),
}
DEFAULT_RULE = (r"[a-z0-9][a-z0-9.-]*[a-z0-9]", "lowercase letters, digits, dots and hyphens")


def load():
    with open(SETTINGS, encoding="utf-8") as f:
        return json.load(f)


def problems(settings):
    out = []
    for k, v in settings.items():
        if k.startswith("_"):
            continue
        rx, say = RULES.get(k, DEFAULT_RULE)
        if not isinstance(v, str) or not re.fullmatch(rx, v):
            out.append(f"{k} = {v!r}: use {say}")
    values = [v for k, v in settings.items() if not k.startswith("_")]
    for v in set(values):
        if values.count(v) > 1:
            out.append(f"{v!r} is used for more than one setting")
    return out


def mapping(applied, settings):
    """old -> new, for the settings whose value changed; the longest names first, so a name inside another is safe."""
    pairs = [(applied[k], settings[k]) for k in settings if not k.startswith("_") and k in applied and applied[k] != settings[k]]
    return sorted(pairs, key=lambda p: -len(p[0]))


def replace_all(text, pairs):
    """Replace each old name where it stands as a name: not inside a longer word of letters and digits."""
    if not pairs:
        return text, 0
    rx = re.compile("|".join(rf"(?<![A-Za-z0-9]){re.escape(o)}(?![A-Za-z0-9])" for o, _ in pairs))
    new = dict(pairs)
    return rx.subn(lambda m: new[m.group(0)], text)


def files():
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for f in fn:
            if f in SKIP_FILES or f.lower().endswith(BINARY):
                continue
            yield os.path.join(dp, f)


def main(argv):
    check = "--check" in argv
    data = load()
    settings, applied = data["settings"], data.get("applied", data["settings"])
    bad = problems(settings)
    if bad:
        print("lantern.settings.json has values Azure would refuse:\n  " + "\n  ".join(bad))
        return 1
    pairs = mapping(applied, settings)
    if not pairs:
        print("Nothing to change: the files already use the names in lantern.settings.json.")
        return 0
    for o, n in pairs:
        print(f"  {o}  ->  {n}")
    total, changed = 0, []
    for p in files():
        try:
            with open(p, encoding="utf-8", newline="") as f:
                text = f.read()
        except (UnicodeDecodeError, OSError):
            continue
        new, n = replace_all(text, pairs)
        if n:
            total += n
            changed.append((os.path.relpath(p, ROOT), n))
            if not check:
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(new)
    for p, n in sorted(changed):
        print(f"  {n:4}  {p}")
    if check:
        print(f"--check: {total} replacements in {len(changed)} files would be made. Nothing was changed.")
        return 0
    data["applied"] = dict(settings)
    with open(SETTINGS, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"Done: {total} replacements in {len(changed)} files. lantern.settings.json now records these names as applied.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
