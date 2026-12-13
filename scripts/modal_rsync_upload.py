"""Windows controller. WSL reads the source directly and runs rsync/OpenSSH."""

import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shlex
import subprocess
import sys
import tempfile
import time
import uuid

APP = "vi-cloud-rsync"
VOLUME = "victory-game-assets"
RETRYABLE = {10, 12, 30, 35, 255}


class ConnectionLost(RuntimeError):
    pass


class WindowsClient:
    def __init__(self, distro):
        self.wsl = ["wsl.exe", "-d", distro, "--exec"]
        self.state, self.public_key = self.shell(r'''
set -eu
command -v rsync >/dev/null && command -v ssh >/dev/null && command -v ssh-keygen >/dev/null || {
    echo 'Install WSL dependencies: sudo apt-get install rsync openssh-client' >&2
    exit 1
}
umask 077
state="$HOME/.local/state/vi-cloud-rsync"
mkdir -p "$state"
chmod 700 "$state"
test -f "$state/upload_ed25519" || ssh-keygen -q -t ed25519 -N '' -f "$state/upload_ed25519"
chmod 600 "$state/upload_ed25519"
printf '%s\n' "$state"
ssh-keygen -y -f "$state/upload_ed25519"
''').strip().splitlines()[-2:]
        self.public_key = " ".join(self.public_key.split()[:2])

    def shell(self, script, *args):
        return subprocess.check_output([*self.wsl, "bash", "-c", script, "vi-cloud", *args],
                                       text=True, encoding="utf-8")

    def linux_path(self, source):
        return self.shell('wslpath -a -u "$1"', str(source)).strip()

    def keyfile(self, endpoint):
        host, port = endpoint["host"], endpoint["port"]
        if not re.fullmatch(r"[A-Za-z0-9.-]+", host) or not isinstance(port, int) or not 0 < port <= 65535:
            raise RuntimeError("Invalid Modal endpoint")
        if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/=]+", endpoint["host_key"]):
            raise RuntimeError("Invalid SSH host key")
        return self.shell('umask 077; f=$(mktemp "$1/known_hosts.XXXXXXXX"); printf "%s\n" "$2" > "$f"; printf "%s\n" "$f"',
                          self.state, f"[{host}]:{port} {endpoint['host_key']}").strip()

    @contextmanager
    def transfer(self, source, endpoint, limit=0, capture=False, files=None):
        known = self.keyfile(endpoint)
        pidfile = f"{self.state}/rsync.{uuid.uuid4().hex}.pid"
        ssh = shlex.join(["ssh", "-F", "/dev/null", "-i", f"{self.state}/upload_ed25519",
                          "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                          "-o", f"UserKnownHostsFile={known}", "-o", "GlobalKnownHostsFile=/dev/null",
                          "-o", "ConnectTimeout=12", "-o", "ServerAliveInterval=12", "-o", "ServerAliveCountMax=3",
                          "-o", "Compression=no", "-p", str(endpoint["port"])])
        if proxy := endpoint.get("proxy"):
            ssh += " " + shlex.join(["-o", "ProxyCommand=" + proxy])
        rsync = ["rsync", "-rt", "--inplace", "--no-whole-file", "--fsync", "--no-inc-recursive",
                 "--timeout=90", "--outbuf=L", "--info=progress2", "--stats", "--exclude=*.aria2",
                 "-e", ssh]
        if not capture:
            rsync.append("--human-readable")
        if limit:
            rsync.append(f"--bwlimit={limit}")
        if files is None:
            rsync.append(source.rstrip("/") + "/")
        else:
            rsync += ["--relative", "--omit-dir-times", "--"]
            rsync.extend(source.rstrip("/") + "/./" + file for file in files)
        rsync.append(f"root@{endpoint['host']}:./")
        child = None
        try:
            child = subprocess.Popen([*self.wsl, "bash", "-c",
                                      'printf "%s\n" "$$" > "$1"; shift; export LC_ALL=C; exec "$@"',
                                      "vi-cloud", pidfile, *rsync],
                                     creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                                     stdout=subprocess.PIPE if capture else None,
                                     stderr=subprocess.STDOUT if capture else None)
            yield child
        finally:
            try:
                action = 'if test -f "$1"; then read -r pid < "$1"; kill -TERM "$pid" 2>/dev/null || :; fi; ' if child and child.poll() is None else ''
                self.shell(action + 'rm -f -- "$1" "$2"', pidfile, known)
            finally:
                if child and child.poll() is None:
                    try:
                        child.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait()


