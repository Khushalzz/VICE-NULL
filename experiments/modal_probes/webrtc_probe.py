"""Quick read-only probe of Modal container WebRTC UDP NAT and audio capabilities."""

import json
import os
import socket
import struct
import subprocess
import modal

img = modal.Image.from_id("im-REPLACE-WITH-YOUR-IMAGE-ID")
app = modal.App("vi-cloud-v2-probe")


def stun_binding_test():
    # Classic RFC 5389 STUN Binding Request to stun.l.google.com:19302
    tx_id = os.urandom(12)
    req = struct.pack("!HHI12s", 0x0001, 0, 0x2112A442, tx_id)
    results = []
    for port in (19302, 19305):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(3.0)
        try:
            s.bind(("0.0.0.0", 0))
            local_port = s.getsockname()[1]
            s.sendto(req, ("stun.l.google.com", port))
            data, addr = s.recvfrom(1024)
            results.append({"stun_port": port, "local_port": local_port, "reply_len": len(data), "from": addr})
        except Exception as e:
            results.append({"stun_port": port, "error": repr(e)})
        finally:
            s.close()
    return results


@app.function(image=img, timeout=60)
def probe_caps():
    ff_encoders = subprocess.check_output(["ffmpeg", "-hide_banner", "-encoders"], text=True)
    opus = [l.strip() for l in ff_encoders.splitlines() if "opus" in l.lower() or "pcm_s16le" in l.lower()]
    wine_audio = subprocess.check_output(["bash", "-c", "ls /opt/wine/lib/wine/*/*pulse* /opt/wine/lib/wine/*/*alsa* 2>&1 || true"], text=True)
    pa_check = subprocess.check_output(["bash", "-c", "which pulseaudio pactl parec arecord 2>&1 || true"], text=True)
    return {
        "stun": stun_binding_test(),
        "audio_encoders": opus[:10],
        "wine_audio": wine_audio.strip().splitlines(),
        "pa_tools": pa_check.strip().splitlines(),
    }


@app.local_entrypoint()
def main():
    print(json.dumps(probe_caps.remote(), indent=2))
