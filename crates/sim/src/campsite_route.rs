#[path = "campsite_route_geometry.rs"]
mod geometry;

pub(crate) use self::geometry::{
    CAMPSITE_ROUTE_HALF_WIDTH_M, CAMPSITE_ROUTE_SEGMENTS, CAMPSITE_ROUTE_SEGMENT_BOUNDS,
    CANDIDATE_CAFE_FOOTPRINT, CANDIDATE_COURT_FOOTPRINT, CANDIDATE_ROAD_BOUNDARIES,
    CANDIDATE_ROAD_BOUNDARY_BOUNDS, CANDIDATE_ROAD_EDGE_CLASS_IDS, CANDIDATE_ROAD_EDGE_COUNT,
    CANDIDATE_ROAD_EDGE_NODE_INDICES, CANDIDATE_ROAD_EDGE_NODE_RANGES,
    CANDIDATE_ROAD_EDGE_SEGMENT_RANGES, CANDIDATE_ROAD_EDGE_SOURCE_RANGES,
    CANDIDATE_ROAD_EDGE_SOURCE_WAYS, CANDIDATE_ROAD_EDGE_TRIANGLE_RANGES,
    CANDIDATE_ROAD_EDGE_WALKABLE, CANDIDATE_ROAD_EDGE_WIDTHS_M,
    CANDIDATE_ROAD_EDGE_WIDTH_SAMPLE_RANGES, CANDIDATE_ROAD_NODE_COUNT,
    CANDIDATE_ROAD_NODE_POSITIONS_XZ, CANDIDATE_ROAD_SEGMENT_BOUNDS, CANDIDATE_ROAD_SEGMENT_COUNT,
    CANDIDATE_ROAD_TRIANGLES, CANDIDATE_ROAD_TRIANGLE_BOUNDS, CANDIDATE_ROAD_TRIANGLE_COUNT,
    CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M, CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M,
    CANDIDATE_ROAD_WIDTH_TRANSITION_COUNT, CANDIDATE_ROAD_WIDTH_TRANSITION_EDGE_PAIRS,
    CANDIDATE_ROAD_WIDTH_TRANSITION_WIDTHS_M, GATE3_ROUTE_SEGMENT_COUNT, SITE_HASH_HEX,
    TOTAL_ROUTE_SEGMENT_COUNT,
};

#[cfg(test)]
pub(crate) use self::geometry::{
    CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE, CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE,
    CANDIDATE_CAFE_FOOTPRINT_STATUS, CANDIDATE_COURT_FOOTPRINT_STATUS,
    CANDIDATE_ROAD_EDGE_ENDPOINT_NODE_INDICES, CANDIDATE_ROAD_EDGE_JUNCTION_NODE_INDICES,
    CANDIDATE_ROAD_EDGE_JUNCTION_RANGES, CANDIDATE_ROAD_JUNCTION_NODE_INDICES,
    CANDIDATE_ROAD_NODE_DEGREES, CANDIDATE_ROAD_NODE_KIND_IDS,
};
const ROUTE_TRACKING_RADIUS: f32 = 1.65;

