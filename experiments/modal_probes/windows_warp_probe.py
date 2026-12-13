"""Bounded Modal Windows Sandbox probe: run Leonida on WARP (CPU D3D12).

Stages leonida.exe (perfexp diagnostics build, so LEONIDA_D3D12_WARP exists),
the mesh-draw probe, and DXC runtime files into a scratch volume; mounts the
existing game-assets and play-state volumes read-only; enumerates adapters;
then runs the game headless on the desktop for a bounded window and polls
the Leonida log. Terminates the Sandbox in all paths.
"""

import base64
import time
from datetime import datetime
from pathlib import Path

import modal

app = modal.App("vi-cloud-windows-warp-probe")

ROOT = Path(__file__).resolve().parents[2]
ASSETS = modal.Volume.from_name("victory-game-assets").with_mount_options(read_only=True)
PLAY_STATE = modal.Volume.from_name("vi-cloud-play-state", create_if_missing=False).with_mount_options(
    read_only=True
)
SCRATCH = modal.Volume.from_name("vi-cloud-windows-probe", create_if_missing=True)

UPLOADS = {
    ROOT / "mandy-perfexp/d3d12/target/play/leonida.exe": "/leonida.exe",
    ROOT / "artifacts/bin/mesh_draw_probe.exe": "/mesh_draw_probe.exe",
    ROOT / "artifacts/bin/dxc.exe": "/dxc.exe",
    ROOT / "artifacts/bin/dxcompiler.dll": "/dxcompiler.dll",
    ROOT / "artifacts/bin/dxil.dll": "/dxil.dll",
    ROOT / "artifacts/bin/d3dcompiler_47.dll": "/d3dcompiler_47.dll",
    Path(r"C:\Windows\System32\vcruntime140.dll"): "/vcruntime140.dll",
    Path(r"C:\Windows\System32\msvcp140.dll"): "/msvcp140.dll",
}

# Full VC++ / UCRT runtime set beside the exe: the Sandbox system32 has none.
for _pat in ("api-ms-win-crt-*.dll", "vcruntime140*.dll", "msvcp140*.dll", "concrt140.dll", "ucrtbase.dll"):
    for _p in Path(r"C:\Windows\System32").glob(_pat):
        UPLOADS[_p] = "/" + _p.name

GAME_REL = r"GTA6.Xbox.v1.0.2.1-CYBERLEEK\game_scarlett_master.exe"


def run_ps(sb, script: str, label: str, timeout: int = 300) -> tuple[int, str]:
    print(f"=== {label} ===", flush=True)
    p = sb.exec("powershell", "-NoProfile", "-Command", script, timeout=timeout)
    # SDK: wait() with no args blocks to completion; stdout.read() after.
    code = p.wait()
    out = p.stdout.read()
    print(out[-12000:] if out else "(no stdout)", flush=True)
    print(f"--- {label} exit={code} ---", flush=True)
    return code, out


