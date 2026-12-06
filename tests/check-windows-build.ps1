# Exercise the build operations with disposable inputs and a simulated signer.
param([string] $Work, [ValidateSet('cache','signing')] [string] $Case)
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
