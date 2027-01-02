param(
    [switch]$BuildWorld,
    [switch]$ValidateOnly
)

if ($BuildWorld -and $ValidateOnly) {
    throw 'BuildWorld and ValidateOnly cannot be combined.'
}

$toolsRoot = if ($env:PROJECT_DURI_M4_TOOLS) { $env:PROJECT_DURI_M4_TOOLS } else { Join-Path $env:TEMP 'project-duri-m4-tools-v1' }
$meshPackDirectory = Join-Path $toolsRoot 'gltfpack'
$onWindows = [System.Environment]::OSVersion.Platform -eq [System.PlatformID]::Win32NT
$meshPackName = if ($onWindows) { 'gltfpack.exe' } else { 'gltfpack' }
$meshPack = Join-Path $meshPackDirectory $meshPackName
$meshPackArchiveName = if ($onWindows) { 'gltfpack-windows.zip' } else { 'gltfpack-ubuntu.zip' }
$meshPackArchive = Join-Path $toolsRoot $meshPackArchiveName
$ktxDirectory = Join-Path $toolsRoot 'ktx'
$ktxBinaryName = if ($onWindows) { 'toktx.exe' } else { 'toktx' }
$ktxCheckName = if ($onWindows) { 'ktx2check.exe' } else { 'ktx2check' }
$toktx = Join-Path $ktxDirectory (Join-Path 'bin' $ktxBinaryName)
$ktx2check = Join-Path $ktxDirectory (Join-Path 'bin' $ktxCheckName)
$ktxInstallerName = if ($onWindows) { 'KTX-Software-4.4.2-Windows-x64.exe' } else { 'KTX-Software-4.4.2-Linux-x86_64.tar.bz2' }
$ktxInstaller = Join-Path $toolsRoot $ktxInstallerName
$separator = '/'
$httpsHost = 'https:' + $separator + $separator + 'github.com'

New-Item -ItemType Directory -Path $toolsRoot -Force | Out-Null

if (-not (Test-Path -LiteralPath $meshPack)) {
    if (-not (Test-Path -LiteralPath $meshPackArchive)) {
        Invoke-WebRequest -Uri "$httpsHost/zeux/meshoptimizer/releases/download/v1.3/$meshPackArchiveName" -OutFile $meshPackArchive
    }
    $meshPackHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $meshPackArchive).Hash.ToLowerInvariant()
    $expectedMeshPackHash = if ($onWindows) { 'f6e9c09d66af23da3da71b86f0652d2413e81c734e0aecd1cd3d0e6e6e8645c0' } else { '0666d9dc40d60fe5b9a45f3fc24f8e6ca87112974bd5de9ca57152aa13d06017' }
    if ($meshPackHash -ne $expectedMeshPackHash) {
        throw "gltfpack release checksum mismatch: $meshPackHash"
    }
    Expand-Archive -LiteralPath $meshPackArchive -DestinationPath $meshPackDirectory -Force
    if (-not $onWindows) {
        & chmod +x $meshPack
        if ($LASTEXITCODE -ne 0) {
            throw "gltfpack executable permission setup failed with exit code $LASTEXITCODE"
        }
    }
}

if (-not (Test-Path -LiteralPath $toktx) -or -not (Test-Path -LiteralPath $ktx2check)) {
    if (-not (Test-Path -LiteralPath $ktxInstaller)) {
        Invoke-WebRequest -Uri "$httpsHost/KhronosGroup/KTX-Software/releases/download/v4.4.2/$ktxInstallerName" -OutFile $ktxInstaller
    }
    $ktxHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $ktxInstaller).Hash.ToLowerInvariant()
    $expectedKtxHash = if ($onWindows) { '1f323b0fec19794f5e6c0425a61d4b1da396872a10be862d105f4f4b2d2957fe' } else { 'a8781bad05f9624edbf910b7f258cd0a4ba7d3e63b49ecc0a0ab440bf6a0a245' }
    if ($ktxHash -ne $expectedKtxHash) {
        throw "KTX Software release checksum mismatch: $ktxHash"
    }
    New-Item -ItemType Directory -Path $ktxDirectory -Force | Out-Null
    if ($onWindows) {
        $process = Start-Process -FilePath $ktxInstaller -ArgumentList @('/S', "/D=$ktxDirectory") -Wait -PassThru -WindowStyle Hidden
        if ($process.ExitCode -ne 0) {
            throw "KTX Software installation failed with exit code $($process.ExitCode)"
        }
    } else {
        & tar -xjf $ktxInstaller -C $ktxDirectory --strip-components=1
        if ($LASTEXITCODE -ne 0) {
            throw "KTX Software extraction failed with exit code $LASTEXITCODE"
        }
        & chmod +x $toktx $ktx2check
        if ($LASTEXITCODE -ne 0) {
            throw "KTX Software executable permission setup failed with exit code $LASTEXITCODE"
        }
    }
}

if (-not (Test-Path -LiteralPath $meshPack) -or -not (Test-Path -LiteralPath $toktx) -or -not (Test-Path -LiteralPath $ktx2check)) {
    throw 'M4 tools were not installed into the temporary tools directory.'
}

$meshPackBinaryHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $meshPack).Hash.ToLowerInvariant()
$toktxBinaryHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $toktx).Hash.ToLowerInvariant()
$ktx2checkBinaryHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $ktx2check).Hash.ToLowerInvariant()
$expectedMeshPackBinaryHash = if ($onWindows) { 'a082a0db2332908133100332caeeddaa304afcf5e8094adc755ebdea8c720984' } else { '595441045457bf3d069ec14fa807b1034d324db003bd66ac6377977cc11e7da3' }
$expectedToktxBinaryHash = if ($onWindows) { 'd6de473e340d1ad643146945c49b223e3ec7bc7a8a48b3f5f7698690f8eca5d5' } else { '2a11939550fcc2d9b324c66d08f756ce3f512c8a02f6f5b03885e1a8b28f67f4' }
$expectedKtx2checkBinaryHash = if ($onWindows) { '170e5d447796d312f65d58a4aea3437a9b31732c4dc26ce9f852c7e52c4a9d95' } else { '96f377b2602c0e7762522414b49576d6a797cbad47976ca733905558eee1cda7' }
if ($meshPackBinaryHash -ne $expectedMeshPackBinaryHash) {
    throw "gltfpack binary checksum mismatch: $meshPackBinaryHash"
}
if ($toktxBinaryHash -ne $expectedToktxBinaryHash) {
    throw "toktx binary checksum mismatch: $toktxBinaryHash"
}
if ($ktx2checkBinaryHash -ne $expectedKtx2checkBinaryHash) {
    throw "ktx2check binary checksum mismatch: $ktx2checkBinaryHash"
}

$env:GLTFPACK = $meshPack
$env:TOKTX = $toktx
$env:KTX2CHECK = $ktx2check
$pythonCommand = if (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { 'python3' }

if ($BuildWorld) {
    & $pythonCommand (Join-Path $PSScriptRoot 'build_world.py')
    if ($LASTEXITCODE -ne 0) {
        throw "build_world.py failed with exit code $LASTEXITCODE"
    }
}

if (-not $ValidateOnly) {
    & $pythonCommand (Join-Path $PSScriptRoot 'compress_assets.py')
    if ($LASTEXITCODE -ne 0) {
        throw "compress_assets.py failed with exit code $LASTEXITCODE"
    }
}

& $pythonCommand (Join-Path $PSScriptRoot 'validate_assets.py')
if ($LASTEXITCODE -ne 0) {
    throw "validate_assets.py failed with exit code $LASTEXITCODE"
}
