# gateway-budget.ps1 - v1.2 (21 Oct 2026, unit 24b part J - the caps as measured): -Visitor 150000 -Staff 50000 advised, and
# -Direct 0 by default. Measured live on 21 Oct (decisions log 16:02 and 16:07): with visitor-guide at 100,000, M16 was missed
# (10 at once p95 12.89 s; 20 at once p95 30.06 s, 32 errors of 60); at 150,000 (staff 50,000, -Direct 0) it was met (20 at
# once p50 3.85 s, p95 7.51 s, 0 errors). The guide needs more than 100,000 tokens a minute at ten visitors at once today.
# Why -Direct is 0: Folio is counted once, in the staff share - the host is one replica and runs one record at a time, so its
# hosted route (Foundry, not the gateway) and its gateway route never run at once. Trace, Maquette and Loupe go through the
# gateway on the staff key. The fit check stays: 150,000 + 50,000 + 0 = 200,000, gpt-5.4's
# limit. A larger quota (Alex has asked for one) raises the visitor cap first.
#   .\infra\gateway-budget.ps1                                show: each key's cap, the total against the deployment's limit
#   .\infra\gateway-budget.ps1 -Visitor 150000 -Staff 50000    set the two caps (refused if they do not fit), read them back
#   .\infra\gateway-budget.ps1 -Direct 50000                   an allowance for direct calls in the total (default 0; -Folio too)
# gateway-budget.ps1 - v1.1 (21 Oct 2026, unit 24b - demo hardening follow-ups): each key its own cap, and the caps together
# within the deployment. v1.0 wrote ONE figure that every key got (a counter per subscription key): 200,000 a key since
# 20 Oct 14:30 = the whole gpt-5.4 deployment, so a crowd of visitors could use up the curators' allowance, and the reverse.
# v1.1 writes two caps on the models API: the visitor guide's key (visitor-guide, its own counter) and ONE shared counter for
# every other key (workbench-agents, the staff assistants', and any other). It refuses caps that, with a stated allowance for
# the direct calls (Folio as the hosted agent calls Foundry, not the gateway; Trace and Maquette too when they run as registered
# Foundry agents - units 52, 53), do not fit in the deployment's limit. The staff key carries Loupe's and Cachet's model steps.
#   .\infra\gateway-budget.ps1                                show: each key's cap, the total against the deployment's limit
#   .\infra\gateway-budget.ps1 -Visitor 100000 -Staff 50000    set the two caps (refused if they do not fit), read them back
#   .\infra\gateway-budget.ps1 -Direct 50000                   the allowance for the direct calls in the total (default 50,000; -Folio too)
#   .\infra\gateway-budget.ps1 -Set 100000                     v1.0's switch: both caps the same figure (the same check applies)
# The split (docs/runbook.md, "The gateway's caps"; measured figures only): gpt-5.4 allows 200,000 tokens a minute. Folio:
# one record at a time (the host is one replica), p50 15.5 s = at most 4 records a minute, each at most 12,181
# tokens ($0.0335 a record measured, M10, divided by $2.75 per million input tokens) = 48,724 -> 50,000 for its direct calls
# and 50,000 for the staff key (Folio's gateway route). The visitor key gets the rest, 100,000: ~67 questions a minute at
# ~1,480 tokens a question; the crowd test's 60 asks (20 at once, 15.9 s, 20 Oct 15:00) are about 88,800 tokens.
# Units 52 and 53's model steps are not measured yet: Trace and Maquette (as Foundry agents) in the direct allowance, Loupe and
# Cachet on the staff key, one step at a time in the host - [to confirm] when those units measure their tokens.
# Written for PowerShell 5.1: numbers printed in the invariant culture; no variable names that differ only by case.
# gateway-budget.ps1 - v1.0 (9 Oct 2026, 15:15 SAST). The crowd test (M16) found the wall the same hour: the gateway's token limit of
# 20,000 tokens a minute PER SUBSCRIPTION KEY (the wizard's figure, D-06, 29 Sept) passed 13-14 questions a minute whatever the crowd -
# p50 43 s with ten visitors at once, 75 s with twenty, a third timing out. The museum's budget cap is a NUMBER; this script reads and
# sets it from the command line so it lives in the repo and the step list, not only in the portal's policy editor.
#   .\infra\gateway-budget.ps1               show: the models API, its cap today, the deployments' own limits (the ceiling), the arithmetic
#   .\infra\gateway-budget.ps1 -Set 100000   set the cap (one attribute of the API's inbound policy; everything else untouched), read it back
#   .\infra\gateway-budget.ps1 -Api <id>     if the gateway has more than one API with the path 'models'
# Where it lives: the models API's policy  <azure-openai-token-limit tokens-per-minute="..." counter-key="@(context.Subscription.Id)" .../>
# - per subscription key, so the visitor key and the staff key each get the figure. The deployment's own limit is the ceiling (gpt-5.4 on
# 9 Oct: 200,000 TPM and 200 requests a minute); the script refuses a cap above it. Measured 9 Oct: ~1,480 tokens a question.
# Verified against the live reference 9 Oct: ARM api-version 2022-08-01 (the one the subscriptions and listSecrets calls used on 29 Sept);
# a PUT of an existing policy needs If-Match; the policy is written back in the format it was read in.
# v1.0.1 (15:17): no '&' in any URL - PowerShell hands an argument without spaces to az.cmd unquoted and cmd.exe splits it at '&'
# (seen live: "'api-version' is not recognized as an internal or external command").
# v1.0.2 (15:20): the policy endpoint answers with a UTF-8 byte-order mark in front of its JSON and az rest cannot parse that
# (seen live: "Unexpected UTF-8 BOM"); every policy read and the write go through --output-file and are parsed here.
# PowerShell 5.1 lessons kept: no 2>$null; every az call checks its exit code; the '?' never follows a variable name directly.
param([int]$Set = 0, [int]$Visitor = 0, [int]$Staff = 0, [Alias("Folio")][int]$Direct = 0, [string]$Api = "")
$ErrorActionPreference = "Stop"
$sub  = "00000000-0000-0000-0000-000000000000"
$rg   = "rg-museum-demo"
$apim = "apim2-museum-demo-frc"
$acct = "aif-museum-demo"
$svc  = "https://management.azure.com/subscriptions/$sub/resourceGroups/$rg/providers/Microsoft.ApiManagement/service/$apim"
$v    = "api-version=2022-08-01"
$perAsk = 1480          # tokens a question, measured 9 Oct (20,000 TPM passed 13-14 questions a minute)
function Fail($m) { Write-Host $m -ForegroundColor Red; exit 1 }
function Read-Policy($url) {
    # the policy endpoint prefixes its JSON with a byte-order mark; az rest chokes on it, so the bytes go to a file and are parsed here
    $file = Join-Path $env:TEMP "gateway-policy-read.json"
    if (Test-Path $file) { Remove-Item $file }
    az rest --method get --url $url --output-file $file
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $file)) { return $null }
    $raw = [IO.File]::ReadAllText($file, [System.Text.Encoding]::UTF8)
    $raw = $raw.TrimStart([char[]]@(0xFEFF, 0x200B, 32, 9, 13, 10))     # v1.0.3: the mark survives ReadAllText when it is doubled - strip every leading one
    if ($raw.StartsWith("<")) { $script:fmt = "xml"; return $raw }        # v1.0.4: the gateway hands back the policy XML itself (seen live 15:22)
    if ($raw.StartsWith("{")) {                                            # or the JSON envelope {properties:{format, value}}
        try { $j = $raw | ConvertFrom-Json }
        catch { Write-Host "  could not parse the policy answer: $($_.Exception.Message)" -ForegroundColor DarkYellow; return $null }
        if ($j.properties.format) { $script:fmt = [string]$j.properties.format }
        return [string]$j.properties.value
    }
    Write-Host ("  unexpected answer (first 80 chars): " + $raw.Substring(0, [math]::Min(80, $raw.Length))) -ForegroundColor DarkYellow
    return $null
}
$script:fmt = "xml"
$model = "gpt-5.4"               # the deployment the caps protect (the guide's and Folio's model)
$visitorKey = "visitor-guide"    # the visitor page's subscription key (deploy-visitor.ps1)
$staffKey = "workbench-agents"   # the staff assistants' subscription key (environment.md section 3)
$staffCounter = "staff-keys"     # v1.1: the one counter every key but the visitor guide's shares
$adviceVisitor = 150000          # v1.2 (part J): as measured 21 Oct - 200,000 less the staff key's 50,000 (Folio counted once, in it)
$adviceStaff = 50000
function Num([long]$n) { return $n.ToString("N0", [Globalization.CultureInfo]::InvariantCulture) }
function Get-Caps([string]$text) {
    # v1.1: the caps in a policy. "per-key": <choose><when condition="...visitor-guide..."> one token limit </when>
    # <otherwise> one token limit </otherwise></choose>. "one": a single token limit, one counter per key (v1.0).
    $pk = [regex]::Match($text, $script:perKeyPattern)
    if ($pk.Success) {
        $va = [regex]::Match($pk.Groups["vattrs"].Value, 'tokens-per-minute\s*=\s*"(\d+)"')
        $sa = [regex]::Match($pk.Groups["sattrs"].Value, 'tokens-per-minute\s*=\s*"(\d+)"')
        if ($va.Success -and $sa.Success) {
            return @{ mode = "per-key"; visitor = [int]$va.Groups[1].Value; staff = [int]$sa.Groups[1].Value; at = $pk.Index; len = $pk.Length; el = $pk.Groups["vname"].Value; attrs = $pk.Groups["vattrs"].Value }
        }
    }
    $all = [regex]::Matches($text, '<((?:azure-openai|llm)-token-limit)\b([^>]*?)/>')
    if ($all.Count -eq 1) {
        $one = [regex]::Match($all[0].Groups[2].Value, 'tokens-per-minute\s*=\s*"(\d+)"')
        if ($one.Success) {
            return @{ mode = "one"; visitor = [int]$one.Groups[1].Value; staff = [int]$one.Groups[1].Value; at = $all[0].Index; len = $all[0].Length; el = $all[0].Groups[1].Value; attrs = $all[0].Groups[2].Value }
        }
    }
    return @{ mode = "unknown"; count = $all.Count }
}
function New-Caps([string]$elName, [string]$attrs, [int]$forVisitor, [int]$forStaff) {
    # v1.1: the two token limits, each a copy of the policy's own element (its other settings kept), in a <choose> on the key
    $rest = [regex]::Replace($attrs, '\s+(counter-key|tokens-per-minute)\s*=\s*("[^"]*"|''[^'']*'')', '').TrimEnd()
    if ($script:fmt -eq "rawxml") { $q = '"' } else { $q = '&quot;' }
    $cond = '@(context.Subscription?.Id == ' + $q + $visitorKey + $q + ')'
    $nl = "`r`n"
    return '<choose>' + $nl +
        '        <when condition="' + $cond + '">' + $nl +
        '            <' + $elName + ' counter-key="' + $visitorKey + '" tokens-per-minute="' + [string]$forVisitor + '"' + $rest + ' />' + $nl +
        '        </when>' + $nl +
        '        <otherwise>' + $nl +
        '            <' + $elName + ' counter-key="' + $staffCounter + '" tokens-per-minute="' + [string]$forStaff + '"' + $rest + ' />' + $nl +
        '        </otherwise>' + $nl +
        '    </choose>'
}
$script:perKeyPattern = '(?s)<choose>\s*<when\s+condition\s*=[^>]*?' + [regex]::Escape($visitorKey) + '[^>]*>\s*' +
    '<(?<vname>(?:azure-openai|llm)-token-limit)\b(?<vattrs>[^>]*?)/>\s*</when>\s*<otherwise>\s*' +
    '<(?:azure-openai|llm)-token-limit\b(?<sattrs>[^>]*?)/>\s*</otherwise>\s*</choose>'

