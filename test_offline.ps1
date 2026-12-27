$ErrorActionPreference = 'Stop'
$python=Join-Path $PSScriptRoot 'KCCableGeneratorFull\.runtime\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run 01_Setup_Dependencies.cmd first.' }
& $python -B -m unittest discover -s (Join-Path $PSScriptRoot 'tests') -v
if ($LASTEXITCODE -ne 0) { throw 'Offline validation failed.' }
