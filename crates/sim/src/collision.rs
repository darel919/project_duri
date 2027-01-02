use crate::world::{Aabb, Obb2d};

pub const PLAYER_RADIUS: f32 = 0.38;
pub const PLAYER_HEIGHT: f32 = 1.75;
pub const STEP_UP_HEIGHT: f32 = 0.45;
const PUSH_PASSES: usize = 4;
const EPSILON: f32 = 1.0e-6;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct CapsulePush {
    pub position: [f32; 3],
    pub normal: [f32; 3],
    pub stepped: bool,
}

pub fn point_in_obb2d(position: [f32; 3], collider: &Obb2d) -> bool {
    if !valid_obb(collider) || !position.iter().all(|value| value.is_finite()) {
        return false;
    }
    if position[1] < collider.y_min || position[1] > collider.y_max {
        return false;
    }
    let (cos_y, sin_y) = normalized_rotation(collider.cos_y, collider.sin_y);
    let dx = position[0] - collider.cx;
    let dz = position[2] - collider.cz;
    let local_x = cos_y * dx - sin_y * dz;
    let local_z = sin_y * dx + cos_y * dz;
    local_x.abs() <= collider.hx && local_z.abs() <= collider.hz
}

pub(crate) fn obb2d_contains_xz(point: [f32; 2], collider: &Obb2d) -> bool {
    let [local_x, local_z] = obb2d_local_xz(point, collider);
    local_x.abs() <= collider.hx && local_z.abs() <= collider.hz
}

pub(crate) fn obb2d_nearest_xz(point: [f32; 2], collider: &Obb2d, margin: f32) -> [f32; 2] {
    let (cos_y, sin_y) = normalized_rotation(collider.cos_y, collider.sin_y);
    let [local_x, local_z] = obb2d_local_xz(point, collider);
    let limit_x = (collider.hx - margin).max(0.0);
    let limit_z = (collider.hz - margin).max(0.0);
    let clamped_x = local_x.clamp(-limit_x, limit_x);
    let clamped_z = local_z.clamp(-limit_z, limit_z);
    [
        collider.cx + cos_y * clamped_x + sin_y * clamped_z,
        collider.cz - sin_y * clamped_x + cos_y * clamped_z,
    ]
}

fn obb2d_local_xz(point: [f32; 2], collider: &Obb2d) -> [f32; 2] {
    let (cos_y, sin_y) = normalized_rotation(collider.cos_y, collider.sin_y);
    let dx = point[0] - collider.cx;
    let dz = point[1] - collider.cz;
    [cos_y * dx - sin_y * dz, sin_y * dx + cos_y * dz]
}

pub fn push_capsule_obb2d(
    position: [f32; 3],
    vel_y: f32,
    radius: f32,
    height: f32,
    step_h: f32,
    collider: &Obb2d,
) -> Option<CapsulePush> {
    if !position.iter().all(|value| value.is_finite())
        || !vel_y.is_finite()
        || !valid_capsule(radius, height)
        || !step_h.is_finite()
        || step_h < 0.0
        || !valid_obb(collider)
    {
        return None;
    }
    let body_top = position[1] + height;
    if !body_top.is_finite() || position[1] > collider.y_max || body_top < collider.y_min {
        return None;
    }
    let (cos_y, sin_y) = normalized_rotation(collider.cos_y, collider.sin_y);
    let dx = position[0] - collider.cx;
    let dz = position[2] - collider.cz;
    let local_x = cos_y * dx - sin_y * dz;
    let local_z = sin_y * dx + cos_y * dz;
    let Some((resolved_x, resolved_z, normal_x, normal_z)) =
        horizontal_push(local_x, local_z, radius, collider.hx, collider.hz)
    else {
        return None;
    };
    if vel_y <= 0.0 && position[1] >= collider.y_max - step_h {
        let mut stepped = position;
        stepped[1] = stepped[1].max(collider.y_max);
        return Some(CapsulePush {
            position: stepped,
            normal: [0.0, 1.0, 0.0],
            stepped: true,
        });
    }
    let normal = [
        normal_x * cos_y + normal_z * sin_y,
        0.0,
        -normal_x * sin_y + normal_z * cos_y,
    ];
    let resolved = [
        collider.cx + resolved_x * cos_y + resolved_z * sin_y,
        position[1],
        collider.cz - resolved_x * sin_y + resolved_z * cos_y,
    ];
    if !normal.iter().all(|value| value.is_finite())
        || !resolved.iter().all(|value| value.is_finite())
    {
        return None;
    }
    Some(CapsulePush {
        position: resolved,
        normal,
        stepped: false,
    })
}