Write-Host "== 1. The models API =="
$apis = az rest --method get --url "$svc/apis?$v" --query "value[].{id:name, path:properties.path, name:properties.displayName}" -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the gateway's APIs." }
foreach ($a in $apis) { Write-Host ("  {0,-40} path '{1}'  {2}" -f $a.id, $a.path, $a.name) }
$target = if ($Api) { @($apis | Where-Object { $_.id -eq $Api }) } else { @($apis | Where-Object { $_.path -eq "models" }) }
if ($target.Count -eq 0) { Fail "  No API with path 'models' (or id '$Api'). Run again with -Api <id> from the list above." }
$apiId = $target[0].id
Write-Host "  using $apiId"

Write-Host "== 2. The caps today =="
$xml = Read-Policy "$svc/apis/$apiId/policies/policy?$v"
if (-not $xml) { Fail "  Could not read the API's policy." }
$caps = Get-Caps $xml
if ($caps.mode -eq "unknown") {
    if ($caps.count -eq 0) {
        Write-Host "  no azure-openai-token-limit on this API - looking at the gateway-wide policy" -ForegroundColor DarkYellow
        $gxml = Read-Policy "$svc/policies/policy?$v"
        if ($gxml -and $gxml -match 'tokens-per-minute="(\d+)"') {
            Write-Host "  the cap is gateway-wide: $($Matches[1]) TPM. This script sets the API's policy only - keep this."
        }
        Fail "  The models API carries no token limit; nothing to set here."
    }
    Fail ("  The models API holds {0} token limits in a shape this script does not know - nothing changed. Keep this." -f $caps.count)
}
if ($caps.mode -eq "per-key") {
    Write-Host ("  per-key caps (v1.1): {0} {1} tokens a minute, its own counter; every other key {2}, one shared counter" -f $visitorKey, (Num $caps.visitor), (Num $caps.staff))
} else {
    $counter = if ($xml -match 'counter-key="([^"]+)"') { $Matches[1] } else { "(none - one shared counter)" }
    Write-Host ("  one cap for every key (v1.0): tokens-per-minute = {0}    counter-key = {1}" -f (Num $caps.visitor), $counter)
}
Write-Host ("  the visitor guide's cap at ~{0} tokens a question passes ~{1} questions a minute" -f (Num $perAsk), [math]::Floor($caps.visitor / $perAsk))

