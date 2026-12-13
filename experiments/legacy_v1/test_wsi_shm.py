import base64
import os
import subprocess
import time
import modal

app = modal.App("wsi-shm-test")

image = (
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
        # Fetch Khronos Vulkan-Headers matching the layer's validated version (1.4.356+)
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
    )
)


@app.function(image=image, gpu="T4", timeout=300)
def test_wsi():
    logs = []

    def run(cmd: str) -> str:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True)
        return f"$ {cmd}\n[exit={p.returncode}]\n{p.stdout}{p.stderr}\n"

    # 1. Check /dev/dma_heap and installed layer
    logs.append(run("ls -la /dev/dma_heap /dev/dri 2>&1 || true"))
    logs.append(run("ls -la /usr/share/vulkan/implicit_layer.d/ /usr/lib*/libVkLayer_window_system_integration.so 2>&1 || true"))

    # 2. Start Xvfb at 960x540
    xvfb = subprocess.Popen(
        ["Xvfb", ":99", "-screen", "0", "960x540x24"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(1.5)

    env = os.environ.copy()
    env["DISPLAY"] = ":99"
    env["VK_ICD_FILENAMES"] = "/etc/vulkan/icd.d/nvidia_icd.json"
    env["VK_DRIVER_FILES"] = "/etc/vulkan/icd.d/nvidia_icd.json"
    env["WSI_X11_FORCE_SHM"] = "1"
    env["WSI_NO_SYNC_FD"] = "1"
    env["VULKAN_WSI_DEBUG_LEVEL"] = "3"
    env["WSI_FAKE_DRM_DEVICE"] = "0"
    env["WSI_EMULATE_DMABUF_EXPORT"] = "0"
    env["VK_LOADER_DEBUG"] = "error"
    env["VK_INSTANCE_LAYERS"] = "VK_LAYER_window_system_integration"

    # 3. Launch vkcube
    vk_log = open("/tmp/vkcube.log", "w")
    vk = subprocess.Popen(
        ["vkcube", "--width", "960", "--height", "540"],
        env=env,
        stdout=vk_log,
        stderr=subprocess.STDOUT,
    )
    time.sleep(2.5)

    vk_alive = vk.poll() is None

    # 4. Capture 3 successive PNG frames at 0.4s intervals using ffmpeg x11grab
    frames_b64 = {}
    if vk_alive:
        for i in range(1, 4):
            out_png = f"/tmp/frame_{i}.png"
            subprocess.run(
                [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "x11grab",
                    "-video_size",
                    "960x540",
                    "-i",
                    ":99",
                    "-frames:v",
                    "1",
                    out_png,
                ],
                check=False,
            )
            if os.path.exists(out_png):
                with open(out_png, "rb") as f:
                    frames_b64[f"frame_{i}.png"] = base64.b64encode(f.read()).decode("ascii")
            time.sleep(0.4)

        # 5. Test FFmpeg NVENC streaming/recording from :99
        nvenc_res = run(
            "ffmpeg -y -hide_banner -loglevel info -f x11grab -video_size 960x540 -framerate 30 -i :99 "
            "-t 2 -c:v h264_nvenc -preset p1 -tune ull -pix_fmt yuv420p /tmp/vkcube_nvenc.mp4 2>&1 && "
            "ls -lh /tmp/vkcube_nvenc.mp4"
        )
        logs.append(nvenc_res)

        # Compute pixel diffs between frames
        diff_res = run(
            "python3 -c \""
            "import numpy as np; from PIL import Image; "
            "a=np.asarray(Image.open('/tmp/frame_1.png')); "
            "b=np.asarray(Image.open('/tmp/frame_2.png')); "
            "c=np.asarray(Image.open('/tmp/frame_3.png')); "
            "print('shape:', a.shape); "
            "print('nonzero_pixels_f1:', int(np.count_nonzero(a.sum(axis=2)))); "
            "print('diff_f1_f2_mean:', float(np.abs(a.astype(int)-b.astype(int)).mean())); "
            "print('diff_f2_f3_mean:', float(np.abs(b.astype(int)-c.astype(int)).mean()))\""
        )
        logs.append(diff_res)

    vk.terminate()
    vk.wait(timeout=5)
    vk_log.close()
    xvfb.terminate()

    with open("/tmp/vkcube.log", "r") as f:
        vk_output = f.read()

    return {
        "vk_alive": vk_alive,
        "vk_output": vk_output,
        "logs": "\n".join(logs),
        "frames_b64": frames_b64,
    }


@app.local_entrypoint()
def main():
    res = test_wsi.remote()
    print("=== VK_ALIVE:", res["vk_alive"])
    print("=== VK_OUTPUT ===")
    print(res["vk_output"])
    print("=== LOGS ===")
    print(res["logs"])
    out_dir = r"artifacts\legacy\frames"
    os.makedirs(out_dir, exist_ok=True)
    for name, b64 in res["frames_b64"].items():
        path = os.path.join(out_dir, name)
        with open(path, "wb") as f:
            f.write(base64.b64decode(b64))
        print(f"Saved {path}")