pub fn push_capsule_aabb(
    position: [f32; 3],
    vel_y: f32,
    radius: f32,
    height: f32,
    step_h: f32,
    collider: &Aabb,
) -> Option<CapsulePush> {
    let obb = aabb_as_obb(collider)?;
    push_capsule_obb2d(position, vel_y, radius, height, step_h, &obb)
}

pub fn move_capsule(
    position: [f32; 3],
    displacement: [f32; 3],
    vel_y: f32,
    radius: f32,
    height: f32,
    aabbs: &[Aabb],
    obbs: &[Obb2d],
) -> [f32; 3] {
    let mut resolved = clean_position(position);
    let displacement = displacement.map(clean_component);
    let mut candidate = [
        safe_sum(resolved[0], displacement[0]),
        safe_sum(resolved[1], displacement[1]),
        safe_sum(resolved[2], displacement[2]),
    ];
    let vel_y = clean_component(vel_y);
    let radius = if radius.is_finite() && radius >= 0.0 {
        radius
    } else {
        0.0
    };
    let height = if height.is_finite() && height >= 0.0 {
        height
    } else {
        0.0
    };
    for _ in 0..PUSH_PASSES {
        let before = candidate;
        for collider in aabbs {
            if let Some(push) =
                push_capsule_aabb(candidate, vel_y, radius, height, STEP_UP_HEIGHT, collider)
            {
                candidate = push.position;
            }
        }
        for collider in obbs {
            if let Some(push) =
                push_capsule_obb2d(candidate, vel_y, radius, height, STEP_UP_HEIGHT, collider)
            {
                candidate = push.position;
            }
        }
        if candidate == before {
            break;
        }
        resolved = candidate;
    }
    if candidate.iter().all(|value| value.is_finite()) {
        candidate
    } else {
        resolved
    }
}

pub fn ray_aabb(origin: [f32; 3], direction: [f32; 3], max_t: f32, collider: &Aabb) -> Option<f32> {
    if !collider.blocks_cam || !valid_aabb(collider) {
        return None;
    }
    slab_ray(origin, direction, max_t, collider.min, collider.max)
}

pub fn ray_obb2d(
    origin: [f32; 3],
    direction: [f32; 3],
    max_t: f32,
    collider: &Obb2d,
) -> Option<f32> {
    if !collider.blocks_cam || !valid_obb(collider) {
        return None;
    }
    let (cos_y, sin_y) = normalized_rotation(collider.cos_y, collider.sin_y);
    let relative = [origin[0] - collider.cx, origin[1], origin[2] - collider.cz];
    let local_origin = [
        cos_y * relative[0] - sin_y * relative[2],
        relative[1],
        sin_y * relative[0] + cos_y * relative[2],
    ];
    let local_direction = [
        cos_y * direction[0] - sin_y * direction[2],
        direction[1],
        sin_y * direction[0] + cos_y * direction[2],
    ];
    slab_ray(
        local_origin,
        local_direction,
        max_t,
        [-collider.hx, collider.y_min, -collider.hz],
        [collider.hx, collider.y_max, collider.hz],
    )
}

pub fn camera_hit(
    origin: [f32; 3],
    direction: [f32; 3],
    max_t: f32,
    aabbs: &[Aabb],
    obbs: &[Obb2d],
) -> Option<f32> {
    aabbs
        .iter()
        .filter_map(|collider| ray_aabb(origin, direction, max_t, collider))
        .chain(
            obbs.iter()
                .filter_map(|collider| ray_obb2d(origin, direction, max_t, collider)),
        )
        .min_by(f32::total_cmp)
}

