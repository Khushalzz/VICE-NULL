# Optimization patch registry

This registry distinguishes private archival material from patches cleared for public release. The recovered Mandy series is private research material; do not include it in public exports.

| Patch family | Current location / status |
| --- | --- |
| Experimental optimization series 01–08 | [Private archive](mandy/README.md) and [provenance](mandy/PROVENANCE.md); 8/8 originals apply-checked on the saved baseline, not cleared for public redistribution |
| Wine view-tree backport (09) | [Private archive patch](../native/wineserver-view-tree.patch); upstream LGPL obligations and notices require review |
| Vulkan WSI modifications | [Private archive native directory](../native/); pinned upstream license and quoted code require review |

Each submitted patch must identify upstream project, pinned revision, upstream license and notices, author/provenance, purpose, correctness tests, performance evidence, rollback procedure, and redistribution decision. Keep unreviewed material out of a public export. A performance improvement alone does not establish correctness or licensing clearance.

[Third-party notices](../docs/THIRD_PARTY_NOTICES.md) · [Release audit](../docs/SECURITY_AND_REDISTRIBUTION_AUDIT.md)
