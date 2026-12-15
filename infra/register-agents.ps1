<#
register-agents.ps1 - v4 (21 October 2026, unit 57). Puts an assistant's REGISTERED Foundry agent on its app, and registers it.
v2 (13 October 2026, night) put the cataloguing assistant's agent on the agent host (ADR-005 amendment, option B): Folio's proposals
run through the agent "Folio" in the proj-museum-demo project - Responses API + agent_reference BY NAME (folio_agent.py v0.3+); the four
tools still run inside the host - and fall back to the direct call whenever that route fails (one log line each time; never a dead demo).
Run from the REPO folder (laptop) or <repo> (dev box), signed in with az. It changes the app's settings only (no switch,
or -Remove), or registers the agent (-Register) - nothing else, ever.

  .\infra\register-agents.ps1             role check, then FOLIO_AGENT_NAME=Folio and FOUNDRY_PROJECT_ENDPOINT on
                                          ca-agents-museum-demo-frc (a new revision, same image; --set-env-vars adds
                                          or updates these two names only - every other setting stays as it is)
  .\infra\register-agents.ps1 -Status     what the app carries today (the three names, image, latest revision)
  .\infra\register-agents.ps1 -CheckRole  read-only: does the app's identity hold the Foundry role that runs agents?
  .\infra\register-agents.ps1 -Runtime    read-only: the host log - its start-up line and the latest proposal's
                                          runtime (want "runtime foundry-agent:Folio"; printed by host.py v0.7.3+)
  .\infra\register-agents.ps1 -Remove     takes the settings off: the app goes back to its model route (the agent
                                          stays in the project; python src\agents\folio_agent.py --remove deletes it)

Needs first: (1) the agent registered (-Register below, or python src\agents\folio_agent.py --register on the dev box; Folio done
13 Oct: "agent version created: Folio version=1"); (2) the host image with azure-ai-projects (src\agents\requirements-host.txt,
13 Oct) - .\infra\deploy-host.ps1; (3) id-agents holding "Foundry User" on aif-museum-demo. Microsoft Learn,
"Role-based access control for Microsoft Foundry" (updated 16 Sept 2026): the Foundry roles were renamed - "Foundry
User" was "Azure AI User"; the role id and its permissions are unchanged. The role is resolved here BY NAME in this
tenant at run time (the current name first, then the former one); when the identity does not hold it, the script prints
the one command that grants it and changes nothing. Without (2) or (3) nothing breaks: each run says why in one
log line and the next route answers.

v2 (13 Oct): v1 (8 Oct) set FOLIO_AGENT_ID from data\curated\folio-agent.json - the framework's older by-id route,
which this framework build no longer offers. 2.x agents are named and versioned: v2 sets the NAME the code reads
(folio_agent.py: FOLIO_AGENT_NAME, FOUNDRY_PROJECT_ENDPOINT), needs no json, and takes a leftover FOLIO_AGENT_ID off
(the proposal's runtime then reads foundry-agent:Folio).

v3 (21 Oct 2026, unit 52): -Assistant Trace did the same for Trace's agent; 52b took it out (Alex 13:23: "Through the gateway").

v4 (21 Oct 2026, unit 57 - the production design, Alex 18:55: "C: production only"). Each agent - Folio, Trace, Maquette - is
registered in the STAFF project; the demo is unchanged (nothing here runs unless asked, and the demo's apps carry no Trace or Maquette
agent name). -Assistant Folio|Trace|Maquette picks the assistant (Folio by default, as in v2):
  Folio     the agent host, FOLIO_AGENT_NAME            (src\agents\folio_agent.py)
  Trace     the agent host, TRACE_AGENT_NAME            (src\agents\trace_agent.py; used only while TRACE_MODEL is on)
  Maquette  the Workbench,  MAQUETTE_AGENT_NAME         (src\workbench\app\maquette_agent.py; used only while MAQUETTE_MODEL is on)
-Register registers the assistant's agent (python <its module> --register, on this machine, signed in with az) in the project
-ProjectEndpoint names (the demo's project by default; in production the staff project - the foundryProjectEndpoints output's
"staff"). -ModelConnection names the staff project's API Management connection (production: models-gateway, the
agentModelConnection output): the agent's model is then "<connection>/<deployment>" and Agent Service routes its model calls
through API Management. In production the apps' agent names come from the templates (agentNames); this script registers.
  .\infra\register-agents.ps1 -Assistant Trace -Register -ProjectEndpoint <staff project> -ModelConnection models-gateway
  .\infra\register-agents.ps1 -Assistant Trace            TRACE_AGENT_NAME=Trace on the demo's host (role check first)
  .\infra\register-agents.ps1 -Assistant Maquette -Runtime   the Workbench's latest groups' runtime
  .\infra\register-agents.ps1 -Assistant Trace -Remove    back to the model through the gateway
