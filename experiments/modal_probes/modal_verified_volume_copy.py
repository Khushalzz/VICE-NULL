"""Detached file-by-file copy between authorized Modal workspaces."""

import hashlib
import os
from pathlib import Path, PurePosixPath

import modal

VOLUME = "victory-game-assets"
FOLDER = "GTA6.Xbox.v1.0.2.1-CYBERLEEK"
app = modal.App("vi-cloud-verified-volume-copy")
source = modal.Volume.from_name(VOLUME, environment_name="main")

auth = {"DEST_TOKEN_ID": "", "DEST_TOKEN_SECRET": ""}
if modal.is_local():
    from modal.config import config

    auth = {
        key: config.get(setting, profile="your-modal-profile", use_env=False)
        for key, setting in (("DEST_TOKEN_ID", "token_id"), ("DEST_TOKEN_SECRET", "token_secret"))
    }
    if not all(auth.values()):
        raise RuntimeError("Missing credentials for the your-modal-profile profile")

def digest_stream(chunks):
    digest = hashlib.sha256()
    size = 0
    for chunk in chunks:
        digest.update(chunk)
        size += len(chunk)
    return size, digest.hexdigest()

def destination_inventory(volume):
    try:
        entries = volume.listdir("/", recursive=True)
    except FileNotFoundError:
        return set()
    return {str(PurePosixPath(entry.path)).lstrip("/") for entry in entries}

@app.function(
    image=modal.Image.debian_slim(python_version="3.11"),
    volumes={"/source": source.with_mount_options(read_only=True)},
    secrets=[modal.Secret.from_dict(auth)],
    cpu=4,
    memory=4096,
    timeout=86400,
    retries=0,
)
def transfer():
    client = modal.Client.from_credentials(os.environ["DEST_TOKEN_ID"], os.environ["DEST_TOKEN_SECRET"])
    destination = modal.Volume.from_name(
        VOLUME, environment_name="main", client=client, create_if_missing=True, version=2,
    )
    mount = Path("/source")
    root = mount / FOLDER
    if not root.is_dir():
        raise FileNotFoundError(root)
    paths = []
    for path in root.rglob("*"):
        if path.is_symlink():
            raise RuntimeError(f"Unexpected symlink in source folder: {path.relative_to(mount)}")
        if path.is_file():
            paths.append(path)
    if not paths:
        raise RuntimeError("Source folder has no files")
    paths.sort(key=lambda path: (path.stat().st_size, path.as_posix()))
    total = sum(path.stat().st_size for path in paths)
    existing = destination_inventory(destination)
    verified = 0
    copied = 0
    manifest = hashlib.sha256()
    print(f"TRANSFER_START files={len(paths)} bytes={total} already_present={len(existing)}", flush=True)
    for i, path in enumerate(paths, 1):
        relative = path.relative_to(mount).as_posix()
        remote = "/" + relative
        before = path.stat()
        with path.open("rb") as stream:
            expect = digest_stream(iter(lambda: stream.read(8 << 20), b""))
        print(f"FILE_START {i}/{len(paths)} bytes={expect[0]} path={relative}", flush=True)
        if relative not in existing:
            with destination.batch_upload() as upload:
                upload.put_file(path, remote)
            copied += expect[0]
            phase = "uploaded"
        else:
            phase = "resumed"
        actual = digest_stream(destination.read_file(remote))
        after = path.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise RuntimeError(f"Source file changed during transfer: {relative}")
        if actual != expect:
            raise RuntimeError(f"Destination checksum mismatch: {relative}; expected={expect} actual={actual}")
        verified += actual[0]
        manifest.update(f"{relative}\0{actual[0]}\0{actual[1]}\n".encode())
        print(f"FILE_VERIFIED {i}/{len(paths)} {phase} {verified}/{total} sha256={actual[1]} {relative}", flush=True)
    print(f"TRANSFER_VERIFIED files={len(paths)} bytes={verified} uploaded={copied} manifest_sha256={manifest.hexdigest()}",
          flush=True)

