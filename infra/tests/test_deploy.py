"""test_deploy.py - infra/deploy.py, offline: every az command is answered by a fake, so nothing reaches Azure.
Run: python infra/tests/test_deploy.py"""
import datetime, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import deploy as D

results = []
def check(name, ok):
    results.append(bool(ok))
    print(("ok  " if ok else "FAIL") + "  " + name)

NOW = datetime.datetime(2027, 3, 17, 9, 30, 5, tzinfo=datetime.timezone.utc)
D.shutil.which = lambda exe: "/usr/bin/pwsh" if exe == "pwsh" else None

class Fake:
    def __init__(self, models=None):
        self.calls = []
        self.models = models if models is not None else {"gpt-5.4": ["2026-03-05", "2026-06-01"], "gpt-5.4-mini": ["2026-03-17"],
                                                          "text-embedding-3-large": ["1"]}
    def __call__(self, args, env=None, capture=True):
        self.calls.append((list(args), dict(env or {})))
        if args[:3] == ["az", "account", "show"]:
            return json.dumps({"name": "Museum", "id": "sub", "user": {"name": "someone@museum.example"}})
        if args[:4] == ["az", "cognitiveservices", "model", "list"]:
            name = args[args.index("--query") + 1].split("'")[1]
            return json.dumps(self.models.get(name, []))
        if args[:4] == ["az", "deployment", "sub", "create"]:
            return json.dumps({"resourceGroup": {"value": "rg-museum-prod-frc-001"}, "visitorUrl": {"value": "https://guide.museum.example"},
                               "workbenchHost": {"value": "ca-workbench.internal.example"}})
        if args[:3] == ["az", "acr", "list"]:
            return "crmuseumprodfrc001"
        return ""
    def cmds(self, *prefix):
        return [c for c in self.calls if c[0][:len(prefix)] == list(prefix)]

BASE = ["--owner", "Collections IT", "--cost-centre", "CC-1", "--ops-email", "ops@museum.example", "--budget", "4000",
        "--workbench-client-id", "00000000-0000-0000-0000-000000000011"]

f = Fake()
rc = D.main(BASE, run=f, now=NOW)
check("plan: exit 0", rc == 0)
check("plan: one what-if, no create and no image build", len(f.cmds("az", "deployment", "sub", "what-if")) == 1
      and not f.cmds("az", "deployment", "sub", "create") and not f.cmds("az", "acr"))
wi = f.cmds("az", "deployment", "sub", "what-if")[0]
check("plan: the production template and parameter file, in prod.bicepparam's region",
      wi[0][wi[0].index("--template-file") + 1].endswith(os.path.join("infra", "bicep", "main.bicep"))
      and wi[0][wi[0].index("--parameters") + 1].endswith("prod.bicepparam") and wi[0][wi[0].index("--location") + 1] == D.location())
e = wi[1]
check("plan: the parameter file's settings come from the options", e["MUSEUM_OWNER"] == "Collections IT" and e["MUSEUM_COSTCENTRE"] == "CC-1"
      and e["MUSEUM_OPS_EMAIL"] == "ops@museum.example" and e["MUSEUM_MONTHLY_BUDGET"] == "4000" and e["MUSEUM_DEPLOY_APPS"] == "false")
check("plan: the budget starts on the first of this month", e["MUSEUM_BUDGET_START"] == "2027-03-01")
check("plan: the latest model version the region offers", e["MODEL_VERSION_GPT54"] == "2026-06-01" and e["MODEL_VERSION_GPT54MINI"] == "2026-03-17")
check("plan: role and policy ids resolved first, with PowerShell", f.calls.index(next(c for c in f.calls if c[0][0] == "pwsh"))
      < f.calls.index(wi))

f = Fake()
D.main(BASE + ["--model-versions", "gpt-5.4=2026-03-05,gpt-5.4-mini=2026-03-17,text-embedding-3-large=1"], run=f, now=NOW)
check("pinned versions are used as given, without asking the catalogue", not f.cmds("az", "cognitiveservices")
      and f.cmds("az", "deployment", "sub", "what-if")[0][1]["MODEL_VERSION_GPT54"] == "2026-03-05")

f = Fake()
rc = D.main(BASE + ["--apply"], run=f, now=NOW)
creates = f.cmds("az", "deployment", "sub", "create")
builds = f.cmds("az", "acr", "build")
check("apply: platform, then three images, then the apps", rc == 0 and len(creates) == 2 and len(builds) == 3
      and f.calls.index(creates[0]) < f.calls.index(builds[0]) and f.calls.index(builds[-1]) < f.calls.index(creates[1]))
check("apply: phase 1 without the apps, phase 2 with them on the new tag", creates[0][1]["MUSEUM_DEPLOY_APPS"] == "false"
      and creates[1][1]["MUSEUM_DEPLOY_APPS"] == "true"
      and {creates[1][1][k] for k in ("IMAGE_TAG_WORKBENCH", "IMAGE_TAG_AGENTS", "IMAGE_TAG_VISITOR")} == {"20270317093005"})
check("apply: the images go to the deployment's own registry, each from its Dockerfile",
      all(b[0][b[0].index("--registry") + 1] == "crmuseumprodfrc001" for b in builds)
      and sorted(b[0][b[0].index("--image") + 1] for b in builds) == ["agents:20270317093005", "visitor:20270317093005", "workbench:20270317093005"])
check("apply: no agent pool unless asked", all("--agent-pool" not in b[0] for b in builds))
f = Fake()
D.main(BASE + ["--apply", "--agent-pool", "pool-in-vnet"], run=f, now=NOW)
check("apply: --agent-pool builds inside the network", all(b[0][b[0].index("--agent-pool") + 1] == "pool-in-vnet" for b in f.cmds("az", "acr", "build")))

for bad, why in ((["--ops-email", "not-an-email"], "email"), (["--workbench-client-id", "abc"], "client id"), (["--budget", "0"], "budget")):
    args = list(BASE)
    args[args.index(bad[0]) + 1] = bad[1]
    try:
        D.main(args, run=Fake(), now=NOW); check(f"a wrong {why} is refused", False)
    except D.Stop:
        check(f"a wrong {why} is refused before anything runs", True)
try:
    D.main(BASE, run=Fake(models={"gpt-5.4": ["1"], "gpt-5.4-mini": []}), now=NOW); check("a model the region lacks stops the run", False)
except D.Stop as ex:
    check("a model the region lacks stops the run, naming it", "gpt-5.4-mini" in str(ex))

failed = results.count(False)
print(f"{len(results) - failed} ok, {failed} failed")
sys.exit(1 if failed else 0)
