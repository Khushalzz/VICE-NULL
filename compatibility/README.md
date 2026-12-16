# Runtime interoperability

Research scope: interoperability between authorized graphics workloads, host API implementations, and graphics translation layers. This is not a standalone game port.

| Research track | Existing evidence |
| --- | --- |
| Windows-compatible execution | [Runtime comparison](../docs/RUNTIME_COMPARISON.md) |
| Native Linux execution | [Execution architecture](../docs/figures/execution-architecture.svg) |
| Container fault handling | [Platform findings](../README.md#platform-findings-on-modal-gvisor-4190-gvisor) |
| Unresolved compatibility failures | [Release blockers](../docs/RELEASE_BLOCKERS.md) |

Existing integration code remains in its original paths for the private archive. Admission to a future public export requires source provenance, licensing and workload authorization review. Do not add external runtime binaries, proprietary assets, private distribution references or uncleared code here. See the [release audit](../docs/SECURITY_AND_REDISTRIBUTION_AUDIT.md).
