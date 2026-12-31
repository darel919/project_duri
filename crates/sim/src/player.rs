use crate::types::{angle_delta, distance, InputState, STEP_DT as DT};
use crate::world::{RESPAWN_POS, SPAWN_POS, SPAWN_YAW};

pub const INPUT_TOUCH_FLAG: u32 = 1;
pub const INPUT_SPRINT_FLAG: u32 = 8;

const WALK_SPEED: f32 = 4.5;
const RUN_SPEED: f32 = WALK_SPEED * 1.5;
const SKATE_SPEED: f32 = 10.2;
const RUN_STAMINA_DRAIN_PER_SECOND: f32 = 12.0;
const SKATE_STAMINA_DRAIN_PER_SECOND: f32 = 18.0;

pub struct Player {
    pub pos: [f32; 3],
    pub yaw: f32,
    pub camera_yaw: f32,
    pub pitch: f32,
    pub arm: f32,
    pub hp: f32,
    pub stamina: f32,
    pub skating: bool,
    pub dead: f32,
    pub invincible: f32,
    pub velocity_y: f32,
    pub speed: f32,
    pub tool: u8,
    cooldown: [f32; 4],
    motion_yaw: f32,
    recenter_delay: f32,
    exhausted: f32,
    coyote: f32,
    jump_buffer: f32,
    water: f32,
    refill: f32,
}

impl Default for Player {
    fn default() -> Self {
        Self {
            pos: SPAWN_POS,
            yaw: SPAWN_YAW,
            camera_yaw: SPAWN_YAW,
            pitch: 0.15,
            arm: 5.0,
            hp: 100.0,
            stamina: 100.0,
            skating: false,
            dead: 0.0,
            invincible: 0.0,
            velocity_y: 0.0,
            speed: 0.0,
            tool: 0,
            cooldown: [0.0; 4],
            motion_yaw: SPAWN_YAW,
            recenter_delay: 0.0,
            exhausted: 0.0,
            coyote: 0.1,
            jump_buffer: 0.0,
            water: 4.0,
            refill: 0.0,
        }
    }
}

impl Player {
    pub fn tick_status(&mut self, upgrades: u32) -> bool {
        self.invincible = (self.invincible - DT).max(0.0);
        for cooldown in &mut self.cooldown {
            *cooldown = (*cooldown - DT).max(0.0);
        }
        if self.refill > 0.0 {
            self.refill = (self.refill - DT).max(0.0);
            if self.refill == 0.0 {
                self.water = 4.0;
            }
        }
        if self.dead <= 0.0 {
            return false;
        }
        self.dead = (self.dead - DT).max(0.0);
        if self.dead == 0.0 {
            *self = Self {
                pos: RESPAWN_POS,
                stamina: Self::max_stamina(upgrades),
                tool: self.tool,
                ..Self::default()
            };
        }
        true
    }

    pub fn max_stamina(upgrades: u32) -> f32 {
        if upgrades & 16 != 0 {
            150.0
        } else {
            100.0
        }
    }

    pub fn controls(&mut self, input: InputState, edges: u32, upgrades: u32) -> [f32; 3] {
        if edges & 2 != 0 && upgrades & 1 != 0 {
            self.skating = !self.skating;
        }
        let look_active = finite(input.look_dx) != 0.0 || finite(input.look_dy) != 0.0;
        self.look(input.look_dx, input.look_dy);
        let x = finite(input.move_x).clamp(-1.0, 1.0);
        let z = finite(input.move_y).clamp(-1.0, 1.0);
        let strength = x.hypot(z).min(1.0);
        let sprint_requested = if input.flags & INPUT_TOUCH_FLAG != 0 {
            strength >= 0.85
        } else {
            input.flags & INPUT_SPRINT_FLAG != 0
        };
        self.move_horizontal(x, z, strength, upgrades, look_active, sprint_requested);
        self.jump_buffer = if edges & 1 != 0 {
            0.1
        } else {
            (self.jump_buffer - DT).max(0.0)
        };
        if self.coyote > 0.0 && self.jump_buffer > 0.0 {
            self.velocity_y = if self.skating { 9.4 } else { 8.6 };
            self.coyote = 0.0;
            self.jump_buffer = 0.0;
        }
        self.velocity_y -= 24.0 * DT;
        let forward = heading(self.motion_yaw);
        [
            self.speed * forward[0] * DT,
            self.velocity_y * DT,
            self.speed * forward[2] * DT,
        ]
    }

