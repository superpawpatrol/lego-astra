param([Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = 'Stop'
$setup = (Resolve-Path "dist\Astra-$Version-Windows-x64.exe").Path
$base = Join-Path $env:RUNNER_TEMP 'Astra validation'
$program = Join-Path $base 'Programme'
$env:LOCALAPPDATA = Join-Path $base 'Donnees'
$data = Join-Path $env:LOCALAPPDATA 'Astra'
$env:QT_QPA_PLATFORM = 'offscreen'
$env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
$env:PYTHONPATH = $null
$env:PYTHONHOME = $null

function Invoke-AstraTest([string]$File, [string[]]$Params) {
    $proc = Start-Process -FilePath $File -ArgumentList $Params -WorkingDirectory $base -PassThru
    if (-not $proc.WaitForExit(120000)) { Stop-Process -Id $proc.Id; throw "Timeout $File" }
    if ($proc.ExitCode -ne 0) {
        if (Test-Path "$data\test-erreur.txt") { Get-Content "$data\test-erreur.txt" }
        throw "Echec $File code $($proc.ExitCode)"
    }
}

New-Item -ItemType Directory -Force $base | Out-Null
$flags = @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',('/DIR="' + $program + '"'))
Invoke-AstraTest $setup $flags
Invoke-AstraTest "$program\Astra.exe" @('--test-light')
Set-Content "$data\correspondances.local.json" '{"TEST":"TEMOIN"}'
Set-Content "$data\version.local.json" '{"version":"2.4.0"}' -Encoding ascii
$before = (Get-FileHash "$data\config.json").Hash
Invoke-AstraTest $setup $flags
Invoke-AstraTest "$program\Astra.exe" @('--test-dark')
if (!(Test-Path "$data\sauvegardes\astra-*\correspondances.local.json")) { throw 'Upgrade snapshot missing' }
if ((Get-Content "$data\version.local.json" -Raw | ConvertFrom-Json).version -ne $Version) { throw 'Upgrade marker missing' }
Invoke-AstraTest "$program\unins000.exe" @('/VERYSILENT','/NORESTART','/SUPPRESSMSGBOXES')
if (Test-Path "$program\Astra.exe") { throw 'Uninstall failed' }
if ((Get-FileHash "$data\config.json").Hash -ne $before) { throw 'Configuration changed' }
if ((Get-Content "$data\correspondances.local.json") -notmatch 'TEMOIN') { throw 'Data lost' }
Copy-Item "$data\atelier-*.png" dist
Write-Output 'Installation, launch, upgrade and removal OK'
