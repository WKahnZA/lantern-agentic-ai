# visitor-voice.ps1 (26 Oct 2026, unit 69): the guide's voice on the visitor page - on or off, in one command.
#   -State on   VOICE=on, and the two Speech settings the page needs: SPEECH_ENDPOINT (the Foundry resource's own address, from its
#               custom subdomain) and SPEECH_RESOURCE_ID (its id - the Entra token's form names it). The page calls Speech with its
#               own identity: run role-assignments.ps1 first (v8: Cognitive Services Speech User for id-visitor on the resource).
# State off VOICE=off - no microphone, no Listen button, the voice routes answer 404. Nothing else.
# Each run makes a new revision (about a minute); the image, the scale and every other setting are kept. Then the page's /health says
# the voice's state ("voice": on, the endpoint's kind, the token's form, the last failure's type).
# PowerShell 5.1 rules kept: no 2>$null; every az call that changes something checks its exit code; one thing per line.
param([Parameter(Mandatory = $true)][ValidateSet("on", "off")][string]$State)
$ErrorActionPreference = "Stop"

$app     = "ca-visitor-museum-demo-frc"
$rg      = "rg-museum-demo"
$sub     = "00000000-0000-0000-0000-000000000000"
$foundry = "aif-museum-demo"

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

Write-Host "== 0. Checks =="
$acct = az account show --query id -o tsv
if ($LASTEXITCODE -ne 0 -or $acct -ne $sub) { Fail "Not signed in to the demo's subscription. Run: az account set --subscription $sub" }

if ($State -eq "on") {
    Write-Host "== 1. The Foundry resource's own address and id =="
    $id = az cognitiveservices account show -n $foundry -g $rg --query id -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $id) { Fail "  $foundry not found in $rg" }
    $subdomain = az cognitiveservices account show -n $foundry -g $rg --query properties.customSubDomainName -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $subdomain) { Fail "  $foundry has no custom subdomain - Speech with an Entra token needs one" }
    $endpoint = "https://" + $subdomain.Trim() + ".cognitiveservices.azure.com"
    Write-Host "  $endpoint"
    Write-Host "== 2. VOICE=on and the Speech settings (a new revision) =="
    az containerapp update -n $app -g $rg --set-env-vars "VOICE=on" "SPEECH_ENDPOINT=$endpoint" "SPEECH_RESOURCE_ID=$id" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  the update failed" }
} else {
    Write-Host "== 1. VOICE=off (a new revision) =="
    az containerapp update -n $app -g $rg --set-env-vars "VOICE=off" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  the update failed" }
}

Write-Host "== 3. What the page says =="
$fqdn = az containerapp show -n $app -g $rg --query properties.configuration.ingress.fqdn -o tsv
if ($LASTEXITCODE -ne 0 -or -not $fqdn) { Fail "  the app's address could not be read" }
$want = ($State -eq "on")
$seen = $null
for ($i = 0; $i -lt 9; $i++) {
    try { $h = Invoke-RestMethod -Uri "https://$fqdn/health" -TimeoutSec 20; $seen = $h.voice } catch { $seen = $null }
    if ($seen -and ([bool]$seen.on -eq $want)) { break }
    Start-Sleep -Seconds 10
}
if ($seen -and ([bool]$seen.on -eq $want)) {
    $last = "none"
    if ($seen.last_failure) { $last = "" + $seen.last_failure.step + " " + $seen.last_failure.kind }
    Write-Host ("  voice: on={0}, endpoint={1}, token form={2}, last failure={3}" -f $seen.on, $seen.endpoint, $seen.auth, $last)
    Write-Host ("VOICE " + $State) -ForegroundColor Green
} else {
    Write-Host "  the new revision is not answering with VOICE=$State yet - run this script again in a minute" -ForegroundColor Yellow
}