@contextmanager
def session(modal, client, name, commit_seconds=60, workers=1):
    fn = modal.Function.from_name(APP, "receive")
    with modal.Queue.ephemeral() as control:
        call = fn.spawn(client.public_key, name, control, commit_seconds, workers) if workers != 1 else fn.spawn(client.public_key, name, control, commit_seconds)
        try:
            deadline = time.monotonic() + 150
            while time.monotonic() < deadline:
                try:
                    endpoint = control.get(timeout=2, partition="ready")
                    break
                except queue.Empty:
                    try:
                        call.get(timeout=0)
                    except TimeoutError:
                        continue
                    raise ConnectionLost("Receiver exited during startup")
            else:
                raise ConnectionLost("Receiver did not start within 150 seconds")
            yield endpoint, control, call
        finally:
            try:
                control.put("stop", partition="command")
                call.get(timeout=180)
            except Exception as error:
                # A hard stop or dropped Modal API connection is expected during
                # recovery. The remote lease closes an orphaned receiver.
                print(f"Receiver did not confirm its final checkpoint: {type(error).__name__}", flush=True)


def bonded_endpoints(client, endpoint):
    command = "Get-NetIPConfiguration | Where-Object InterfaceAlias -in 'MOBILE','TRUE-ETHERNET' | ForEach-Object { [pscustomobject]@{name=$_.InterfaceAlias;index=$_.InterfaceIndex;address=@($_.IPv4Address.IPAddress)[0];gateway=$_.IPv4DefaultGateway.NextHop} } | ConvertTo-Json -Compress"
    interfaces = {item["name"]: item for item in json.loads(subprocess.check_output(
        ["powershell.exe", "-NoProfile", "-Command", command], text=True))}
    relays = endpoint.get("relays", [])
    if len(relays) != 2 or tuple(relays[0]) == tuple(relays[1]):
        raise ConnectionLost("Modal did not assign two different tunnel endpoints")
    python = client.linux_path(Path(sys.executable))
    helper = Path(__file__).resolve().with_name("modal_bound_ssh.py").as_posix()
    results = []
    for alias, (host, port), count in zip(("MOBILE", "TRUE-ETHERNET"), relays, (4, 2)):
        adapter = interfaces.get(alias)
        if not adapter or not adapter["address"] or not adapter["gateway"]:
            raise ConnectionLost(f"{alias} needs an IPv4 address and gateway")
        proxy = shlex.join([python, "-u", helper, str(adapter["index"]), adapter["address"], "%h", "%p"])
        print(f"{count} streams via {alias} to relay {host}:{port}.", flush=True)
        results.extend([dict(endpoint, host=host, port=port, proxy=proxy)] * count)
    return results


