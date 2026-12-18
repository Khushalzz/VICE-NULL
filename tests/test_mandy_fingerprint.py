import ast
import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest


def load_function(name, **scope):
    # Load only the function; importing cloud_runtime would construct a Modal image.
    source = Path(__file__).resolve().parents[1] / "cloud_runtime.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(source), "exec"), scope)
    return scope[name]


class RuntimeFingerprintTests(unittest.TestCase):
    def test_changed_leonida_bytes_change_runtime_fingerprint(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            shim = "native/gvisor_sigsegv_fix.c"
            for name, content in {
                "opt/vkd3d-proton-3.2/COMMIT.txt": b"vkd3d",
                "opt/vulkan-wsi-layer/.git/HEAD": b"wsi",
                "opt/vi-cloud/" + shim: b"shim",
            }.items():
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
            def sandbox_path(value):
                value = Path(value)
                return root / str(value).lstrip("/") if str(value).startswith(("/opt/", "/usr/")) else value
            manifest = {"vkd3d_commit": "vkd3d", "wsi_commit": "wsi", "victory_commit": "stub",
                        "sha256": {shim: hashlib.sha256(b"shim").hexdigest()}}
            fingerprint = load_function("fingerprint", Path=sandbox_path, hashlib=hashlib,
                                        MANIFEST=manifest, subprocess=SimpleNamespace(check_output=lambda *a, **k: "wine-test"))
            runtime = root / "leonida.exe"
            self.assertNotIn("leonida.exe", fingerprint(root)["sha256"])
            runtime.write_bytes(b"first")
            first = fingerprint(root)["sha256"]["leonida.exe"]
            self.assertEqual(first, hashlib.sha256(b"first").hexdigest())
            runtime.write_bytes(b"second")
            self.assertNotEqual(first, fingerprint(root)["sha256"]["leonida.exe"])
