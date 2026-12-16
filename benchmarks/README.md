# Benchmarks and evidence

## Run a local synthetic test

From the repository root with Python 3.10 or newer:

```sh
python benchmarks/protocol_framing.py --iterations 10000 --payload-bytes 4096
```

This measures packet packing and unpacking through an in-memory reader; it does not measure TLS, network latency, encoding, rendering, or game performance. JSON output includes platform, Python version, parameters and timing statistics. No credentials, GPU, assets or cloud account are required.

## Historical evidence

[historical_reported.csv](historical_reported.csv) transcribes published-in-repository summary values. It is **not raw telemetry**. Source links identify existing evidence; raw trace recovery and controlled reproduction remain outstanding. Do not compare menu presentation, decode rate, frame-generated output and real rendered gameplay FPS as equivalent metrics.

For new runs record workload authorization, exact source revision, CPU/GPU, driver, OS/container, settings, scene, warm-up, sample count, clock source, units, raw data and analysis procedure. Preserve failed runs and publish only sanitized evidence with reviewed rights.

Existing GPU and container probes live in [experiments/](../experiments/); their dependencies, cost and clearance must be assessed separately.
