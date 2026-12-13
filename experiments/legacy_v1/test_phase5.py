import base64
import glob
import os
import subprocess
import time
import modal

p5_image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-base-ubuntu22.04", add_python="3.11")
    .apt_install(
        "build-essential",
        "cmake",
        "ninja-build",
        "pkg-config",
        "git",
        "ca-certificates",
        "libdrm-dev",
        "libxcb1-dev",
        "libxcb-shm0-dev",
        "libxcb-sync-dev",
        "libxcb-dri3-dev",
        "libxcb-present-dev",
        "libxcb-randr0-dev",
        "libx11-dev",
        "libx11-xcb-dev",
        "libxrandr-dev",
        "libvulkan-dev",
        "vulkan-tools",
        "xvfb",
        "ffmpeg",
        "x11-apps",
        "python3-pil",
        "python3-numpy",
    )
    .run_commands(
        "git clone --depth 1 https://github.com/KhronosGroup/Vulkan-Headers.git /opt/vulkan-headers",
        "git clone --depth 1 https://github.com/ginkage/vulkan-wsi-layer.git /opt/vulkan-wsi-layer",
    )
    .add_local_file(
        r"artifacts\legacy\patch_wsi.py",
        "/tmp/patch_wsi.py",
        copy=True,
    )
    .run_commands(
        "python3 /tmp/patch_wsi.py",
        "cmake -S /opt/vulkan-wsi-layer -B /opt/vulkan-wsi-layer/build -G Ninja "
        "-DCMAKE_BUILD_TYPE=Debug "
        "-DVULKAN_CXX_INCLUDE=/opt/vulkan-headers/include "
        "-DBUILD_WSI_X11=ON "
        "-DBUILD_WSI_HEADLESS=OFF "
        "-DBUILD_WSI_WAYLAND=OFF "
        "-DBUILD_WSI_DISPLAY=OFF "
        "-DSELECT_EXTERNAL_ALLOCATOR=dma_buf_heaps",
        "cmake --build /opt/vulkan-wsi-layer/build -j$(nproc)",
        "cmake --install /opt/vulkan-wsi-layer/build --prefix /usr",
        "ldconfig",
        "python3 -c \""
        "import json; p='/usr/share/vulkan/implicit_layer.d/VkLayer_window_system_integration.json'; "
        "d=json.load(open(p)); "
        "keep_inst={'VK_KHR_xcb_surface','VK_KHR_xlib_surface','VK_KHR_surface','VK_KHR_get_surface_capabilities2'}; "
        "d['layer']['instance_extensions']=[e for e in d['layer']['instance_extensions'] if e['name'] in keep_inst]; "
        "d['layer']['api_version']='1.3.204'; "
        "json.dump(d, open(p,'w'), indent=4)\"",
    )
    .apt_install(
        "curl",
        "xz-utils",
        "zstd",
        "gcc-mingw-w64-x86-64",
        "libfreetype6",
        "libfontconfig1",
        "libxcursor1",
        "libxi6",
        "libxcomposite1",
        "libxrender1",
        "libxfixes3",
        "libxinerama1",
        "libxext6",
        "xdotool",
        "openbox",
    )
    .run_commands(
        "mkdir -p /opt/wine /opt/dxvk /opt/vkd3d-proton",
        "curl -fsSL -o /tmp/wine.tar.xz https://github.com/Kron4ek/Wine-Builds/releases/download/proton-11.0-3/wine-proton-11.0-3-amd64.tar.xz",
        "tar -xf /tmp/wine.tar.xz -C /opt/wine --strip-components=1 && rm -f /tmp/wine.tar.xz",
        "curl -fsSL -o /tmp/dxvk.tar.gz https://github.com/doitsujin/dxvk/releases/download/v3.2/dxvk-3.2.tar.gz",
        "tar -xzf /tmp/dxvk.tar.gz -C /opt/dxvk --strip-components=1 && rm -f /tmp/dxvk.tar.gz",
        "curl -fsSL -o /tmp/vkd3d.tar.zst https://github.com/HansKristian-Work/vkd3d-proton/releases/download/v3.1/vkd3d-proton-3.1.tar.zst",
        "tar --zstd -xf /tmp/vkd3d.tar.zst -C /opt/vkd3d-proton --strip-components=1 && rm -f /tmp/vkd3d.tar.zst",
        "Xvfb :98 -screen 0 640x480x24 >/dev/null 2>&1 & sleep 1; "
        "DISPLAY=:98 WINEDLLOVERRIDES='mscoree,mshtml=' WINEPREFIX=/opt/wineprefix WINEDEBUG=-all "
        "timeout 25 /opt/wine/bin/wine wineboot --init || true; "
        "WINEPREFIX=/opt/wineprefix timeout 10 /opt/wine/bin/wineserver -w || true",
    )
    .add_local_file(
        r"artifacts\legacy\imgui_dx12.exe",
        "/opt/p5_src/imgui_dx12.exe",
        copy=False,
    )
    .add_local_file(
        r"artifacts\legacy\victory_compat_probe.exe",
        "/opt/p5_src/victory_compat_probe.exe",
        copy=False,
    )
    .add_local_file(
        r"C:\VI-Cloud-assets\replacing-gt\VIctory-NVIDIA\target\release\victory.exe",
        "/opt/p5_src/victory.exe",
        copy=False,
    )
)

