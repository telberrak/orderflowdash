# Stop any running instance and start fresh
$ErrorActionPreference = "SilentlyContinue"
Get-NetTCPConnection -LocalPort 8501 | ForEach-Object {
    Stop-Process -Id $_.OwningProcess -Force
}
Get-Process streamlit -ErrorAction SilentlyContinue | Stop-Process -Force

Set-Location $PSScriptRoot
pip install -e ".[dev,notifications]" -q

Write-Host "OrderFlowDash blank page: http://127.0.0.1:8501"
python -m orderflowdash.serve --port 8501
