# Run with PowerShell 7 on the workstation holding the original public caches.
# One-time prerequisite: sign the standalone Claude Code CLI in with
#   & "$HOME\.local\bin\claude.exe" auth login
# The reviewer runs on that subscription login. No API key is used.
$ErrorActionPreference = 'Stop'
$priorPath = $env:PYTHONPATH
$priorUtf = $env:PYTHONUTF8
$pack = 'D:\workspace\SAR-Blind-V6'
$review = Join-Path $pack 'review.json'
$logs = 'D:\TritonEye\data\public_navigation\phase76\reviewer'
function Invoke-TritonStage {
    & python -B -m @args
    if ($LASTEXITCODE -ne 0) { throw "Stopped at $args (exit $LASTEXITCODE)" }
}
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $env:PYTHONPATH = 'D:\workspace\triton-phase1-deps\common;D:\workspace\triton-phase1-deps\cp314'
    $env:PYTHONUTF8 = '1'
    Invoke-TritonStage agents.phase75_collect download D:/TritonEye/data/public_navigation/phase75/MSM123
    Invoke-TritonStage agents.phase75_track
    Invoke-TritonStage agents.phase75_track --verify
    Invoke-TritonStage agents.phase76 D:/workspace --verify
    Invoke-TritonStage agents.phase76_eval --verify
    if (!(Test-Path -LiteralPath $pack)) {
        # Commits private crop offsets, freezes every forecast, then decodes.
        Invoke-TritonStage agents.phase76_collect download
    }
    if (!(Test-Path -LiteralPath $review)) {
        Invoke-TritonStage agents.phase76_collect check
        $status = & "$HOME\.local\bin\claude.exe" auth status | ConvertFrom-Json
        if (-not $status.loggedIn) {
            throw 'Sign in first: & "$HOME\.local\bin\claude.exe" auth login'
        }
        if (Test-Path -LiteralPath (Join-Path $logs 'reviewer.jsonl')) {
            throw "A reviewer transcript already exists in $logs. Inspect it before any rerun."
        }
        # Fresh print-mode session in the pack: clean environment, --safe-mode,
        # --restricted, no MCP, Read/Write/Bash(python) only, prompts denied.
        Invoke-TritonStage agents.phase76_review --logs $logs
    }
    $digest = (Get-FileHash -LiteralPath $review -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Host "Local review.json SHA-256: $digest (compare with the reviewer's report in $logs)"
    Invoke-TritonStage agents.phase76_collect compare --sha256 $digest
} finally {
    $env:PYTHONPATH = $priorPath
    $env:PYTHONUTF8 = $priorUtf
    Pop-Location
}