const _: () = assert!(CAMPSITE_ROUTE_SEGMENTS.len() == TOTAL_ROUTE_SEGMENT_COUNT);
const _: () = assert!(TOTAL_ROUTE_SEGMENT_COUNT <= u8::MAX as usize);
const _: () = assert!(CANDIDATE_ROAD_SEGMENT_BOUNDS.len() == CANDIDATE_ROAD_SEGMENT_COUNT);
const _: () = assert!(CANDIDATE_ROAD_TRIANGLES.len() == CANDIDATE_ROAD_TRIANGLE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_SEGMENT_RANGES.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_TRIANGLE_RANGES.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_SOURCE_WAYS.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_SOURCE_RANGES.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_CLASS_IDS.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_WIDTHS_M.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_NODE_RANGES.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_WALKABLE.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_WIDTH_SAMPLE_RANGES.len() == CANDIDATE_ROAD_EDGE_COUNT);
const _: () = assert!(
    CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M.len() == CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M.len()
);
const _: () = assert!(CANDIDATE_ROAD_NODE_POSITIONS_XZ.len() == CANDIDATE_ROAD_NODE_COUNT);
const _: () = assert!(CANDIDATE_ROAD_EDGE_NODE_INDICES.len() <= u32::MAX as usize);
const _: () = assert!(
    CANDIDATE_ROAD_WIDTH_TRANSITION_EDGE_PAIRS.len() == CANDIDATE_ROAD_WIDTH_TRANSITION_COUNT
);
const _: () = assert!(
    CANDIDATE_ROAD_WIDTH_TRANSITION_WIDTHS_M.len() == CANDIDATE_ROAD_WIDTH_TRANSITION_COUNT
);
const _: () = assert!(CANDIDATE_ROAD_BOUNDARIES.len() == CANDIDATE_ROAD_BOUNDARY_BOUNDS.len());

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

    #[test]
    fn candidate_site_metadata_keeps_width_classes_and_shared_way_splits() {
        assert_eq!(SITE_HASH_HEX.len(), 64);
        assert!(SITE_HASH_HEX
            .iter()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(byte)));
        assert!(CANDIDATE_ROAD_EDGE_CLASS_IDS.contains(&1));
        assert!(CANDIDATE_ROAD_EDGE_CLASS_IDS.contains(&2));
        assert!(CANDIDATE_ROAD_EDGE_CLASS_IDS.contains(&3));
        assert!(CANDIDATE_ROAD_EDGE_CLASS_IDS.contains(&4));
        let mut shared_collinear_endpoint = false;
        for first_edge_index in 0..CANDIDATE_ROAD_EDGE_COUNT {
            let first_endpoints = candidate_edge_endpoint_metadata(first_edge_index);
            for second_edge_index in first_edge_index + 1..CANDIDATE_ROAD_EDGE_COUNT {
                let second_endpoints = candidate_edge_endpoint_metadata(second_edge_index);
                for (first_node, first_width, first_direction) in first_endpoints {
                    for (second_node, second_width, second_direction) in second_endpoints {
                        if first_node != second_node
                            || first_direction[0] * second_direction[0]
                                + first_direction[1] * second_direction[1]
                                > -0.9396926
                        {
                            continue;
                        }
                        if (first_width - second_width).abs() <= 0.002 {
                            shared_collinear_endpoint = true;
                        }
                    }
                }
            }
        }
        assert!(shared_collinear_endpoint);
        for (edge_index, range) in CANDIDATE_ROAD_EDGE_SEGMENT_RANGES.iter().enumerate() {
            let source_range = CANDIDATE_ROAD_EDGE_SOURCE_RANGES[edge_index];
            let node_range = CANDIDATE_ROAD_EDGE_NODE_RANGES[edge_index];
            assert_eq!(range[1] - range[0], node_range[1] - node_range[0] - 1);
            assert_eq!(range[1] - range[0], source_range[1] - source_range[0] + 1);
            assert!(
                CANDIDATE_ROAD_EDGE_TRIANGLE_RANGES[edge_index][0]
                    < CANDIDATE_ROAD_EDGE_TRIANGLE_RANGES[edge_index][1]
            );
            match CANDIDATE_ROAD_EDGE_CLASS_IDS[edge_index] {
                1 => assert_eq!(CANDIDATE_ROAD_EDGE_WIDTHS_M[edge_index], 4.0),
                2 | 4 => assert_eq!(CANDIDATE_ROAD_EDGE_WIDTHS_M[edge_index], 5.0),
                3 => assert_eq!(CANDIDATE_ROAD_EDGE_WIDTHS_M[edge_index], 6.0),
                5 => assert_eq!(CANDIDATE_ROAD_EDGE_WIDTHS_M[edge_index], 1.6),
                _ => assert_eq!(CANDIDATE_ROAD_EDGE_WIDTHS_M[edge_index], 5.0),
            }
        }
        for (transition_index, pair) in CANDIDATE_ROAD_WIDTH_TRANSITION_EDGE_PAIRS
            .iter()
            .enumerate()
        {
            let first_range = CANDIDATE_ROAD_EDGE_SEGMENT_RANGES[pair[0] as usize];
            let second_range = CANDIDATE_ROAD_EDGE_SEGMENT_RANGES[pair[1] as usize];
            let first_edge_index = pair[0] as usize;
            let second_edge_index = pair[1] as usize;
            let first_segment_count = (first_range[1] - first_range[0]) as usize;
            let second_segment_count = (second_range[1] - second_range[0]) as usize;
            assert!(first_segment_count > 0);
            assert!(second_segment_count > 0);
            let first_segment = candidate_segment(first_edge_index, 0);
            let last_first_segment = candidate_segment(first_edge_index, first_segment_count - 1);
            let endpoints = [
                (first_segment[0], first_segment[1], first_segment[4]),
                (
                    last_first_segment[2],
                    last_first_segment[3],
                    last_first_segment[5],
                ),
            ];
            let mut connected = false;
            for segment_offset in 0..second_segment_count {
                let segment = candidate_segment(second_edge_index, segment_offset);
                for (x, z, width) in [
                    (segment[0], segment[1], segment[4]),
                    (segment[2], segment[3], segment[5]),
                ] {
                    if endpoints.iter().any(|(other_x, other_z, other_width)| {
                        (x - *other_x).hypot(z - *other_z) <= 0.002
                            && (width - *other_width).abs() <= 0.002
                            && (width - CANDIDATE_ROAD_WIDTH_TRANSITION_WIDTHS_M[transition_index])
                                .abs()
                                <= 0.002
                    }) {
                        connected = true;
                    }
                }
            }
            assert!(connected);
        }
    }

    fn candidate_edge_endpoint_metadata(edge_index: usize) -> [(u32, f32, [f32; 2]); 2] {
        let node_range = CANDIDATE_ROAD_EDGE_NODE_RANGES[edge_index];
        let start_index = node_range[0] as usize;
        let end_index = node_range[1] as usize - 1;
        let width_range = CANDIDATE_ROAD_EDGE_WIDTH_SAMPLE_RANGES[edge_index];
        let start_width_index = width_range[0] as usize;
        let end_width_index = width_range[1] as usize - 1;
        let start_node_index = CANDIDATE_ROAD_EDGE_NODE_INDICES[start_index] as usize;
        let start_neighbor_index = CANDIDATE_ROAD_EDGE_NODE_INDICES[start_index + 1] as usize;
        let end_node_index = CANDIDATE_ROAD_EDGE_NODE_INDICES[end_index] as usize;
        let end_neighbor_index = CANDIDATE_ROAD_EDGE_NODE_INDICES[end_index - 1] as usize;
        let start_position = CANDIDATE_ROAD_NODE_POSITIONS_XZ[start_node_index];
        let start_neighbor = CANDIDATE_ROAD_NODE_POSITIONS_XZ[start_neighbor_index];
        let end_position = CANDIDATE_ROAD_NODE_POSITIONS_XZ[end_node_index];
        let end_neighbor = CANDIDATE_ROAD_NODE_POSITIONS_XZ[end_neighbor_index];
        let start_length =
            (start_neighbor[0] - start_position[0]).hypot(start_neighbor[1] - start_position[1]);
        let end_length =
            (end_neighbor[0] - end_position[0]).hypot(end_neighbor[1] - end_position[1]);
        [
            (
                CANDIDATE_ROAD_EDGE_ENDPOINT_NODE_INDICES[edge_index][0],
                CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M[start_width_index]
                    + CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M[start_width_index],
                [
                    (start_neighbor[0] - start_position[0]) / start_length,
                    (start_neighbor[1] - start_position[1]) / start_length,
                ],
            ),
            (
                CANDIDATE_ROAD_EDGE_ENDPOINT_NODE_INDICES[edge_index][1],
                CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M[end_width_index]
                    + CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M[end_width_index],
                [
                    (end_neighbor[0] - end_position[0]) / end_length,
                    (end_neighbor[1] - end_position[1]) / end_length,
                ],
            ),
        ]
    }

    fn candidate_segment(edge_index: usize, segment_offset: usize) -> [f32; 6] {
        let node_range = CANDIDATE_ROAD_EDGE_NODE_RANGES[edge_index];
        let width_range = CANDIDATE_ROAD_EDGE_WIDTH_SAMPLE_RANGES[edge_index];
        let first_node_index =
            CANDIDATE_ROAD_EDGE_NODE_INDICES[node_range[0] as usize + segment_offset] as usize;
        let second_node_index =
            CANDIDATE_ROAD_EDGE_NODE_INDICES[node_range[0] as usize + segment_offset + 1] as usize;
        let first = CANDIDATE_ROAD_NODE_POSITIONS_XZ[first_node_index];
        let second = CANDIDATE_ROAD_NODE_POSITIONS_XZ[second_node_index];
        let first_width_index = width_range[0] as usize + segment_offset;
        let second_width_index = first_width_index + 1;
        let first_width = CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M[first_width_index]
            + CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M[first_width_index];
        let second_width = CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M[second_width_index]
            + CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M[second_width_index];
        [
            first[0],
            first[1],
            second[0],
            second[1],
            first_width,
            second_width,
        ]
    }

    #[test]
    fn objective_cursor_stays_narrow_and_ordered_across_candidate_roads() {
        let segment = CAMPSITE_ROUTE_SEGMENTS[0];
        let dx = segment[2] - segment[0];
        let dz = segment[3] - segment[1];
        let length = dx.hypot(dz);
        let position = [
            (segment[0] + segment[2]) * 0.5 - dz / length * (ROUTE_TRACKING_RADIUS + 0.2),
            0.0,
            (segment[1] + segment[3]) * 0.5 + dx / length * (ROUTE_TRACKING_RADIUS + 0.2),
        ];
        let mut progress = RouteProgress::default();
        progress.advance(position);
        assert_eq!(progress.to_packed_cursor(), 0);
        progress.advance([segment[2], 0.0, segment[3]]);
        assert!(progress.to_packed_cursor() > 0);
    }
}
