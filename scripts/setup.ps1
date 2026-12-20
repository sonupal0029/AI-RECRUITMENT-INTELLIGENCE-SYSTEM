
[CmdletBinding()]
param(
    [switch]$WithML,
    [switch]$WithSpacyModel
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$BackendPath = Join-Path $ProjectRoot "backend"
$PythonPath = Join-Path $BackendPath ".venv\Scripts\python.exe"
$DevRequirements = Join-Path $BackendPath "requirements-dev.txt"

Push-Location $ProjectRoot

function Invoke-ProjectPython {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments,

        [Parameter(Mandatory = $true)]
        [string]$Step
    )

    & $script:PythonPath @Arguments

    if ($LASTEXITCODE -ne 0) {
        throw "$Step failed. Exit code: $LASTEXITCODE"
    }
}

try {
    Write-Host "`n=== AI Recruitment Intelligence System Setup ===" -ForegroundColor Cyan

    # Verify Python 3.12.
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
        throw "Python launcher not found. Install Python 3.12."
    }

    $PythonVersion = & py -3.12 --version 2>&1

    if ($LASTEXITCODE -ne 0 -or "$PythonVersion" -notmatch "3\.12") {
        throw "Python 3.12 is required. Detected: $PythonVersion"
    }

    Write-Host "Python: $PythonVersion" -ForegroundColor Green

    # Create .env if missing.
    if (-not (Test-Path ".env")) {
        if (-not (Test-Path ".env.example")) {
            throw ".env.example is missing."
        }

        Copy-Item ".env.example" ".env"
        Write-Host "Created .env. Configure it before starting services." -ForegroundColor Yellow
    }

    # Create virtual environment if missing.
    if (-not (Test-Path $PythonPath)) {
        Write-Host "`nCreating backend virtual environment..." -ForegroundColor Cyan

        & py -3.12 -m venv (Join-Path $BackendPath ".venv")

        if ($LASTEXITCODE -ne 0) {
            throw "Virtual environment creation failed."
        }
    }
    else {
        Write-Host "Existing backend virtual environment found." -ForegroundColor Green
    }

    # Verify development requirements exist.
    if (-not (Test-Path $DevRequirements)) {
        throw "Missing requirements file: $DevRequirements"
    }

    # Upgrade pip.
    Write-Host "`nUpgrading pip..." -ForegroundColor Cyan

    Invoke-ProjectPython `
        -Arguments @("-m", "pip", "install", "--upgrade", "pip") `
        -Step "pip upgrade"

    # Install core and development dependencies.
    Write-Host "`nInstalling development dependencies..." -ForegroundColor Cyan

    Invoke-ProjectPython `
        -Arguments @("-m", "pip", "install", "-r", $DevRequirements) `
        -Step "Development dependency installation"

    # Optional ML installation.
    if ($WithML) {
        $MLRequirements = Join-Path $BackendPath "requirements-ml.txt"

        if (-not (Test-Path $MLRequirements)) {
            throw "Missing ML requirements file: $MLRequirements"
        }

        Write-Host "`nInstalling optional ML dependencies..." -ForegroundColor Cyan

        Invoke-ProjectPython `
            -Arguments @("-m", "pip", "install", "-r", $MLRequirements) `
            -Step "ML dependency installation"
    }

    # Optional spaCy model installation.
    if ($WithSpacyModel) {
        Write-Host "`nInstalling spaCy English model..." -ForegroundColor Cyan

        Invoke-ProjectPython `
            -Arguments @("-m", "spacy", "download", "en_core_web_sm") `
            -Step "spaCy model installation"
    }

    # Verify installed dependencies.
    Write-Host "`nChecking dependency consistency..." -ForegroundColor Cyan

    Invoke-ProjectPython `
        -Arguments @("-m", "pip", "check") `
        -Step "Dependency check"

    # Run tests from backend directory.
    Write-Host "`nRunning backend test suite..." -ForegroundColor Cyan

    Push-Location $BackendPath

    try {
        Invoke-ProjectPython `
            -Arguments @("-m", "pytest", "-q") `
            -Step "Backend test suite"
    }
    finally {
        Pop-Location
    }

    Write-Host "`nSetup completed successfully." -ForegroundColor Green
    Write-Host "`nStart the API with:" -ForegroundColor Cyan
    Write-Host "cd backend"
    Write-Host ".\.venv\Scripts\python.exe -m uvicorn app.main:app --reload"
}
finally {
    Pop-Location
}
