"""VI-Cloud v2 Windows gaming client: PyQt6 fullscreen, Intel QSV HW decode, Raw Mouse, & Audio."""

import argparse
from collections import deque
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import queue
import select
import socket
import ssl
import struct
import threading
import time

import av
import numpy as np
from PIL import Image

from stream_protocol import (
    FLAG_KEYFRAME,
    MAGIC_AUDIO,
    MAGIC_VIDEO,
    connect_tls,
    now_us,
    read_packet,
)

# Windows VK -> X11 keysym mapping for simultaneous hold/release
VK_MAP = {vk: chr(vk).lower() for vk in range(0x41, 0x5B)}
VK_MAP.update({vk: chr(vk) for vk in range(0x30, 0x3A)})
VK_MAP.update({
    0x20: "space", 0x0D: "Return", 0x1B: "Escape", 0x09: "Tab", 0x08: "BackSpace",
    0x10: "Shift_L", 0xA0: "Shift_L", 0xA1: "Shift_R",
    0x11: "Control_L", 0xA2: "Control_L", 0xA3: "Control_R",
    0x12: "Alt_L", 0xA4: "Alt_L",
    0x14: "Caps_Lock", 0x2D: "Insert", 0x2E: "Delete", 0x24: "Home", 0x23: "End",
    0x21: "Page_Up", 0x22: "Page_Down",
    0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
    0x6A: "KP_Multiply", 0x6B: "KP_Add", 0x6D: "KP_Subtract", 0x6E: "KP_Decimal", 0x6F: "KP_Divide",
    0xBD: "minus", 0xBB: "equal", 0xDB: "bracketleft", 0xDC: "backslash", 0xDD: "bracketright",
    0xBC: "comma", 0xBE: "period", 0xBF: "slash", 0xBA: "semicolon",
    0xDE: "apostrophe", 0xC0: "grave",
})
VK_MAP.update({0x60 + i: f"KP_{i}" for i in range(10)})
VK_MAP.update({0x70 + i: f"F{i + 1}" for i in range(12)})


def connect_tls_tuned(host: str, port: int, token: str, timeout: float = 15.0, rcvbuf: int = 0):
    sock = connect_tls(host, port, token, timeout=timeout)
    if rcvbuf > 0:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, rcvbuf)
        except OSError:
            pass
    return sock


def create_hw_decoder():
    for name in ("h264_qsv", "h264"):
        try:
            ctx = av.CodecContext.create(name, "r")
            if name == "h264_qsv":
                ctx.options = {"async_depth": "1"}
            else:
                ctx.thread_count = 2
                flags = av.codec.context.Flags
                ctx.flags |= getattr(flags, "low_delay", getattr(flags, "LOW_DELAY", 0))
            return ctx, name
        except Exception:
            continue
    raise RuntimeError("No H.264 decoder available in PyAV")


