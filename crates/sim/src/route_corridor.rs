use crate::campsite_route::{bounds_tables, CAMPSITE_ROUTE_HALF_WIDTH_M, CAMPSITE_ROUTE_SEGMENTS};

const END_TOLERANCE_M: f32 = 0.01;
const JOINT_REACH_M: f32 = 3.0;
const MIN_JOINT_TURN: f32 = 1e-3;
const MIN_JOINT_OPENING: f32 = 0.05;
const MIN_BISECTOR_LENGTH: f32 = 0.05;

pub(crate) fn any_contains(point: [f32; 2], radius: f32, last: usize) -> bool {
    let tables = bounds_tables();
    let on_segment =
        tables
            .route_segments
            .iter()
            .enumerate()
            .take(last + 1)
            .any(|(index, bounds)| {
                point[0] >= bounds[0]
                    && point[1] >= bounds[1]
                    && point[0] <= bounds[2]
                    && point[1] <= bounds[3]
                    && contains(index, point, radius)
            });
    on_segment || (0..last).any(|index| joint_contains(index, point, radius))
}

pub(crate) fn contains(index: usize, point: [f32; 2], radius: f32) -> bool {
    let half_width = CAMPSITE_ROUTE_HALF_WIDTH_M - radius;
    let Some(segment) = CAMPSITE_ROUTE_SEGMENTS.get(index) else {
        return false;
    };
    if half_width < 0.0 {
        return false;
    }
    let dx = segment[2] - segment[0];
    let dz = segment[3] - segment[1];
    let length_sq = dx * dx + dz * dz;
    let length = length_sq.sqrt();
    let relative_x = point[0] - segment[0];
    let relative_z = point[1] - segment[1];
    let along = (relative_x * dx + relative_z * dz) / length;
    if !(-END_TOLERANCE_M..=length + END_TOLERANCE_M).contains(&along) {
        return false;
    }
    let cross = dx * relative_z - dz * relative_x;
    cross * cross <= half_width * half_width * length_sq
}

pub(crate) fn slide_targets(from: [f32; 2], to: [f32; 2], current: usize) -> [Option<[f32; 2]>; 2] {
    let own = CAMPSITE_ROUTE_SEGMENTS
        .get(current)
        .map(|segment| project_onto(from, to, tangent(*segment)));
    [
        own,
        joint_direction(from, current).map(|direction| project_onto(from, to, direction)),
    ]
}

pub(crate) fn nearest_through(point: [f32; 2], radius: f32, last: usize) -> [f32; 2] {
    let tables = bounds_tables();
    let mut nearest = closest(0, point, radius);
    let mut nearest_distance_sq = distance_sq(point, nearest);
    for (index, bounds) in tables.route_segments.iter().enumerate().take(last + 1) {
        if distance_to_bounds_sq(point[0], point[1], *bounds) >= nearest_distance_sq {
            continue;
        }
        let candidate = closest(index, point, radius);
        let candidate_distance_sq = distance_sq(point, candidate);
        if candidate_distance_sq < nearest_distance_sq {
            nearest = candidate;
            nearest_distance_sq = candidate_distance_sq;
        }
    }
    nearest
}

pub(crate) fn closest(index: usize, point: [f32; 2], radius: f32) -> [f32; 2] {
    let half_width = (CAMPSITE_ROUTE_HALF_WIDTH_M - radius).max(0.0);
    let segment = CAMPSITE_ROUTE_SEGMENTS[index];
    let first = [segment[0], segment[1]];
    let second = [segment[2], segment[3]];
    let dx = second[0] - first[0];
    let dz = second[1] - first[1];
    let length = dx.hypot(dz);
    let direction_x = dx / length;
    let direction_z = dz / length;
    let relative_x = point[0] - first[0];
    let relative_z = point[1] - first[1];
    let along = (relative_x * direction_x + relative_z * direction_z).clamp(0.0, length);
    let lateral =
        (-relative_x * direction_z + relative_z * direction_x).clamp(-half_width, half_width);
    [
        first[0] + direction_x * along - direction_z * lateral,
        first[1] + direction_z * along + direction_x * lateral,
    ]
}

pub(crate) fn distance_to_bounds_sq(x: f32, z: f32, bounds: [f32; 4]) -> f32 {
    let dx = (bounds[0] - x).max(0.0) + (x - bounds[2]).max(0.0);
    let dz = (bounds[1] - z).max(0.0) + (z - bounds[3]).max(0.0);
    dx * dx + dz * dz
}

