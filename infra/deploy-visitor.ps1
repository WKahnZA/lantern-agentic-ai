# deploy-visitor.ps1 (8 Oct 2026 night: scaling for production - max 5 replicas and an explicit HTTP rule of 20 concurrent requests per
# replica; the always-on minimum stays 1.: the health step calls /health?ask=1 - one real search through the guide's own path a build whose guide froze on its first search passed the plain /health) - v1.3
# Builds the VISITOR GUIDE image (the page + Echo, src/visitor + src/agents/echo_v0.py) in Azure and rolls - or first CREATES -
# the container app ca-visitor-museum-demo-frc with the identity id-visitor (design note visitor-page.md §1):
#   - its own app, external ingress, in the same environment as the Workbench. Since 13 Oct 2026 the public door is Front Door
#     (afd-museum-demo-frc, infra/front-door.ps1): with FRONTDOOR_ID set the app's own address answers /health only (403 otherwise)
#   - id-visitor-museum-demo-frc as the ONLY identity. This script grants it only AcrPull on the registry (first run); its other
#     roles come from role-assignments.ps1 and the resource scripts: Search Index Data Reader on the PUBLIC index (23 Sept),
#     Cognitive Services OpenAI User, Storage Blob Data Reader on the images container ONLY (9 Oct - the page shows a photograph
#     only when the public copy allows it), Cognitive Services User on Content Safety (create-echo-resources.ps1), the answer
#     cache's access policy (answer-cache.ps1, 14 Oct). NOTHING on the register or the research index (ADR-003) - the guide's
#     three events (VisitorQuery, AnswerServed, AnswerRefused) are written as JSON lines to the app's log (Log Analytics), not to
# Cosmos, so no new data role is needed
#   - the model through the gateway with its own subscription "visitor-guide" (created here if missing, rate-limited apart from the
#     staff assistants); the key is kept in Key Vault (apim-visitor-key) for the record and passed to the app as its own secret
#   - settings on the first run: SEARCH_PUBLIC_ENDPOINT, APIM_GATEWAY_URL, APIM_SUBSCRIPTION_KEY (secretref:apim-visitor-key),
#     ECHO_HASH_SALT (random, set once), AZURE_OPENAI_CHAT_DEPLOYMENT_NAME, AZURE_CLIENT_ID (+ VISITOR_STUB=1 with -Stub). Set by
# other scripts and kept by every later run (an update rolls the image and the scale settings, and sets or removes only
#     VISITOR_STUB): CONTENT_SAFETY_ENDPOINT + CONTENT_SAFETY_GROUNDEDNESS (create-echo-resources.ps1 -Apply), FRONTDOOR_ID
#     (front-door.ps1), ECHO_CACHE_ENDPOINT (answer-cache.ps1 -Apply), and since 26 Oct (unit 69) VOICE, SPEECH_ENDPOINT and
#     SPEECH_RESOURCE_ID (visitor-voice.ps1 -State on|off; the role: role-assignments.ps1 v8)
# Safe to run again: build + new revision each time; the create step only runs when the app does not exist.
# First run, from the laptop or the dev box (signed in).\infra\deploy-visitor.ps1
#   -Stub   deploys the page alone (VISITOR_STUB=1: the page renders, the guide says it is not connected) - build-order step 1
# PowerShell 5.1 lessons kept: no 2>$null; the az calls that change something check their exit code (not the VISITOR_STUB set
# or remove at the end of step 2); one thing per line.
# Two printed lines predate later changes (code left as it is): the first run's "created with identity ... no storage" (the
# images reader came on 9 Oct) and the closing "Open https://<app address>/" (since the 13 Oct lock that address answers /health
# only - the page opens through Front Door; front-door.ps1 -Status prints its address). Step 3's check is unaffected (/health).
# 15 Oct 2026: header comments brought level (identity, settings, the Front Door lock) - no code changed.

param([switch]$Stub)
$ErrorActionPreference = "Stop"

