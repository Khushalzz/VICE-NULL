"""Verify a private filtered source set and optionally expand one variant offline."""
import argparse
import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def inside(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValueError(relative)
    return path


def digest(files):
    data = json.dumps(files, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def verify(root):
    catalog = json.loads((root / "runtimes/manifest.json").read_text("utf8"))
    expected = {v["id"]: v for v in catalog["variants"]}
    snapshots = {}
    expected_hashes = {}
    for item in json.loads((root / "private-inclusion.json").read_text("utf8")):
        key = item["id"]
        spec = expected[key]
        if key in snapshots or any(item[k] != spec[k] for k in ("path", "base", "sha256")):
            raise ValueError(key)
        files = snapshots[item["base"]].copy() if item["base"] else {}
        folder = inside(root, item["path"])
        for name in item["removed"]:
            del files[name]
        for name, checksum in item["files"].items():
            if Path(name).is_absolute() or ".." in Path(name).parts or chr(92) in name or ":" in name:
                raise ValueError(name)
            path = inside(folder, name)
            if path.is_file():
                if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
                    raise ValueError(path)
                files[name] = path
            elif name not in files or item["files"][name] != expected_hashes[files[name]]:
                raise ValueError(name)
        if set(files) != set(item["files"]) or digest(item["files"]) != spec["sha256"]:
            raise ValueError(key)
        snapshots[key] = files
        for name, path in files.items():
            expected_hashes[path] = item["files"][name]
    if snapshots.keys() != expected.keys():
        raise ValueError("incomplete inventory")
    return snapshots


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--expand", metavar="ID")
    mode.add_argument("--list", action="store_true")
    args = parser.parse_args()
    if args.list:
        catalog = json.loads((ROOT / "runtimes/manifest.json").read_text("utf8"))
        for row in catalog["variants"]:
            print(row["id"], row["base"] or "-", row["selected_files"], row["sha256"])
        raise SystemExit(0)
    if not (ROOT / "private-inclusion.json").is_file():
        parser.error("Requires a separately supplied authorized private source set")
    trees = verify(ROOT)
    print(f"Verified {len(trees)} filtered source distributions")
    if args.expand:
        if args.expand not in trees:
            parser.error("Unknown variant")
        files = trees[args.expand]
        output = inside(ROOT, "local-builds/" + args.expand)
        output.mkdir(parents=True, exist_ok=False)
        for name, source in files.items():
            dest = inside(output, name)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
        print(output)
