$ErrorActionPreference = 'Stop'
$pythonPath = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Run uv sync --project spine-mcp first.' }
& $pythonPath (Join-Path $PSScriptRoot 'server.py') --transport streamable-http
exit $LASTEXITCODE
