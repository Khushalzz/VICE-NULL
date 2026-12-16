# Paired Vulkan readback protocol

The [samples](../results/historical/readback.csv) cover one L40S with driver 620.70.10 and Vulkan 1.4.357. The historical host used GCC 11.4.0, C11, optimization level 2 and four OpenMP workers. CPU model and link state were not recorded in this sample.

1. Allocate 4 MiB of coherent, host-visible device-local storage without the host-cached flag. Allocate a second coherent, host-cached, host-visible buffer in system memory. Record actual memory types. Skip unsupported configurations.
2. Prepare 1,024 pages of 4 KiB. Set 40 of the first 48 words per page to deterministic nonzero values. Leave word 7 zero and put a sentinel there in the destination. Refresh the GPU source and complete that upload before timing either arm.
3. Directly scan mapped device memory in one arm. In the other, include a full transfer to the cached buffer and fence wait before scanning. Use appropriate transfer and host visibility barriers. Merge only nonzero words with four workers, using identical page assignment. Stop timing before checking all bytes against the reference.
4. Run five pairs with the direct arm first on even rounds. Retain failed samples separately. Include round zero. Report total and stage times, memory flags, host load and verification failures.

This measures a particular sparse merge including CPU reads. It cannot establish PCIe peak bandwidth, the physical copy engine selected or a change in gameplay FPS.

## Other asset-free controls

| Hypothesis | Isolated test | Required check |
| --- | --- | --- |
| DMA cost | Sweep sizes and in-flight depth, separate fence wait from GPU timestamps | Exact byte equality |
| Protection cost | Compare unguarded and protected pages under 1, 2, 4 and 8 writers | Count expected faults and missed writes |
| CPU submission | Fixed command list with timestamps before enqueue, dequeue and submit | Equal command count and order |
| Queue contention | Compare one serialized queue to separate permitted queues | Validation clean, same image checksum |
| Wine lookup | Fixed mapping count sweep on matched server builds | Identical query results and sync mode |
| Headless Vulkan | Render a generated triangle offscreen and read back pixels | Reference color and timeout |
| Streaming | Run the [framing benchmark](protocol_framing.py), then a separately authorized loopback test | Payload equality, loss, jitter and latency percentiles |
