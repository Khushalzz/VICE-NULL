//! Standalone closed-list write summary prototype. No runtime wiring.
//! rustc --edition=2021 --test closed_write_summary.rs
use std::collections::{HashMap, HashSet};
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
struct Write { shadow: u64, from: usize, to: usize }
#[derive(Clone, Copy)]
enum Step { Write(Write), Other }
struct ClosedWrites { generation: u64, writes: Vec<Write> }
struct List<'a> { generation: u64, steps: &'a [Step], closed: Option<&'a ClosedWrites> }
type Ranges = Vec<(u64, Vec<(usize, usize)>)>;

fn close(generation: u64, steps: &[Step]) -> ClosedWrites {
    let mut seen = HashSet::new();
    let writes = steps.iter().filter_map(|step| match *step {
        Step::Write(w) if seen.insert(w) => Some(w),
        _ => None,
    }).collect();
    ClosedWrites { generation, writes }
}

fn for_submit(lists: &[List<'_>]) -> Ranges {
    let mut seen = HashSet::new();
    let mut positions = HashMap::new();
    let mut grouped = Ranges::new();
    let mut add = |w: Write| {
        if !seen.insert(w) { return; }
        let pos = *positions.entry(w.shadow).or_insert_with(|| {
            grouped.push((w.shadow, Vec::new()));
            grouped.len() - 1
        });
        grouped[pos].1.push((w.from, w.to));
    };
    for list in lists {
        if let Some(closed) = list.closed.filter(|c| c.generation == list.generation) {
            for &w in &closed.writes { add(w); }
        } else {
            for &step in list.steps { if let Step::Write(w) = step { add(w); } }
        }
    }
    grouped
}

#[cfg(test)]
mod tests {
    use super::*;
    fn w(shadow: u64, from: usize, to: usize) -> Step { Step::Write(Write { shadow, from, to }) }
    #[test]
    fn mixed_reused_lists_keep_exact_overlapping_ranges_and_order() {
        let a = [w(9, 0, 4), Step::Other, w(8, 5, 7), w(9, 0, 4)];
        let b = [w(9, 0, 4), w(9, 2, 6), w(10, 1, 2)];
        let cache = close(1, &a);
        let one = || List { generation: 1, steps: &a, closed: Some(&cache) };
        let two = List { generation: 2, steps: &b, closed: None };
        assert_eq!(for_submit(&[one(), two, one()]), vec![(9, vec![(0, 4), (2, 6)]),
            (8, vec![(5, 7)]), (10, vec![(1, 2)])]);
    }
    #[test]
    fn stale_generation_scans_current_steps() {
        let stale = close(1, &[w(5, 0, 9)]);
        let fresh = [w(7, 4, 8)];
        assert_eq!(for_submit(&[List { generation: 2, steps: &fresh, closed: Some(&stale) }]),
            vec![(7, vec![(4, 8)])]);
    }
}
