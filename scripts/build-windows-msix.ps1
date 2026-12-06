# Build with Windows PowerShell 5.1+ on x64 Windows. See docs/windows-build.md.
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [string] $MediaDirectory,
    [Parameter(Mandatory)] [string] $OutputDirectory,
    [string] $InputCache = (Join-Path $env:LOCALAPPDATA 'VideoFetchBuild\inputs'),
    [switch] $DevelopmentSign
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$packaging = Join-Path $repo 'packaging\windows'
$sdk = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin\10.0.26100.0\x64'
$makeappx = (Get-Item -LiteralPath (Join-Path $sdk 'makeappx.exe')).FullName
if ($DevelopmentSign) {
    $signtool = (Get-Item -LiteralPath (Join-Path $sdk 'signtool.exe')).FullName
}
$media = (Get-Item -LiteralPath $MediaDirectory).FullName
$cache = [IO.Directory]::CreateDirectory($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($InputCache)).FullName
$output = [IO.Directory]::CreateDirectory($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)).FullName
if (@(Get-ChildItem -LiteralPath $output -Force).Count) { throw "Choose an empty output directory: $output" }

. (Join-Path $packaging 'build-tools.ps1')
$inputs = Get-Content -LiteralPath (Join-Path $packaging 'inputs.json') -Raw | ConvertFrom-Json
$paths = @{}
foreach ($inputFile in $inputs) {
    $paths[$inputFile.name] = Get-PinnedInput $cache $inputFile
}

# /a extracts an administrative image. It neither installs nor registers Python.
$tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$imageName = 'video-fetch-msi-' + [guid]::NewGuid()
$imagePath = Join-Path $tempRoot $imageName
$imageDir = (New-Item -ItemType Directory -Path $imagePath).FullName
try {
    foreach ($msi in $inputs | Where-Object { $_.name.EndsWith('.msi') }) {
        $argsForMsi = @('/a', ('"' + $paths[$msi.name] + '"'), '/qn', ('TARGETDIR="' + $imageDir + '"'))
        $result = Start-Process -FilePath "$env:SystemRoot\System32\msiexec.exe" -ArgumentList $argsForMsi -WindowStyle Hidden -Wait -PassThru
        if ($result.ExitCode -ne 0) { throw "Extracting $($msi.name) failed with MSI exit code $($result.ExitCode)" }
    }
    $layout = (New-Item -Path (Join-Path $output 'layout') -ItemType Directory).FullName
    & (Join-Path $imageDir 'python.exe') -I -S -B (Join-Path $packaging 'stage.py') $layout $cache $media
    if ($LASTEXITCODE -ne 0) { throw 'Payload staging failed.' }
} finally {
    $actualImage = (Resolve-Path -LiteralPath $imageDir).ProviderPath
    if ($actualImage -eq [IO.Path]::GetFullPath((Join-Path $tempRoot $imageName))) {
        Remove-Item -LiteralPath $actualImage -Recurse -Force
    }
}

[xml] $manifest = Get-Content -LiteralPath (Join-Path $layout 'AppxManifest.xml') -Raw
$identity = $manifest.Package.Identity
$name = "$($identity.Name)_$($identity.Version)_$($identity.ProcessorArchitecture)"
$package = Join-Path $output "$name.msix"
& $makeappx pack /d $layout /p $package
if ($LASTEXITCODE -ne 0) { throw 'MakeAppx packaging or validation failed.' }
function Show-Package($Path) {
    $file = Get-Item -LiteralPath $Path
    Write-Output "$($file.FullName) ($($file.Length) bytes), SHA-256 $((Get-FileHash -LiteralPath $Path).Hash)"
}
Show-Package $package

if ($DevelopmentSign) {
    $development = Join-Path $output "$name-dev.msix"
    Write-DevelopmentPackage $package $development (Join-Path $output "$name-dev.cer") $identity.Publisher $signtool
    Show-Package $development
}
