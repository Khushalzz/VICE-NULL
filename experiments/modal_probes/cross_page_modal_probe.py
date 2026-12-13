"""Run the page-boundary fixture in the pinned CPU-only Modal image."""

import os
import socket
import ssl
import statistics
import subprocess
import time
from pathlib import Path

import modal


HERE = Path(__file__).resolve().parent
app = modal.App("vi-cloud-cross-page-probe")
image = modal.Image.from_id("im-REPLACE-WITH-YOUR-IMAGE-ID").add_local_file(
    HERE / "cross_page_fault_probe.c", "/tmp/cross_page_fault_probe.c"
).add_local_file(
    HERE / "gvisor_sigsegv_fix.c", "/tmp/gvisor_sigsegv_fix.c"
)


@app.function(image=image, cpu=1, memory=2048, timeout=70,
              region=os.environ.get("VI_CLOUD_REGION") or None)
def probe(endpoints, wine=False):
    binary = "/tmp/cross_page_fault_probe.exe" if wine else "/tmp/cross_page_fault_probe"
    compiler = "x86_64-w64-mingw32-gcc" if wine else "gcc"
    subprocess.run([compiler, "-O2", "-mavx", "/tmp/cross_page_fault_probe.c",
                    "-o", binary], check=True)
    env = os.environ.copy()
    env.pop("LD_PRELOAD", None)
    command = [binary]
    if wine:
        env.update(WINEPREFIX="/opt/wineprefix", WINEDEBUG="-all")
        command.insert(0, "/opt/wine/bin/wine")
    shim = "/tmp/gvisor_sigsegv_fix.so"
    subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "/tmp/gvisor_sigsegv_fix.c",
                    "-o", shim, "-ldl"], check=True)
    patched_env = {**env, "LD_PRELOAD": shim}
    native = None if wine else subprocess.run(command, env=env, timeout=15, capture_output=True, text=True)
    patched = subprocess.run(command, env=patched_env, timeout=25, capture_output=True, text=True)
    for label, result in (("baseline", native), ("shim", patched)):
        if result is None:
            continue
        print(f"{label}: exit={result.returncode}\n{result.stdout}{result.stderr}", flush=True)
    if wine:
        subprocess.run(["/opt/wine/bin/wineserver", "-k"], env=env, capture_output=True)
    with socket.create_server(("0.0.0.0", 9190)) as listener, modal.forward(9190) as tunnel:
        listener.settimeout(8)
        endpoints.put((tunnel.tls_socket, os.environ.get("MODAL_REGION", "unknown")))
        conn, _ = listener.accept()
        with conn:
            conn.settimeout(3)
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            for _ in range(8):
                byte = conn.recv(1)
                if not byte:
                    break
                conn.sendall(byte)
    patched.check_returncode()


@app.local_entrypoint()
def main(wine: bool = False):
    with modal.Queue.ephemeral() as endpoints:
        call = probe.spawn(endpoints, wine)
        try:
            (host, port), region = endpoints.get(timeout=75)
            ctx = ssl.create_default_context()
            with socket.create_connection((host, port), timeout=4) as raw:
                raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with ctx.wrap_socket(raw, server_hostname=host) as conn:
                    readings = []
                    for _ in range(8):
                        start = time.monotonic()
                        conn.sendall(b"p")
                        if conn.recv(1) != b"p":
                            raise RuntimeError("Invalid echo")
                        readings.append((time.monotonic() - start) * 1000)
            print(f"MODAL_ECHO region={region} median_ms={statistics.median(readings):.1f} "
                  f"range_ms={min(readings):.1f}–{max(readings):.1f}", flush=True)
            call.get(timeout=10)
        finally:
            call.cancel(terminate_containers=True)
