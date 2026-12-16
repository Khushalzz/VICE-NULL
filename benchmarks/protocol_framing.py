"""Offline in-memory framing benchmark; not a network or rendering test."""
import argparse
import io
import json
import platform
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from stream_protocol import MAGIC_VIDEO, pack_packet, read_packet


class Reader(io.BytesIO):
    def recv(self, n):
        return self.read(n)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=10000)
    parser.add_argument("--payload-bytes", type=int, default=4096)
    parser.add_argument("--warmup", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.iterations <= 1000000 or not 0 <= args.warmup <= 100000:
        parser.error("invalid iteration or warmup count")
    if not 0 <= args.payload_bytes <= 16 * 1024 * 1024:
        parser.error("payload outside protocol limit")
    payload = bytes(args.payload_bytes)
    samples = []
    for i in range(args.iterations + args.warmup):
        t0 = time.perf_counter_ns()
        encoded = pack_packet(MAGIC_VIDEO, 0, 1920, 1080, i, 0, payload)
        decoded = read_packet(Reader(encoded), MAGIC_VIDEO)
        elapsed = time.perf_counter_ns() - t0
        if decoded != (MAGIC_VIDEO, 0, 1920, 1080, i, 0, payload):
            raise RuntimeError("packet round trip failed")
        if i >= args.warmup:
            samples.append(elapsed)
    ordered = sorted(samples)
    print(json.dumps({
        "scope": "in_memory_packet_pack_read",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "iterations": args.iterations,
        "warmup": args.warmup,
        "payload_bytes": args.payload_bytes,
        "median_ns": statistics.median(samples),
        "p95_nearest_rank_ns": ordered[(95 * len(ordered) + 99) // 100 - 1],
        "min_ns": ordered[0],
        "max_ns": ordered[-1],
    }, indent=2))


if __name__ == "__main__":
    main()
