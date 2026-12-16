# Build status

The packet benchmark and readback checker have no compilation step. The historical runtime builds remain incomplete reconstructions.

| Family | Historical evidence | Rebuild blocker |
| --- | --- | --- |
| Mandy base, Next, experiments | Multiple distinct Windows executables | Offline package gaps, changed source snapshots, unresolved experimental lock |
| VIctory variants | Release and test artifacts | Dirty working trees and missing cached crates |
| LarpCity | Release and packaged artifacts | Offline dependency gap, distinct release candidate |
| Native VKX | Packaged execution reached loading | Generated Windows bindings absent from snapshot |
| AME | Some builds failed, later execution reached platform setup | Excluded inputs and host dispatch failure |
| Wine and WSI | Historical image and runtime reports | Recreate from authorized inputs and verify resulting libraries |

A successful syntax check or patch application does not establish that a binary contains the change. Use a fresh output directory, record source and lock digests before compilation, capture the final binary digest and verify it again at launch.