    fn look(&mut self, dx: f32, dy: f32) {
        let (dx, dy) = (finite(dx), finite(dy));
        self.camera_yaw = angle_delta(self.camera_yaw + dx, 0.0);
        self.pitch = (self.pitch + dy).clamp(-0.55, 0.95);
    }

    fn move_horizontal(
        &mut self,
        x: f32,
        z: f32,
        strength: f32,
        upgrades: u32,
        look_active: bool,
        sprint_requested: bool,
    ) {
        let moving = strength > 0.01;
        let sprint = moving && self.stamina > 0.0 && (sprint_requested || self.skating);
        let top = if sprint && self.skating {
            SKATE_SPEED
        } else if sprint {
            RUN_SPEED
        } else {
            WALK_SPEED
        };
        self.speed = if moving { top * strength } else { 0.0 };
        if moving {
            self.recenter_delay = if look_active {
                0.0
            } else {
                self.recenter_delay + DT
            };
            let direction_scale = x.hypot(z).max(1.0);
            let target = self.camera_yaw - (x / direction_scale).atan2(z / direction_scale);
            let max_turn = DT * if self.skating { 4.2 } else { 11.0 };
            self.motion_yaw = if self.skating {
                self.motion_yaw + angle_delta(target, self.motion_yaw).clamp(-max_turn, max_turn)
            } else {
                target
            };
            self.yaw += angle_delta(target, self.yaw).clamp(-max_turn, max_turn);
            if self.recenter_delay >= 1.2 {
                self.camera_yaw += angle_delta(self.yaw, self.camera_yaw) * (2.4 * DT);
            }
        }
        if !moving {
            self.recenter_delay = 0.0;
        }
        let upgraded = upgrades & 16 != 0;
        if sprint {
            let drain = if self.skating {
                SKATE_STAMINA_DRAIN_PER_SECOND
            } else {
                RUN_STAMINA_DRAIN_PER_SECOND
            };
            self.stamina = (self.stamina - drain * DT * if upgraded { 0.75 } else { 1.0 }).max(0.0);
            self.exhausted = 0.8;
        } else {
            self.exhausted = (self.exhausted - DT).max(0.0);
            if self.exhausted == 0.0 {
                self.stamina = (self.stamina + 22.0 * DT * if upgraded { 1.3 } else { 1.0 })
                    .min(Self::max_stamina(upgrades));
            }
        }
    }

    pub fn moved(&mut self, pos: [f32; 3], grounded: bool) {
        self.pos = pos;
        self.coyote = if grounded {
            0.1
        } else {
            (self.coyote - DT).max(0.0)
        };
        if grounded && self.velocity_y <= 0.0 {
            self.velocity_y = 0.0;
        }
    }

    pub fn aim(&self) -> [f32; 3] {
        heading(self.camera_yaw)
    }

    pub fn in_cone(&self, point: [f32; 3], range: f32) -> bool {
        let [x, _, z] = self.aim();
        let d = distance(point, self.pos);
        d <= range && (point[0] - self.pos[0]) * x + (point[2] - self.pos[2]) * z >= d * 0.951_056_5
    }

    pub fn select(&mut self, edges: u32, upgrades: u32) {
        for id in 1..=3 {
            if edges & (1 << (id + 4)) != 0 && upgrades & (1 << id) != 0 {
                self.tool = id;
                return;
            }
        }
        if self.tool == 0 || edges & 16 != 0 || upgrades & (1 << self.tool) == 0 {
            self.tool = (1..=3)
                .map(|n| (self.tool + n - 1) % 3 + 1)
                .find(|&id| upgrades & (1 << id) != 0)
                .unwrap_or(0);
        }
    }

    pub fn fire(&mut self, held: bool, pressed: bool) -> u8 {
        let cooldown = &mut self.cooldown[self.tool as usize];
        match self.tool {
            1 | 3 if pressed && *cooldown == 0.0 => {
                *cooldown = if self.tool == 1 { 3.0 } else { 6.0 };
                self.tool
            }
            2 if held && self.refill == 0.0 => {
                self.water = (self.water - DT).max(0.0);
                if self.water <= f32::EPSILON {
                    self.refill = 2.0;
                }
                2
            }
            _ => 0,
        }
    }

    pub fn tool_ratio(&self) -> f32 {
        match self.tool {
            1 => self.cooldown[1] / 3.0,
            2 if self.refill > 0.0 => self.refill / 2.0,
            2 => 1.0 - self.water / 4.0,
            3 => self.cooldown[3] / 6.0,
            _ => 0.0,
        }
    }

