# Runtime records

[Manifest](manifest.json) · [Mandy](mandy/README.md) · [VIctory](victory/README.md) · [Larp](larp/README.md) · [Native](nativ64/README.md)

These records distinguish checkout identifiers, archive claims and version labels. Obtain independent authorization for every external input. No runtime source or binaries are provided here. Review [provenance](../docs/SOURCE_PROVENANCE.md) before considering additional files.

## Private source layout

Seven base selections live under variant-specific source directories. Six overlays store changed bytes relative to the listed base. Apply removals before replacements. A zero-file overlay shares the base exactly. The private inclusion manifest contains per-file digests and removals. Each public variant SHA-256 covers the complete selected path-to-digest map serialized as sorted compact Python JSON in UTF-8. It excludes build output, private configuration, unselected assets and SDKs. Checkout IDs describe ancestry only.

Run `python -B scripts/runtime_sources.py --list` in the public checkout to print variant IDs, base IDs, file counts and digests.

With an authorized private selection, run from the repository root

    python -B scripts/runtime_sources.py
    python -B scripts/runtime_sources.py --expand mandy-perfexp

Expansion creates a fresh local-builds directory for that ID and refuses an existing destination. This copies filtered source only. No patches are applied and no runtime is started. The memory pilot shares Next runtime files and has separate host probes. The exp, perfexp and biggain snapshots retain different memory and descriptor changes. VIctory Next and its queue variant retain distinct tracing changes. The seven bases include SandBar, Larp, native Linux and AME.

The launcher retains existing external asset paths. Its default local fallback checks local-builds/victory-nvidia for the configured Windows target, local-builds/mandy-next or the selected legacy, exp or perfexp directory for a built Leonida executable, and local-builds/larp/bin for a separately prepared runtime package. Never place private source in a package directory. The VKX archive override accepts a repository-relative filename. The perfexp builder accepts an external asset root or expanded source. Review all inputs before any deployment. No experimental switch is enabled by this integration.

[Build limitations](../reproducibility/BUILD_STATUS.md) · [License boundaries](../third_party/README.md) · [Environment pins](../environments/build-manifests/observed.json)
