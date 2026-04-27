[CmdletBinding()]
param(
    [string]$ProjectRoot = (Split-Path -Parent $MyInvocation.MyCommand.Path),
    [ValidateSet("full", "pilot")]
    [string]$Mode = "full",
    [bool]$AllowCrawl = $true,
    [string]$PythonExe = "python",
    [switch]$SkipPhase1,
    [switch]$SkipJavaViz,
    [switch]$IncludeGephi
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

Set-Location $ProjectRoot

if ($PythonExe -eq "python") {
    $venvCandidate = Join-Path (Split-Path $ProjectRoot -Parent) ".venv\Scripts\python.exe"
    if (Test-Path $venvCandidate) {
        $PythonExe = $venvCandidate
    }
}

if (-not (Get-Command $PythonExe -ErrorAction SilentlyContinue)) {
    throw "Python executable not found: $PythonExe"
}

$logDir = Join-Path $ProjectRoot "output\logs"
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$logFile = Join-Path $logDir "pipeline_$timestamp.log"

function Write-Log {
    param([string]$Message)
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Write-Host $line
    Add-Content -Path $logFile -Value $line
}

function Invoke-Step {
    param(
        [int]$StepNumber,
        [int]$TotalSteps,
        [string]$Title,
        [scriptblock]$Command
    )

    $percent = [math]::Round((($StepNumber - 1) / $TotalSteps) * 100, 0)
    Write-Progress -Activity "WEC KG Full Pipeline" -Status "Starting step $StepNumber/${TotalSteps}: $Title" -PercentComplete $percent
    Write-Log "STEP $StepNumber/$TotalSteps START: $Title"

    & $Command

    if ($LASTEXITCODE -ne 0) {
        throw "Step failed with exit code ${LASTEXITCODE}: $Title"
    }

    $donePercent = [math]::Round(($StepNumber / $TotalSteps) * 100, 0)
    Write-Progress -Activity "WEC KG Full Pipeline" -Status "Completed step $StepNumber/${TotalSteps}: $Title" -PercentComplete $donePercent
    Write-Log "STEP $StepNumber/$TotalSteps DONE: $Title"
}

function Invoke-Python {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Args
    )

    $rendered = "$PythonExe " + ($Args -join " ")
    Write-Log "COMMAND: $rendered"

    $previousErrorAction = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $PythonExe @Args 2>&1 | ForEach-Object {
            $line = $_.ToString()
            Write-Host $line
            Add-Content -Path $logFile -Value $line
        }
    }
    finally {
        $ErrorActionPreference = $previousErrorAction
    }
}

$phase1Args = @("run_phase1.py", "--config", "config/wec_kg.ini", "--mode", $Mode)
if ($AllowCrawl) {
    $phase1Args += "--allow-crawl"
}

$steps = @()

if (-not $SkipPhase1) {
    $steps += @{ Name = "Phase 1: Discovery + publication ingest"; Runner = { Invoke-Python -Args $phase1Args } }
}

$steps += @(
    @{ Name = "Phase 3: Keyword standardization"; Runner = { Invoke-Python -Args @("run_phase3.py", "--mode", $Mode) } },
    @{ Name = "Phase 4: Graph construction + clustering"; Runner = { Invoke-Python -Args @("run_phase4.py", "--input-publications", "output/publications_data.json") } },
    @{ Name = "Phase 5: Analysis + report"; Runner = { Invoke-Python -Args @("run_phase5.py", "--input-graphml", "output/research_graph.graphml") } }
)

if (-not $SkipJavaViz) {
    $steps += @{ Name = "Java HTML visualization export"; Runner = { Invoke-Python -Args @("run_java_viz.py", "--graphml", "output/research_graph.graphml") } }
}

if ($IncludeGephi) {
    $steps += @{ Name = "Open graph in Gephi"; Runner = { Invoke-Python -Args @("run_gephi.py", "--graphml", "output/research_graph.graphml") } }
}

$totalSteps = $steps.Count

Write-Log "Pipeline starting in $ProjectRoot"
Write-Log "Mode: $Mode | AllowCrawl: $AllowCrawl | SkipPhase1: $SkipPhase1 | SkipJavaViz: $SkipJavaViz | IncludeGephi: $IncludeGephi"
Write-Log "Log file: $logFile"

$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()

try {
    for ($i = 0; $i -lt $totalSteps; $i++) {
        $step = $steps[$i]
        Invoke-Step -StepNumber ($i + 1) -TotalSteps $totalSteps -Title $step.Name -Command $step.Runner
    }

    $stopwatch.Stop()
    Write-Progress -Activity "WEC KG Full Pipeline" -Completed
    Write-Log "Pipeline completed successfully in $([math]::Round($stopwatch.Elapsed.TotalMinutes, 2)) minutes"
    Write-Host "`nSUCCESS. Full log written to: $logFile"
}
catch {
    $stopwatch.Stop()
    Write-Progress -Activity "WEC KG Full Pipeline" -Completed
    Write-Log "Pipeline FAILED after $([math]::Round($stopwatch.Elapsed.TotalMinutes, 2)) minutes"
    Write-Log "ERROR: $($_.Exception.Message)"
    Write-Error "Pipeline failed. See log: $logFile"
    exit 1
}
