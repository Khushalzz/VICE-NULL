"""Modal CPU build of `mandy-consumer-lab` (`experimental/resident-consumers`).

Reuses the shared `cargo-xwin` builder image and `vi-cloud-rust-cache` volume.
Uploads `mandy-consumer-lab` (excluding `target/`, `.git/`, and `.env`), builds
`--profile play -p leonida --features diagnostics` across 8 Modal CPUs, and
downloads the binary to `mandy-consumer-lab/target/play/leonida.exe`.
CPU only. No GPU session.
"""

import hashlib
import os
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

import modal

GT = Path(__file__).resolve().parents[2]
app = modal.App("vi-cloud-mandy-consumer-builder")
cache_vol = modal.Volume.from_name("vi-cloud-rust-cache", create_if_missing=True)

LOCAL_TAR = GT / "artifacts/mandy-consumer-src.tar.gz"

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install(
        "curl", "wget", "gnupg", "ca-certificates", "build-essential",
        "pkg-config", "git", "perl", "file",
    )
    .run_commands(
        "curl -fsSL https://apt.llvm.org/llvm-snapshot.gpg.key | gpg --dearmor -o /usr/share/keyrings/llvm.gpg",
        'echo "deb [signed-by=/usr/share/keyrings/llvm.gpg] http://apt.llvm.org/bookworm/ llvm-toolchain-bookworm-20 main" > /etc/apt/sources.list.d/llvm.list',
        "apt-get update && apt-get install -y --no-install-recommends clang-20 lld-20 llvm-20",
        "ln -sf /usr/bin/clang-20 /usr/local/bin/clang && ln -sf /usr/bin/clang++-20 /usr/local/bin/clang++ && ln -sf /usr/bin/clang-20 /usr/local/bin/clang-cl && ln -sf /usr/bin/lld-20 /usr/local/bin/lld && ln -sf /usr/bin/lld-20 /usr/local/bin/lld-link && ln -sf /usr/bin/llvm-ar-20 /usr/local/bin/llvm-ar && ln -sf /usr/bin/llvm-ar-20 /usr/local/bin/llvm-lib && ln -sf /usr/bin/llvm-ranlib-20 /usr/local/bin/llvm-ranlib",
        "/usr/local/bin/clang-cl --version && /usr/local/bin/lld-link --version",
    )
    .env({
        "RUSTUP_HOME": "/opt/rustup",
        "CARGO_HOME": "/opt/cargo",
        "PATH": "/opt/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
    })
    .run_commands(
        "curl -fsSL https://sh.rustup.rs | sh -s -- -y --default-toolchain 1.98.1 --profile minimal --target x86_64-pc-windows-msvc",
        "rustup component add rustfmt clippy --toolchain 1.98.1",
        "cargo install --locked cargo-xwin",
    )
)


