r"""telemetry_names.py - what the two telemetry checks need to know, read from the repository - never made up (unit 51, 20 Oct 2026).

Used by eval\trace_check.py and eval\unit_costs.py; no Azure call here, nothing written.
  names_from_environment()  the subscription, the resource group, the log workspace and Application Insights, the gateway, the Foundry
                            resource, the event store, the two container apps and the gateway's two subscriptions - each read from
                            docs\environment.md (its header table, its resource rows); a name the page does not give stops the check
  roles()                   the role names the two apps give Application Insights - read from the code that starts their telemetry
  prices()                  USD per 1M tokens: the cost estimate's model table (docs\model-prices.md section 1, the table the cost
                            model and the golden-set run use), embeddings included
  eur_rate()                the cost model's rate, EUR 1 = USD x (docs\cost-model.md, the F-08 reading)
  deployments()             the model deployments Folio and the guide name by default (src\agents\folio_core.py, echo_core.py)
"""
from __future__ import annotations
import math, os, re

VERSION = "telemetry-names-v1.0-2026-10-20"
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
ENV_DOC = os.path.join(REPO, "docs", "environment.md")
COST_MODEL = os.path.join(REPO, "docs", "cost-model.md")
COST_ESTIMATE = os.path.join(REPO, "docs", "model-prices.md")
PAGE_MAIN = os.path.join(REPO, "src", "visitor", "app", "main.py")
HOST = os.path.join(REPO, "src", "agents", "host.py")
FOLIO = os.path.join(REPO, "src", "agents", "folio_core.py")
GUIDE = os.path.join(REPO, "src", "agents", "echo_core.py")
RUNNER = os.path.join(HERE, "run_echo_questions.py")
_GUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


class NamesMissing(Exception):
    """A name the repository does not give: the check stops and says which and where to look."""


def _read(path: str) -> str:
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except OSError as ex:
        raise NamesMissing(f"{os.path.relpath(path, REPO)} could not be read ({type(ex).__name__}) - run from a full clone (git pull)")


def _first(text: str, patterns: list, flags=0) -> str | None:
    for p in patterns:
        m = re.search(p, text, flags)
        if m:
            return m.group(1)
    return None


def names_from_environment(text: str | None = None) -> dict:
    """Every name from docs\\environment.md. The header table gives the subscription and the resource group; the resource rows give
    the rest. Raises NamesMissing naming what is not there."""
    t = _read(ENV_DOC) if text is None else text
    found = {
        "subscription": _first(t, [rf"^\|\s*Subscription\s*\|[^\n]*?`({_GUID})`"], re.M),
        "resource_group": _first(t, [r"^\|\s*Resource group\s*\|\s*`([A-Za-z0-9._()-]+)`"], re.M),
        "workspace": _first(t, [r"`(log-[a-z0-9-]+)`"]),
        "workspace_id": _first(t, [rf"[Ww]orkspace ID `?({_GUID})"]),
        "app_insights": _first(t, [r"`(appi-[a-z0-9-]+)`"]),
        "gateway": _first(t, [r"https://([a-z0-9-]+)\.azure-api\.net"]),
        "foundry": _first(t, [r"`([A-Za-z0-9-]+)` \(Foundry resource", r"https://([a-z0-9-]+)\.openai\.azure\.com"]),
        "event_store": _first(t, [r"`(cosmos-[a-z0-9-]+)`"]),
        "visitor_app": _first(t, [r"`(ca-visitor-[a-z0-9-]+)`"]),
        "agents_app": _first(t, [r"`(ca-agents-[a-z0-9-]+)`"]),
        "guide_key": _first(t, [r"`([a-z0-9-]+)` \(`apim-visitor-key`"]),
        "agents_key": _first(t, [r"`([a-z0-9-]+)` \(`apim-subscription-key`"]),
    }
    need = ("subscription", "resource_group", "workspace", "app_insights", "gateway", "foundry", "event_store", "visitor_app", "agents_app")
    missing = [k for k in need if not found[k]]
    if missing:
        raise NamesMissing("not found in docs/environment.md: " + ", ".join(missing))
    return found