#>
param([switch]$Status, [switch]$Remove, [switch]$CheckRole, [switch]$Runtime, [switch]$Register,
      [ValidateSet("Folio", "Trace", "Maquette")][string]$Assistant = "Folio",
      [string]$ProjectEndpoint = "", [string]$ModelConnection = "")
$ErrorActionPreference = "Stop"
$rg        = "rg-museum-demo"
$app       = "ca-agents-museum-demo-frc"
$identity  = "id-agents-museum-demo-frc"
$foundry   = "aif-museum-demo"
$projName  = "proj-museum-demo"
$agent     = "Folio"
$project   = "https://aif-museum-demo.services.ai.azure.com/api/projects/proj-museum-demo"
$roleNames = @("Foundry User", "Azure AI User")      # the current name, then the name before the rename (same role id)
$names     = @("FOLIO_AGENT_NAME", "FOUNDRY_PROJECT_ENDPOINT", "FOLIO_AGENT_ID")
$root      = Split-Path $PSScriptRoot -Parent
$record    = Join-Path $root "data\curated\folio-agent.json"   # written by --register on the dev box only
$module    = "src\agents\folio_agent.py"
$nameVar   = "FOLIO_AGENT_NAME"
$switchVar = ""
# ---- v4 BEGIN (21 Oct 2026, unit 57): -Assistant Trace | Maquette, -Register, -ProjectEndpoint, -ModelConnection
if ($Assistant -eq "Trace") {
    $agent     = "Trace"
    $names     = @("TRACE_AGENT_NAME", "FOUNDRY_PROJECT_ENDPOINT", "TRACE_MODEL")
    $record    = Join-Path $root "data\curated\trace-agent.json"
    $module    = "src\agents\trace_agent.py"
    $nameVar   = "TRACE_AGENT_NAME"
    $switchVar = "TRACE_MODEL"
}
if ($Assistant -eq "Maquette") {
    $agent     = "Maquette"
    $app       = "ca-workbench-museum-demo-frc"        # the Workbench; in the demo it runs as id-agents
    $names     = @("MAQUETTE_AGENT_NAME", "FOUNDRY_PROJECT_ENDPOINT", "MAQUETTE_MODEL")
    $record    = Join-Path $root "data\curated\maquette-agent.json"
    $module    = "src\workbench\app\maquette_agent.py"
    $nameVar   = "MAQUETTE_AGENT_NAME"
    $switchVar = "MAQUETTE_MODEL"
}
if ($ProjectEndpoint) {
    $project  = $ProjectEndpoint.TrimEnd("/")
    $projName = ($project -split "/")[-1]
}
# ---- v4 END

function Fail($msg) { Write-Host $msg -ForegroundColor Red; exit 1 }

function Get-HostEnv {
    $raw = az containerapp show -n $app -g $rg --query "properties.template.containers[0].env" -o json
    if ($LASTEXITCODE -ne 0) { Fail "could not read $app in $rg - az login? az account set?" }
    $text = ($raw | Out-String).Trim()
    if (-not $text -or $text -eq "null") { return $null }
    $parsed = ConvertFrom-Json -InputObject $text
    return $parsed
}

function Get-Setting($rows, $n) {
    $row = @($rows) | Where-Object { $_.name -eq $n } | Select-Object -First 1
    if ($row) { return [string]$row.value }
    return ""
}

function Show-Settings($rows) {
    foreach ($n in $names) {
        $val = Get-Setting $rows $n
        if (-not $val) { $val = "(not set)" }
        Write-Host ("  {0,-25} {1}" -f $n, $val)
    }
}

