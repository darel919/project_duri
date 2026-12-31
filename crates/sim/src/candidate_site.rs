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
    for (index, segment) in campsite_route::CANDIDATE_ROAD_BOUNDARIES
        .iter()
        .enumerate()
    {
        let bounds = campsite_route::CANDIDATE_ROAD_BOUNDARY_BOUNDS[index];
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
    for (index, segment) in campsite_route::CANDIDATE_ROAD_SEGMENTS
        .iter()
        .enumerate()
    {
        let bounds = campsite_route::CANDIDATE_ROAD_SEGMENT_BOUNDS[index];
        if distance_to_bounds_sq(x, z, bounds) >= nearest_distance_sq {
            continue;
        }
        let closest = closest_point_in_segment(x, z, *segment, radius);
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
    nearest
}

fn point_on_road(x: f32, z: f32) -> bool {
    for (index, triangle) in campsite_route::CANDIDATE_ROAD_TRIANGLES
        .iter()
        .enumerate()
    {
        let bounds = campsite_route::CANDIDATE_ROAD_TRIANGLE_BOUNDS[index];
        if x < bounds[0] || z < bounds[1] || x > bounds[2] || z > bounds[3] {
            continue;
        }
        if point_in_triangle(x, z, *triangle) {
            return true;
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
    let has_negative = crosses.iter().any(|value| *value < -0.00001);
    let has_positive = crosses.iter().any(|value| *value > 0.00001);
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
    let lateral = (-relative_x * direction_z + relative_z * direction_x).clamp(-half_width, half_width);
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

fn cross(first: [f32; 2], second: [f32; 2], point: [f32; 2]) -> f32 {
    (second[0] - first[0]) * (point[1] - first[1])
        - (second[1] - first[1]) * (point[0] - first[0])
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
        let segment = campsite_route::CANDIDATE_ROAD_SEGMENTS
            .iter()
            .max_by(|first, second| {
                let first_length = (first[2] - first[0]).hypot(first[3] - first[1]);
                let second_length = (second[2] - second[0]).hypot(second[3] - second[1]);
                first_length.total_cmp(&second_length)
            })
            .unwrap();
        let midpoint = [(segment[0] + segment[2]) * 0.5, (segment[1] + segment[3]) * 0.5];
        assert!(road_contains(midpoint[0], midpoint[1], 0.25));
        assert!(!road_contains(midpoint[0], midpoint[1], segment[4] * 0.5 + 0.25));
    }

    #[test]
    fn candidate_correction_preserves_the_previous_valid_surface() {
        let segment = campsite_route::CANDIDATE_ROAD_SEGMENTS
            .iter()
            .max_by(|first, second| {
                let first_length = (first[2] - first[0]).hypot(first[3] - first[1]);
                let second_length = (second[2] - second[0]).hypot(second[3] - second[1]);
                first_length.total_cmp(&second_length)
            })
            .unwrap();
        let previous = [(segment[0] + segment[2]) * 0.5, (segment[1] + segment[3]) * 0.5];
        let remote = campsite_route::CANDIDATE_ROAD_SEGMENTS.last().unwrap();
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
}
