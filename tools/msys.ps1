# Run a command inside the project-local MSYS2 (never touches the user's HOME or system settings).
# Usage: powershell -File tools\msys.ps1 "<bash command>"
param([Parameter(Mandatory=$true)][string]$Cmd)
$root = Split-Path -Parent $PSScriptRoot
$m = Join-Path $root "toolchains\msys64"
$env:HOME = "/home/rea"; $env:MSYSTEM = "MSYS"; $env:CHERE_INVOKING = "1"; $env:MSYS2_PATH_TYPE = "minimal"
Set-Location $root
& (Join-Path $m "usr\bin\bash.exe") -lc $Cmd
exit $LASTEXITCODE
