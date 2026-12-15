"""deploy.py - plans, then deploys, Lantern's production templates (infra/bicep) with one command.

    python infra/deploy.py --owner "Collections IT" --cost-centre CC-1234 --ops-email ops@museum.example \
        --budget 4000 --workbench-client-id <app id>                 plans only: what-if, changes nothing
    python infra/deploy.py ... --apply                               deploys

With --apply it runs the scriptable part of the deployment in infra/bicep/README.md, section 5, in order:
  1. resolve-roles.ps1: the role and policy definitions by name (changes nothing)
  2. phase 1: the platform (MUSEUM_DEPLOY_APPS=false)
  3. the three images, built in the deployment's registry (az acr build)
  4. phase 2: the apps, on those images (MUSEUM_DEPLOY_APPS=true)
Then it lists the steps that stay with people: staff sign-in and MFA, Front Door's private link, the AI Gateway in the
Foundry portal, and loading the collection from inside the network.

You need: the Azure CLI (signed in with az login, on the subscription to deploy to), Bicep (az bicep install), and
PowerShell for step 1. The registry has no public access: if az acr build cannot reach it, run with
--agent-pool <a dedicated ACR agent pool inside the network>.
The model versions are read from the region's catalogue; give them with --model-versions to pin them.
Cost: the production design is sized for a national museum; docs/cost-model.md has the estimate. Plan first."""
import argparse, datetime, json, os, re, shutil, subprocess, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
BICEP = os.path.join(ROOT, "infra", "bicep")
MODELS = {"MODEL_VERSION_GPT54": "gpt-5.4", "MODEL_VERSION_GPT54MINI": "gpt-5.4-mini", "MODEL_VERSION_EMBED3L": "text-embedding-3-large"}
IMAGES = {"workbench": ("src/workbench/Dockerfile", "src/workbench"), "agents": ("src/agents/Dockerfile", "."),
          "visitor": ("src/visitor/Dockerfile", ".")}


class Stop(Exception):
    pass


def run(args, env=None, capture=True):
    """Run one command; returns its output. Replaced in the tests."""
    exe = shutil.which(args[0]) or args[0]
    p = subprocess.run([exe] + args[1:], env=env, capture_output=capture, text=True)
    if p.returncode != 0:
        raise Stop(f"{' '.join(args[:4])} ... failed:\n{(p.stderr or p.stdout or '').strip()[-2000:]}")
    return (p.stdout or "").strip()


def location():
    text = open(os.path.join(BICEP, "prod.bicepparam"), encoding="utf-8").read()
    m = re.search(r"(?m)^param\s+location\s*=\s*'([^']+)'", text) or re.search(
        r"(?m)^param\s+location\s+string\s*=\s*'([^']+)'", open(os.path.join(BICEP, "main.bicep"), encoding="utf-8").read())
    if not m:
        raise Stop("No location in prod.bicepparam or main.bicep.")
    return m.group(1)


def latest_versions(region, given, run=run):
    out = {}
    for var, model in MODELS.items():
        if model in given:
            out[var] = given[model]; continue
        raw = run(["az", "cognitiveservices", "model", "list", "--location", region, "--query",
                   f"[?model.name=='{model}'].model.version", "-o", "json"])
        versions = sorted(set(json.loads(raw or "[]")))
        if not versions:
            raise Stop(f"{model} is not offered in {region}. Choose another region (infra/bicep/README.md, section 9) "
                       f"or give its version with --model-versions {model}=<version>.")
        out[var] = versions[-1]
    return out


def deployment(mode, region, name, env, run=run):
    return run(["az", "deployment", "sub", mode, "--location", region, "--name", name,
                "--template-file", os.path.join(BICEP, "main.bicep"), "--parameters", os.path.join(BICEP, "prod.bicepparam")]
               + (["--query", "properties.outputs", "-o", "json"] if mode == "create" else []), env=env, capture=mode == "create")


def powershell():
    for exe in ("pwsh", "powershell"):
        if shutil.which(exe):
            return exe
    raise Stop("PowerShell is needed for resolve-roles.ps1 (Windows has it; elsewhere install PowerShell 7).")


