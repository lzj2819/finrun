[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Project-local, official archive; no global installation or PATH mutation.
$repositoryRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$goVersion = '1.27.2'
$expectedSha256 = '1314008898bd40df77af4b014f777f08873dbdfbcd3d92308728ee03304fe04f'
$toolsRoot = Join-Path $repositoryRoot '.tools'
$installRoot = Join-Path $toolsRoot "go$goVersion"
$goExecutable = Join-Path $installRoot 'go/bin/go.exe'
$archiveName = "go$goVersion.windows-amd64.zip"
$archivePath = Join-Path $toolsRoot $archiveName

if (-not $IsWindows -or [Runtime.InteropServices.RuntimeInformation]::OSArchitecture -ne 'X64') {
    throw 'This bootstrap is for Windows x64. Use the matching official Go archive on other platforms.'
}
if (Test-Path -LiteralPath $goExecutable) {
    & $goExecutable version
    if ($LASTEXITCODE -ne 0) { throw 'Existing project-local Go executable failed.' }
    exit 0
}
New-Item -ItemType Directory -Path $toolsRoot -Force | Out-Null
if (-not (Test-Path -LiteralPath $archivePath)) {
    Invoke-WebRequest -Uri "https://go.dev/dl/$archiveName" -OutFile $archivePath -TimeoutSec 180
}
$actualSha256 = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualSha256 -ne $expectedSha256) {
    throw 'Official archive checksum mismatch. The archive was not extracted; inspect/remove this project-local archive before retrying.'
}
New-Item -ItemType Directory -Path $installRoot -Force | Out-Null

# Verify every archive destination before extraction, including traversal paths.
$checkedInstallRoot = [IO.Path]::GetFullPath($installRoot) + [IO.Path]::DirectorySeparatorChar
$archive = [IO.Compression.ZipFile]::OpenRead($archivePath)
try {
    foreach ($entry in $archive.Entries) {
        $destination = [IO.Path]::GetFullPath((Join-Path $installRoot $entry.FullName))
        if (-not $destination.StartsWith($checkedInstallRoot, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Archive entry escapes project install directory: $($entry.FullName)"
        }
    }
} finally { $archive.Dispose() }
Expand-Archive -LiteralPath $archivePath -DestinationPath $installRoot -Force
& $goExecutable version
if ($LASTEXITCODE -ne 0) { throw 'Extracted Go executable failed.' }
@{
    version = "go$goVersion"
    archive = $archiveName
    sha256 = $actualSha256
    source = "https://go.dev/dl/$archiveName"
    installed_at = [DateTimeOffset]::UtcNow.ToString('o')
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $installRoot 'installation.json') -Encoding utf8
