# Operations guide

How to run Lantern once it is deployed: what you operate, how you know something is wrong, and what to do. It follows the production templates (`infra/bicep`). The names below are placeholders: use the `resourceGroup` and app names from your deployment (or from `lantern.settings.json`).

## What you operate

| Part | What it does | Runs on |
|---|---|---|
| Event store | The single source of truth: every proposal, signature and publication is an event, appended and never rewritten. | Azure Cosmos DB |
| Workbench | Where staff review, edit and sign. Reads the event store; writes only events a person may write. | Azure Container Apps |
| Agent host | Runs the assistants when an object asks for them, and writes their proposals as events. | Azure Container Apps |
| Visitor guide | The public page and its guide. Answers only from the public index. | Azure Container Apps, behind Azure Front Door |
| Publishing sequence | Publishes a signed record to the public index, and withdraws it when asked. The only writer of the public index. | Azure Functions |
| Gateway | Every model call, with a token cap per caller, and the route to outside research sources. | Azure API Management |
| Indexes | Two search services: PUBLIC for the guide, RESEARCH for staff and the assistants. | Azure AI Search |
| Models and safety | The models, Content Safety and the speech service. | Microsoft Foundry |
| Event archive | A write-once copy of every event in the partner region. | Azure Storage |

Each part has its own managed identity. None uses a password or a connection string.

## How you know something is wrong

The templates create these alerts (`infra/bicep/modules/alerts.bicep`). Each goes to the action group's email addresses.

| Alert | What it means | First action |
|---|---|---|
| `alert-availability-*` | An address does not answer `/health` from two EU test locations. | Open the address yourself. Then read the app's log (below). |
| `alert-5xx-*` | An app answered with a server error. | Read the app's log for the error and the request that caused it. |
| `alert-p95-*` | An app's response time is above its target. | For the guide, look for "model busy" lines and the gateway's refusals. For the Workbench, look at the event store's request units. |
| `alert-host-stopped` | The agent host has no running replica: the assistants are not answering. | Check that exactly one revision is active, then restart it. |
| `alert-host-restarting` | The agent host restarted more than twice in 15 minutes. | Read its log for the error at start-up; roll back if a new revision caused it. |
| `alert-publishing-stalled` | The publishing sequence has not scanned for 10 minutes. | Check the function app is running, and read its log. |
| `alert-publishing-failed` | A publishing scan failed, or a failed step was undone. | Read the function's log. The public copy is safe: a failed step is rolled back. |
| `alert-event-store-delete` | A delete or rewrite reached the append-only event store. | Treat it as a security incident: who, with which identity, and when. The event archive holds the original. |
| Archive alerts | The event archive is failing, late or incomplete. | Read the archiver's log; nothing is lost while it retries. |
| `alert-voice-degraded` | Too many spoken questions failed in the last hour. | Check the speech service and its region's availability. |

The budget also emails at 50 %, 80 % and 100 % of actual spend, and at 100 % of the forecast.

## Everyday procedures

Set these once per PowerShell session:

```powershell
$rg  = "<resource group>"
$app = "<container app name>"
```

**Read an app's log**

```powershell
az containerapp logs show -n $app -g $rg --tail 50
```

**Restart an app**

```powershell
az containerapp revision list -n $app -g $rg -o table
az containerapp revision restart -n $app -g $rg --revision <active revision>
```

**Roll back to the previous version**

```powershell
az containerapp revision list -n $app -g $rg -o table
az containerapp revision copy -n $app -g $rg --from-revision <previous revision>
```

The agent host must have exactly one active revision: two would answer the same object twice.

**A record held by the content check.** The Workbench shows the record as held, with the check's findings. A curator reads it, and either clears it with a reason or leaves it held. Clearing asks the assistants again, in the curator's name. Both steps are events.

**Withdraw a published work.** A curator withdraws it in the Workbench. The publishing sequence removes the public copy at its next scan, within about a minute. "Decide again" restores it after a fresh signature.

**Rotate the gateway keys.** Regenerate the secondary key of the caller's subscription in API Management, put it in Key Vault, restart the app that uses it, then regenerate the primary key.

**Load a batch of the museum's records.** Staff with the documentation, head of collections or admin role use the Workbench's Import page. See [bulk-intake.md](bulk-intake.md).

**Recover the event store.** The event store has continuous backup (30 days in production) and a write-once archive in the partner region. Restore to a new account at a point in time, check it, then point the apps at it. See [bcdr.md](bcdr.md), which describes the recovery design component by component.

## Every week

- Look at the Workbench's Dashboards tab: proposals, acceptance rate, time to sign, questions answered.
- Read the budget and the gateway's refusals.
- Check that the event archive's daily check has reported.
- Run the evaluation set against the guide after any model or prompt change (`eval/README.md`).
