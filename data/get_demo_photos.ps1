# get_demo_photos.ps1 - Lantern
# Downloads the ten demo objects' photographs from the museum's private
# storage container "images" (written by data/mirror_images.py as
# <ref>/original.jpg or .png) into Downloads\lantern-demo, each named
# "<ref> - <title>.<ext>". Run on the dev box (inside the network),
# signed in with az login (Storage Blob Data Reader or Contributor).
#   powershell -ExecutionPolicy Bypass -File get_demo_photos.ps1
param([string]$Dest = (Join-Path $HOME "Downloads\lantern-demo"))

$account   = "stmuseumdemo002"
$container = "images"
$objects = [ordered]@{
    "M1111160008845" = "Le Triomphe de Flore - Carpeaux"
    "M1111160009707" = "Mademoiselle Athenais d'Albenas - Boilly"
    "M1111160007666" = "Daisy de Broglie - Blanche"
    "M1111160008522" = "Femme vetue marchant - Maillol"
    "M1111160008804" = "Femme couchee tenant un chien - Carpeaux"
    "M1111160005500" = "Le Lavement des pieds - Durer"
    "M1111160008217" = "Vierge a l'Enfant Portaitissa - icon"
    "M1111160021519" = "Environs de Grenoble - Jongkind"
    "M1111160019668" = "Couple dansant - Aldegrever"
    "M1111160006872" = "Soupiere en forme de poule"
}

New-Item -ItemType Directory -Force -Path $Dest | Out-Null
$done = 0
$missing = @()
foreach ($ref in $objects.Keys) {
    $got = $false
    foreach ($ext in @("jpg", "png")) {
        $file = Join-Path $Dest ("{0} - {1}.{2}" -f $ref, $objects[$ref], $ext)
        if (Test-Path $file) { Remove-Item $file -Force }
        az storage blob download --account-name $account --container-name $container `
            --name "$ref/original.$ext" --file $file --auth-mode login -o none 2>$null
        if ($LASTEXITCODE -eq 0 -and (Test-Path $file)) { $got = $true; break }
        if (Test-Path $file) { Remove-Item $file -Force }
    }
    if ($got) {
        $done++
        Write-Host ("  ok       {0}  {1}" -f $ref, $objects[$ref])
    } else {
        $missing += $ref
        Write-Host ("  MISSING  {0}  {1}" -f $ref, $objects[$ref]) -ForegroundColor Yellow
    }
}
Write-Host ""
Write-Host ("Downloaded {0} of {1} photographs into {2}" -f $done, $objects.Count, $Dest)
if ($missing.Count -gt 0) {
    $list = $missing -join ", "
    Write-Host "Missing: $list - run on the dev box, after az login." -ForegroundColor Yellow
}
