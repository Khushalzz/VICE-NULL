"""Bounded Mandy/Leonida trial on A100-80GB: no NVENC, no player, Xvfb Present only.

Matched to L40S run-7lrw0lj_ settings (1920x1080, stretch, frame-gen off,
LAND_THREADS=4, THIN_THREADS=8). Warmup excluded from the measured window.
YourModalProfile profile only: run with MODAL_PROFILE=your-modal-profile and
VI_CLOUD_MANIFEST=runtime_manifest.json, VI_CLOUD_MANDY_CHANNEL=exp.
"""

import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

import modal

HERE = Path(__file__).resolve().parent
sys_path_added = False
app = modal.App("vi-cloud-mandy-a100-trial")

# cloud_runtime must be imported with its manifest env already set locally.
import sys
sys.path.insert(0, str(HERE.parent))
from cloud_runtime import fingerprint, image, prepare_runtime, wine_environment  # noqa: E402

ASSETS = modal.Volume.from_name("victory-game-assets").with_mount_options(read_only=True)
STATE = modal.Volume.from_name("vi-cloud-play-state", create_if_missing=True)
RUNTIME = Path("/tmp/vi_cloud_v2")
GAME_STATE = Path("/tmp/vi_cloud_v2_game")
ASSET_ROOT = Path("/game_assets")
WARMUP_S = 180
MEASURE_S = 180


def _stage(tar_path, local_dir):
    local_dir.mkdir(parents=True, exist_ok=True)
    if tar_path.is_file():
        subprocess.run(["tar", "-xf", str(tar_path), "-C", str(local_dir.parent)], check=True)
        print(f"STAGED {tar_path.name} -> {local_dir}", flush=True)
    else:
        print(f"STAGE_EMPTY {tar_path.name} (cold cache)", flush=True)


def _pack(local_dir, tar_path):
    tar_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tar_path.parent / (tar_path.name + ".tmp")
    subprocess.run(["tar", "-cf", str(tmp), "-C", str(local_dir.parent), local_dir.name], check=True)
    tmp.replace(tar_path)
    print(f"PACKED {tar_path} size={tar_path.stat().st_size}", flush=True)


