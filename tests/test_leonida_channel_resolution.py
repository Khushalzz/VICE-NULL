import tempfile
import unittest
from pathlib import Path

import cloud_runtime


class LeonidaChannelResolutionTests(unittest.TestCase):
    def test_explicit_exe_override_valid_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / "custom-leonida.exe"
            exe.write_bytes(b"MZ")
            self.assertEqual(
                cloud_runtime.resolve_leonida_executable(root, root / "local-builds", {"VI_CLOUD_LEONIDA_EXE": str(exe)}),
                exe,
            )
            with self.assertRaises(FileNotFoundError):
                cloud_runtime.resolve_leonida_executable(
                    root, root / "local-builds", {"VI_CLOUD_LEONIDA_EXE": str(root / "missing.exe")}
                )

    def test_consumer_flat_layout_resolution_and_missing_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            consumer_dir = root / "mandy-consumer-lab"
            consumer_dir.mkdir(parents=True)
            with self.assertRaises(FileNotFoundError):
                cloud_runtime.resolve_leonida_executable(
                    root, root / "local-builds", {"VI_CLOUD_MANDY_CHANNEL": "consumer"}
                )
            flat_play = consumer_dir / "target/play/leonida.exe"
            flat_play.parent.mkdir(parents=True)
            flat_play.write_bytes(b"MZ")
            self.assertEqual(
                cloud_runtime.resolve_leonida_executable(
                    root, root / "local-builds", {"VI_CLOUD_MANDY_CHANNEL": "consumer"}
                ),
                flat_play,
            )

    def test_perfexp_falls_back_to_local_builds_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            builds = root / "local-builds"
            nested_play = builds / "mandy-perfexp/d3d12/target/play/leonida.exe"
            nested_play.parent.mkdir(parents=True)
            nested_play.write_bytes(b"MZ")
            self.assertEqual(
                cloud_runtime.resolve_leonida_executable(root, builds, {"VI_CLOUD_MANDY_CHANNEL": "perfexp"}),
                nested_play,
            )


if __name__ == "__main__":
    unittest.main()
