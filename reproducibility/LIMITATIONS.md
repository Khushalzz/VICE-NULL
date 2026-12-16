# Measurement limits

The [reported sample](../benchmarks/historical_reported.csv) accounts for 185.0 ms with 23.8 ms of estimated GPU activity and 161.2 ms idle. The idle portion includes 90.7 ms while submission was active and a 70.5 ms residual before more work arrived. The residual can include dependencies, scheduling and synchronization. It is not a fixed game cost.

Copyback and worker totals overlap other spans. Summing them can exceed elapsed time. Compare a critical path against elapsed time and follow worker wakeups before attributing a delay. A periodic address-space scan may distort a short capture. Repeat outside the scan interval.

The [processed results](../results/processed/README.md) summarize synthetic work only. No independent replay of historical GPU experiments was performed.