# Returns $true (held), $false (missing) or $null (could not check). Read-only: lists, never assigns.
function Test-Role {
    $fid = az cognitiveservices account show -n $foundry -g $rg --query id -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $fid) { Write-Host "  could not read $foundry in $rg" -ForegroundColor Yellow; return $null }
    $principal = az identity show -n $identity -g $rg --query principalId -o tsv
    if ($LASTEXITCODE -ne 0 -or -not $principal) { Write-Host "  could not read $identity in $rg" -ForegroundColor Yellow; return $null }
    $roleName = $null; $roleId = $null
    foreach ($n in $roleNames) {
        $id = az role definition list --name $n --query "[0].name" -o tsv
        if ($LASTEXITCODE -eq 0 -and $id) { $roleName = $n; $roleId = $id; break }
    }
    if (-not $roleId) {
        Write-Host ("  neither '{0}' nor '{1}' is a role in this tenant - list the Foundry roles:" -f $roleNames[0], $roleNames[1]) -ForegroundColor Red
        Write-Host '  az role definition list --query "[].roleName" -o tsv |'
        Write-Host '    Select-String -Pattern Foundry'
        return $null
    }
    Write-Host ("  role '{0}' (id {1}) - found by name in this tenant" -f $roleName, $roleId)
    Write-Host ("  {0}: principal {1}" -f $identity, $principal)
    # the project scope with --include-inherited covers the project, the Foundry resource, the group and the subscription
    $scope = "$fid/projects/$projName"
    $held = az role assignment list --assignee-object-id $principal --role $roleId --scope $scope --include-inherited --fill-principal-name false --query "[].scope" -o tsv
    if ($LASTEXITCODE -ne 0) {
        $held = az role assignment list --assignee-object-id $principal --role $roleId --scope $fid --include-inherited --fill-principal-name false --query "[].scope" -o tsv
        if ($LASTEXITCODE -ne 0) { Write-Host "  could not list the role assignments" -ForegroundColor Yellow; return $null }
    }
    $held = @($held | Where-Object { $_ })
    if ($held.Count -gt 0) {
        $where = ($held | ForEach-Object { ($_ -split '/providers/')[-1] }) -join ", "
        Write-Host ("  OK: {0} holds '{1}' - assigned on {2}" -f $identity, $roleName, $where) -ForegroundColor Green
        return $true
    }
    Write-Host ("  MISSING: {0} does not hold '{1}' on {2}." -f $identity, $roleName, $foundry) -ForegroundColor Red
    Write-Host "  The one command that grants it (Owner or User Access Administrator):"
    Write-Host '  $f = az cognitiveservices account show -g rg-museum-demo `'
    Write-Host '    -n aif-museum-demo --query id -o tsv'
    Write-Host ('  az role assignment create --role "{0}" --scope $f `' -f $roleName)
    Write-Host ('    --assignee-object-id {0} `' -f $principal)
    Write-Host '    --assignee-principal-type ServicePrincipal'
    Write-Host "  (.\infra\role-assignments.ps1 grants the same role too.) Allow a few minutes after granting."
    return $false
}

# v4: the registration itself, in the project -ProjectEndpoint names (production: the staff project)
if ($Register) {
    $script = Join-Path $root $module
    if (-not (Test-Path $script)) { Fail "no $module in $root - run from the repository" }
    $oldProject = $env:FOUNDRY_PROJECT_ENDPOINT
    $oldConnection = $env:FOUNDRY_MODEL_CONNECTION
    $env:FOUNDRY_PROJECT_ENDPOINT = $project
    if ($ModelConnection) { $env:FOUNDRY_MODEL_CONNECTION = $ModelConnection }
    else { Remove-Item Env:FOUNDRY_MODEL_CONNECTION -ErrorAction SilentlyContinue }
    Write-Host "== registering $agent in $project =="
    if ($ModelConnection) { Write-Host "  its model: $ModelConnection/<deployment> - the model calls go through API Management" }
    else { Write-Host "  its model: the deployment itself (no -ModelConnection) - the model calls go to the deployment directly" -ForegroundColor Yellow }
    python $script --register
    $code = $LASTEXITCODE
    $env:FOUNDRY_PROJECT_ENDPOINT = $oldProject
    $env:FOUNDRY_MODEL_CONNECTION = $oldConnection
    if ($code -ne 0) { Fail "the registration failed - paste the error above; nothing else changed" }
    Write-Host "registered. In the demo, .\infra\register-agents.ps1 -Assistant $Assistant then puts $nameVar on $app;"
    Write-Host "in production the templates set it (agentNames)."
    exit 0
}

