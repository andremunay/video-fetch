# Exercise the build operations with disposable inputs and a simulated signer.
param([string] $Work, [ValidateSet('cache','signing','missing')] [string] $Case)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot '..\packaging\windows\build-tools.ps1')

function Expect-Failure([scriptblock] $Action, [string] $Message) {
    try { & $Action } catch {
        if ($_.Exception.Message -notmatch $Message) { throw }
        return
    }
    throw "Expected failure matching $Message"
}

if ($Case -eq 'cache') {
    $cache = [IO.Directory]::CreateDirectory((Join-Path $Work 'input cache')).FullName
    $legacy = Join-Path $cache 'tool.exe'
    [IO.File]::WriteAllText($legacy, 'original pin')
    $first = @{name='tool.exe'; sha256=(Get-FileHash $legacy).Hash; url='file:///unused'}
    $oldPath = Get-PinnedInput $cache $first

    $remote = Join-Path $Work 'updated'
    [IO.File]::WriteAllText($remote, 'updated pin')
    $updated = @{name='tool.exe'; sha256=(Get-FileHash $remote).Hash; url=([uri]$remote).AbsoluteUri}
    $newPath = Get-PinnedInput $cache $updated
    if ($oldPath -eq $newPath) { throw 'Different pins reused a filename-only path' }
    Assert-Digest $oldPath $first.sha256
    Assert-Digest $newPath $updated.sha256

    $bad = @{name='tool.exe'; sha256=('0' * 64); url=$updated.url}
    Expect-Failure { Get-PinnedInput $cache $bad } 'SHA-256 mismatch'
    if (@(Get-ChildItem -LiteralPath (Join-Path $cache $bad.sha256) -Force).Count) {
        throw 'Failed download published unverified bytes'
    }
    [IO.File]::WriteAllText($newPath, 'corrupt cache')
    Expect-Failure { Get-PinnedInput $cache $updated } 'SHA-256 mismatch'
    Assert-Digest $oldPath $first.sha256
    return
}

