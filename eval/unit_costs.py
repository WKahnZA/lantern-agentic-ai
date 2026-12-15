r"""unit_costs.py - F-08 and G-20: the cost of one Folio proposal and of one guide answer, measured two ways - v1.0, 20 Oct 2026 (unit 51,
Read-only: nothing in Azure changes.

    Dev box, in <repo>\eval:
    python unit_costs.py                                   from the start of request traces to now
    python unit_costs.py --since 2026-10-21T06:00          a window of your choosing, UTC (--until too): one without a golden-set
                                                           or judge run from this machine, which the deployment's count would include
    python unit_costs.py --dry-run                         print the queries and the az commands; ask nothing, write nothing

METHOD A - tokens x price (measured by the system):
  the guide   the gateway's token metric (Application Insights, AppMetrics 'Prompt Tokens' / 'Completion Tokens', written by the
              gateway's azure-openai-emit-token-metric policy), the guide's subscription key when the metric carries the caller, priced
              by deployment; divided by the answers the visitor page's telemetry counted in the same window (its "question" spans)
  Folio       Folio's live route is the hosted Foundry agent, which calls the Foundry project directly - not the gateway - and the
              telemetry carries no tokens. So: the deployment's own token count (Azure Monitor metrics of the Foundry resource:
              ProcessedPromptTokens, GeneratedTokens, by ModelDeploymentName), less what passed the gateway on that deployment, plus
              what the agents' key sent through the gateway (Folio's fall-back route); divided by the Folio runs the agent host's
              telemetry counted ("Folio" spans, outcome ok). It includes any direct call in the window - a golden-set or judge run from
              the dev box: choose a window without one.
  prices      docs\model-prices.md section 1 (USD per 1M tokens - the table the cost model and the golden-set run use)
METHOD B - the bill / the counts (measured by the system): the month-to-date "Foundry Models" cost of the resource group (Azure Cost
  Management, ActualCost, by service) and the month's counts in the logs (the guide's journal: AnswerServed and AnswerRefused; the agent
  host's one line per Folio proposal). Method A's unit costs say how much of the bill the proposals and answers explain; the rest
  (evaluation runs, translation, the judge, embeddings for publishing) is spread over them in the same proportion: an upper bound.
EUR at the cost model's rate (docs\cost-model.md). Figures are cut, never rounded up. Every name from docs\environment.md
(eval\telemetry_names.py); queries through az, as eval\disclosure_count.py runs them on this machine.
Writes eval\unit_costs-<date>.json. Exit 0: measured (whatever is missing is said) · 1: not measured.
"""
from __future__ import annotations
import argparse, datetime, glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import disclosure_count as dc                      # noqa: E402  az, the workspace's answer, NotMeasured
import telemetry_names as tn                       # noqa: E402  every name, the prices and the rate from the repository

VERSION = "unit-costs-v1.0-2026-10-20"
GOLDEN_DIR = HERE                                   # where the golden-set score files are (the dev box's eval folder)
COST_API = "2026-06-01"                             # Cost Management Query - Usage (Microsoft Learn, read 20 Oct 2026)
TOKEN_METRICS = ("ProcessedPromptTokens", "GeneratedTokens")   # Azure OpenAI monitoring data reference (Learn, read 20 Oct 2026)
MODEL_SERVICE = re.compile(r"foundry models|openai", re.I)
# every count is summed as a real (sum(1.0)): a union of a long N and a real N would come back as two columns, N_long and N_real
ANSWERED = ("answered", "refused")


def utc(text: str | None) -> datetime.datetime | None:
    if not text:
        return None
    t = text.strip().rstrip("Zz")
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(t[:26], fmt).replace(tzinfo=datetime.timezone.utc)
        except ValueError:
            continue
    raise ValueError(f"not a time: {text!r} (write 2026-10-21 or 2026-10-21T06:00, UTC)")


