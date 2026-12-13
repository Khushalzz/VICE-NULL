#!/usr/bin/env bash
set -euo pipefail

fetch_repo() {
    local url=$1 revision=$2 destination=$3
    git init -q "$destination"
    git -C "$destination" remote add origin "$url"
    git -C "$destination" fetch --depth 1 origin "$revision"
    git -C "$destination" checkout -q --detach FETCH_HEAD
}

fetch_repo https://github.com/KhronosGroup/Vulkan-Headers.git \
    d277a0a3cda9c682708c93279f0c72cd6b0ae3f3 /opt/vulkan-headers
fetch_repo https://github.com/ginkage/vulkan-wsi-layer.git \
    cb898f876f39622700c3435b99006c2a99932913 /opt/vulkan-wsi-layer
python3 /opt/vi-cloud/native/patch_wsi.py
cmake -S /opt/vulkan-wsi-layer -B /opt/vulkan-wsi-layer/build -G Ninja \
    -DCMAKE_BUILD_TYPE=Debug -DVULKAN_CXX_INCLUDE=/opt/vulkan-headers/include \
    -DBUILD_WSI_X11=ON -DBUILD_WSI_HEADLESS=OFF -DBUILD_WSI_WAYLAND=OFF \
    -DBUILD_WSI_DISPLAY=OFF -DSELECT_EXTERNAL_ALLOCATOR=dma_buf_heaps
cmake --build /opt/vulkan-wsi-layer/build -j "$(nproc)"
cmake --install /opt/vulkan-wsi-layer/build --prefix /usr
ldconfig
python3 - <<'PY'
import json
from pathlib import Path

manifest = Path('/usr/share/vulkan/implicit_layer.d/VkLayer_window_system_integration.json')
data = json.loads(manifest.read_text())
extensions = {'VK_KHR_xcb_surface', 'VK_KHR_xlib_surface', 'VK_KHR_surface', 'VK_KHR_get_surface_capabilities2'}
data['layer']['instance_extensions'] = [e for e in data['layer']['instance_extensions'] if e['name'] in extensions]
data['layer']['api_version'] = '1.3.204'
manifest.write_text(json.dumps(data, indent=4))
PY

mkdir -p /opt/wine /opt/dxvk /opt/llvm-mingw /opt/vkd3d-proton-3.2
curl -fsSL --retry 3 https://github.com/Kron4ek/Wine-Builds/releases/download/proton-11.0-3/wine-proton-11.0-3-amd64.tar.xz \
    | tar -xJ -C /opt/wine --strip-components=1
curl -fsSL --retry 3 https://github.com/doitsujin/dxvk/releases/download/v3.2/dxvk-3.2.tar.gz \
    | tar -xz -C /opt/dxvk --strip-components=1
curl -fsSL --retry 3 https://github.com/mstorsjo/llvm-mingw/releases/download/20260908/llvm-mingw-20260908-ucrt-ubuntu-22.04-x86_64.tar.xz \
    | tar -xJ -C /opt/llvm-mingw --strip-components=1
python3 -m pip install -q meson==1.12.1

fetch_repo https://github.com/HansKristian-Work/vkd3d-proton.git \
    71cae091b06571e51446cf2a937f0b04c237c04d /opt/vkd3d-src
git -C /opt/vkd3d-src submodule update --init --recursive --depth 1 --jobs 8
git -C /opt/vkd3d-src rev-parse HEAD > /opt/vkd3d-proton-3.2/COMMIT.txt
export PATH="/usr/local/bin:/opt/llvm-mingw/bin:$PATH"
meson setup /opt/vkd3d-src/build.x64 /opt/vkd3d-src \
    --cross-file /opt/vkd3d-src/build-win64.txt --buildtype release --strip \
    --prefix /opt/vkd3d-proton-3.2 --bindir x64 --libdir x64
ninja -C /opt/vkd3d-src/build.x64 -j 8 install

Xvfb :98 -screen 0 640x480x24 >/dev/null 2>&1 &
xvfb=$!
trap 'kill "$xvfb" 2>/dev/null || true' EXIT
sleep 1
export DISPLAY=:98 WINEPREFIX=/opt/wineprefix WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml='
timeout 55 /opt/wine/bin/wine wineboot --init
timeout 15 /opt/wine/bin/wineserver -w || /opt/wine/bin/wineserver -k
