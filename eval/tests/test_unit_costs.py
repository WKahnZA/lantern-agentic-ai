"""test_unit_costs.py: eval/unit_costs.py, offline.
No network, no az: az is a stand-in answering in the shapes the commands return - the log-analytics extension's row objects (values as
text), az monitor metrics list's {value: [{name, timeseries: [{metadatavalues, data: [{total}]}]}]} and Cost Management's
{properties: {columns, rows}} (Microsoft Learn's documented shapes); every socket is refused and counted.
Run: python eval/tests/test_unit_costs.py"""
import io, json, math, os, socket, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__)); EVAL = os.path.dirname(HERE); REPO = os.path.dirname(EVAL)
sys.path.insert(0, EVAL)
_SOCK = []
def _no_socket(*a, **k):
    _SOCK.append(a[:1]); raise OSError("offline test: no network")
socket.create_connection = _no_socket; socket.getaddrinfo = _no_socket
import telemetry_names as tn                         # noqa: E402
import unit_costs as uc                              # noqa: E402

PASSED, FAILED = [], []
def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("ok   " if cond else "FAIL ") + name)

PR = tn.prices(); RATE = tn.eur_rate()
check("prices from docs/model-prices.md section 1 (the table the cost model uses): gpt-5.4 $2.75 / $16.50, the embeddings $0.143 per 1M; EUR 1 = USD 1.1350",
      PR["gpt-5.4"] == {"in": 2.75, "out": 16.5} and PR["text-embedding-3-large"] == {"in": 0.143, "out": 0.0} and RATE == 1.135)
check("figures are cut, never rounded up", tn.cut(0.033499, 4) == 0.0334 and tn.cut(0.02999, 4) == 0.0299 and uc.money(0.02999, 1.0) == "$0.0299 · €0.0299")

# ---------------------------------------------------------------- the stand-in az
class P:
    def __init__(self, out, code=0, err=""): self.stdout, self.returncode, self.stderr = out, code, err
def rows_out(rows):
    return P(json.dumps([dict({k: (v if v is None else str(v)) for k, v in r.items()}, TableName="PrimaryResult") for r in rows]))
def tok(metric, n, **dims):
    return {"Kind": f"tokens|{metric}", "Key": json.dumps(dims), "N": n}
WINDOW = [{"Kind": "question", "Key": "answered|miss", "N": 30}, {"Kind": "question", "Key": "answered|hit", "N": 10},
          {"Kind": "question", "Key": "refused|none", "N": 5}, {"Kind": "question", "Key": "error|miss", "N": 1},
          {"Kind": "folio", "Key": "ok", "N": 4}, {"Kind": "folio", "Key": "error", "N": 1},
          {"Kind": "gateway", "Key": "gpt-5.4", "N": 90}, {"Kind": "gateway", "Key": "text-embedding-3-large", "N": 40},
          tok("Prompt Tokens", 300000, **{"Subscription ID": "visitor-guide", "Deployment ID": "gpt-5.4"}),
          tok("Completion Tokens", 30000, **{"Subscription ID": "visitor-guide", "Deployment ID": "gpt-5.4"}),
          tok("Total Tokens", 330000, **{"Subscription ID": "visitor-guide", "Deployment ID": "gpt-5.4"}),
          tok("Prompt Tokens", 5000, **{"Subscription ID": "visitor-guide", "Deployment ID": "text-embedding-3-large"})]
MONTH = [{"Kind": "journal", "Key": "AnswerServed|miss|", "N": 400}, {"Kind": "journal", "Key": "AnswerServed|hit|", "N": 100},
         {"Kind": "journal", "Key": "AnswerServed||about", "N": 20}, {"Kind": "journal", "Key": "AnswerRefused||", "N": 30},
         {"Kind": "folio_lines", "Key": "", "N": 60}]
def ts(dep, totals):
    return {"metadatavalues": [{"name": {"value": "modeldeploymentname", "localizedValue": "ModelDeploymentName"}, "value": dep}],
            "data": [{"timeStamp": f"2026-10-21T0{i}:00:00Z", "total": t} for i, t in enumerate(totals)]}
