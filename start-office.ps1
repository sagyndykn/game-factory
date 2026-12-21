$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$entry = Join-Path $env:LOCALAPPDATA 'GameFactory/office/node_modules/agent-office/bin/agent-office.mjs'
if (-not (Test-Path -LiteralPath $entry -PathType Leaf)) {
    throw '3D office not found. See README.md.'
}
$env:AGENT_OFFICE_DATA_DIR = Join-Path $root 'office-data'
$profiles = Join-Path $env:AGENT_OFFICE_DATA_DIR 'agents.json'
if (-not (Test-Path -LiteralPath $profiles)) {
    New-Item -ItemType Directory -Force -Path $env:AGENT_OFFICE_DATA_DIR | Out-Null
    Copy-Item -LiteralPath (Join-Path $root 'office/crew.json') -Destination $profiles
}
$env:GAME_FACTORY_OFFICE_SERVER = (Resolve-Path (Join-Path (Split-Path $entry) '../server/index.mjs')).Path
$bridge = ([Uri](Resolve-Path (Join-Path $root 'office/register.mjs')).Path).AbsoluteUri
node --import $bridge $entry --no-open --workspace $root
