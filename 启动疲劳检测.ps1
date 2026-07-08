$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectRoot

powershell -NoProfile -ExecutionPolicy Bypass -File ".\scripts\run_windows_demo.ps1"
