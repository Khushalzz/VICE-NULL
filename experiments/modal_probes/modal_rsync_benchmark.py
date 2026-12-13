"""Compare one and two SSH streams using disjoint temporary files."""
from contextlib import ExitStack
import argparse
import hashlib
import os
from pathlib import Path
import tempfile
import time
import uuid

from modal_rsync_upload import VOLUME, WindowsClient, session


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--streams", type=int, choices=(1, 2), nargs="+", default=[1, 2])
    args = cli.parse_args()
    os.environ["MODAL_PROFILE"] = "your-modal-profile"
    import modal

    client = WindowsClient("Ubuntu")
    volume = modal.Volume.from_name(VOLUME)
    size = 48 << 20
    with tempfile.TemporaryDirectory() as base:
        folders = [Path(base) / label for label in ("a", "b")]
        for folder in folders:
            folder.mkdir()
            (folder / (folder.name + ".bin")).write_bytes(os.urandom(size))
        for workers in args.streams:
            dest = "vi-rsync-bench-" + uuid.uuid4().hex[:10]
            try:
                with session(modal, client, dest) as (endpoint, control, call):
                    started = time.monotonic()
                    for batch in range(0, len(folders), workers):
                        with ExitStack() as stack:
                            jobs = [stack.enter_context(client.transfer(client.linux_path(folder), endpoint, capture=True))
                                    for folder in folders[batch:batch + workers]]
                            for job in jobs:
                                output, _ = job.communicate(timeout=100)
                                if job.returncode:
                                    raise RuntimeError(output.decode(errors="replace"))
                    seconds = time.monotonic() - started
                    print(f"{workers} stream(s): {2*size/1e6:.2f} MB in {seconds:.2f}s = {2*size/1e6/seconds:.2f} MB/s", flush=True)
                    control.put("stop", partition="command")
                    call.get(timeout=90)
                for folder in folders:
                    file = folder / (folder.name + ".bin")
                    digest = hashlib.sha256()
                    for chunk in volume.read_file(f"{dest}/{file.name}"):
                        digest.update(chunk)
                    if digest.digest() != hashlib.sha256(file.read_bytes()).digest():
                        raise RuntimeError(f"Checksum mismatch for {file.name}")
            finally:
                try:
                    volume.remove_file(dest, recursive=True)
                except (FileNotFoundError, modal.exception.NotFoundError):
                    pass


if __name__ == "__main__":
    main()
