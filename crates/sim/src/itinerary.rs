use crate::campsite_route::{RouteProgress, GATE3_ROUTE_SEGMENT_COUNT, TOTAL_ROUTE_SEGMENT_COUNT};

pub(crate) const ROUTE_GUIDE_ID_BASE: u8 = 16;

pub(crate) const CHECKPOINT_COUNT: usize = 7;

pub(crate) const CHECKPOINT_SEGMENTS: [usize; CHECKPOINT_COUNT] = [
    29,
    GATE3_ROUTE_SEGMENT_COUNT,
    98,
    108,
    120,
    145,
    TOTAL_ROUTE_SEGMENT_COUNT,
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Itinerary {
    reached: usize,
}

impl Itinerary {
    pub(crate) fn from_progress(progress: RouteProgress) -> Self {
        let segment_index = progress.segment_index();
        let reached = CHECKPOINT_SEGMENTS
            .iter()
            .take_while(|threshold| **threshold <= segment_index)
            .count();
        Self { reached }
    }

    pub(crate) fn complete(self) -> bool {
        self.reached == CHECKPOINT_COUNT
    }

    pub(crate) fn reached_since(self, previous: Self) -> bool {
        self.reached > previous.reached
    }

    pub(crate) fn next_checkpoint(self) -> Option<usize> {
        (!self.complete()).then_some(self.reached)
    }
}
