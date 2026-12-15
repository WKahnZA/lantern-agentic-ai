# role-assignments.ps1 - Lantern, D-05 part 2 (v8.2 26 Oct 2026, unit 69: id-visitor gets Cognitive Services Speech User on the
# Foundry resource - the guide's voice; v8.1 9 Oct 2026: every role is RESOLVED against the subscription's role definitions before
# use - by GUID where one is pinned, else by name - and a role that does not exist stops the script with its name instead of failing mid-run;
# the Foundry data-plane role "Azure AI User" was renamed "Foundry User" (same GUID 53ca6127-...), which v8 missed; v8 8 Oct 2026 night: id-agents gets the Foundry data-plane role on the Foundry resource - the
# data-plane role Foundry Agent Service checks when the host runs the REGISTERED cataloguing agent (threads, runs; ADR-005 amendment,
# option B; the model role below stays for the direct call); v7 8 Oct 2026: id-visitor gets Storage Blob Data READER on the images container -
# the visitor page shows a photograph only when the public copy says its rights are clear; v6 4 Oct 2026: id-agents gets Storage Blob Data CONTRIBUTOR on the images
# account - the intake photograph is written by the Workbench/host identity (E-03b, v5.8 note) - and the two visitor-guide resources
# (Translator, Content Safety - E-07) are granted when they exist, skipped with a note when they do not; v5 28 Sept 2026: Cosmos summary iterates the parsed array (v3 printed System.Object[]); v4 23 Sept: id-agents tightened to Reader on RESEARCH - ran clean 28 Sept; v2 ran clean 23 Sept)
# Assigns the least-privilege roles to the three user-assigned managed identities.
# Run on the LAPTOP in PowerShell (management-plane only; nothing here touches the private data endpoints).
# Safe to run twice: existing assignments are reported as "already exists" and skipped.
#   az login --tenant 00000000-0000-0000-0000-000000000000
#   powershell -ExecutionPolicy Bypass -File .\role-assignments.ps1
# The boundary (ADR-003): of the two search services id-visitor reads the PUBLIC one ONLY (Search Index Data READER). It never
# gets a role on the RESEARCH service or on Cosmos DB - nothing in this file grants one, and the boundary check at the end counts
# both. On Storage it READS the images container only (v7 line, assigned 9 Oct by v8.1) - nothing on the account, nothing to
# write. It also gets Cognitive Services OpenAI User on the models and, when the resource exists, Cognitive Services User on
# Content Safety.
# Cosmos DB (Z2, infra/cosmos-append-only.ps1 -Apply): id-agents and id-saga hold the custom role MNAR Ledger
# Append-Only, not Built-in Data Contributor. The Cosmos block below grants Built-in Data Contributor ONLY to an identity with no
# Cosmos assignment at all - any assignment counts - so today it prints "Built-in Data Contributor  already exists" for both (the
# block's label, not the role in place) and grants nothing: it does not undo Z2.
# 15 Oct 2026: comments brought level (the images reader, the append-only ledger role, Translator) - no code changed.
# v3 - v2 fixes: JMESPath queries no longer use parentheses (az.cmd runs through cmd.exe, which breaks on them);
#           results are counted in PowerShell; the reserved PowerShell variable name (process id) is no longer used.

$ErrorActionPreference = "Stop"
$sub = "00000000-0000-0000-0000-000000000000"
$rg  = "rg-museum-demo"
az account set --subscription $sub | Out-Null

# principal (object) ids of the three identities - from docs/environment.md section 4.0
$agents  = "00000000-0000-0000-0000-000000000012"   # id-agents-museum-demo-frc
$visitor = "00000000-0000-0000-0000-000000000015"   # id-visitor-museum-demo-frc
$saga    = "00000000-0000-0000-0000-000000000013"   # id-saga-museum-demo-frc

