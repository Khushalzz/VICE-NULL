"""Offline player smoke test with optional read-only Modal volume check (--online)."""
import argparse
from contextlib import nullcontext, redirect_stdout
import importlib
import io
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch

VKX_DIR = Path(__file__).resolve().parent
REPO_ROOT = VKX_DIR.parent
for entry in (str(REPO_ROOT), str(VKX_DIR)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

os.environ["VI_CLOUD_VKX"] = "1"
import av
import sounddevice
from PyQt6 import QtWidgets
import stream_client
import stream_server as server
from vkx_runtime import NativeSession, parse_vkx_overrides, play_archive, save_slots, check_volume


def check():
    if server.PLAY_GPU not in ("L4", "L40S") or set(server.STREAM_VOLUMES) != {
            "/vkx_cache", "/nativ64_app", "/tmp/vi_cloud_v2_game", "/game_assets"}:
        raise RuntimeError("Unexpected native GPU or volume configuration")
    for filename in ("patch_vkx_queue.py", "patch_wsi_capture_size.py", "vi_input_daemon.c"):
        if not (REPO_ROOT / "native" / filename).is_file():
            raise FileNotFoundError(filename)
    payload = "data/7952987A/saves/0009000000000001/00000000-0000-0000-0000-00007952987a/SARC0015~f3ad35e1a05a7da0/v169/0"
    if save_slots([(payload, 322384)]) != ["SARC0015"]:
        raise RuntimeError("Nested save detection failed")
    av.CodecContext.create("h264", "r")
    endpoints = Mock()
    endpoints.get.return_value = (("localhost", 1), ("localhost", 2), ("localhost", 3), {})
    endpoints.get_many.return_value = []
    call = Mock(object_id="offline")
    with tempfile.TemporaryDirectory() as tmp:
        session = NativeSession.__new__(NativeSession)
        session.log = Path(tmp) / "title.log"
        session.log.write_text("frame 1\n")
        if session.poll() is not None:
            raise RuntimeError("Active title detected as stopped")
        session.log.write_text("exit 125\n")
        if session.poll() != 125:
            raise RuntimeError("Failed to detect title exit")
        for label in ("nvidia", "pipelines"):
            guarded = play_archive(Path(tmp), label, True)
            assert guarded == play_archive(Path(tmp), label, True, writing=True)
            assert guarded != play_archive(Path(tmp), label, False)
            assert play_archive(Path(tmp), label, False, gpu="L4") != guarded
        parsed = parse_vkx_overrides(
            ["--set", "NATIV64_VKX_HEAP_WATCH=on"],
            "NATIV64_VKX_NULL_TABLE_GUARD=on",
        )
        assert parsed == {"NATIV64_VKX_HEAP_WATCH": "on", "NATIV64_VKX_NULL_TABLE_GUARD": "on"}
        importlib.import_module("build_vkx32")
        importlib.import_module("prepare_vkx")
        session.log.write_text("F f3317 gpu.device_lost operation=vkQueueSubmit2.batch\n" + "x" * 8192 + "\nexit 1\n")
        try:
            session.poll()
        except RuntimeError as exc:
            assert "f3317" in str(exc)
        else:
            raise AssertionError("Device loss hidden by log tail")
        with (patch.object(server.modal.Queue, "ephemeral", return_value=nullcontext(endpoints)),
              patch.object(server, "__file__", str(Path(tmp) / "stream_server.py")),
              patch.object(server, "run_stream_server") as remote,
              patch.object(stream_client, "run_play") as player, redirect_stdout(io.StringIO())):
            remote.spawn.return_value = call
            server.main(app_kind="nativ64", mode="play", record_play=True, duration=600)
            remote.spawn.assert_called_once()
            player.assert_called_once()
            call.cancel.assert_called_once()
            if remote.spawn.call_args.args[4:7] != (1920, 1080, 60):
                raise RuntimeError("Unexpected server video settings")
            if player.call_args.args != endpoints.get.return_value[:3]:
                raise RuntimeError("Player did not receive all three endpoints")
            if player.call_args.kwargs["token"] != remote.spawn.call_args.args[2]:
                raise RuntimeError("Player authentication mismatch")
    print(f"Offline check passed. {server.PLAY_GPU}, 1080p60 target, H.264 decoder, player handoff and shutdown.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate VKX runtime configuration offline (add --online for Modal volume check).")
    parser.add_argument("--online", action="store_true", help="Also verify populated save slots on Modal vi-cloud-play-state volume")
    args = parser.parse_args()
    check()
    if args.online or os.environ.get("VI_VKX_CHECK_VOLUME") == "1":
        check_volume()