class ControlClient:
    """Single-thread non-blocking TLS control loop with auto-reconnect and RTT ping/pong."""

    def __init__(self, host: str, port: int, token: str):
        self.host = host
        self.port = port
        self.token = token
        self.stop_event = threading.Event()
        self.connected = threading.Event()
        self.send_q: deque[dict] = deque()
        self.send_lock = threading.Lock()
        self.input_ack_ms = 0.0
        self.rtt_ms: float = 0.0
        self.server_offset_us: int | None = None
        self.reconnects: int = 0
        self._ping_id = 0
        self._pending_pings: dict[int, int] = {}
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def send(self, payload: dict):
        if self.stop_event.is_set():
            return
        kind = payload.get("type")
        motion = ("mouse_move", "mouse_relative")
        with self.send_lock:
            if self.send_q and kind in motion and self.send_q[-1].get("type") == kind:
                previous = self.send_q.pop()
                if kind == "mouse_relative":
                    payload = {**payload, "dx": previous["dx"] + payload["dx"],
                               "dy": previous["dy"] + payload["dy"]}
            if len(self.send_q) >= 64:
                if kind in motion:
                    return
                for index, pending in enumerate(self.send_q):
                    if pending.get("type") in motion:
                        del self.send_q[index]
                        break
                else:
                    self.send_q.clear()
                    self.send_q.append({"type": "release_all"})
            if kind in ("key_down", "key_up", "mouse_down", "mouse_up"):
                payload = {**payload, "client_input_us": now_us()}
            self.send_q.append(payload)

    def _run(self):
        first = True
        while not self.stop_event.is_set():
            conn = None
            try:
                conn = connect_tls(self.host, self.port, self.token, timeout=5.0)
                try:
                    conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass
                conn.setblocking(False)
                self.connected.set()
                if not first:
                    self.reconnects += 1
                first = False
                rx_buf = b""
                tx_buf = bytearray()
                self._pending_pings.clear()
                last_ping = 0.0

                while not self.stop_event.is_set():
                    now = time.monotonic()
                    if now - last_ping >= 1.0:
                        self._ping_id += 1
                        pid = self._ping_id
                        self._pending_pings[pid] = now_us()
                        tx_buf.extend((json.dumps({"type": "ping", "id": pid, "client_ts_us": now_us()}) + "\n").encode("utf-8"))
                        last_ping = now

                    with self.send_lock:
                        while self.send_q and len(tx_buf) < 1024:
                            tx_buf.extend((json.dumps(self.send_q.popleft()) + "\n").encode("utf-8"))

                    rlist, wlist, _ = select.select([conn], [conn] if tx_buf else [], [], 0.001)
                    if conn in wlist and tx_buf:
                        try:
                            sent = conn.send(tx_buf)
                            if sent > 0:
                                del tx_buf[:sent]
                        except (ssl.SSLWantWriteError, ssl.SSLWantReadError, BlockingIOError):
                            pass

                    if conn in rlist:
                        while True:
                            try:
                                chunk = conn.recv(4096)
                                if not chunk:
                                    raise EOFError("Control channel closed")
                                rx_buf += chunk
                            except (ssl.SSLWantReadError, BlockingIOError):
                                break
                        while b"\n" in rx_buf:
                            line, rx_buf = rx_buf.split(b"\n", 1)
                            if not line.strip():
                                continue
                            msg = json.loads(line.decode("utf-8"))
                            if msg.get("type") == "input_ack":
                                self.input_ack_ms = (now_us() - msg["client_input_us"]) / 1000.0
                            if msg.get("type") == "pong":
                                t0 = self._pending_pings.pop(msg.get("id"), None)
                                if t0 is not None:
                                    t1 = now_us()
                                    rtt_us = t1 - t0
                                    self.rtt_ms = rtt_us / 1000.0
                                    srv_ts = msg.get("server_ts_us")
                                    if srv_ts:
                                        self.server_offset_us = int(srv_ts) - (t0 + rtt_us // 2)
            except (OSError, EOFError, ssl.SSLError, ValueError):
                self.connected.clear()
                with self.send_lock:
                    self.send_q.clear()
                    self.send_q.append({"type": "release_all"})
                time.sleep(0.35)
            finally:
                self.connected.clear()
                if conn:
                    try:
                        conn.close()
                    except OSError:
                        pass

    def close(self):
        self.send({"type": "release_all"})
        time.sleep(0.05)
        self.stop_event.set()
        self._thread.join(timeout=1.5)


class AudioPlayerThread(threading.Thread):
    """Receives framed 48kHz stereo PCM over TLS and plays via sounddevice with bounded jitter buffer."""

    def __init__(self, host: str, port: int, token: str):
        super().__init__(daemon=True)
        self.host = host
        self.port = port
        self.token = token
        self.stop_event = threading.Event()
        self.q: deque[bytes] = deque(maxlen=4)  # max 80 ms audio buffer
        self.q_lock = threading.Lock()
        self.packets_received = 0
        self.peak_rms = 0.0
        self.buffer_ms = 0.0

    def run(self):
        stream = None
        try:
            import sounddevice as sd

            def callback(outdata, frames, time_info, status):
                need = frames * 4
                buf = bytearray()
                with self.q_lock:
                    while self.q and len(buf) < need:
                        blk = self.q.popleft()
                        take = min(len(blk), need - len(buf))
                        buf.extend(blk[:take])
                        if take < len(blk):
                            self.q.appendleft(blk[take:])
                    self.buffer_ms = len(self.q) * 20.0
                if len(buf) < need:
                    buf.extend(b"\x00" * (need - len(buf)))
                outdata[:] = bytes(buf)

            stream = sd.RawOutputStream(
                samplerate=48000, channels=2, dtype="int16", blocksize=960, callback=callback
            )
            stream.start()
        except Exception as e:
            print(f"AUDIO_OUT_DISABLED: {e}", flush=True)
            stream = None

        while not self.stop_event.is_set():
            try:
                conn = connect_tls(self.host, self.port, self.token, timeout=5.0)
                conn.settimeout(5.0)
                while not self.stop_event.is_set():
                    _, _, _, _, seq, ts_us, pcm = read_packet(conn, expected_magic=MAGIC_AUDIO)
                    self.packets_received += 1
                    arr = np.frombuffer(pcm, dtype=np.int16)
                    if arr.size:
                        rms = float(np.sqrt(np.mean(arr.astype(np.float32) ** 2)))
                        if rms > self.peak_rms:
                            self.peak_rms = rms
                    if stream is not None:
                        with self.q_lock:
                            self.q.append(pcm)
            except (OSError, EOFError, ValueError):
                time.sleep(0.3)
        if stream is not None:
            stream.stop()
            stream.close()


class VideoDecoderThread(threading.Thread):
    """Decoupled HW decoder thread with auto-reconnect and zero-stall latest-frame publishing."""

    def __init__(self, host: str, port: int, token: str, transport: str = "tcp-framed", on_frame=None):
        super().__init__(daemon=True)
        self.host = host
        self.port = port
        self.token = token
        self.transport = transport
        self.on_frame = on_frame
        self.stop_event = threading.Event()
        self.codec_name = "init"
        self.fps = 0.0
        self.bitrate_mbps = 0.0
        self.max_gap_ms = 0.0
        self.last_gap_ms = 0.0
        self.gaps_over_100ms = 0
        self.frames_decoded = 0
        self.reconnects = 0
        self.latest_server_ts_us = 0
        self.latest_rgb: np.ndarray | None = None
        self.latest_size = (0, 0)
        self.frame_lock = threading.Lock()
        self.frame_seq = 0
        self._last_arrival: float | None = None
        self._fps_win: deque[float] = deque(maxlen=60)
        self._bytes_win: deque[tuple[float, int]] = deque(maxlen=60)

    def _publish(self, frame: av.VideoFrame, wire_bytes: int, server_ts_us: int = 0):
        now = time.monotonic()
        if self._last_arrival is not None:
            gap_ms = (now - self._last_arrival) * 1000.0
            self.last_gap_ms = gap_ms
            if gap_ms > self.max_gap_ms:
                self.max_gap_ms = gap_ms
            if gap_ms > 100.0:
                self.gaps_over_100ms += 1
        self._last_arrival = now
        self._fps_win.append(now)
        self._bytes_win.append((now, wire_bytes))
        if len(self._fps_win) >= 2:
            span = max(0.001, self._fps_win[-1] - self._fps_win[0])
            self.fps = (len(self._fps_win) - 1) / span
            total_b = sum(b for _, b in self._bytes_win)
            self.bitrate_mbps = (total_b * 8.0) / (span * 1_000_000.0)

        rgb = frame.to_ndarray(format="rgb24")
        with self.frame_lock:
            self.latest_rgb = rgb
            self.latest_size = (rgb.shape[1], rgb.shape[0])
            if server_ts_us:
                self.latest_server_ts_us = server_ts_us
            self.frames_decoded += 1
            self.frame_seq += 1
        if self.on_frame:
            self.on_frame(rgb, self.frames_decoded, now)

    def run(self):
        first = True
        while not self.stop_event.is_set():
            conn = None
            try:
                conn = connect_tls_tuned(self.host, self.port, self.token, timeout=10.0, rcvbuf=65536 if self.transport == "tcp-framed" else 0)
                conn.settimeout(10.0)
                if not first:
                    self.reconnects += 1
                first = False

                if self.transport == "tcp-mpegts":
                    with conn.makefile("rb", buffering=0) as vstream, av.open(
                        vstream,
                        format="mpegts",
                        options={"fflags": "nobuffer", "flags": "low_delay", "probesize": "32768", "analyzeduration": "500000"},
                    ) as container:
                        self.codec_name = container.streams.video[0].codec_context.name
                        for frame in container.decode(video=0):
                            if self.stop_event.is_set():
                                break
                            self._publish(frame, 0)
                    continue

                ctx, self.codec_name = create_hw_decoder()
                au_q: queue.Queue = queue.Queue(maxsize=6)
                rx_err: list[Exception] = []
                rx_done = threading.Event()

                def rx_worker():
                    need_idr = False
                    try:
                        while not self.stop_event.is_set():
                            pkt_info = read_packet(conn, expected_magic=MAGIC_VIDEO)
                            # If decoder falls behind, drop queued packets cleanly up to latest IDR keyframe
                            is_key = bool(pkt_info[1] & FLAG_KEYFRAME)
                            if need_idr:
                                if not is_key:
                                    continue
                                need_idr = False
                            if au_q.full():
                                dropped = False
                                while not au_q.empty():
                                    try:
                                        au_q.get_nowait()
                                        dropped = True
                                    except queue.Empty:
                                        break
                                if not is_key and dropped:
                                    # Keep draining until next keyframe
                                    need_idr = True
                                    continue
                            au_q.put(pkt_info)
                    except Exception as exc:
                        rx_err.append(exc)
                    finally:
                        rx_done.set()

                threading.Thread(target=rx_worker, daemon=True).start()
                got_keyframe = False
                next_seq = None
                while not self.stop_event.is_set():
                    try:
                        item = au_q.get(timeout=0.1)
                    except queue.Empty:
                        if rx_done.is_set():
                            if rx_err:
                                raise rx_err[0]
                            break
                        continue
                    _, flags, w, h, seq, ts_us, payload = item
                    is_key = bool(flags & FLAG_KEYFRAME)
                    try:
                        if got_keyframe and seq != next_seq:
                            ctx.flush_buffers()
                            got_keyframe = False
                        if not got_keyframe:
                            if not is_key:
                                continue
                            got_keyframe = True
                        next_seq = seq + 1
                        for fr in ctx.decode(av.Packet(payload)):
                            self._publish(fr, len(payload), ts_us)
                    except av.FFmpegError:
                        if self.codec_name == "h264_qsv":
                            ctx = av.CodecContext.create("h264", "r")
                            ctx.thread_count = 2
                            flags = av.codec.context.Flags
                            ctx.flags |= getattr(flags, "low_delay", getattr(flags, "LOW_DELAY", 0))
                            self.codec_name = "h264(fallback)"
                        else:
                            ctx = av.CodecContext.create("h264", "r")
                        got_keyframe = False
            except (OSError, EOFError, ValueError, av.FFmpegError):
                time.sleep(0.35)
            finally:
                if conn:
                    try:
                        conn.close()
                    except OSError:
                        pass


def run_play(video_addr, audio_addr, control_addr, *, token: str, transport: str = "tcp-framed",
             fullscreen: bool = False, width: int = 1280, height: int = 720,
             evidence_dir: Path | None = None, duration: int = 0, wait_for_server=None):
    from PyQt6.QtCore import QAbstractNativeEventFilter, Qt, QTimer, pyqtSignal, QObject
    from PyQt6.QtGui import QColor, QFont, QImage, QPainter
    from PyQt6.QtWidgets import QApplication, QWidget

    # Win32 Raw Input structs for zero-drift 3D camera mouse capture
    class RAWINPUTDEVICE(ctypes.Structure):
        _fields_ = [
            ("usUsagePage", wintypes.USHORT),
            ("usUsage", wintypes.USHORT),
            ("dwFlags", wintypes.DWORD),
            ("hwndTarget", wintypes.HWND),
        ]

    class RAWINPUTHEADER(ctypes.Structure):
        _fields_ = [
            ("dwType", wintypes.DWORD),
            ("dwSize", wintypes.DWORD),
            ("hDevice", wintypes.HANDLE),
            ("wParam", wintypes.WPARAM),
        ]

    class RAWMOUSE(ctypes.Structure):
        _fields_ = [
            ("usFlags", wintypes.USHORT),
            ("ulButtons", wintypes.ULONG),
            ("ulRawButtons", wintypes.ULONG),
            ("lLastX", ctypes.c_long),
            ("lLastY", ctypes.c_long),
            ("ulExtraInformation", wintypes.ULONG),
        ]

    class RAWINPUT(ctypes.Structure):
        _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wintypes.UINT, wintypes.UINT]
    user32.RegisterRawInputDevices.restype = wintypes.BOOL
    user32.GetRawInputData.argtypes = [
        wintypes.HANDLE,
        wintypes.UINT,
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.UINT),
        wintypes.UINT,
    ]
    user32.GetRawInputData.restype = wintypes.UINT
    user32.ClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
    user32.ClipCursor.restype = wintypes.BOOL
    WM_INPUT = 0x00FF
    RID_INPUT = 0x10000003
    RIM_TYPEMOUSE = 0

    try:
        import sounddevice as _sd  # noqa: F401  # Initialize PortAudio on main thread before Qt HWND creation
    except Exception:
        pass

    class FrameNotifier(QObject):
        updated = pyqtSignal()

    app = QApplication([])
    control = ControlClient(*control_addr, token)
    audio = AudioPlayerThread(*audio_addr, token)

    notifier = FrameNotifier()
    video = VideoDecoderThread(*video_addr, token, transport=transport, on_frame=lambda *_: notifier.updated.emit())
    evidence_start = time.monotonic()
    captures = []

    def save_capture(label):
        if evidence_dir is None:
            return
        with video.frame_lock:
            rgb, frame = video.latest_rgb, video.frame_seq
        if rgb is None:
            return
        path = evidence_dir / f"{len(captures) + 1:02d}_{label}.png"
        Image.fromarray(rgb).save(path)
        captures.append({"file": path.name, "decoded_frame": frame,
                         "elapsed_s": round(time.monotonic() - evidence_start, 3)})
        print(f"PLAY_CAPTURE {path}", flush=True)

    class PlayerWindow(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("VI-Cloud Player | nativ64 / vkx" if os.environ.get("VI_CLOUD_VKX") == "1" else "VI-Cloud Player")
            self.resize(width, height)
            self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            self.setMouseTracking(True)
            self.show_hud = True
            self.mouse_locked = False
            self.held_keys: set[str] = set()
            self.last_drawn_seq = -1
            self.cached_qimg: QImage | None = None
            self.cached_rgb_ref = None
            self._dx_acc = 0
            self._dy_acc = 0
            self._last_rel_send = 0.0

            # Register Win32 Raw Mouse once widget HWND exists (handled via QAbstractNativeEventFilter)
            rid = RAWINPUTDEVICE(0x01, 0x02, 0, wintypes.HWND(int(self.winId())))
            user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(rid))

            class RawMouseFilter(QAbstractNativeEventFilter):
                def __init__(self, owner):
                    super().__init__()
                    self.owner = owner

                def nativeEventFilter(self, eventType, message):
                    if self.owner.mouse_locked and eventType == b"windows_generic_MSG":
                        msg = wintypes.MSG.from_address(int(message))
                        if msg.message == WM_INPUT:
                            sz = wintypes.UINT(0)
                            lp = wintypes.HANDLE(int(msg.lParam))
                            user32.GetRawInputData(lp, RID_INPUT, None, ctypes.byref(sz), ctypes.sizeof(RAWINPUTHEADER))
                            if sz.value == ctypes.sizeof(RAWINPUT):
                                ri = RAWINPUT()
                                if (
                                    user32.GetRawInputData(
                                        lp, RID_INPUT, ctypes.byref(ri), ctypes.byref(sz), ctypes.sizeof(RAWINPUTHEADER)
                                    )
                                    == sz.value
                                ):
                                    if ri.header.dwType == RIM_TYPEMOUSE and (ri.mouse.usFlags & 1) == 0:
                                        dx, dy = int(ri.mouse.lLastX), int(ri.mouse.lLastY)
                                        if dx or dy:
                                            self.owner._dx_acc += dx
                                            self.owner._dy_acc += dy
                                            now = time.monotonic()
                                            # Match Mandy's 8 ms GameInput poll cadence to avoid flooding control queue
                                            if now - self.owner._last_rel_send >= 0.002:
                                                control.send(
                                                    {
                                                        "type": "mouse_relative",
                                                        "dx": self.owner._dx_acc,
                                                        "dy": self.owner._dy_acc,
                                                    }
                                                )
                                                self.owner._dx_acc = self.owner._dy_acc = 0
                                                self.owner._last_rel_send = now
                    return False, 0

            self.raw_filter = RawMouseFilter(self)
            app.installNativeEventFilter(self.raw_filter)

            notifier.updated.connect(self.update)
            self.hud_timer = QTimer(self)
            self.hud_timer.timeout.connect(self.update)
            self.hud_timer.start(250)

        def set_mouse_lock(self, lock: bool):
            if lock == self.mouse_locked:
                return
            self.mouse_locked = lock
            self._dx_acc = 0
            self._dy_acc = 0
            if lock:
                QApplication.setOverrideCursor(Qt.CursorShape.BlankCursor)
                tl = self.mapToGlobal(self.rect().topLeft())
                br = self.mapToGlobal(self.rect().bottomRight())
                rect = wintypes.RECT(tl.x(), tl.y(), br.x() + 1, br.y() + 1)
                user32.ClipCursor(ctypes.byref(rect))
                control.send({"type": "capture_mouse"})
            else:
                user32.ClipCursor(None)
                QApplication.restoreOverrideCursor()
                self.release_all_keys()
            self.update()

        def release_all_keys(self):
            if self.held_keys:
                self.held_keys.clear()
                control.send({"type": "release_all"})

        def _video_rect(self):
            sw, sh = video.latest_size
            if sw <= 0 or sh <= 0:
                return 0, 0, self.width(), self.height()
            ww, wh = self.width(), self.height()
            scale = min(ww / sw, wh / sh)
            dw, dh = int(sw * scale), int(sh * scale)
            return (ww - dw) // 2, (wh - dh) // 2, dw, dh

        def _map_pos(self, pos):
            sw, sh = video.latest_size
            if sw <= 0 or sh <= 0:
                sw, sh = width, height
            vx, vy, vw, vh = self._video_rect()
            rx = int((pos.x() - vx) * sw / max(1, vw))
            ry = int((pos.y() - vy) * sh / max(1, vh))
            return max(0, min(sw - 1, rx)), max(0, min(sh - 1, ry))

        def keyPressEvent(self, event):
            if event.isAutoRepeat():
                return
            vk = int(event.nativeVirtualKey())
            qk = event.key()
            if vk == 0x7A or qk == Qt.Key.Key_F11:  # F11 fullscreen
                if self.isFullScreen():
                    self.showNormal()
                else:
                    self.showFullScreen()
                return
            if vk in (0x77, 0xA5) or qk in (Qt.Key.Key_F8, Qt.Key.Key_AltGr):  # F8 or Right-Alt toggle cursor lock
                self.set_mouse_lock(not self.mouse_locked)
                return
            if vk == 0x78 or qk == Qt.Key.Key_F9:  # F9 toggle HUD
                self.show_hud = not self.show_hud
                self.update()
                return
            if evidence_dir is not None and (vk == 0x7B or qk == Qt.Key.Key_F12):  # F12 saves frame (leave F10 for Mandy settings menu)
                save_capture("manual")
                return
            if (vk == 0x1B or qk == Qt.Key.Key_Escape) and self.mouse_locked:
                # Free cursor locally AND let Escape reach the game to pause / back out of menus
                self.set_mouse_lock(False)
            sym = VK_MAP.get(vk)
            if sym and sym not in self.held_keys:
                self.held_keys.add(sym)
                control.send({"type": "key_down", "key": sym})

        def keyReleaseEvent(self, event):
            if event.isAutoRepeat():
                return
            sym = VK_MAP.get(int(event.nativeVirtualKey()))
            if sym and sym in self.held_keys:
                self.held_keys.discard(sym)
                control.send({"type": "key_up", "key": sym})

        def mousePressEvent(self, event):
            if not self.mouse_locked and event.button() == Qt.MouseButton.LeftButton:
                x, y = self._map_pos(event.position())
                control.send({"type": "mouse_move", "x": x, "y": y})
            btn = {Qt.MouseButton.LeftButton: 1, Qt.MouseButton.MiddleButton: 2, Qt.MouseButton.RightButton: 3}.get(event.button())
            if btn:
                control.send({"type": "mouse_down", "btn": btn})

        def mouseReleaseEvent(self, event):
            btn = {Qt.MouseButton.LeftButton: 1, Qt.MouseButton.MiddleButton: 2, Qt.MouseButton.RightButton: 3}.get(event.button())
            if btn:
                control.send({"type": "mouse_up", "btn": btn})

        def mouseMoveEvent(self, event):
            if not self.mouse_locked:
                x, y = self._map_pos(event.position())
                control.send({"type": "mouse_move", "x": x, "y": y})

        def wheelEvent(self, event):
            dy = event.angleDelta().y()
            if dy != 0:
                control.send({"type": "mouse_wheel", "delta": 1 if dy > 0 else -1})

        def focusOutEvent(self, event):
            self.set_mouse_lock(False)
            self.release_all_keys()
            super().focusOutEvent(event)

        def paintEvent(self, event):
            p = QPainter(self)
            p.fillRect(self.rect(), QColor(10, 12, 18))
            with video.frame_lock:
                if video.latest_rgb is not None and video.frame_seq != self.last_drawn_seq:
                    rgb = video.latest_rgb
                    h, w, _ = rgb.shape
                    self.cached_rgb_ref = rgb
                    self.cached_qimg = QImage(rgb.data, w, h, w * 3, QImage.Format.Format_RGB888)
                    self.last_drawn_seq = video.frame_seq
                qimg = self.cached_qimg
            if qimg is not None:
                vx, vy, vw, vh = self._video_rect()
                from PyQt6.QtCore import QRect
                p.drawImage(QRect(vx, vy, vw, vh), qimg)
            else:
                p.setPen(QColor(220, 220, 230))
                p.setFont(QFont("Consolas", 14))
                p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Connecting to the VI-Cloud stream...")

            if self.show_hud:
                lock_txt = "LOCKED (F8/Esc unlock)" if self.mouse_locked else "FREE (F8 lock for camera)"
                sw, sh = video.latest_size
                frame_age_ms = ((time.monotonic() - video._last_arrival) * 1000
                                if video._last_arrival is not None else 0)
                decode_fps = video.fps if frame_age_ms < 1000 else 0
                hud = (
                    f"VI-CLOUD | {sw}x{sh} | {decode_fps:.1f} decode FPS | {video.codec_name} | "
                    f"RTT: {control.rtt_ms:.0f} ms | Input ACK: {control.input_ack_ms:.0f} ms | "
                    f"Frame age: {frame_age_ms:.0f} ms | Max gap: {video.max_gap_ms:.0f} ms | "
                    f"{video.bitrate_mbps:.2f} Mbps | Audio: {audio.buffer_ms:.0f}ms | {lock_txt} | F10 Menu | F11 Full | F9 HUD"
                )
                if os.environ.get("VI_CLOUD_VKX") == "1":
                    hud = hud.replace("F10 Menu", "Enter Confirm")
                if evidence_dir is not None:
                    hud += " | F12 Save frame"
                p.fillRect(10, 10, min(self.width() - 20, len(hud) * 8 + 20), 26, QColor(0, 0, 0, 165))
                p.setPen(QColor(130, 255, 160))
                p.setFont(QFont("Consolas", 10))
                p.drawText(18, 28, hud)

        def closeEvent(self, event):
            app.removeNativeEventFilter(self.raw_filter)
            self.set_mouse_lock(False)
            self.release_all_keys()
            video.stop_event.set()
            audio.stop_event.set()
            control.close()
            super().closeEvent(event)

    win = PlayerWindow()
    audio.start()
    video.start()
    if fullscreen:
        win.showFullScreen()
    else:
        win.show()
    if evidence_dir is not None:
        capture_timer = QTimer(win)
        capture_timer.timeout.connect(lambda: save_capture("periodic"))
        capture_timer.start(15000)
    if evidence_dir is not None and duration > 0:
        QTimer.singleShot(duration * 1000, win.close)
    server_exit = queue.Queue(maxsize=1)
    remote_exit = None
    if wait_for_server is not None:
        def watch_server():
            try:
                wait_for_server()
            except Exception as exc:
                server_exit.put(f"{type(exc).__name__}: {exc}")
            else:
                server_exit.put("Stream server ended")

        def close_on_server_exit():
            nonlocal remote_exit
            try:
                remote_exit = server_exit.get_nowait()
            except queue.Empty:
                return
            exit_timer.stop()
            print(f"REMOTE_EXIT {remote_exit}", flush=True)
            win.close()

        exit_timer = QTimer(win)
        exit_timer.timeout.connect(close_on_server_exit)
        exit_timer.start(100)
        threading.Thread(target=watch_server, daemon=True).start()
    app.exec()
    if evidence_dir is not None:
        save_capture("final")
        stats = {
            "elapsed_s": round(time.monotonic() - evidence_start, 3),
            "decoded_frames": video.frames_decoded,
            "decoder": video.codec_name,
            "last_decode_fps": round(video.fps, 2),
            "last_video_mbps": round(video.bitrate_mbps, 2),
            "last_control_rtt_ms": round(control.rtt_ms, 2),
            "last_input_dispatch_ack_ms": round(control.input_ack_ms, 2),
            "max_decode_gap_ms": round(video.max_gap_ms, 2),
            "decode_gaps_over_100ms": video.gaps_over_100ms,
            "video_reconnects": video.reconnects,
            "control_reconnects": control.reconnects,
            "audio_packets": audio.packets_received,
            "audio_peak_rms": round(audio.peak_rms, 1),
            "remote_exit": remote_exit,
            "captures": captures,
        }
        (evidence_dir / "play-session.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")