if ($Status) {
    $rows = Get-HostEnv
    Write-Host "settings ($app):"
    Show-Settings $rows
    $img = az containerapp show -n $app -g $rg --query "properties.template.containers[0].image" -o tsv
    $rev = az containerapp show -n $app -g $rg --query "properties.latestRevisionName" -o tsv
    Write-Host ("  {0,-25} {1}" -f "image", $img)
    Write-Host ("  {0,-25} {1}" -f "latest revision", $rev)
    if ($switchVar) {                                                # v4 (unit 57): Trace and Maquette - the agent behind a model step
        $agentSet = Get-Setting $rows $nameVar
        $stepOn = @("1", "true", "yes", "on") -contains (Get-Setting $rows $switchVar).ToLower()
        if ($agentSet) { Write-Host "route: the registered agent '$agentSet' first, then the model through the gateway" }
        else { Write-Host "route: the model through the gateway (the agent is not on $app)" }
        if (-not $stepOn) { Write-Host "$switchVar is off: the step runs by its rules alone - the agent is not used" -ForegroundColor Yellow }
        if (Test-Path $record) { Write-Host "registered (this machine's $record):"; Get-Content $record }
        exit 0
    }
    $byName = Get-Setting $rows "FOLIO_AGENT_NAME"
    $byId   = Get-Setting $rows "FOLIO_AGENT_ID"
    if ($byName) { Write-Host "route: the registered agent '$byName' first, the direct call as the fallback" }
    elseif ($byId) { Write-Host "route: v1's by-id setting (the direct call answers) - run .\infra\register-agents.ps1" -ForegroundColor Yellow }
    else { Write-Host "route: the direct call (the agent is not on the host)" }
    if (Test-Path $record) { Write-Host "registered (this machine's data\curated\folio-agent.json):"; Get-Content $record }
    exit 0
}

if ($CheckRole) {
    Write-Host "== the Foundry role on $identity (read-only) =="
    $ok = Test-Role
    if ($ok -eq $false) { exit 1 }
    exit 0
}

if ($Runtime) {
    $lines = @(az containerapp logs show -n $app -g $rg --tail 300 --format text)
    if ($LASTEXITCODE -ne 0) { Fail "no logs yet - the container may still be starting; run this again in a minute" }
    if ($Assistant -eq "Trace") {                                    # the host prints one line per reading (host v0.8.0+)
        $start = $lines | Select-String -Pattern "provenance (on|off)" | Select-Object -Last 1
        $read  = $lines | Select-String -Pattern "Trace   reading \S+  runtime (foundry-agent:\S+|model:\S+|rules)" | Select-Object -Last 1
        if ($start) { Write-Host "start-up line:"; Write-Host ("  " + $start.Line.Trim()) }
        if (-not $read) {
            Write-Host "no reading in the last 300 log lines - press 'Try the research again' on one object, wait a minute, run this again" -ForegroundColor Yellow
            exit 1
        }
        Write-Host "latest reading:"
        Write-Host ("  " + $read.Line.Trim())
        $traceRt = $read.Matches[0].Groups[1].Value
        if ($traceRt -eq "foundry-agent:$agent") { Write-Host "LIVE: the latest reading says runtime foundry-agent:$agent" -ForegroundColor Green; exit 0 }
        Write-Host "the latest reading took the '$traceRt' route, not the agent" -ForegroundColor Yellow
        exit 1
    }
    if ($Assistant -eq "Maquette") {                                 # v4 (unit 57): the Workbench's planner page shows the runtime
        Write-Host "Maquette's runtime is on the planner page: groups by meaning end with 'foundry-agent:$agent' when the agent answered,"
        Write-Host "'model:<deployment>' when the gateway did. Open the planner, type a theme, read the line under the groups."
        exit 0
    }
    $start = $lines | Select-String -Pattern "cataloguing agent" | Select-Object -Last 1
    $prop  = $lines | Select-String -Pattern "runtime (foundry-agent:\S+|direct|gateway)" | Select-Object -Last 1
    $why   = $lines | Select-String -Pattern "Folio: hosted failed|azure-ai-projects is not installed" | Select-Object -Last 1
    if ($start) { Write-Host "start-up line:"; Write-Host ("  " + $start.Line.Trim()) }
    if (-not $prop) {
        Write-Host "no proposal in the last 300 log lines - ask for the assistants on one object in the Workbench, wait ~30 s, run this again" -ForegroundColor Yellow
        exit 1
    }
    Write-Host "latest proposal:"
    Write-Host ("  " + $prop.Line.Trim())
    $rt = $prop.Matches[0].Groups[1].Value
    if ($rt -eq "foundry-agent:$agent") { Write-Host "LIVE: the latest proposal says runtime foundry-agent:$agent" -ForegroundColor Green; exit 0 }
    Write-Host "the latest proposal took the '$rt' route, not the agent" -ForegroundColor Yellow
    if ($why) { Write-Host "why (the latest such line):"; Write-Host ("  " + $why.Line.Trim()) }
    exit 1
}