app = modal.App("vi-cloud-phase5")


@app.function(image=p5_image, gpu="T4", timeout=300)
def run_phase5_tests():
    os.makedirs("/tmp/p5_run", exist_ok=True)
    os.makedirs("/tmp/p5_dumps", exist_ok=True)
    subprocess.run("cp /opt/p5_src/* /tmp/p5_run/", shell=True, check=True)
    subprocess.run("cp /opt/dxvk/x64/dxgi.dll /tmp/p5_run/", shell=True, check=True)
    subprocess.run("cp /opt/vkd3d-proton/x64/*.dll /tmp/p5_run/", shell=True, check=True)

    env = os.environ.copy()
    env["PATH"] = "/opt/wine/bin:" + env.get("PATH", "")
    env["WINEPREFIX"] = "/opt/wineprefix"
    env["DISPLAY"] = ":99"
    env["VK_ICD_FILENAMES"] = "/etc/vulkan/icd.d/nvidia_icd.json"
    env["VK_DRIVER_FILES"] = "/etc/vulkan/icd.d/nvidia_icd.json"
    env["WSI_X11_FORCE_SHM"] = "1"
    env["WSI_NO_SYNC_FD"] = "1"
    env["WSI_FAKE_DRM_DEVICE"] = "0"
    env["WSI_EMULATE_DMABUF_EXPORT"] = "0"
    env["WSI_HIDE_LOW_LATENCY2"] = "1"
    env["VKD3D_DISABLE_EXTENSIONS"] = "VK_NV_low_latency2"
    env["DXVK_CONFIG"] = "dxvk.enableNvLowLatency2 = False; dxgi.enableNvLowLatency2 = False"
    env["WINEDLLOVERRIDES"] = "d3d12,d3d12core,dxgi=n;mscoree,mshtml="
    env["WINEDEBUG"] = "-all,err+vulkan"

    xvfb = subprocess.Popen(["Xvfb", ":99", "-screen", "0", "960x540x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    wm = subprocess.Popen(["openbox"], env={"DISPLAY": ":99", "PATH": os.environ["PATH"]}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)

    results = {}
    try:
        # 1. Test B: VIctory-NVIDIA compatibility probe + victory.exe under Wine/Proton + Tesla T4
        probe_res = subprocess.run(
            ["/opt/wine/bin/wine", "/tmp/p5_run/victory_compat_probe.exe"],
            env=env, cwd="/tmp/p5_run", capture_output=True, text=True, timeout=30,
        )
        results["probe_rc"] = probe_res.returncode
        results["probe_out"] = probe_res.stdout + "\n" + probe_res.stderr

        vic_help = subprocess.run(
            ["/opt/wine/bin/wine", "/tmp/p5_run/victory.exe", "--help"],
            env=env, cwd="/tmp/p5_run", capture_output=True, text=True, timeout=30,
        )
        results["victory_help_rc"] = vic_help.returncode
        results["victory_help_out"] = vic_help.stdout + "\n" + vic_help.stderr

        # 2. Test A (M6): Real DirectX 12 App (Dear ImGui DX12) + NVENC capture + input interaction
        fifo_path = "/tmp/raw_p5.pipe"
        if os.path.exists(fifo_path):
            os.unlink(fifo_path)
        os.mkfifo(fifo_path)

        ff_cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
            "-f", "rawvideo", "-pix_fmt", "bgr0", "-s", "960x540", "-framerate", "30",
            "-i", fifo_path,
            "-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ull", "-g", "15", "-b:v", "3M",
            "/tmp/p5_imgui.mp4",
        ]
        ff_proc = subprocess.Popen(ff_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        imgui_env = env.copy()
        imgui_env["WSI_BYPASS_X11"] = "1"
        imgui_env["WSI_RAW_PIPE"] = fifo_path
        imgui_env["WSI_DUMP_DIR"] = "/tmp/p5_dumps"
        imgui_env["WSI_TARGET_FPS"] = "30"

        t0 = time.time()
        imgui_proc = subprocess.Popen(
            ["/opt/wine/bin/wine", "/tmp/p5_run/imgui_dx12.exe"],
            env=imgui_env, cwd="/tmp/p5_run", stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

        # Let initial frames render (~4s), then interact with Dear ImGui Demo Window
        time.sleep(4.5)
        xenv = {"DISPLAY": ":99", "PATH": os.environ["PATH"]}
        # Click "Configuration", expand a header / toggle checkboxes in Demo Window & drag slider
        subprocess.run(["xdotool", "mousemove", "520", "160", "click", "1"], env=xenv)
        time.sleep(0.8)
        # Click "Widgets" or toggle "Demo Window" checkbox in Dear ImGui Hello World window (~x=120, y=155)
        subprocess.run(["xdotool", "mousemove", "120", "155", "click", "1"], env=xenv)
        time.sleep(1.0)
        # Re-open or click "Another Window" checkbox / "Button" (~x=90, y=220)
        subprocess.run(["xdotool", "mousemove", "105", "180", "click", "1"], env=xenv)
        time.sleep(5.2)

        imgui_rc = imgui_proc.poll()
        imgui_proc.terminate()
        try:
            out, err = imgui_proc.communicate(timeout=5)
        except Exception:
            imgui_proc.kill()
            out, err = imgui_proc.communicate()
        elapsed = time.time() - t0
        results["imgui_early_rc"] = imgui_rc
        results["imgui_elapsed"] = round(elapsed, 2)
        results["imgui_log"] = (out.decode(errors="replace") + "\n" + err.decode(errors="replace"))[-4000:]

        ff_out, ff_err = ff_proc.communicate(timeout=10)
        results["ff_rc"] = ff_proc.returncode
        results["ff_log"] = ff_err.decode(errors="replace")[-1500:]
        results["mp4_size"] = os.path.getsize("/tmp/p5_imgui.mp4") if os.path.exists("/tmp/p5_imgui.mp4") else 0

        # Extract 3 frames across the MP4 timeline + convert stage_*.ppm dumps
        if results["mp4_size"] > 0:
            for idx_sec, name in [(1.5, "mp4_start.png"), (5.0, "mp4_mid.png"), (9.0, "mp4_late.png")]:
                p = f"/tmp/{name}"
                subprocess.run(
                    ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(idx_sec), "-i", "/tmp/p5_imgui.mp4", "-frames:v", "1", p],
                    check=False,
                )

        ppms = sorted(glob.glob("/tmp/p5_dumps/stage_*.ppm"))
        results["ppm_files"] = [os.path.basename(p) for p in ppms]

        encoded_imgs = {}
        for img_path in [f"/tmp/{n}" for n in ["mp4_start.png", "mp4_mid.png", "mp4_late.png"]] + ppms[:4]:
            if os.path.exists(img_path):
                png_out = img_path + ".png" if img_path.endswith(".ppm") else img_path
                if img_path.endswith(".ppm"):
                    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", img_path, png_out], check=False)
                if os.path.exists(png_out):
                    key = os.path.basename(png_out)
                    with open(png_out, "rb") as f:
                        encoded_imgs[key] = base64.b64encode(f.read()).decode("ascii")
        results["images"] = encoded_imgs
    finally:
        subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wm.terminate()
        xvfb.terminate()

    return results


@app.local_entrypoint()
def main():
    res = run_phase5_tests.remote()
    print("=== VICTORY COMPAT PROBE rc=", res.get("probe_rc"), "===")
    print(res.get("probe_out", ""))
    print("=== VICTORY.EXE --help rc=", res.get("victory_help_rc"), "===")
    print(res.get("victory_help_out", ""))
    print("=== IMGUI DX12 M6 ===")
    print("early_rc=", res.get("imgui_early_rc"), "elapsed=", res.get("imgui_elapsed"), "mp4_size=", res.get("mp4_size"), "ff_rc=", res.get("ff_rc"))
    print("ppm_files=", res.get("ppm_files"))
    print("ff_log=", res.get("ff_log"))
    print("imgui_log=\n", res.get("imgui_log", "")[-2500:])

    out_dir = r"artifacts\legacy\phase5_frames"
    os.makedirs(out_dir, exist_ok=True)
    import cv2
    import numpy as np
    for name, b64_str in res.get("images", {}).items():
        p = os.path.join(out_dir, name)
        with open(p, "wb") as f:
            f.write(base64.b64decode(b64_str))
        im = cv2.imread(p)
        mean_bgr = [round(float(x), 2) for x in im.mean(axis=(0, 1))] if im is not None else []
        print(f"SAVED {p} mean_bgr={mean_bgr}", flush=True)
