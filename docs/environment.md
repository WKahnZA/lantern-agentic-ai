# Environment record

This page names the Azure resources of one Lantern environment. The evaluation tools in `eval` read their names from it (`eval/telemetry_names.py`, `eval/foundry_evals.py`), so keep its tables in this form.

The values below are the sample environment's names, with placeholder identifiers. Put your own names in `lantern.settings.json` and run `python configure.py`: it updates this page with every script and test. Then replace the placeholder identifiers with your subscription's.

| Item | Value |
|---|---|
| Subscription | Your subscription · `00000000-0000-0000-0000-000000000000` |
| Resource group | `rg-museum-demo` |
| Region | France Central |

## Resources

| Resource | Service | Notes |
|---|---|---|
| Compute foundation (`log-museum-demo-frc`, `appi-museum-demo-frc`, `cae-museum-demo-frc`, `func-saga-museum-demo-frc`) | Log Analytics workspace, Application Insights, Container Apps environment, the publishing sequence's Function App | Log Analytics workspace ID `00000000-0000-0000-0000-000000000017` |
| `aif-museum-demo` (Foundry resource) | Microsoft Foundry, with gpt-5.4, gpt-5.4-mini and text-embedding-3-large as Data Zone Standard deployments | Foundry **project** endpoint `https://aif-museum-demo.services.ai.azure.com/api/projects/proj-museum-demo` · model endpoint `https://aif-museum-demo.openai.azure.com/` |
| `cosmos-museum-demo-frc` | Azure Cosmos DB for NoSQL, the event store | Database `museum`; keys off, Entra roles only |
| `stmuseumdemo002` | Azure Storage, the photographs (`images`) | Private endpoint; identity only |
| `srch-museum-researcher-frc` · `srch-museum-public-frc` | Azure AI Search: the research index and the public index | Two services; the guide's identity reaches only the public one |
| `apim2-museum-demo-frc` | Azure API Management, the AI gateway: `https://apim2-museum-demo-frc.azure-api.net` | Keys `workbench-agents` (`apim-subscription-key`, read by the agent host) and `visitor-guide` (`apim-visitor-key`, read by the visitor page) |
| `ca-workbench-museum-demo-frc` | Azure Container Apps, the Workbench | Staff only |
| `ca-visitor-museum-demo-frc` | Azure Container Apps, the visitor page and its guide | Reached through Front Door |
| `ca-agents-museum-demo-frc` | Azure Container Apps, the agent host | One replica |
| `kv-museum-demo-frc` | Azure Key Vault | Azure RBAC; purge protection on |
| `cs-museum-demo-frc` | Azure AI Content Safety, Prompt Shields for the guide | Local auth off |
| `afd-museum-demo-frc` | Azure Front Door, the visitors' edge | Visitors only |
| `vnet-museum-demo-frc` | Virtual network with private endpoints | Scripts that read the event store or storage run from a machine inside it |