$base     = "/subscriptions/$sub/resourceGroups/$rg/providers"
$foundry  = "$base/Microsoft.CognitiveServices/accounts/aif-museum-demo"
$research = "$base/Microsoft.Search/searchServices/srch-museum-researcher-frc"
$public   = "$base/Microsoft.Search/searchServices/srch-museum-public-frc"
$storage  = "$base/Microsoft.Storage/storageAccounts/stmuseumdemo002"

function CountOf($jsonText) {
    if ([string]::IsNullOrWhiteSpace($jsonText)) { return 0 }
    $obj = $jsonText | ConvertFrom-Json
    if ($null -eq $obj) { return 0 }
    return @($obj).Count
}

# v8.1: the built-in roles this script relies on, pinned by GUID (display names get renamed; GUIDs do not). Resolve-Role checks the
# subscription's role definitions once per role and returns the GUID - a role that does not exist under either name stops the run.
$RoleIds = @{   # only GUIDs verified against learn.microsoft.com / the Microsoft azure-skills reference on 9 Oct 2026; every other role resolves by name
    "Foundry User" = "53ca6127-db72-4b80-b1b0-d745d6d5456d"   # was "Azure AI User" - renamed; same GUID (Microsoft Foundry RBAC reference)
    "AcrPull"      = "7f951dda-4ed3-4680-a7ca-43fe172d538d"   # Azure built-in roles, Containers
}
$script:ResolvedRoles = @{}
function Resolve-Role($role) {
    if ($script:ResolvedRoles.ContainsKey($role)) { return $script:ResolvedRoles[$role] }
    $id = $RoleIds[$role]
    $found = $null
    if ($id) { $found = az role definition list --name $id --query "[0].roleName" -o tsv 2>$null }
    if (-not $found) { $found = az role definition list --name $role --query "[0].roleName" -o tsv 2>$null; if ($found) { $id = az role definition list --name $role --query "[0].name" -o tsv 2>$null } }
    if (-not $found) {
        Write-Host ("`nROLE NOT FOUND: '{0}' - not in this subscription's role definitions under that name or GUID. Nothing assigned. Check:  az role definition list --query ""[?contains(roleName, 'Foundry')].roleName"" -o tsv" -f $role) -ForegroundColor Red
        exit 1
    }
    if ($found -ne $role) { Write-Host ("role '{0}' is named '{1}' in this tenant - using its GUID" -f $role, $found) -ForegroundColor DarkYellow }
    $script:ResolvedRoles[$role] = $id
    return $id
}

function Grant($principal, $role, $scope, $label) {
    $roleId = Resolve-Role $role
    Write-Host ("{0,-46} {1,-36} {2}" -f $label, $role, ($scope -split '/')[-1]) -NoNewline
    $json = az role assignment list --assignee-object-id $principal --role $roleId --scope $scope --query "[].id" -o json 2>&1 | Out-String
    if ($json -match "ERROR") { Write-Host "  LIST FAILED: $json" -ForegroundColor Red; return }
    if ((CountOf $json) -gt 0) { Write-Host "  already exists" -ForegroundColor DarkGray; return }
    az role assignment create --assignee-object-id $principal --assignee-principal-type ServicePrincipal --role $roleId --scope $scope -o none
    if ($LASTEXITCODE -ne 0) { Write-Host "  CREATE FAILED (see message above)" -ForegroundColor Red; return }
    Write-Host "  assigned" -ForegroundColor Green
}

