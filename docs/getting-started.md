# Getting started

This guide takes you from a clone to a running Lantern on Azure. There are two ways to build it:

- **The production templates** (`infra/bicep`) describe the full design at production standard: zone redundancy, private networking, staff sign-in with Microsoft Entra ID, backup and an event archive in a partner region.
- **The demonstration environment** is smaller. It was built in the Azure portal first and is changed by the scripts in `infra`. It is the environment the trial's results were measured on.

Every command below runs from the repository root unless a step names a folder.

## 1. What you need

- An Azure subscription where you can create resources and assign roles (Owner, or Contributor plus User Access Administrator).
- Access to Microsoft Foundry models in an EU Data Zone: gpt-5.4, gpt-5.4-mini and text-embedding-3-large.
- Azure CLI with Bicep (`az bicep install`), Python 3.12, Git and PowerShell. The scripts in `infra` are PowerShell; on Linux or macOS, use PowerShell 7.
- For the demonstration environment: a machine inside its virtual network (for example a dev box or jump host). The event store and storage sit behind private endpoints, so the scripts that read them run from there.

## 2. Run the tests

The suites are offline: they stand in for every Azure service and model, and the runner refuses every network connection.

```
pip install "jinja2==3.1.*" "openpyxl==3.1.*" requests pyyaml
python .github/scripts/run_offline_suites.py
```

The runner makes two passes: one plain, and one with sample service settings, which must change no result. Add `--plain` for one pass. The pipeline in `.github/workflows/ci.yml` runs the same suites on every push, with a lint, a code-quality scan and a build of the production templates.

## 3. Name your environment

[docs/environment.md](environment.md) lists every resource by name. The evaluation tools read their names from it, and the scripts in `infra`, `data` and `eval` set the same names in their first lines.

1. Choose your names. The samples follow the Cloud Adoption Framework: `rg-museum-demo`, `cosmos-museum-demo-frc` and so on.
2. Update `docs/environment.md` with your subscription, resource group and resource names.
3. Search the repository for the sample names and placeholder identifiers (`00000000-0000-0000-0000-`, `yourenv-00000000`, `stmuseumdemo002`) and replace them with yours.

## 4. The production templates

In `infra/bicep`:

1. Resolve the role and policy names to their identifiers (read-only):
   ```
   powershell -ExecutionPolicy Bypass -File resolve-roles.ps1
   ```
2. Build the templates. The linter runs as part of the build:
   ```
   az bicep build --file main.bicep
   ```
3. Set your values in `prod.bicepparam`. It reads the owner, cost centre, Workbench app registration, operations email, budget and model versions from environment variables (`MUSEUM_*` and `MODEL_VERSION_*`). `entra-app.ps1` creates the Workbench's app registration.
4. Run a what-if. It shows what would be created and changes nothing:
   ```
   powershell -ExecutionPolicy Bypass -File whatif-prod.ps1
   ```
5. Review the what-if, then deploy with `az deployment sub create`, using the same template, parameter file and region.

France Central is the default region. `regions.json` holds each region's recommended partner for the read copy and the event archive, and every regional choice can be overridden. The [README in `infra/bicep`](../infra/bicep/README.md) describes each module.

## 5. The demonstration environment

The demonstration environment uses the services in [docs/environment.md](environment.md). Create the network foundation and the services in the portal or with the Azure CLI, then use the scripts in `infra`:

| Job | Script |
|---|---|
| Give each app's identity its roles | `role-assignments.ps1`, `cosmos-append-only.ps1` |
| Create the guide's resources and gateway settings | `create-echo-resources.ps1`, `gateway-budget.ps1`, `gateway-logging.ps1`, `answer-cache.ps1`, `content-check.ps1` |
| Deploy the apps (the image is built in Azure) | `deploy-workbench.ps1`, `deploy-visitor.ps1`, `deploy-host.ps1`, `deploy-saga.ps1` |
| Register the Foundry agents | `register-agents.ps1` |
| Turn the assistants' model steps on or off | `assistant-switches.ps1` |
| Put the visitor page behind Front Door | `front-door.ps1`, `front-door-edge-cache.ps1` |
| Monitoring and alerts | `app-telemetry.ps1`, `alerts.ps1`, `alerts-platform.ps1`, `deploy-workbook.ps1` |
| Backup | `cosmos-backup.ps1`, `backup-account.ps1` |
| Health checks | `day2-posture.ps1`, `publish-status.ps1`, `saga-check.ps1`, `saga-diagnose.ps1`, `scale-check.ps1` |

Each script explains its steps and its options in its first lines. Many read first and change something only with a switch such as `-Apply` or `-Create`; the deploy scripts deploy when you run them.

The Workbench signs staff in with Microsoft Entra ID (`AUTH_MODE=entra`, the default). For a demonstration without real accounts, `AUTH_MODE=persona` offers three sample users instead.

## 6. Load the sample collection

The scripts in `data` build the sample museum from the Joconde open data. In the order used for the sample museum:

1. `joconde_curate.py` downloads the Joconde extract and proposes a curated set of records; a person reviews the curation sheet.
2. `load_events.py` loads the curated records and the synthetic fixtures (`data/fixtures`) into the event store; `stage_collection.py` sets the collection's starting position.
3. `seed_rights.py` seeds each object's rights; `make_open_licence_list.py` and `attach_open_licences.py` record which photographs carry an open licence.
4. `mirror_images.py` copies those photographs into the museum's private storage; `build_authorities.py` builds the authority list.
5. `create_indexes.py` creates the two search indexes, and `project_research.py` fills the research index from the event store.
6. `load_info.py` registers the museum's practical information. `seed_museum_history.py` can add a working history.

The public index fills itself: the publishing sequence writes a record there once a curator signs it and its rights clear. Each script's header gives its arguments. Where a script offers `--dry-run`, use it first to see what it would write.

## 7. Run and evaluate the assistants

- The agent host runs the assistants whenever an object is registered. `python src/agents/host.py --pending` lists what is waiting, and `--once <ref>` runs the assistants on one object.
- The evaluation sets and their runners are in `eval`; [eval/README.md](../eval/README.md) lists them. For example, `python eval/run_echo_questions.py` asks the visitor guide its 60 test questions, and `trace_eval.py` scores the provenance chains against known answers.
- `eval/foundry_evals.py` runs Foundry's groundedness, relevance and coherence evaluators on the guide's answers.

## 8. Learn the design

- [Solution design](solution-design.md): requirements, architecture, security, operations, cost and evaluation.
- [Architecture decision records](architecture-decisions.md): each decision with its options and consequences.