    pub fn hit(&mut self, damage: f32, safe: bool) -> bool {
        if safe || self.invincible > 0.0 || self.dead > 0.0 || damage <= 0.0 {
            return false;
        }
        self.hp = (self.hp - damage).max(0.0);
        self.invincible = 0.9;
        if self.hp == 0.0 {
            self.dead = 1.5;
        }
        true
    }

    pub fn camera_geometry(&self, wave: bool) -> ([f32; 3], [f32; 3], f32) {
        let [x, y, z] = self.pos;
        let [ax, _, az] = self.aim();
        let pivot = [x, y + if self.skating { 1.65 } else { 1.55 }, z];
        let dir = [
            -ax * self.pitch.cos(),
            self.pitch.sin(),
            -az * self.pitch.cos(),
        ];
        let desired = if wave {
            7.2
        } else if self.skating {
            6.2
        } else {
            5.0
        };
        (pivot, dir, desired)
    }

    pub fn camera_slot(&mut self, wave: bool, hit: Option<f32>, tick: bool) -> [f32; 8] {
        let ([x, y, z], [dx, dy, dz], desired) = self.camera_geometry(wave);
        let limit = hit.map_or(desired, |t| (t - 0.35).max(0.9));
        if tick {
            let damping = if limit < self.arm { 22.0 } else { 6.0 };
            self.arm += (limit - self.arm) * (1.0 - (-damping * DT).exp());
        }
        let arm = self.arm.min(hit.unwrap_or(self.arm).max(0.0));
        [
            x + dx * arm,
            y + dy * arm,
            z + dz * arm,
            x,
            y,
            z,
            65.0,
            self.invincible * 0.25,
        ]
    }
}

pub fn heading(yaw: f32) -> [f32; 3] {
    [-yaw.sin(), 0.0, -yaw.cos()]
}

fn finite(value: f32) -> f32 {
    if value.is_finite() {
        value
    } else {
        0.0
    }
}

#[derive(Clone, Copy, Default)]
pub struct Shot {
    pub pos: [f32; 3],
    pub kind: u8,
    pub landed: bool,
    velocity: [f32; 3],
    remaining: f32,
}

impl Shot {
    pub fn launch(origin: [f32; 3], dir: [f32; 3], kind: u8) -> Self {
        let speed = if kind == 1 { 14.0 } else { 22.0 };
        Self {
            pos: [origin[0], origin[1] + 1.15, origin[2]],
            kind,
            landed: false,
            velocity: [
                dir[0] * speed,
                if kind == 1 { 4.5 } else { 7.5 },
                dir[2] * speed,
            ],
            remaining: 2.0,
        }
    }

    pub fn lob(origin: [f32; 3], target: [f32; 3], kind: u8) -> Self {
        let [x, y, z] = origin;
        let [tx, ty, tz] = target;
        let duration = (distance(origin, target) / 11.0).clamp(0.45, 1.1);
        Self {
            pos: [x, y + 1.0, z],
            kind,
            landed: false,
            remaining: duration + 0.2,
            velocity: [
                (tx - x) / duration,
                (ty - y) / duration + 7.0 * duration,
                (tz - z) / duration,
            ],
        }
    }

    pub fn tick(&mut self) {
        if !self.active() {
            return;
        }
        self.remaining = (self.remaining - DT).max(0.0);
        if self.landed {
            return;
        }
        self.velocity[1] -= 14.0 * DT;
        for (coord, speed) in self.pos.iter_mut().zip(self.velocity) {
            *coord += speed * DT;
        }
        if self.pos[1] <= 0.0 {
            self.land();
        }
    }

    pub fn land(&mut self) {
        if self.kind == 1 {
            self.pos[1] = 0.0;
            self.landed = true;
            self.remaining = 4.5;
        } else {
            self.remaining = 0.0;
        }
    }

    pub fn active(&self) -> bool {
        self.remaining > 0.0
    }

    pub fn transform(&self) -> [f32; 8] {
        if !self.active() {
            return [0.0; 8];
        }
        [
            self.pos[0],
            self.pos[1],
            self.pos[2],
            0.0,
            1.0,
            self.kind.into(),
            0.0,
            1.0,
        ]
    }
}

