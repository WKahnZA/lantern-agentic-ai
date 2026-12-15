"""make_discovery_pool.py - the "a photograph and a name" pool (Alex's idea, 4 Oct 2026).

Fifty real records of the national catalogue (Joconde) that are NOT in the museum's corpus, reduced to a title and a photograph.
The assistants must find the rest - maker, date, technique, description, and the ownership history - by searching the national
catalogue by what the object IS (its name and what the picture shows), with a source for every link. The full records are kept
in a SEALED answers file for scoring (eval/score_discovery.py, to come). Nothing the assistants read ever contains the Joconde
reference: the pool file carries only an objectId, an inventory number and the title.

Selection: not in joconde_candidates_500.json (the corpus) - from museums other than the three stand-in museums - photograph
present - maker named (not anonymous) and not under rights (public domain; the pictures are for staff screens only, credit lines
kept by mirror_images.py) - dated - history or former-owners text of 60+ characters (there is a chain to find) - domain mix from
joconde_curate.DOMAIN_PLAN. 50 + 10 spares, seed 34, reproducible.

Run on the laptop (REPO folder), where data\\raw\\joconde.parquet already is (joconde_curate.py downloaded it on 15 Sept):
    python data\\make_discovery_pool.py
    python data\\make_discovery_pool.py --parquet data\\raw\\joconde.parquet --n 50 --spares 10
Outputs (data\\curated\\):
    discovery_pool.json     objectId DISC-0001..., inventory MNAR-D-2026.n, title            <- what the assistants will see
    discovery_mirror.json   ref = DISC id, pop_url, has_image                                <- for:  mirror_images.py --records
    discovery_answers.json  SEALED: every field, the Joconde reference, the holding museum, POP address  <- scorer only
Nothing is loaded anywhere. load_discovery.py (to come) registers the pool in the store when Alex decides (6 Nov gate at the latest).

v0.2 (16 Oct 2026, M13 option B): --exclude may be given more than once (each file adds to the corpus, which is always left out);
the works of every M13 sealed set (eval\\sessions\\M13-intake-*.json, m13_intake.py plan) are always left out, the swapped-out ones
too - December's pool never redraws a work timed in M13.
"""
import argparse, glob, json, os, random, sys, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    from joconde_curate import COLUMN_CANDIDATES, resolve_columns, DOMAIN_PLAN, MUSEUMS      # the column names proven on 15 Sept
except Exception as ex:                                                                      # pragma: no cover
    print(f"could not import joconde_curate.py from {HERE}: {ex}"); sys.exit(1)

ANON = ("anonyme", "inconnu", "non identifié", "école", "atelier", "entourage", "suiveur", "manière", "d'après", "attribué")
TRUE = ("oui", "true", "1", "yes", "vrai", "o", "y")


CORPUS = os.path.join(HERE, "curated", "joconde_candidates_500.json")
M13_SESSIONS = os.path.join(os.path.dirname(HERE), "eval", "sessions")       # v0.2: where m13_intake.py keeps its sealed sets


def s(v):
    return "" if v is None or (isinstance(v, float) and v != v) else str(v).strip()


def refs_in_file(path):
    """v0.2 - the national-catalogue references a JSON file names: a list of records (« ref ») or of references, the discovery
    answers (« joconde_ref »), or an M13 sealed set (each object's sealed « ref » and every work swapped out)."""
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    items = (data.get("objects") or data.get("records") or []) if isinstance(data, dict) else data
    out = set()
    for it in items or []:
        if isinstance(it, str):
            out.add(s(it))
        elif isinstance(it, dict):
            out.add(s(it.get("joconde_ref") or (it.get("sealed") or {}).get("ref") or it.get("ref")))
    if isinstance(data, dict):
        out |= {s(x.get("out")) for x in data.get("swapped") or [] if isinstance(x, dict)}
    out.discard("")
    return out


def m13_sets(folder=None):
    return sorted(glob.glob(os.path.join(folder or M13_SESSIONS, "M13-intake-*.json")))


def left_out(excludes, folder=None, log=print):
    """v0.2 - the corpus, every --exclude file, and the works of every M13 sealed set: never drawn."""
    excluded = set()
    for path in dict.fromkeys([CORPUS] + list(excludes or [])):
        if os.path.exists(path):
            refs = refs_in_file(path)
            excluded |= refs
            log(f"references excluded ({os.path.basename(path)}): {len(refs)}")
        else:
            log(f"  WARNING: {path} not found - nothing excluded from it")
    sets, m13 = m13_sets(folder), set()
    for path in sets:
        m13 |= refs_in_file(path)
    log(f"M13 sealed sets left out: {len(sets)} set(s), {len(m13)} work(s)")
    return excluded | m13


def truthy(v):
    return s(v).lower() in TRUE or "http" in s(v).lower()


def group_of(domain):
    d = domain.lower()
    for g, (keys, _n) in DOMAIN_PLAN.items():
        if any(k in d for k in keys):
            return g
    return None


def load_parquet(path):
    import pandas as pd                                           # pandas + pyarrow are on the laptop (curation step)
    import pyarrow.parquet as pq
    cols = resolve_columns(pq.read_schema(path).names)
    df = pd.read_parquet(path, columns=sorted(set(cols.values())))
    df = df.rename(columns={src: dst for dst, src in cols.items()})
    return df.to_dict("records")