def main(argv=None, run=run, now=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--owner", required=True)
    ap.add_argument("--cost-centre", required=True)
    ap.add_argument("--ops-email", required=True)
    ap.add_argument("--budget", required=True, type=int, help="monthly budget in the subscription's currency")
    ap.add_argument("--workbench-client-id", required=True, help="the staff sign-in app registration (infra/bicep/entra-app.ps1)")
    ap.add_argument("--model-versions", default="", help="model=version,... to pin them, e.g. gpt-5.4=2026-03-05")
    ap.add_argument("--agent-pool", default="", help="an ACR agent pool inside the network, for the image builds")
    ap.add_argument("--apply", action="store_true", help="deploy; without it nothing is changed")
    a = ap.parse_args(argv)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", a.ops_email):
        raise Stop("--ops-email is not an email address.")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", a.workbench_client_id):
        raise Stop("--workbench-client-id is not an application (client) id.")
    if a.budget <= 0:
        raise Stop("--budget must be above 0.")
    given = dict(p.split("=", 1) for p in a.model_versions.split(",") if "=" in p)

    acct = json.loads(run(["az", "account", "show", "-o", "json"]))
    print(f"Subscription: {acct.get('name')} ({acct.get('id')}), signed in as {acct.get('user', {}).get('name')}")
    run(["az", "bicep", "version"])
    region = location()
    print(f"Region: {region} (prod.bicepparam)")
    env = dict(os.environ, MUSEUM_OWNER=a.owner, MUSEUM_COSTCENTRE=a.cost_centre, MUSEUM_WORKBENCH_CLIENT_ID=a.workbench_client_id,
               MUSEUM_OPS_EMAIL=a.ops_email, MUSEUM_MONTHLY_BUDGET=str(a.budget),
               MUSEUM_BUDGET_START=now.date().replace(day=1).isoformat(), MUSEUM_DEPLOY_APPS="false")
    env.update(latest_versions(region, given, run=run))
    for var in MODELS:
        print(f"  {MODELS[var]}: version {env[var]}")

    print("\n1. Role and policy definitions, by name")
    run([powershell(), "-ExecutionPolicy", "Bypass", "-File", os.path.join(BICEP, "resolve-roles.ps1")], capture=False)
    stamp = now.strftime("%Y%m%d%H%M%S")
    if not a.apply:
        print("\n2. Phase 1, planned (what-if): nothing is changed")
        deployment("what-if", region, f"lantern-plan-{stamp}", env, run=run)
        print("\nThat was the plan. Run again with --apply to deploy.")
        return 0

    print("\n2. Phase 1: the platform")
    out = json.loads(deployment("create", region, f"lantern-platform-{stamp}", env, run=run) or "{}")
    rg = (out.get("resourceGroup") or {}).get("value")
    if not rg:
        raise Stop("Phase 1 returned no resource group.")
    registry = run(["az", "acr", "list", "-g", rg, "--query", "[0].name", "-o", "tsv"])
    if not registry:
        raise Stop(f"No container registry in {rg}.")

    print(f"\n3. The images, built in {registry}")
    tag = stamp
    for image, (dockerfile, context) in IMAGES.items():
        print(f"  {image}:{tag}")
        run(["az", "acr", "build", "--registry", registry, "--image", f"{image}:{tag}", "--file", os.path.join(ROOT, dockerfile),
             os.path.join(ROOT, context)] + (["--agent-pool", a.agent_pool] if a.agent_pool else []), capture=False)

    print("\n4. Phase 2: the apps")
    env.update(MUSEUM_DEPLOY_APPS="true", IMAGE_TAG_WORKBENCH=tag, IMAGE_TAG_AGENTS=tag, IMAGE_TAG_VISITOR=tag)
    out = json.loads(deployment("create", region, f"lantern-apps-{stamp}", env, run=run) or "{}")
    val = lambda k: (out.get(k) or {}).get("value", "")
    print(f"\nDeployed. Visitor guide: {val('visitorUrl')}\nWorkbench (inside the museum's network only): https://{val('workbenchHost')}")
    print("\nThe steps that stay with people (infra/bicep/README.md, section 5):\n"
          f"  - staff sign-in: infra/bicep/entra-app.ps1 -WorkbenchHost {val('workbenchHost')} -Apply, then the secrets in Key Vault\n"
          "  - people in the app roles, and a Conditional Access policy that requires MFA\n"
          "  - approve Front Door's private link, then deploy once more with MUSEUM_FRONTDOOR_ID set\n"
          "  - Foundry's AI Gateway: enabled and limited in the Foundry portal, then the agents registered\n"
          "  - the collection, loaded from a machine inside the network (data/README-curation.md)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as ex:
        print(f"\nSTOPPED: {ex}", file=sys.stderr)
        sys.exit(1)