@app.function(
    image=image,
    gpu="A100-80GB",
    cpu=32,
    memory=65536,
    timeout=1200,
    retries=0,
    volumes={str(ASSET_ROOT): ASSETS, str(GAME_STATE): STATE},
)
def trial():
    from cloud_runtime import fingerprint, prepare_runtime, wine_environment  # noqa: F401  (image ships the module)

    target = ASSET_ROOT / "GTA6.Xbox.v1.0.2.1-CYBERLEEK/game_scarlett_master.exe"
    if not target.is_file():
        raise RuntimeError(f"Missing authorized game executable {target}")
    prepare_runtime(str(RUNTIME))
    print("RUNTIME=" + json.dumps(fingerprint(RUNTIME), sort_keys=True), flush=True)
    gpu_line = subprocess.run(
        ["nvidia-smi", "--query-gpu=name,memory.total,driver_version,compute_cap",
         "--format=csv,noheader"], capture_output=True, text=True, check=True).stdout.strip()
    print(f"GPU={gpu_line}", flush=True)
    cpuinfo = Path("/proc/cpuinfo").read_text(errors="replace").splitlines()
    cpu_fields = {}
    for line in cpuinfo:
        if ":" in line and not cpu_fields:
            k, v = line.split(":", 1)
            cpu_fields[k.strip()] = v.strip()
        if line.startswith("model name") and "model_name" not in cpu_fields:
            cpu_fields["model_name"] = line.split(":", 1)[1].strip()
        if cpu_fields.get("_done"):
            break
        if len(cpu_fields) >= 6 and "model_name" in cpu_fields:
            cpu_fields["_done"] = True
    print(f"CPU_FIELDS={ {k: cpu_fields[k] for k in list(cpu_fields)[:8] if k != '_done'} }", flush=True)
    print(f"CPU_COUNT={os.cpu_count()} NPROC={subprocess.run(['nproc'],capture_output=True,text=True).stdout.strip()}", flush=True)
    print(f"LEONIDA_SHA256={__import__('hashlib').sha256((RUNTIME/'leonida.exe').read_bytes()).hexdigest()}", flush=True)

    GAME_STATE.mkdir(parents=True, exist_ok=True)
    (GAME_STATE / "data").mkdir(parents=True, exist_ok=True)
    host_cache = Path("/tmp/leonida_host_cache")
    leonida_cache = Path("/tmp/leonida_local_cache")
    host_tar = GAME_STATE / "host_shader_cache_a100-80gb.tar"
    cache_tar = GAME_STATE / "leonida_cache.tar"
    _stage(host_tar, host_cache)
    _stage(cache_tar, leonida_cache)

    xvfb = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "1920x1080x24", "-nolisten", "tcp"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    xenv = {"DISPLAY": ":99", "PATH": os.environ["PATH"]}
    wm = subprocess.Popen(["openbox"], env=xenv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)
    input_daemon = subprocess.Popen(["/usr/local/bin/vi_input_daemon"], stdin=subprocess.PIPE,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=xenv, text=True, bufsize=1)
    print("INPUT_DAEMON:", input_daemon.stdout.readline().strip(), flush=True)
    daemon_lock = threading.Lock()

    def press_return():
        with daemon_lock:
            input_daemon.stdin.write("K 1 Return\n")
            input_daemon.stdin.flush()
        time.sleep(0.3)
        with daemon_lock:
            input_daemon.stdin.write("K 0 Return\n")
            input_daemon.stdin.flush()

    def grab(path):
        r = subprocess.run(["ffmpeg", "-y", "-f", "x11grab", "-video_size", "1920x1080",
                            "-i", ":99", "-frames:v", "1", "-q:v", "4", str(path)],
                           capture_output=True, text=True, timeout=30)
        print(f"GRAB {path} rc={r.returncode}", flush=True)
        return Path(path).read_bytes() if Path(path).is_file() else b""

    pa_conf = RUNTIME / "pa.conf"
    pa_conf.write_text(
        "load-module module-null-sink sink_name=vi_audio sink_properties=device.description=VI_Audio\n"
        "load-module module-native-protocol-unix\nset-default-sink vi_audio\n")
    pa_env = os.environ.copy()
    pa_env["PULSE_RUNTIME_PATH"] = str(RUNTIME / "pulse")
    os.makedirs(pa_env["PULSE_RUNTIME_PATH"], exist_ok=True)
    pa = subprocess.Popen(["pulseaudio", "--daemonize=no", "--exit-idle-time=-1", "--disallow-exit", "-n", "-F", str(pa_conf)],
                          env=pa_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)

    app_env = wine_environment(str(RUNTIME))
    # No NVENC/player: present to the real Xvfb window, no WSI FIFO bypass.
    app_env.pop("WSI_BYPASS_X11", None)
    app_env.pop("WSI_RAW_PIPE", None)
    app_env.pop("WSI_TARGET_FPS", None)
    app_env["PULSE_RUNTIME_PATH"] = pa_env["PULSE_RUNTIME_PATH"]
    app_env["PULSE_SERVER"] = f"unix:{pa_env['PULSE_RUNTIME_PATH']}/native"
    app_env["PULSE_SINK"] = "vi_audio"

    win_path = "Z:" + str(target).replace("/", "\\")
    app_env.update(
        LEONIDA_GAME_DIR="Z:" + str(target.parent).replace("/", "\\"),
        LEONIDA_CACHE_DIR="Z:" + str(leonida_cache).replace("/", "\\"),
        LEONIDA_DATA_DIR="Z:" + str(GAME_STATE / "data").replace("/", "\\"),
        LEONIDA_PC_DXC=app_env["VICTORY_PC_DXC"],
        LEONIDA_WINDOWS_BUILD="22621",
        XDG_CACHE_HOME=str(host_cache),
        VKD3D_SHADER_CACHE_PATH="Z:" + str(host_cache).replace("/", "\\"),
        __GL_SHADER_DISK_CACHE_PATH=str(host_cache),
        __GL_SHADER_DISK_CACHE_SIZE="2147483648",
        LEONIDA_RESOLUTION="1920x1080",
        LEONIDA_RENDER_SCALE="1",
        LEONIDA_RENDER_SCALE_MIN="1",
        LEONIDA_OWN_UPSCALER="0",
        LEONIDA_UPSCALE="stretch",
        LEONIDA_FRAME_GEN="",
        LEONIDA_FSR_FRAMEGEN="",
        LEONIDA_MENU_FRAMEGEN="",
        LEONIDA_MENU_SMOOTH_MOTION="0",
        LEONIDA_BVH_MISS="1",
        LEONIDA_CARD_BUFFERS="1",
        LEONIDA_CARD_BUFFERS_MIN_MB="1",
        LEONIDA_CARD_BUFFERS_MIN_KB="64",
        LEONIDA_CARD_BUFFERS_MB="1536",
        LEONIDA_LAND_THREADS="4",
        LEONIDA_FETCH_PARTS="1",
        LEONIDA_LAND_SKIP="1",
        LEONIDA_PAGE_ASK="0",
        LEONIDA_EVENT_MEMORY="1",
        LEONIDA_HOLES_KEPT="all",
        LEONIDA_HOLES_LOOK_EVERY="8",
        LEONIDA_WATCH_OPEN_FAST="1",
        LEONIDA_ALLOCATOR_TRIM="0",
        LEONIDA_WAIT_RESIDENT="0",
        LEONIDA_NONCOHERENT_NO_BACK="1",
        LEONIDA_TABLES_UNCHANGED="1",
        LEONIDA_FAST_BIND="1",
        LEONIDA_DRIVER_CACHE_TRIM="1",
        LEONIDA_ASYNC_PRELUDES="1",
        LEONIDA_COPY_RANGE_SEARCH="1",
        LEONIDA_REMAP_SKIP_SAME="1",
        LEONIDA_TEXBACK_RANGE_LOCK="1",
        LEONIDA_QUEUE_SUSPEND="1",
        LEONIDA_HWRT_BLAS_DIRECT="1",
        LEONIDA_DSTORAGE_ALIAS_REFRESH="1",
        LEONIDA_HWRT_FREED_GATHERED_SCATTER="1",
        LEONIDA_TITLE_AFFINITY_FREE="1",
        LEONIDA_TITLE_PRIORITY_MAX="0",
        LEONIDA_SUBRENDER_WORKERS="8",
        LEONIDA_PIPELINE_PREFETCH="1",
        LEONIDA_SCREEN_EARLY="1",
        LEONIDA_PIPELINE_SIBLINGS="1",
        LEONIDA_PIPELINE_BOOK="1",
        LEONIDA_FIRST_START_TRIED="1",
        LEONIDA_REFLEX="0",
        LEONIDA_TEXTURE_STAGE_MS="24",
        LEONIDA_TEXTURE_FRAME_MS="8",
        LEONIDA_INDEX_HEAP_SPANS="1",
        LEONIDA_INDIRECT_BATCH="4",
        LEONIDA_STORE_BESIDE="1",
        LEONIDA_ALIAS_DIRECT="1",
        LEONIDA_PORT_GUARD="1",
        LEONIDA_PORT_DESCRIPTORS="1",
        LEONIDA_COPY_SCOPED="1",
        LEONIDA_COPY_BACK="1",
        LEONIDA_WIDE_BACK="1",
        LEONIDA_CARD_STEPS="2",
        LEONIDA_RELAY="2",
        LEONIDA_RELAY_COPY="1",
        LEONIDA_CARD_AWAKE="0",
        LEONIDA_CARD_REHASH_RUNS="1",
        LEONIDA_JOIN_COPIES="1",
        LEONIDA_INDIRECT_WINDOW="1",
        LEONIDA_FETCH_CHECK="1",
        LEONIDA_QUICK_FIND_WINDOWS="1",
        LEONIDA_THIN="1",
        LEONIDA_JOIN_PARTS="8",
        LEONIDA_UPLOAD_AHEAD="1",
        LEONIDA_THIN_THREADS="8",
        LEONIDA_AHEAD_SPLIT="1",
        LEONIDA_MWAITX_WAIT="2",
        LEONIDA_BASE_LEVEL_MEMO="1",
        LEONIDA_HEAP_SYNC_COALESCE="1",
        LEONIDA_VALUE_BOOK_LAZY="1",
        LEONIDA_BARRIER_MERGE="1",
        LEONIDA_SKIP_MASKED_OUT="1",
        LEONIDA_TEXTURE_HASH_BACKOFF="1",
        LEONIDA_TEXTURE_NO_WAIT="1",
        LEONIDA_DYNAMIC_SLOTS="393216",
        LEONIDA_KEYBOARD="1",
        LEONIDA_KBM_BINDS="foot:X=X;both:Q=RB",
        LEONIDA_PIPELINE_WAIT_MS="10000",
        LEONIDA_SECTION_MB="16",
        LEONIDA_FILL_TITLE="1",
        LEONIDA_PLACED_TITLE="1",
        LEONIDA_WC_NO_BACK="1",
        LEONIDA_MEMORY_MAP="0",
        LEONIDA_COMPOSE="1",
        LEONIDA_NAN_SCRUB="1",
        LEONIDA_AMBIENT="0.8",
        LEONIDA_AMBIENT_AIR="1.5",
        LEONIDA_AMBIENT_MOST="2",
        LEONIDA_AMBIENT_ALPHA="4",
        LEONIDA_REFLECT_MOST="0.5",
        LEONIDA_SAMPLE_MASK="1",
        LEONIDA_LDS_BOUNDS="1",
        LEONIDA_MESH_LOOP_EXITS="1",
        LEONIDA_PICKED_WRITES="1",
        LEONIDA_PARTIAL_WRITTEN="1",
        LEONIDA_PAINTED_EVERY="8",
        LEONIDA_UPLOAD_GUARD="1",
        LEONIDA_EARLY_DEPTH="1",
        LEONIDA_STATIC_SAMPLERS_LINEAR="PS_Composite",
        LEONIDA_PAIRED_FOR=(
            "ae0deeafe219c15c,407eca669212d400,18d957e62926ed3e,5e3dd99e0f067aee,"
            "57f1b81de55c2842,02384a60fda6f2d0,339d476c267c03c7,39998898c90889b2,"
            "c042a10ed3428758,c85cb6bc1cd8e2ad,c80d02ddc38ef279,be6ce5d849d51127,"
            "922e1d0ee1e19a85,1f1fbd86759b3da2,0ffd3b911e35e7d0,71883e40620a567a,"
            "3c9d23fa83d63d43,4031c6c05fa7ec48,bc76c37f9fa3672b,0a5ecfee6b79e13b,"
            "d3e5b737ea7cc150,55d2bce91ec9abcc,f8f712930c606707,40bc5fd052acfdf4,"
            "294e7cdd91ebd1f1,b7953a05b189dfc1,a53a7977fe762268,be14e72d86362031,"
            "0a5d4f9047b3dce4,8dd8d739047fe557,12b0005a30bc18a9,2620618869072a85,"
            "eb9a057a81d18c42,89ed0b981f99573c,b2711644ca5566cc,0903802745985664,"
            "ce2378e5e8711aad,136986812880cead,3c196d81eca7ff15,acf14a70f37fb012,"
            "f79824724d8e2daf,f0aa2b1e79275592,c4183d3cbee28e8e,2e92491c2ae5472b"
        ),
        LEONIDA_WINDOWS_BAR_MB="0",
        LEONIDA_FPS_CAP="0",
        LEONIDA_PANEL="1",
        LEONIDA_SKIP_BINK="1",
    )

    out_path = RUNTIME / "victory_stdout.log"
    out_f = open(out_path, "w", encoding="utf-8", errors="replace")
    cmd = ["/opt/wine/bin/wine", str(RUNTIME / "leonida.exe"), "run", win_path,
           "--execute", "--console", "series-s"]
    print("CMD=" + " ".join(cmd), flush=True)
    proc = subprocess.Popen(cmd, env=app_env, cwd=RUNTIME, stdout=out_f, stderr=subprocess.STDOUT)
    start = time.monotonic()
    start_wall = time.time()
    polls = []
    stop_poll = threading.Event()

    def poller():
        while not stop_poll.is_set():
            try:
                r = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
                                    "--format=csv,noheader,nounits"],
                                   capture_output=True, text=True, timeout=5)
                u, m = r.stdout.strip().split(",")[:2]
                polls.append((time.monotonic(), int(u), int(m)))
            except Exception:
                pass
            stop_poll.wait(2.0)

    threading.Thread(target=poller, daemon=True).start()
    shot_bytes = b""
    shot2_bytes = b""
    shot_info = {}
    press_times = [40, 55, 70, 85, 100, 120, 140, 160]
    pressed = 0
    try:
        while time.monotonic() - start < WARMUP_S + MEASURE_S:
            elapsed = time.monotonic() - start
            if proc.poll() is not None:
                print(f"APP_EXITED rc={proc.returncode} t={elapsed:.1f}", flush=True)
                break
            if pressed < len(press_times) and elapsed >= press_times[pressed]:
                press_return()
                print(f"PRESSED_RETURN n={pressed + 1} t={elapsed:.1f}", flush=True)
                pressed += 1
            if not shot_bytes and elapsed > WARMUP_S - 5:
                shot_bytes = grab("/tmp/a100_shot_warm.jpg")
                print(f"SHOT_WARM bytes={len(shot_bytes)}", flush=True)
            if not shot2_bytes and elapsed > WARMUP_S + MEASURE_S // 2:
                shot2_bytes = grab("/tmp/a100_shot.jpg")
                st = subprocess.run(["ffmpeg", "-i", "/tmp/a100_shot.jpg", "-vf", "signalstats,metadata=print",
                                     "-f", "null", "-"], capture_output=True, text=True, timeout=30)
                m = re.search(r"YAVG=([\d.]+)", st.stderr)
                shot_info = {"bytes": len(shot2_bytes), "yavg": float(m.group(1)) if m else None}
                print(f"SHOT_INFO={shot_info}", flush=True)
            time.sleep(2.0)
    finally:
        stop_poll.set()
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
        try:
            subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=app_env, timeout=10)
        except Exception:
            pass
    out_f.flush()
    out_f.close()

    window_lo, window_hi = start + WARMUP_S, start + WARMUP_S + MEASURE_S
    win_polls = [(u, m) for (t, u, m) in polls if window_lo <= t <= window_hi]
    ansi = re.compile(r"\x1b\[[0-9;]*m")
    ts_re = re.compile(r"^(\d{4}-\d{2}-\d{2}T[\d:.]+Z)")
    from datetime import datetime, timezone

    def _epoch(ts):
        return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc).timestamp()

    win_lo_wall, win_hi_wall = start_wall + WARMUP_S, start_wall + WARMUP_S + MEASURE_S
    presents = 0
    presents_warmup = 0
    frame_ms_intervals = []
    behind_ms, busy_pct, queued_ms, heap_ms = [], [], [], []
    behind_warm, busy_warm = [], []
    prev_wait_ts = None
    lines = out_path.read_text(errors="replace").splitlines()
    for raw in lines:
        line = ansi.sub("", raw)
        mts = ts_re.match(line)
        if not mts:
            continue
        try:
            ep = _epoch(mts.group(1))
        except ValueError:
            continue
        in_window = win_lo_wall <= ep <= win_hi_wall
        mp = re.search(r"frames waited.*?\((\d+) presents\)", line)
        if mp:
            n_pres = int(mp.group(1))
            if in_window:
                presents += n_pres
                if prev_wait_ts is not None and ep > prev_wait_ts and n_pres > 0:
                    frame_ms_intervals.append((ep - prev_wait_ts) * 1000.0 / n_pres)
            elif ep < win_lo_wall:
                presents_warmup += n_pres
            prev_wait_ts = ep
        mb = re.search(r"that thread worked ([\d.]+) ms", line)
        if mb:
            (behind_ms if in_window else behind_warm).append(float(mb.group(1)))
        mc = re.search(r"card about ([\d.]+)% busy", line)
        if mc:
            busy_pct.append(float(mc.group(1))) if in_window else busy_warm.append(float(mc.group(1)))
        mq = re.search(r"nothing of ours queued ([\d.]+) ms", line)
        if mq and in_window:
            queued_ms.append(float(mq.group(1)))
        mh = re.search(r"pass over the heap's views per frame: ([\d.]+) ms looking", line)
        if mh and in_window:
            heap_ms.append(float(mh.group(1)))
    def _stats(vals):
        if not vals:
            return None
        s = sorted(vals)
        n = len(s)
        return {"n": n, "median": s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2]),
                "mean": sum(s) / n, "p95": s[min(n - 1, int(0.95 * n))], "max": s[-1]}
    result = {
        "gpu": gpu_line,
        "warmup_s": WARMUP_S, "measure_s": MEASURE_S,
        "app_rc": proc.returncode,
        "presents_window": presents,
        "presents_warmup": presents_warmup,
        "rendered_fps_window": presents / MEASURE_S if MEASURE_S else None,
        "frame_ms_from_intervals": _stats(frame_ms_intervals),
        "behind_thread_worked_ms": _stats(behind_ms),
        "card_busy_pct_log": _stats(busy_pct),
        "card_queued_ms": _stats(queued_ms),
        "heap_pass_ms": _stats(heap_ms),
        "gpu_poll_util_pct": _stats([float(u) for u, _ in win_polls]),
        "gpu_poll_mem_mib": _stats([float(m) for _, m in win_polls]),
        "screenshot": shot_info,
        "log_lines": len(lines),
        "log_tail_present_lines": [ansi.sub("", l)[:300] for l in lines if "presents)" in l][-5:],
    }
    print("RESULT_JSON=" + json.dumps(result), flush=True)
    try:
        _pack(host_cache, host_tar)
        _pack(leonida_cache, cache_tar)
        STATE.commit()
        print("STATE_COMMITTED", flush=True)
    except Exception as err:
        print(f"PACK_WARN {err}", flush=True)
    # Keep Xvfb/WM tidy before container teardown.
    wm.terminate()
    xvfb.terminate()
    pa.terminate()
    return {"result": result, "screenshot_jpeg": shot2_bytes, "screenshot_warm_jpeg": shot_bytes}


@app.local_entrypoint()
def main():
    out = trial.remote()
    result = out["result"]
    Path("artifacts/a100-mandy-trial2-result.json").write_text(json.dumps(result, indent=2))
    shot = out.get("screenshot_jpeg") or b""
    if shot:
        Path("artifacts/a100-mandy-shot2.jpg").write_bytes(shot)
    warm = out.get("screenshot_warm_jpeg") or b""
    if warm:
        Path("artifacts/a100-mandy-shot2-warm.jpg").write_bytes(warm)
    print(json.dumps(result, indent=2))
