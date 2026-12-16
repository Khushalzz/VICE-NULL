# One-command environment setup

## Prerequisites

Clone the public repository and install Python 3.11 or newer with venv and ensurepip support. Python 3.12 x64 is recommended for the Windows launcher/player.

From the repository root:

```sh
python scripts/setup_environment.py
```

On Linux or macOS use `python3` if needed. This is the offline research environment, not a GTA VI installer. It creates or reuses a repository-local `.venv`, runs the unit tests, validates historical readback arithmetic, and prints the runtime source catalog. No package downloads, account credentials, GPU or cloud resources are needed. A failed check exits nonzero.

## Optional Windows launcher/player environment

```powershell
python scripts/setup_environment.py --client
```

This additionally installs the pinned top-level packages from PyPI, requires binary wheels, runs pip check, and checks dependency imports. Internet access is required. It does not launch a GUI, test audio devices, authenticate to Modal, allocate GPUs, install native runtimes or obtain game files.

To use the environment without PowerShell activation, invoke `.\.venv\Scripts\python.exe` directly. The offline Linux/macOS interpreter is `.venv/bin/python`.

## External inputs and limits

The runtime catalog describes externally supplied authorized inputs; the public repository does not contain complete third-party runtime source trees. See [runtime records](../runtimes/README.md) and [release review](SECURITY_AND_REDISTRIBUTION_AUDIT.md). No runtime or driver compilation is part of setup.

The historical requirements used PyAV 18.1.0. The current pin is the actual PyPI distribution `av==18.1.1`, the maintainer's recommended fix for the [withdrawn 18.1.0 release](https://pypi.org/project/av/18.1.0/). This is a setup correction, not a verified gameplay improvement. The Windows install and runtime behavior need independent testing. Top-level pins are not a complete transitive lockfile.

## Troubleshooting

- Missing venv/ensurepip: install Python's venv support for your OS.
- Incomplete or incompatible .venv: move the old environment aside manually and rerun setup. The script does not delete existing directories.
- Missing package wheels: use a compatible 64-bit Python interpreter; setup will not compile packages from source.
- Failed unit tests: inspect the reported failure before proceeding.
- Missing runtime files: obtain authorized external dependencies separately; setup does not fetch them.
- Cloud launches are separate opt-in commands in the [quick start](../README.md#quick-start) and may incur charges.
