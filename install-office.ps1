$ErrorActionPreference = 'Stop'
$target = Join-Path $env:LOCALAPPDATA 'GameFactory/office'
$release = 'https://github.com/Munizada/agent-office/releases/download/v0.4.0/agent-office.tgz'
npm.cmd install --prefix $target --ignore-scripts --no-audit --no-fund $release
if ($LASTEXITCODE -ne 0) { throw "Installation failed with exit code $LASTEXITCODE" }
