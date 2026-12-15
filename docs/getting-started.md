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

## 2. Try it on your laptop

You need Python 3.11 or later, and an internet connection the first time. No Azure.

```
python run-local.py
```

The first run creates `.venv-local` and installs the two apps' packages. Then it loads a sample museum of 16 objects at every stage (drafted, checked, edited, signed, published, withdrawn) and starts:

- the Workbench at http://localhost:8001: choose a person to sign in as (the sign-in is simulated), then review, edit and sign;
- the visitor guide at http://localhost:8002, with placeholder answers.

**In your browser instead:** open the repository in GitHub Codespaces (the button at the top of the README). The codespace installs the packages and starts both apps, and the Workbench opens in a new tab.

Your changes are kept in `.local/`. `python run-local.py --reset` starts again from the sample. The assistants do not run on a laptop: the sample already holds their drafts, and a request to ask them again waits until they run on Azure.

## 3. Run the tests

The suites are offline: they stand in for every Azure service and model, and the runner refuses every network connection.

```
python -m pip install -r .github/requirements-ci.txt
python .github/scripts/run_offline_suites.py
```

The runner makes two passes: one plain, and one with sample service settings, which must change no result. Add `--plain` for one pass. The pipeline in `.github/workflows/ci.yml` runs the same suites on every push, with a lint, a code-quality scan and a build of the production templates.

## 4. Name your environment

Every script, test and document uses the same Azure names and addresses. They are in one file, `lantern.settings.json`.

1. Choose your names. The samples follow the Cloud Adoption Framework: `rg-museum-demo`, `cosmos-museum-demo-frc` and so on.
2. Change the values under `settings` in `lantern.settings.json`.
3. See what would change, then apply it:
   ```
   python configure.py --check
   python configure.py
   ```
   It replaces every name across the repository and records what it applied, so you can run it again whenever a name changes.
4. Put your subscription in [docs/environment.md](environment.md). The placeholder identifiers (`00000000-0000-0000-0000-…`) stand for your own subscription, tenant and principals.

## 5. The production templates

**In one command.** `infra/deploy.py` runs the steps below in order. Without `--apply` it only plans (what-if). With `--apply` it deploys the platform, builds the three images in the deployment's own registry, and deploys the apps on them:

```
python infra/deploy.py --owner "<team>" --cost-centre <code> --ops-email <address> --budget <monthly amount> --workbench-client-id <app id>
python infra/deploy.py --owner "<team>" --cost-centre <code> --ops-email <address> --budget <monthly amount> --workbench-client-id <app id> --apply
```

It then lists the steps that stay with people: staff sign-in and MFA, Front Door's private link, the AI Gateway in the Foundry portal, and loading the collection from inside the network. The registry has no public access: if the image builds cannot reach it, add `--agent-pool` with a dedicated ACR agent pool in the network. Plan first, and read [docs/cost-model.md](cost-model.md).

**Step by step**, in `infra/bicep`:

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

## 6. The demonstration environment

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

## 7. Load the sample collection

The scripts in `data` build the sample museum from the Joconde open data. In the order used for the sample museum:

1. `joconde_curate.py` downloads the Joconde extract and proposes a curated set of records; a person reviews the curation sheet.
2. `load_events.py` loads the curated records and the synthetic fixtures (`data/fixtures`) into the event store; `stage_collection.py` sets the collection's starting position.
3. `seed_rights.py` seeds each object's rights; `make_open_licence_list.py` and `attach_open_licences.py` record which photographs carry an open licence.
4. `mirror_images.py` copies those photographs into the museum's private storage; `build_authorities.py` builds the authority list.
5. `create_indexes.py` creates the two search indexes, and `project_research.py` fills the research index from the event store.
6. `load_info.py` registers the museum's practical information. `seed_museum_history.py` can add a working history.

The public index fills itself: the publishing sequence writes a record there once a curator signs it and its rights clear. Each script's header gives its arguments. Where a script offers `--dry-run`, use it first to see what it would write.

## 8. Run and evaluate the assistants

- The agent host runs the assistants whenever an object is registered. `python src/agents/host.py --pending` lists what is waiting, and `--once <ref>` runs the assistants on one object.
- The evaluation sets and their runners are in `eval`; [eval/README.md](../eval/README.md) lists them. For example, `python eval/run_echo_questions.py` asks the visitor guide its 60 test questions, and `trace_eval.py` scores the provenance chains against known answers.
- `eval/foundry_evals.py` runs Foundry's groundedness, relevance and coherence evaluators on the guide's answers.

## 9. Learn the design

- [Solution design](solution-design.md): requirements, architecture, security, operations, cost and evaluation.
- [Architecture decision records](architecture-decisions.md): each decision with its options and consequences.
- [Operations guide](operations.md): the alerts, what to do when one fires, and the everyday procedures.
- [Threat model](threat-model.md): each threat, how the design answers it, and what remains.
