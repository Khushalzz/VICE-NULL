# Security and redistribution audit

**Assessment date:** 2026-12-16  
**Audited private snapshot:** de2b6e309dea87cd54bcf75daf34f6a3e6ed639b  
**Disposition:** HOLD PUBLIC RELEASE — repository inspection complete within the scope below; security and rights clearance remain open.

## Scope and evidence

GitHub connector inventory: one listed branch (main), 13 reachable commits, 12 distinct trees, 83 files at the audited head, 139 distinct historical blobs (134 text versions and 5 PNG images). All 134 text versions were fetched and searched for common private-key, GitHub/AWS/API credential and long literal token patterns; no credential-pattern matches were found. This is a limited pattern scan, not an entropy-based or comprehensive secret scan. All 12 trees were retrieved; none reported truncation. No conventional executable, DLL, game archive, AppImage or archive file appeared in the enumerated trees. Five PNG files were inventoried, not decoded or inspected for metadata or visual content. Tag enumeration was unavailable through the connector; the releases endpoint returned no releases. Other refs, orphaned objects, local files, GitHub Actions artifacts, secret scanning settings, live systems and dependency advisories were not comprehensively inspected. No jobs or code were executed.

## Findings and release gates

| ID | Finding | Status and required action |
| --- | --- | --- |
| A01 | Common credential patterns | No matches in 134 text versions. Run a dedicated secret scanner on a local mirror and candidate export, including history, entropy rules and binary metadata. Rotate any exposed secrets. |
| A02 | Title-specific distribution references | Found in stream_server.py, vkx/prepare_vkx.py, several historical probes and release documentation. Replace distribution-specific paths with neutral placeholders in the public export; remove private identifiers and validate all logs. |
| A03 | Five gameplay screenshots | Redistribution and image metadata have not been cleared. Keep in the private archive. Obtain permission where necessary or replace with authorized synthetic captures before public release. Metadata stripping alone does not establish rights. Rockstar's published policy specifically restricts leaked pre-release gameplay footage. |
| A04 | Wine-derived patch | native/wineserver-view-tree.patch contains upstream-derived code. Confirm pinned upstream license, attribution, copyright notices and applicable source obligations; do not treat this patch as solely MIT-licensed original code. |
| A05 | Vulkan WSI integration | Patch scripts quote and modify upstream code. Confirm exact pinned revision's MIT notices and preserve them in the public export and any distributed modified source/binaries. |
| A06 | Three precompiled shader headers | experiments/rendering_probes/sm66_cs.h, sm66_ms.h, sm66_ps.h contain generated shader representations. Recover complete sources and build instructions, confirm provenance and redistribution terms or omit them. |
| A07 | External runtimes and SDKs | VIctory, Mandy, LarpCity, nativ64, Microsoft shader tools and NVIDIA Streamline/DLSS are user-supplied, not included as conventional binaries in the inspected history. Verify separate terms before any redistribution; do not bundle proprietary assets. |
| A08 | Runtime dependencies | Wine/VKD3D-Proton LGPL and DXVK zlib obligations, CUDA container terms, system packages and Python dependencies require pinned-version review. Build-time downloads are not equivalent to permission to redistribute an image. Review all transitive components and security advisories. |
| A09 | Runtime security | Static spot checks found random session tokens, constant-time token comparison, TLS hostname verification, a packet-size limit and restricted SSH key authentication. These are not proof of security. Test input bounds, archive handling, symlink/path confinement, connection limits, token lifecycle, SSH restrictions and tunnel isolation offline. |
| A10 | GitHub and release process | main reported unprotected; security settings and private vulnerability reporting were not verified. Enable applicable protections, private reporting and scanning on the future public repo. Confirm settings manually and restrict collaborator privileges. |
| A11 | Historical evidence | Original patches 01–08 are now in the [private Mandy archive](../patches/mandy/PROVENANCE.md). Do not export this GPL-derived material until exact baseline lineage, donor attribution and redistribution obligations are resolved. Raw traces and transcripts were not imported. |
| A12 | Citation and identity | Use only the chosen public handle Khushalzz. Update the citation URL after the new public repository exists; do not invent a DOI or version. |

## Distribution boundaries

The private archive is not the public release candidate. Keep existing README screenshots and history intact in the private archive while preparing a fresh export containing only cleared files. A new repository does not automatically carry over the private issue tracker; migrate approved issue summaries and templates after review. No game assets, keys, proprietary executables or unauthorized captures should be copied. The project's MIT license applies to original code only and is not a grant of rights to third-party materials.

## Final sign-off checklist

- [ ] Scan all local and candidate-export content with a dedicated secret scanner; inspect history, tags and metadata.
- [ ] Resolve title-specific references and verify permissions for screenshots or exclude them.
- [ ] Audit pinned upstream licenses, generated shaders, patches, transitive dependencies and binary/image distribution rights.
- [ ] Verify runtime security with offline tests and review dependency advisories.
- [ ] Review candidate export and GitHub settings; update citations and reporting route.
- [ ] Obtain maintainer approval before publication.

## References

- [GitHub: removing sensitive data](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)
- [Rockstar: copyrighted material policy](https://support.rockstargames.com/articles/7bNaeoMFTV0iUDGhStTXvz/policy-on-posting-copyrighted-rockstar-games-material)
- [Vulkan WSI upstream](https://github.com/ginkage/vulkan-wsi-layer)
- [Proton distribution licenses](https://github.com/ValveSoftware/Proton/blob/proton_11.0/dist.LICENSE)
- [Existing third-party notices](THIRD_PARTY_NOTICES.md)
- [Existing release blockers](RELEASE_BLOCKERS.md)

This is a technical release-risk assessment, not a legal opinion or security certification.
