# Encode tools/assets/_sfx_wav/*.wav to mono AAC .m4a (48 kbps, 48 kHz) in public/assets/block1/sfx/
# using built-in Windows Media Foundation (WinRT MediaTranscoder) - zero ffmpeg dependency.

$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
$asTaskActionWithProgress = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncActionWithProgress`1'
})[0]

function Await-Op($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}

function Await-ActionProgress($WinRtTask, $ProgressType) {
    $netTask = $asTaskActionWithProgress.MakeGenericMethod($ProgressType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
}

[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.StorageFolder, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.CreationCollisionOption, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Transcoding.MediaTranscoder, Windows.Media.Transcoding, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Transcoding.PrepareTranscodeResult, Windows.Media.Transcoding, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.MediaProperties.MediaEncodingProfile, Windows.Media.MediaProperties, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.MediaProperties.AudioEncodingQuality, Windows.Media.MediaProperties, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.MediaProperties.AudioEncodingProperties, Windows.Media.MediaProperties, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.MediaProperties.ContainerEncodingProperties, Windows.Media.MediaProperties, ContentType=WindowsRuntime] | Out-Null

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$wavDir = Join-Path $PSScriptRoot '_sfx_wav'
$outDir = Join-Path $repoRoot 'public\assets\block1\sfx'
New-Item -ItemType Directory -Force -Path $outDir | Out-Null

$destFolder = Await-Op ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync($outDir)) ([Windows.Storage.StorageFolder])
$transcoder = New-Object Windows.Media.Transcoding.MediaTranscoder

$wavs = Get-ChildItem -Path $wavDir -Filter '*.wav' | Sort-Object Name
if (-not $wavs) {
    throw "No WAV files found in $wavDir"
}

foreach ($wav in $wavs) {
    $base = [System.IO.Path]::GetFileNameWithoutExtension($wav.Name)
    $outName = "$base.m4a"
    $srcFile = Await-Op ([Windows.Storage.StorageFile]::GetFileFromPathAsync($wav.FullName)) ([Windows.Storage.StorageFile])
    $dstFile = Await-Op ($destFolder.CreateFileAsync($outName, [Windows.Storage.CreationCollisionOption]::ReplaceExisting)) ([Windows.Storage.StorageFile])

    # Explicit mono AAC-LC 48 kbps 48 kHz profile in MPEG-4 container
    $profile = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateM4a([Windows.Media.MediaProperties.AudioEncodingQuality]::Low)
    $profile.Audio = [Windows.Media.MediaProperties.AudioEncodingProperties]::CreateAac(48000, 1, 48000)

    $prep = Await-Op ($transcoder.PrepareFileTranscodeAsync($srcFile, $dstFile, $profile)) ([Windows.Media.Transcoding.PrepareTranscodeResult])
    if (-not $prep.CanTranscode) {
        throw "Cannot transcode $($wav.Name): $($prep.FailureReason)"
    }
    Await-ActionProgress ($prep.TranscodeAsync()) ([double])

    $info = Get-Item (Join-Path $outDir $outName)
    Write-Host ("encoded {0,-20} {1,6} bytes" -f $outName, $info.Length)
}
