use crate::campsite_route;

pub(crate) fn road_contains(x: f32, z: f32, radius: f32) -> bool {
    if !x.is_finite() || !z.is_finite() || !radius.is_finite() || radius < 0.0 {
        return false;
    }
    if !point_on_road(x, z) {
        return false;
    }
    if radius == 0.0 {
        return true;
    }
    let required_distance_sq = radius * radius;
    let tables = campsite_route::bounds_tables();
    for (index, segment) in campsite_route::CANDIDATE_ROAD_BOUNDARIES.iter().enumerate() {
        let bounds = tables.road_boundaries[index];
        if x + radius < bounds[0]
            || z + radius < bounds[1]
            || x - radius > bounds[2]
            || z - radius > bounds[3]
        {
            continue;
        }
        if distance_to_segment_sq(x, z, *segment) < required_distance_sq {
            return false;
        }
    }
    true
}

pub(crate) fn walkable_contains(x: f32, z: f32, radius: f32) -> bool {
    if !x.is_finite() || !z.is_finite() || !radius.is_finite() || radius < 0.0 {
        return false;
    }
    region_contains(x, z, radius, campsite_route::CANDIDATE_CAFE_FOOTPRINT)
        || region_contains(x, z, radius, campsite_route::CANDIDATE_COURT_FOOTPRINT)
        || road_contains(x, z, radius)
}

pub(crate) fn constrain(
    x: f32,
    z: f32,
    radius: f32,
    previous: [f32; 2],
    max_displacement: f32,
) -> [f32; 2] {
    if walkable_contains(x, z, radius) {
        return [x, z];
    }
    let mut nearest = previous;
    let mut nearest_distance_sq = distance_sq(x, z, previous[0], previous[1]);
    let max_correction_distance_sq = (max_displacement + 0.02).powi(2);
    for edge_index in 0..campsite_route::CANDIDATE_ROAD_EDGE_COUNT {
        if !campsite_route::CANDIDATE_ROAD_EDGE_WALKABLE[edge_index] {
            continue;
        }
        let range = campsite_route::CANDIDATE_ROAD_EDGE_SEGMENT_RANGES[edge_index];
        for segment_index in range[0] as usize..range[1] as usize {
            let segment = candidate_segment(edge_index, segment_index - range[0] as usize);
            if distance_to_bounds_sq(x, z, candidate_bounds(segment)) >= nearest_distance_sq {
                continue;
            }
            let closest = closest_point_in_segment(x, z, segment, radius);
            if !road_contains(closest[0], closest[1], radius)
                || distance_sq(previous[0], previous[1], closest[0], closest[1])
                    > max_correction_distance_sq
            {
                continue;
            }
            let closest_distance_sq = distance_sq(x, z, closest[0], closest[1]);
            if closest_distance_sq < nearest_distance_sq {
                nearest = closest;
                nearest_distance_sq = closest_distance_sq;
            }
        }
    }
    nearest
}

fn candidate_segment(edge_index: usize, segment_offset: usize) -> [f32; 6] {
    let node_range = campsite_route::CANDIDATE_ROAD_EDGE_NODE_RANGES[edge_index];
    let width_range = campsite_route::CANDIDATE_ROAD_EDGE_WIDTH_SAMPLE_RANGES[edge_index];
    let first_node_index = campsite_route::CANDIDATE_ROAD_EDGE_NODE_INDICES
        [node_range[0] as usize + segment_offset] as usize;
    let second_node_index = campsite_route::CANDIDATE_ROAD_EDGE_NODE_INDICES
        [node_range[0] as usize + segment_offset + 1] as usize;
    let first = campsite_route::CANDIDATE_ROAD_NODE_POSITIONS_XZ[first_node_index];
    let second = campsite_route::CANDIDATE_ROAD_NODE_POSITIONS_XZ[second_node_index];
    let first_width_index = width_range[0] as usize + segment_offset;
    let second_width_index = first_width_index + 1;
    let first_width = campsite_route::CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M[first_width_index]
        + campsite_route::CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M[first_width_index];
    let second_width = campsite_route::CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M[second_width_index]
        + campsite_route::CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M[second_width_index];
    [
        first[0],
        first[1],
        second[0],
        second[1],
        first_width,
        second_width,
    ]
}

fn candidate_bounds(segment: [f32; 6]) -> [f32; 4] {
    let half_width = segment[4].max(segment[5]) * 0.5;
    campsite_route::padded_bounds(
        &campsite_route::segment_endpoints([segment[0], segment[1], segment[2], segment[3]]),
        half_width + campsite_route::BOUNDS_SLACK_M,
    )
}