def roles(page_main: str | None = None, host: str | None = None) -> dict:
    """The cloud role names: what the visitor page and the agent host pass to app_telemetry.start()."""
    p = _read(PAGE_MAIN) if page_main is None else page_main
    h = _read(HOST) if host is None else host
    page = _first(p, [r"telemetry\.start\(\s*['\"]([a-z0-9-]+)['\"]"])
    hst = _first(h, [r"telemetry\.start\(\s*['\"]([a-z0-9-]+)['\"]"])
    if not page or not hst:
        raise NamesMissing("the telemetry role names were not found in the code (src/visitor/app/main.py, src/agents/host.py)")
    return {"page": page, "host": hst}


def prices(text: str | None = None) -> dict:
    """USD per 1M tokens by deployment name, from the cost estimate's section 1 table ({'gpt-5.4': {'in': 2.75, 'out': 16.5}, ...})."""
    t = _read(COST_ESTIMATE) if text is None else text
    out = {}
    for m in re.finditer(r"^\|\s*Azure OpenAI\s+(gpt-[\w.\-]+)\s*,\s*Data Zone\s*\|\s*\$([\d.]+)\s*/\s*1M input.*?\$([\d.]+)\s*/\s*1M output", t, re.M | re.I):
        out[m.group(1)] = {"in": float(m.group(2)), "out": float(m.group(3))}
    for m in re.finditer(r"^\|\s*(text-embedding-[\w.\-]+)\s*\|\s*\$([\d.]+)\s*/\s*1M tokens", t, re.M | re.I):
        out[m.group(1)] = {"in": float(m.group(2)), "out": 0.0}
    if not out:
        raise NamesMissing("no model price found in docs/model-prices.md section 1")
    return out


def eur_rate(text: str | None = None) -> float:
    """USD for EUR 1, the cost model's rate (docs/cost-model.md: 'EUR 1 = USD 1.1350')."""
    t = _read(COST_MODEL) if text is None else text
    v = _first(t, [r"EUR 1 = USD ([\d.]+)"])
    if not v:
        raise NamesMissing("the EUR rate (EUR 1 = USD x) was not found in docs/cost-model.md")
    return float(v)


def deployments(folio: str | None = None, guide: str | None = None) -> dict:
    """The deployments Folio and the guide use when no setting overrides them (the code's own defaults)."""
    f = _read(FOLIO) if folio is None else folio
    g = _read(GUIDE) if guide is None else guide
    rx = r"AZURE_OPENAI_CHAT_DEPLOYMENT_NAME\"\s*,\s*\"([^\"]+)\""
    out = {"folio": _first(f, [rx]), "guide": _first(g, [rx]), "embeddings": _first(g, [r"ECHO_CACHE_EMBED_DEPLOYMENT\"\s*,\s*\"([^\"]+)\""])}
    if not out["folio"] or not out["guide"]:
        raise NamesMissing("the model deployments were not found in src/agents/folio_core.py and echo_core.py")
    return out


def visitor_page(env: dict | None = None, runner: str | None = None) -> str:
    """The public address, as the runners take it: VISITOR_PAGE, else their own default (eval/run_echo_questions.py)."""
    env = os.environ if env is None else env
    if (env.get("VISITOR_PAGE") or "").strip():
        return env["VISITOR_PAGE"].strip().rstrip("/")
    r = _read(RUNNER) if runner is None else runner
    v = _first(r, [r"VISITOR_PAGE\"\s*,\s*\"(https://[^\"]+)\""])
    if not v:
        raise NamesMissing("no VISITOR_PAGE set and no default in eval/run_echo_questions.py")
    return v.rstrip("/")


def cut(x, places: int):
    """Figures are cut, never rounded up (the project's rule): 0.03359 -> 0.0335."""
    if x is None:
        return None
    f = 10 ** places
    return math.floor(x * f + 1e-9) / f
