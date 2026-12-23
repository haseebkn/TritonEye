# Windows workstation entry point. The Phase 8A data root is fixed in the collector.
param(
    [ValidateSet("inventory","local","discover","collect","verify")]
    [string]$Action = "discover",
    [ValidateRange(15,25)][int]$Target = 20,
    [string[]]$AmundsenYears = @("2024")
)
# Accept 2021,2022 from an interactive prompt and "2021,2022" from -File.
$years = @($AmundsenYears | ForEach-Object { $_ -split "," } | Where-Object { $_ } | ForEach-Object { [int]$_ })
$ErrorActionPreference = "Stop"
$previousPythonPath = $env:PYTHONPATH
$previousEncoding = $env:PYTHONUTF8
$previousNoUser = $env:PYTHONNOUSERSITE
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $env:PYTHONPATH = "D:\workspace\triton-phase1-deps\common;D:\workspace\triton-phase1-deps\cp314"
    $env:PYTHONUTF8 = "1"
    $env:PYTHONNOUSERSITE = "1"
    $options = @("-s","-B","-m","agents.phase8a",$Action,"--target",$Target)
    if ($years.Count -gt 0 -and $Action -in @("discover","collect")) {
        $options += "--amundsen"
        $options += $years
    }
    & python @options
    if ($LASTEXITCODE -ne 0) { throw "Phase 8A $Action stopped ($LASTEXITCODE). No local dataset fallback." }
} finally {
    $env:PYTHONPATH = $previousPythonPath
    $env:PYTHONUTF8 = $previousEncoding
    $env:PYTHONNOUSERSITE = $previousNoUser
    Pop-Location
}