fn point_on_road(x: f32, z: f32) -> bool {
    let tables = campsite_route::bounds_tables();
    for edge_index in 0..campsite_route::CANDIDATE_ROAD_EDGE_COUNT {
        if !campsite_route::CANDIDATE_ROAD_EDGE_WALKABLE[edge_index] {
            continue;
        }
        let range = campsite_route::CANDIDATE_ROAD_EDGE_TRIANGLE_RANGES[edge_index];
        for triangle_index in range[0] as usize..range[1] as usize {
            let triangle = campsite_route::CANDIDATE_ROAD_TRIANGLES[triangle_index];
            let bounds = tables.road_triangles[triangle_index];
            if x < bounds[0] || z < bounds[1] || x > bounds[2] || z > bounds[3] {
                continue;
            }
            if point_in_triangle(x, z, triangle) {
                return true;
            }
        }
    }
    false
}

fn point_in_triangle(x: f32, z: f32, triangle: [f32; 6]) -> bool {
    let first = [triangle[0], triangle[1]];
    let second = [triangle[2], triangle[3]];
    let third = [triangle[4], triangle[5]];
    let point = [x, z];
    let crosses = [
        cross(first, second, point),
        cross(second, third, point),
        cross(third, first, point),
    ];
    let has_negative = crosses.iter().any(|value| *value < -0.0000001);
    let has_positive = crosses.iter().any(|value| *value > 0.0000001);
    !(has_negative && has_positive)
}

fn region_contains(x: f32, z: f32, radius: f32, region: [f32; 6]) -> bool {
    let relative_x = x - region[0];
    let relative_z = z - region[1];
    let local_x = region[4] * relative_x - region[5] * relative_z;
    let local_z = region[5] * relative_x + region[4] * relative_z;
    let half_x = region[2] - radius;
    let half_z = region[3] - radius;
    half_x >= 0.0 && half_z >= 0.0 && local_x.abs() <= half_x && local_z.abs() <= half_z
}

fn closest_point_in_segment(x: f32, z: f32, segment: [f32; 6], radius: f32) -> [f32; 2] {
    let first = [segment[0], segment[1]];
    let second = [segment[2], segment[3]];
    let dx = second[0] - first[0];
    let dz = second[1] - first[1];
    let length = dx.hypot(dz);
    let relative_x = x - first[0];
    let relative_z = z - first[1];
    let fraction = ((relative_x * dx + relative_z * dz) / (length * length)).clamp(0.0, 1.0);
    let width = segment[4] + (segment[5] - segment[4]) * fraction;
    let half_width = (width * 0.5 - radius).max(0.0);
    let direction_x = dx / length;
    let direction_z = dz / length;
    let along = fraction * length;
    let lateral =
        (-relative_x * direction_z + relative_z * direction_x).clamp(-half_width, half_width);
    [
        first[0] + direction_x * along - direction_z * lateral,
        first[1] + direction_z * along + direction_x * lateral,
    ]
}

fn distance_to_bounds_sq(x: f32, z: f32, bounds: [f32; 4]) -> f32 {
    let dx = (bounds[0] - x).max(0.0) + (x - bounds[2]).max(0.0);
    let dz = (bounds[1] - z).max(0.0) + (z - bounds[3]).max(0.0);
    dx * dx + dz * dz
}

fn distance_to_segment_sq(x: f32, z: f32, segment: [f32; 4]) -> f32 {
    let dx = segment[2] - segment[0];
    let dz = segment[3] - segment[1];
    let length_sq = dx * dx + dz * dz;
    let fraction = if length_sq <= f32::EPSILON {
        0.0
    } else {
        (((x - segment[0]) * dx + (z - segment[1]) * dz) / length_sq).clamp(0.0, 1.0)
    };
    let closest_x = segment[0] + dx * fraction;
    let closest_z = segment[1] + dz * fraction;
    distance_sq(x, z, closest_x, closest_z)
}

fn cross(first: [f32; 2], second: [f32; 2], point: [f32; 2]) -> f64 {
    let first_x = f64::from(first[0]);
    let first_z = f64::from(first[1]);
    let second_x = f64::from(second[0]);
    let second_z = f64::from(second[1]);
    let point_x = f64::from(point[0]);
    let point_z = f64::from(point[1]);
    (second_x - first_x) * (point_z - first_z) - (second_z - first_z) * (point_x - first_x)
}

