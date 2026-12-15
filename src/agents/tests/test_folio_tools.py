"""Offline tests for Folio's tools (src/agents/folio_tools.py) and the authority builder (data/build_authorities.py).
Run: python src/agents/tests/test_folio_tools.py
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); AGENTS = os.path.dirname(HERE); REPO = os.path.dirname(os.path.dirname(AGENTS))
sys.path.insert(0, AGENTS); sys.path.insert(0, os.path.join(REPO, "data"))
import folio_tools as t  # noqa: E402
import build_authorities as b  # noqa: E402

failures = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond: failures.append(name)

# dates
d = t.normalise_date("2e quart 19e siècle"); check("date: 2e quart 19e siècle -> 1826-1850", (d["earliest"], d["latest"], d["precision"]) == (1826, 1850, "century-part"))
d = t.normalise_date("XVIIIe siècle"); check("date: roman century -> 1701-1800", (d["earliest"], d["latest"]) == (1701, 1800) and d["display_en"] == "18th century")
d = t.normalise_date("vers 1835"); check("date: vers -> circa ±5", (d["earliest"], d["latest"], d["precision"]) == (1830, 1840, "circa"))
d = t.normalise_date("entre 1835 et 1840"); check("date: entre ... et -> range", (d["earliest"], d["latest"], d["precision"]) == (1835, 1840, "range"))
d = t.normalise_date("fin 18e siècle"); check("date: fin -> last 30 years", (d["earliest"], d["latest"]) == (1771, 1800))
d = t.normalise_date("avant 1700"); check("date: avant -> open lower bound", d["earliest"] is None and d["latest"] == 1700)
d = t.normalise_date("sans date"); check("date: unknown stays unknown, text kept", d["precision"] == "unknown" and d["display_fr"] == "sans date")
check("date: every result bilingual", all(t.normalise_date(x)["display_en"] for x in ["1835", "19e siècle", "milieu 17e siècle"]))

# authors
a = t.parse_author("BARYE Antoine-Louis (1795-1875)"); check("author: name + life dates", (a["name"], a["born"], a["died"]) == ("BARYE Antoine-Louis", 1795, 1875))
a = t.parse_author("DURER Albrecht (1471-1528) (attribué à)"); check("author: qualifier kept", a["qualifier"] == "attribué à")
a = t.parse_author("ANONYME (France, vers 1784)"); check("author: anonymous with note", a["anonymous"] and a["note"] == "France, vers 1784")
a = t.parse_author("PICASSO Pablo (1881-)"); check("author: living/open death date -> no stray note", a["born"] == 1881 and a["died"] is None and a["note"] is None)
a = t.parse_author("MONET Claude (1840-1926) ; MANET Édouard (1832-1883)"); check("author: several authors -> first + also", a["name"] == "MONET Claude" and len(a["also"]) == 1)

# consistency (what Loupe will reuse)
c = t.date_consistent_with_author("1600", "BERCHEM Nicolaes (1620-1683)"); check("consistency: 1600 vs born 1620 -> inconsistent", c["consistent"] is False)
c = t.date_consistent_with_author("2e quart 19e siècle", "BARYE Antoine-Louis (1795-1875)"); check("consistency: range inside life -> consistent", c["consistent"] is True)
c = t.date_consistent_with_author("1600", "DURER Albrecht (1471-1528) (attribué à)"); check("consistency: qualified attribution -> cannot tell", c["consistent"] is None)
c = t.date_consistent_with_author("19e siècle", "ANONYME"); check("consistency: no life dates -> cannot tell", c["consistent"] is None)

# authority list: build from fake records, then look up
recs = [("A1", {"author": "BARYE Antoine-Louis (1795-1875)"}), ("A2", {"author": "BARYE Antoine-Louis (1795-1875)"}), ("A3", {"author": "Barye Antoine Louis (1795-1875) (attribué à)"}),
        ("B1", {"author": "DURER Albrecht (1471-1528)"}), ("C1", {"author": "ANONYME (France, vers 1784)"}), ("D1", {"author": None}),
        ("E1", {"author": "MONET Claude (1840-1926) ; MANET Édouard (1832-1883)"})]
auths = b.build(recs)
names = [a["preferred"] for a in auths]
check("build: anonymous and empty authors excluded", "ANONYME" not in names and len(auths) == 4)
check("build: one entry per artist, forms merged, counts summed", next(a for a in auths if a["preferred"] == "BARYE Antoine-Louis")["object_count"] == 3)
check("build: second author of a pair gets an entry", "MANET Édouard" in names)
check("build: most frequent first, ids sequential", auths[0]["preferred"] == "BARYE Antoine-Louis" and auths[0]["id"] == "MNAR-AUTH-0001")
check("build: qualified uses counted", next(a for a in auths if a["preferred"] == "BARYE Antoine-Louis")["qualified_uses"] == 1)
r = t.lookup_authority("Barye", auths); check("lookup: surname finds the entry with dates and count", r["matches"] and r["matches"][0]["preferred"] == "BARYE Antoine-Louis" and r["matches"][0]["died"] == 1875 and r["matches"][0]["object_count"] == 3)
r = t.lookup_authority("BARYE Antoine-Louis (1795-1875)", auths); check("lookup: full catalogue form -> exact", r["matches"][0]["match"] == "exact")
r = t.lookup_authority("Rembrandt", auths); check("lookup: unknown artist -> no match, honest note, nothing invented", not r["matches"] and "keep the author as written" in r["note"])
r = t.lookup_authority("", auths); check("lookup: empty query -> no match", not r["matches"])
check("tools: the four functions Folio v0.5 registers (the national catalogue since 5 Oct)", [f.__name__ for f in t.TOOLS] == ["lookup_authority", "normalise_date", "find_similar_objects", "search_national_catalogue"])
check("tools: every tool has a docstring (the model reads it)", all(f.__doc__ and len(f.__doc__) > 60 for f in t.TOOLS))

print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