def _sync_tree(src_root: Path, dst_root: Path) -> tuple[int, int]:
    dst_root.mkdir(parents=True, exist_ok=True)
    updated = 0
    kept = 0
    seen_files: set[Path] = set()
    for p in src_root.rglob("*"):
        rel = p.relative_to(src_root)
        target = dst_root / rel
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        if not p.is_file():
            continue
        seen_files.add(rel)
        if target.exists() and target.is_file():
            if target.stat().st_size == p.stat().st_size:
                h_src = hashlib.blake2b(p.read_bytes(), digest_size=16).digest()
                h_dst = hashlib.blake2b(target.read_bytes(), digest_size=16).digest()
                if h_src == h_dst:
                    kept += 1
                    continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        updated += 1
    for p in list(dst_root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(dst_root)
            if rel not in seen_files:
                p.unlink()
    return updated, kept


@app.function(image=image, cpu=8, memory=16384, timeout=1200,
              volumes={"/cache": cache_vol}, retries=0)
def build_leonida():
    cache_vol.reload()
    cpu_count = os.cpu_count() or 8
    print(f"HOST cpus={cpu_count}", flush=True)
    for d in ("/cache/cargo", "/cache/xwin", "/cache/mandy-target", "/cache/out-consumer"):
        Path(d).mkdir(parents=True, exist_ok=True)
    for p in Path("/cache/xwin").iterdir():
        if p.is_symlink():
            p.unlink()
    stage = Path("/tmp/src_stage")
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True, exist_ok=True)
    t_extract = time.monotonic()
    with tarfile.open("/cache/src/mandy-consumer-src.tar.gz", "r:gz") as tf:
        tf.extractall(stage)
    updated, kept = _sync_tree(stage / "mandy-consumer-lab", Path("/cache/mandy-src/consumer"))
    print(f"SRC_SYNC elapsed_s={time.monotonic() - t_extract:.2f} updated={updated} kept={kept}", flush=True)
    env = os.environ | {
        "CARGO_HOME": "/cache/cargo",
        "XWIN_CACHE_DIR": "/cache/xwin",
        "CARGO_TARGET_DIR": "/cache/mandy-target",
        "XWIN_ACCEPT_LICENSE": "1",
    }
    t0 = time.monotonic()
    try:
        subprocess.run(
            ["cargo", "xwin", "build", "--profile", "play", "-p", "leonida",
             "--features", "diagnostics", "--target", "x86_64-pc-windows-msvc",
             "-j", str(cpu_count)],
            cwd="/cache/mandy-src/consumer", env=env, check=True)
    finally:
        exe = Path("/cache/mandy-target/x86_64-pc-windows-msvc/play/leonida.exe")
        if exe.exists():
            shutil.copy2(exe, "/cache/out-consumer/leonida.exe")
        cache_vol.commit()
    elapsed = time.monotonic() - t0
    exe = Path("/cache/out-consumer/leonida.exe")
    sha = hashlib.sha256(exe.read_bytes()).hexdigest()
    file_out = subprocess.check_output(["file", str(exe)], text=True).strip()
    print(f"MANDY_CONSUMER_BUILD_OK elapsed_s={elapsed:.2f} exe_bytes={exe.stat().st_size} sha256={sha} file={file_out}", flush=True)
    return {"elapsed_s": elapsed, "exe_bytes": exe.stat().st_size, "sha256": sha}


@app.local_entrypoint()
def main():
    candidates = (
        GT / "mandy-consumer-lab",
        GT / "local-builds/mandy-consumer-lab",
        GT / "experiments/mandy-consumer-lab",
        GT.parent / "mandy-consumer-lab",
    )
    if os.environ.get("VI_CLOUD_ASSET_PARENT"):
        candidates = (Path(os.environ["VI_CLOUD_ASSET_PARENT"]) / "mandy-consumer-lab", *candidates)
    src = next((p for p in candidates if (p / "Cargo.toml").is_file()), None)
    if src is None:
        raise FileNotFoundError("Supply an authorized mandy-consumer-lab source tree")
    LOCAL_TAR.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(LOCAL_TAR, "w:gz") as tf:
        def source_only(entry):
            if entry.issym() or entry.islnk() or set(Path(entry.name).parts) & {"target", ".git", ".env"}:
                return None
            return entry
        tf.add(src, arcname="mandy-consumer-lab", filter=source_only)
    print(f"TAR_OK path={LOCAL_TAR} bytes={LOCAL_TAR.stat().st_size}", flush=True)
    t0 = time.monotonic()
    with cache_vol.batch_upload(force=True) as batch:
        batch.put_file(str(LOCAL_TAR), "/src/mandy-consumer-src.tar.gz")
    print(f"UPLOAD_OK elapsed_s={time.monotonic() - t0:.2f}", flush=True)
    res = build_leonida.remote()
    out_exe = src / "target/play/leonida.exe"
    out_exe.parent.mkdir(parents=True, exist_ok=True)
    t_dl = time.monotonic()
    with open(out_exe, "wb") as f:
        for chunk in cache_vol.read_file("out-consumer/leonida.exe"):
            f.write(chunk)
    print(f"DOWNLOAD_OK elapsed_s={time.monotonic() - t_dl:.2f} path={out_exe} bytes={out_exe.stat().st_size} result={res}", flush=True)