impl crate::Sim {
    pub(super) fn select_and_fire(&mut self, buttons: u32, edges: u32) -> u8 {
        self.player.select(edges, self.economy.upgrades);
        let fire = self.player.fire(buttons & 4 != 0, edges & 4 != 0);
        self.water_sound = (self.water_sound - DT).max(0.0);
        if fire == 2 && self.water_sound == 0.0 {
            self.audio.emit(5, self.player.pos);
            self.water_sound = 0.15;
        } else if matches!(fire, 1 | 3) {
            self.audio.emit(5, self.player.pos);
        }
        fire
    }

    pub(super) fn aim_assist_target(&self) -> Option<[f32; 3]> {
        self.monkeys
            .monkeys()
            .iter()
            .filter(|monkey| monkey.active)
            .map(|monkey| monkey.position)
            .chain(self.boss.sealed().then_some(self.boss.position))
            .chain(crate::world::BOUNTY_BINS)
            .filter(|&point| self.player.in_cone(point, 18.0))
            .min_by(|&left, &right| {
                distance(left, self.player.pos).total_cmp(&distance(right, self.player.pos))
            })
    }

    pub(super) fn launch_shot(&mut self, kind: u8, target: Option<[f32; 3]>) {
        let aim = target
            .filter(|&point| self.player.in_cone(point, 18.0))
            .map_or_else(
                || self.player.aim(),
                |point| {
                    let range = distance(point, self.player.pos).max(0.001);
                    [
                        (point[0] - self.player.pos[0]) / range,
                        0.0,
                        (point[2] - self.player.pos[2]) / range,
                    ]
                },
            );
        let slot = self
            .shots
            .iter()
            .position(|shot| !shot.active())
            .unwrap_or(0);
        self.shots[slot] = Shot::launch(self.player.pos, aim, kind);
    }

