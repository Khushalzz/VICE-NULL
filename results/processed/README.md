# Historical 4 MiB L40S merge

| Path | Five-round mean total |
| --- | --- |
| CPU reads mapped device memory | 215.2218 ms |
| Transfer, fence and cached host merge | 0.3828 ms |

Means use the printed totals including the first pair. Components were rounded independently. [Samples](../historical/readback.csv) · [Method](../../benchmarks/READBACK.md) · [Offline verification](../../benchmarks/check_readback.py)

The staged path finished sooner in each pair. The test excludes source preparation and protection faults. These numbers do not predict frame-time savings.
