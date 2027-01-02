use crate::campsite_route::RouteProgress;
use crate::{collision, route_corridor};

const SNAP_INSET_M: f32 = 0.01;

pub const GROUND_HEIGHT: f32 = 0.0;
pub const CAMERA_GROUND_CLEARANCE: f32 = 0.35;

pub const ORIGIN_LAT: f64 = 1.251290;
pub const ORIGIN_LON: f64 = 101.203248;
pub const M_PER_DEG_LAT: f64 = 110574.8053;
pub const M_PER_DEG_LON: f64 = 111293.1227;

pub const SPAWN_POS: [f32; 3] = [0.0, 0.0, 0.0];
pub const RESPAWN_POS: [f32; 3] = [0.0, 0.0, 0.0];
pub const SPAWN_YAW: f32 = -1.1443;
pub const CAFE_COUNTER: [f32; 3] = [-2.0, 0.0, -1.0];
pub const CAFE_MAP_PIN: [f32; 3] = [-8.5, 0.0, -27.4];
pub const COURT_CENTER: [f32; 3] = [127.2, 0.0, -57.8];
pub const COURT_YAW: f32 = 0.0;
pub const COURT_GATE_CENTER: [f32; 3] = [110.2, 0.0, -50.075157];
pub const COURT_ENTRY: [f32; 3] = [111.2925, 0.0, -50.57159];
pub const BOSS_BELL: [f32; 3] = [108.83438, 0.0, -49.454613];
pub const CAFE_SHELL_CENTER: [f32; 3] = [-8.5, 0.0, -27.4];
const MODELED_HOOP_BACKBOARD_OFFSET_X: f32 = 13.0;
const MODELED_HOOP_RIM_OFFSET_X: f32 = 0.38;
const MODELED_HOOP_RIM_HEIGHT: f32 = 3.05;

pub(crate) fn modeled_far_hoop_rim(court_center: [f32; 3]) -> [f32; 3] {
    [
        court_center[0] + MODELED_HOOP_BACKBOARD_OFFSET_X + MODELED_HOOP_RIM_OFFSET_X,
        court_center[1] + MODELED_HOOP_RIM_HEIGHT,
        court_center[2],
    ]
}