    pub(super) fn damage_player(&mut self, damage: f32, safe: bool, spill: bool) -> bool {
        if !self.player.hit(damage, safe) {
            return false;
        }
        self.audio.emit(4, self.player.pos);
        let dead = self.player.dead > 0.0;
        if spill || dead {
            self.economy
                .spill(self.player.pos, dead && self.boss.sealed());
        }
        dead
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn diagonal_touch_input_stays_within_the_sprint_speed_cap() {
        let mut player = Player::default();
        player.controls(
            InputState {
                move_x: 1.0,
                move_y: 1.0,
                flags: INPUT_TOUCH_FLAG,
                ..InputState::default()
            },
            0,
            0,
        );
        assert!((player.speed - RUN_SPEED).abs() < 1e-5);
    }

    #[test]
    fn keyboard_w_walks_without_drain_and_shift_w_runs_at_one_and_a_half_speed() {
        let mut player = Player::default();
        player.controls(
            InputState {
                move_y: 1.0,
                ..InputState::default()
            },
            0,
            0,
        );
        assert_eq!(player.speed, WALK_SPEED);
        assert_eq!(player.stamina, 100.0);

        player.controls(
            InputState {
                move_y: 1.0,
                flags: INPUT_SPRINT_FLAG,
                ..InputState::default()
            },
            0,
            0,
        );
        assert_eq!(player.speed, WALK_SPEED * 1.5);
        assert!((100.0 - player.stamina - RUN_STAMINA_DRAIN_PER_SECOND * DT).abs() < 1e-5);
    }

    #[test]
    fn touch_sprint_starts_at_eighty_five_percent() {
        let mut player = Player::default();
        player.controls(
            InputState {
                move_y: 0.84,
                flags: INPUT_TOUCH_FLAG,
                ..InputState::default()
            },
            0,
            0,
        );
        assert!((player.speed - WALK_SPEED * 0.84).abs() < 1e-5);
        assert_eq!(player.stamina, 100.0);

        player.controls(
            InputState {
                move_y: 0.85,
                flags: INPUT_TOUCH_FLAG,
                ..InputState::default()
            },
            0,
            0,
        );
        assert!((player.speed - RUN_SPEED * 0.85).abs() < 1e-5);
        assert!(player.stamina < 100.0);
    }

    #[test]
    fn full_unupgraded_sprint_last_eight_and_one_third_seconds() {
        let mut player = Player::default();
        let input = InputState {
            move_y: 1.0,
            flags: INPUT_SPRINT_FLAG,
            ..InputState::default()
        };
        let mut steps = 0;
        while player.stamina > 0.0 && steps < 600 {
            player.controls(input, 0, 0);
            steps += 1;
        }
        assert!(steps < 600);
        assert!((steps as f32 * DT - 100.0 / RUN_STAMINA_DRAIN_PER_SECOND).abs() < 0.05);
    }

    #[test]
    fn keyboard_shift_preserves_the_skate_toggle_and_speed() {
        let mut player = Player::default();
        let input = InputState {
            move_y: 1.0,
            flags: INPUT_SPRINT_FLAG,
            ..InputState::default()
        };
        player.controls(input, 2, 1);
        assert!(player.skating);
        assert_eq!(player.speed, SKATE_SPEED);
        assert!((100.0 - player.stamina - SKATE_STAMINA_DRAIN_PER_SECOND * DT).abs() < 1e-5);
        player.controls(input, 0, 1);
        assert_eq!(player.speed, SKATE_SPEED);
    }

    #[test]
    fn stationary_time_does_not_start_camera_recentering() {
        let mut player = Player::default();
        player.controls(
            InputState {
                look_dx: 1.0,
                ..InputState::default()
            },
            0,
            0,
        );
        let camera_yaw = player.camera_yaw;
        for _ in 0..90 {
            player.controls(InputState::default(), 0, 0);
        }
        player.controls(
            InputState {
                move_y: -1.0,
                ..InputState::default()
            },
            0,
            0,
        );
        assert!((player.camera_yaw - camera_yaw).abs() < 1e-6);
    }

    #[test]
    fn camera_recentering_starts_after_one_point_two_seconds_of_moving_without_look() {
        let mut player = Player::default();
        player.controls(
            InputState {
                look_dx: 1.0,
                ..InputState::default()
            },
            0,
            0,
        );
        let camera_yaw = player.camera_yaw;
        let input = InputState {
            move_y: -1.0,
            ..InputState::default()
        };
        for _ in 0..90 {
            player.controls(input, 0, 0);
        }
        assert!((player.camera_yaw - camera_yaw).abs() > 0.01);
    }

    #[test]
    fn camera_stays_above_ground_through_jump_landing_and_arm_shortening() {
        let mut player = Player::default();
        player.camera_yaw = 0.0;
        player.look(0.0, -1.0);
        player.arm = 7.2;

        for [x, z] in [
            [0.0, 0.0],
            [crate::world::COURT_CENTER[0], crate::world::COURT_CENTER[2]],
        ] {
            for height in [0.0, 0.75, 1.5, 0.75, 0.0] {
                player.pos = [x, height, z];
                let (pivot, direction, desired) = player.camera_geometry(true);
                let hit = crate::world::camera_hit(pivot, direction, desired, true);
                let camera = player.camera_slot(true, hit, true);

                assert!(
                    camera[1] >= crate::world::CAMERA_GROUND_CLEARANCE - 1e-4,
                    "camera dropped below ground clearance at position {:?}: y={}",
                    player.pos,
                    camera[1]
                );
            }
        }

        let camera = player.camera_slot(true, Some(1.5), true);
        assert!(camera[1] >= crate::world::CAMERA_GROUND_CLEARANCE - 1e-4);
    }
}

pub struct ShotHits {
    pub banana: bool,
    pub coconut: bool,
    pub hostile_damage: f32,
    pub save_flags: u32,
}

impl crate::Sim {
    pub(super) fn step_shots(&mut self, boss: Option<[f32; 3]>) -> ShotHits {
        let mut hits = ShotHits {
            banana: false,
            coconut: false,
            hostile_damage: 0.0,
            save_flags: 0,
        };
        for index in 0..self.shots.len() {
            let shot = &mut self.shots[index];
            shot.tick();
            if !shot.active() || shot.landed {
                continue;
            }
            if shot.kind >= 5 {
                if distance(shot.pos, self.player.pos) < 0.75
                    && (shot.pos[1] - self.player.pos[1] - 0.8).abs() < 0.9
                {
                    let damage: f32 = match shot.kind {
                        5 => 10.0,
                        6 => 15.0,
                        _ => 20.0,
                    };
                    hits.hostile_damage = hits.hostile_damage.max(damage);
                    shot.land();
                }
                continue;
            }
            if boss.is_some_and(|point| {
                distance(shot.pos, point) <= 1.5 && shot.pos[1] - point[1] < 3.6
            }) {
                hits.banana |= shot.kind == 1;
                hits.coconut |= shot.kind == 4;
                shot.land();
                continue;
            }
            let monkey = self.monkeys.monkeys().iter().position(|monkey| {
                monkey.active
                    && distance(shot.pos, monkey.position) <= 0.7
                    && (shot.pos[1] - monkey.position[1] - 0.6).abs() < 0.9
            });
            if let Some(slot) = monkey {
                shot.land();
                hits.save_flags |= self.clear_monkey(slot);
            }
        }
        hits
    }
}
