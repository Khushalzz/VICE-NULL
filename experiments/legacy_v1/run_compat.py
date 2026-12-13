"""Run bounded VIctory checks and retain every result, including failures.

    modal run --profile your-modal-profile run_compat.py --stage all
"""

import base64
import json
import os
from pathlib import Path
import re
import subprocess
import time

import modal

from cloud_runtime import MANIFEST, ROOT, fingerprint, image, prepare_runtime, wine_environment

app = modal.App("vi-cloud-victory-compat")
FOCUSED_TESTS = {
    "descriptor": ("gpu", "descriptor::host::tests::views_are_made_beside_the_heap_and_copied_in"),
    "budget": ("hle", "modules::xmem::tests::transfers_shrink_the_title_budget"),
    "network": ("hle", "modules::net::tests::only_loopback_is_reachable"),
    "hardlink": ("hle", "modules::xgamesave::tests::a_kept_blob_past_the_link_limit_is_copied"),
}


def run_program(args, env, cwd, timeout):
    started = time.monotonic()
    print("START", " ".join(args), flush=True)
    proc = subprocess.Popen(
        args, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, errors="replace", start_new_session=True,
    )
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        import signal

        timed_out = True
        os.killpg(proc.pid, signal.SIGKILL)
        stdout, stderr = proc.communicate()
    result = {
        "args": args, "rc": proc.returncode, "timeout": timed_out,
        "elapsed": round(time.monotonic() - started, 3),
        "stdout": stdout, "stderr": stderr,
    }
    matches = re.findall(r"test result: (\w+)\. (\d+) passed; (\d+) failed; (\d+) ignored", stdout)
    if matches:
        result["tests"] = dict(zip(("passed", "failed", "ignored"), map(int, matches[-1][1:])))
    print("END", Path(args[-1]).name if len(args) == 1 else args[1],
          "rc=", proc.returncode, "timeout=", timed_out,
          result.get("tests", ""), flush=True)
    if proc.returncode:
        print((stdout + "\n" + stderr)[-7000:], flush=True)
    return result


