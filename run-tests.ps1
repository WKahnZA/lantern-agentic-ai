<#
run-tests.ps1 - runs every offline test suite, as the pipeline does.

The suites need no Azure, no model and no network: each one stands in for what it would call, and the runner refuses
and counts every outbound connection.

  powershell -ExecutionPolicy Bypass -File run-tests.ps1           both passes: plain, and with sample service settings
  powershell -ExecutionPolicy Bypass -File run-tests.ps1 -Plain    one pass

First install the suites' packages once:
  pip install "jinja2==3.1.*" "openpyxl==3.1.*" requests pyyaml
#>
param([switch]$Plain)
$python = if (Get-Command python -ErrorAction SilentlyContinue) { "python" } else { "py" }
$runner = Join-Path $PSScriptRoot ".github\scripts\run_offline_suites.py"
if ($Plain) { & $python $runner --plain } else { & $python $runner }
exit $LASTEXITCODE