def run_verify(video_addr, audio_addr, control_addr, token: str, out_dir: Path, target_frames: int = 300,
               transport: str = "tcp-framed"):
    out_dir.mkdir(parents=True, exist_ok=True)
    control = ControlClient(*control_addr, token)
    control.connected.wait(timeout=10.0)
    audio = AudioPlayerThread(*audio_addr, token)
    audio.start()

    state = {"phase": "baseline", "held_frames": 0, "done": threading.Event(), "evidence": {}, "latencies": [], "awaiting": None}
    scene_hashes = set()

    def on_frame(rgb: np.ndarray, count: int, now: float):
        # Sample regions outside rotating triangle radius: (840, 140) and (760, 100)
        cursor_abs = rgb[132:148, 832:848].mean(axis=(0, 1))
        cursor_rel = rgb[92:108, 752:768].mean(axis=(0, 1))
        bg = rgb[490:510, 30:50].mean(axis=(0, 1))
        held_w = float(rgb[5:15, 5:150].mean())
        held_d = float(rgb[5:15, 220:360].mean())

        def save(label, vals):
            p = out_dir / f"{label}.png"
            Image.fromarray(rgb).save(p)
            state["evidence"][label] = {"frame": count, "values": vals}

        if state["awaiting"]:
            sent, before_bg = state["awaiting"]
            if np.abs(bg.astype(np.int16) - before_bg).mean() > 25:
                state["latencies"].append(round((now - sent) * 1000.0, 1))
                state["awaiting"] = None

        ph = state["phase"]
        if ph == "baseline" and count >= 20 and held_w < 50:
            save("baseline", [held_w])
            control.send({"type": "mouse_move", "x": 840, "y": 140})
            state["phase"] = "move"
        elif ph == "move" and cursor_abs[0] > 170 and cursor_abs[1] > 170 and cursor_abs[2] < 100:
            save("mouse_move", cursor_abs.tolist())
            control.send({"type": "mouse_relative", "dx": -80, "dy": -40})
            state["phase"] = "rel_move"
        elif ph == "rel_move" and cursor_rel[0] > 170 and cursor_rel[1] > 170 and cursor_rel[2] < 100:
            save("mouse_relative", cursor_rel.tolist())
            control.send({"type": "mouse_click", "x": 760, "y": 100, "btn": 1})
            state["phase"] = "click"
        elif ph == "click" and cursor_rel[0] > 170 and cursor_rel[1] < 110 and cursor_rel[2] < 110:
            save("mouse_click", cursor_rel.tolist())
            state["awaiting"] = (now, bg.copy())
            control.send({"type": "key_press", "key": "g"})
            state["phase"] = "green"
        elif ph == "green" and bg[1] > max(bg[0], bg[2]) * 1.5:
            save("green", bg.tolist())
            control.send({"type": "key_down", "key": "w"})
            control.send({"type": "key_down", "key": "d"})
            state["phase"] = "held_wd"
        elif ph == "held_wd" and held_w > 180 and held_d > 140:
            state["held_frames"] += 1
            if state["held_frames"] == 1:
                save("held_wd_start", [held_w, held_d])
            if state["held_frames"] == 25:
                save("held_wd_end", [held_w, held_d])
                control.send({"type": "key_up", "key": "w"})
                control.send({"type": "key_up", "key": "d"})
                state["phase"] = "released"
        elif ph == "released" and held_w < 50 and held_d < 50:
            save("released", [held_w, held_d])
            state["phase"] = "done"

        if state["phase"] == "done" and count % 5 == 0:
            scene_hashes.add(hashlib.blake2s(rgb[120:420:4, 240:720:4].tobytes()).hexdigest())
        if count >= target_frames and state["phase"] == "done" and len(scene_hashes) >= 5:
            state["done"].set()

    video = VideoDecoderThread(*video_addr, token, transport=transport, on_frame=on_frame)
    video.start()
    try:
        ok = state["done"].wait(timeout=35)
    finally:
        video.stop_event.set()
        audio.stop_event.set()
        control.close()

    vid_lag_ms = None
    if control.server_offset_us is not None and video.latest_server_ts_us:
        vid_lag_ms = round(((now_us() + control.server_offset_us) - video.latest_server_ts_us) / 1000.0, 1)

    stats = {
        "ok": ok,
        "frames": video.frames_decoded,
        "codec": video.codec_name,
        "fps": round(video.fps, 2),
        "bitrate_mbps": round(video.bitrate_mbps, 2),
        "max_frame_gap_ms": round(video.max_gap_ms, 2),
        "gaps_over_100ms": video.gaps_over_100ms,
        "rtt_ms": round(control.rtt_ms, 2),
        "video_pipeline_lag_ms": vid_lag_ms,
        "input_dispatch_ack_ms": round(control.input_ack_ms, 2),
        "input_to_frame_ms": state["latencies"],
        "audio_packets": audio.packets_received,
        "audio_peak_rms": round(audio.peak_rms, 1),
        "phase": state["phase"],
        "distinct_scenes": len(scene_hashes),
        "evidence": state["evidence"],
    }
    (out_dir / "verify-v2.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print("VERIFY_V2=" + json.dumps(stats), flush=True)
    if (
        not ok
        or state["phase"] != "done"
        or video.frames_decoded < target_frames
        or audio.packets_received < 20
        or audio.peak_rms < 50
        or len(scene_hashes) < 5
    ):
        raise RuntimeError(f"v2 verify failed: {stats}")
    print("VERIFY_V2_PASS=True", flush=True)


def run_game_check(video_addr, audio_addr, control_addr, token: str, out_dir: Path,
                   play_seconds: int = 45, transport: str = "tcp-framed"):
    out_dir.mkdir(parents=True, exist_ok=True)
    control = ControlClient(*control_addr, token)
    audio = AudioPlayerThread(*audio_addr, token)
    audio.start()

    lock = threading.Lock()
    latest = {"rgb": None, "count": 0, "now": 0.0, "diffs": []}
    first_event = threading.Event()

    def on_frame(rgb, count, now):
        with lock:
            if latest["rgb"] is not None:
                latest["diffs"].append(float(np.abs(rgb.astype(np.int16) - latest["rgb"]).mean()))
            latest["rgb"] = rgb
            latest["count"] = count
            latest["now"] = now
        first_event.set()

    video = VideoDecoderThread(*video_addr, token, transport=transport, on_frame=on_frame)
    video.start()

    def snap(label):
        with lock:
            rgb = latest["rgb"].copy() if latest["rgb"] is not None else None
            c = latest["count"]
        if rgb is not None:
            Image.fromarray(rgb).save(out_dir / f"{label}.png")
        return rgb, c

    try:
        if not first_event.wait(timeout=60):
            raise TimeoutError("No video frame received from game")
        time.sleep(5.0)
        snap("01_menu")
        # Click New Guy Start button + focus window
        control.send({"type": "game_click", "x": 500, "y": 402})
        time.sleep(8.0)
        world0, _ = snap("02_world_start")

        # Test simultaneous keyboard movement (W+D) + jump
        control.send({"type": "key_down", "key": "w"})
        control.send({"type": "key_down", "key": "d"})
        control.send({"type": "key_press", "key": "space"})
        time.sleep(2.5)
        control.send({"type": "key_up", "key": "w"})
        control.send({"type": "key_up", "key": "d"})
        snap("03_after_move")

        # Test relative mouse camera sweep (stepwise smooth XTest relative deltas)
        cam_before, _ = snap("04_before_camera")
        for _ in range(15):
            control.send({"type": "mouse_relative", "dx": 28, "dy": -4})
            time.sleep(0.025)
        time.sleep(0.8)
        cam_after, _ = snap("05_after_camera")
        cam_diff = float(np.abs(cam_after.astype(np.int16) - cam_before).mean()) if cam_before is not None and cam_after is not None else 0.0

        # Sustained gameplay hold
        end_t = time.monotonic() + max(5.0, play_seconds - 12.0)
        while time.monotonic() < end_t:
            for k in ("w", "a", "d"):
                control.send({"type": "key_down", "key": k})
                time.sleep(1.5)
                control.send({"type": "key_up", "key": k})
                control.send({"type": "mouse_relative", "dx": -120, "dy": 0})
                time.sleep(0.8)
                if time.monotonic() >= end_t:
                    break
        snap("06_world_end")
    finally:
        video.stop_event.set()
        audio.stop_event.set()
        control.close()

    res = {
        "frames": video.frames_decoded,
        "codec": video.codec_name,
        "fps": round(video.fps, 2),
        "bitrate_mbps": round(video.bitrate_mbps, 2),
        "max_frame_gap_ms": round(video.max_gap_ms, 2),
        "gaps_over_100ms": video.gaps_over_100ms,
        "rtt_ms": round(control.rtt_ms, 2),
        "audio_packets": audio.packets_received,
        "audio_peak_rms": round(audio.peak_rms, 1),
        "camera_sweep_diff": round(cam_diff, 2),
        "reconnects": video.reconnects + control.reconnects,
    }
    (out_dir / "game-check-v2.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print("GAME_CHECK_V2=" + json.dumps(res), flush=True)
    if res["frames"] < 150 or res["camera_sweep_diff"] < 1.0:
        raise RuntimeError(f"Game check failed: {res}")
    print("GAME_CHECK_V2_PASS=True", flush=True)


def run_victory_check(video_addr, audio_addr, control_addr, token: str, out_dir: Path,
                      play_seconds: int = 120, transport: str = "tcp-framed", server_call=None,
                      manual_confirm: bool = False, init_seconds: int = 0):
    out_dir.mkdir(parents=True, exist_ok=True)
    confirm_file = out_dir / "confirm-enter"
    if manual_confirm:
        print(f"VICTORY_MANUAL_CONFIRM create {confirm_file} to send a held Enter", flush=True)
    control = ControlClient(*control_addr, token)
    control.connected.wait(timeout=10.0)
    audio = AudioPlayerThread(*audio_addr, token)
    audio.start()

    lock = threading.Lock()
    state = {
        "rgb": None,
        "count": 0,
        "non_black": 0,
        "first_non_black_frame": None,
        "last_saved_rgb": None,
        "last_saved_t": 0.0,
        "prev_rgb": None,
        "prev_banner": None,
        "last_motion_t": 0.0,
        "last_compiling_t": 0.0,
        "compiling_active": False,
        "pending_input_t": None,
        "pending_input_rgb": None,
        "input_latencies_ms": [],
        "saved_files": [],
    }
    first_event = threading.Event()
    non_black_event = threading.Event()
    start_t = time.monotonic()
    state["last_motion_t"] = start_t

    def save_frame(label: str, rgb_arr: np.ndarray, mean_luma: float):
        p = out_dir / f"{label}.png"
        Image.fromarray(rgb_arr).save(p)
        state["last_saved_rgb"] = rgb_arr.copy()
        state["last_saved_t"] = time.monotonic()
        state["saved_files"].append({"label": label, "t_s": round(state["last_saved_t"] - start_t, 2), "mean_luma": round(mean_luma, 2)})

    def on_frame(rgb, count, now):
        mean_luma = float(rgb.mean())
        is_nb = mean_luma > 3.0
        with lock:
            if state["pending_input_t"] is not None and state["pending_input_rgb"] is not None:
                resp_diff = float(np.abs(rgb.astype(np.int16) - state["pending_input_rgb"]).mean())
                if resp_diff > 2.5:
                    state["input_latencies_ms"].append(round((now - state["pending_input_t"]) * 1000.0, 1))
                    state["pending_input_t"] = None
                    state["pending_input_rgb"] = None
                elif (now - state["pending_input_t"]) > 5.0:
                    state["pending_input_t"] = None
                    state["pending_input_rgb"] = None
            if state["prev_rgb"] is not None:
                motion = float(np.abs(rgb.astype(np.int16) - state["prev_rgb"]).mean())
                if motion > 2.5:
                    state["last_motion_t"] = now
            else:
                state["last_motion_t"] = now
            h, w, _ = rgb.shape
            banner = rgb[max(0, int(h * 0.025)):max(1, int(h * 0.068)),
                         max(0, int(w * 0.365)):max(1, int(w * 0.635))]
            bg_frac = float((
                (banner[:, :, 0] < 30)
                & (banner[:, :, 1] < 35)
                & (banner[:, :, 2] < 50)
                & (banner[:, :, 2] >= banner[:, :, 0])
            ).mean())
            hi_txt = int((banner.min(axis=2) > 150).sum())
            b_changed = (
                state["prev_banner"] is not None
                and float(np.abs(banner.astype(np.int16) - state["prev_banner"]).mean()) > 0.35
            )
            state["prev_banner"] = banner.copy()
            if bg_frac > 0.40 and (hi_txt >= 50 or b_changed):
                state["last_compiling_t"] = now
                state["compiling_active"] = True
            elif (now - state["last_compiling_t"]) >= 2.0:
                state["compiling_active"] = False
            state["prev_rgb"] = rgb.copy()
            state["rgb"] = rgb
            state["count"] = count
            if is_nb:
                state["non_black"] += 1
                if state["first_non_black_frame"] is None:
                    state["first_non_black_frame"] = count
                    save_frame("01_first_non_black", rgb, mean_luma)
                    non_black_event.set()
                elif state["last_saved_rgb"] is not None and (now - state["last_saved_t"]) >= 3.0:
                    diff = float(np.abs(rgb.astype(np.int16) - state["last_saved_rgb"]).mean())
                    if diff > 4.0 and len(state["saved_files"]) < 36:
                        idx = len(state["saved_files"]) + 1
                        save_frame(f"{idx:02d}_scene_t{int(now - start_t)}s", rgb, mean_luma)
        first_event.set()

    video = VideoDecoderThread(*video_addr, token, transport=transport, on_frame=on_frame)
    video.start()

    server_err = None
    try:
        max_total_s = play_seconds + max(0, init_seconds)
        hard_deadline = start_t + max_total_s
        init_budget_left = float(max(0, init_seconds))
        last_loop_t = start_t
        deadline = start_t + play_seconds
        next_snap = start_t + 10.0
        enter_after = None
        enters_sent = 0
        last_enter_t = 0.0
        ctrl_tested = False
        cam_sweep_diff = None
        while time.monotonic() < min(deadline, hard_deadline):
            if server_call is not None:
                try:
                    server_call.get(timeout=0)
                except TimeoutError:
                    pass
                except Exception as err:
                    server_err = str(err)
                    print(f"VICTORY_SERVER_STOPPED: {err}", flush=True)
                    break
            now = time.monotonic()
            dt = max(0.0, now - last_loop_t)
            last_loop_t = now
            with lock:
                is_compiling = state["compiling_active"]
            if is_compiling and init_budget_left > 0.0:
                grant = min(dt, init_budget_left)
                init_budget_left -= grant
                deadline += grant
            if now >= next_snap:
                next_snap = now + 15.0
                with lock:
                    rgb = state["rgb"].copy() if state["rgb"] is not None else None
                if rgb is not None and len(state["saved_files"]) < 36:
                    idx = len(state["saved_files"]) + 1
                    save_frame(f"{idx:02d}_tick_t{int(now - start_t)}s", rgb, float(rgb.mean()))
            if non_black_event.is_set() and not is_compiling and enter_after is None:
                enter_after = now + 1.0
            with lock:
                last_motion_t = state["last_motion_t"]
            manual_enter = manual_confirm and confirm_file.is_file()
            automatic_enter = (
                not is_compiling
                and (
                    (enter_after is not None and enters_sent == 0 and now >= enter_after)
                    or (
                        0 < enters_sent < 40
                        and (now - last_enter_t) >= 10.0
                        and (now - last_motion_t) >= 6.0
                        and not ctrl_tested
                    )
                )
            )
            if manual_enter or automatic_enter:
                if manual_enter:
                    confirm_file.unlink(missing_ok=True)
                enters_sent += 1
                last_enter_t = now
                print(f"VICTORY_INPUT Enter#{enters_sent} held at {now - start_t:.2f}s", flush=True)
                with lock:
                    if state["rgb"] is not None and state["pending_input_t"] is None:
                        state["pending_input_rgb"] = state["rgb"].copy()
                        state["pending_input_t"] = time.monotonic()
                control.send({"type": "focus_window"})
                control.send({"type": "key_down", "key": "Return"})
                try:
                    time.sleep(0.25)
                finally:
                    control.send({"type": "key_up", "key": "Return"})
                with lock:
                    state["last_motion_t"] = time.monotonic()
            elif non_black_event.is_set() and not ctrl_tested and (deadline - now) <= 20.0:
                ctrl_tested = True
                with lock:
                    ctrl_before = state["rgb"].copy() if state["rgb"] is not None else None
                    if ctrl_before is not None:
                        state["pending_input_rgb"] = ctrl_before.copy()
                        state["pending_input_t"] = time.monotonic()
                if ctrl_before is not None:
                    save_frame("90_before_ctrl", ctrl_before, float(ctrl_before.mean()))
                control.send({"type": "focus_window"})
                for _ in range(12):
                    control.send({"type": "mouse_relative", "dx": 28, "dy": -4})
                    time.sleep(0.025)
                control.send({"type": "key_down", "key": "w"})
                try:
                    time.sleep(1.5)
                finally:
                    control.send({"type": "key_up", "key": "w"})
                time.sleep(0.8)
                with lock:
                    ctrl_after = state["rgb"].copy() if state["rgb"] is not None else None
                if ctrl_after is not None:
                    save_frame("91_after_ctrl", ctrl_after, float(ctrl_after.mean()))
                    if ctrl_before is not None:
                        cam_sweep_diff = round(float(np.abs(ctrl_after.astype(np.int16) - ctrl_before).mean()), 2)
                        print(f"VICTORY_CTRL_PROBE diff={cam_sweep_diff}", flush=True)
            time.sleep(0.5)

        with lock:
            rgb = state["rgb"].copy() if state["rgb"] is not None else None
        if rgb is not None:
            save_frame("99_final", rgb, float(rgb.mean()))
    finally:
        video.stop_event.set()
        audio.stop_event.set()
        control.close()

    res = {
        "frames": video.frames_decoded,
        "non_black_frames": state["non_black"],
        "first_non_black_frame": state["first_non_black_frame"],
        "codec": video.codec_name,
        "fps": round(video.fps, 2),
        "bitrate_mbps": round(video.bitrate_mbps, 2),
        "max_frame_gap_ms": round(video.max_gap_ms, 2),
        "gaps_over_100ms": video.gaps_over_100ms,
        "rtt_ms": round(control.rtt_ms, 2),
        "input_to_display_ms": state["input_latencies_ms"],
        "camera_sweep_diff": cam_sweep_diff,
        "audio_packets": audio.packets_received,
        "audio_peak_rms": round(audio.peak_rms, 1),
        "reconnects": video.reconnects + control.reconnects,
        "saved_frames": state["saved_files"],
        "server_error": server_err,
    }
    (out_dir / "victory-check.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print("VICTORY_CHECK=" + json.dumps(res), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="VI-Cloud v2 Low-Latency Gaming Client")
    ap.add_argument("--video", required=True, help="host:port")
    ap.add_argument("--audio", required=True, help="host:port")
    ap.add_argument("--input", required=True, help="host:port")
    ap.add_argument("--mode", choices=["play", "verify", "game-check"], default="play")
    ap.add_argument("--transport", choices=["tcp-framed", "tcp-mpegts"], default="tcp-framed")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--frames", type=int, default=300)
    ap.add_argument("--play-seconds", type=int, default=45)
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "artifacts/client-v2"))
    args = ap.parse_args()

    def split_hp(val):
        h, p = val.rsplit(":", 1)
        return h, int(p)

    token = os.environ.get("VI_CLOUD_STREAM_TOKEN")
    if not token:
        ap.error("VI_CLOUD_STREAM_TOKEN is required")
    v_addr, a_addr, i_addr = split_hp(args.video), split_hp(args.audio), split_hp(args.input)
    if args.mode == "verify":
        run_verify(v_addr, a_addr, i_addr, token, Path(args.out_dir), args.frames, transport=args.transport)
    elif args.mode == "game-check":
        run_game_check(v_addr, a_addr, i_addr, token, Path(args.out_dir), args.play_seconds, transport=args.transport)
    else:
        run_play(v_addr, a_addr, i_addr, token=token, transport=args.transport, fullscreen=args.fullscreen,
                 width=args.width, height=args.height)
