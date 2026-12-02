param()
$taskGoArguments = $args
$ErrorActionPreference = 'Stop'
$repositoryRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$goExecutable = Join-Path $repositoryRoot '.tools/go1.27.2/go/bin/go.exe'
if (-not (Test-Path -LiteralPath $goExecutable)) { throw 'Run scripts/bootstrap-go.ps1 first.' }
# Per-child-shell environment only. Never changes the global PATH or Go config.
$env:GOTOOLCHAIN = 'local'
$env:GOCACHE = Join-Path $repositoryRoot '.cache/go-build'
$env:GOMODCACHE = Join-Path $repositoryRoot '.cache/go-mod'
Push-Location $repositoryRoot
try {
    & $goExecutable @taskGoArguments
    $goExitCode = $LASTEXITCODE
} finally { Pop-Location }
exit $goExitCode