Write-Host "== 3. The deployments' own limits (the ceiling the caps must fit in) =="
$deps = az cognitiveservices account deployment list -n $acct -g $rg --query "[].{name:name, limits:properties.rateLimits}" -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the deployments of $acct." }
$ceiling = 0
foreach ($d in $deps) {
    $tok = ($d.limits | Where-Object { $_.key -eq "token" } | Select-Object -First 1).PSObject.Properties["count"].Value
    $req = ($d.limits | Where-Object { $_.key -eq "request" } | Select-Object -First 1).PSObject.Properties["count"].Value
    Write-Host ("  {0,-24} {1,9} TPM   {2,5} requests/min  (~{3} questions a minute at three model calls each)" -f $d.name, (Num $tok), (Num $req), [math]::Floor($req / 3))
    if ($d.name -eq $model) { $ceiling = [int]$tok }
}

Write-Host "== 4. Each key's cap, and the total against the deployment's limit =="
$keysRaw = az rest --method get --url "$svc/subscriptions?$v" --query "value[].{id:name, name:properties.displayName, state:properties.state}" -o json
if ($LASTEXITCODE -ne 0) { Fail "  Could not list the gateway's subscription keys." }
$keyList = ($keysRaw -join "`n") | ConvertFrom-Json            # PowerShell 5.1: an array from ConvertFrom-Json is one object until piped from a variable
$keys = @($keyList | Where-Object { "$($_.state)" -eq "active" })
$total = 0
if ($caps.mode -eq "per-key") {
    foreach ($k in $keys) {
        if ("$($k.id)" -eq $visitorKey) { $line = "{0,-28} {1,9}  the visitor guide - its own counter" -f $k.id, (Num $caps.visitor) }
        else { $line = "{0,-28} {1,9}  shares the one staff counter" -f $k.id, (Num $caps.staff) }
        Write-Host "  $line"
    }
    $total = $caps.visitor + $caps.staff
    Write-Host ("  {0,-28} {1,9}  the two counters: {2} + {3}" -f "keys together", (Num $total), (Num $caps.visitor), (Num $caps.staff))
} else {
    foreach ($k in $keys) {
        if ("$($k.id)" -eq $visitorKey) { $who = "the visitor guide" } elseif ("$($k.id)" -eq $staffKey) { $who = "the staff assistants" } else { $who = "another key" }
        Write-Host ("  {0,-28} {1,9}  {2} - its own counter" -f $k.id, (Num $caps.visitor), $who)
        $total += $caps.visitor
    }
}
Write-Host ("  {0,-28} {1,9}  direct calls, not through the gateway - an allowance (-Direct; 0 by default: Folio counted once, in the staff share)" -f "direct calls", (Num $Direct))
$total += $Direct
if ($ceiling -gt 0) {
    Write-Host ("  total {0} against {1}'s {2} tokens a minute" -f (Num $total), $model, (Num $ceiling))
    if ($total -gt $ceiling) {
        Write-Host ("  WARNING: the total exceeds the deployment's limit by {0} - a crowd of visitors can use up the staff's share, and the reverse" -f (Num ($total - $ceiling))) -ForegroundColor Yellow
    } else {
        Write-Host "  fits: the caps and the direct calls' allowance stay within the deployment" -ForegroundColor Green
    }
} else {
    Write-Host "  $model's own limit could not be read - no total" -ForegroundColor Yellow
}