Write-Host "`n== Azure RBAC (management plane) =="
# agents: models + the Foundry Agent Service role + research index (READ since v4) + images (read; write since v6)
Grant $agents  "Cognitive Services OpenAI User"      $foundry  "id-agents  -> Foundry models"
# v8 (8 Oct night): the registered agent runs under the same identity - Agent Service checks the Foundry User data actions on the resource
# (v8.1: the role was "Azure AI User" until its rename; pinned by GUID in $RoleIds so the name no longer matters).
Grant $agents  "Foundry User"                        $foundry  "id-agents  -> Foundry Agent Service (the registered cataloguing agent)"
# v4 (23 Sept evening): the agent host READS the research index; only id-saga writes indexes (ADR-007 amendment, item 3).
Write-Host "tighten: removing the Contributor role v2 granted id-agents on RESEARCH (no-op if absent)"
$hadContrib = CountOf (az role assignment list --assignee-object-id $agents --role "Search Index Data Contributor" --scope $research --query "[].id" -o json | Out-String)
if ($hadContrib -gt 0) { az role assignment delete --assignee-object-id $agents --role "Search Index Data Contributor" --scope $research -o none } else { Write-Host "  (none to remove)" -ForegroundColor DarkGray }
Grant $agents  "Search Index Data Reader"            $research "id-agents  -> RESEARCH index (read only)"
# v6 (4 Oct): the Workbench attaches a photograph at intake and Folio reads it (E-03b) - the identity needs to WRITE blobs too.
# Contributor includes Reader; the Reader assignment from v2 is left in place (harmless, and removing it is not worth a failure).
Grant $agents  "Storage Blob Data Reader"            $storage  "id-agents  -> Storage (images, read)"
Grant $agents  "Storage Blob Data Contributor"       $storage  "id-agents  -> Storage (images, write - intake photos)"
# saga: models (embeddings), BOTH indexes (it is the only writer of PUBLIC)
Grant $saga    "Cognitive Services OpenAI User"      $foundry  "id-saga    -> Foundry models"
Grant $saga    "Search Index Data Contributor"       $research "id-saga    -> RESEARCH index"
Grant $saga    "Search Index Data Contributor"       $public   "id-saga    -> PUBLIC index (only writer)"
# visitor: models + PUBLIC read only + the images container READ (v7, 8 Oct 2026: the visitor page shows a work's photograph only when
# the public copy says its rights are clear - the container is the museum's own, the public copy is the gate). NOTHING on research or cosmos.
Grant $visitor "Cognitive Services OpenAI User"      $foundry  "id-visitor -> Foundry models"
Grant $visitor "Search Index Data Reader"            $public   "id-visitor -> PUBLIC index (read only)"
Grant $visitor "Storage Blob Data Reader"            "$storage/blobServices/default/containers/images"  "id-visitor -> Storage images container (read; v7)"
# v8.2 (26 Oct 2026, unit 69): the guide's voice - the visitor page turns the visitor's spoken question into words and reads the guide's
# answer aloud with Azure Speech on the same Foundry resource, with its own identity (no key; the browser never gets a token). Speech
# User allows the Speech data actions only. Then: infra\visitor-voice.ps1 -State on.
Grant $visitor "Cognitive Services Speech User"      $foundry  "id-visitor -> Foundry Speech (the guide's voice; v8.2)"

# v6 (4 Oct, E-07): the visitor guide's two companion resources. Created by Alex in the portal or with az (see docs/environment.md
# section 3, E-07 row); until they exist this block prints "not found yet" and moves on - rerun the script after creating them.
# Content Safety exists since 12 Oct. Translator is opt-in (create-echo-resources.ps1 -WithTranslator) and the guide translates
# with the model (ADR-009), so while trsl-museum-demo-frc does not exist its "not found yet" line is expected - nothing to create.
$translator = "$base/Microsoft.CognitiveServices/accounts/trsl-museum-demo-frc"
$safety     = "$base/Microsoft.CognitiveServices/accounts/cs-museum-demo-frc"
foreach ($res in @(@($translator, "Translator", "Cognitive Services User"), @($safety, "Content Safety", "Cognitive Services User"))) {
    $exists = az resource show --ids $res[0] --query name -o tsv
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($exists)) { Write-Host ("{0,-46} not found yet - create it, then rerun" -f ("id-visitor -> " + $res[1])) -ForegroundColor DarkYellow; continue }
    Grant $visitor $res[2] $res[0] ("id-visitor -> " + $res[1])
    Grant $agents  $res[2] $res[0] ("id-agents  -> " + $res[1] + " (content check at intake, E-20)")
}

