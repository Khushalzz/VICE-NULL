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


class MandyChannelTests(unittest.TestCase):
    def test_explicit_perfexp_never_uses_legacy(self):
        resolve = load_function("resolve_leonida_executable", Path=Path, os=os)
        with TemporaryDirectory() as directory:
            assets, builds = Path(directory) / "assets", Path(directory) / "builds"
            legacy = assets / "mandy/target/play/leonida.exe"
            legacy.parent.mkdir(parents=True)
            legacy.touch()
            self.assertEqual(resolve(assets, builds, {}), legacy)
            with self.assertRaises(FileNotFoundError):
                resolve(assets, builds, {"VI_CLOUD_MANDY_CHANNEL": "perfexp"})
            with self.assertRaises(ValueError):
                resolve(assets, builds, {"VI_CLOUD_MANDY_CHANNEL": "perfxep"})
            (assets / "mandy-perfexp").mkdir()
            selected = builds / "mandy-perfexp/d3d12/target/diag/leonida.exe"
            selected.parent.mkdir(parents=True)
            selected.touch()
            self.assertEqual(resolve(assets, builds, {"VI_CLOUD_MANDY_CHANNEL": "perfexp"}), selected)