def upload(modal, client, source, name, limit, pause_file=None, batches=(None,)):
    def check_pause():
        if pause_file and pause_file.exists():
            raise KeyboardInterrupt

    print(f"Uploading {source} to {VOLUME}/{name}.", flush=True)
    delay = 2
    while True:
        check_pause()
        try:
            with session(modal, client, name, workers=len(batches)) as (endpoint, control, call):
                endpoints = bonded_endpoints(client, endpoint) if len(batches) == 6 else [endpoint] * len(batches)
                failures = 0
                while True:
                    started = time.monotonic()
                    with ExitStack() as stack:
                        per_worker = max(1, limit // len(batches)) if limit else 0
                        jobs = [stack.enter_context(client.transfer(source, target, per_worker, files=batch))
                                for target, batch in zip(endpoints, batches)]
                        ping_after = 0.0
                        while True:
                            codes = [job.poll() for job in jobs]
                            if all(code is not None for code in codes) or any(codes):
                                break
                            check_pause()
                            if time.monotonic() >= ping_after:
                                control.put("ping", partition="command")
                                ping_after = time.monotonic() + 15
                            time.sleep(0.5)
                        code = next((job.returncode for job in jobs if job.returncode), 0)
                    if code == 0:
                        print("Transfer finished. Waiting for the final Volume checkpoint.", flush=True)
                        control.put("stop", partition="command")
                        call.get(timeout=600)
                        print("Upload committed.", flush=True)
                        return
                    if code not in RETRYABLE:
                        raise SystemExit(f"rsync exited with code {code}. Correct the reported error and rerun to resume.")
                    failures = 1 if time.monotonic() - started > 90 else failures + 1
                    if failures >= 3:
                        raise ConnectionLost("The same tunnel has failed repeatedly")
                    print(f"Connection interrupted (rsync {code}); retrying in {delay}s.", flush=True)
                    time.sleep(delay)
                    delay = min(delay * 2, 30)
                    try:
                        call.get(timeout=0)
                    except TimeoutError:
                        continue
                    raise ConnectionLost("Receiver stopped")
        except KeyboardInterrupt:
            raise
        except (ConnectionLost, OSError, modal.exception.Error) as error:
            if isinstance(error, (modal.exception.AuthError, modal.exception.NotFoundError, modal.exception.InvalidError)):
                raise
            print(f"Receiver unavailable ({error}); reconnecting in {delay}s.", flush=True)
            time.sleep(delay)
            delay = min(delay * 2, 30)


def read_stat(output, label):
    match = re.search(rf"^{re.escape(label)}:\s*([0-9,]+)", output, re.MULTILINE)
    if not match:
        raise RuntimeError(f"Missing rsync statistic: {label}\n{output}")
    return int(match.group(1).replace(",", ""))


def verify(modal, client):
    name = "vi-rsync-test-" + uuid.uuid4().hex[:12]
    volume = modal.Volume.from_name(VOLUME)
    with tempfile.TemporaryDirectory(prefix="vi-rsync-fixture-") as path:
        path = Path(path)
        (path / "a-done.bin").write_bytes(os.urandom(128 << 10))
        big = path / "z-partial.bin"
        big.write_bytes(os.urandom(24 << 20))
        source = client.linux_path(path)
        print(f"Testing a throttled upload to {name}.", flush=True)
        with session(modal, client, name, commit_seconds=5) as (old, control, call):
            with client.transfer(source, old, limit=1024, capture=True) as interrupted:
                for _ in range(20):
                    if interrupted.poll() is not None:
                        raise RuntimeError(interrupted.communicate()[0].decode(errors="replace"))
                    try:
                        sizes = {Path(entry.path).name: entry.size for entry in volume.iterdir(name, recursive=False)}
                    except (FileNotFoundError, modal.exception.NotFoundError):
                        sizes = {}
                    partial = sizes.get(big.name, 0)
                    if sizes.get("a-done.bin") == 128 << 10 and (1 << 20) < partial < big.stat().st_size:
                        break
                    time.sleep(1)
                else:
                    raise RuntimeError("No committed partial file appeared during the active transfer")
                print(f"Independent Volume read saw the completed file and {partial:,} bytes of the partial file. Stopping the receiver container.", flush=True)
                call.cancel(terminate_containers=True)
                interrupted.wait(timeout=45)
                if interrupted.returncode == 0:
                    raise RuntimeError("The transfer completed before it could be interrupted")

        with session(modal, client, name, commit_seconds=5) as (new, control, call):
            initial = new["initial_sizes"].get(big.name, 0)
            if new["container"] == old["container"] or not partial <= initial < big.stat().st_size:
                raise RuntimeError(f"Fresh receiver did not see the partial file: {new['initial_sizes']}")
            print(f"New container mounted {initial:,} saved bytes.", flush=True)
            with client.transfer(source, new, capture=True) as resumed:
                output = resumed.communicate(timeout=60)[0].decode(errors="replace")
                if resumed.returncode:
                    raise RuntimeError(output)
            matched = read_stat(output, "Matched data")
            literal = read_stat(output, "Literal data")
            transferred = read_stat(output, "Number of regular files transferred")
            if matched < 1 << 20 or literal >= big.stat().st_size or transferred != 1:
                raise RuntimeError("Resume did not reuse partial blocks or skip the completed file\n" + output)
            print(f"Resume used {matched:,} existing bytes and sent {literal:,} new bytes. The completed file was skipped.", flush=True)
            control.put("stop", partition="command")
            call.get(timeout=90)

        for file in path.iterdir():
            sha = hashlib.sha256()
            for data in volume.read_file(f"{name}/{file.name}"):
                sha.update(data)
            if sha.hexdigest() != hashlib.sha256(file.read_bytes()).hexdigest():
                raise RuntimeError(f"Checksum mismatch for {file.name}")
        volume.remove_file(name, recursive=True)
        print("PASS: both persisted SHA-256 checks matched. The isolated test folder was removed.", flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, help="Folder containing your own game files to upload")
    cli.add_argument("--profile", default=None, help="Modal profile; defaults to MODAL_PROFILE / Modal default")
    cli.add_argument("--distro", default="Ubuntu")
    cli.add_argument("--limit-kib", type=int, default=0)
    cli.add_argument("--pause-file", type=Path)
    cli.add_argument("--workers", type=int, choices=(1, 2, 3, 4, 6), default=1)
    cli.add_argument("--verify", action="store_true", help="Test resume using a temporary 24 MiB fixture")
    args = cli.parse_args()
    if args.limit_kib < 0:
        cli.error("--limit-kib must be zero or a positive rate")
    if args.profile:
        os.environ["MODAL_PROFILE"] = args.profile
    import modal

    client = WindowsClient(args.distro)
    try:
        if args.verify:
            verify(modal, client)
        else:
            folder = Path(args.source).resolve(strict=True)
            if not folder.is_dir():
                cli.error("The source must be a directory")
            batches = (None,)
            if args.workers > 1:
                files = [(p.stat().st_size, p.relative_to(folder).as_posix()) for p in folder.rglob('*')
                         if p.is_file() and not p.is_symlink() and p.suffix.lower() != '.aria2']
                groups = [[] for _ in range(args.workers)]
                totals = [0] * args.workers
                for size, name in sorted(files, reverse=True):
                    index = min(range(args.workers), key=lambda i: (totals[i], len(groups[i])))
                    groups[index].append(name)
                    totals[index] += size
                batches = tuple(group for group in groups if group) or (None,)
                print(f"Using {len(batches)} SSH stream(s). Progress lines are per stream.", flush=True)
            upload(modal, client, client.linux_path(folder), folder.name, args.limit_kib, args.pause_file, batches)
    except KeyboardInterrupt:
        print("Paused. Rerun the same command to continue from the Volume checkpoint.", flush=True)


if __name__ == "__main__":
    main()
