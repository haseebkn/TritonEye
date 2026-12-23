# Run from an ordinary PowerShell session on the workstation with Drive mounted.
param([ValidateSet('check','run','resume')][string]$Action = 'check')
$ErrorActionPreference = 'Stop'
$oldPath = $env:PYTHONPATH
$oldUtf = $env:PYTHONUTF8
$oldUsers = $env:PYTHONNOUSERSITE
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $env:PYTHONPATH = 'D:\workspace\triton-phase1-deps\common;D:\workspace\triton-phase1-deps\cp314'
    $env:PYTHONUTF8 = '1'
    $env:PYTHONNOUSERSITE = '1'
    & 'C:\Program Files\Python314\python.exe' -B -s -m agents.v7_review $Action
    if ($LASTEXITCODE -ne 0) {
        throw 'Review stopped. Preserve any first returns and operator logs. No scoring.'
    }
} finally {
    $env:PYTHONPATH = $oldPath
    $env:PYTHONUTF8 = $oldUtf
    $env:PYTHONNOUSERSITE = $oldUsers
    Pop-Location
}
