function Assert-Digest($Path, $Expected) {
    $actual = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash
    if ($actual -ne $Expected) { throw "SHA-256 mismatch for $Path (expected $Expected, got $actual)" }
}

function Get-PinnedInput($Cache, $Pin) {
    $directory = [IO.Directory]::CreateDirectory((Join-Path $Cache $Pin.sha256)).FullName
    $path = Join-Path $directory $Pin.name
    if (-not [IO.File]::Exists($path)) {
        $part = "$path.$([guid]::NewGuid()).part"
        try {
            # An existing flat cache can still seed an offline build.
            $legacy = Join-Path $Cache $Pin.name
            if ([IO.File]::Exists($legacy) -and (Get-FileHash -LiteralPath $legacy).Hash -eq $Pin.sha256) {
                [IO.File]::Copy($legacy, $part)
            } else {
                & curl.exe --fail --silent --show-error --location --retry 2 --output $part $Pin.url
                if ($LASTEXITCODE -ne 0) { throw "Download failed: $($Pin.url)" }
            }
            Assert-Digest $part $Pin.sha256
            try { [IO.File]::Move($part, $path) } catch [IO.IOException] {
                # A concurrent build may already have published the same pin.
                if (-not [IO.File]::Exists($path)) { throw }
            }
        } finally {
            if ([IO.File]::Exists($part)) { [IO.File]::Delete($part) }
        }
    }
    Assert-Digest $path $Pin.sha256
    return $path
}

function Write-DevelopmentPackage($Package, $Development, $Certificate, $Publisher, $SignTool) {
    $temporary = Join-Path ([IO.Path]::GetDirectoryName($Development)) ([guid]::NewGuid().ToString())
    $signed = "$temporary.msix"
    $public = "$temporary.cer"
    try {
        [IO.File]::Copy($Package, $signed)
        $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $Publisher -KeyUsage DigitalSignature `
            -KeyAlgorithm RSA -KeyLength 2048 -HashAlgorithm SHA256 -KeyExportPolicy NonExportable `
            -NotAfter (Get-Date).AddMonths(2) -CertStoreLocation 'Cert:\CurrentUser\My' `
            -TextExtension @('2.5.29.19={text}CA=false')
        try {
            & $SignTool sign /fd SHA256 /s My /sha1 $cert.Thumbprint $signed
            if ($LASTEXITCODE -ne 0) { throw 'Development signing failed.' }
            Export-Certificate -Cert $cert -FilePath $public | Out-Null
        } finally {
            Remove-Item -LiteralPath ("Cert:\CurrentUser\My\" + $cert.Thumbprint) -DeleteKey
        }
        [IO.File]::Move($public, $Certificate)
        try { [IO.File]::Move($signed, $Development) } catch {
            [IO.File]::Delete($Certificate)
            throw
        }
    } finally {
        [IO.File]::Delete($signed)
        [IO.File]::Delete($public)
    }
}