Write-Host "`n== Cosmos DB data plane (Built-in Data Contributor = 00000000-0000-0000-0000-000000000002) =="
$cosmosAll = az cosmosdb sql role assignment list -g $rg -a cosmos-museum-demo-frc -o json 2>&1 | Out-String
if ($cosmosAll -match "ERROR") { Write-Host "Cosmos role list failed: $cosmosAll" -ForegroundColor Red; $cosmosRows = @() }
else { $cosmosRows = @($cosmosAll | ConvertFrom-Json) }
foreach ($pair in @(@("id-agents", $agents), @("id-saga", $saga))) {
    $name = $pair[0]; $principalId = $pair[1]
    Write-Host ("{0,-46} {1}" -f "$name -> cosmos-museum-demo-frc", "Built-in Data Contributor") -NoNewline
    $have = @($cosmosRows | Where-Object { $_.principalId -eq $principalId }).Count
    if ($have -gt 0) { Write-Host "  already exists" -ForegroundColor DarkGray; continue }
    az cosmosdb sql role assignment create -g $rg -a cosmos-museum-demo-frc --role-definition-id 00000000-0000-0000-0000-000000000002 --principal-id $principalId --scope "/" -o none
    if ($LASTEXITCODE -ne 0) { Write-Host "  CREATE FAILED (see message above)" -ForegroundColor Red; continue }
    Write-Host "  assigned" -ForegroundColor Green
}

Write-Host "`n== Boundary check: the visitor identity must have NO role on the research service or Cosmos DB =="
$leakResearch = CountOf (az role assignment list --assignee-object-id $visitor --scope $research --query "[].id" -o json | Out-String)
$leakCosmos   = @($cosmosRows | Where-Object { $_.principalId -eq $visitor }).Count
if ($leakResearch -eq 0 -and $leakCosmos -eq 0) { Write-Host "CHECK visitor boundary: OK (0 roles on RESEARCH, 0 on Cosmos DB)" -ForegroundColor Green }
else { Write-Host "CHECK visitor boundary: FAILED - research=$leakResearch cosmos=$leakCosmos" -ForegroundColor Red }

Write-Host "`n== Summary of every assignment on the three identities =="
foreach ($pair in @(@("id-agents", $agents), @("id-visitor", $visitor), @("id-saga", $saga))) {
    $name = $pair[0]; $principalId = $pair[1]
    Write-Host "-- $name"
    az role assignment list --assignee-object-id $principalId --all --query "[].{role:roleDefinitionName, scope:scope}" -o table | ForEach-Object { $_ -replace "/subscriptions/$sub/resourceGroups/$rg/providers/", "" }
}
Write-Host "-- Cosmos DB data-plane assignments (re-listed after creation)"
$cosmosAfter = az cosmosdb sql role assignment list -g $rg -a cosmos-museum-demo-frc -o json 2>&1 | Out-String
if ($cosmosAfter -match "ERROR") { Write-Host "Cosmos role list failed: $cosmosAfter" -ForegroundColor Red }
else {
    $names = @{ $agents = "id-agents"; $saga = "id-saga"; $visitor = "id-visitor" }
    # v5: ConvertFrom-Json returns one array object when piped; iterate the parsed array explicitly
    $parsed = ConvertFrom-Json -InputObject $cosmosAfter
    foreach ($row in @($parsed)) {
        $who = if ($names.ContainsKey($row.principalId)) { $names[$row.principalId] } else { "other (owner or unknown)" }
        "{0}  {1}  {2}" -f $row.principalId, (($row.roleDefinitionId -split '/')[-1]), $who
    }
}
Write-Host "`nDone. Keep this output for docs/environment.md section 4."
