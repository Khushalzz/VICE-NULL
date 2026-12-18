//! Standalone admission model: two adjacent readonly raw-buffer dword loads.
//! No DXIL emission or runtime integration. rustc --edition=2021 --test raw_load_pair.rs
#[derive(Clone, Copy)]
pub struct Site {
    pub block: u32, pub mask: u32, pub epoch: u32,
    pub handle: u32, pub affine_base: u32, pub offset: u32,
    pub readonly_raw_dword: bool, pub observes_load_status: bool,
}

#[derive(Clone, Copy)]
pub struct Proof {
    pub base_min: u32, pub base_max: u32, pub view_bytes: u64,
    pub all_lanes_dword_aligned: bool,
    pub effect_free_window: bool, // includes ordering, EXEC and address dependencies
}

// Returns the first byte offset and the two-component DXIL mask, or the old path.
pub fn admit(a: Site, b: Site, p: Proof) -> Option<(u32, u8)> {
    if !a.readonly_raw_dword || !b.readonly_raw_dword
        || a.observes_load_status || b.observes_load_status
        || (a.block, a.mask, a.epoch, a.handle, a.affine_base)
            != (b.block, b.mask, b.epoch, b.handle, b.affine_base)
        || a.offset % 4 != 0 || a.offset.checked_add(4) != Some(b.offset)
        || !p.all_lanes_dword_aligned || !p.effect_free_window || p.base_min > p.base_max
    {
        return None;
    }
    let last = p.base_max.checked_add(b.offset)?.checked_add(3)?;
    (u64::from(last) < p.view_bytes).then_some((a.offset, 0b11))
}

#[cfg(test)]
mod tests {
    use super::*;
    const A: Site = Site { block: 1, mask: 2, epoch: 3, handle: 4, affine_base: 5,
        offset: 12, readonly_raw_dword: true, observes_load_status: false };
    const B: Site = Site { offset: 16, ..A };
    const P: Proof = Proof { base_min: 0, base_max: 44, view_bytes: 64,
        all_lanes_dword_aligned: true, effect_free_window: true };
    #[test]
    fn exact_view_end_is_safe_but_short_or_wrapping_bounds_are_not() {
        assert_eq!(admit(A, B, P), Some((12, 3)));
        assert_eq!(admit(A, B, Proof { view_bytes: 63, ..P }), None);
        assert_eq!(admit(A, B, Proof { base_max: u32::MAX, view_bytes: u64::MAX, ..P }), None);
    }
    #[test]
    fn different_exec_memory_and_status_stay_separate() {
        for b in [Site { mask: 9, ..B }, Site { epoch: 9, ..B }, Site { handle: 9, ..B },
            Site { observes_load_status: true, ..B }, Site { offset: 20, ..B }]
        { assert_eq!(admit(A, b, P), None); }
    }
}