if ($Set -gt 0) {
    $Visitor = $Set; $Staff = $Set
    Write-Host "  -Set gives both caps the same figure (v1.0's switch); -Visitor and -Staff set them apart"
}
if ($Visitor -le 0 -and $Staff -le 0) {
    Write-Host "== Next =="
    Write-Host ("  .\infra\gateway-budget.ps1 -Visitor {0} -Staff {1}    (the split in docs\runbook.md, 'The gateway's caps')" -f $adviceVisitor, $adviceStaff)
    Write-Host "done"
    exit 0
}

Write-Host ("== 5. Setting the caps: {0} {1}, every other key {2} (tokens a minute) ==" -f $visitorKey, (Num $Visitor), (Num $Staff))
if ($Visitor -le 0 -or $Staff -le 0) { Fail "  Give both: -Visitor <tokens a minute> -Staff <tokens a minute>. Nothing changed." }
if ($Direct -lt 0) { Fail "  -Direct is an allowance in tokens a minute, 0 or more. Nothing changed." }
if ($ceiling -le 0) { Fail "  $model's own limit could not be read - nothing changed." }
$sum = $Visitor + $Staff + $Direct
if ($sum -gt $ceiling) {
    Fail ("  {0} + {1} + the direct calls' {2} = {3} is above {4}'s {5} - nothing changed. Lower a cap (or -Direct, with its reason)." -f (Num $Visitor), (Num $Staff), (Num $Direct), (Num $sum), $model, (Num $ceiling))
}
if ($caps.mode -eq "per-key" -and $caps.visitor -eq $Visitor -and $caps.staff -eq $Staff) { Write-Host "  already set - nothing to do"; exit 0 }
$block = New-Caps $caps.el $caps.attrs $Visitor $Staff
$new = $xml.Substring(0, $caps.at) + $block + $xml.Substring($caps.at + $caps.len)
$body = @{ properties = @{ format = $script:fmt; value = $new } } | ConvertTo-Json -Depth 3 -Compress
$file = Join-Path $env:TEMP "gateway-budget.json"
[IO.File]::WriteAllText($file, $body, (New-Object System.Text.UTF8Encoding $false))
$answer = Join-Path $env:TEMP "gateway-budget-answer.json"
az rest --method put --url "$svc/apis/$apiId/policies/policy?$v" --headers "If-Match=*" --body "@$file" --output-file $answer
if ($LASTEXITCODE -ne 0) { Fail "  The gateway refused the new policy - nothing changed. Read the error above." }
$chk = Read-Policy "$svc/apis/$apiId/policies/policy?$v"
if (-not $chk) { $chk = "" }
$after = Get-Caps $chk
if ($after.mode -eq "per-key" -and $after.visitor -eq $Visitor -and $after.staff -eq $Staff) {
    Write-Host ("  set: {0} {1}, every other key {2} - live now; with the direct calls' {3}: {4} of {5}" -f $visitorKey, (Num $Visitor), (Num $Staff), (Num $Direct), (Num $sum), (Num $ceiling)) -ForegroundColor Green
    Write-Host ("  the visitor guide passes ~{0} questions a minute at ~{1} tokens a question" -f [math]::Floor($Visitor / $perAsk), (Num $perAsk))
} else { Fail "  The read-back does not show the two caps - open the API's policy in the portal and check." }
Write-Host "== Next =="
Write-Host "  dev box, eval:  python load_run.py --parallel 10    then, a minute later,    python load_run.py --parallel 20 --limit 30 --rounds 2"
Write-Host "  M16 is p95 at most 8 s with 0 errors; if 20 at once misses it, take the numbers to the team"
Write-Host "done"
