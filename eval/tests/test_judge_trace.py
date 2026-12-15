"""Offline checks for unit 52's measurement (21 Oct 2026; 52b: trace_eval v1.2 - the origin, the known links listed, the M13 line): eval/trace_eval.py --model (Trace v1.0's reading, replayed from
the recorded answers) and eval/judge_trace.py (a judge reads each kept link against its quote), end to end into a temporary folder.
No Azure, no network, no model: sockets are blocked and every attempt is counted. Run: python eval/tests/test_judge_trace.py

52f (22 Oct 2026): judge-trace v1.2 - the judge's role list gains Trace v1.2.2's four sides, each with Trace's own line (read from
trace_model.py), and two SIDE controls (real quotes of the provenance set, a holder put on the wrong side) in a call of their own: six
controls on a file shaped like 52e's live one. Two checks rewritten on purpose (the dry run's and the estimate's counts); nine new,
among them a recorded verdict set replayed - the seven links of 52e's live run that the judge v1.1 rejected (STAGED/52f-judge-new-roles/
INPUTS.md), with its verdicts as printed - and the live path run end to end with the judge's answers stood in (no model)."""
from __future__ import annotations
import socket

ATTEMPTS: list[str] = []


def _blocked(*a, **k):
    ATTEMPTS.append(repr(a[:2])[:80])
    raise OSError("network blocked in test_judge_trace.py")


socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked

import contextlib, io, json, os, shutil, sys, tempfile   # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
for _p in (EVAL, os.path.join(REPO, "data"), os.path.join(REPO, "src", "agents")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
for _k in ("TRACE_MODEL", "TRACE_AGENT_NAME", "APIM_GATEWAY_URL"):
    os.environ.pop(_k, None)
import trace_eval as te       # noqa: E402
import judge_trace as jt      # noqa: E402
import trace_model as TM      # noqa: E402

OK = FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global OK, FAIL
    if cond:
        OK += 1; print("ok   " + name)
    else:
        FAIL += 1; print("FAIL " + name + (f" - {detail}" if detail else ""))


def quiet(fn, *a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*a)
    return rc, buf.getvalue()


tmp = tempfile.mkdtemp(prefix="judge_trace_test_")
try:
    out = os.path.join(tmp, "trace_eval-live-model-2026-10-21.json")
    sys.argv = ["trace_eval.py", "--offline", "--model", "--out", out, "--md"]
    rc, text = quiet(te.main)
    doc = json.load(open(out, encoding="utf-8")) if os.path.exists(out) else {}
    s = doc.get("summary") or {}
    check("trace_eval --offline --model runs Trace v1.0 with the recorded answers and says it is a dry run of the scorer", rc == 0 and "REPLAYED from recorded answers" in text
          and "(DRY RUN - recorded answers)" in text and doc.get("model", {}).get("kind") == "recorded answers")
    check("the F-16 targets hold with the reading: flagged 4 of 4, false flags 0 of 1, invented 0 (the model's links included)",
          s.get("flagged_where_applies") == "4 of 4" and s.get("false_flags") == "0 of 1" and s.get("met", {}).get("invented") is True and s.get("model", {}).get("invented") == 0)
    check("the new measures are printed: known links (recall), extra links for a person, leads, suggestions, time p50 / p95, tokens and cost",
          "known links 25 of 25" in text and "EXTRA (for a person): P3" in text and "leads 15" in text and "suggestions 10" in text
          and "TIME Trace an object: p50" in text and "TOKENS an object:" in text)
    check("recorded answers carry no tokens: the cost line says so (never a guess)", "not computed (no tokens reported)" in text)
    check("52b (trace_eval v1.2): the origin found is counted (2 of 5 with the recorded answers) and each object's known links are listed",
          s.get("model", {}).get("origin_found") == "2 of 5" and "ORIGIN found 2 of 5" in text and "known found: Hans Wendland, Walter Andreas Hofer" in text)
    check("52b: one M13 line is printed and stored, each figure with its kind, the stated allowance and assumption named, the replay said",
          "M13 line (paste into the measurement plan's M13 row" in text and s.get("m13_line", "").startswith("M13 · provenance set")
          and all(k in s["m13_line"] for k in ("[measured by the system]", "[stated allowance]", "[stated assumption]", "REPLAYED answers, not the model")))
    sys.argv = ["trace_eval.py", "--stub", "--model"]
    rc2, text2 = quiet(te.main)
    sys.argv = ["trace_eval.py", "--offline", "--record"]
    rc3, text3 = quiet(te.main)
    check("--model with --stub is refused; --record needs --live --model", rc2 == 2 and "--model needs" in text2 and rc3 == 2 and "--record needs --live --model" in text3)
    jout = os.path.join(tmp, "judge.json")
    rc4, text4 = quiet(jt.main, ["--files", out, "--dry-run", "--out", jout, "--md"])
    jd = json.load(open(jout, encoding="utf-8")) if os.path.exists(jout) else {}
    js = jd.get("summary") or {}
    # 52f: rewritten on purpose (v1.1: controls n 5, agree 5) - the two side controls join, and the stub (rule 1) cannot refuse them
    check('judge_trace --dry-run reads the result file: every kept link judged (28); one control per chain refused (5 of 5); the two side controls added (7 in all), which the stub - rule 1 - cannot refuse, and the line says so',
          rc4 == 0 and js.get("links") == 28 and js.get("chains") == 5 and js.get("controls", {}).get("n") == 7 and js.get("controls", {}).get("agree") == 5
          and js.get("controls", {}).get("sides") == {"n": 2, "agree": 0} and "DRY RUN" in text4
          and "on 5 of 7 control links - 71.4 % (the side controls: 0 of 2) (by construction: the stub IS rule 1, so it cannot tell the sides apart)" in text4)
    rc5, text5 = quiet(jt.main, ["--files", out, "--estimate"])
    # 52f: rewritten on purpose (v1.1: "5 chain(s), 28 link(s) and 5 control(s)")
    check('estimate prices the live run before any call (one call per chain, and one for the side controls)',
          rc5 == 0 and "5 chain(s), 28 link(s) and 7 control(s) (2 of them the side controls, in a call of their own); 6 call(s)" in text5 and "about USD" in text5)
    empty = os.path.join(tmp, "trace_eval-offline.json")
    sys.argv = ["trace_eval.py", "--offline", "--out", empty]
    quiet(te.main)
    rc6, text6 = quiet(jt.main, ["--files", empty, "--dry-run"])
    check("a run made with the switch off has no model link: the judge says so and stops", rc6 == 2 and "no kept model link" in text6)
    rc7, text7 = quiet(jt.main, ["selftest"])
    check("judge_trace's own selftest passes", rc7 == 0 and "0 failed" in text7, text7[-200:])
    sys.argv = ["trace_eval.py", "selftest"]
    rc8, text8 = quiet(te.main)
    check("trace_eval's selftest passes, with its model checks", rc8 == 0 and "0 failed" in text8, text8[-200:])
    # ---- 52f: judge-trace v1.2 ----
    SIDES = ("received_on_deposit", "deposited", "returned", "received_back")
    check("52f: judge-trace v1.2 (v1.1's line kept); its role list is v1.1's 16, in order, then Trace's four sides, read from Trace's own "
          "list - every role Trace may write is on it",
          jt.VERSION.startswith("judge-trace-v1.2-") and 'v1.1 line kept: VERSION = "judge-trace-v1.1-' in open(jt.__file__, encoding="utf-8").read()
          and jt.ROLES == jt.ROLES_V11 + SIDES and len(jt.ROLES_V11) == 16 and jt.NEW_ROLES == SIDES and set(TM.ROLES) <= set(jt.ROLES))
    check("52f: each side is defined in the judge's prompt by the one line Trace's prompt gives it, equal to Trace's (one place both read)",
          all(f"; {r}: {TM.ROLE_LINES[r]}" in jt.SYSTEM and f"- {r}: {TM.ROLE_LINES[r]}" in TM.INSTRUCTIONS and jt.ROLE_GLOSS[r] is TM.ROLE_LINES[r]
              for r in SIDES) and ", ".join(jt.ROLES) + "; or null" in jt.SYSTEM)
    import hashlib
    v11 = jt.SYSTEM.replace(", " + ", ".join(SIDES) + "; or null", "; or null", 1)
    for r in SIDES:
        v11 = v11.replace(f"; {r}: {TM.ROLE_LINES[r]}", "", 1)
    check("52f: nothing else in the prompt changed - less the four names and their four lines it is v1.1's, byte for byte (md5 8b79421c...); "
          "the instructions' other lines, the failure modes and v1.1's five glosses as they were",
          hashlib.md5(v11.encode("utf-8")).hexdigest() == "8b79421c94613f60f9795703a1b11568"
          and sorted(jt.FAILURE_MODES) == ["how_misread", "merged_events", "not_a_holder", "other", "wrong_date", "wrong_place", "wrong_role"]
          and {k: jt.ROLE_GLOSS[k] for k in jt.ROLE_GLOSS_V11} == jt.ROLE_GLOSS_V11 and sorted(jt.ROLE_GLOSS_V11) == ["deposit", "location", "mnr_attribution", "recovery", "restitution"])

    def lk(holder, role, how, quote, date=None):
        return {"holder": holder, "role": role, "date": date, "place": None, "how": how, "quote": quote}
    Q_HOFF = "puis déposé par Heinrich Hoffmann, Munich, au Führerbau lors de la débâcle allemande"
    Q_SOLDAT = ("Le tableau fait partie d'un lot d\u2019œuvres confiées par un officier allemand en poste à Paris à un soldat de la Wehrmacht, "
                "à la fin de la guerre")
    # A file shaped like 52e's live one (4 chains with a control each): the seven links INPUTS.md lists, with Trace's roles, its "how" and
    # its quotes (the quote of 5 with the set's own apostrophe), and two links written for this test from the set's text (P3's Friedrich
    # Welz, P5's État) so that every chain has a control.
    rows = [("P2", "PROV-TEST-P2", [lk("Heinrich Hoffmann", "deposited", "déposé par Heinrich Hoffmann, Munich, au Führerbau", Q_HOFF),
                                    lk("Führerbau", "received_on_deposit", "déposé par Heinrich Hoffmann, Munich, au Führerbau", Q_HOFF),
                                    lk("musée Calvet d'Avignon", "received_on_deposit", "déposé au musée Calvet d'Avignon", "puis déposé au musée Calvet d'Avignon en 1953")]),
            ("P3", "PROV-TEST-P3", [lk("Mobilier national", "received_on_deposit", "déposé au Mobilier national", "Le tableau est déposé au Mobilier national de 1964 (4) à 1975 (5)"),
                                    lk("Friedrich Welz", "buyer", "acheté", "Le tableau est acheté 4 500 RM à Rudolf Holzapfel, de Paris, le 15 octobre 1941, par Friedrich Welz", "le 15 octobre 1941")]),
            ("P4", "PROV-TEST-P4", [lk("un soldat de la Wehrmacht", "received_on_deposit", "confiées par un officier allemand en poste à Paris à", Q_SOLDAT),
                                    lk("République Fédérale d'Allemagne", "returned", "est restitué par", "Le tableau est restitué par la République Fédérale d'Allemagne en 1994")]),
            ("P5", "PROV-TEST-P5", [lk("musée de Vendôme", "received_on_deposit", "avec dépôt en 1872 au", "Fonds National d'Art Contemporain (PFH-388) avec dépôt en 1872 au musée de Vendôme"),
                                    lk("Etat", "commission", "commandée par", "Copie partielle, commandée par l'Etat")])]
    with open(os.path.join(EVAL, "provenance_set.json"), encoding="utf-8") as f:
        pset = {c["id"]: c["record"] for c in json.load(f)["chains"]}
    flat = lambda x: " ".join(str(x).split())
    check("52f: the file's quotes are the provenance set's own text (each in its record), and so are the side controls' quotes",
          all(any(flat(l["quote"]) in flat(v) for v in pset[cid].values() if isinstance(v, str)) for cid, _, ls in rows for l in ls)
          and all(flat(c["quote"]) in flat(pset[c["chain"]]["history"]) for c in jt.SIDE_CONTROLS))
    f52e = os.path.join(tmp, "trace_eval-live-model-2026-10-22.json")
    jt.write_json(f52e, {"runner": "trace-eval-v1.5-2026-10-22", "mode": "live", "rows": [{"id": i, "source_ref": r, "payload": {"model_links": ls}} for i, r, ls in rows]
                         + [{"id": "P1", "source_ref": "SYN-0003", "payload": {"model_links": []}}]})
    items = jt.items_of(jt.load_results([f52e]))
    side = items[-1]
    check("52f: six controls on a file shaped like 52e's - the four v1.1 makes (one per chain, as before) and the two side controls, last, in a "
          "call of their own (S1 Heinrich Hoffmann as received_on_deposit, S2 the République Fédérale d'Allemagne as received_back: each the "
          "side Trace's own rule does not read); none without a chain",
          [it["id"] for it in items] == ["P2", "P3", "P4", "P5", "sides"] and [sum(1 for l in it["links"] if l["control"]) for it in items] == [1, 1, 1, 1, 2]
          and [(l["id"], l["holder"], l["role"]) for l in side["links"]] == [("S1", "Heinrich Hoffmann", "received_on_deposit"), ("S2", "République Fédérale d'Allemagne", "received_back")]
          and [TM.quote_role(l["holder"], l["quote"], l["date"])[0] for l in side["links"]] == ["deposited", "returned"]
          and all(l["control"] for l in side["links"]) and jt.items_of([{"_file": "x", "rows": [{"id": "P1", "payload": {"model_links": []}}]}]) == [])
    est = jt.estimate(items, "gpt-5.4")
    rc9, text9 = quiet(jt.main, ["--files", f52e, "--estimate"])
    check("52f: the estimate counts the side controls' call: 5 calls for 4 chains, 70 tokens out per link judged (9 links and 6 controls), "
          "and the line says it",
          est["calls"] == 5 and est["tokens_out"] == 70 * 15 and est["usd"] > 0 and rc9 == 0
          and "4 chain(s), 9 link(s) and 6 control(s) (2 of them the side controls, in a call of their own); 5 call(s)" in text9)

    class Replay:
        """The judge's answers recorded: one JSON answer per call (keyed by the chain's id, « sides » for the side controls), read by the
        judge's own parser and counted by its own code - no model."""
        def __init__(self, answers, tokens=(1200, 260)):
            self.answers, self.tokens, self.calls = answers, tokens, []

        def __call__(self, item):
            self.calls.append(item["id"])
            text = json.dumps(self.answers.get(item["id"], {"links": []}), ensure_ascii=False)
            return jt.parse_verdicts(text, [l["id"] for l in item["links"]]), {"in": self.tokens[0], "out": self.tokens[1]}

    def v(i, sup, fm=None, why=""):
        return {"id": i, "supported": sup, "failure_mode": fm, "why": why}
    WR, NS, NH = "wrong_role", "not_supported", "not_a_holder"
    # 22 Oct, judge-trace v1.1 on 52e's file, as printed (INPUTS.md): the seven links that carry the new names, each wrong_role with the
    # judge's reason. Written for this test: the two added links supported and the four controls refused (22 Oct: 4 of 4; their reasons
    # were not printed). v1.1 had no side controls: no answer for them.
    rec_22oct = {"P2": {"links": [v("L1", NS, WR, "Role should be deposit, not deposited; quote says Heinrich Hoffmann deposited it at the Führerbau."),
                                  v("L2", NS, WR, "Received_on_deposit is not an allowed/source role; quote only gives location/deposit destination, Führerbau."),
                                  v("L3", NS, WR, "Quote says deposited at musée Calvet d'Avignon in 1953; role should be deposit, not received_on_deposit."),
                                  v("C4", NS, NH, "control")]},
                 "P3": {"links": [v("L1", NS, WR, "Role must be one of the allowed values; quote supports deposit/location at Mobilier national, not 'received_on_deposit'."),
                                  v("L2", "supported"), v("C3", NS, NH, "control")]},
                 "P4": {"links": [v("L1", NS, WR, "Role 'received_on_deposit' is not among allowed roles; quote only says entrusted to a Wehrmacht soldier."),
                                  v("L2", NS, WR, "Allowed role is restitution, not returned; quote says restituted by the Federal Republic of Germany in 1994."),
                                  v("C3", NS, NH, "control")]},
                 "P5": {"links": [v("L1", NS, WR, "Allowed role is deposit for the depositor, not 'received_on_deposit' for the receiving museum."),
                                  v("L2", "supported"), v("C3", NS, NH, "control")]}}
    with contextlib.redirect_stdout(io.StringIO()):
        res, spend = jt.run_judge(items, Replay(rec_22oct), 1.0, None)
    s22 = jt.summarise(res)
    per = {r["id"]: sum(1 for l in r["links"] if not l["control"] and r["verdicts"][l["id"]]["supported"] == NS) for r in res if not r.get("controls_only")}
    check("52f: a recorded verdict set replayed - 22 Oct's seven, as printed: 7 not supported, all wrong_role (P2 3, P3 1, P4 2, P5 1), "
          "the controls 4 of 4 as then; the side controls, unanswered then, count as no verdict - never as agreement (4 of 6)",
          s22["links"] == 9 and s22["supported"] == {"not_supported": 7, "supported": 2} and list(s22["failure_modes"]) == [WR]
          and s22["failure_modes"][WR]["count"] == 7 and per == {"P2": 3, "P3": 1, "P4": 2, "P5": 1} and s22["chains"] == 4
          and s22["controls"]["n"] == 6 and s22["controls"]["agree"] == 4 and s22["controls"]["sides"] == {"n": 2, "agree": 0}
          and [d["link"] for d in s22["controls"]["disagree"]] == ["S1", "S2"] and {d["judge"] for d in s22["controls"]["disagree"]} == {"no_verdict"})
    # Written for this test - the answers of a judge that reads the new names (an example of the run the brief asks for, not a forecast):
    # every link supported, every control refused, the side controls as wrong_role.
    rec_v12 = {cid: {"links": [v(l, "supported") for l in ids] + [v(c, NS, NH, "the quote does not name this holder")]}
               for cid, ids, c in (("P2", ("L1", "L2", "L3"), "C4"), ("P3", ("L1", "L2"), "C3"), ("P4", ("L1", "L2"), "C3"), ("P5", ("L1", "L2"), "C3"))}
    rec_v12["sides"] = {"links": [v("S1", NS, WR, "Hoffmann placed the work on deposit: deposited, not received_on_deposit."),
                                  v("S2", NS, WR, "The Federal Republic gave the work back: returned, not received_back.")]}
    rp = Replay(rec_v12)
    live_judge = jt.LiveJudge
    jt.LiveJudge = lambda: rp                     # the live path, with the judge's answers stood in: no model, no sign-in
    try:
        jout2 = os.path.join(tmp, "judge_trace-replay.json")
        rc10, text10 = quiet(jt.main, ["--files", f52e, "--max-usd", "1", "--md", "--out", jout2])
        rec_s2 = json.loads(json.dumps(rec_v12)); rec_s2["sides"]["links"][1] = v("S2", "supported", None, "restitué par la République Fédérale")
        jt.LiveJudge = lambda: Replay(rec_s2)
        rc11, text11 = quiet(jt.main, ["--files", f52e, "--max-usd", "1", "--out", os.path.join(tmp, "judge_trace-replay-s2.json")])
    finally:
        jt.LiveJudge = live_judge
    jd2 = json.load(open(jout2, encoding="utf-8")) if os.path.exists(jout2) else {}
    s12 = jd2.get("summary") or {}
    check("52f: the live path replayed end to end (the judge's answers stood in): one call per chain, then the side controls; the line reads "
          "« 6 of 6 control links » with the side controls apart; the spend from the tokens; the file and the §3 row written",
          rc10 == 0 and rp.calls == ["P2", "P3", "P4", "P5", "sides"] and "the side controls: 2 of 2 refused" in text10
          and "9 links: {'supported': 9}" in text10
          and "calibration: the judge says not_supported on 6 of 6 control links - 100.0 % (the side controls: 2 of 2)" in text10
          and s12.get("chains") == 4 and s12.get("links") == 9 and s12.get("controls", {}).get("sides") == {"n": 2, "agree": 2}
          and (jd2.get("results") or [{}])[-1].get("controls_only") is True and [x["right"] for x in jd2["results"][-1]["sides"]] == ["deposited", "returned"]
          and jd2.get("runner", "").startswith("judge-trace-v1.2-") and jd2.get("spend", {}).get("spent_usd", 0) > 0 and "none found | 0 of 9 links" in text10)
    check("52f: a side control the judge accepts is counted against it and named (5 of 6; the side controls 1 of 2; the holder and the side given)",
          rc11 == 0 and "on 5 of 6 control links - 83.3 % (the side controls: 1 of 2)" in text11
          and {"id": "sides", "link": "S2", "judge": "supported", "holder": "République Fédérale d'Allemagne", "given": "received_back"}
          in json.load(open(os.path.join(tmp, "judge_trace-replay-s2.json"), encoding="utf-8"))["summary"]["controls"]["disagree"])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"{OK} ok, {FAIL} failed")
print(f"network attempts: {len(ATTEMPTS)}")
sys.exit(1 if FAIL or ATTEMPTS else 0)