def eligible(rec, excluded):
    if s(rec.get("ref")) in excluded or not s(rec.get("ref")):
        return False, "in corpus or no ref"
    museum = s(rec.get("museum_name")).lower()
    if any(m.lower() in museum for m in MUSEUMS):
        return False, "stand-in museum"
    if not truthy(rec.get("image")) and not truthy(rec.get("has_image")):
        return False, "no photograph"
    title, author = s(rec.get("title")), s(rec.get("author"))
    if len(title) < 4 or len(title) > 90 or not author or any(a in author.lower() for a in ANON):
        return False, "title or maker unusable"
    if truthy(rec.get("artist_under_rights")) or truthy(rec.get("rights_flag")):
        return False, "artist under rights"
    if not s(rec.get("date")):
        return False, "undated"
    prov = s(rec.get("history")) + " " + s(rec.get("former_owners"))
    if len(prov.strip()) < 60:
        return False, "no chain to find"
    if not group_of(s(rec.get("domain"))):
        return False, "domain outside the plan"
    return True, "ok"


def pick(records, excluded, n, spares, seed):
    rng = random.Random(seed)
    ok, why = [], {}
    for r in records:
        good, reason = eligible(r, excluded)
        why[reason] = why.get(reason, 0) + 1
        if good:
            ok.append(r)
    rng.shuffle(ok)
    total = n + spares
    quota = {g: max(1, round(total * t / sum(t for _k, t in DOMAIN_PLAN.values()))) for g, (_k, t) in DOMAIN_PLAN.items()}
    chosen, seen_museums = [], {}
    for g in quota:                                       # the plan's mix first, spread across museums (max 6 per museum)
        for r in [x for x in ok if group_of(s(x["domain"])) == g]:
            m = s(r.get("museum_name"))
            if len([c for c in chosen if group_of(s(c["domain"])) == g]) >= quota[g] or seen_museums.get(m, 0) >= 6:
                continue
            chosen.append(r); seen_museums[m] = seen_museums.get(m, 0) + 1
    for r in ok:                                          # fill any shortfall
        if len(chosen) >= total: break
        if r not in chosen: chosen.append(r)
    return chosen[:total], why, len(ok)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parquet", default=os.path.join(HERE, "data", "raw", "joconde.parquet"))
    ap.add_argument("--source-json", help="a JSON list of records with the curated field names (tests; instead of the Parquet)")
    ap.add_argument("--exclude", action="append", default=[], help="a JSON file of works never to draw - repeatable (v0.2); the corpus "
                    "and the M13 sealed sets in eval\\sessions are always left out")
    ap.add_argument("--out", default=os.path.join(HERE, "curated"))
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--spares", type=int, default=10)
    ap.add_argument("--seed", type=int, default=34)
    a = ap.parse_args()

    excluded = left_out(a.exclude)
    print(f"references excluded in all: {len(excluded)}")
    if a.source_json:
        with open(a.source_json, encoding="utf-8-sig") as f:
            records = json.load(f)
    else:
        if not os.path.exists(a.parquet):
            print(f"{a.parquet} not found - run  python data\\joconde_curate.py  once (it downloads the working copy)"); sys.exit(1)
        records = load_parquet(a.parquet)
    print(f"records read: {len(records):,}")

    chosen, why, n_ok = pick(records, excluded, a.n, a.spares, a.seed)
    spares = max(0, len(chosen) - a.n)
    print(f"eligible: {n_ok:,}   chosen: {len(chosen)} ({min(a.n, len(chosen))} + {spares} spares)")
    if len(chosen) < a.n:
        print(f"  WARNING: only {len(chosen)} eligible records - loosen a filter or widen the domain plan")
    print("  excluded because: " + ", ".join(f"{k} {v:,}" for k, v in sorted(why.items(), key=lambda kv: -kv[1]) if k != "ok"))

    today = datetime.date.today().isoformat()
    pool, mirror, answers = [], [], []
    for i, r in enumerate(chosen, 1):
        oid, inv = f"DISC-{i:04d}", f"MNAR-D-2026.{i}"
        pool.append({"objectId": oid, "inventory": inv, "title": s(r["title"]), "spare": i > a.n})
        mirror.append({"ref": oid, "pop_url": f"https://www.pop.culture.gouv.fr/notice/joconde/{s(r['ref'])}", "has_image": True,
                       "credit_note": "staff consultation only - never published without a clearing media licence (Cachet)"})
        full = {k: s(r.get(k)) for k in COLUMN_CANDIDATES if s(r.get(k))}
        answers.append({"objectId": oid, "inventory": inv, "joconde_ref": s(r["ref"]), "holding_museum": s(r.get("museum_name")),
                        "city": s(r.get("city")), "pop_url": mirror[-1]["pop_url"], "group": group_of(s(r["domain"])), "record": full})
    os.makedirs(a.out, exist_ok=True)
    head = {"kind": "discovery_pool", "version": "v0.1", "built": today, "seed": a.seed, "n": min(a.n, len(chosen)), "spares": spares,
            "licence": "Joconde metadata: Licence Ouverte 2.0 (Ministry of Culture); photographs: each carries its own rights - staff screens only",
            "rule": "the assistants see objectId, inventory and title only; the answers file is read by the scorer, never by an agent"}
    for name, body in (("discovery_pool.json", {**head, "objects": pool}), ("discovery_mirror.json", mirror),
                       ("discovery_answers.json", {**head, "SEALED": "answers - do not load into the store or any index", "objects": answers})):
        with open(os.path.join(a.out, name), "w", encoding="utf-8") as f:
            json.dump(body, f, ensure_ascii=False, indent=1)
        print(f"  written {os.path.join(a.out, name)}")
    by_group, by_museum = {}, {}
    for x in answers:
        by_group[x["group"]] = by_group.get(x["group"], 0) + 1; by_museum[x["holding_museum"]] = by_museum.get(x["holding_museum"], 0) + 1
    print("by group:", by_group)
    print(f"museums: {len(by_museum)} (max per museum 6)")
    print("next: python data\\mirror_images.py --records data\\curated\\discovery_mirror.json --limit 5   (dev box; then the lot)")


if __name__ == "__main__":
    main()
