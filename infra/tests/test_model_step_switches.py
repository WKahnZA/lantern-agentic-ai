"""test_model_step_switches.py - unit 53 (21 Oct 2026). The production templates carry each model step as a switch, off by default.
Offline, no Azure, no Bicep CLI. What it pins:
  - main.bicep declares `modelSteps` - loupeJudge and maquetteModel, both off - and prod.bicepparam sets them off;
  - the agent host gets LOUPE_JUDGE from it; the Workbench gets MAQUETTE_MODEL, and the gateway's staff key (a Key Vault reference), the
    gateway and the research index's address ONLY while maquetteModel is on (every model call through the gateway: no Foundry agent,
  - no new resource is declared for unit 53; the README says so.
Run from the repository root:  python infra/tests/test_model_step_switches.py
"""
import os, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
B = os.path.join(ROOT, "infra", "bicep")
read = lambda *p: open(os.path.join(B, *p), encoding="utf-8").read()
main, bp, ca, roles, readme = read("main.bicep"), read("prod.bicepparam"), read("modules", "containerapps.bicep"), read("modules", "roles.bicep"), read("README.md")
ok = 0; fails = []


def check(name, cond):
    global ok
    print(("ok   " if cond else "FAIL ") + name)
    if cond: ok += 1
    else: fails.append(name)


OFF = "{\n  loupeJudge: false\n  maquetteModel: false\n}"
check("main.bicep: modelSteps, both steps off by default; its description says OFF and 'measure before switching on'",
      ("param modelSteps object = " + OFF) in main and "each OFF by default" in main.split("param modelSteps")[0].rsplit("@description", 1)[1]
      and "Measure before switching on" in main.split("param modelSteps")[0].rsplit("@description", 1)[1])
check("prod.bicepparam: the model steps set off, said in its own words", ("param modelSteps = " + OFF) in bp and "each off until it has been measured" in bp)
check("main.bicep passes the switches to the apps - and nothing to the roles (no new grant)",
      "    modelSteps: modelSteps" in main and "modelSteps" not in roles and "workbenchFoundryAgent" not in main)
agents = ca[ca.index("resource agents 'Microsoft.App/containerApps"):]
agents = agents[:agents.index("\nresource ", 10)] if "\nresource " in agents[10:] else agents
wb = ca[ca.index("resource workbench 'Microsoft.App/containerApps"):ca.index("resource workbenchAuth")]
check("the agent host: LOUPE_JUDGE from its switch ('1' on, '0' off); no CACHET_READ (Cachet stays the rights engine, rules only)",
      "{ name: 'LOUPE_JUDGE', value: steps.loupeJudge ? '1' : '0' }" in agents and "CACHET_READ" not in ca)
check('the Workbench: MAQUETTE_MODEL from its switch; no agent name, no Foundry project address (every model call through the gateway)',
      "{ name: 'MAQUETTE_MODEL', value: steps.maquetteModel ? '1' : '0' }" in wb and ca.count("name: 'MAQUETTE_AGENT_NAME'") == 1
      and "{ name: 'MAQUETTE_AGENT_NAME', value: agentNames.?maquette ?? '' }" in wb and "{ name: 'FOUNDRY_PROJECT_ENDPOINT', value: endpoints.foundryProject }" in wb)
tail = wb[wb.index("], steps.maquetteModel ? [\n            { name: 'APIM_GATEWAY_URL'"):]
check("the Workbench: the gateway, its staff key and the research index only while maquetteModel is on",
      all(x in tail.split("] : [])")[0] for x in ("APIM_GATEWAY_URL", "APIM_SUBSCRIPTION_KEY', secretRef: 'apim-key'", "SEARCH_RESEARCH_ENDPOINT"))
      and wb.count("APIM_SUBSCRIPTION_KEY") == 1)
check("the Workbench: the staff key is a Key Vault reference by its own identity, only while maquetteModel is on",
      "], steps.maquetteModel ? [\n        { name: 'apim-key', keyVaultUrl: '${kvRef}apim-agents-key', identity: identityIds.workbench }" in wb)
check("containerapps.bicep reads every switch with a default (an older parameter file still deploys)",
      all(f"{k}: modelSteps.?{k} ?? false" in ca for k in ("loupeJudge", "maquetteModel")))
check('no resource declared for (no new Azure resource)', not any(ln.lstrip().startswith("resource ") and "unit 53" in ln for f in (main, ca, roles) for ln in f.splitlines()))
check("the README: the two switches on the apps, the Workbench's staff key only with Maquette's step",
      "**Model steps (unit 53, `modelSteps`, each off by default):** `LOUPE_JUDGE` on the agent host; `MAQUETTE_MODEL` on the Workbench" in readme)

for f in fails: print("FAIL:", f)
print(f"{ok} ok, {len(fails)} failed")
sys.exit(1 if fails else 0)