METRICS = {"cost": 0, "interval": "PT5M", "value": [
    {"name": {"value": "ProcessedPromptTokens"}, "unit": "Count", "timeseries": [ts("gpt-5.4", [200000, 130000]), ts("text-embedding-3-large", [5000])]},
    {"name": {"value": "GeneratedTokens"}, "unit": "Count", "timeseries": [ts("gpt-5.4", [33000, 100]), ts("text-embedding-3-large", [0])]}]}
BILL = {"properties": {"columns": [{"name": "Cost", "type": "Number"}, {"name": "ServiceName", "type": "String"}, {"name": "Currency", "type": "String"}],
                       "rows": [[95.75, "API Management", "USD"], [21.86, "Foundry Models", "USD"], [94.13, "Azure Cognitive Search", "USD"]]}}
START = [{"Start": "2026-10-20T11:40:12.1234567Z"}]
CALLS = []
def fake(window=WINDOW, month=MONTH, metrics=METRICS, bill=BILL, la_error=None, metrics_error=None, bill_error=None):
    def run(args, **kw):
        CALLS.append(args)
        if "--analytics-query" in args:
            if la_error:
                return P("", 1, la_error)
            kql = open(args[args.index("--analytics-query") + 1][1:], encoding="utf-8").read()
            if "summarize Start = min(TimeGenerated)" in kql:
                return rows_out(START)
            if "ContainerAppConsoleLogs_CL" in kql:
                return rows_out(month)
            return rows_out(window)
        if args[1:4] == ["monitor", "metrics", "list"]:
            return P("", 1, metrics_error) if metrics_error else P(json.dumps(metrics))
        if args[1] == "rest":
            return P("", 1, bill_error) if bill_error else P(json.dumps(bill))
        return P("", 1, "unexpected az call")
    return run
which = lambda name: "/usr/bin/az"
TMP = tempfile.mkdtemp(prefix="unit-costs-")
NOW = uc.datetime.datetime(2026, 10, 21, 7, 0, tzinfo=uc.datetime.timezone.utc)
uc.GOLDEN_DIR = TMP                                   # no golden-set file unless a test writes one
def run_main(args, run):
    out = io.StringIO(); old = sys.stdout; sys.stdout = out
    try:
        code = uc.main(args, run=run, which=which, env={}, now=NOW)
    finally:
        sys.stdout = old
    return code, out.getvalue()

# ---------------------------------------------------------------- 1 both methods, by hand
path = os.path.join(TMP, "u1.json")
code, said = run_main(["--out", path], fake())
d = json.load(open(path, encoding="utf-8"))
A, B = d["method_a"], d["method_b"]
g_cost = 0.3 * 2.75 + 0.03 * 16.5 + 0.005 * 0.143                      # the guide: chat on gpt-5.4, the embeddings at their own price
f_in, f_out = (330000 - 300000), (33100 - 30000)                       # Folio: the deployment's own count less the gateway's on gpt-5.4
f_cost = f_in * 2.75 / 1e6 + f_out * 16.5 / 1e6
check("measured, exit 0; the window from the start of request traces to now", code == 0 and d["window"] == {"start": "2026-10-20T11:40:12Z", "end": "2026-10-21T07:00:00Z",
      "why": "from the start of request traces"})
check("the counts: 45 answers (40 answered, 5 refused; 35 reached the model, 10 from the cache; the error is no answer), 4 Folio proposals (the failed run apart)",
      (d["counts"]["answers"], d["counts"]["answers_model"], d["counts"]["answers_cache"], d["counts"]["questions_other"], d["counts"]["folio_ok"], d["counts"]["folio_other"])
      == (45, 35, 10, 1, 4, 1))
check("method A, the guide: the gateway's tokens on the visitor-guide key, priced by deployment - $%.6f for 45 answers" % g_cost,
      math.isclose(A["guide"]["usd"], g_cost, rel_tol=1e-9) and math.isclose(A["guide"]["per_answer"], g_cost / 45, rel_tol=1e-9)
      and math.isclose(A["guide"]["per_model_answer"], g_cost / 35, rel_tol=1e-9))