fn joint_contains(index: usize, point: [f32; 2], radius: f32) -> bool {
    joint_quad(index, radius).is_some_and(|quad| convex_contains(quad, point))
}

fn joint_quad(index: usize, radius: f32) -> Option<[[f32; 2]; 4]> {
    let half_width = CAMPSITE_ROUTE_HALF_WIDTH_M - radius;
    let first = *CAMPSITE_ROUTE_SEGMENTS.get(index)?;
    let second = *CAMPSITE_ROUTE_SEGMENTS.get(index + 1)?;
    let first_direction = tangent(first);
    let second_direction = tangent(second);
    let turn = cross(first_direction, second_direction);
    if half_width < 0.0 || turn.abs() < MIN_JOINT_TURN {
        return None;
    }
    let side = -turn.signum();
    let first_normal = scaled(left_normal(first_direction), side);
    let second_normal = scaled(left_normal(second_direction), side);
    let opening = 1.0 + dot(first_normal, second_normal);
    if opening < MIN_JOINT_OPENING {
        return None;
    }
    let joint = [first[2], first[3]];
    let miter = scaled(
        [
            first_normal[0] + second_normal[0],
            first_normal[1] + second_normal[1],
        ],
        half_width / opening,
    );
    Some([
        joint,
        offset(joint, first_normal, half_width),
        [joint[0] + miter[0], joint[1] + miter[1]],
        offset(joint, second_normal, half_width),
    ])
}

fn convex_contains(polygon: [[f32; 2]; 4], point: [f32; 2]) -> bool {
    let crosses: [f32; 4] = std::array::from_fn(|index| {
        let start = polygon[index];
        let end = polygon[(index + 1) % 4];
        (end[0] - start[0]) * (point[1] - start[1]) - (end[1] - start[1]) * (point[0] - start[0])
    });
    crosses.iter().all(|cross| *cross >= 0.0) || crosses.iter().all(|cross| *cross <= 0.0)
}

fn joint_direction(point: [f32; 2], current: usize) -> Option<[f32; 2]> {
    let segment = *CAMPSITE_ROUTE_SEGMENTS.get(current)?;
    let own = tangent(segment);
    let reach_sq = JOINT_REACH_M * JOINT_REACH_M;
    let ahead = CAMPSITE_ROUTE_SEGMENTS
        .get(current + 1)
        .filter(|_| distance_sq(point, [segment[2], segment[3]]) <= reach_sq)
        .and_then(|next| bisector(own, tangent(*next)));
    let behind = current
        .checked_sub(1)
        .and_then(|previous| CAMPSITE_ROUTE_SEGMENTS.get(previous))
        .filter(|_| distance_sq(point, [segment[0], segment[1]]) <= reach_sq)
        .and_then(|previous| bisector(tangent(*previous), own));
    ahead.or(behind)
}

fn project_onto(from: [f32; 2], to: [f32; 2], direction: [f32; 2]) -> [f32; 2] {
    let along = (to[0] - from[0]) * direction[0] + (to[1] - from[1]) * direction[1];
    [
        from[0] + direction[0] * along,
        from[1] + direction[1] * along,
    ]
}

fn tangent(segment: [f32; 4]) -> [f32; 2] {
    let dx = segment[2] - segment[0];
    let dz = segment[3] - segment[1];
    let length = dx.hypot(dz);
    [dx / length, dz / length]
}

fn bisector(first: [f32; 2], second: [f32; 2]) -> Option<[f32; 2]> {
    let sum = [first[0] + second[0], first[1] + second[1]];
    let length = sum[0].hypot(sum[1]);
    (length > MIN_BISECTOR_LENGTH).then(|| [sum[0] / length, sum[1] / length])
}

fn left_normal(direction: [f32; 2]) -> [f32; 2] {
    [-direction[1], direction[0]]
}

fn cross(first: [f32; 2], second: [f32; 2]) -> f32 {
    first[0] * second[1] - first[1] * second[0]
}

fn dot(first: [f32; 2], second: [f32; 2]) -> f32 {
    first[0] * second[0] + first[1] * second[1]
}

fn scaled(vector: [f32; 2], factor: f32) -> [f32; 2] {
    [vector[0] * factor, vector[1] * factor]
}

fn offset(origin: [f32; 2], direction: [f32; 2], distance: f32) -> [f32; 2] {
    [
        origin[0] + direction[0] * distance,
        origin[1] + direction[1] * distance,
    ]
}

fn distance_sq(first: [f32; 2], second: [f32; 2]) -> f32 {
    let dx = first[0] - second[0];
    let dz = first[1] - second[1];
    dx * dx + dz * dz
}