@app.local_entrypoint()
def main(game_seconds: int = 420, cpu: int = 16, memory_mib: int = 32768):
    evidence = ROOT / "client_v2" / "artifacts" / ("warp-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    evidence.mkdir(parents=True)
    print(f"Evidence directory: {evidence}", flush=True)
    for local in UPLOADS:
        if not local.is_file():
            raise FileNotFoundError(f"missing upload source: {local}")
    print("uploading probe files to scratch volume...", flush=True)
    _core_names = {
        "leonida.exe", "mesh_draw_probe.exe", "dxc.exe", "dxcompiler.dll", "dxil.dll", "d3dcompiler_47.dll",
    }
    core = {k: v for k, v in UPLOADS.items() if k.name in _core_names}
    dlls = {k: v for k, v in UPLOADS.items() if k.name not in _core_names}
    print("runtime dll uploads:", sorted(p.name for p in dlls), flush=True)
    try:
        with SCRATCH.batch_upload() as batch:
            for local, remote in core.items():
                batch.put_file(str(local), remote)
        print("upload core done", flush=True)
    except FileExistsError:
        print("upload core skipped: already in scratch volume", flush=True)
    for local, remote in dlls.items():
        try:
            with SCRATCH.batch_upload() as batch:
                batch.put_file(str(local), remote)
        except FileExistsError:
            pass
    print("upload runtime dlls done", flush=True)

    image = modal.Image.from_name("modal/base/windows-server:latest")
    sb = modal.Sandbox.create(
        app=app,
        image=image,
        cpu=cpu,
        memory=memory_mib,
        timeout=1800,
        volumes={
            "/game_assets": ASSETS,
            "/play_state": PLAY_STATE,
            "/probe": SCRATCH,
        },
        readiness_probe=modal.Probe.with_exec("cmd", "/c", "ver", interval_ms=5000),
    )
    started = time.monotonic()
    try:
        sb.wait_until_ready()
        print(f"sandbox ready after {time.monotonic() - started:.1f}s", flush=True)

        run_ps(
            sb,
            "ver; whoami; "
            "$p = Get-CimInstance Win32_Processor; "
            "$p.Name; 'logical=' + $p.NumberOfLogicalProcessors + ' cores=' + $p.NumberOfCores; "
            "'ramGiB=' + [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1); "
            "Get-PSDrive C | Select-Object @{n='freeGiB';e={[math]::Round($_.Free/1GB,1)}}",
            "identity",
        )

        run_ps(sb, "& C:\\probe\\mesh_draw_probe.exe; 'probeExit=' + $LASTEXITCODE", "mesh_draw_probe", timeout=180)

        def logline(text: str) -> str:
            return f"('{text} ' + (Get-Date -Format o) | Out-File C:\\probe\\stage.log -Append -Encoding utf8); "

        run_ps(
            sb,
            logline("stage_work_start")
            + "New-Item -ItemType Directory -Force C:\\hostcache, C:\\data | Out-Null; "
            "'vcruntimeSys=' + (Test-Path C:\\Windows\\System32\\vcruntime140.dll) + ' msvcpSys=' + (Test-Path C:\\Windows\\System32\\msvcp140.dll); "
            "'vcruntimeExe=' + (Test-Path C:\\probe\\vcruntime140.dll) + ' msvcpExe=' + (Test-Path C:\\probe\\msvcp140.dll); "
            "'d3d12sys=' + (Test-Path C:\\Windows\\System32\\d3d12.dll) + ' dxgiSys=' + (Test-Path C:\\Windows\\System32\\dxgi.dll); "
            + logline("stage_work_done"),
            "stage_work",
            timeout=300,
        )

        env_lines = "\n".join(
            f"$env:{k} = '{v}'"
            for k, v in {
                "LEONIDA_D3D12_WARP": "1",
                "LEONIDA_GAME_DIR": r"C:\game_assets\GTA6.Xbox.v1.0.2.1-CYBERLEEK",
                "LEONIDA_CACHE_DIR": r"C:\cachetest\leonida_local_cache",
                "LEONIDA_DATA_DIR": r"C:\data",
                "LEONIDA_PC_DXC": r"C:\probe\dxc.exe",
                "LEONIDA_WINDOWS_BUILD": "22621",
                "LEONIDA_RESOLUTION": "1920x1080",
                "LEONIDA_XMEM_SECTION_ALLOC": "1",
                "LEONIDA_UNWATCHED_DIFF": "0",
                "LEONIDA_RELAY_RING": "1",
                "LEONIDA_GPU_COMPACT": "1",
                "LEONIDA_BATCH_COPIES": "1",
                "LEONIDA_ASK_COALESCE": "1",
                "LEONIDA_FETCH_CHECK": "0",
                "LEONIDA_LAND_THREADS": "4",
                "LEONIDA_THIN_THREADS": "8",
                "LEONIDA_PAGE_ASK": "0",
                "LEONIDA_TABLES_UNCHANGED": "1",
                "LEONIDA_FAST_BIND": "1",
                "LEONIDA_REMAP_SKIP_SAME": "1",
                "LEONIDA_TEXBACK_RANGE_LOCK": "1",
                "LEONIDA_PORT_GUARD": "1",
                "LEONIDA_PORT_DESCRIPTORS": "1",
                "LEONIDA_FETCH_PARTS": "1",
                "LEONIDA_LAND_SKIP": "1",
                "LEONIDA_MESH_COMPUTE": "1",
                "LEONIDA_RT_AS": "off",
                "LEONIDA_ARENA_MB": "1024",
                "XDG_CACHE_HOME": r"C:\hostcache",
            }.items()
        )
        launch = (
            env_lines
            + "\nRemove-Item C:\\probe\\run.log,C:\\probe\\run.err -ErrorAction SilentlyContinue\n"
            + "$proc = Start-Process C:\\probe\\leonida.exe "
            + "-ArgumentList 'run','C:\\game_assets\\"
            + GAME_REL
            + "','--execute','--console','series-s' "
            + "-WorkingDirectory C:\\probe -RedirectStandardOutput C:\\probe\\run.log "
            + "-RedirectStandardError C:\\probe\\run.err -PassThru\n"
            + "$proc.Id | Set-Content C:\\probe\\game.pid\n"
            + "'launched pid=' + $proc.Id"
        )
        run_ps(
            sb,
            logline("help_start")
            + "& C:\\probe\\leonida.exe --help 2>&1 | Select-Object -First 40; 'helpExit=' + $LASTEXITCODE; "
            + logline("help_done"),
            "leonida_help",
            timeout=120,
        )

        run_ps(
            sb,
            logline("tar_start")
            + "New-Item -ItemType Directory -Force C:\\cachetest | Out-Null; "
            "tar -xf C:\\play_state\\leonida_cache.tar -C C:\\cachetest 2>&1 | Out-File C:\\probe\\tar.log -Encoding utf8; "
            "'tarExit=' + $LASTEXITCODE; Get-Content C:\\probe\\tar.log -Tail 5 -ErrorAction SilentlyContinue; "
            "Get-ChildItem C:\\cachetest | Select-Object Name; "
            + logline("tar_done"),
            "stage_cache_tar",
            timeout=900,
        )

        run_ps(
            sb,
            logline("data_start")
            + "if (Test-Path C:\\play_state\\data) { robocopy C:\\play_state\\data C:\\data /E /NFL /NDL | Out-Null; 'dataCopied' } "
            "else { 'no play_state data dir' }; "
            "'gameExe=' + (Test-Path ('C:\\game_assets\\' + '" + GAME_REL + "')); "
            + logline("data_done"),
            "stage_data",
            timeout=600,
        )

        run_ps(sb, launch, "launch_leonida_warp")

        enter_ps = r"""
$gamePid = [int](Get-Content C:\probe\game.pid)
$shell = New-Object -ComObject WScript.Shell
if (!$shell.AppActivate($gamePid)) { throw "Could not focus Leonida process $gamePid" }
Start-Sleep -Milliseconds 350
$shell.SendKeys('{ENTER}')
'enterSent'
"""
        capture_ps = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$r = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$b = New-Object System.Drawing.Bitmap($r.Width, $r.Height)
$g = [System.Drawing.Graphics]::FromImage($b)
$m = New-Object System.IO.MemoryStream
try {
    $g.CopyFromScreen($r.Location, [System.Drawing.Point]::Empty, $r.Size)
    $b.Save($m, [System.Drawing.Imaging.ImageFormat]::Jpeg)
    [Convert]::ToBase64String($m.ToArray())
} finally { $m.Dispose(); $g.Dispose(); $b.Dispose() }
"""

        def capture(label):
            try:
                process = sb.exec("powershell", "-NoProfile", "-Command", capture_ps, timeout=25)
                payload = process.stdout.read().strip()
                if process.wait() != 0 or not payload:
                    raise RuntimeError(process.stderr.read().strip() or "empty screenshot")
                (evidence / f"{label}.jpg").write_bytes(base64.b64decode(payload, validate=True))
                print(f"Saved {label}.jpg", flush=True)
            except Exception as exc:
                print(f"Screenshot {label} failed: {exc}", flush=True)

        deadline = time.monotonic() + game_seconds
        poll = 0
        sent_at = {60, 180}
        while time.monotonic() < deadline:
            time.sleep(30)
            poll += 1
            elapsed = int(time.monotonic() - started)
            if poll * 30 in sent_at:
                capture(f"before-enter-{poll * 30}")
                if run_ps(sb, enter_ps, f"enter_t{poll * 30}", timeout=30)[0] == 0:
                    time.sleep(4)
            capture(f"desktop-{poll * 30}")
            code, out = run_ps(
                sb,
                "$p = Get-Content C:\\probe\\game.pid -ErrorAction SilentlyContinue; "
                "$alive = $false; if ($p) { $alive = [bool](Get-Process -Id $p -ErrorAction SilentlyContinue) }; "
                "'alive=' + $alive; "
                "Get-ChildItem C:\\probe\\run.log,C:\\probe\\run.err -ErrorAction SilentlyContinue | ForEach-Object { $_.Name + '=' + $_.Length }; "
                "if (Test-Path C:\\probe\\run.log) { '--- stdout tail ---'; Get-Content C:\\probe\\run.log -Tail 25 }; "
                "if (Test-Path C:\\probe\\run.err) { '--- stderr tail ---'; Get-Content C:\\probe\\run.err -Tail 25 }; "
                "if (Test-Path C:\\probe\\stage.log) { '--- stage.log ---'; Get-Content C:\\probe\\stage.log -Tail 10 }",
                f"poll_t{poll * 30}s",
                timeout=120,
            )
            for name in ("run.err", "run.log"):
                proc = sb.exec("powershell", "-NoProfile", "-Command",
                               rf"if (Test-Path C:\probe\{name}) {{ Get-Content C:\probe\{name} -Tail 4000 }}",
                               timeout=30)
                content = proc.stdout.read()
                if proc.wait() == 0 and content:
                    (evidence / f"{poll * 30}-{name}").write_text(content, encoding="utf-8")
            if "alive=False" in out:
                print("game process exited", flush=True)
                break

        run_ps(
            sb,
            "$p = Get-Content C:\\probe\\game.pid -ErrorAction SilentlyContinue; "
            "if ($p) { Stop-Process -Id $p -Force -ErrorAction SilentlyContinue; 'stopped' }; "
            "if (Test-Path C:\\probe\\run.err) { '--- stderr tail ---'; Get-Content C:\\probe\\run.err -Tail 30 }; "
            "'--- application errors last 20 min ---'; "
            "try { Get-WinEvent -FilterHashtable @{LogName='Application'; StartTime=(Get-Date).AddMinutes(-20)} -ErrorAction Stop | "
            "Where-Object { $_.ProviderName -match 'Application Error|SideBySide|Application Hang|.NET Runtime' } | "
            "Select-Object -First 5 | ForEach-Object { $_.TimeCreated; $_.ProviderName; $_.Message } } catch { 'eventlog: ' + $_.Exception.Message }",
            "stop_game",
            timeout=120,
        )
    finally:
        sb.terminate()
        print(f"sandbox terminated after {time.monotonic() - started:.1f}s", flush=True)