fn horizontal_push(x: f32, z: f32, radius: f32, hx: f32, hz: f32) -> Option<(f32, f32, f32, f32)> {
    let closest_x = x.clamp(-hx, hx);
    let closest_z = z.clamp(-hz, hz);
    let delta_x = x - closest_x;
    let delta_z = z - closest_z;
    let distance = delta_x.hypot(delta_z);
    if !distance.is_finite() || distance > radius {
        return None;
    }
    if distance > EPSILON {
        let normal_x = delta_x / distance;
        let normal_z = delta_z / distance;
        let push = radius - distance;
        let resolved_x = x + normal_x * push;
        let resolved_z = z + normal_z * push;
        if [resolved_x, resolved_z, normal_x, normal_z]
            .iter()
            .all(|value| value.is_finite())
        {
            return Some((resolved_x, resolved_z, normal_x, normal_z));
        }
        return None;
    }
    let push_x = hx + radius - x.abs();
    let push_z = hz + radius - z.abs();
    if push_x <= push_z {
        let normal_x = if x < 0.0 { -1.0 } else { 1.0 };
        let resolved_x = normal_x * (hx + radius);
        resolved_x
            .is_finite()
            .then_some((resolved_x, z, normal_x, 0.0))
    } else {
        let normal_z = if z < 0.0 { -1.0 } else { 1.0 };
        let resolved_z = normal_z * (hz + radius);
        resolved_z
            .is_finite()
            .then_some((x, resolved_z, 0.0, normal_z))
    }
}

fn aabb_as_obb(collider: &Aabb) -> Option<Obb2d> {
    if !valid_aabb(collider) {
        return None;
    }
    let width = collider.max[0] - collider.min[0];
    let depth = collider.max[2] - collider.min[2];
    let cx = collider.min[0] + width * 0.5;
    let cz = collider.min[2] + depth * 0.5;
    let hx = width * 0.5;
    let hz = depth * 0.5;
    if ![cx, cz, hx, hz].iter().all(|value| value.is_finite()) {
        return None;
    }
    Some(Obb2d {
        cx,
        cz,
        hx,
        hz,
        cos_y: 1.0,
        sin_y: 0.0,
        y_min: collider.min[1],
        y_max: collider.max[1],
        blocks_cam: collider.blocks_cam,
    })
}

fn slab_ray(
    origin: [f32; 3],
    direction: [f32; 3],
    max_t: f32,
    min: [f32; 3],
    max: [f32; 3],
) -> Option<f32> {
    if !origin.iter().all(|value| value.is_finite())
        || !direction.iter().all(|value| value.is_finite())
        || !min.iter().all(|value| value.is_finite())
        || !max.iter().all(|value| value.is_finite())
        || !max_t.is_finite()
        || max_t < 0.0
        || direction.iter().all(|value| *value == 0.0)
        || (0..3).any(|axis| min[axis] > max[axis])
    {
        return None;
    }
    let mut near = 0.0_f32;
    let mut far = max_t;
    for axis in 0..3 {
        if direction[axis].abs() <= EPSILON {
            if origin[axis] < min[axis] || origin[axis] > max[axis] {
                return None;
            }
            continue;
        }
        let mut first = (min[axis] - origin[axis]) / direction[axis];
        let mut second = (max[axis] - origin[axis]) / direction[axis];
        if first > second {
            std::mem::swap(&mut first, &mut second);
        }
        near = near.max(first);
        far = far.min(second);
        if near > far {
            return None;
        }
    }
    (far >= 0.0 && near <= max_t).then_some(near.max(0.0))
}

fn valid_capsule(radius: f32, height: f32) -> bool {
    radius.is_finite() && radius >= 0.0 && height.is_finite() && height >= 0.0
}

fn valid_aabb(collider: &Aabb) -> bool {
    collider.min.iter().all(|value| value.is_finite())
        && collider.max.iter().all(|value| value.is_finite())
        && (0..3).all(|axis| collider.min[axis] <= collider.max[axis])
}

