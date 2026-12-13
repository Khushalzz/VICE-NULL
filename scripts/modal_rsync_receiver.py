"""On-demand, CPU-only rsync over OpenSSH to the existing Modal Volume."""

import os
from contextlib import ExitStack
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import uuid

import modal

APP = "vi-cloud-rsync"
VOLUME = "victory-game-assets"
app = modal.App(APP)
volume = modal.Volume.from_name(VOLUME)
image = modal.Image.debian_slim(python_version="3.11").apt_install("openssh-server", "rsync", "procps", "util-linux")
ROOT = Path("/data")
PORT = 2222


def destination_name(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._()-]{0,199}", name) or name.endswith((".", " ")):
        raise ValueError("Destination must be a single ordinary folder name")
    return name


@app.function(image=image, volumes={str(ROOT): volume}, cpu=1, memory=512,
              max_containers=1, scaledown_window=2, timeout=21600)
def receive(public_key, destination, control, commit_seconds=60, workers=1):
    name = destination_name(destination)
    if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]+", public_key):
        raise ValueError("Expected an OpenSSH Ed25519 public key")
    if not 5 <= commit_seconds <= 300:
        raise ValueError("Commit interval out of range")
    if not 1 <= workers <= 6:
        raise ValueError("Worker count out of range")
    volume.reload()
    target = ROOT / name
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise ValueError("The destination must be an ordinary directory")
    target.mkdir(exist_ok=True)
    container_marker = Path("/tmp/vi-cloud-rsync-container")
    if not container_marker.exists():
        container_marker.write_text(uuid.uuid4().hex)
    sizes = {p.name: p.stat().st_size for p in target.glob("*.bin")} if name.startswith("vi-rsync-test-") else {}

    with tempfile.TemporaryDirectory(prefix="vi-rsync-", dir="/run") as tmp:
        tmp = Path(tmp)
        os.chmod(tmp, 0o700)
        host_key = tmp / "host"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(host_key)], check=True)
        authorized = tmp / "authorized_keys"
        parallel = workers > 1 or name.startswith("vi-rsync-bench-")
        lock = "" if parallel else f"/usr/bin/flock -n {tmp}/writer.lock "
        rrsync_options = "-wo -no-del -no-lock" if parallel else "-wo -no-del"
        authorized.write_text(f'restrict,command="{lock}{sys.executable} /usr/bin/rrsync {rrsync_options} \'{target}\'" {public_key}\n')
        authorized.chmod(0o600)
        Path("/run/sshd").mkdir(exist_ok=True)
        config = tmp / "sshd_config"
        ports = [PORT, PORT + 1] if workers == 6 else [PORT]
        config.write_text("".join(f"Port {port}\n" for port in ports) + f"""\
ListenAddress 0.0.0.0
HostKey {host_key}
PidFile {tmp}/sshd.pid
AuthorizedKeysFile {authorized}
PermitRootLogin forced-commands-only
PubkeyAuthentication yes
AuthenticationMethods publickey
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM no
DisableForwarding yes
PermitTTY no
PermitUserEnvironment no
AllowUsers root
LoginGraceTime 15
MaxAuthTries 2
ClientAliveInterval 15
ClientAliveCountMax 3
""")
        subprocess.run(["/usr/sbin/sshd", "-t", "-f", str(config)], check=True)
        sshd = subprocess.Popen(["/usr/sbin/sshd", "-D", "-e", "-f", str(config)], start_new_session=True)
        try:
            for _ in range(25):
                try:
                    with socket.create_connection(("127.0.0.1", PORT), timeout=1):
                        break
                except OSError:
                    if sshd.poll() is not None:
                        raise RuntimeError("sshd exited during startup")
                    time.sleep(0.2)
            else:
                raise RuntimeError("sshd did not start")
            with ExitStack() as tunnels:
                endpoints = [tunnels.enter_context(modal.forward(port, unencrypted=True)).tcp_socket for port in ports]
                host, port = endpoints[0]
                key = " ".join(host_key.with_suffix(".pub").read_text().split()[:2])
                control.put({"host": host, "port": port, "host_key": key,
                             "container": container_marker.read_text(), "initial_sizes": sizes,
                             "relays": endpoints}, partition="ready")
                last_ping = time.monotonic()
                next_commit = last_ping + commit_seconds
                while time.monotonic() - last_ping < 120:
                    while command := control.get(block=False, partition="command"):
                        if command == "stop":
                            return
                        if command == "ping":
                            last_ping = time.monotonic()
                    if time.monotonic() >= next_commit:
                        try:
                            volume.commit()
                            print(f"Checkpoint committed for {name}", flush=True)
                        except Exception as exc:
                            print(f"Checkpoint failed, will retry: {exc}", flush=True)
                            next_commit = time.monotonic() + 10
                        else:
                            next_commit = time.monotonic() + commit_seconds
                    time.sleep(1)
        finally:
            if sshd.poll() is None:
                os.killpg(sshd.pid, signal.SIGTERM)
            # The container has no other rsync workload. Close a stale writer
            # before taking the final snapshot, even after a lost TCP session.
            subprocess.run(["pkill", "-TERM", "-x", "rsync"], check=False)
            try:
                sshd.wait(timeout=5)
            except subprocess.TimeoutExpired:
                sshd.kill()
                sshd.wait()
            volume.commit()
            print(f"Final checkpoint committed for {name}", flush=True)