fn distance_sq(first_x: f32, first_z: f32, second_x: f32, second_z: f32) -> f32 {
    let dx = first_x - second_x;
    let dz = first_z - second_z;
    dx * dx + dz * dz
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::collision::PLAYER_RADIUS;

    #[test]
    fn candidate_roads_use_compiled_triangles_and_capsule_clearance() {
        assert!(campsite_route::CANDIDATE_ROAD_EDGE_COUNT > 0);
        assert_eq!(
            campsite_route::CANDIDATE_CAFE_FOOTPRINT_STATUS,
            "design_reference_not_surveyed"
        );
        assert_eq!(
            campsite_route::CANDIDATE_COURT_FOOTPRINT_STATUS,
            "design_reference_not_surveyed"
        );
        assert!(walkable_contains(0.0, 0.0, PLAYER_RADIUS));
        assert!(walkable_contains(
            crate::world::COURT_CENTER[0],
            crate::world::COURT_CENTER[2],
            PLAYER_RADIUS
        ));
        let segment = longest_candidate_segment();
        let midpoint = [
            (segment[0] + segment[2]) * 0.5,
            (segment[1] + segment[3]) * 0.5,
        ];
        assert!(road_contains(midpoint[0], midpoint[1], 0.25));
        assert!(!road_contains(
            midpoint[0],
            midpoint[1],
            segment[4] * 0.5 + 0.25
        ));
    }

    #[test]
    fn candidate_surface_includes_f32_rounded_boundary_probes() {
        assert!(road_contains(139.2247108436828, 1046.409413971686, 0.0));
        assert!(!road_contains(135.76468316136518, 1063.5541403278737, 0.0));
        assert!(!road_contains(131.38332856761255, 1061.2292033558672, 0.0));
        assert!(road_contains(256.2511774577169, 830.2059561531685, 0.0));
    }

    #[test]
    fn candidate_surface_rejects_f32_rounded_outside_boundary_probes() {
        assert!(!road_contains(148.4140167236328, -73.0144271850586, 0.0));
        assert!(!road_contains(148.41566467285156, -73.024200439453125, 0.0));
        assert!(!road_contains(-27.971403121948242, 26.487476348876953, 0.0));
        assert!(!road_contains(0.9045016765594482, -80.33155059814453, 0.0));
        assert!(!road_contains(121.86577606201172, -12.260765075683594, 0.0));
        assert!(!road_contains(121.85637664794922, -12.259259223937988, 0.0));
    }

    #[test]
    fn candidate_surface_matches_partitioned_render_plan_boundary_probes() {
        assert!(!road_contains(61.702449798583984, -3.225297451019287, 0.0));
        assert!(!road_contains(-112.01879119873047, -769.76708984375, 0.0));
        assert!(road_contains(423.4473571777344, 112.97919464111328, 0.0));
        assert!(road_contains(474.215576171875, 112.6022186279297, 0.0));
        assert!(!road_contains(291.887451171875, 92.66327667236328, 0.0));
        assert!(!road_contains(556.9710083007812, 458.13092041015625, 0.0));
    }

    #[test]
    fn candidate_road_graph_ranges_reference_compiled_nodes() {
        assert!(campsite_route::CANDIDATE_ROAD_NODE_COUNT > 0);
        for (edge_index, node_range) in campsite_route::CANDIDATE_ROAD_EDGE_NODE_RANGES
            .iter()
            .enumerate()
        {
            let start = node_range[0] as usize;
            let end = node_range[1] as usize;
            assert!(start < end);
            assert!(end <= campsite_route::CANDIDATE_ROAD_EDGE_NODE_INDICES.len());
            let width_range = campsite_route::CANDIDATE_ROAD_EDGE_WIDTH_SAMPLE_RANGES[edge_index];
            assert_eq!((width_range[1] - width_range[0]) as usize, end - start);
            assert!(
                (width_range[1] as usize)
                    <= campsite_route::CANDIDATE_ROAD_WIDTH_SAMPLES_LEFT_M.len()
            );
            assert!(
                (width_range[1] as usize)
                    <= campsite_route::CANDIDATE_ROAD_WIDTH_SAMPLES_RIGHT_M.len()
            );
            let endpoints = campsite_route::CANDIDATE_ROAD_EDGE_ENDPOINT_NODE_INDICES[edge_index];
            assert_eq!(
                campsite_route::CANDIDATE_ROAD_EDGE_NODE_INDICES[start],
                endpoints[0]
            );
            assert_eq!(
                campsite_route::CANDIDATE_ROAD_EDGE_NODE_INDICES[end - 1],
                endpoints[1]
            );
            for node_index in &campsite_route::CANDIDATE_ROAD_EDGE_NODE_INDICES[start..end] {
                assert!((*node_index as usize) < campsite_route::CANDIDATE_ROAD_NODE_COUNT);
            }
            if !campsite_route::CANDIDATE_ROAD_EDGE_WALKABLE[edge_index] {
                assert_eq!(
                    campsite_route::CANDIDATE_ROAD_EDGE_SEGMENT_RANGES[edge_index][0],
                    campsite_route::CANDIDATE_ROAD_EDGE_SEGMENT_RANGES[edge_index][1]
                );
                assert_eq!(
                    campsite_route::CANDIDATE_ROAD_EDGE_TRIANGLE_RANGES[edge_index][0],
                    campsite_route::CANDIDATE_ROAD_EDGE_TRIANGLE_RANGES[edge_index][1]
                );
            }

            let junction_range = campsite_route::CANDIDATE_ROAD_EDGE_JUNCTION_RANGES[edge_index];
            let junction_start = junction_range[0] as usize;
            let junction_end = junction_range[1] as usize;
            assert!(junction_start <= junction_end);
            assert!(
                junction_end <= campsite_route::CANDIDATE_ROAD_EDGE_JUNCTION_NODE_INDICES.len()
            );
            for node_index in &campsite_route::CANDIDATE_ROAD_EDGE_JUNCTION_NODE_INDICES
                [junction_start..junction_end]
            {
                assert_eq!(
                    campsite_route::CANDIDATE_ROAD_NODE_KIND_IDS[*node_index as usize],
                    3
                );
            }
        }
        for node_index in campsite_route::CANDIDATE_ROAD_JUNCTION_NODE_INDICES.iter() {
            assert_eq!(
                campsite_route::CANDIDATE_ROAD_NODE_KIND_IDS[*node_index as usize],
                3
            );
            assert!(campsite_route::CANDIDATE_ROAD_NODE_DEGREES[*node_index as usize] >= 3);
        }
    }

    #[test]
    fn candidate_correction_preserves_the_previous_valid_surface() {
        let segment = longest_candidate_segment();
        let previous = [
            (segment[0] + segment[2]) * 0.5,
            (segment[1] + segment[3]) * 0.5,
        ];
        let remote = last_candidate_segment();
        let remote_dx = remote[2] - remote[0];
        let remote_dz = remote[3] - remote[1];
        let remote_length = remote_dx.hypot(remote_dz);
        let outside = [
            (remote[0] + remote[2]) * 0.5 - remote_dz / remote_length * (remote[4] + 1.0),
            (remote[1] + remote[3]) * 0.5 + remote_dx / remote_length * (remote[4] + 1.0),
        ];
        let moved = constrain(outside[0], outside[1], PLAYER_RADIUS, previous, 0.1);
        assert_eq!(moved, previous);
        assert!(walkable_contains(moved[0], moved[1], PLAYER_RADIUS));
    }

    fn longest_candidate_segment() -> [f32; 6] {
        let mut longest = None;
        let mut longest_length = 0.0;
        for edge_index in 0..campsite_route::CANDIDATE_ROAD_EDGE_COUNT {
            if !campsite_route::CANDIDATE_ROAD_EDGE_WALKABLE[edge_index] {
                continue;
            }
            let range = campsite_route::CANDIDATE_ROAD_EDGE_SEGMENT_RANGES[edge_index];
            for segment_index in range[0] as usize..range[1] as usize {
                let segment = candidate_segment(edge_index, segment_index - range[0] as usize);
                let length = (segment[2] - segment[0]).hypot(segment[3] - segment[1]);
                if length > longest_length {
                    longest = Some(segment);
                    longest_length = length;
                }
            }
        }
        longest.unwrap()
    }

    fn last_candidate_segment() -> [f32; 6] {
        for edge_index in (0..campsite_route::CANDIDATE_ROAD_EDGE_COUNT).rev() {
            if !campsite_route::CANDIDATE_ROAD_EDGE_WALKABLE[edge_index] {
                continue;
            }
            let range = campsite_route::CANDIDATE_ROAD_EDGE_SEGMENT_RANGES[edge_index];
            if range[0] < range[1] {
                return candidate_segment(edge_index, (range[1] - range[0] - 1) as usize);
            }
        }
        panic!("candidate road graph has no walkable segments");
    }
}
