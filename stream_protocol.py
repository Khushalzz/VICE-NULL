"""Shared framing, Annex-B access unit splitting, and TLS auth helpers for VICE//NULL v2."""

import socket
import ssl
import struct
import time

# Header: magic('V'/'A'), flags, arg1(width / sample_rate_khz), arg2(height / channels), seq, server_ts_us, payload_len
HEADER_STRUCT = struct.Struct("<BBHHIQI")
MAGIC_VIDEO = 0x56  # 'V'
MAGIC_AUDIO = 0x41  # 'A'
FLAG_KEYFRAME = 0x01
FLAG_HAS_CONFIG = 0x02


def now_us() -> int:
    return time.monotonic_ns() // 1000


def pack_packet(magic: int, flags: int, arg1: int, arg2: int, seq: int, ts_us: int, payload: bytes) -> bytes:
    return HEADER_STRUCT.pack(magic, flags, arg1, arg2, seq, ts_us, len(payload)) + payload


def recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("Socket closed cleanly")
        buf.extend(chunk)
    return bytes(buf)


def read_packet(sock: socket.socket, expected_magic: int | None = None):
    hdr = recv_exact(sock, HEADER_STRUCT.size)
    magic, flags, arg1, arg2, seq, ts_us, plen = HEADER_STRUCT.unpack(hdr)
    if expected_magic is not None and magic != expected_magic:
        raise ValueError(f"Unexpected packet magic 0x{magic:02x}")
    if plen > 16 * 1024 * 1024:
        raise ValueError(f"Oversized packet {plen}")
    payload = recv_exact(sock, plen) if plen else b""
    return magic, flags, arg1, arg2, seq, ts_us, payload


def connect_tls(host: str, port: int, token: str, timeout: float = 15.0) -> socket.socket:
    raw = socket.create_connection((host, port), timeout=timeout)
    try:
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
    except BaseException:
        raw.close()
        raise
    try:
        conn.sendall((token + "\n").encode("ascii"))
        response = bytearray()
        while len(response) < 3:
            part = conn.recv(3 - len(response))
            if not part:
                break
            response.extend(part)
        if response != b"OK\n":
            raise PermissionError("Stream endpoint rejected session credential")
        return conn
    except BaseException:
        conn.close()
        raise


def _find_start_codes(buf: bytes) -> list[tuple[int, int]]:
    """Return list of (start_offset, sc_len) for Annex-B 3-byte or 4-byte start codes."""
    res = []
    i = 0
    n = len(buf)
    while i < n - 3:
        idx = buf.find(b"\x00\x00\x01", i)
        if idx < 0:
            break
        if idx > 0 and buf[idx - 1] == 0:
            res.append((idx - 1, 4))
        else:
            res.append((idx, 3))
        i = idx + 3
    return res


class AnnexBFrameAssembler:
    """Splits raw Annex-B H.264 byte stream into complete low-delay Access Units (frames).

    Rules:
    - Caches latest SPS (7) and PPS (8) NALUs cleanly.
    - Starts a new AU when AUD (9) arrives or when SPS/PPS/IDR/non-IDR arrives after an active slice.
    - Uses the next AUD to finish a frame even if that AUD is still being read.
    """

    def __init__(self):
        self.buf = bytearray()
        self.sps: bytes = b""
        self.pps: bytes = b""
        self.pending_nals: list[bytes] = []
        self.has_slice = False
        self.is_idr = False

    def _nal_type(self, nal: bytes) -> int:
        if nal.startswith(b"\x00\x00\x00\x01"):
            return nal[4] & 0x1F if len(nal) > 4 else 0
        if nal.startswith(b"\x00\x00\x01"):
            return nal[3] & 0x1F if len(nal) > 3 else 0
        return 0

    def _is_first_slice(self, nal: bytes) -> bool:
        hdr_off = 4 if nal.startswith(b"\x00\x00\x00\x01") else (3 if nal.startswith(b"\x00\x00\x01") else 0)
        # First Exp-Golomb bit in slice header == 1 iff first_mb_in_slice == 0
        return len(nal) > hdr_off + 1 and (nal[hdr_off + 1] & 0x80) != 0

    def _build_au(self) -> tuple[bytes, bool, bool]:
        au = bytearray()
        has_cfg = False
        if self.is_idr:
            # Guarantee SPS + PPS before every IDR for fast reconnect/join
            types = {self._nal_type(n) for n in self.pending_nals}
            if 7 not in types and self.sps:
                au.extend(self.sps)
                has_cfg = True
            if 8 not in types and self.pps:
                au.extend(self.pps)
                has_cfg = True
            if 7 in types or 8 in types:
                has_cfg = True
        for n in self.pending_nals:
            au.extend(n)
        idr = self.is_idr
        self.pending_nals.clear()
        self.has_slice = False
        self.is_idr = False
        return bytes(au), idr, has_cfg

    def feed(self, data: bytes) -> list[tuple[bytes, bool, bool]]:
        """Feed raw Annex-B bytes; return list of (au_bytes, is_keyframe, has_config)."""
        out: list[tuple[bytes, bool, bool]] = []
        if not data:
            return out
        self.buf.extend(data)
        scs = _find_start_codes(self.buf)
        if len(scs) < 2:
            if scs and self.has_slice:
                pos, size = scs[0]
                header = pos + size
                # An AUD header ends the prior AU even if its payload is incomplete.
                if header < len(self.buf) and (self.buf[header] & 0x1F) == 9:
                    out.append(self._build_au())
            return out

        # Every NAL between scs[k] and scs[k+1] is guaranteed complete
        for k in range(len(scs) - 1):
            s0, _ = scs[k]
            s1, _ = scs[k + 1]
            nal = bytes(self.buf[s0:s1])
            ntype = self._nal_type(nal)
            if ntype == 7:
                self.sps = nal
            elif ntype == 8:
                self.pps = nal

            is_vcl = ntype in (1, 5)
            is_boundary_prefix = ntype in (6, 7, 8, 9)
            starts_new_frame = is_boundary_prefix or (is_vcl and self._is_first_slice(nal))
            if self.has_slice and starts_new_frame:
                out.append(self._build_au())

            self.pending_nals.append(nal)
            if ntype == 5:
                self.has_slice = True
                self.is_idr = True
            elif ntype == 1:
                self.has_slice = True

        # Keep only the final incomplete NAL in self.buf
        last_pos, _ = scs[-1]
        del self.buf[:last_pos]
        if self.has_slice and self._nal_type(self.buf) == 9:
            out.append(self._build_au())
        return out