check("method A, Folio: gpt-5.4's own count (330,000 in / 33,100 out) less the gateway's (300,000 / 30,000) = 30,000 / 3,100 tokens - $%.5f for 4 proposals" % f_cost,
      (A["folio"]["tokens_in"], A["folio"]["tokens_out"]) == (30000.0, 3100.0) and math.isclose(A["folio"]["per_proposal"], f_cost / 4, rel_tol=1e-9))
expl = 60 * (f_cost / 4) + 550 * (g_cost / 45)
check("method B: Foundry Models month to date $21.86 over the month's logs (60 proposals, 550 answers): method A explains $%.2f (%.1f %%); the rest spread - an upper bound" % (expl, 100 * expl / 21.86),
      B["bill_usd"] == 21.86 and B["services"] == ["Foundry Models"] and (B["proposals"], B["answers"]) == (60, 550)
      and math.isclose(B["explained_usd"], expl, rel_tol=1e-9) and math.isclose(B["per_proposal"], (f_cost / 4) * 21.86 / expl, rel_tol=1e-9)
      and math.isclose(B["per_answer"], (g_cost / 45) * 21.86 / expl, rel_tol=1e-9) and math.isclose(B["blended"], 21.86 / 610, rel_tol=1e-9))
check("the table: one line per unit, both methods in USD and EUR at the cost model's rate, cut - never rounded up",
      f"Folio proposal         4   ${tn.cut(f_cost / 4, 4):.4f} · €{tn.cut(f_cost / 4 / RATE, 4):.4f}" in said
      and f"guide answer          45   ${tn.cut(g_cost / 45, 4):.4f} · €{tn.cut(g_cost / 45 / RATE, 4):.4f}" in said and "(upper bound)" in said)
check("both methods labelled 'measured by the system', in the table and the file", said.count("measured by the system") >= 2 and d["label"] == "measured by the system")
check("the file holds the counts, the gateway metric's dimensions, the deployments' counts, the bill, both methods", d["gateway_metric"]["caller_dimension"] == "Subscription ID"
      and d["gateway_metric"]["deployment_dimension"] == "Deployment ID" and d["deployment_tokens"]["gpt-5.4"] == {"in": 330000.0, "out": 33100.0} and d["bill"]["usd"] == 21.86)
mc = [a for a in CALLS if a[1:4] == ["monitor", "metrics", "list"]][0]
rc = [a for a in CALLS if a[1] == "rest"][0]
check("the deployments' counts: az monitor metrics list on the Foundry resource from docs/environment.md, ProcessedPromptTokens and GeneratedTokens, by ModelDeploymentName",
      mc[mc.index("--resource") + 1].endswith("/resourceGroups/rg-museum-demo/providers/Microsoft.CognitiveServices/accounts/aif-museum-demo")
      and "ProcessedPromptTokens" in mc and "GeneratedTokens" in mc and mc[mc.index("--dimension") + 1] == "ModelDeploymentName" and mc[mc.index("--interval") + 1] == "5m")
check("the bill: az rest POST to Cost Management (api-version 2026-06-01) for the resource group, ActualCost, month to date, by service; the body as @file, ASCII",
      "/resourceGroups/rg-museum-demo/providers/Microsoft.CostManagement/query?api-version=2026-06-01" in rc[rc.index("--url") + 1]
      and json.load(open(rc[rc.index("--body") + 1][1:], encoding="ascii")) == uc.COST_BODY)

# ---------------------------------------------------------------- 2 a metric without dimensions: said, and still measured
NODIMS = [r for r in WINDOW if not r["Kind"].startswith("tokens|")] + [tok("Prompt Tokens", 305000), tok("Completion Tokens", 30000)]
code2, said2 = run_main(["--out", os.path.join(TMP, "u2.json")], fake(window=NODIMS))
d2 = json.load(open(os.path.join(TMP, "u2.json"), encoding="utf-8"))
g2 = 0.305 * 2.75 + 0.03 * 16.5
check("no caller and no deployment on the gateway's metric: every gateway token to the guide, priced at its most-called chat deployment (gpt-5.4) - said in notes",
      code2 == 0 and math.isclose(d2["method_a"]["guide"]["usd"], g2, rel_tol=1e-9) and d2["method_a"]["guide"]["deployment"] == "gpt-5.4"
      and any("carries no caller" in n for n in d2["method_a"]["notes"]) and any("carries no deployment" in n for n in d2["method_a"]["notes"]))
