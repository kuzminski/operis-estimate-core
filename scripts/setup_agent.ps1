# Run from the repository root. No admin or global package install required.
param([string]$Venv = ".venv-agent")
$ErrorActionPreference = "Stop"
if (-not (Test-Path "requirements-agent.txt")) { throw "Run from repository root" }
if (-not (Test-Path "$Venv/Scripts/python.exe")) {
    py -3.12 -m venv $Venv
    if ($LASTEXITCODE -ne 0) { throw "Python 3.12 virtual environment creation failed" }
}
$Python = Join-Path $Venv "Scripts/python.exe"
& $Python -m pip install -r requirements-agent.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed" }
& $Python -m unittest -v estimate.tests.test_agent_workspace
if ($LASTEXITCODE -ne 0) { throw "Workspace smoke test failed" }
Write-Host "Ready. Use $Python -m estimate.agent_workspace --help"