pub(crate) fn modeled_far_hoop_away_yaw(court_center: [f32; 3]) -> f32 {
    let gate: [f32; 3] = std::array::from_fn(|axis| {
        court_center[axis] + COURT_GATE_CENTER[axis] - COURT_CENTER[axis]
    });
    let perch = modeled_far_hoop_rim(court_center);
    (perch[0] - gate[0]).atan2(perch[2] - gate[2])
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Aabb {
    pub min: [f32; 3],
    pub max: [f32; 3],
    pub blocks_cam: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Obb2d {
    pub cx: f32,
    pub cz: f32,
    pub hx: f32,
    pub hz: f32,
    pub cos_y: f32,
    pub sin_y: f32,
    pub y_min: f32,
    pub y_max: f32,
    pub blocks_cam: bool,
}

pub const CAFE_YAW: f32 = SPAWN_YAW;
pub const CAFE_SAFE_ZONE: Obb2d = Obb2d {
    cx: 0.0,
    cz: 0.0,
    hx: 3.25,
    hz: 8.0,
    cos_y: 0.41368353,
    sin_y: -0.9104208,
    y_min: -0.5,
    y_max: 3.1,
    blocks_cam: false,
};

pub const CAFE_ROOF_EAVE: Obb2d = Obb2d {
    y_min: 3.1,
    y_max: 4.9,
    blocks_cam: true,
    ..CAFE_SAFE_ZONE
};

pub const CAFE_SHELL: Obb2d = Obb2d {
    cx: CAFE_SHELL_CENTER[0],
    cz: CAFE_SHELL_CENTER[2],
    hx: 6.0,
    hz: 4.0,
    cos_y: 0.41368353,
    sin_y: -0.9104208,
    y_min: 0.0,
    y_max: 3.4,
    blocks_cam: true,
};

pub const COURT_GATE: Obb2d = Obb2d {
    cx: COURT_GATE_CENTER[0],
    cz: COURT_GATE_CENTER[2],
    hx: 1.8,
    hz: 0.15,
    cos_y: 0.0,
    sin_y: 1.0,
    y_min: 0.0,
    y_max: 3.0,
    blocks_cam: false,
};

pub const COURT_FENCES: [Obb2d; 5] = [
    Obb2d {
        cx: 127.2,
        cz: -68.8,
        hx: 17.0,
        hz: 0.15,
        cos_y: 1.0,
        sin_y: 0.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
    Obb2d {
        cx: 144.2,
        cz: -57.8,
        hx: 11.0,
        hz: 0.15,
        cos_y: 0.0,
        sin_y: 1.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
    Obb2d {
        cx: 127.2,
        cz: -46.8,
        hx: 17.0,
        hz: 0.15,
        cos_y: 1.0,
        sin_y: 0.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
    Obb2d {
        cx: 110.2,
        cz: -60.337578,
        hx: 8.462421,
        hz: 0.15,
        cos_y: 0.0,
        sin_y: 1.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
    Obb2d {
        cx: 110.2,
        cz: -47.53758,
        hx: 0.737579,
        hz: 0.15,
        cos_y: 0.0,
        sin_y: 1.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
];

pub const CORRIDOR_BOUNDARIES: [Obb2d; 4] = [
    Obb2d {
        cx: 65.0,
        cz: -89.5,
        hx: 95.0,
        hz: 0.5,
        cos_y: 1.0,
        sin_y: 0.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
    Obb2d {
        cx: 65.0,
        cz: 29.5,
        hx: 95.0,
        hz: 0.5,
        cos_y: 1.0,
        sin_y: 0.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
    Obb2d {
        cx: -29.5,
        cz: -30.0,
        hx: 60.0,
        hz: 0.5,
        cos_y: 0.0,
        sin_y: 1.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
    Obb2d {
        cx: 159.5,
        cz: -30.0,
        hx: 60.0,
        hz: 0.5,
        cos_y: 0.0,
        sin_y: 1.0,
        y_min: 0.0,
        y_max: 3.2,
        blocks_cam: false,
    },
];

pub const WORLD_SOLIDS: [Obb2d; 10] = [
    CAFE_SHELL,
    COURT_FENCES[0],
    COURT_FENCES[1],
    COURT_FENCES[2],
    COURT_FENCES[3],
    COURT_FENCES[4],
    CORRIDOR_BOUNDARIES[0],
    CORRIDOR_BOUNDARIES[1],
    CORRIDOR_BOUNDARIES[2],
    CORRIDOR_BOUNDARIES[3],
];

const CAFE_SOLID: Obb2d = Obb2d {
    cx: -3.4,
    cz: -8.0,
    hx: 3.6,
    hz: 7.0,
    y_min: 0.0,
    y_max: 4.8,
    blocks_cam: true,
    ..CAFE_SAFE_ZONE
};
const BUNGALOW: Obb2d = Obb2d {
    cx: 27.0,
    cz: -28.0,
    hx: 5.0,
    hz: 4.4,
    cos_y: 0.940,
    sin_y: -0.341,
    y_min: 0.0,
    y_max: 3.4,
    blocks_cam: true,
};
const SOLIDS: [Obb2d; 13] = [
    CAFE_SOLID,
    CAFE_ROOF_EAVE,
    BUNGALOW,
    Obb2d {
        cx: 42.0,
        cz: -7.0,
        ..BUNGALOW
    },
    Obb2d {
        cx: 56.0,
        cz: -35.0,
        ..BUNGALOW
    },
    Obb2d {
        cx: 72.0,
        cz: -18.0,
        ..BUNGALOW
    },
    Obb2d {
        cx: 87.0,
        cz: -54.0,
        ..BUNGALOW
    },
    Obb2d {
        cx: 101.0,
        cz: -32.0,
        ..BUNGALOW
    },
    COURT_FENCES[0],
    COURT_FENCES[1],
    COURT_FENCES[2],
    COURT_FENCES[3],
    COURT_FENCES[4],
];

pub const BOUNTY_BINS: [[f32; 3]; 3] =
    [[27.0, 0.0, -15.0], [71.0, 0.0, -32.0], [108.0, 0.0, -41.0]];

const PROPS: [Aabb; 4] = [
    Aabb {
        min: [3.0, 0.0, 1.4],
        max: [4.4, 0.22, 2.4],
        blocks_cam: false,
    },
    Aabb {
        min: [26.5, 0.0, -15.5],
        max: [27.5, 0.95, -14.5],
        blocks_cam: false,
    },
    Aabb {
        min: [70.5, 0.0, -32.5],
        max: [71.5, 0.95, -31.5],
        blocks_cam: false,
    },
    Aabb {
        min: [107.5, 0.0, -41.5],
        max: [108.5, 0.95, -40.5],
        blocks_cam: false,
    },
];

pub fn is_safe(position: [f32; 3]) -> bool {
    collision::point_in_obb2d(position, &CAFE_SAFE_ZONE)
}

pub fn is_in_court(position: [f32; 3]) -> bool {
    court_contains(position, COURT_CENTER, COURT_YAW)
}

fn court_contains(position: [f32; 3], center: [f32; 3], yaw: f32) -> bool {
    if !position.iter().all(|value| value.is_finite()) {
        return false;
    }
    let dx = position[0] - center[0];
    let dz = position[2] - center[2];
    let (sin_y, cos_y) = yaw.sin_cos();
    let local_x = cos_y * dx - sin_y * dz;
    let local_z = sin_y * dx + cos_y * dz;
    local_x.abs() <= 17.0 && local_z.abs() <= 11.0
}

pub fn safe_distance(position: [f32; 3]) -> f32 {
    let trigger = CAFE_SAFE_ZONE;
    let x = position[0] - trigger.cx;
    let z = position[2] - trigger.cz;
    let local_x = trigger.cos_y * x - trigger.sin_y * z;
    let local_z = trigger.sin_y * x + trigger.cos_y * z;
    (local_x.abs() - trigger.hx)
        .max(0.0)
        .hypot((local_z.abs() - trigger.hz).max(0.0))
}

pub fn vault_distance(position: [f32; 3], _sealed: bool) -> Option<f32> {
    PROPS
        .iter()
        .map(|prop| {
            let dx = (position[0] - position[0].clamp(prop.min[0], prop.max[0])).abs();
            let dz = (position[2] - position[2].clamp(prop.min[2], prop.max[2])).abs();
            dx.hypot(dz)
        })
        .min_by(f32::total_cmp)
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) enum GroundRule {
    Legacy,
    CandidateSite,
    CampWalkway(RouteProgress),
}

pub fn move_player(position: [f32; 3], delta: [f32; 3], court_closed: bool) -> ([f32; 3], bool) {
    move_player_with_rule(position, delta, court_closed, GroundRule::Legacy)
}

pub(crate) fn move_player_with_rule(
    position: [f32; 3],
    delta: [f32; 3],
    court_closed: bool,
    rule: GroundRule,
) -> ([f32; 3], bool) {
    let moved = move_actor(
        position,
        delta,
        collision::PLAYER_RADIUS,
        collision::PLAYER_HEIGHT,
        court_closed,
        rule,
    );
    let requested_y = position[1] + delta[1];
    let grounded =
        delta[1] <= 0.0 && (moved[1] <= GROUND_HEIGHT + 0.0001 || moved[1] > requested_y + 0.0001);
    (moved, grounded)
}

pub fn move_monkey(position: [f32; 3], target: [f32; 3], sealed: bool) -> [f32; 3] {
    move_actor(
        position,
        [target[0] - position[0], -0.10, target[2] - position[2]],
        0.42,
        1.15,
        sealed,
        GroundRule::Legacy,
    )
}

fn move_actor(
    position: [f32; 3],
    delta: [f32; 3],
    radius: f32,
    height: f32,
    court_closed: bool,
    rule: GroundRule,
) -> [f32; 3] {
    let mut moved =
        collision::move_capsule(position, delta, delta[1], radius, height, &PROPS, &SOLIDS);
    if court_closed {
        moved = collision::move_capsule(
            moved,
            [0.0; 3],
            delta[1],
            radius,
            height,
            &[],
            &[COURT_GATE],
        );
    }
    let [x, z] = match rule {
        GroundRule::Legacy => constrain_to_ground_footprint(moved[0], moved[2], radius),
        GroundRule::CandidateSite => crate::candidate_site::constrain(
            moved[0],
            moved[2],
            radius,
            [position[0], position[2]],
            delta[0].hypot(delta[2]),
        ),
        GroundRule::CampWalkway(progress) => constrain_to_camp_walkway(
            [position[0], position[2]],
            [moved[0], moved[2]],
            radius,
            progress,
        ),
    };
    [x, moved[1].max(GROUND_HEIGHT), z]
}

fn constrain_to_ground_footprint(x: f32, z: f32, radius: f32) -> [f32; 2] {
    let last_segment = crate::campsite_route::TOTAL_ROUTE_SEGMENT_COUNT - 1;
    if within_legacy_footprint(x, z, radius)
        || route_corridor::any_contains([x, z], radius, last_segment)
    {
        return [x, z];
    }

    let mut nearest = [
        x.clamp(-30.0 + radius, 160.0 - radius),
        z.clamp(-90.0 + radius, 30.0 - radius),
    ];
    let mut nearest_distance_sq = horizontal_distance_sq(x, z, nearest[0], nearest[1]);
    let tables = crate::campsite_route::bounds_tables();

    for (index, bounds) in tables.route_segments.iter().enumerate() {
        if route_corridor::distance_to_bounds_sq(x, z, *bounds) >= nearest_distance_sq {
            continue;
        }
        let closest = route_corridor::closest(index, [x, z], radius);
        let distance_sq = horizontal_distance_sq(x, z, closest[0], closest[1]);
        if distance_sq < nearest_distance_sq {
            nearest = closest;
            nearest_distance_sq = distance_sq;
        }
    }
    nearest
}

fn constrain_to_camp_walkway(
    from: [f32; 2],
    to: [f32; 2],
    radius: f32,
    progress: RouteProgress,
) -> [f32; 2] {
    let last_segment = progress.walkable_segment_limit();
    if walkway_contains(to, radius, last_segment) {
        return to;
    }
    let [own, joint] = route_corridor::slide_targets(from, to, progress.segment_index());
    if let Some(joint_target) = joint {
        return nearest_walkway_point(joint_target, radius, last_segment);
    }
    let blocked_target = own.unwrap_or(to);
    if walkway_contains(blocked_target, radius, last_segment) {
        return blocked_target;
    }
    nearest_walkway_point(blocked_target, radius, last_segment)
}

fn walkway_contains(point: [f32; 2], radius: f32, last_segment: usize) -> bool {
    collision::obb2d_contains_xz(point, &CAFE_SAFE_ZONE)
        || route_corridor::any_contains(point, radius, last_segment)
}

fn nearest_walkway_point(point: [f32; 2], radius: f32, last_segment: usize) -> [f32; 2] {
    let corridor = route_corridor::nearest_through(point, radius + SNAP_INSET_M, last_segment);
    let zone = collision::obb2d_nearest_xz(point, &CAFE_SAFE_ZONE, SNAP_INSET_M);
    if horizontal_distance_sq(point[0], point[1], corridor[0], corridor[1])
        <= horizontal_distance_sq(point[0], point[1], zone[0], zone[1])
    {
        corridor
    } else {
        zone
    }
}

fn within_legacy_footprint(x: f32, z: f32, radius: f32) -> bool {
    x >= -30.0 + radius && x <= 160.0 - radius && z >= -90.0 + radius && z <= 30.0 - radius
}

fn horizontal_distance_sq(first_x: f32, first_z: f32, second_x: f32, second_z: f32) -> f32 {
    let dx = first_x - second_x;
    let dz = first_z - second_z;
    dx * dx + dz * dz
}

pub fn camera_hit(
    origin: [f32; 3],
    unit_dir: [f32; 3],
    desired: f32,
    _sealed: bool,
) -> Option<f32> {
    collision::camera_hit(origin, unit_dir, desired, &PROPS, &SOLIDS)
        .into_iter()
        .chain(ground_camera_hit(origin, unit_dir, desired))
        .min_by(f32::total_cmp)
}

fn ground_camera_hit(origin: [f32; 3], direction: [f32; 3], max_t: f32) -> Option<f32> {
    if !origin[1].is_finite()
        || !direction[1].is_finite()
        || !max_t.is_finite()
        || max_t < 0.0
        || direction[1] >= 0.0
    {
        return None;
    }
    let distance = (GROUND_HEIGHT + CAMERA_GROUND_CLEARANCE - origin[1]) / direction[1];
    (distance.is_finite() && distance >= 0.0 && distance <= max_t).then_some(distance)
}

pub fn gate_transform(sealed: bool) -> [f32; 8] {
    let [x, y, z] = COURT_GATE_CENTER;
    let offset = if sealed { 0.0 } else { -3.6 };
    [
        x + offset,
        y,
        z,
        std::f32::consts::FRAC_PI_2,
        1.0,
        0.0,
        0.0,
        u8::from(sealed) as f32,
    ]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn modeled_far_hoop_anchor_is_relative_to_shared_court_center() {
        let center = [-10.0, 1.5, 23.0];
        let perch = modeled_far_hoop_rim(center);

        assert!((perch[0] - (center[0] + 13.0 + 0.38)).abs() < 0.0001);
        assert_eq!(perch[1], center[1] + 3.05);
        assert_eq!(perch[2], center[2]);
        assert!(court_contains(perch, center, COURT_YAW));

        let gate: [f32; 3] =
            std::array::from_fn(|axis| center[axis] + COURT_GATE_CENTER[axis] - COURT_CENTER[axis]);
        let yaw = modeled_far_hoop_away_yaw(center);
        let away_dot = (perch[0] - gate[0]) * yaw.sin() + (perch[2] - gate[2]) * yaw.cos();
        assert!(away_dot > 0.0);
    }

    #[test]
    fn court_bounds_follow_the_rotated_court_frame() {
        let center = [10.0, 0.0, 10.0];
        let yaw = std::f32::consts::FRAC_PI_2;
        assert!(court_contains([10.0, 4.0, 26.0], center, yaw));
        assert!(!court_contains([26.0, 0.0, 10.0], center, yaw));
    }

    #[test]
    fn player_walks_camp_checkpoints_in_order_before_the_court_unlocks() {
        use crate::campsite_route::{
            RouteProgress, CAMPSITE_ROUTE_SEGMENTS, CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE,
            CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE,
        };
        use crate::itinerary::{Itinerary, CHECKPOINT_COUNT, CHECKPOINT_SEGMENTS};

        let legs: [(&[[f32; 2]], f32); 2] = [
            (&CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE, 2_629.8),
            (&CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE, 2_389.06),
        ];
        let mut route_progress = RouteProgress::default();
        let mut position = SPAWN_POS;
        let mut next_checkpoint = Itinerary::from_progress(route_progress).next_checkpoint();
        let mut checkpoints_passed = 0;
        for (centerline, expected_length) in legs {
            let route_length: f32 = centerline
                .windows(2)
                .map(|segment| (segment[1][0] - segment[0][0]).hypot(segment[1][1] - segment[0][1]))
                .sum();
            assert!((route_length - expected_length).abs() < 0.1);
            for target in centerline {
                let start = position;
                let delta_x = target[0] - start[0];
                let delta_z = target[1] - start[2];
                let steps = (delta_x.hypot(delta_z) / 0.5).ceil().max(1.0) as usize;
                for step in 1..=steps {
                    let progress = step as f32 / steps as f32;
                    let target_x = start[0] + delta_x * progress;
                    let target_z = start[2] + delta_z * progress;
                    let court_closed = !Itinerary::from_progress(route_progress).complete();
                    let delta = [target_x - position[0], 0.0, target_z - position[2]];
                    let rule = if court_closed {
                        GroundRule::CampWalkway(route_progress)
                    } else {
                        GroundRule::Legacy
                    };
                    let (moved, _) = move_player_with_rule(position, delta, court_closed, rule);
                    assert!(
                        (moved[0] - target_x).abs() <= 0.01 && (moved[2] - target_z).abs() <= 0.01,
                        "route traversal stopped at checkpoint {checkpoints_passed}"
                    );
                    position = moved;
                    route_progress.advance(position);
                    let itinerary = Itinerary::from_progress(route_progress);
                    if itinerary.next_checkpoint() != next_checkpoint {
                        let passed = next_checkpoint.expect("the itinerary only advances forward");
                        assert_eq!(passed, checkpoints_passed);
                        let checkpoint_segment = CHECKPOINT_SEGMENTS[passed];
                        let vertex = match CAMPSITE_ROUTE_SEGMENTS.get(checkpoint_segment) {
                            Some(segment) => [segment[0], segment[1]],
                            None => {
                                let last = CAMPSITE_ROUTE_SEGMENTS[checkpoint_segment - 1];
                                [last[2], last[3]]
                            }
                        };
                        assert!(
                            horizontal_distance_sq(position[0], position[2], vertex[0], vertex[1])
                                <= 4.0
                        );
                        checkpoints_passed += 1;
                        next_checkpoint = itinerary.next_checkpoint();
                    }
                }
            }
        }

        assert_eq!(checkpoints_passed, CHECKPOINT_COUNT);
        assert!(Itinerary::from_progress(route_progress).complete());
        let destination = CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE.last().unwrap();
        assert!((position[0] - destination[0]).abs() <= 0.01);
        assert!((position[2] - destination[1]).abs() <= 0.01);
    }

    #[test]
    fn locked_walk_cannot_cut_from_a_junction_to_a_later_route_part() {
        use crate::campsite_route::{RouteProgress, CAMPSITE_ROUTE_SEGMENTS};

        let junction_segment = 24;
        let junction = CAMPSITE_ROUTE_SEGMENTS[junction_segment];
        let later = CAMPSITE_ROUTE_SEGMENTS[163];
        let target = [later[2], later[3]];
        let progress = RouteProgress::from_packed_cursor((junction_segment as u16) << 8).unwrap();
        let mut position = [junction[2], 0.0, junction[3]];
        let heading = [target[0] - position[0], target[1] - position[2]];
        let length = heading[0].hypot(heading[1]);
        let step = [heading[0] / length * 0.1, 0.0, heading[1] / length * 0.1];
        let mut closest_approach_sq = f32::INFINITY;
        for _ in 0..400 {
            position =
                move_player_with_rule(position, step, false, GroundRule::CampWalkway(progress)).0;
            closest_approach_sq = closest_approach_sq.min(horizontal_distance_sq(
                position[0],
                position[2],
                target[0],
                target[1],
            ));
        }

        assert!(
            closest_approach_sq > 10.0 * 10.0,
            "walk cut to the later route part"
        );
    }

    #[test]
    fn outward_drift_at_a_bend_slides_onto_the_next_leg() {
        use crate::campsite_route::{RouteProgress, CAMPSITE_ROUTE_SEGMENTS};

        let bend_segment = CAMPSITE_ROUTE_SEGMENTS[5];
        let bend = [bend_segment[2], bend_segment[3]];
        let mut progress = RouteProgress::from_packed_cursor(5 << 8).unwrap();
        let mut position = [bend[0] + 4.0, 0.0, bend[1] - 0.2];
        let mut farthest_north = 0.0_f32;
        for _ in 0..600 {
            let (moved, _) = move_player_with_rule(
                position,
                [-0.1, 0.0, -0.015],
                false,
                GroundRule::CampWalkway(progress),
            );
            position = moved;
            progress.advance(position);
            farthest_north = farthest_north.max(position[2] - bend[1]);
        }

        assert!(
            farthest_north >= 2.0,
            "walk stalled at the bend {farthest_north:.2} m past the corner"
        );
    }

    #[test]
    fn court_gate_blocks_entry_until_the_camp_itinerary_is_complete() {
        let walk_toward_court = |court_closed: bool| {
            let mut position = [COURT_GATE_CENTER[0] - 1.0, 0.0, COURT_GATE_CENTER[2]];
            for _ in 0..30 {
                position = move_player(position, [0.1, 0.0, 0.0], court_closed).0;
            }
            position
        };
        assert!(!is_in_court(walk_toward_court(true)));
        assert!(is_in_court(walk_toward_court(false)));
    }

    #[test]
    fn existing_legacy_ground_connects_mapped_approach_to_boss_bell() {
        use std::collections::VecDeque;

        let approach = crate::campsite_route::CAMPSITE_ROUTE_TO_COURT_APPROACH_CENTERLINE
            .last()
            .unwrap();
        let start = [approach[0], 0.0, approach[1]];
        let step = 0.5;
        let min_x = -30.0 + collision::PLAYER_RADIUS;
        let max_x = 160.0 - collision::PLAYER_RADIUS;
        let min_z = -90.0 + collision::PLAYER_RADIUS;
        let max_z = 30.0 - collision::PLAYER_RADIUS;
        let zero_x = ((start[0] - min_x) / step).ceil() as usize;
        let zero_z = ((start[2] - min_z) / step).ceil() as usize;
        let width = zero_x + ((max_x - start[0]) / step).floor() as usize + 1;
        let height = zero_z + ((max_z - start[2]) / step).floor() as usize + 1;
        let position_at = |index: usize| {
            let x = index % width;
            let z = index / width;
            [
                start[0] + (x as isize - zero_x as isize) as f32 * step,
                0.0,
                start[2] + (z as isize - zero_z as isize) as f32 * step,
            ]
        };
        let start_index = zero_z * width + zero_x;
        let mut visited = vec![false; width * height];
        let mut queue = VecDeque::from([start_index]);
        visited[start_index] = true;
        let mut reached = false;

        while let Some(index) = queue.pop_front() {
            let position = position_at(index);
            if horizontal_distance_sq(position[0], position[2], BOSS_BELL[0], BOSS_BELL[2]) <= 1.0 {
                reached = true;
                break;
            }
            let x = index % width;
            let z = index / width;
            for dx in -1isize..=1 {
                for dz in -1isize..=1 {
                    if dx == 0 && dz == 0 {
                        continue;
                    }
                    let next_x = x as isize + dx;
                    let next_z = z as isize + dz;
                    if next_x < 0
                        || next_z < 0
                        || next_x >= width as isize
                        || next_z >= height as isize
                    {
                        continue;
                    }
                    let next_index = next_z as usize * width + next_x as usize;
                    if visited[next_index] {
                        continue;
                    }
                    let target = position_at(next_index);
                    let (moved, _) = move_player(
                        position,
                        [target[0] - position[0], 0.0, target[2] - position[2]],
                        false,
                    );
                    if horizontal_distance_sq(moved[0], moved[2], target[0], target[2]) > 0.0001 {
                        continue;
                    }
                    visited[next_index] = true;
                    queue.push_back(next_index);
                }
            }
        }

        assert!(reached);
    }

    #[test]
    fn player_is_clamped_to_campsite_road_width_outside_block1() {
        let first = crate::campsite_route::CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE[6];
        let second = crate::campsite_route::CAMPSITE_ROUTE_TO_GATE3_WAYPOINT_CENTERLINE[7];
        let dx = second[0] - first[0];
        let dz = second[1] - first[1];
        let length = dx.hypot(dz);
        let normal = [-dz / length, dx / length];
        let start = [(first[0] + second[0]) * 0.5, (first[1] + second[1]) * 0.5];
        let target = [start[0] + normal[0] * 10.0, start[1] + normal[1] * 10.0];
        let (moved, _) = move_player(
            [start[0], 0.0, start[1]],
            [target[0] - start[0], 0.0, target[1] - start[1]],
            false,
        );
        let moved_from_start = [moved[0] - start[0], moved[2] - start[1]];
        let moved_distance = moved_from_start[0].hypot(moved_from_start[1]);
        let expected_lateral =
            crate::campsite_route::CAMPSITE_ROUTE_HALF_WIDTH_M - collision::PLAYER_RADIUS;
        let actual_lateral = moved_from_start[0] * normal[0] + moved_from_start[1] * normal[1];
        assert!((moved_distance - expected_lateral).abs() < 0.01);
        assert!((actual_lateral - expected_lateral).abs() < 0.01);
    }

    #[test]
    fn player_cannot_leave_the_legacy_map_into_empty_ground() {
        let start = [
            160.0 - collision::PLAYER_RADIUS,
            0.0,
            30.0 - collision::PLAYER_RADIUS,
        ];
        let (moved, _) = move_player(start, [1.0, 0.0, 1.0], false);
        assert!((moved[0] - start[0]).abs() < 0.001);
        assert!((moved[2] - start[2]).abs() < 0.001);
    }
}
