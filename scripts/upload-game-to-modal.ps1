param(
    [string]$Source = '',
    [string]$Profile = $env:MODAL_PROFILE,
    [string]$Distro = 'Ubuntu',
    [ValidateRange(0, 1000000)][int]$LimitKiB = 0,
    [ValidateSet(1, 2, 3, 4, 6)][int]$Workers = 1,
    [switch]$Verify,
    [switch]$Foreground,
    [switch]$Pause,
    [switch]$Status
)

$ErrorActionPreference = 'Stop'
$state = Join-Path $PSScriptRoot 'artifacts\modal-rsync'
New-Item -ItemType Directory -Force -Path $state | Out-Null
$pidFile = Join-Path $state 'worker.pid'
$pauseFile = Join-Path $state 'pause'
$log = Join-Path $state 'upload.log'
$errLog = Join-Path $state 'upload.stderr.log'
$worker = if (Test-Path -LiteralPath $pidFile) {
    Get-Process -Id ([int](Get-Content -LiteralPath $pidFile -Raw)) -ErrorAction SilentlyContinue |
        Where-Object ProcessName -eq 'python'
}
if ($Status) {
    if ($worker) { 'Background uploader running.' } else { 'Background uploader stopped.' }
    foreach ($file in $log, $errLog) {
        if (Test-Path -LiteralPath $file) { Get-Content -LiteralPath $file -Tail 8 }
    }
    return
}
if ($Pause) {
    if ($worker) {
        New-Item -ItemType File -Force -Path $pauseFile | Out-Null
        'Pause requested. Use -Status to check when the worker has stopped.'
    } else { 'Background uploader is already stopped.' }
    return
}
if ($worker) { throw 'The background uploader is already running. Use -Status or -Pause.' }
if (-not $Verify -and -not $Source) { throw 'Pass -Source <folder with your own game files> (see README.md).' }
$arguments = @('--distro', $Distro, '--source', $Source, '--limit-kib', $LimitKiB)
if ($Profile) { $arguments = @('--profile', $Profile) + $arguments }
$arguments += @('--workers', $Workers)
if ($Verify) { $arguments += '--verify' }
$script = Join-Path $PSScriptRoot 'modal_rsync_upload.py'
if ($Foreground -or $Verify) {
    & python -u $script @arguments
    exit $LASTEXITCODE
}
if (-not (Test-Path -LiteralPath $Source -PathType Container)) { throw "Source folder not found: $Source" }
if (Test-Path -LiteralPath $pauseFile) { Remove-Item -LiteralPath $pauseFile }
$arguments += @('--pause-file', $pauseFile)
$command = (@('-u', $script) + $arguments | ForEach-Object {
    if ($_ -match '["\r\n]') { throw 'Upload arguments cannot contain quotes or newlines.' }
    '"' + ($_ -replace '(\\+)$', '$1$1') + '"'
}) -join ' '
$worker = Start-Process -FilePath (Get-Command python.exe).Source -ArgumentList $command -WindowStyle Hidden `
    -RedirectStandardOutput $log -RedirectStandardError $errLog -PassThru
$worker.Id | Set-Content -LiteralPath $pidFile
"Background uploader started. Log: $log"