$app      = "ca-visitor-museum-demo-frc"
$rg       = "rg-museum-demo"
$sub      = "00000000-0000-0000-0000-000000000000"
$registry = "ca34282e1a3facr"
$image    = "ca-visitor-museum-demo-frc"
$workbench = "ca-workbench-museum-demo-frc"
$identity = "id-visitor-museum-demo-frc"
$apim     = "apim2-museum-demo-frc"
$kv       = "kv-museum-demo-frc"
$repo     = Split-Path $PSScriptRoot -Parent
$dockerfile = Join-Path $repo "src\visitor\Dockerfile"

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }
function Step($desc, [scriptblock]$call) { $r = & $call; if ($LASTEXITCODE -ne 0) { Fail "  Failed: $desc" }; return $r }

Write-Host "== 0. Checks =="
$acct = az account show --query "{name:name, id:id}" -o json | ConvertFrom-Json
if ($acct.id -ne $sub) { Fail "Wrong subscription: $($acct.name). Run: az account set --subscription $sub" }
if (-not (Test-Path $dockerfile)) { Fail "No Dockerfile at $dockerfile - run git pull first" }
if (-not (Test-Path (Join-Path $repo "src\agents\echo_v0.py"))) { Fail "src\agents\echo_v0.py missing - run git pull first" }
Write-Host "  subscription $($acct.name); repository $repo"

Write-Host "== 1. Build the image in Azure (context = the repository root, about 1-2 minutes) =="
$tag = Get-Date -Format "yyyyMMdd-HHmmss"
$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUTF8 = "1"   # 6 Oct: the CLI crashed while SHOWING a build log with characters the console code page (cp1252) cannot print
az acr build --registry $registry --image "${image}:$tag" --file $dockerfile $repo --output none
if ($LASTEXITCODE -ne 0) {
    Write-Host "  the build command ended with an error - checking the build itself (the CLI can fail while showing the log)" -ForegroundColor Yellow
    Start-Sleep -Seconds 5
    $run = az acr task list-runs -r $registry --top 1 --query "[0].{status:status, id:runId}" -o json | ConvertFrom-Json
    if (-not $run -or $run.status -ne "Succeeded") { Fail "  Build $($run.id) status: $($run.status). The log:  az acr task logs -r $registry --run-id $($run.id)" }
    Write-Host "  build $($run.id) succeeded after all"
}
Write-Host "  built ${image}:$tag"

