# Cloud streaming infrastructure

The reusable delivery layer is independent of the choice of authorized graphics workload.

| Component | Current source |
| --- | --- |
| Host launcher and stream server | [stream_server.py](../stream_server.py) |
| Windows playback and input | [stream_client.py](../stream_client.py) |
| Packet framing, TLS and H.264 assembly | [stream_protocol.py](../stream_protocol.py) |
| Runtime image assembly | [cloud_runtime.py](../cloud_runtime.py) |
| Configuration | [config/](../config/) |
| Input daemon | [native/vi_input_daemon.c](../native/vi_input_daemon.c) |

[Cloud architecture](../docs/CLOUD_ARCHITECTURE.md) · [Delivery diagram](../docs/figures/cloud-delivery.svg)

Start with the offline [protocol tests](../tests/) and [synthetic framing benchmark](../benchmarks/). Existing launch commands and image paths remain unchanged; any physical migration must update imports, manifests and deployment references together. No cloud allocation is needed for the offline checks.
