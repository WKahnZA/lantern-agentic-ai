"""show_field.py - one field of a golden-set score file, each proposal beside the curator's value (16 Oct 2026).

Usage, in eval:   python show_field.py golden_set_score-v0.8.0.json inscription
                  python show_field.py golden_set_score-v0.8.0.json description --all
Default: the rejected and edited rows; --all adds the accepted ones. Read-only: no model, no store, no network."""
import json
import sys
import textwrap


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    path, field = argv[1], argv[2]
    show = {"rejected", "edited"} | ({"accepted"} if "--all" in argv else set())
    with open(path, encoding="utf-8") as f:
        run = json.load(f)
    rows = [r for r in run.get("rows", []) if r.get("field") == field and r.get("verdict") in show]
    prompt = (run.get("folio") or {}).get("prompt_version", "?")
    print(f"{path} - {field} - {len(rows)} row(s): {', '.join(sorted(show))} - Folio prompt {prompt}")
    for r in rows:
        print(f"\n{r.get('ref')}  {r.get('model')}  {str(r.get('verdict')).upper()}  (share {r.get('share')})")
        print("  Folio:     " + textwrap.shorten(str(r.get("value")), 400, placeholder=" ..."))
        print("  Reference: " + textwrap.shorten(str(r.get("reference")), 400, placeholder=" ..."))
        if r.get("why"):
            print("  Why:       " + str(r.get("why"))[:200])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