Write-Host "== 2. Does the app exist? =="
$exists = az containerapp list -g $rg --query "[?name=='$app'].name" -o tsv      # an absent app answers with nothing, not with an error (6 Oct: 'show' on a missing app is a terminating error under Stop)
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the container apps in $rg" }
if (-not $exists) {
    Write-Host "  not yet - creating it (first run)"
    $envId  = Step "environment of the Workbench" { az containerapp show -n $workbench -g $rg --query properties.environmentId -o tsv }
    $idRes  = Step "identity $identity" { az identity show -n $identity -g $rg --query id -o tsv }
    $idPid  = Step "identity principal" { az identity show -n $identity -g $rg --query principalId -o tsv }
    $acrId  = Step "registry" { az acr show -n $registry -g $rg --query id -o tsv }
    Write-Host "  AcrPull for $identity on the registry (no change if already granted)"
    az role assignment create --assignee-object-id $idPid --assignee-principal-type ServicePrincipal --role AcrPull --scope $acrId --output none
    if ($LASTEXITCODE -ne 0) { Write-Host "  (AcrPull not granted by this account - if the create below cannot pull, grant it in the portal)" -ForegroundColor Yellow }
    Write-Host "  the gateway subscription 'visitor-guide' (rate-limited apart from the staff assistants)"
    $svc = "https://management.azure.com/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.ApiManagement/service/$apim"
    $subFile = Join-Path $env:TEMP "visitor-sub.json"
    '{"properties":{"displayName":"visitor-guide","scope":"/apis","state":"active"}}' | Set-Content $subFile -Encoding ascii
    Step "APIM subscription" { az rest --method put --url "$svc/subscriptions/visitor-guide?api-version=2022-08-01" --body "@$subFile" --output none }
    $key = Step "APIM key" { az rest --method post --url "$svc/subscriptions/visitor-guide/listSecrets?api-version=2022-08-01" --query primaryKey -o tsv }
    if (-not $key) { Fail "  The visitor-guide key came back empty" }
    az keyvault secret set --vault-name $kv --name apim-visitor-key --value $key --output none
    if ($LASTEXITCODE -ne 0) { Write-Host "  (the key could not be written to Key Vault for the record - the app still gets it below)" -ForegroundColor Yellow }
    $searchPublic = "https://srch-museum-public-frc.search.windows.net"
    $salt = [guid]::NewGuid().ToString("N")
    $clientId = Step "identity client id" { az identity show -n $identity -g $rg --query clientId -o tsv }
    $envVars = @("SEARCH_PUBLIC_ENDPOINT=$searchPublic", "APIM_GATEWAY_URL=https://$apim.azure-api.net", "APIM_SUBSCRIPTION_KEY=secretref:apim-visitor-key",
                 "ECHO_HASH_SALT=$salt", "AZURE_OPENAI_CHAT_DEPLOYMENT_NAME=gpt-5.4", "AZURE_CLIENT_ID=$clientId")
    if ($Stub) { $envVars += "VISITOR_STUB=1" }
    Step "create the app" { az containerapp create -n $app -g $rg --environment $envId --image "$registry.azurecr.io/${image}:$tag" `
        --user-assigned $idRes --registry-server "$registry.azurecr.io" --registry-identity $idRes `
        --ingress external --target-port 8000 --min-replicas 1 --max-replicas 5 --cpu 0.5 --memory 1.0Gi `
        --scale-rule-name http-crowd --scale-rule-type http --scale-rule-http-concurrency 20 `
        --secrets "apim-visitor-key=$key" --env-vars $envVars --output none }
    Write-Host "  created with identity $identity (Search Index Data Reader on the PUBLIC index only - no register, no research index, no storage)."
} else {
    Write-Host "  yes - rolling to the new image"
    # one replica always on - a visitor (or a judge) never waits for a cold start; cost about one small VM-hour a day
    # 8 Oct night: max 5 replicas, a replica per 20 concurrent requests (scaling-and-load.md §2) - a crowd, not a judge, is the sizing case
    Step "update" { az containerapp update -n $app -g $rg --image "$registry.azurecr.io/${image}:$tag" --min-replicas 1 --max-replicas 5 `
        --scale-rule-name http-crowd --scale-rule-type http --scale-rule-http-concurrency 20 --output none }
    if ($Stub) { az containerapp update -n $app -g $rg --set-env-vars VISITOR_STUB=1 --output none } else { az containerapp update -n $app -g $rg --remove-env-vars VISITOR_STUB --output none }
}

Write-Host "== 3. Health =="
$fqdn = Step "fqdn" { az containerapp show -n $app -g $rg --query properties.configuration.ingress.fqdn -o tsv }
$ok = $false
for ($i = 0; $i -lt 8 -and -not $ok; $i++) {
    try { $h = Invoke-RestMethod -Uri "https://$fqdn/health?ask=1" -TimeoutSec 20; Write-Host ("  " + ($h | ConvertTo-Json -Compress)); $ok = $true } catch { Start-Sleep -Seconds 10 }
}
if (-not $ok) { Write-Host "  /health not answering yet: az containerapp logs show -n $app -g $rg --tail 40 --format text" -ForegroundColor Yellow }
Write-Host ""
Write-Host "Open https://$fqdn/   (the visitor page; ?ui=fr for the French chrome; /ask?ref=<inventory> for a label's QR code)"
