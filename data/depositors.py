"""depositors.py - Lantern (sample museum: MNAR) - who owns the works the museum holds on deposit? (8 Oct 2026; 13 Oct)

The deposits by owner, from the record view - read-only, no Azure call, no write. A loan of a deposited work needs its owner's
agreement and a commercial licence is referred to the owner (rule v0.5, licensing v0.2), so this is the list of who those requests
go to. (rule v0.5): a work counts as a deposit when its own legal status or deposit field says so - the same test as
cachet_v0.deposit_clause - not when a decision blocked it (the old rule's BLOCKED_DEPOT status counted too, for a view taken before
the re-decision - no longer, see v0.5.1 below). (8 Oct: the script first sized a "one consent per depositor" action; that workflow is withdrawn.)

13 Oct 2026 (rule v0.5.1): the deposit test is cachet_v0's own (states_deposit, deposit_clause - imported, not copied): a clause
states a deposit when it BEGINS with "dépôt"/"depot" or says "en dépôt"; a clause that states a prohibition never does. The
substring test read the musée Condé's « interdiction de prêt et de dépôt » (the condition of the duc d'Aumale's gift: the works
may never be lent or deposited) as a deposit - 362 "deposits", 72 % of the real works; about 8 may be real (Augustins, Toulouse). The
old BLOCKED_DEPOT status no longer counts: R1 set it from that same misreading, so only the record's own words decide.

13 Oct 2026 (rule v0.5.2): the deposit field is Joconde's « Lieu de dépôt » - WHERE a work is deposited, not who owns it. Two lists:
the deposits RECEIVED, by owner (cachet_v0.deposit_clause: the legal status states it, or the Lieu de dépôt is the museum itself on
another owner's work - notice 00000083429, « Dépôt de l'Etat »); and the museum's OWN works placed elsewhere, by place
(cachet_v0.placed_at - « chambre de commerce, Toulouse »: a loan is the museum's own decision once the work is recalled).

Dev box, repo root, after  python data\\load_events.py --replay  (which writes records_view.json):
    python data\\depositors.py
    python data\\depositors.py --view records_view.json --top 20
"""
from __future__ import annotations
import argparse, collections, json, os, re, sys, unicodedata

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "agents"))
from cachet_v0 import deposit_clause, placed_at, states_deposit   # noqa: E402  - the rule's own reading (v0.5.2)


def norm(s: str) -> str:
    """One key per depositor: lower-case, accents folded, the words 'depot/dépôt de/du/de la/des' and dates removed, spaces squeezed."""
    parts = [x.strip() for x in str(s or "").split(";") if x.strip()]              # 9 Oct: the deposit clause of a "propriété … ; dépôt …" status (as the Workbench folds it, main.depositor_key)
    s = next((x for x in parts if states_deposit(x)), s or "")                    # 13 Oct (v0.5.1): the clause that states the deposit
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"\b(depot|dep[oô]t)\b\s*(de la|de l'|du|des|de|d')?\s*", " ", s)
    s = re.sub(r"\b(1[0-9]{3}|20[0-9]{2})\b", " ", s)
    s = re.sub(r"[;:,.()\[\]]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def depositor_of(rec: dict) -> str:
    """The owner as the rule's credit names it (v0.5.2: « Dépôt de l'Etat », « Dépôt du musée du Louvre 1937 ») - not the deposit
    field, which names a place; then the decision's basis.deposit, then the legal status."""
    r = rec.get("record") or {}
    rights = rec.get("rights") or {}
    basis = rights.get("basis") if isinstance(rights, dict) else None
    from_basis = basis.get("deposit") if isinstance(basis, dict) else None
    raw = deposit_clause(r) or from_basis or r.get("legal_status") or ""
    return str(raw).strip()


def is_deposit(rec: dict) -> bool:
    """A deposit RECEIVED by the record's own words - cachet_v0.deposit_clause itself (v0.5.2): the legal status states it, or the
    Lieu de dépôt is the museum itself on another owner's work. A donor's « interdiction de prêt et de dépôt » is no deposit, a Lieu
    de dépôt elsewhere is the museum's own work placed there, and the old BLOCKED_DEPOT status no longer counts."""
    return deposit_clause(rec.get("record") or {}) is not None


def place_key(place: str) -> str:
    """One key per place: accents folded, lower-case, punctuation to spaces."""
    s = unicodedata.normalize("NFKD", place or "").encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s)).strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--view", default="records_view.json")
    ap.add_argument("--top", type=int, default=15)
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        with open(a.view, encoding="utf-8-sig") as f:
            view = json.load(f)
    except FileNotFoundError:
        print(f"{a.view} not found - run  python data\\load_events.py --replay  first (dev box)"); return 1
    view = view.get("objects", view) if isinstance(view, dict) else view
    view = [r for r in view if isinstance(r, dict)]
    received = [r for r in view if is_deposit(r)]                                  # rule v0.5.2: a deposit received, in the record's own words
    placed = [(r, p) for r, p in ((r, placed_at(r.get("record") or {})) for r in view) if p]
    print(f"{len(view)} objects in the view - {len(received)} deposit(s) received (held for another owner) - "
          f"{len(placed)} of the museum's own works placed elsewhere")

    print(f"\n1. Deposits received, by owner ({len(received)})")
    if received:
        keyed = collections.Counter(); sample = {}
        unknown = 0
        for r in received:
            raw = depositor_of(r)
            k = norm(raw)
            if not k:
                unknown += 1; k = "(no depositor named in the record)"
            keyed[k] += 1; sample.setdefault(k, raw)
        print(f"{len(keyed)} distinct owners - {unknown} record(s) name none")
        print(f"{'works':>6}  owner (as the rule's credit names it)")
        shown = 0
        for k, n in keyed.most_common(a.top):
            print(f"{n:6}  {(sample[k] or k)[:110]}"); shown += n
        top5 = sum(n for _, n in keyed.most_common(5))
        print(f"the five largest owners cover {top5} of {len(received)} ({100.0 * top5 / len(received):.0f} %); shown {shown} of {len(received)}")
        print("these are the owners a loan request (their agreement) or a commercial licence request (referred to them) goes to")

    print(f"\n2. The museum's own works placed elsewhere, by place ({len(placed)})")
    if placed:
        places = collections.Counter(); sample = {}; refs = collections.defaultdict(list)
        for r, p in placed:
            k = place_key(p); places[k] += 1; sample.setdefault(k, p); refs[k].append(str(r.get("objectId") or "?"))
        print(f"{'works':>6}  place (the Lieu de dépôt, institution first)")
        for k, n in places.most_common(a.top):
            print(f"{n:6}  {sample[k][:80]}  - {', '.join(refs[k][:6])}{' ...' if n > 6 else ''}")
        print("the museum owns these: a loan is its own decision once the work is recalled; licences follow copyright as for any of its works")
    return 0


if __name__ == "__main__":
    sys.exit(main())
