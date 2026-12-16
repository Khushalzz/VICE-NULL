# Optimization patch registry

This directory is the admission point for patches with verified provenance and redistribution terms. **No new third-party patch source is admitted by this structural update.**

| Patch family | Current location / status |
| --- | --- |
| Experimental optimization series 01–08 | [Documented history](../docs/OPTIMIZATION_HISTORY.md); original patch files unavailable in this repository, audit pending |
| Wine view-tree backport (09) | [Private archive patch](../native/wineserver-view-tree.patch); upstream LGPL obligations and notices require review |
| Vulkan WSI modifications | [Private archive native directory](../native/); pinned upstream license and quoted code require review |

Each submitted patch must identify upstream project, pinned revision, upstream license and notices, author/provenance, purpose, correctness tests, performance evidence, rollback procedure, and redistribution decision. Keep unreviewed material out of a public export. A performance improvement alone does not establish correctness or licensing clearance.

[Third-party notices](../docs/THIRD_PARTY_NOTICES.md) · [Release audit](../docs/SECURITY_AND_REDISTRIBUTION_AUDIT.md)
