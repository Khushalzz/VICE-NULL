# Can a GPU-only successor avoid waiting for CPU landing?

Status: experiment proposal, no change to fence behavior. Reference source: Mandy `60f7dcd904cfc5874a1da62c4297a14e62bca74a`; confirm the exact post-copyback-fix build first.

## Measure the remaining dependency

1. Capture a fresh timed renderer trace in the stable scene, not the stalled sample. Keep save, camera path, GPU, worker count and rendering settings fixed. Record the source selection and executable hash. If the reference timeline facilities remain in the current build, use `LEONIDA_TIMELINE` timed mode with stall mode off.
2. Correlate the native producer submission and GPU finish with CPU landing, the guest-visible signal, the successor wait and the successor native submit. Count only intervals that leave the GPU idle on the frame's critical path. Mark unmatched fence values or accesses unknown rather than guessing. Keep separate totals for host refresh/copy touching the producer's writes, remaps or aliases, and candidates with no CPU-visible dependency.
3. Keep the experiment only if a reproducible gap remains after the existing same-batch fast paths. Report the count, median and tail wait gap and which successor list actually lost time. If all waits are already coalesced or CPU-visible, stop here.

## Implementation boundary if the trace warrants it

Carry a private native-fence dependency only to a verified GPU-only successor. Publish it only after native submission, hold the producer generation alive, and retain existing guest fence, event, landing and descriptor-journal timing. Stay on the old path for unknown or overlapping CPU preparation, refresh/copy, resource generation change, or any CPU-visible wait. Do not treat a completed native token as proof that guest memory is ready.

## Regression cases before any behavioral change

- CPU observes the guest fence, reuses the old address, and a delayed landing attempts to write it. Guest-visible signal must still come after landing.
- A same-address remap creates a new generation while the old GPU fence is in flight. The new backing must not inherit the old token.
- A consumer touches a producer range during CPU refresh or descriptor preparation. It must stay on the original path.
- An ordered GPU-only consumer sees producer output without exposing an early guest signal. Native ordering and rendered output must match.