fn valid_obb(collider: &Obb2d) -> bool {
    let rotation_length = collider.cos_y.hypot(collider.sin_y);
    [
        collider.cx,
        collider.cz,
        collider.hx,
        collider.hz,
        collider.cos_y,
        collider.sin_y,
        collider.y_min,
        collider.y_max,
    ]
    .iter()
    .all(|value| value.is_finite())
        && collider.hx >= 0.0
        && collider.hz >= 0.0
        && collider.y_min <= collider.y_max
        && rotation_length.is_finite()
        && rotation_length > EPSILON
}

fn normalized_rotation(cos_y: f32, sin_y: f32) -> (f32, f32) {
    let length = cos_y.hypot(sin_y);
    (cos_y / length, sin_y / length)
}

fn clean_position(position: [f32; 3]) -> [f32; 3] {
    position.map(clean_component)
}

fn clean_component(value: f32) -> f32 {
    if value.is_finite() {
        value
    } else {
        0.0
    }
}

fn safe_sum(left: f32, right: f32) -> f32 {
    let sum = left + right;
    if sum.is_finite() {
        sum
    } else {
        left
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_obb(cos_y: f32, sin_y: f32, blocks_cam: bool) -> Obb2d {
        Obb2d {
            cx: 0.0,
            cz: 0.0,
            hx: 2.0,
            hz: 0.5,
            cos_y,
            sin_y,
            y_min: 0.0,
            y_max: 2.0,
            blocks_cam,
        }
    }

    #[test]
    fn aabb_capsule_pushes_out_and_steps_over_low_edges() {
        let curb = Aabb {
            min: [-1.0, 0.0, -1.0],
            max: [1.0, 0.4, 1.0],
            blocks_cam: false,
        };
        let pushed = push_capsule_aabb([0.0, 0.0, 0.0], 0.0, 0.38, 1.75, 0.45, &curb)
            .expect("overlapping capsule should resolve");
        assert!(pushed.stepped);
        assert_eq!(pushed.position[1], 0.4);
        assert_eq!(pushed.normal, [0.0, 1.0, 0.0]);
    }

    #[test]
    fn rotated_obb_push_uses_its_local_frame() {
        let collider = test_obb(0.0, 1.0, false);
        let pushed = push_capsule_obb2d([0.0, 1.0, 0.0], 0.0, 0.38, 1.0, 0.45, &collider)
            .expect("overlapping capsule should resolve");
        assert!(!pushed.stepped);
        assert!((pushed.position[0] - 0.88).abs() < 1.0e-5);
        assert!(pushed.position[2].abs() < 1.0e-5);
        assert_eq!(pushed.normal, [1.0, 0.0, 0.0]);
    }

    #[test]
    fn slab_raycast_uses_local_obb_and_camera_flag() {
        let collider = test_obb(0.0, 1.0, true);
        let hit = ray_obb2d([0.0, 1.0, 3.0], [0.0, 0.0, -1.0], 10.0, &collider)
            .expect("ray should hit rotated box");
        assert!((hit - 1.0).abs() < 1.0e-5);
        let ignored = test_obb(0.0, 1.0, false);
        assert_eq!(
            ray_obb2d([0.0, 1.0, 3.0], [0.0, 0.0, -1.0], 10.0, &ignored),
            None
        );
    }

    #[test]
    fn aabb_slab_raycast_and_nan_safe_movement() {
        let wall = Aabb {
            min: [-1.0, 0.0, -1.0],
            max: [1.0, 2.0, 1.0],
            blocks_cam: true,
        };
        let hit =
            ray_aabb([0.0, 1.0, 3.0], [0.0, 0.0, -1.0], 5.0, &wall).expect("ray should hit AABB");
        assert!((hit - 2.0).abs() < 1.0e-5);
        let moved = move_capsule(
            [f32::NAN, 0.0, 0.0],
            [f32::INFINITY, 0.0, 0.0],
            0.0,
            0.38,
            1.75,
            &[],
            &[],
        );
        assert!(moved.iter().all(|value| value.is_finite()));
        assert_eq!(moved, [0.0, 0.0, 0.0]);
    }
}
