# Offline demonstration launcher. Does not connect to external accounts or send mail.
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    py -3.11 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Python 3.11 environment creation failed." }
}
$Python = ".\.venv\Scripts\python.exe"
& $Python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
& $Python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Regression tests failed." }
& $Python demo.py --all
if ($LASTEXITCODE -ne 0) { throw "Assignment demo failed." }
& $Python advanced_demo.py
if ($LASTEXITCODE -ne 0) { throw "Advanced demo failed." }
& $Python doctor.py --offline --output evidence/readiness_offline.json
if ($LASTEXITCODE -ne 0) { throw "Offline diagnostic failed." }
Write-Host "Offline demo complete. See the evidence folder. No real emails sent." -ForegroundColor Green
