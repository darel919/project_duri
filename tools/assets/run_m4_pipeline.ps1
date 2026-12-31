param(
    [switch]$BuildWorld,
    [switch]$ValidateOnly
)

if ($BuildWorld -and $ValidateOnly) {
    throw 'BuildWorld and ValidateOnly cannot be combined.'
}

$toolsRoot = if ($env:PROJECT_DURI_M4_TOOLS) { $env:PROJECT_DURI_M4_TOOLS } else { Join-Path $env:TEMP 'project-duri-m4-tools-v1' }
$meshPackDirectory = Join-Path $toolsRoot 'gltfpack'
$meshPack = Join-Path $meshPackDirectory 'gltfpack.exe'
$meshPackArchive = Join-Path $toolsRoot 'gltfpack-windows.zip'
$ktxDirectory = Join-Path $toolsRoot 'ktx'
$toktx = Join-Path $ktxDirectory 'bin\toktx.exe'
$ktx2check = Join-Path $ktxDirectory 'bin\ktx2check.exe'
$ktxInstaller = Join-Path $toolsRoot 'KTX-Software-4.4.2-Windows-x64.exe'
$separator = '/'
$httpsHost = 'https:' + $separator + $separator + 'github.com'

New-Item -ItemType Directory -Path $toolsRoot -Force | Out-Null

if (-not (Test-Path -LiteralPath $meshPack)) {
    if (-not (Test-Path -LiteralPath $meshPackArchive)) {
        Invoke-WebRequest -Uri "$httpsHost/zeux/meshoptimizer/releases/download/v1.3/gltfpack-windows.zip" -OutFile $meshPackArchive
    }
    $meshPackHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $meshPackArchive).Hash.ToLowerInvariant()
    if ($meshPackHash -ne 'f6e9c09d66af23da3da71b86f0652d2413e81c734e0aecd1cd3d0e6e6e8645c0') {
        throw "gltfpack release checksum mismatch: $meshPackHash"
    }
    Expand-Archive -LiteralPath $meshPackArchive -DestinationPath $meshPackDirectory -Force
}

if (-not (Test-Path -LiteralPath $toktx) -or -not (Test-Path -LiteralPath $ktx2check)) {
    if (-not (Test-Path -LiteralPath $ktxInstaller)) {
        Invoke-WebRequest -Uri "$httpsHost/KhronosGroup/KTX-Software/releases/download/v4.4.2/KTX-Software-4.4.2-Windows-x64.exe" -OutFile $ktxInstaller
    }
    $ktxHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $ktxInstaller).Hash.ToLowerInvariant()
    if ($ktxHash -ne '1f323b0fec19794f5e6c0425a61d4b1da396872a10be862d105f4f4b2d2957fe') {
        throw "KTX Software release checksum mismatch: $ktxHash"
    }
    New-Item -ItemType Directory -Path $ktxDirectory -Force | Out-Null
    $process = Start-Process -FilePath $ktxInstaller -ArgumentList @('/S', "/D=$ktxDirectory") -Wait -PassThru -WindowStyle Hidden
    if ($process.ExitCode -ne 0) {
        throw "KTX Software installation failed with exit code $($process.ExitCode)"
    }
}

if (-not (Test-Path -LiteralPath $meshPack) -or -not (Test-Path -LiteralPath $toktx) -or -not (Test-Path -LiteralPath $ktx2check)) {
    throw 'M4 tools were not installed into the temporary tools directory.'
}

$meshPackBinaryHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $meshPack).Hash.ToLowerInvariant()
$toktxBinaryHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $toktx).Hash.ToLowerInvariant()
$ktx2checkBinaryHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $ktx2check).Hash.ToLowerInvariant()
if ($meshPackBinaryHash -ne 'a082a0db2332908133100332caeeddaa304afcf5e8094adc755ebdea8c720984') {
    throw "gltfpack binary checksum mismatch: $meshPackBinaryHash"
}
if ($toktxBinaryHash -ne 'd6de473e340d1ad643146945c49b223e3ec7bc7a8a48b3f5f7698690f8eca5d5') {
    throw "toktx binary checksum mismatch: $toktxBinaryHash"
}
if ($ktx2checkBinaryHash -ne '170e5d447796d312f65d58a4aea3437a9b31732c4dc26ce9f852c7e52c4a9d95') {
    throw "ktx2check binary checksum mismatch: $ktx2checkBinaryHash"
}

$env:GLTFPACK = $meshPack
$env:TOKTX = $toktx
$env:KTX2CHECK = $ktx2check

if ($BuildWorld) {
    & python (Join-Path $PSScriptRoot 'build_world.py')
    if ($LASTEXITCODE -ne 0) {
        throw "build_world.py failed with exit code $LASTEXITCODE"
    }
}

if (-not $ValidateOnly) {
    & python (Join-Path $PSScriptRoot 'compress_assets.py')
    if ($LASTEXITCODE -ne 0) {
        throw "compress_assets.py failed with exit code $LASTEXITCODE"
    }
}

& python (Join-Path $PSScriptRoot 'validate_assets.py')
if ($LASTEXITCODE -ne 0) {
    throw "validate_assets.py failed with exit code $LASTEXITCODE"
}
