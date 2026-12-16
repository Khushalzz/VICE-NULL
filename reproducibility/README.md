# Reproducing the systems research

Start with Python 3.11+ and a checkout. Run `python scripts/setup_environment.py` for an isolated local environment and automatic offline checks. See [environment setup](../docs/ENVIRONMENT_SETUP.md). To run the checks manually: These commands use the standard library, stay offline and require no game, account, driver or GPU.

```sh
python -B -m unittest discover -s tests
python -B benchmarks/check_readback.py
python -B benchmarks/protocol_framing.py --iterations 1000 --warmup 100 --payload-bytes 4096
```

The second command recomputes historical means and checks the paired rounds. The third measures local packet handling with an in-memory reader. Record Python version, host, payload and timing distribution. Network latency, encoding, rendering and game timing are outside this test.

[Experiment matrix](EXPERIMENT_MATRIX.md) · [Dependencies](DEPENDENCY_MATRIX.md) · [Build status](BUILD_STATUS.md) · [Limitations](LIMITATIONS.md) · [Source review](../docs/SOURCE_PROVENANCE.md) · [Inventory](../runtimes/README.md)
