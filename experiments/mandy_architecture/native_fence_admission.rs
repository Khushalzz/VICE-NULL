//! Standalone proposal model. No calls into the renderer or the guest fence.
//! Run locally: rustc --edition=2021 --test native_fence_admission.rs -o native_fence_admission_tests

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Signal {
    pub guest_fence_generation: u64,
    pub value: u64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct NativeToken {
    pub queue_generation: u64,
    pub value: u64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Span {
    // Owned backing identity + generation, never a virtual address or raw OS handle.
    pub backing_generation: u64,
    pub start: u64,
    pub end: u64,
}

impl Span {
    fn valid(self) -> bool {
        self.start < self.end
    }

    fn overlaps(self, other: Self) -> bool {
        self.backing_generation == other.backing_generation
            && self.start < other.end && other.start < self.end
    }
}

pub struct Producer<'a> {
    // Caller must establish that this is the signal satisfying this ordered wait.
    pub signal: Signal,
    pub published: Option<NativeToken>,
    pub mapping_epoch: u64,
    // Includes writes still to be landed and all ranges covered by unknown-write detection.
    // Use None if the complete footprint cannot be certified.
    pub pending_landing: Option<&'a [Span]>,
}

pub struct Successor<'a> {
    pub wait: Signal,
    pub mapping_epoch: u64,
    // Includes implicit copies, descriptor reads, refresh, and all CPU preparation before submit.
    // Some(&[]) means proven empty; missing information is None.
    pub cpu_pre_submit: Option<&'a [Span]>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Route {
    KeepGuestWait,
    WaitNatively(NativeToken),
}

/// Only call this for a GPU queue dependency, not a CPU wait, poll or event.
/// The caller must hold the mapping epoch stable through native publication.
/// This never authorizes a change to the guest signal time or to the journal floor.
pub fn route_gpu_dependency(producer: &Producer<'_>, next: &Successor<'_>, current_epoch: u64) -> Route {
    if producer.signal != next.wait
        || producer.mapping_epoch != current_epoch
        || next.mapping_epoch != current_epoch
    {
        return Route::KeepGuestWait;
    }
    let (Some(token), Some(pending), Some(prep)) =
        (producer.published, producer.pending_landing, next.cpu_pre_submit)
    else {
        return Route::KeepGuestWait;
    };
    if pending.iter().chain(prep.iter()).any(|s| !s.valid())
        || pending.iter().any(|p| prep.iter().any(|q| p.overlaps(*q)))
    {
        return Route::KeepGuestWait;
    }
    Route::WaitNatively(token)
}

#[cfg(test)]
mod tests {
    use super::*;

    const REQUEST: Signal = Signal { guest_fence_generation: 12, value: 5 };
    const TOKEN: NativeToken = NativeToken { queue_generation: 3, value: 9 };
    const WRITTEN: [Span; 1] = [Span { backing_generation: 7, start: 64, end: 128 }];

    fn producer() -> Producer<'static> {
        Producer { signal: REQUEST, published: Some(TOKEN), mapping_epoch: 4, pending_landing: Some(&WRITTEN) }
    }

    fn successor(cpu: Option<&[Span]>) -> Successor<'_> {
        Successor { wait: REQUEST, mapping_epoch: 4, cpu_pre_submit: cpu }
    }

    #[test]
    fn published_dependency_with_empty_cpu_footprint_can_wait_natively() {
        assert_eq!(route_gpu_dependency(&producer(), &successor(Some(&[])), 4), Route::WaitNatively(TOKEN));
    }

    #[test]
    fn an_aliased_cpu_read_of_pending_bytes_keeps_guest_order() {
        let alias = [Span { backing_generation: 7, start: 96, end: 160 }];
        assert_eq!(route_gpu_dependency(&producer(), &successor(Some(&alias)), 4), Route::KeepGuestWait);
        let adjacent = [Span { backing_generation: 7, start: 128, end: 160 }];
        assert_eq!(route_gpu_dependency(&producer(), &successor(Some(&adjacent)), 4), Route::WaitNatively(TOKEN));
    }

    #[test]
    fn uncertain_or_changed_state_is_not_admitted() {
        let mut p = producer();
        assert_eq!(route_gpu_dependency(&p, &successor(None), 4), Route::KeepGuestWait);
        let bad_range = [Span { backing_generation: 7, start: 100, end: 50 }];
        assert_eq!(route_gpu_dependency(&p, &successor(Some(&bad_range)), 4), Route::KeepGuestWait);
        p.pending_landing = None;
        assert_eq!(route_gpu_dependency(&p, &successor(Some(&[])), 4), Route::KeepGuestWait);
        p = producer();
        p.published = None;
        assert_eq!(route_gpu_dependency(&p, &successor(Some(&[])), 4), Route::KeepGuestWait);
        p = producer();
        let mut n = successor(Some(&[]));
        assert_eq!(route_gpu_dependency(&p, &n, 5), Route::KeepGuestWait);
        n.mapping_epoch = 5;
        assert_eq!(route_gpu_dependency(&p, &n, 4), Route::KeepGuestWait);
        n.mapping_epoch = 4;
        n.wait.guest_fence_generation += 1;
        assert_eq!(route_gpu_dependency(&p, &n, 4), Route::KeepGuestWait);
        n.wait = REQUEST;
        n.wait.value += 1;
        assert_eq!(route_gpu_dependency(&p, &n, 4), Route::KeepGuestWait);
    }
}
