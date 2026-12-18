//! Generation-aware cache for pure buffer descriptor resolution plans.
//! Standalone prototype: rustc --edition=2021 --test descriptor_plan.rs
//! Replay, reconciliation and publication must share the authoritative journal guard.
//! Never store native descriptor offsets, CBV bytes or command-list readiness here.
use std::collections::HashMap;

#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
struct Slot {
    heap_lease: u64,
    index: u32,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Stamp {
    slot: Slot,
    descriptor_gen: u64,
    resource_id: u64,
    resource_gen: u64,
    backing_id: u64,
    backing_gen: u64,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Reject {
    JournalGap,
    BelowFloor,
    Untracked,
    Miss,
    Changed,
}

struct DescriptorPlans<P> {
    applied: u64,
    gap: bool,
    limit: usize,
    slots: HashMap<Slot, (Stamp, P)>,
}

impl<P> DescriptorPlans<P> {
    // The sequence belongs to a coherent full snapshot, not a recently seen event.
    fn new(at: u64, limit: usize) -> Self {
        Self { applied: at, gap: false, limit, slots: HashMap::new() }
    }

    // Call after each event has been applied to authoritative metadata.
    fn replayed(&mut self, seq: u64) -> bool {
        if self.gap || self.applied.checked_add(1) != Some(seq) {
            self.slots.clear();
            self.gap = true;
            return false;
        }
        self.applied = seq;
        true
    }

    fn rebuilt_from_full_snapshot(&mut self, at: u64) {
        self.slots.clear();
        self.applied = at;
        self.gap = false;
    }

    // Call on authoritative heap retirement. Retired lease IDs must never be reused.
    fn retire_heap(&mut self, lease: u64) {
        self.slots.retain(|slot, _| slot.heap_lease != lease);
    }

    fn ready(&self, floor: u64) -> Result<(), Reject> {
        if self.gap {
            return Err(Reject::JournalGap);
        }
        if self.applied < floor {
            return Err(Reject::BelowFloor);
        }
        Ok(())
    }

    // Current is None for an untracked or unsafe slot. Any error keeps the old path.
    fn get(&self, floor: u64, current: Option<Stamp>) -> Result<&P, Reject> {
        self.ready(floor)?;
        let current = current.ok_or(Reject::Untracked)?;
        match self.slots.get(&current.slot) {
            None => Err(Reject::Miss),
            Some((observed, _)) if *observed != current => Err(Reject::Changed),
            Some((_, plan)) => Ok(plan),
        }
    }

    // Worker-built data is speculative until reconciled against the current stamp.
    fn publish(&mut self, floor: u64, built_at: Stamp, current: Option<Stamp>, plan: P) -> bool {
        if self.ready(floor).is_err() || current != Some(built_at) {
            return false;
        }
        if !self.slots.contains_key(&built_at.slot) && self.slots.len() >= self.limit {
            return false;
        }
        self.slots.insert(built_at.slot, (built_at, plan));
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn stamp() -> Stamp {
        Stamp {
            slot: Slot { heap_lease: 4, index: 9 }, descriptor_gen: 12,
            resource_id: 2, resource_gen: 5, backing_id: 65, backing_gen: 6,
        }
    }

    #[test]
    fn overwrite_release_and_remap_reject_old_plans() {
        let s = stamp();
        let mut cache = DescriptorPlans::new(5, 8);
        assert!(cache.publish(5, s, Some(s), "original"));
        assert!(cache.replayed(6));
        assert_eq!(cache.get(6, Some(s)), Ok(&"original"));
        for changed in [
            Stamp { descriptor_gen: 13, ..s },
            Stamp { resource_id: 3, ..s },
            Stamp { resource_gen: 6, ..s },
            Stamp { backing_id: 66, ..s },
            Stamp { backing_gen: 7, ..s },
        ] {
            assert_eq!(cache.get(6, Some(changed)), Err(Reject::Changed));
            assert!(!cache.publish(6, s, Some(changed), "obsolete"));
        }
        assert_eq!(cache.get(6, None), Err(Reject::Untracked));
    }

    #[test]
    fn floor_and_gap_fail_closed_until_full_rebuild() {
        let s = stamp();
        let mut cache = DescriptorPlans::new(41, 8);
        assert!(cache.publish(41, s, Some(s), 1));
        assert_eq!(cache.get(42, Some(s)), Err(Reject::BelowFloor));
        assert!(!cache.publish(42, s, Some(s), 2));
        assert!(!cache.replayed(43));
        assert!(!cache.replayed(42));
        assert_eq!(cache.get(43, Some(s)), Err(Reject::JournalGap));
        cache.rebuilt_from_full_snapshot(43);
        assert_eq!(cache.get(43, Some(s)), Err(Reject::Miss));
        assert!(cache.publish(43, s, Some(s), 3));
        assert_eq!(cache.get(43, Some(s)), Ok(&3));
    }

    #[test]
    fn heap_retirement_drops_old_plans_and_frees_capacity() {
        let s = stamp();
        let next = Stamp { slot: Slot { heap_lease: 7, ..s.slot }, ..s };
        let mut cache = DescriptorPlans::new(1, 1);
        assert!(cache.publish(1, s, Some(s), 1));
        assert_eq!(cache.get(1, Some(next)), Err(Reject::Miss));
        assert!(!cache.publish(1, next, Some(next), 2));
        cache.retire_heap(s.slot.heap_lease);
        assert_eq!(cache.get(1, Some(s)), Err(Reject::Miss));
        assert!(!cache.publish(1, s, None, 3));
        assert!(cache.publish(1, next, Some(next), 4));
        assert_eq!(cache.get(1, Some(next)), Ok(&4));
    }
}