if ($Case -eq 'missing') {
    $release = Join-Path $Work 'release'
    $layout = Join-Path $release 'layout'
    foreach ($file in 'bin\ffmpeg.exe', 'bin\ffprobe.exe', 'runtime\pythonw.exe') {
        [void] [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName((Join-Path $layout $file)))
        [IO.File]::WriteAllText((Join-Path $layout $file), $file)
    }
    [IO.File]::WriteAllText((Join-Path $layout 'AppxManifest.xml'), '<Package><Identity Name="Fixture.App" ' +
        'Publisher="CN=fixture" Version="1.2.3.4" ProcessorArchitecture="x64" /></Package>')
    [IO.File]::WriteAllText((Join-Path $release 'Fixture.App_1.2.3.4_x64.msix'), 'release')
    function Get-Tree($Path) {
        $root = (Get-Item -LiteralPath $Path).FullName.TrimEnd('\') + '\'
        return @(Get-ChildItem -LiteralPath $Path -Recurse -File -Force | ForEach-Object {
            $_.FullName.Substring($root.Length) + '=' + [IO.File]::ReadAllText($_.FullName) } | Sort-Object)
    }
    $releaseBefore = (Get-Tree $release) -join "`n"
    function Test-MakeAppx {
        $global:LASTEXITCODE = 0
        if ($failure -eq 'packing') { $global:LASTEXITCODE = 1; return }
        $directory = $args[[array]::IndexOf($args, '/d') + 1]
        $target = $args[[array]::IndexOf($args, '/p') + 1]
        $root = (Get-Item -LiteralPath $directory).FullName.TrimEnd('\') + '\'
        $names = Get-ChildItem -LiteralPath $directory -Recurse -File | ForEach-Object { $_.FullName.Substring($root.Length) }
        [IO.File]::WriteAllText($target, (($names | Sort-Object) -join ';'))
    }
    function New-SelfSignedCertificate {
        $subject = $args[[array]::IndexOf($args, '-Subject') + 1]
        if ($subject -ne 'CN=fixture') { throw "Unexpected publisher $subject" }
        return @{Thumbprint='fixture'}
    }
    function Test-Signer {
        $global:LASTEXITCODE = 0
        if ($failure -eq 'signing') { $global:LASTEXITCODE = 1 }
        [IO.File]::AppendAllText($args[-1], ' signed')
    }
    function Export-Certificate($Cert, $FilePath) { [IO.File]::WriteAllText($FilePath, 'public') }
    function Remove-Item($LiteralPath, [switch]$DeleteKey) {
        if (-not $DeleteKey -or $LiteralPath -ne 'Cert:\CurrentUser\My\fixture') { throw 'Unexpected cleanup' }
        $removals.Made++
    }
    $maker = Join-Path $PSScriptRoot 'make-missing-component-msix.ps1'
    function Invoke-Missing($Output, $Tool = 'ffmpeg.exe') {
        & $maker -Layout $layout -OutputDirectory $Output -Tool $Tool -MakeAppx 'Test-MakeAppx' -SignTool 'Test-Signer' | Out-Null
    }

    $failure = 'none'
    $removals = @{Made = 0}
    $output = Join-Path $Work 'test package'
    Invoke-Missing $output
    $expected = 'Fixture.App_1.2.3.4_x64-missing-ffmpeg-test-dev'
    $outputs = @(Get-ChildItem -LiteralPath $output -Force | ForEach-Object Name | Sort-Object)
    if (($outputs -join ';') -ne "$expected.cer;$expected.msix") { throw "Unexpected outputs: $($outputs -join ';')" }
    $packed = [IO.File]::ReadAllText((Join-Path $output "$expected.msix"))
    if ($packed -ne 'AppxManifest.xml;bin\ffprobe.exe;runtime\pythonw.exe signed') { throw "Unexpected package: $packed" }
    if ([IO.File]::ReadAllText((Join-Path $output "$expected.cer")) -ne 'public') { throw 'Certificate missing' }
    if ($removals.Made -ne 1) { throw 'Temporary signing key was not removed' }
    if (((Get-Tree $release) -join "`n") -ne $releaseBefore) { throw 'Release layout or package changed' }

    Expect-Failure { Invoke-Missing $output } 'empty output directory'
    $sibling = Join-Path $release 'missing'
    foreach ($inside in $release, $layout, (Join-Path $layout 'bin\copy'), $sibling) {
        Expect-Failure { Invoke-Missing $inside } 'outside the layout'
    }
    if ([IO.Directory]::Exists($sibling)) { throw 'Rejected output under the release folder was created' }
    $unused = Join-Path $Work 'unused'
    Expect-Failure { Invoke-Missing $unused 'node.exe' } 'no bin\\node.exe'
    Expect-Failure { Invoke-Missing $unused '..\runtime\pythonw.exe' } 'Name one executable'
    if ([IO.Directory]::Exists($unused)) { throw 'Rejected input created an output directory' }
    foreach ($failure in 'packing', 'signing') {
        $removals.Made = 0
        $failed = Join-Path $Work "failed $failure"
        Expect-Failure { Invoke-Missing $failed } $(if ($failure -eq 'packing') { 'MakeAppx' } else { 'signing failed' })
        if (@(Get-ChildItem -LiteralPath $failed -Force).Count) { throw "Stray output after $failure failure" }
        if ($removals.Made -ne [int]($failure -eq 'signing')) { throw "Unexpected key cleanup after $failure" }
    }
    if (((Get-Tree $release) -join "`n") -ne $releaseBefore) { throw 'Release layout or package changed' }
    return
}

$package = Join-Path $Work 'store.msix'
$development = Join-Path $Work 'store-dev.msix'
$certificate = Join-Path $Work 'store-dev.cer'
[IO.File]::WriteAllText($package, 'unsigned')
function New-SelfSignedCertificate {
    if ($failure -eq 'creation') { throw 'creation failed' }
    return @{Thumbprint='fixture'}
}
function Test-Signer {
    $global:LASTEXITCODE = 0
    if ($failure -eq 'signing') { $global:LASTEXITCODE = 1 }
    [IO.File]::AppendAllText($args[-1], ' signed')
}
function Export-Certificate($Cert, $FilePath) {
    [IO.File]::WriteAllText($FilePath, 'public')
    if ($failure -eq 'export') { throw 'export failed' }
}
function Remove-Item($LiteralPath, [switch]$DeleteKey) {
    if (-not $DeleteKey -or $LiteralPath -ne 'Cert:\CurrentUser\My\fixture') { throw 'Unexpected cleanup' }
    $script:keyRemovals++
}
foreach ($failure in 'creation', 'signing', 'export', 'success') {
    $script:keyRemovals = 0
    $action = { Write-DevelopmentPackage $package $development $certificate 'CN=fixture' 'Test-Signer' }
    if ($failure -eq 'success') {
        & $action
        if ([IO.File]::ReadAllText($development) -ne 'unsigned signed' -or
            [IO.File]::ReadAllText($certificate) -ne 'public') { throw 'Signed output incomplete' }
    } else {
        Expect-Failure $action "$failure failed"
        if (@(Get-ChildItem -LiteralPath $Work -Force).Count -ne 1) { throw "Stray output after $failure" }
    }
    if ($keyRemovals -ne [int]($failure -ne 'creation')) { throw "Unexpected key cleanup after $failure" }
    if ([IO.File]::ReadAllText($package) -ne 'unsigned') { throw 'Store package changed' }
}