if ($Remove) {
    if ($switchVar) {                                                # v4 (unit 57): the agent's name only - the endpoint stays
        $appRows = Get-HostEnv
        $present = @($appRows | Where-Object { $_.name -eq $nameVar } | ForEach-Object { $_.name })
        if ($present.Count -eq 0) { Write-Host "nothing to remove - $agent already calls its model through the gateway"; exit 0 }
        az containerapp update -n $app -g $rg --remove-env-vars $nameVar --output none
        if ($LASTEXITCODE -ne 0) { Fail "the update failed - paste the error above" }
        Write-Host "removed $nameVar - $agent calls its model through the gateway again (new revision)"
        Show-Settings (Get-HostEnv)
        exit 0
    }
    $hostRows = Get-HostEnv
    $present = @($hostRows | Where-Object { $names -contains $_.name } | ForEach-Object { $_.name })
    if ($present.Count -eq 0) { Write-Host "nothing to remove - the host already makes the direct call"; exit 0 }
    az containerapp update -n $app -g $rg --remove-env-vars $present --output none
    if ($LASTEXITCODE -ne 0) { Fail "the update failed - paste the error above" }
    Write-Host ("removed {0}: the host makes the direct call again (new revision)" -f ($present -join ", "))
    Show-Settings (Get-HostEnv)
    exit 0
}

Write-Host "== 1. the Foundry role on $identity (read-only) =="
$ok = Test-Role
if ($ok -eq $false) { Fail "nothing changed on $app - grant the role, then run this again" }
if ($null -eq $ok) { Write-Host "  the role could not be checked - going on (a missing role shows as a failed agent run in the log; the next route answers)" -ForegroundColor Yellow }

Write-Host "== 2. the agent on $app (a new revision, same image) =="
$rows = Get-HostEnv
if ($switchVar) {                                                    # v4 (unit 57): Trace (the host) or Maquette (the Workbench)
    az containerapp update -n $app -g $rg --set-env-vars "$nameVar=$agent" "FOUNDRY_PROJECT_ENDPOINT=$project" --output none
    if ($LASTEXITCODE -ne 0) { Fail "  the update failed - paste the error above; nothing else changed" }
    Show-Settings (Get-HostEnv)
    Write-Host ""
    Write-Host "$app restarts on the new revision (about a minute). The agent is used only while $switchVar is on."
    Write-Host "Then run:"
    Write-Host "  .\infra\register-agents.ps1 -Assistant $Assistant -Runtime"
    Write-Host "Back to the gateway at any time:"
    Write-Host "  .\infra\register-agents.ps1 -Assistant $Assistant -Remove"
    exit 0
}
if (Get-Setting $rows "FOLIO_AGENT_ID") {
    Write-Host "  taking off FOLIO_AGENT_ID (v1's by-id setting)"
    az containerapp update -n $app -g $rg --remove-env-vars FOLIO_AGENT_ID --output none
    if ($LASTEXITCODE -ne 0) { Fail "  the update failed - paste the error above" }
}
$vars = @("FOLIO_AGENT_NAME=$agent", "FOUNDRY_PROJECT_ENDPOINT=$project")
az containerapp update -n $app -g $rg --set-env-vars $vars --output none
if ($LASTEXITCODE -ne 0) { Fail "  the update failed - paste the error above; nothing else changed" }
Show-Settings (Get-HostEnv)
Write-Host ""
Write-Host "The host restarts on the new revision (about a minute). Its start-up line ends:"
Write-Host "  ... cataloguing agent hosted in the Foundry project (Folio)"
Write-Host "Then ask for the assistants on one object in the Workbench, wait ~30 s, and run:"
Write-Host "  .\infra\register-agents.ps1 -Runtime"
Write-Host "Back to the direct route at any time:"
Write-Host "  .\infra\register-agents.ps1 -Remove"