@app.function(image=image, gpu="T4", timeout=1200)
def check(stage="all", test_filter=""):
    directory = prepare_runtime()
    env = wine_environment(str(directory))
    xvfb = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "960x540x24"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1)
    wm = subprocess.Popen(["openbox"], env={"DISPLAY": ":99", "PATH": os.environ["PATH"]},
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    result = {"stage": stage, "victory_commit": MANIFEST["victory_commit"], "checks": {}}
    try:
        result["gpu"] = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"], text=True).strip()
        result["vkd3d_commit"] = Path("/opt/vkd3d-proton-3.2/COMMIT.txt").read_text().strip()
        result["runtime"] = fingerprint(directory)
        result["source_patch"] = MANIFEST["runtime_patch_sha256"]
        result["harnesses"] = {role: MANIFEST["sha256"][path] for role, path in MANIFEST["tests"].items()}
        def wine(name, args=(), timeout=90):
            return run_program(["/opt/wine/bin/wine", str(directory / name), *args], env, str(directory), timeout)

        if stage == "focused":
            for name, (suite, test) in FOCUSED_TESTS.items():
                exe = Path(MANIFEST["tests"]["victory-" + suite]).name
                entry = wine(exe, ["--test-threads=1", "--nocapture", "--exact", test])
                if sum(entry.get("tests", {}).values()) != 1:
                    entry["rc"] = entry["rc"] or 1
                    entry["selection_error"] = "Expected to execute exactly one test"
                result["checks"][name] = entry
            result["checks"]["diagnostics"] = wine("victory_compat_probe.exe", timeout=60)
        if stage in ("all", "probe"):
            result["checks"]["memory"] = wine("memory_fault_probe.exe", timeout=30)
            result["checks"]["features"] = wine("victory_compat_probe.exe", timeout=60)
            feature = result["checks"]["features"]
            feature["expected_readback"] = "val64=528001584 wave_lanes=32" in feature["stdout"]
            if not feature["expected_readback"]:
                feature["rc"] = feature["rc"] or 1
            result["checks"]["mesh_draw"] = wine("mesh_draw_probe.exe", timeout=60)
        for name, limit in (("loader", 180), ("hle", 240), ("gpu", 420)):
            if stage in ("all", name):
                exe = Path(MANIFEST["tests"]["victory-" + name]).name
                args = ["--test-threads=1", "--nocapture"]
                if test_filter:
                    args.append(test_filter)
                result["checks"][name] = wine(exe, args, timeout=limit)
        if stage in ("all", "integration"):
            for name in ("load_probe", "title_dlls"):
                if name in MANIFEST["tests"]:
                    result["checks"][name] = wine(Path(MANIFEST["tests"][name]).name,
                                                 ["--test-threads=1", "--nocapture"], timeout=90)
        if stage in ("all", "cli"):
            for name, args in (
                ("version", ["--version"]), ("config", ["config"]),
                ("play_help", ["play", "--help"]),
                ("inspect", ["inspect", r"Z:\tmp\vi-cloud\hle_probe.dll"]),
                ("census", ["census", r"Z:\tmp\vi-cloud\hle_probe.dll"]),
                ("prepare", ["run", r"Z:\tmp\vi-cloud\hle_probe.dll"]),
            ):
                result["checks"][name] = wine("victory.exe", args, timeout=40)
        if stage in ("all", "regression"):
            fifo = directory / "video.pipe"
            fifo.unlink(missing_ok=True)
            os.mkfifo(fifo)
            video = directory / "regression.mp4"
            ff = subprocess.Popen([
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
                "-f", "rawvideo", "-pix_fmt", "bgr0", "-s", "640x360", "-framerate", "30",
                "-i", str(fifo), "-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ull", str(video),
            ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            capture_env = env | {"WSI_RAW_PIPE": str(fifo), "WSI_TARGET_FPS": "30",
                                 "WSI_PIPE_WIDTH": "640", "WSI_PIPE_HEIGHT": "360"}
            sample = subprocess.Popen(["/opt/wine/bin/wine", str(directory / "imgui_dx12.exe")],
                                      env=capture_env, cwd=directory, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(8)
            sample.terminate()
            subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=env, capture_output=True, timeout=10)
            try:
                _, err = ff.communicate(timeout=15)
            except subprocess.TimeoutExpired:
                ff.kill()
                _, err = ff.communicate()
            regression = {"rc": ff.returncode, "stderr": err.decode(errors="replace")}
            if video.exists():
                regression["video_b64"] = base64.b64encode(video.read_bytes()).decode()
                probe = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                                        "-show_entries", "stream=nb_read_frames,width,height,duration", "-of", "json", str(video)],
                                       capture_output=True, text=True)
                regression["video_info"] = json.loads(probe.stdout) if probe.returncode == 0 else {}
            streams = regression.get("video_info", {}).get("streams", [])
            if not streams or int(streams[0].get("nb_read_frames", 0)) == 0:
                regression["rc"] = regression["rc"] or 1
            result["checks"]["regression"] = regression
        return result
    finally:
        subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=env, capture_output=True, timeout=10)
        wm.terminate()
        xvfb.terminate()


@app.local_entrypoint()
def main(stage: str = "all", test_filter: str = ""):
    if stage not in ("all", "probe", "loader", "hle", "gpu", "integration", "cli", "regression", "focused"):
        raise ValueError("Unknown stage: " + stage)
    result = check.remote(stage, test_filter)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    output = ROOT / "artifacts/results" / (stamp + "-" + stage)
    output.mkdir(parents=True, exist_ok=True)
    failures = []
    for name, entry in result["checks"].items():
        if "video_b64" in entry:
            (output / "regression.mp4").write_bytes(base64.b64decode(entry.pop("video_b64")))
        for channel in ("stdout", "stderr"):
            if channel in entry:
                (output / f"{name}.{channel}.log").write_text(entry[channel], encoding="utf-8")
        if entry.get("rc") != 0 or entry.get("timeout"):
            failures.append(name)
        print(name, "rc=", entry.get("rc"), entry.get("tests", ""))
    result["failed_checks"] = failures
    (output / "results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("RESULTS:", output)
    if failures:
        raise RuntimeError("Checks failed: " + ", ".join(failures))