def iso(d: datetime.datetime) -> str:
    return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def num(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def props(v) -> dict:
    if isinstance(v, dict):
        return v
    try:
        p = json.loads(v) if v else {}
        return p if isinstance(p, dict) else {}
    except (TypeError, ValueError):
        return {}


# ----------------------------------------------------------------------------- the queries
def start_query(roles: dict) -> str:
    return ("AppDependencies\n| where TimeGenerated > ago(30d)\n"
            f"| where AppRoleName in ('{roles['page']}', '{roles['host']}')\n| summarize Start = min(TimeGenerated)")


def window_query(s: datetime.datetime, u: datetime.datetime, roles: dict, names: dict) -> str:
    return (f"let S = datetime({iso(s)}); let U = datetime({iso(u)});\n"
            "let q = AppDependencies | where TimeGenerated between (S .. U)\n"
            f"| where AppRoleName == '{roles['page']}' and Name == 'question'\n"
            "| extend Kind = 'question', Key = strcat(tostring(Properties['echo.outcome']), '|', tostring(Properties['echo.cache']))\n"
            "| summarize N = sum(1.0) by Kind, Key;\n"
            "let f = AppDependencies | where TimeGenerated between (S .. U)\n"
            f"| where AppRoleName == '{roles['host']}' and Name == 'Folio'\n"
            "| extend Kind = 'folio', Key = tostring(Properties['assistant.outcome'])\n"
            "| summarize N = sum(1.0) by Kind, Key;\n"
            "let t = AppMetrics | where TimeGenerated between (S .. U)\n"
            "| where Name in ('Prompt Tokens', 'Completion Tokens', 'Total Tokens')\n"
            "| extend Kind = strcat('tokens|', Name), Key = tostring(Properties)\n"
            "| summarize N = sum(Sum) by Kind, Key;\n"
            "let g = AppRequests | where TimeGenerated between (S .. U)\n"
            f"| where Url contains '{names['gateway']}.azure-api.net' and Url contains '/deployments/'\n"
            "| extend Kind = 'gateway', Key = extract(@'/deployments/([^/?]+)', 1, Url)\n"
            "| summarize N = sum(1.0) by Kind, Key;\n"
            "union q, f, t, g")


def month_query(m: datetime.datetime, u: datetime.datetime, names: dict) -> str:
    return (f"let M = datetime({iso(m)}); let U = datetime({iso(u)});\n"
            "let jn = ContainerAppConsoleLogs_CL | where TimeGenerated between (M .. U)\n"
            f"| where ContainerAppName_s == '{names['visitor_app']}' and Log_s has 'answerId'\n"
            "| extend j = parse_json(substring(Log_s, indexof(Log_s, '{')))\n"
            "| extend Type = tostring(j.type)\n"
            "| where Type in ('AnswerServed', 'AnswerRefused')\n"
            "| extend Kind = 'journal', Key = strcat(Type, '|', tostring(j.payload.cache), '|', iff(tostring(j.payload.kinds) has 'about', 'about', ''))\n"
            "| summarize N = sum(1.0) by Kind, Key;\n"
            "let p = ContainerAppConsoleLogs_CL | where TimeGenerated between (M .. U)\n"
            f"| where ContainerAppName_s == '{names['agents_app']}' and Log_s matches regex @'Folio\\s+[0-9.]+ s\\s+\\S+:[0-9]{{4}}'\n"
            "| extend Kind = 'folio_lines', Key = ''\n"
            "| summarize N = sum(1.0) by Kind, Key;\n"
            "union jn, p")


def metrics_args(names: dict, s: datetime.datetime, u: datetime.datetime) -> list:
    rid = (f"/subscriptions/{names['subscription']}/resourceGroups/{names['resource_group']}/providers/Microsoft.CognitiveServices/accounts/"
           f"{names['foundry']}")
    interval = "5m" if (u - s) <= datetime.timedelta(days=2) else "1h"
    return ["monitor", "metrics", "list", "--resource", rid, "--metrics", *TOKEN_METRICS, "--aggregation", "Total", "--interval", interval,
            "--start-time", iso(s), "--end-time", iso(u), "--dimension", "ModelDeploymentName", "--top", "50", "--output", "json", "--only-show-errors"]


COST_BODY = {"type": "ActualCost", "timeframe": "MonthToDate",
             "dataset": {"granularity": "None", "aggregation": {"totalCost": {"name": "Cost", "function": "Sum"}},
                         "grouping": [{"type": "Dimension", "name": "ServiceName"}]}}


def cost_args(names: dict, body_path: str) -> list:
    url = (f"https://management.azure.com/subscriptions/{names['subscription']}/resourceGroups/{names['resource_group']}"
           f"/providers/Microsoft.CostManagement/query?api-version={COST_API}")
    return ["rest", "--method", "post", "--url", url, "--body", "@" + os.path.abspath(body_path), "--output", "json", "--only-show-errors"]


# ----------------------------------------------------------------------------- reading the answers
def counts(rows: list) -> dict:
    out = {"answers": 0, "answers_model": 0, "answers_cache": 0, "questions_other": 0, "folio_ok": 0, "folio_other": 0,
           "gateway_calls": {}, "tokens": []}
    for r in rows:
        kind, key, n = str(r.get("Kind") or ""), str(r.get("Key") or ""), num(r.get("N"))
        if kind == "question":
            outcome, _, cache = key.partition("|")
            if outcome in ANSWERED:
                out["answers"] += int(n)
                if cache == "hit":
                    out["answers_cache"] += int(n)
                else:
                    out["answers_model"] += int(n)
            else:
                out["questions_other"] += int(n)
        elif kind == "folio":
            out["folio_ok" if key == "ok" else "folio_other"] += int(n)
        elif kind == "gateway":
            out["gateway_calls"][key or "(unknown)"] = out["gateway_calls"].get(key or "(unknown)", 0) + int(n)
        elif kind.startswith("tokens|"):
            out["tokens"].append({"metric": kind.split("|", 1)[1], "dims": props(key), "n": n})
    return out


def gateway_tokens(tokens: list, names: dict) -> dict:
    """The gateway's token metric by caller and deployment: {(caller, deployment): {'in', 'out', 'total'}} and what the metric carries."""
    by, caller_dim, dep_dim = {}, None, None
    for t in tokens:
        d = t["dims"]
        ck = next((k for k in d if "subscription" in k.lower()), None)
        dk = next((k for k in d if any(w in k.lower() for w in ("deployment", "model"))), None)
        caller_dim, dep_dim = caller_dim or ck, dep_dim or dk
        v = str(d.get(ck) or "").lower() if ck else ""
        caller = ("guide" if names.get("guide_key") and names["guide_key"] in v else
                  "agents" if names.get("agents_key") and names["agents_key"] in v else
                  ("other" if ck else "unattributed"))
        dep = str(d.get(dk)) if dk and d.get(dk) else None
        slot = by.setdefault((caller, dep), {"in": 0.0, "out": 0.0, "total": 0.0})
        slot[{"Prompt Tokens": "in", "Completion Tokens": "out"}.get(t["metric"], "total")] += t["n"]
    return {"by": by, "caller_dimension": caller_dim, "deployment_dimension": dep_dim}


def deployment_tokens(data) -> dict:
    """az monitor metrics list's answer -> {deployment: {'in', 'out'}} (totals over the window)."""
    out = {}
    for m in (data or {}).get("value") or []:
        metric = ((m.get("name") or {}).get("value") or "")
        side = "in" if metric == "ProcessedPromptTokens" else "out" if metric == "GeneratedTokens" else None
        if not side:
            continue
        for ts in m.get("timeseries") or []:
            dep = next((x.get("value") for x in ts.get("metadatavalues") or [] if ((x.get("name") or {}).get("value") or "").lower() == "modeldeploymentname"), None) or "(all)"
            total = sum(num(p.get("total")) for p in ts.get("data") or [])
            out.setdefault(dep, {"in": 0.0, "out": 0.0})[side] += total
    return out


def cost_rows(data) -> list:
    props_ = (data or {}).get("properties") or {}
    cols = [c.get("name") for c in props_.get("columns") or []]
    return [dict(zip(cols, r)) for r in props_.get("rows") or [] if isinstance(r, list) and len(r) == len(cols)]


def model_bill(rows: list) -> dict:
    cost_col = next((c for c in ("Cost", "PreTaxCost", "CostUSD", "totalCost") if rows and c in rows[0]), None)
    if not rows or not cost_col:
        return {"usd": None, "services": [], "total": None, "currency": None}
    models = [r for r in rows if MODEL_SERVICE.search(str(r.get("ServiceName") or ""))]
    return {"usd": sum(num(r[cost_col]) for r in models) if models else None, "services": [str(r.get("ServiceName")) for r in models],
            "total": sum(num(r[cost_col]) for r in rows), "currency": str(rows[0].get("Currency") or "") or None}


def month_counts(rows: list) -> dict:
    out = {"answers": 0, "answers_cache": 0, "answers_fixed": 0, "proposals": 0}
    for r in rows:
        kind, key, n = str(r.get("Kind") or ""), str(r.get("Key") or ""), int(num(r.get("N")))
        if kind == "journal":
            typ, cache, about = (key.split("|") + ["", ""])[:3]
            out["answers"] += n
            out["answers_cache"] += n if cache == "hit" else 0
            out["answers_fixed"] += n if about == "about" else 0
        elif kind == "folio_lines":
            out["proposals"] += n
    return out


def golden_reference(folder: str = HERE, model: str = "gpt-5.4") -> dict | None:
    """The newest golden-set run on this machine: its measured model cost a record (M2)."""
    files = [p for p in glob.glob(os.path.join(folder, "golden_set_score*.json")) if "dry-run" not in p and "rescored" not in p]
    for p in sorted(files, key=os.path.getmtime, reverse=True):
        try:
            d = json.load(open(p, encoding="utf-8"))
            c = ((d.get("summary") or {}).get(model) or {}).get("cost_per_record_usd")
        except (OSError, ValueError):
            continue
        if isinstance(c, (int, float)):
            return {"usd": float(c), "file": os.path.basename(p), "prompt_version": (d.get("folio") or {}).get("prompt_version")}
    return None


# ----------------------------------------------------------------------------- the arithmetic
def price_cost(tin: float, tout: float, price: dict | None) -> float | None:
    if price is None:
        return None
    return tin * price["in"] / 1e6 + tout * price["out"] / 1e6


def method_a(c: dict, gw: dict, dep: dict | None, prices: dict, deps: dict, names: dict) -> dict:
    notes = []
    chat = {k: v for k, v in c["gateway_calls"].items() if "embedding" not in k.lower()}
    guide_dep = max(chat, key=chat.get) if chat else deps["guide"]
    # the guide: the gateway's tokens on its key (all of them when the metric carries no caller)
    guide_slots = {k: v for k, v in gw["by"].items() if k[0] in (("guide",) if gw["caller_dimension"] else ("unattributed",))}
    if not gw["caller_dimension"]:
        notes.append("the gateway's token metric carries no caller: every gateway token is counted to the guide (Folio's hosted route does not "
                     "use the gateway; its fall-back route would)")
    g_cost, g_in, g_out = 0.0, 0.0, 0.0
    for (caller, d), v in guide_slots.items():
        p = prices.get(d) if d else None
        if p is None:
            p = prices.get(guide_dep)
            if d is None and "embedding priced as chat" not in " ".join(notes):
                notes.append(f"the metric carries no deployment: the guide's tokens are priced at {guide_dep} (embedding tokens too - an upper bound)")
        g_in += v["in"]; g_out += v["out"]
        g_cost += price_cost(v["in"], v["out"], p) or 0.0
    guide = {"tokens_in": g_in, "tokens_out": g_out, "usd": g_cost, "deployment": guide_dep, "answers": c["answers"], "answers_model": c["answers_model"],
             "per_answer": g_cost / c["answers"] if c["answers"] else None, "per_model_answer": g_cost / c["answers_model"] if c["answers_model"] else None}
    # Folio: the deployment's count, less the gateway's on that deployment, plus the agents' key on the gateway
    folio = {"deployment": deps["folio"], "proposals": c["folio_ok"], "usd": None, "per_proposal": None, "why": None}
    if dep is None:
        folio["why"] = "the Foundry resource's token metrics could not be read"
    else:
        d_in, d_out = (dep.get(deps["folio"]) or {}).get("in", 0.0), (dep.get(deps["folio"]) or {}).get("out", 0.0)
        if not gw["deployment_dimension"]:
            on_dep = [v for k, v in gw["by"].items()]
            notes.append(f"the gateway's metric carries no deployment: all its tokens are taken off {deps['folio']}'s count (embeddings included - "
                         "Folio's share is then a little low)")
        else:
            on_dep = [v for k, v in gw["by"].items() if k[1] == deps["folio"]]
        gw_in, gw_out = sum(v["in"] for v in on_dep), sum(v["out"] for v in on_dep)
        agents = [v for k, v in gw["by"].items() if k[0] == "agents" and (k[1] in (None, deps["folio"]))]
        a_in, a_out = sum(v["in"] for v in agents), sum(v["out"] for v in agents)
        f_in, f_out = max(0.0, d_in - gw_in) + a_in, max(0.0, d_out - gw_out) + a_out
        cost = price_cost(f_in, f_out, prices.get(deps["folio"]))
        folio.update({"deployment_in": d_in, "deployment_out": d_out, "gateway_in": gw_in, "gateway_out": gw_out, "agents_in": a_in, "agents_out": a_out,
                      "tokens_in": f_in, "tokens_out": f_out, "usd": cost})
        if not c["folio_ok"]:
            folio["why"] = "no Folio run in the window"
        elif cost is None:
            folio["why"] = f"no price for {deps['folio']} in docs/model-prices.md"
        else:
            folio["per_proposal"] = cost / c["folio_ok"]
    return {"guide": guide, "folio": folio, "notes": notes}


def method_b(bill: dict, m: dict, a_folio: float | None, a_answer: float | None) -> dict:
    out = {"bill_usd": bill.get("usd"), "services": bill.get("services"), "proposals": m["proposals"], "answers": m["answers"],
           "explained_usd": None, "explained_pct": None, "per_proposal": None, "per_answer": None, "blended": None, "why": None}
    if not bill.get("usd"):
        out["why"] = "no Foundry Models cost in Cost Management for the month"
        return out
    units = m["proposals"] + m["answers"]
    out["blended"] = bill["usd"] / units if units else None
    if a_folio is None or a_answer is None:
        out["why"] = "method A gave no unit cost to apportion the bill by"
        return out
    explained = m["proposals"] * a_folio + m["answers"] * a_answer
    out["explained_usd"] = explained
    if explained <= 0:
        out["why"] = "the month's counts explain none of the bill"
        return out
    k = bill["usd"] / explained
    out.update({"explained_pct": 100.0 * explained / bill["usd"], "per_proposal": a_folio * k, "per_answer": a_answer * k})
    return out


# ----------------------------------------------------------------------------- the table
def money(usd, rate: float, places: int = 4) -> str:
    if usd is None:
        return "-"
    return f"${tn.cut(usd, places):.{places}f} · €{tn.cut(usd / rate, places):.{places}f}"


def report(win: dict, a: dict, b: dict, ref: dict | None, rate: float, prices: dict, names: dict) -> list:
    g, f = a["guide"], a["folio"]
    lines = [f"== Unit costs - {VERSION} ==",
             f"window (method A): {win['start']} to {win['end']} (UTC) - {win['why']}",
             f"{'':<16} {'count':>7}   {'method A: tokens x price':<28} method B: the bill / the counts",
             f"{'Folio proposal':<16} {f['proposals']:>7}   {money(f['per_proposal'], rate):<28} {money(b['per_proposal'], rate)}"
             + (" (upper bound)" if b["per_proposal"] is not None else ""),
             f"{'guide answer':<16} {g['answers']:>7}   {money(g['per_answer'], rate):<28} {money(b['per_answer'], rate)}"
             + (" (upper bound)" if b["per_answer"] is not None else "")]
    lines.append(f"method A - measured by the system: the guide {g['tokens_in']:.0f} in / {g['tokens_out']:.0f} out tokens on the gateway "
                 f"({g['deployment']}), {g['answers_model']} of {g['answers']} answers reached the model (per such answer: {money(g['per_model_answer'], rate)})")
    if f["usd"] is not None:
        lines.append(f"  Folio {f['tokens_in']:.0f} in / {f['tokens_out']:.0f} out tokens = {f['deployment']}'s own count {f['deployment_in']:.0f} / "
                     f"{f['deployment_out']:.0f} less the gateway's {f['gateway_in']:.0f} / {f['gateway_out']:.0f} plus the agents' key {f['agents_in']:.0f} / {f['agents_out']:.0f}")
    if f.get("why"):
        lines.append(f"  Folio: not measured - {f['why']}")
    p = prices.get(f["deployment"]) or {}
    lines.append(f"  prices: docs/model-prices.md - {f['deployment']} ${p.get('in')} in / ${p.get('out')} out per 1M tokens; EUR 1 = USD {rate}")
    lines += ["  note: " + n for n in a["notes"]]
    if b["bill_usd"]:
        lines.append(f"method B - measured by the system: {' + '.join(b['services'])}, month to date (Cost Management): {money(b['bill_usd'], rate, 2)}; "
                     f"the logs, month to date: {b['proposals']} proposals, {b['answers']} answers (blended: {money(b['blended'], rate)} each)")
        if b["explained_pct"] is not None:
            lines.append(f"  method A's unit costs explain {money(b['explained_usd'], rate, 2)} of it ({tn.cut(b['explained_pct'], 1)} %); the rest - evaluation "
                         "runs, translation, the judge, embeddings for publishing - is spread over the units: an upper bound")
    if b.get("why"):
        lines.append(f"method B: not measured - {b['why']}")
    if ref:
        lines.append(f"reference: the golden set ({ref['prompt_version'] or 'Folio'}, {ref['file']}): {money(ref['usd'], rate)} a record - measured by the system")
    return lines


# ----------------------------------------------------------------------------- main
def parse_args(argv):
    ap = argparse.ArgumentParser(description="F-08/G-20: the cost of a Folio proposal and of a guide answer, two ways (read-only)")
    ap.add_argument("--since", help="window start, UTC (default: the start of request traces, at most 30 days back)")
    ap.add_argument("--until", help="window end, UTC (default: now)")
    ap.add_argument("--workspace", help="the workspace ID (default: docs/environment.md's)")
    ap.add_argument("--out", default=None, help="the results file (default eval/unit_costs-<date>.json)")
    ap.add_argument("--dry-run", action="store_true", help="print the queries and the az commands; ask nothing, write nothing")
    return ap.parse_args(argv)


def query(kql: str, ws: str, path: str, run=None, which=None) -> list:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(kql)
    raw = dc.az(dc.query_args(ws, path, None), run, which)
    try:
        return dc.rows_from(json.loads(raw or "[]"))
    except ValueError as ex:
        raise dc.NotMeasured(f"az's answer could not be read ({ex})", [], [raw[:300]])


def main(argv=None, run=None, which=None, env=None, now=None) -> int:
    a = parse_args(argv)
    env = os.environ if env is None else env
    now = now or datetime.datetime.now(datetime.timezone.utc)
    out_path = a.out or os.path.join(HERE, f"unit_costs-{now.strftime('%Y-%m-%d')}.json")
    base = os.path.splitext(os.path.abspath(out_path))[0]
    try:
        names, roles, prices, rate, deps = tn.names_from_environment(), tn.roles(), tn.prices(), tn.eur_rate(), tn.deployments()
        since, until = utc(a.since), utc(a.until) or now
    except (tn.NamesMissing, ValueError) as ex:
        print(f"NOT MEASURED: {ex}")
        return 1
    ws = a.workspace or names.get("workspace_id") or (env.get(dc.WORKSPACE_ENV) or "").strip()
    month = until.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if a.dry_run:
        s = since or until - datetime.timedelta(days=1)
        print(f"== dry run - {VERSION}: nothing asked, nothing written ==")
        print("names (docs/environment.md):", json.dumps(names))
        print("prices (docs/model-prices.md):", json.dumps(prices), f"- EUR 1 = USD {rate}")
        if not since:
            print("\n-- the start of request traces (the default window start):\n" + start_query(roles))
        print("\n-- method A, the window:\n" + window_query(s, until, roles, names))
        print("\n-- method B, the month's counts in the logs:\n" + month_query(month, until, names))
        print("\nthe deployments' token counts:  az " + " ".join(metrics_args(names, s, until)))
        print("the bill:  az " + " ".join(cost_args(names, base + "-cost.json")) + "\n  with the body " + json.dumps(COST_BODY))
        return 0
    try:
        if not ws:
            ws, _ = dc.resolve_workspace(None, env, run, which, names["resource_group"], names["workspace"])
        kql_path = base + ".kql"
        os.makedirs(os.path.dirname(kql_path), exist_ok=True)
        why = "as asked"
        if not since:
            rows = query(start_query(roles), ws, kql_path, run, which)
            since = utc(str((rows[0] if rows else {}).get("Start") or "")) if rows and rows[0].get("Start") else None
            if since is None:
                raise dc.NotMeasured("no request traces in the last 30 days", ["are request traces on? (infra/app-telemetry.ps1, read-only)"])
            why = "from the start of request traces"
        if since >= until:
            raise dc.NotMeasured("the window is empty (--since is not before --until)")
        c = counts(query(window_query(since, until, roles, names), ws, kql_path, run, which))
        m = month_counts(query(month_query(month, until, names), ws, kql_path, run, which))
    except dc.NotMeasured as ex:
        print(f"NOT MEASURED: {ex}")
        for d in ex.detail:
            print(f"  az: {d}")
        for h in ex.hints:
            print(f"  -> {h}")
        print("  nothing written (the last results file, if any, is unchanged)")
        return 1
    failures = {}
    try:
        dep = deployment_tokens(json.loads(dc.az(metrics_args(names, since, until), run, which) or "{}"))
    except (dc.NotMeasured, ValueError) as ex:
        dep, failures["deployment_tokens"] = None, str(ex)
    try:
        body_path = base + "-cost.json"
        with open(body_path, "w", encoding="ascii", newline="\n") as fh:
            json.dump(COST_BODY, fh)
        bill = model_bill(cost_rows(json.loads(dc.az(cost_args(names, body_path), run, which) or "{}")))
    except (dc.NotMeasured, ValueError) as ex:
        bill, failures["bill"] = {"usd": None, "services": [], "total": None, "currency": None}, str(ex)
    gw = gateway_tokens(c["tokens"], names)
    ma = method_a(c, gw, dep, prices, deps, names)
    ref = golden_reference(GOLDEN_DIR)
    if dep is None:
        ma["folio"]["why"] = f"the Foundry resource's token metrics could not be read ({failures.get('deployment_tokens', '')[:160]})"
    a_folio = ma["folio"]["per_proposal"] if ma["folio"]["per_proposal"] is not None else (ref or {}).get("usd")
    mb = method_b(bill, m, a_folio, ma["guide"]["per_answer"])
    if bill.get("usd") is None and failures.get("bill"):
        mb["why"] = f"the bill could not be read ({failures['bill'][:160]})"
    if ma["folio"]["per_proposal"] is None and a_folio is not None and mb["per_proposal"] is not None:
        mb["folio_basis"] = "the golden set's cost a record (method A had no Folio figure)"
    win = {"start": iso(since), "end": iso(until), "why": why}
    lines = report(win, ma, mb, ref, rate, prices, names)
    doc = {"tool": VERSION, "run_at": iso(now), "label": "measured by the system", "window": win, "names": names, "prices_usd_per_1m": prices,
           "eur_rate_usd": rate, "counts": {k: v for k, v in c.items() if k != "tokens"}, "gateway_metric": {"caller_dimension": gw["caller_dimension"],
           "deployment_dimension": gw["deployment_dimension"], "by": [{"caller": k[0], "deployment": k[1], **v} for k, v in gw["by"].items()]},
           "deployment_tokens": dep, "method_a": ma, "month": m, "bill": bill, "method_b": mb, "golden_reference": ref, "failures": failures,
           "table": lines}
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, default=str)
    for ln in lines:
        print(ln)
    print(f"written {out_path} - keep the table")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except Exception:
        pass
    sys.exit(main())
