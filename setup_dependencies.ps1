$ErrorActionPreference = 'Stop'
$runtime = Join-Path $PSScriptRoot 'KCCableGeneratorFull\.runtime'
$python = Join-Path $runtime 'Scripts\python.exe'
$requirements = Join-Path $PSScriptRoot 'requirements.txt'
if (-not (Test-Path -LiteralPath $python)) {
  & py -3.12 -m venv $runtime
  if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 (64-bit) is required. Install it from python.org, then rerun setup.' }
}
& $python -c "import sys,struct; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8; from importlib.metadata import version; assert all(version(k)==v for k,v in [('numpy','2.4.6'),('cadquery-ocp','7.8.1.1.post1'),('vtk','9.3.1')]); import numpy,OCP"
if ($LASTEXITCODE -ne 0) {
  & $python -m pip install --disable-pip-version-check --only-binary=:all: -r $requirements
  if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. Existing Fusion add-ins were not changed.' }
}
& $python -m pip check
if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed.' }
& $python -c "import numpy,OCP; print('Local geometry runtime ready')"
if ($LASTEXITCODE -ne 0) { throw 'Geometry runtime import failed.' }
