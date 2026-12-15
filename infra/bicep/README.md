# infra/bicep - the production target state
**What this is.** The museum solution's production templates: every service in `docs/environment.md`, at production standard. They are the reusable accelerator.

**What this is not.** The demonstration. **Never deploy these to the demo subscription.** The demo is built and changed by the scripts in `infra/`. These templates are checked by `bicep build`, the linter and `az deployment sub what-if` only.

**Status:** The offline test `infra/tests/test_bicep_templates.py` checks the structure and every production rule below.
## 1. Run it (what-if only)
| Step | Where | What | Changes anything? |
|---|---|---|---|
| 1 | dev box, `infra\bicep` | `powershell -ExecutionPolicy Bypass -File resolve-roles.ps1` | No. It reads role and policy definitions by name and writes `roles.resolved.json`. |
| 2 | same | `az bicep build --file main.bicep` | No. It compiles and runs the linter (`bicepconfig.json`). |
| 3 | same | `powershell -ExecutionPolicy Bypass -File whatif-prod.ps1` | No. It runs a subscription what-if. The script has no deploy switch. |
**Another region:** section 9.

`roles.resolved.json` is never committed: it is written by step 1, or by `compile_stub.py` for a compile-only CI build.
## 2. One module per service
| Module | Service | Production standard |
|---|---|---|
| `governance.bicep` (subscription) | Azure Policy, Defender for Cloud | **Allowed locations:** EU regions only, for resources and resource groups (deny). **Tags:** required on resource groups (deny) and inherited by resources (modify). **Defender plans:** Storage (v2), Key Vault, Cosmos DB, Containers, AI services, Resource Manager. |
| `monitoring.bicep` | Log Analytics, Application Insights, action group | Workspace-based; local auth off (telemetry by Entra identity); retention a parameter (GDPR map L-13). |
| `network.bicep` | VNet, 4 subnets, NSGs, 12 private DNS zones | **Subnets:** apps /23, Functions /26, gateway /27, private endpoints /24. **Endpoints:** every data and AI service gets a private endpoint, Search and Foundry included. **Unit 57:** a fifth subnet, `snet-agent` /25, delegated to Foundry Agent Service (network injection), and a 13th zone, `privatelink.azure-api.net` (the gateway's private endpoint).
| `identities.bicep` | 4 user-assigned identities (+2 with the archive) | One per kind of work. The Workbench gets its own identity (the demo borrows the agents'). Unit 43: the event archiver's own identity with `eventArchive`, and a one-time identity for the archive's lock with `archiveLockPolicy`. |
| `keyvault.bicep` | Key Vault | RBAC model, purge protection, soft delete 90 days, private endpoint only. |
| `cosmos.bicep` | Event store | **Availability:** zone-redundant where the region has zones; an optional read copy in the partner region (`cosmosReadCopy`, off). **Backup:** continuous point-in-time restore, 30 days (`cosmosBackupTier`; 7 allowed). **Access:** keys off, private endpoint only. **Throughput:** autoscale up to `cosmosMaxThroughput` (4,000 RU/s). **Containers:** `events` and `sources` (/objectId), and `visitor-events` (/answerId, 30-day TTL). |
| `storage.bicep` | Images, Functions host, recovery copy | **Images:** GZRS (ZRS in a region without an Azure pair; GRS or LRS without zones), versioning, soft delete, point-in-time restore. **Functions host and recovery copy:** ZRS (LRS without zones); the recovery copy sits in the partner region (regions.json) and holds the event archive (`archive.bicep`). **All three:** shared keys off, private endpoints only. |
| `archive.bicep` (unit 43) | The event archive: layer 4 of the event store's protection | **With `eventArchive`:** the container `event-archive` in the recovery copy's account, write-once (a time-based retention policy of `archiveRetentionDays`, 365, with protected append writes: blocks are added, never changed or deleted). **Its identity:** reads `events` (Cosmos DB Built-in Data Reader), keeps its place in `leases` (Data Contributor on that container only), writes the archive container only. **Lock:** unlocked unless `archiveLockPolicy` (IRREVERSIBLE): a one-time deployment script, under its own identity allowed on that container only. The functions are `archive_events` and `archive_check` (`src/functions/event_archive.py`). |
| `documents.bicep` (unit 48) | Signed loan and partnership agreements | **An account of its own** (`stdoc…`): write-once retention cannot share the images account's point-in-time restore. Identity only (shared keys off), private endpoint, the images account's redundancy, versioning, soft delete, change feed, audit logs, a delete lock (`deleteLocks`). **The container `documents`:** private; the Workbench may write and read it, nothing else. **Malware scanning on upload:** Defender for Storage on this account when the `StorageAccounts` plan is on, `documentsScanCapGBPerMonth` (10 GB) a month, results as blob index tags. **Retention:** `contractRetentionYears` (10, the museum's setting); with `contractImmutability`, write-once for that term, deployed unlocked: locking it is a person's irreversible step, never the template's (runbook A10). |
| `locks.bicep` (unit 43) | Delete locks | **With `deleteLocks` (on):** CanNotDelete on the Cosmos DB account, the images account and the recovery copy's account. A lock stops the account being deleted, not data changes inside it; an Owner removes it to delete on purpose. |
| `search.bicep` | PUBLIC and RESEARCH indexes | Two services (ADR-003), Standard tier, 2 replicas and 1 partition each (the `search` object), semantic ranker, keys off, private endpoints. |
| `foundry.bicep` | Foundry resource, project, models, Content Safety | **Models:** deployment type `modelDeploymentType`, Data Zone Standard by default (processed inside the data zone). **Access:** keys off, private endpoints. **Content Safety:** S0. **Unit 57:** two projects, `visitor` and `staff` (section 10); the Agent Service injected into `snet-agent`; the account's capability host. |
| `redis.bicep` | The answer cache (ADR-014) | Azure Managed Redis, `redisSku` (Balanced_B1), with high availability, RediSearch, Entra access only, private endpoint. |
| `registry.bicep` | Container registry | Premium, zone-redundant where the region has zones, admin off, private endpoint, 30-day retention of untagged images. |
| `apim.bicep` | API gateway | **Tier:** Standard v2, `gatewayUnits` units (1), VNet-integrated. **Access to the models:** its own identity, with no model key anywhere. **Cap:** a token cap per caller. **Keys:** each caller's key is written straight into Key Vault. **Unit 57:** also Foundry's AI Gateway (enabled in the portal, step 11); an inbound private endpoint (`gatewayPrivateEndpoint`, on); the logging rule on every API; the per-key subscriptions suspended while the AI Gateway is in force. |
| `containerapps.bicep` | Workbench, agent host, visitor page | **Environment:** internal, zone-redundant, mTLS between apps, logs to Azure Monitor. **Staff sign-in:** built-in authentication in front of the Workbench, with its own role checks behind it. **Secrets:** Key Vault references. **Scale:** per app (section 4). **Model steps (unit 53, `modelSteps`, each off by default):** `LOUPE_JUDGE` on the agent host; `MAQUETTE_MODEL` on the Workbench, which reads the gateway's staff key (a Key Vault reference; every model call through the gateway) and the research index's vectors only while `maquetteModel` is on. **Staff access (21 Oct 2026):** the Workbench has a private address only; staff open it from the museum's network (step 10 in section 5), and its sign-in returns to that private name. |
| `agentservice.bicep` (unit 57, 21 Oct 2026) | Foundry Agent Service for the staff project | **The standard setup:** the agents' state in the museum's own resources - threads, messages, agent definitions and run state in the event store's Cosmos DB account (the database `enterprise_memory`, which the service creates), files in an account of their own (`stag…`: identity only, private endpoint), vector stores in the RESEARCH search service - declared by the staff project's capability host, with its identity's roles on those three only. **The gateway connection** `models-gateway` (category ApiManagement): an agent registered with the model `models-gateway/gpt-5.4` has its model calls routed through API Management. |
| `staffdns.bicep` (unit 55, 21 Oct 2026) | The Workbench's private name | A private DNS zone named after the internal environment's default domain: every name in it, and the apex, go to the environment's private address. Linked to the solution VNet and, with `hubVnetId`, to the landing zone's hub, where the museum's resolvers look; without it, the platform team forwards the zone (output `workbenchPrivateZone`). Every value a parameter. |
| `functions.bicep` | Publishing sequence (and, with `eventArchive`, the event archive) | Flex Consumption (instance memory from the `scale` object, 2,048 MB), VNet-integrated, identity everywhere (host storage, package, telemetry), private endpoint. With `eventArchive`: the archiver's identity is attached and the archive's settings set (`EVENT_ARCHIVE_ENABLED=1` exists only here, so the demo never runs it); trace sampling is off so the archive's alerts see every line. |
| `frontdoor.bicep` | The public edge, for visitors only | **Staff never come through Front Door**: it is outside the EU Data Boundary (ADR-007), so it publishes the visitor page alone. **Tier:** Premium. **Origins:** private link to the internal environment. **WAF (Prevention):** Microsoft default rules 2.1, bot rules, and 300 requests a minute on /ask. |
| `roles.bicep` | Role assignments | Least privilege (section 3). |
| `alerts.bicep` | Alerts | **Availability:** the visitor page's /health from 3 EU locations (the Workbench has no public address, so its 5xx and p95 alerts watch it). **Per app:** 5xx and p95 latency. **Host:** stopped or restarting. **Publishing:** stalled or failed. **Event archive (with `eventArchive`):** the archiver failing; the change-feed lag over `archiveLagAlertSeconds` (900 s); the daily check failing or not run for 26 hours. **Event store (24b, `eventStoreDeleteAlert`, on):** any Delete, Replace, Upsert or Patch on `events` or `sources` (the account's data-plane log, `CDBDataPlaneRequests`), refused or not - never `leases` or `visitor-events`. |
| `budget.bicep` | Budget | 50 %, 80 % and 100 % of actual spend, plus a 100 % forecast, to the action group. |
## 3. Who may do what (roles.bicep)
| Identity | Event store | Indexes | Images | Models | Other |
|---|---|---|---|---|---|
| agents | MNAR Ledger Append-Only (database): create and read only (24b) | RESEARCH reader | reader | OpenAI User, Foundry User | Content Safety user, Key Vault secrets, image pull, telemetry |
| workbench | MNAR Ledger Append-Only (database): create and read only (24b) | RESEARCH reader | reader | - | Key Vault secrets, image pull, telemetry, Log Analytics reader (the guide's counts). Unit 48: Blob Data Contributor on the `documents` container only (the signed agreements) |
| visitor | its own `visitor-events` container only | **PUBLIC reader only** | reader | OpenAI User (cache embeddings) | Content Safety user, Key Vault secrets, image pull, telemetry, Redis data access |
| saga | MNAR Ledger Append-Only (database): create and read only (24b) | PUBLIC and RESEARCH contributor | - | OpenAI User (embeddings) | Functions storage (blob owner, queue, table), telemetry. Unit 43: no longer the recovery copy (that grant served the dev-box era's nightly export) |
| archiver (unit 43, with `eventArchive`) | Data Reader on `events`; Data Contributor on `leases` only | - | - | - | Blob Data Contributor on the `event-archive` container only |
| gateway (system) | - | - | - | OpenAI User | - |
<!-- unit 69 BEGIN -->
**Unit 69 (26 Oct 2026): the guide's voice.** With `visitorVoice` on (the default) the **visitor** identity also holds **Cognitive Services Speech User** on the Foundry resource (`raVisitorSpeech`): the Speech data actions only - the visitor's spoken question to text, the guide's answer to speech - never the model deployments, which stay behind the gateway. The visitor page calls Speech at the account's own address (`SPEECH_ENDPOINT`, through its private endpoint) with its Entra token; no key and no token reaches the browser. `visitorVoice` off: no role, no microphone, the voice routes answer 404. `visitorVoices` replaces, per language, the recognition locale or the neural voice of the app's `src/visitor/app/voices.json` (`VOICE_TABLE`); empty, the file's twelve stand. Nothing language- or region-specific is in the templates.
<!-- unit 69 END -->

<!-- unit 77 BEGIN -->
**Unit 77 (27 Oct 2026): the voice where the region allows it, and its alert.** `regions.json` says, per region, whether Azure Speech serves it (`speech`) and whether it offers fast transcription (`fastTranscription`: the language detected among the twelve), from Microsoft Learn's "Supported regions for Azure Speech - Foundry Tools" (updated 26 Oct 2026, read 27 Oct 2026). Of the table's twelve regions, two are not Speech regions (Spain Central, Poland Central): there the voice is off whatever `visitorVoice` says, and the visitor identity gets no Speech role. Two offer real-time transcription only (UK West, Central US): there `VOICE_FAST_TRANSCRIPTION` is off and the voice uses the real-time recognition alone, in the page language. `visitorVoiceFastTranscription` (`on`, `off`, or empty for the table) overrides it; a region not in the table keeps the code defaults. The output `visitorVoiceUsed` says what a deployment gets. `alerts.bicep` adds `alert-voice-degraded` while the voice is on: more than 10 % of the questions asked by voice in an hour failed or fell back to the real-time words, with at least 10 asked (`voiceAlertPercent`, `voiceAlertMinQuestions`, both `[architect]`; on 27 Oct at 13:24, 1 in 24). It reads the voice step lines in the visitor app log (`ContainerAppConsoleLogs`), which the page writes when its events go to the event store.
<!-- unit 77 END -->

<!-- unit 57 BEGIN -->
**Unit 57 (21 Oct 2026): the Models column in production.** The three apps that call gpt-5.4 hold no role on the Foundry resource any more. The **visitor** identity holds Foundry User on the **visitor project only**; the **agents** and **workbench** identities hold Foundry User on the **staff project**; their model calls go through the gateway. The guide's cache embeddings go through the gateway too (`ECHO_CACHE_EMBED_DIRECT` 0). The gateway's own identity and the publishing sequence (the records' embeddings, outside the projects, never gpt-5.4) keep OpenAI User on the resource. **The staff project's own identity** (system-assigned): Cosmos DB Operator on the event store's account and Data Contributor on the `enterprise_memory` database only; Storage Blob Data Owner on the agents' file account; Search Index Data Contributor and Search Service Contributor on RESEARCH.
<!-- unit 57 END -->

**The event store is append-only by role (24b part G, 21 Oct 2026).** MNAR Ledger Append-Only is the custom role the demo's writers have held since 9 Oct (Z2), defined in `roles.bicep` from the same file, `infra/cosmos-append-only-role.json`: readMetadata, items/create, items/read, executeQuery, readChangeFeed - no replace, upsert, patch or delete. It replaces the built-in Data Contributor for the agents, the Workbench and the publishing sequence, and for the intake job on `events` (`intake.bicep`, unit 46). Their code creates and reads only. The visitor keeps Data Contributor on its own `visitor-events` (it upserts the guide's counters there); the archiver keeps its grants (it rewrites its place in `leases`).
## 4. Scale (from E-27 and the crowd test, M16)
| App | Min | Max | Rule |
|---|---|---|---|
| visitor | 2 | 10 | one replica per 20 concurrent requests. Two replicas, so there is no cold start and a zone can be lost. |
| workbench | 1 | 3 | 30 concurrent requests |
| agents | 1 | 1 | **One replica by design:** the single writer of its lease (ADR-005). |
| publishing (Flex) | 0 | 40 | instances |
The gateway's token caps (unit 24b part J, as measured 21 Oct): 150,000 tokens a minute for the visitor guide's key, about 101 questions a minute at the measured 1,480 tokens a question; 50,000 for every other key together; nothing kept for direct calls (Folio counted once, in the staff share). Together they are the gpt-5.4 deployment's own 200,000.

**Sizes you can change (unit 34 v4).** Every size is a parameter. prod.bicepparam states today's value, so a change is one line.
| Service | Parameter | Today | Allowed |
|---|---|---|---|
| Cosmos DB throughput | `cosmosMaxThroughput` | 4,000 RU/s (autoscale; Azure scales between a tenth of it and the maximum) | 1,000 or more, in steps of 1,000 |
| Cosmos DB backup window | `cosmosBackupTier` | `Continuous30Days` | `Continuous30Days`, `Continuous7Days` (no backup-storage charge; a restore is always charged) |
| Cosmos DB read copy | `cosmosReadCopy`, `cosmosReadRegion` | off | section 9 |
| API gateway | `gatewayUnits`, `gatewayVisitorTokensPerMinute`, `gatewayStaffTokensPerMinute`, `gatewayDirectTokensPerMinute`, `gatewayModelDeployment` | 1 unit; 150,000 tokens a minute for the visitor key, 50,000 for every other key together, 0 kept for direct calls (Folio counted once, in the staff share), within gpt-5.4's 200,000 (unit 24b; part J: as measured 21 Oct) | 1 unit or more; the caps at least 1,000 each, and the three together at most the deployment's capacity (the gateway module stops the deployment otherwise) |
| Foundry's AI Gateway (unit 57) | `aiGatewayVisitorTokensPerMinute`, `aiGatewayStaffTokensPerMinute` | 150,000 for the visitor project, 50,000 for the staff project (the 21 Oct measurement), typed in the portal after the deployment (output `aiGatewayLimits`) | at least 1,000 each; with the AI Gateway in force, the two together with the direct allowance at most the deployment's capacity (the same check stops the deployment otherwise) |
| Answer cache | `redisSku` | `Balanced_B1` | any Azure Managed Redis SKU offered in the region |
| AI Search | `search` object: `sku`, `publicReplicas`, `researchReplicas`, `partitions` | standard, 2, 2, 1 | partitions 1 or more |
| Apps | `scale` object: min, max, concurrency, cpu, memory per app | the table above | |
| Publishing sequence | `scale.functions`: `maxInstances`, `instanceMemoryMB` | 40, 2,048 MB | memory 512, 2,048 or 4,096 MB |
| Storage | `storageRetentionDays` | 30 days of soft delete and change feed; restore 29 | 2 to 365 |
| Logs | `logRetentionDays` | 30 days | |
| Event archive (unit 43) | `eventArchive`, `archiveRetentionDays`, `archiveLockPolicy`, `archiveLagAlertSeconds` | on (prod.bicepparam), 365 days, unlocked, 900 s | retention 1 to 146,000 days; the lock is IRREVERSIBLE |
| Delete locks | `deleteLocks` | on | |
| Event store delete alert (24b) | `eventStoreDeleteAlert` | on | |
| Models | `modelDeployments` (capacity per model), `modelDeploymentType` | prod.bicepparam | section 9 |
**Fixed on purpose: the production floor the tests check.** Keys off, private access, the Premium registry, Front Door Premium with the WAF in Prevention mode, Key Vault purge protection, continuous backup, zone redundancy where the region has zones, and one write region (the event ledger has one writer). Session consistency is fixed too: staff see their own changes at once. The Functions host's storage keeps its 7-day soft delete; it holds only the deployment package and the queues.
## 5. After a real deployment (the museum's runbook, not the demo)
1. **Phase 1:** `MUSEUM_DEPLOY_APPS=false`. This deploys the platform. CI then pushes the three images to the registry.
2. **Phase 2:** `MUSEUM_DEPLOY_APPS=true`, with the image tags.
3. **Workbench sign-in.**
   - Run `entra-app.ps1 -WorkbenchHost <host> -Apply`. `<host>` is the `workbenchHost` output: the Workbench's private name (21 Oct 2026). Run it again if a later deployment changes that name.
   - Put a client secret in Key Vault as `workbench-client-secret`.
   - Put a random 64-byte `workbench-session-secret` and an `echo-hash-salt` in Key Vault.
   - Run these from a machine inside the VNet: Key Vault has no public access.
4. **People and MFA.** Assign people to the app roles. Create the Conditional Access policy requiring MFA for the "MNAR Workbench (production)" app. Both are the museum's identity team's steps.
5. **Front Door's private link.** Approve its one connection on the Container Apps environment (the visitor page; staff never come through Front Door):
   - list them with `az network private-endpoint-connection list --id <environment id>`;
   - approve it with `az network private-endpoint-connection approve --id <connection id>`.
6. **Front Door's id.** Put the `frontDoorId` output into `MUSEUM_FRONTDOOR_ID` and deploy once more, so the visitor page accepts only Front Door's traffic.
7. **The research-sources gateway route.** Run `infra/add-source-facade.ps1` against the production gateway. It is a security step (unit 14), so it is part of the deployment.
8. **Custom domain:** add the TXT validation record the visitor page's Front Door custom domain asks for.
9. **The model steps (unit 52, 21 Oct 2026; unit 53 adds its own).** Each is a parameter, off by default, so a deployment reads by the rules alone until the museum has measured the step. `traceModel` (TRACE_MODEL on the agent host): Trace reads the provenance texts with a model, through the gateway's staff key (52b: no Foundry agent). No new resource: the model deployment and the gateway are the ones above. Turn a step on with the parameter, or with `infra/assistant-switches.ps1 -Set TRACE_MODEL=on` on a running host.
10. **Staff reach the Workbench from the museum's network (21 Oct 2026).** Staff never come through Front Door: it is outside the EU Data Boundary (ADR-007; the GDPR data map, section 6).
    - **The connection (the platform team's; a stated assumption, not built here):** the solution VNet is connected to the landing zone's hub (a peering, or Azure Virtual Network Manager), where the museum's VPN or ExpressRoute arrives.
    - **The name:** the `workbenchHost` output resolves to the environment's private address through the private DNS zone `staffdns.bicep` creates. Set `MUSEUM_HUB_VNET_ID` to the hub's VNet and the zone is linked there too (`hubVnetId`), or have the platform team forward the `workbenchPrivateZone` output from its resolver.
    - **Check from a staff machine on the museum's network:** `nslookup <workbenchHost>` returns a private address, and `https://<workbenchHost>` asks for the Entra sign-in. From outside the museum's network the name does not resolve.

<!-- unit 57 BEGIN -->
11. **Foundry's AI Gateway and the agents (unit 57, 21 Oct 2026).** A post-deployment step: Microsoft Learn documents it in the Foundry portal only, with no Bicep, ARM or CLI step ("Configure AI Gateway in your Foundry resources"; "Enforce token limits for models").
    - **Enable it.** In the Foundry portal (the new Foundry): **Manage > AI Gateway > Add AI Gateway**; select this deployment's Foundry resource; **Use existing APIM** and pick this deployment's API Management (Standard v2, the same tenant and subscription; privately reachable through its private endpoint, which Learn requires while the Foundry resource has no public access). It takes API Management Service Contributor (or Owner) on the instance, and Foundry Account Owner or Foundry Owner on the resource.
    - **Add the two projects.** The deployment created them before the gateway, so each is added by hand: select the gateway, then **Add project to gateway** for the visitor project and the staff project (the `aiGatewayLimits` output names them); the Gateway status column turns Enabled.
    - **Set the limits.** **Token management > + Set limit**, per project and deployment (gpt-5.4), with the `aiGatewayLimits` output's figures: 150,000 tokens a minute for the visitor project, 50,000 for the staff project. Over the limit a caller gets 429; over a quota, 403.
    - **Point the apps at their project's gateway.** Copy each project's gateway URL and key from the portal into `MUSEUM_AIGW_VISITOR_URL`, `MUSEUM_AIGW_STAFF_URL`, `MUSEUM_AIGW_VISITOR_KEY` and `MUSEUM_AIGW_STAFF_KEY`, and deploy again (`aiGatewayUrls`, `aiGatewayKeys`). The apps then call their project's gateway (`APIM_MODELS_URL`, the project's key in Key Vault's `apim-visitor-key` and `apim-agents-key`), the agents' connection `models-gateway` targets the staff project's gateway, and the per-key subscriptions are suspended. Empty the four values and deploy again to return every caller to its key and its cap.
    - **Register the agents in the staff project** (the dev box, once per version): `.\infra\register-agents.ps1 -Assistant Folio -Register -ProjectEndpoint <foundryProjectEndpoints.staff> -ModelConnection models-gateway`, then the same for Trace and Maquette. Each agent's model is then `models-gateway/gpt-5.4`.
    - **Read-only checks.** A test call in each project makes API Management's Requests metric rise, and `ApiManagementGatewayLogs` shows the AI Gateway's API. No API of the gateway has a diagnostic of its own that logs headers, bodies or the client IP: list them with `az rest --method get --url <gateway id>/apis/<api>/diagnostics?api-version=2024-05-01`; this template's All APIs rule otherwise applies. [to confirm] Whether the agents' calls through the connection count against the staff project's limit: the gateway's logs of the first run show which API carried them, and no document says so before then.
<!-- unit 57 END -->
## 6. Names (CAF) - the demo's actual name and the template's
| Service | Demo (actual, `rg-museum-demo`) | Template (`env` = prod; `{code}` = the region's short code, `{dr}` = the recovery region's, both from regions.json) |
|---|---|---|
| Resource group | rg-museum-demo | rg-museum-prod-{code}-001 |
| Foundry | aif-museum-demo | aif-museum-prod-{code} (projects proj-museum-visitor-prod and proj-museum-staff-prod - unit 57; the demo has one project, proj-museum-demo) |
| Agents' files | - (the demo's agent uses Foundry's own storage) | stagmuseumprod{code} |
| Event store | cosmos-museum-demo-frc | cosmos-museum-prod-{code} |
| Images storage | stmuseumdemo002 | stmuseumprod{code}001 |
| Functions storage | stfuncmuseumfrc | stfuncmuseumprod{code} |
| Recovery copy | stmuseumbkpsdc (Sweden Central, decision 9j; one export taken by hand on 19 Oct) | stbkpmuseumprod{dr} (the recovery region), with the event archive |
| Search PUBLIC | srch-museum-public-frc | srch-museum-public-prod-{code} |
| Search RESEARCH | srch-museum-researcher-frc | srch-museum-research-prod-{code} |
| Key Vault | kv-museum-demo-frc | kv-museum-prod-{code} |
| Log Analytics | log-museum-demo-frc | log-museum-prod-{code} |
| Application Insights | appi-museum-demo-frc | appi-museum-prod-{code} |
| Container Apps environment | cae-museum-demo-frc | cae-museum-prod-{code} |
| Apps | ca-workbench / ca-agents / ca-visitor -museum-demo-frc | ca-workbench / ca-agents / ca-visitor -museum-prod-{code} |
| Publishing sequence | func-saga-museum-demo-frc | func-saga-museum-prod-{code} (plan asp-func-museum-prod-{code}) |
| Gateway | apim2-museum-demo-frc | apim-museum-prod-{code} |
| Registry | ca34282e1a3facr | crmuseumprod{code} |
| Content Safety | cs-museum-demo-frc | cs-museum-prod-{code} |
| Answer cache | amr-museum-demo-frc | amr-museum-prod-{code} |
| Front Door | afd-museum-demo-frc, WAF wafmuseumdemo | afd-museum-prod, WAF wafmuseumprod |
| Identities | id-agents / id-visitor / id-saga -museum-demo-frc | the same names with `prod`, plus id-workbench-museum-prod-{code} |
| VNet | vnet-museum-demo-frc (10.60.0.0/22) | vnet-museum-prod-{code} (10.70.0.0/22) |
**Tags (policy-enforced):** `env`, `owner`, `costcentre`, `workload`.
## 7. What the templates still do not change (target-state gaps that are code, not infrastructure)
- **The publishing sequence and its projection** share one identity and one Functions app. Splitting them (the projection as a Data Reader) is a code change.
- **The publishing trigger** is the 30-second timer. The Cosmos DB change feed is designed (ADR-004), not built.
- **Folio's model calls** go from Foundry Agent Service to the deployment directly, not through the gateway (environment.md section 5). *Unit 57: in these templates (production), Folio, Trace and Maquette are registered with the model `models-gateway/gpt-5.4`, so their calls go through API Management; the demo keeps the direct route.*
- **Groundedness:** `CONTENT_SAFETY_GROUNDEDNESS=0`, as decided on 13 Oct: the service did not flag an invented answer, and the guide's own grounding check stays the gate.
## 8. API versions - brought up to date on 19 Oct 2026 (unit 34 v3)
**The rule.** For each type, the newest GA (not preview) version that is at least six months old, from the Bicep linter's list of current versions (`use-recent-api-versions`, from the dev box's build on 19 Oct 2026). A very new version can reach some regions late, hence the six months. Where every current version is newer, the newest GA version is used. The dev box's `az bicep build` checks every property against these versions; the what-if confirms them against Azure.
| Version | Types |
|---|---|
| `2026-07-01` | Microsoft.Security/pricings (the only current version) |
| `2026-06-01` | Microsoft.Consumption/budgets (the only current version) |
| `2026-04-01` | Microsoft.Storage (accounts, blob services, containers, the archive's immutability policy); Microsoft.Network/FrontDoorWebApplicationFirewallPolicies |
| `2026-03-15` | Microsoft.DocumentDB (account, database, containers, data-role definitions and assignments) |
| `2026-03-01` | Microsoft.OperationalInsights/workspaces; Microsoft.Insights/scheduledQueryRules (the only current version) |
| `2026-02-01` | Microsoft.KeyVault (vaults, secrets) |
| `2026-01-01` | Microsoft.Network (security groups, VNet, private endpoints, DNS zone groups); Microsoft.Insights/metricAlerts (the only current version) |
| `2025-12-01` | Microsoft.Cdn (the Front Door profile, endpoint, origin group, origin, custom domains, route, security policy) |
| `2025-11-01` | Microsoft.ContainerRegistry/registries; Microsoft.Authorization/policyAssignments |
| `2025-07-01` | Microsoft.Cache/redisEnterprise and children (publicNetworkAccess is required from this version) |
| `2025-06-01` | Microsoft.CognitiveServices (accounts, projects, deployments); Microsoft.Security/defenderForStorageSettings (unit 48: the newest GA version on Microsoft Learn's list, 20 Oct 2026; the dev box's build confirms the linter's view) |
| `2025-05-01` | Microsoft.Search/searchServices (the only current GA version) |
| `2025-04-01` | Microsoft.Resources/resourceGroups |
| `2025-03-01` | Microsoft.Web (serverfarms, sites) |
| `2025-01-01` | Microsoft.App (environment, apps, authConfigs) |
| `2024-11-30` | Microsoft.ManagedIdentity/userAssignedIdentities |
| `2024-06-01` | Microsoft.Network/privateDnsZones, virtualNetworkLinks, and (21 Oct 2026) Microsoft.Network/privateDnsZones/A - the Workbench's private name |
| `2024-05-01` | Microsoft.ApiManagement/service and children (the newest GA version) |
| `2023-08-01`, `2020-05-01` | Microsoft.Resources/deploymentScripts (the archive's one-time lock), Microsoft.Authorization/locks (unit 43): each the newest version on Microsoft Learn's list of all versions, 20 Oct 2026 |
| `2023-01-01`, `2022-06-15`, `2022-04-01`, `2020-02-02` | Microsoft.Insights/actionGroups, Microsoft.Insights/webtests, Microsoft.Authorization/roleAssignments, Microsoft.Insights/components: each the newest GA version, so the linter accepts it |
| `2021-05-01-preview` | Microsoft.Insights/diagnosticSettings. This is the newest version, and category groups (`allLogs`) need it. The linter's alternative, 2016-09-01, is older and cannot set them, so each of the 15 carries `#disable-next-line use-recent-api-versions` (unit 48 added the documents account's; unit 57 the agents' file account's, 16 in all). The offline test allows that exception on this type only. |
| `2025-06-01` (unit 57) | Microsoft.CognitiveServices/accounts/capabilityHosts and accounts/projects/capabilityHosts (Microsoft Learn's reference for 2025-06-01, read 21 Oct 2026); Microsoft.ApiManagement/service/diagnostics at `2024-05-01`, with the other API Management types |
| `2025-04-01-preview` (unit 57) | Microsoft.CognitiveServices/accounts/projects/connections - the one preview version besides diagnostic settings, and not chosen by the rule above: the GA versions read on Microsoft Learn (2025-06-01, 2025-09-01) list no `ApiManagement` category, and Microsoft's Foundry samples create the ApiManagement, CosmosDb, AzureStorageAccount and CognitiveSearch connections with this version. [to confirm] The dev box's `az bicep build` and what-if: the linter may warn on it; no exception line is added. |
## 9. Deploy in another region
The templates deploy in any Azure region (unit 34, 19 Oct 2026). France Central is only the default: the presentation scenario's region. One file holds the region facts, `regions.json`, read by `main.bicep`, `whatif-prod.ps1` and the tests; every row names the Microsoft Learn pages it rests on (title, last-updated date, date read).

**What follows from `location`** (override any of it in prod.bicepparam):
| Value | Default | Override |
|---|---|---|
| Short code in every name | regions.json (`frc` for France Central) | `param regionCode = '<2-5 letters or digits>'` |
| Recovery region (the backup copy; the read copy) | the recommended partner in regions.json | `param drLocation = '<region>'`, and `drRegionCode` if it is not in the table |
| Regions Azure Policy allows | the regions used, plus `global` | `param allowedLocations = [ ... ]` |
| Zone redundancy, storage redundancy | regions.json: zones; GZRS needs an Azure pair | correct the table (with its source) |
| Availability-test probes | regions.json, by residency area | `param availabilityTestLocations = [ ... ]` |
| Model deployment type | `DataZoneStandard` | `param modelDeploymentType = 'GlobalStandard'` or `'Standard'` |
| Cosmos DB read copy | off | `param cosmosReadCopy = true`; `cosmosReadRegion` picks another region |
| Languages | `fr` (staff interface), `fr` (records) | `param uiLanguage`, `param recordsLanguage` |
**The partner rule** (regions.json, "rule"): the region's Azure pair when the pair is open to every customer, has availability zones and sits in the same residency area; otherwise the nearest region of the table that is open, has zones and sits in the same area. France Central keeps Sweden Central (ADR-007, decision 9j): its pair, France South, is a restricted region. West Europe is nearer, but decision 9j stands.

**Then run the pre-flight** (read-only): `powershell -ExecutionPolicy Bypass -File whatif-prod.ps1 -PreflightOnly`. One line per item, OK or MISSING with what to change: Flex Consumption, API Management v2, Container Apps workload profiles, AI Search, each model with the deployment type, availability zones in both regions, the recovery region's residency area, the read copy, the images' storage.

**Three examples**

1. **France Central, the default.** prod.bicepparam sets no region. Names end `-prod-frc`; the recovery copy is in Sweden Central (`sdc`); policy allows francecentral, swedencentral and global; models on Data Zone Standard (processed in the EU data zone); read copy off.
2. **Another EU region: Germany West Central.** One line: `param location = 'germanywestcentral'`. Names end `-prod-gwc`; the recovery region is West Europe, because the pair, Germany North, is restricted; the EU probes; Data Zone Standard still keeps model processing in the EU. Residency does not change: every region used is in the EU.
3. **Outside the EU: East US 2.** `param location = 'eastus2'`. Names end `-prod-eus2`; the recovery region is Central US, the pair; the US probes; Data Zone Standard now means the US data zone. The museum's residency rule decides whether that is allowed. For a European museum's personal data it is not (ADR-007), so it stays in the EU. A region not in the table (Brazil South, say) also needs `regionCode`, `drLocation`, `drRegionCode` when the recovery region is not in the table either, and `availabilityTestLocations`; whatif-prod.ps1 stops and names the one missing.

**Residency and cost notes**

- The recovery region and the read copy hold the same personal data as the primary region: keep them in the same residency area. The pre-flight checks it.
- Data Zone Standard processes prompts and responses only inside the data zone (EU, US or APAC); Global Standard may process them in any Azure region; Standard keeps them in the resource's geography (Learn, "Deployment types for Microsoft Foundry Models", 12 Aug 2026).
- Each extra Cosmos DB region bills the provisioned throughput and the storage again (Learn, "Optimize multi-region cost in Azure Cosmos DB", 27 Apr 2026). The read copy roughly doubles the Cosmos DB line; `infra/price-check.ps1` counts it twice when prod.bicepparam sets `cosmosReadCopy = true`.

<!-- unit 57 BEGIN -->
## 10. Every model call through Foundry's AI Gateway - the production design
**Production only.** In production every assistant that reasons with tools runs as a Foundry agent (Folio, Trace, Maquette), every model call passes through Foundry's AI Gateway (this deployment's API Management), and there are two Foundry projects, `visitor` and `staff`, each with its own token limit. The demo keeps today's split (ADR-005, amendment of 21 Oct 2026). Every switch below is off or empty in the demo.

**What the templates declare.** The two projects and each identity's role on its own project (section 3); the Agent Service's standard setup for the staff project and the agents' gateway connection (`agentservice.bicep`); API Management's inbound private endpoint (`gatewayPrivateEndpoint`, on) and its DNS zone `privatelink.azure-api.net`; the logging rule on every API; the parameters `aiGatewayVisitorTokensPerMinute` (150,000), `aiGatewayStaffTokensPerMinute` (50,000), `aiGatewayUrls`, `aiGatewayKeys` (secure), `agentNames` (Folio, Trace, Maquette), `agentDeleteConversations` (on); the outputs `aiGatewayLimits`, `foundryProjectEndpoints` and `agentModelConnection`. **What they do not declare:** the AI Gateway's association with the Foundry resource and the projects' limits - a portal step (section 5, step 11).

**Which limit applies when.**
| Caller | Before the portal step (or with `aiGatewayUrls` empty) | With the AI Gateway in force |
|---|---|---|
| The guide (visitor page) | the visitor key's cap (`gatewayVisitorTokensPerMinute`) | the **visitor project's** limit (150,000): direct calls through its gateway URL and key |
| Loupe's judge, and the agent host's and Workbench's own model calls (fallbacks, Maquette's embeddings) | the staff key's shared cap (`gatewayStaffTokensPerMinute`) | the **staff project's** limit (50,000) |
| Folio, Trace, Maquette as agents (model `models-gateway/gpt-5.4`) | the connection to the `models` API with the staff key: the staff key's cap | the connection to the staff project's gateway URL and key [to confirm: whether the project's limit counts these calls] |
| Anyone else | a key and its cap | no key works: the per-key subscriptions are suspended |
| Direct calls by identity (the apps' fallback) | still counted as `gatewayDirectTokensPerMinute`; in practice refused: since unit 57 none of the apps that call gpt-5.4 holds a role on the Foundry resource itself (section 3), only on its project | refused; the allowance must be 0 for the check to pass |
**The one capacity check** (unit 24b's, extended; `main.bicep`). Every allowance a caller can reach on gpt-5.4 is summed into the gateway module's headroom, which takes `@minValue(0)`: before the AI Gateway, the two keys' caps and the direct allowance; with it, the two projects' limits and the direct allowance. With the measured split, 150,000 + 50,000 is all of gpt-5.4's 200,000, so the direct allowance must be 0 (24b's measured split; prod.bicepparam keeps 24b's value until unit 24b part J lands) and no key can stay open beside the projects: 150,000 + 50,000 + 1,000 would exceed 200,000. More quota, or smaller project limits, would leave room for one.

**Why the guide and Loupe's judge are not agents.** The guide keeps no visitor's question - only a salted hash today - and a hosted agent would store every question as a conversation in the agent state; its time budget (26 s under Front Door's 30 s, a p95 target of a few seconds) gains nothing from an agent's extra conversation and run. Loupe's judge is one judgement call with no tools. Both make direct calls through the AI Gateway in their projects: configuration, plus one small code switch, `APIM_MODELS_URL`, because the code built `{APIM_GATEWAY_URL}/models` and the project gateway URL's shape is not documented (it is taken whole from the portal).

**GDPR.** The agents' threads, messages, files, definitions and run state stay in the museum's own Cosmos DB account, storage account and RESEARCH search service, in the deployment's region (the standard setup). The agent host and the Workbench delete each run's conversation when the run ends (`AGENT_DELETE_CONVERSATIONS`, on). API Management is a regional service: Azure states that it keeps customer data inside the chosen Geo without authorization (copies between regions inside the Geo are possible). "In the region" is [to confirm]; "in the Geo" is the documented claim.

**[to confirm] before any document says it** (each in the first run's STEPS):
- whether the AI Gateway's per-project limit counts the agents' calls that arrive through the `models-gateway` connection;
- the project gateway URL's shape and the header its key travels in (the code takes the URL whole and sends the key as `api-key`);
- whether, with network injection, the service creates the account's capability host itself (Microsoft's private-network sample declares only the project's);
- the agent subnet's size: /25 here, the /22's free space; Microsoft's sample recommends /24;
- the throughput the Agent Service provisions for `enterprise_memory` in the event store's account;
- whether the AI Gateway also checks the caller's role on its project, beside the key;
- that the AI Gateway creates no diagnostic of its own that logs headers, bodies or the client IP;
- what Agent Service keeps after a conversation is deleted, and that the project's client takes the deletes (a refused delete is one log line, never a failed run);
- the wire form of Maquette's agent call (the Workbench's standard-library route), on its first run.
<!-- unit 57 END -->
