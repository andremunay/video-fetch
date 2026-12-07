# Test only: pack a development-signed copy of a built layout with one bundled tool removed.
# Never submit this package. It is for checking the installed app's missing-component recovery message.
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $Layout,
    [Parameter(Mandatory)] [string] $OutputDirectory,
    [string] $Tool = 'ffmpeg.exe',
    [string] $MakeAppx = (Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin\10.0.26100.0\x64\makeappx.exe'),
    [string] $SignTool = (Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe')
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\packaging\windows\build-tools.ps1')

function Get-FullPath([string] $Path) {
    return [IO.Path]::GetFullPath($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)).TrimEnd('\')
}

if ($Tool -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]*\.exe$' -or $Tool.Contains('..')) {
    throw "Name one executable in the layout's bin directory, such as ffmpeg.exe: $Tool"
}
$source = Get-FullPath $Layout
$manifestPath = Join-Path $source 'AppxManifest.xml'
if (-not [IO.File]::Exists($manifestPath)) { throw "Not a built layout (no AppxManifest.xml): $source" }
if (-not [IO.File]::Exists((Join-Path $source "bin\$Tool"))) { throw "The layout has no bin\$Tool to remove: $source" }

$output = Get-FullPath $OutputDirectory
if (($output + '\').StartsWith($source + '\', [StringComparison]::OrdinalIgnoreCase) -or
    ($source + '\').StartsWith($output + '\', [StringComparison]::OrdinalIgnoreCase) -or
    ($output + '\').StartsWith([IO.Path]::GetDirectoryName($source).TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw "Choose an output directory outside the layout and its release folder: $output"
}
$output = [IO.Directory]::CreateDirectory($output).FullName
if (@(Get-ChildItem -LiteralPath $output -Force).Count) { throw "Choose an empty output directory: $output" }

[xml] $manifest = Get-Content -LiteralPath $manifestPath -Raw
$identity = $manifest.Package.Identity
$label = 'missing-' + [IO.Path]::GetFileNameWithoutExtension($Tool).ToLowerInvariant() + '-test'
$name = "$($identity.Name)_$($identity.Version)_$($identity.ProcessorArchitecture)-$label"
$development = Join-Path $output "$name-dev.msix"
$certificate = Join-Path $output "$name-dev.cer"

# Stage and pack under temporary names, so only the signed test package and its certificate remain.
$token = [guid]::NewGuid().ToString('N').Substring(0, 8)
$staging = Join-Path $output "staging-$token"
$unsigned = Join-Path $output "unsigned-$token.msix"
try {
    Copy-Item -LiteralPath $source -Destination $staging -Recurse
    [IO.File]::Delete((Join-Path $staging "bin\$Tool"))
    if ([IO.File]::Exists((Join-Path $staging "bin\$Tool"))) { throw "Could not remove bin\$Tool from the copy." }
    & $MakeAppx pack /d $staging /p $unsigned
    if ($LASTEXITCODE -ne 0) { throw 'MakeAppx packaging or validation failed.' }
    Write-DevelopmentPackage $unsigned $development $certificate $identity.Publisher $SignTool
} finally {
    if ([IO.File]::Exists($unsigned)) { [IO.File]::Delete($unsigned) }
    if ([IO.Directory]::Exists($staging)) { [IO.Directory]::Delete($staging, $true) }
}

foreach ($path in $development, $certificate) {
    $file = Get-Item -LiteralPath $path
    Write-Output "$($file.FullName) ($($file.Length) bytes), SHA-256 $((Get-FileHash -LiteralPath $path).Hash)"
}
Write-Output "Test package without bin\$Tool. Do not submit it."
