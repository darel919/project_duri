#[path = "campsite_route_geometry.rs"]
mod geometry;

pub(crate) use self::geometry::{
    CAMPSITE_ROUTE_HALF_WIDTH_M, CAMPSITE_ROUTE_SEGMENTS, CAMPSITE_ROUTE_SEGMENT_BOUNDS,
    GATE3_ROUTE_SEGMENT_COUNT, TOTAL_ROUTE_SEGMENT_COUNT,
};

#[cfg(test)]
pub(crate) use self::geometry::{
    CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE, CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE,
};
const ROUTE_TRACKING_RADIUS: f32 = CAMPSITE_ROUTE_HALF_WIDTH_M - crate::collision::PLAYER_RADIUS;

const _: () = assert!(CAMPSITE_ROUTE_SEGMENTS.len() == TOTAL_ROUTE_SEGMENT_COUNT);
const _: () = assert!(TOTAL_ROUTE_SEGMENT_COUNT <= u8::MAX as usize);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum RouteStage {
    Gate3,
    MerapiCourt,
    Complete,
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub(crate) struct RouteProgress {
    segment_index: usize,
    segment_fraction: f32,
}

impl RouteProgress {
    pub(crate) fn to_packed_cursor(self) -> u16 {
        let fraction = (self.segment_fraction.clamp(0.0, 1.0) * 256.0)
            .floor()
            .min(255.0) as u8;
        ((self.segment_index as u16) << 8) | fraction as u16
    }

    pub(crate) fn from_packed_cursor(packed: u16) -> Option<Self> {
        let segment_index = (packed >> 8) as usize;
        let fraction = (packed & 0xff) as u8;
        if segment_index > TOTAL_ROUTE_SEGMENT_COUNT
            || (segment_index == TOTAL_ROUTE_SEGMENT_COUNT && fraction != 0)
        {
            return None;
        }
        Some(Self {
            segment_index,
            segment_fraction: fraction as f32 / 256.0,
        })
    }

    pub(crate) fn resume_position(self) -> Option<[f32; 2]> {
        if self.segment_index == 0 && self.segment_fraction == 0.0 {
            return None;
        }
        if self.segment_index == TOTAL_ROUTE_SEGMENT_COUNT {
            let segment = CAMPSITE_ROUTE_SEGMENTS[TOTAL_ROUTE_SEGMENT_COUNT - 1];
            return Some([segment[2], segment[3]]);
        }
        let segment = *CAMPSITE_ROUTE_SEGMENTS.get(self.segment_index)?;
        Some(point_on_segment(segment, self.segment_fraction))
    }

    pub(crate) fn advance(&mut self, position: [f32; 3]) {
        while let Some(segment) = CAMPSITE_ROUTE_SEGMENTS.get(self.segment_index) {
            let projection = projection_fraction(position[0], position[2], *segment);
            let fraction = projection.max(self.segment_fraction);
            let closest = point_on_segment(*segment, fraction);
            let dx = position[0] - closest[0];
            let dz = position[2] - closest[1];
            if dx * dx + dz * dz > ROUTE_TRACKING_RADIUS * ROUTE_TRACKING_RADIUS {
                break;
            }
            self.segment_fraction = fraction;
            if fraction < 1.0 - 0.00001 {
                break;
            }
            self.segment_index += 1;
            self.segment_fraction = 0.0;
        }
    }

    pub(crate) fn stage(self) -> RouteStage {
        if self.segment_index < GATE3_ROUTE_SEGMENT_COUNT {
            RouteStage::Gate3
        } else if self.segment_index < TOTAL_ROUTE_SEGMENT_COUNT {
            RouteStage::MerapiCourt
        } else {
            RouteStage::Complete
        }
    }

    pub(crate) fn court_approach_reached(self) -> bool {
        self.segment_index >= TOTAL_ROUTE_SEGMENT_COUNT
    }

    pub(crate) fn next_target(self, position: [f32; 3]) -> Option<[f32; 2]> {
        let segment = *CAMPSITE_ROUTE_SEGMENTS.get(self.segment_index)?;
        let projection = projection_fraction(position[0], position[2], segment);
        let fraction = projection.max(self.segment_fraction);
        let target = point_on_segment(segment, fraction);
        let dx = position[0] - target[0];
        let dz = position[2] - target[1];
        if dx * dx + dz * dz <= ROUTE_TRACKING_RADIUS * ROUTE_TRACKING_RADIUS {
            Some([segment[2], segment[3]])
        } else {
            Some(target)
        }
    }
}

fn projection_fraction(x: f32, z: f32, segment: [f32; 4]) -> f32 {
    let dx = segment[2] - segment[0];
    let dz = segment[3] - segment[1];
    let length_sq = dx * dx + dz * dz;
    if length_sq <= f32::EPSILON {
        0.0
    } else {
        (((x - segment[0]) * dx + (z - segment[1]) * dz) / length_sq).clamp(0.0, 1.0)
    }
}

fn point_on_segment(segment: [f32; 4], fraction: f32) -> [f32; 2] {
    [
        segment[0] + (segment[2] - segment[0]) * fraction,
        segment[1] + (segment[3] - segment[1]) * fraction,
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn packed_cursor_resumes_at_gate3_then_advances_into_merapi() {
        let segment_index = GATE3_ROUTE_SEGMENT_COUNT - 1;
        let segment = CAMPSITE_ROUTE_SEGMENTS[segment_index];
        let mut progress = RouteProgress {
            segment_index,
            segment_fraction: 0.5,
        };
        let restored = RouteProgress::from_packed_cursor(progress.to_packed_cursor()).unwrap();
        assert_eq!(restored.stage(), RouteStage::Gate3);
        assert!((restored.segment_fraction - 0.5).abs() <= 1.0 / 256.0);

        progress = restored;
        progress.advance([segment[2], 0.0, segment[3]]);
        assert_eq!(progress.stage(), RouteStage::MerapiCourt);
    }

    #[test]
    fn packed_cursor_rejects_out_of_range_and_incomplete_complete_states() {
        assert!(
            RouteProgress::from_packed_cursor(((TOTAL_ROUTE_SEGMENT_COUNT + 1) as u16) << 8)
                .is_none()
        );
        assert!(
            RouteProgress::from_packed_cursor(((TOTAL_ROUTE_SEGMENT_COUNT as u16) << 8) | 1)
                .is_none()
        );
        assert_eq!(
            RouteProgress::from_packed_cursor((TOTAL_ROUTE_SEGMENT_COUNT as u16) << 8)
                .unwrap()
                .stage(),
            RouteStage::Complete
        );
    }
}
