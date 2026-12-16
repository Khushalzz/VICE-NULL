# Dependency matrix

| Path | Required inputs | Unresolved |
| --- | --- | --- |
| Packet and arithmetic checks | Python 3.11, standard library | No cloud dependencies |
| Stream client | [Pinned direct dependencies](../requirements.txt), compatible decoder and OS | Transitive wheel hashes, audio and display host |
| Windows translation | Authorized runtime, Windows ABI and SDK, Wine, DXGI, D3D12, Vulkan, patched WSI | Exact CPU placement, image digest, optional vendor libraries and loader paths |
| Native Linux | Authorized runtime, matching headers, patched bindings, Vulkan device features | Generated dependency directories, queue ownership and device loss |
| AME | Authorized sysroot, third-party components, compatible host dispatch support | Host facility unavailable in recorded test |
| Frame generation | Permitted matching vendor libraries, compatible runtime hooks | Activation must be verified in scene |

See [environment pins](../environments/README.md) and [third-party notices](../docs/THIRD_PARTY_NOTICES.md). Use authorized inputs only.