check("and Folio's share then takes every gateway token off gpt-5.4's count (30,000 → 25,000 in), with a note that it is a little low",
      d2["method_a"]["folio"]["tokens_in"] == 25000.0 and any("a little low" in n for n in d2["method_a"]["notes"]))

# ---------------------------------------------------------------- 3 what cannot be read is said; the rest still measured
code3, said3 = run_main(["--out", os.path.join(TMP, "u3.json")], fake(metrics_error="AuthorizationFailed: no read on the metrics"))
d3 = json.load(open(os.path.join(TMP, "u3.json"), encoding="utf-8"))
check("the Foundry resource's metrics refused: Folio not measured, the reason given; the guide still measured; method B has no Folio figure to apportion by",
      code3 == 0 and d3["method_a"]["folio"]["per_proposal"] is None and "token metrics could not be read" in d3["method_a"]["folio"]["why"]
      and d3["method_a"]["guide"]["per_answer"] is not None and d3["method_b"]["why"] == "method A gave no unit cost to apportion the bill by" and "Folio: not measured" in said3)
json.dump({"summary": {"gpt-5.4": {"cost_per_record_usd": 0.0335}}, "folio": {"prompt_version": "folio-v0.8.2-2026-10-19"}},
          open(os.path.join(TMP, "golden_set_score-2026-10-19.json"), "w"))
code4, said4 = run_main(["--out", os.path.join(TMP, "u4.json")], fake(metrics_error="AuthorizationFailed"))
d4 = json.load(open(os.path.join(TMP, "u4.json"), encoding="utf-8"))
check("with a golden-set run on this machine: shown as the reference ($0.0335 a record, measured), and method B apportions by it - said so",
      d4["golden_reference"]["usd"] == 0.0335 and d4["method_b"]["per_proposal"] is not None and d4["method_b"].get("folio_basis", "").startswith("the golden set")
      and "reference: the golden set (folio-v0.8.2-2026-10-19" in said4)
code5, said5 = run_main(["--out", os.path.join(TMP, "u5.json")], fake(bill_error="RBACAccessDenied"))
d5 = json.load(open(os.path.join(TMP, "u5.json"), encoding="utf-8"))
check("the bill refused: method B not measured, the reason given; method A still measured", code5 == 0 and d5["method_b"]["per_proposal"] is None
      and "the bill could not be read" in d5["method_b"]["why"] and d5["method_a"]["folio"]["per_proposal"] is not None)
code6, said6 = run_main(["--out", os.path.join(TMP, "u6.json")], fake(la_error="ERROR: Please run 'az login' to setup account."))
check("the workspace refused: NOT MEASURED with the hint, exit 1, nothing written", code6 == 1 and "az login" in said6 and not os.path.exists(os.path.join(TMP, "u6.json")))
before = set(os.listdir(TMP))
code7, said7 = run_main(["--dry-run", "--since", "2026-10-21T06:00"], fake())
check("--dry-run: the three queries, the metrics command and the bill's body printed; nothing asked, nothing written",
      code7 == 0 and "union q, f, t, g" in said7 and "union jn, p" in said7 and "az monitor metrics list" in said7 and '"timeframe": "MonthToDate"' in said7
      and set(os.listdir(TMP)) == before)
code8, said8 = run_main(["--out", os.path.join(TMP, "u8.json"), "--since", "2026-10-22"], fake())
check("a window that ends before it starts: NOT MEASURED, exit 1", code8 == 1 and "window is empty" in said8)
check("the month's counts read the guide's journal as the Workbench's visitor box does ('answerId' lines) and the host's one line per proposal",
      "Log_s has 'answerId'" in uc.month_query(NOW, NOW, tn.names_from_environment()) and "matches regex @'Folio" in uc.month_query(NOW, NOW, tn.names_from_environment()))
check("offline: no socket was opened", not _SOCK)

print(f"\n{len(PASSED)} checks, {len(FAILED)} failure(s)")
sys.exit(1 if FAILED else 0)
