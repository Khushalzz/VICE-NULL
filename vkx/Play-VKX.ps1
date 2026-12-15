[CmdletBinding()]
param(
    [ValidateRange(1,3300)][int]$Duration = 1800,
    [ValidateRange(1000,80000)][int]$Bitrate = 16000,
    [ValidateSet("L40S","L4")][string]$Gpu = "L40S",
    [ValidateRange(1,64)][int]$Cpu = 12,
    [ValidateRange(4096,131072)][int]$Memory = 16384,
    [string]$Profile = $env:MODAL_PROFILE,
    [string]$Region = $env:VI_CLOUD_REGION,
    [string]$VkxSet = "",
    [switch]$Fullscreen,
    [switch]$Prepare58,
    [switch]$GuardDescriptors,
    [switch]$Check
)
$ErrorActionPreference = "Stop"
$profileArgs = if ($Profile) { @("--profile", $Profile) } else { @() }
$settings = @{
    PYTHONUTF8 = "1"
    MODAL_PROFILE = $Profile
    VI_CLOUD_VKX = "1"
    VI_VKX_DESCRIPTOR_GUARD = [string][int]$GuardDescriptors.IsPresent
    VI_VKX_SET = $VkxSet
    VI_CLOUD_PLAY_GPU = $Gpu
    VI_CLOUD_PLAY_CPU = [string]$Cpu
    VI_CLOUD_PLAY_MEMORY = [string]$Memory
    VI_CLOUD_REGION = $Region
    VI_CLOUD_ENCODER = "nvenc"
    VI_CLOUD_LAVAPIPE = "0"
}
$previous = @{}
$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $repoRoot
try {
    foreach ($name in $settings.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
        [Environment]::SetEnvironmentVariable($name, $settings[$name], "Process")
    }
    $python = (Get-Command python.exe -CommandType Application | Select-Object -First 1).Source
    $preflightArgs = @("vkx/vkx_preflight.py")
    if (-not $Check) { $preflightArgs += "--online" }
    & $python @preflightArgs
    if ($LASTEXITCODE -ne 0) { throw "VKX preflight failed. No GPU started." }
    if ($Prepare58) {
        Write-Host "Prepare with 58 threads on 60 CPUs, then start lazy play."
        if ($Check) {
            & $python -m modal run @profileArgs vkx/prepare_vkx.py::compile_shaders --help
            if ($LASTEXITCODE -ne 0) { throw "Prepare command check failed." }
            return
        }
        $active = & $python -m modal container list @profileArgs --json
        if ($LASTEXITCODE -ne 0) { throw "Could not verify active containers." }
        if (($active | ConvertFrom-Json) | Where-Object { $_.app_name -in "vi-cloud-vkx-prepare","vi-cloud-v2" }) {
            throw "An existing prepare or player is running. Wait for it to finish before starting another."
        }
        & $python -u -m modal run @profileArgs vkx/prepare_vkx.py::compile_shaders
        if ($LASTEXITCODE -ne 0) { throw "Preparation did not finish. Player was not started." }
    }
    if ($Check) { return }
    $launch = @("-u","-m","modal","run") + $profileArgs + @(
        "stream_server.py","--app-kind","nativ64","--mode","play","--record-play",
        "--duration",$Duration,"--width","1920","--height","1080","--fps","60","--bitrate-kbps",$Bitrate)
    if ($VkxSet) { $launch += @("--victory-set", $VkxSet) }
    if ($Fullscreen) { $launch += "--fullscreen" }
    & $python @launch
    if ($LASTEXITCODE -ne 0) { throw "VKX session failed (exit $LASTEXITCODE)." }
} finally {
    foreach ($name in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($name, $previous[$name], "Process")
    }
    Pop-Location
}
