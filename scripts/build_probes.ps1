$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$vswhere = 'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe'
$installation = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $installation) { throw 'Visual Studio C++ tools were not found' }
$vcvars = Join-Path $installation 'VC\Auxiliary\Build\vcvars64.bat'
$batchPath = Join-Path $projectRoot 'artifacts\build_probes.cmd'
New-Item -ItemType Directory -Force -Path (Join-Path $projectRoot 'artifacts\bin') | Out-Null
$content = "@echo off`r`ncall `"$vcvars`" >nul`r`nif errorlevel 1 exit /b 1`r`n"
foreach ($name in @('victory_compat_probe', 'mesh_draw_probe')) {
    $probeDir = Join-Path $projectRoot 'experiments\rendering_probes'
    $sourcePath = Join-Path $probeDir "$name.cpp"
    $binaryPath = Join-Path $projectRoot "artifacts\bin\$name.exe"
    $objectPath = Join-Path $projectRoot "artifacts\bin\$name.obj"
    $content += "cl /nologo /EHsc /O2 /std:c++17 /I`"$probeDir`" `"$sourcePath`" /Fe:`"$binaryPath`" /Fo:`"$objectPath`" /link d3d12.lib dxgi.lib dxguid.lib user32.lib`r`nif errorlevel 1 exit /b 1`r`n"
}
[System.IO.File]::WriteAllText($batchPath, $content)
& cmd.exe /d /c $batchPath
if ($LASTEXITCODE -ne 0) { throw "Probe build failed: $LASTEXITCODE" }
