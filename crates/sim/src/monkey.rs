pub const MAX_MONKEYS: usize = 12;
pub const BOUNTY_COUNT: usize = 3;
pub const HELPER_START: usize = 3;
pub const HELPER_COUNT: usize = 3;
pub const ROAMER_START: usize = 6;
pub const ROAMER_COUNT: usize = MAX_MONKEYS - ROAMER_START;

const DETECT_RADIUS: f32 = 13.0;
const GREED_DETECT_RADIUS: f32 = 17.0;
const FTUE_CHASE_DISTANCE_MIN: f32 = 15.0;
const FTUE_CHASE_DISTANCE_MAX: f32 = 40.0;
const MAX_AMBIENT_ENGAGED: usize = 2;
const CHASE_SPEED: f32 = 4.8;
const BOSS_HELPER_CHASE_SPEED: f32 = 6.4;
const MELEE_RANGE: f32 = 1.35;
const MELEE_COOLDOWN: f32 = 1.4;
const MELEE_WINDUP: f32 = 0.35;
const SEPARATION_RADIUS: f32 = 1.6;
const LOSE_AGGRO_DISTANCE: f32 = 26.0;
const ROAMER_HIBERNATE_DISTANCE: f32 = 70.0;
const SAFE_ZONE_STANDOFF: f32 = 0.42;

#[derive(Clone, Copy)]
enum OpeningChase {
    WaitingForDistance,
    Only(usize),
    Unrestricted,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MonkeyKind {
    Bounty { bounty_id: u8 },
    BossHelper,
    Roamer,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MonkeyState {
    Inactive,
    Idle,
    Alert,
    Chase,
    Melee,
    BoundaryHalt,
    Distracted,
    Stunned,
    AntiCheeseLob,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MonkeyStun {
    Blaster,
    Megaphone,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct SafeZone2d {
    pub cx: f32,
    pub cz: f32,
    pub hx: f32,
    pub hz: f32,
    pub cos_y: f32,
    pub sin_y: f32,
    pub y_min: f32,
    pub y_max: f32,
}

impl SafeZone2d {
    pub fn contains(self, position: [f32; 3]) -> bool {
        let local = self.local_position(position);
        local[0].abs() <= self.hx
            && local[1].abs() <= self.hz
            && position[1] >= self.y_min
            && position[1] <= self.y_max
    }

    fn local_position(self, position: [f32; 3]) -> [f32; 2] {
        let dx = position[0] - self.cx;
        let dz = position[2] - self.cz;
        [
            self.cos_y * dx - self.sin_y * dz,
            self.sin_y * dx + self.cos_y * dz,
        ]
    }

    fn world_position(self, local_x: f32, local_z: f32) -> [f32; 2] {
        [
            self.cx + local_x * self.cos_y + local_z * self.sin_y,
            self.cz - local_x * self.sin_y + local_z * self.cos_y,
        ]
    }
}

impl From<crate::world::Obb2d> for SafeZone2d {
    fn from(zone: crate::world::Obb2d) -> Self {
        Self {
            cx: zone.cx,
            cz: zone.cz,
            hx: zone.hx,
            hz: zone.hz,
            cos_y: zone.cos_y,
            sin_y: zone.sin_y,
            y_min: zone.y_min,
            y_max: zone.y_max,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MonkeyInput {
    pub player_position: [f32; 3],
    pub coins_carried: u32,
    pub player_in_safe_zone: bool,
    pub decoy_position: Option<[f32; 3]>,
    pub roamer_rehome_positions: [[f32; 3]; ROAMER_COUNT],
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MonkeyAttack {
    pub slot: u8,
    pub target_position: [f32; 3],
    pub damage: f32,
    pub kind: MonkeyAttackKind,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MonkeyAttackKind {
    Melee,
    AntiCheeseLob,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum MonkeyEvent {
    Attack(MonkeyAttack),
    Chatter { slot: u8, position: [f32; 3] },
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct MonkeyStepOutput {
    pub events: [Option<MonkeyEvent>; MAX_MONKEYS],
    pub event_count: u8,
    pub active_count: u8,
    pub anti_cheese_warn: bool,
}

impl MonkeyStepOutput {
    fn new() -> Self {
        Self {
            events: [None; MAX_MONKEYS],
            event_count: 0,
            active_count: 0,
            anti_cheese_warn: false,
        }
    }

    fn push(&mut self, event: MonkeyEvent) {
        let index = self.event_count as usize;
        if index < self.events.len() {
            self.events[index] = Some(event);
            self.event_count += 1;
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Monkey {
    pub kind: MonkeyKind,
    pub state: MonkeyState,
    pub active: bool,
    pub position: [f32; 3],
    pub yaw: f32,
    patrol_anchor: [f32; 3],
    patrol_target: [f32; 3],
    hibernating: bool,
    state_timer: f32,
    attack_cooldown: f32,
    elevation_timer: f32,
    distraction_target: [f32; 3],
    distraction_eating: bool,
    chatter_timer: f32,
    pace_direction: f32,
}

impl Monkey {
    fn new(slot: usize, bounties_cleared: u8) -> Self {
        let kind = if slot < BOUNTY_COUNT {
            MonkeyKind::Bounty {
                bounty_id: slot as u8,
            }
        } else if slot < ROAMER_START {
            MonkeyKind::BossHelper
        } else {
            MonkeyKind::Roamer
        };
        let active = match kind {
            MonkeyKind::Bounty { bounty_id } => bounty_id >= bounties_cleared,
            MonkeyKind::BossHelper | MonkeyKind::Roamer => false,
        };
        let position = [0.0; 3];
        Self {
            kind,
            state: if active {
                MonkeyState::Idle
            } else {
                MonkeyState::Inactive
            },
            active,
            position,
            yaw: 0.0,
            patrol_anchor: position,
            patrol_target: position,
            hibernating: false,
            state_timer: 0.0,
            attack_cooldown: 0.0,
            elevation_timer: 0.0,
            distraction_target: position,
            distraction_eating: false,
            chatter_timer: 8.0 + (slot % 9) as f32,
            pace_direction: if slot % 2 == 0 { 1.0 } else { -1.0 },
        }
    }

    fn reset_idle(&mut self) {
        self.state = MonkeyState::Idle;
        self.state_timer = 0.0;
        self.elevation_timer = 0.0;
        self.distraction_eating = false;
        self.patrol_target = self.patrol_anchor;
    }

    fn chase_speed(&self) -> f32 {
        match self.kind {
            MonkeyKind::Roamer | MonkeyKind::Bounty { .. } => CHASE_SPEED,
            MonkeyKind::BossHelper => BOSS_HELPER_CHASE_SPEED,
        }
    }
}

#[derive(Clone, Copy)]
struct MonkeySample {
    position: [f32; 3],
    active: bool,
}

pub struct MonkeySystem {
    monkeys: [Monkey; MAX_MONKEYS],
    bounties_cleared: u8,
    opening_chase_released: bool,
    opening_chase_slot: Option<usize>,
}

impl MonkeySystem {
    pub fn new(bounties_cleared: u8) -> Self {
        let bounties_cleared = bounties_cleared.min(BOUNTY_COUNT as u8);
        Self {
            monkeys: core::array::from_fn(|slot| Monkey::new(slot, bounties_cleared)),
            bounties_cleared,
            opening_chase_released: false,
            opening_chase_slot: None,
        }
    }

    pub fn release_opening_chase(&mut self) {
        self.opening_chase_released = true;
    }

    pub fn monkeys(&self) -> &[Monkey; MAX_MONKEYS] {
        &self.monkeys
    }

    pub fn bounties_cleared(&self) -> u8 {
        self.bounties_cleared
    }

    pub fn configure_bounty(
        &mut self,
        bounty_id: u8,
        position: [f32; 3],
        patrol_anchor: [f32; 3],
    ) -> bool {
        let slot = bounty_id as usize;
        if slot >= BOUNTY_COUNT || bounty_id < self.bounties_cleared {
            return false;
        }
        let monkey = &mut self.monkeys[slot];
        monkey.position = position;
        monkey.patrol_anchor = patrol_anchor;
        monkey.active = true;
        monkey.hibernating = false;
        monkey.reset_idle();
        monkey.patrol_target = patrol_bin(position);
        true
    }

    pub fn configure_roamer(&mut self, roamer_id: u8, position: [f32; 3]) -> bool {
        let roamer_id = roamer_id as usize;
        if roamer_id >= ROAMER_COUNT {
            return false;
        }
        let monkey = &mut self.monkeys[ROAMER_START + roamer_id];
        monkey.position = position;
        monkey.patrol_anchor = position;
        monkey.active = true;
        monkey.hibernating = false;
        monkey.reset_idle();
        monkey.patrol_target = patrol_bin(position);
        true
    }

    pub fn set_patrol_anchor(&mut self, slot: u8, anchor: [f32; 3]) -> bool {
        let Some(monkey) = self.monkeys.get_mut(slot as usize) else {
            return false;
        };
        if !monkey.active || matches!(monkey.kind, MonkeyKind::BossHelper) {
            return false;
        }
        monkey.patrol_anchor = anchor;
        true
    }

    pub fn configure_helpers(&mut self, positions: [[f32; 3]; HELPER_COUNT], active_count: u8) {
        let active_count = active_count.min(HELPER_COUNT as u8) as usize;
        for index in 0..HELPER_COUNT {
            let monkey = &mut self.monkeys[HELPER_START + index];
            monkey.position = positions[index];
            monkey.patrol_anchor = positions[index];
            monkey.patrol_target = patrol_bin(positions[index]);
            monkey.active = index < active_count;
            monkey.hibernating = false;
            monkey.state = if monkey.active {
                MonkeyState::Idle
            } else {
                MonkeyState::Inactive
            };
            monkey.state_timer = 0.0;
        }
    }

    pub fn clear_bounty(&mut self, bounty_id: u8) -> bool {
        if bounty_id != self.bounties_cleared || bounty_id >= BOUNTY_COUNT as u8 {
            return false;
        }
        let monkey = &mut self.monkeys[bounty_id as usize];
        if !monkey.active {
            return false;
        }
        monkey.active = false;
        monkey.state = MonkeyState::Inactive;
        self.bounties_cleared += 1;
        true
    }

    pub fn clear_helper(&mut self, slot: u8) -> bool {
        let slot = slot as usize;
        if !(HELPER_START..HELPER_START + HELPER_COUNT).contains(&slot) {
            return false;
        }
        let monkey = &mut self.monkeys[slot];
        if !monkey.active {
            return false;
        }
        monkey.active = false;
        monkey.state = MonkeyState::Inactive;
        true
    }

    pub fn apply_stun(&mut self, slot: u8, stun: MonkeyStun) -> bool {
        let Some(monkey) = self.monkeys.get_mut(slot as usize) else {
            return false;
        };
        if !monkey.active {
            return false;
        }
        monkey.state = MonkeyState::Stunned;
        monkey.state_timer = match stun {
            MonkeyStun::Blaster => 1.5,
            MonkeyStun::Megaphone => 3.0,
        };
        monkey.elevation_timer = 0.0;
        true
    }

    pub fn step(&mut self, dt: f32, input: MonkeyInput, safe_zone: SafeZone2d) -> MonkeyStepOutput {
        self.step_with_collision(dt, input, safe_zone, |_, desired| desired)
    }

    pub fn step_with_collision<F>(
        &mut self,
        dt: f32,
        input: MonkeyInput,
        safe_zone: SafeZone2d,
        mut resolve_movement: F,
    ) -> MonkeyStepOutput
    where
        F: FnMut([f32; 3], [f32; 3]) -> [f32; 3],
    {
        let dt = if dt.is_finite() {
            dt.clamp(0.0, 0.05)
        } else {
            0.0
        };
        let mut rehomed = [false; ROAMER_COUNT];
        for roamer_id in 0..ROAMER_COUNT {
            let monkey = &mut self.monkeys[ROAMER_START + roamer_id];
            let rehome = input.roamer_rehome_positions[roamer_id];
            let rehome_near =
                horizontal_distance(rehome, input.player_position) <= ROAMER_HIBERNATE_DISTANCE;
            if monkey.hibernating {
                if rehome_near {
                    monkey.position = rehome;
                    monkey.patrol_anchor = rehome;
                    monkey.active = true;
                    monkey.hibernating = false;
                    monkey.reset_idle();
                    monkey.patrol_target = patrol_bin(rehome);
                    rehomed[roamer_id] = true;
                }
            } else if monkey.active
                && horizontal_distance(monkey.position, input.player_position)
                    > ROAMER_HIBERNATE_DISTANCE
            {
                if rehome_near {
                    monkey.position = rehome;
                    monkey.patrol_anchor = rehome;
                    monkey.reset_idle();
                    monkey.patrol_target = patrol_bin(rehome);
                    rehomed[roamer_id] = true;
                } else {
                    monkey.active = false;
                    monkey.hibernating = true;
                    monkey.state = MonkeyState::Inactive;
                    monkey.state_timer = 0.0;
                }
            }
        }
        let snapshots = core::array::from_fn(|index| MonkeySample {
            position: self.monkeys[index].position,
            active: self.monkeys[index].active,
        });
        let ambient_engaged = self
            .monkeys
            .iter()
            .filter(|monkey| {
                monkey.active
                    && !matches!(monkey.kind, MonkeyKind::BossHelper)
                    && matches!(
                        monkey.state,
                        MonkeyState::Alert
                            | MonkeyState::Chase
                            | MonkeyState::Melee
                            | MonkeyState::BoundaryHalt
                            | MonkeyState::AntiCheeseLob
                    )
            })
            .count();
        let mut ambient_chase_slots = MAX_AMBIENT_ENGAGED.saturating_sub(ambient_engaged);
        let local_player = safe_zone.local_position(input.player_position);
        let player_distance_from_safe_zone = (local_player[0].abs() - safe_zone.hx)
            .max(0.0)
            .hypot((local_player[1].abs() - safe_zone.hz).max(0.0));
        let opening_chase = if self.opening_chase_released
            || player_distance_from_safe_zone > FTUE_CHASE_DISTANCE_MAX
        {
            OpeningChase::Unrestricted
        } else if player_distance_from_safe_zone < FTUE_CHASE_DISTANCE_MIN {
            OpeningChase::WaitingForDistance
        } else {
            let detect_radius = if input.coins_carried > 50 {
                GREED_DETECT_RADIUS
            } else {
                DETECT_RADIUS
            };
            if !input.player_in_safe_zone && !safe_zone.contains(input.player_position) {
                let eligible = |monkey: &Monkey| {
                    monkey.active
                        && monkey.state == MonkeyState::Idle
                        && horizontal_distance(monkey.position, input.player_position)
                            <= detect_radius
                };
                let opening_chase_slot = self.opening_chase_slot.or_else(|| {
                    let roamer = self
                        .monkeys
                        .iter()
                        .enumerate()
                        .skip(ROAMER_START)
                        .find(|(_, monkey)| {
                            eligible(monkey) && matches!(monkey.kind, MonkeyKind::Roamer)
                        })
                        .map(|(slot, _)| slot);
                    roamer.or_else(|| {
                        self.monkeys
                            .iter()
                            .enumerate()
                            .take(BOUNTY_COUNT)
                            .find(|(_, monkey)| {
                                eligible(monkey) && matches!(monkey.kind, MonkeyKind::Bounty { .. })
                            })
                            .map(|(slot, _)| slot)
                    })
                });
                if self.opening_chase_slot.is_none() {
                    self.opening_chase_slot = opening_chase_slot;
                }
                if let Some(slot) = opening_chase_slot {
                    OpeningChase::Only(slot)
                } else {
                    OpeningChase::WaitingForDistance
                }
            } else {
                OpeningChase::WaitingForDistance
            }
        };
        let mut output = MonkeyStepOutput::new();
        for slot in 0..MAX_MONKEYS {
            let monkey = &mut self.monkeys[slot];
            if !monkey.active {
                continue;
            }
            output.active_count += 1;
            if slot >= ROAMER_START && rehomed[slot - ROAMER_START] {
                continue;
            }
            let was_idle = monkey.state == MonkeyState::Idle;
            monkey.attack_cooldown = (monkey.attack_cooldown - dt).max(0.0);
            step_monkey(
                monkey,
                slot,
                dt,
                input,
                safe_zone,
                &snapshots,
                opening_chase,
                matches!(monkey.kind, MonkeyKind::BossHelper) || ambient_chase_slots > 0,
                &mut resolve_movement,
                &mut output,
            );
            if was_idle
                && monkey.state == MonkeyState::Alert
                && !matches!(monkey.kind, MonkeyKind::BossHelper)
            {
                ambient_chase_slots = ambient_chase_slots.saturating_sub(1);
            }
            if monkey.state == MonkeyState::AntiCheeseLob {
                output.anti_cheese_warn = true;
            }
        }
        if player_distance_from_safe_zone > FTUE_CHASE_DISTANCE_MAX {
            self.opening_chase_released = true;
        }
        output
    }
}

fn step_monkey(
    monkey: &mut Monkey,
    slot: usize,
    dt: f32,
    input: MonkeyInput,
    safe_zone: SafeZone2d,
    snapshots: &[MonkeySample; MAX_MONKEYS],
    opening_chase: OpeningChase,
    ambient_chase_available: bool,
    resolve_movement: &mut impl FnMut([f32; 3], [f32; 3]) -> [f32; 3],
    output: &mut MonkeyStepOutput,
) {
    let player_distance = horizontal_distance(monkey.position, input.player_position);
    let player_safe = input.player_in_safe_zone || safe_zone.contains(input.player_position);
    match monkey.state {
        MonkeyState::Inactive => {}
        MonkeyState::Idle => {
            let mut chatter_emitted = false;
            monkey.chatter_timer -= dt;
            if monkey.chatter_timer <= 0.0 {
                output.push(MonkeyEvent::Chatter {
                    slot: slot as u8,
                    position: monkey.position,
                });
                chatter_emitted = true;
                monkey.chatter_timer = 8.0 + (slot % 9) as f32;
            }
            if !player_safe {
                let detect_radius = if input.coins_carried > 50 {
                    GREED_DETECT_RADIUS
                } else {
                    DETECT_RADIUS
                };
                if let Some(decoy) = input.decoy_position {
                    if horizontal_distance(monkey.position, decoy) <= 11.0 {
                        start_distraction(monkey, decoy);
                        return;
                    }
                }
                let can_start_chase = match opening_chase {
                    OpeningChase::WaitingForDistance => false,
                    OpeningChase::Only(selected_slot) => slot == selected_slot,
                    OpeningChase::Unrestricted => true,
                } && (matches!(monkey.kind, MonkeyKind::BossHelper)
                    || ambient_chase_available);
                if player_distance <= detect_radius && can_start_chase {
                    face(monkey, input.player_position);
                    monkey.state = MonkeyState::Alert;
                    monkey.state_timer = 0.45;
                    if !chatter_emitted {
                        output.push(MonkeyEvent::Chatter {
                            slot: slot as u8,
                            position: monkey.position,
                        });
                    }
                    return;
                }
            }
            if monkey.state_timer > 0.0 {
                monkey.state_timer = (monkey.state_timer - dt).max(0.0);
                if monkey.state_timer > 0.0 {
                    return;
                }
                monkey.patrol_target =
                    if horizontal_distance(monkey.patrol_target, monkey.patrol_anchor) <= 0.5 {
                        patrol_bin(monkey.patrol_anchor)
                    } else {
                        monkey.patrol_anchor
                    };
            }
            if horizontal_distance(monkey.position, monkey.patrol_target) <= 0.5 {
                monkey.state_timer = 1.0;
                return;
            }
            if move_toward(
                monkey,
                monkey.patrol_target,
                1.2,
                dt,
                slot,
                snapshots,
                safe_zone,
                resolve_movement,
            ) {
                enter_boundary_halt(monkey);
            }
        }
        MonkeyState::Alert => {
            if player_safe {
                enter_boundary_halt(monkey);
                step_boundary_halt(
                    monkey,
                    slot,
                    dt,
                    true,
                    safe_zone,
                    snapshots,
                    resolve_movement,
                );
                return;
            }
            face(monkey, input.player_position);
            monkey.state_timer -= dt;
            if monkey.state_timer <= 0.0 {
                monkey.state = MonkeyState::Chase;
            }
        }
        MonkeyState::Chase => {
            if player_safe {
                enter_boundary_halt(monkey);
                step_boundary_halt(
                    monkey,
                    slot,
                    dt,
                    true,
                    safe_zone,
                    snapshots,
                    resolve_movement,
                );
                return;
            }
            if let Some(decoy) = input.decoy_position {
                if horizontal_distance(monkey.position, decoy) <= 11.0 {
                    start_distraction(monkey, decoy);
                    return;
                }
            }
            let elevated =
                input.player_position[1] - monkey.position[1] > 1.1 && player_distance < 9.0;
            if elevated {
                monkey.elevation_timer += dt;
                if monkey.elevation_timer >= 1.5 {
                    monkey.state = MonkeyState::AntiCheeseLob;
                    monkey.attack_cooldown = 2.5;
                    output.push(MonkeyEvent::Attack(MonkeyAttack {
                        slot: slot as u8,
                        target_position: input.player_position,
                        damage: 10.0,
                        kind: MonkeyAttackKind::AntiCheeseLob,
                    }));
                    return;
                }
            } else {
                monkey.elevation_timer = 0.0;
            }
            if player_distance > LOSE_AGGRO_DISTANCE {
                monkey.reset_idle();
                return;
            }
            if !elevated && player_distance <= MELEE_RANGE && monkey.attack_cooldown <= 0.0 {
                face(monkey, input.player_position);
                monkey.state = MonkeyState::Melee;
                monkey.state_timer = MELEE_WINDUP;
                return;
            }
            if move_toward(
                monkey,
                input.player_position,
                monkey.chase_speed(),
                dt,
                slot,
                snapshots,
                safe_zone,
                resolve_movement,
            ) {
                enter_boundary_halt(monkey);
                pace_boundary(monkey, slot, dt, safe_zone, resolve_movement);
            }
        }
        MonkeyState::Melee => {
            face(monkey, input.player_position);
            monkey.state_timer -= dt;
            if monkey.state_timer <= 0.0 {
                if !player_safe && player_distance <= MELEE_RANGE {
                    output.push(MonkeyEvent::Attack(MonkeyAttack {
                        slot: slot as u8,
                        target_position: input.player_position,
                        damage: 20.0,
                        kind: MonkeyAttackKind::Melee,
                    }));
                }
                monkey.attack_cooldown = MELEE_COOLDOWN;
                monkey.state = MonkeyState::Chase;
            }
        }
        MonkeyState::BoundaryHalt => {
            step_boundary_halt(
                monkey,
                slot,
                dt,
                player_safe,
                safe_zone,
                snapshots,
                resolve_movement,
            );
        }
        MonkeyState::Distracted => {
            if !monkey.distraction_eating {
                if let Some(decoy) = input.decoy_position {
                    monkey.distraction_target = decoy;
                } else {
                    monkey.reset_idle();
                    return;
                }
                if horizontal_distance(monkey.position, monkey.distraction_target) <= 0.7 {
                    monkey.distraction_eating = true;
                    monkey.state_timer = 4.5;
                } else if move_toward(
                    monkey,
                    monkey.distraction_target,
                    monkey.chase_speed(),
                    dt,
                    slot,
                    snapshots,
                    safe_zone,
                    resolve_movement,
                ) {
                    enter_boundary_halt(monkey);
                }
            } else {
                monkey.state_timer -= dt;
                if monkey.state_timer <= 0.0 {
                    monkey.reset_idle();
                }
            }
        }
        MonkeyState::Stunned => {
            monkey.state_timer -= dt;
            if monkey.state_timer <= 0.0 {
                monkey.reset_idle();
            }
        }
        MonkeyState::AntiCheeseLob => {
            if player_safe {
                enter_boundary_halt(monkey);
                step_boundary_halt(
                    monkey,
                    slot,
                    dt,
                    true,
                    safe_zone,
                    snapshots,
                    resolve_movement,
                );
                return;
            }
            if !elevated_for_lob(monkey.position, input.player_position) {
                monkey.state = MonkeyState::Chase;
                monkey.elevation_timer = 0.0;
                return;
            }
            if monkey.attack_cooldown <= 0.0 {
                output.push(MonkeyEvent::Attack(MonkeyAttack {
                    slot: slot as u8,
                    target_position: input.player_position,
                    damage: 10.0,
                    kind: MonkeyAttackKind::AntiCheeseLob,
                }));
                monkey.attack_cooldown = 2.5;
            }
        }
    }
}

fn start_distraction(monkey: &mut Monkey, target: [f32; 3]) {
    monkey.state = MonkeyState::Distracted;
    monkey.distraction_target = target;
    monkey.distraction_eating = false;
    monkey.state_timer = 0.0;
}

fn patrol_bin(anchor: [f32; 3]) -> [f32; 3] {
    crate::world::BOUNTY_BINS
        .into_iter()
        .min_by(|&left, &right| {
            horizontal_distance(left, anchor).total_cmp(&horizontal_distance(right, anchor))
        })
        .unwrap_or(anchor)
}

fn enter_boundary_halt(monkey: &mut Monkey) {
    monkey.state = MonkeyState::BoundaryHalt;
    monkey.state_timer = 0.0;
}

fn step_boundary_halt(
    monkey: &mut Monkey,
    slot: usize,
    dt: f32,
    player_safe: bool,
    safe_zone: SafeZone2d,
    snapshots: &[MonkeySample; MAX_MONKEYS],
    resolve_movement: &mut impl FnMut([f32; 3], [f32; 3]) -> [f32; 3],
) {
    if !player_safe {
        monkey.state = MonkeyState::Chase;
        monkey.state_timer = 0.0;
        return;
    }
    let target = boundary_target(monkey.position, safe_zone);
    if horizontal_distance(monkey.position, target) > 0.5 {
        move_toward(
            monkey,
            target,
            monkey.chase_speed(),
            dt,
            slot,
            snapshots,
            safe_zone,
            resolve_movement,
        );
        return;
    }
    if monkey.state_timer == 0.0 {
        monkey.state_timer = 3.0;
    }
    monkey.state_timer = (monkey.state_timer - dt).max(0.0);
    pace_boundary(monkey, slot, dt, safe_zone, resolve_movement);
    if monkey.state_timer == 0.0 {
        monkey.reset_idle();
    }
}

fn boundary_target(position: [f32; 3], zone: SafeZone2d) -> [f32; 3] {
    let local = zone.local_position(position);
    let candidates = [
        zone.world_position(
            -zone.hx - SAFE_ZONE_STANDOFF,
            local[1].clamp(-zone.hz, zone.hz),
        ),
        zone.world_position(
            zone.hx + SAFE_ZONE_STANDOFF,
            local[1].clamp(-zone.hz, zone.hz),
        ),
        zone.world_position(
            local[0].clamp(-zone.hx, zone.hx),
            -zone.hz - SAFE_ZONE_STANDOFF,
        ),
        zone.world_position(
            local[0].clamp(-zone.hx, zone.hx),
            zone.hz + SAFE_ZONE_STANDOFF,
        ),
    ];
    let [x, z] = candidates
        .into_iter()
        .min_by(|left, right| {
            let left_distance = (position[0] - left[0]).hypot(position[2] - left[1]);
            let right_distance = (position[0] - right[0]).hypot(position[2] - right[1]);
            left_distance.total_cmp(&right_distance)
        })
        .unwrap_or([position[0], position[2]]);
    [x, position[1], z]
}

fn move_toward(
    monkey: &mut Monkey,
    target: [f32; 3],
    speed: f32,
    dt: f32,
    slot: usize,
    snapshots: &[MonkeySample; MAX_MONKEYS],
    safe_zone: SafeZone2d,
    resolve_movement: &mut impl FnMut([f32; 3], [f32; 3]) -> [f32; 3],
) -> bool {
    let dx = target[0] - monkey.position[0];
    let dz = target[2] - monkey.position[2];
    let mut vx = dx;
    let mut vz = dz;
    let distance = (dx * dx + dz * dz).sqrt();
    if distance > f32::EPSILON {
        vx /= distance;
        vz /= distance;
    } else {
        vx = 0.0;
        vz = 0.0;
    }
    for (other_slot, other) in snapshots.iter().enumerate() {
        if other_slot == slot || !other.active {
            continue;
        }
        let away_x = monkey.position[0] - other.position[0];
        let away_z = monkey.position[2] - other.position[2];
        let other_distance = (away_x * away_x + away_z * away_z).sqrt();
        if other_distance > 0.001 && other_distance < SEPARATION_RADIUS {
            let force = (SEPARATION_RADIUS - other_distance) / SEPARATION_RADIUS;
            vx += away_x / other_distance * force;
            vz += away_z / other_distance * force;
        }
    }
    let magnitude = (vx * vx + vz * vz).sqrt();
    if magnitude <= f32::EPSILON {
        return false;
    }
    vx /= magnitude;
    vz /= magnitude;
    monkey.yaw = vx.atan2(vz);
    let step = speed * dt;
    let desired = [
        monkey.position[0] + vx * step,
        monkey.position[1],
        monkey.position[2] + vz * step,
    ];
    let next = resolve_movement(monkey.position, desired);
    if safe_zone.contains(next) && !safe_zone.contains(monkey.position) {
        return true;
    }
    monkey.position = next;
    false
}

fn pace_boundary(
    monkey: &mut Monkey,
    slot: usize,
    dt: f32,
    zone: SafeZone2d,
    resolve_movement: &mut impl FnMut([f32; 3], [f32; 3]) -> [f32; 3],
) {
    let local = zone.local_position(monkey.position);
    let edges = [
        (local[0] + zone.hx).abs(),
        (local[0] - zone.hx).abs(),
        (local[1] + zone.hz).abs(),
        (local[1] - zone.hz).abs(),
    ];
    let edge = edges
        .iter()
        .enumerate()
        .min_by(|left, right| left.1.total_cmp(right.1))
        .map(|(index, _)| index)
        .unwrap_or(slot % 4);
    let step = 1.2 * dt * monkey.pace_direction;
    let (axis, minimum, maximum) = if edge < 2 {
        (1, -zone.hz, zone.hz)
    } else {
        (0, -zone.hx, zone.hx)
    };
    let next = local[axis] + step;
    if next < minimum || next > maximum {
        monkey.pace_direction = -monkey.pace_direction;
        return;
    }
    let mut target = local;
    target[axis] = next;
    let [x, z] = zone.world_position(target[0], target[1]);
    let desired = [x, monkey.position[1], z];
    let resolved = resolve_movement(monkey.position, desired);
    if zone.contains(resolved) && !zone.contains(monkey.position) {
        return;
    }
    monkey.position = resolved;
}

fn elevated_for_lob(monkey_position: [f32; 3], player_position: [f32; 3]) -> bool {
    player_position[1] - monkey_position[1] > 1.1
        && horizontal_distance(monkey_position, player_position) < 11.0
}

fn face(monkey: &mut Monkey, target: [f32; 3]) {
    let dx = target[0] - monkey.position[0];
    let dz = target[2] - monkey.position[2];
    if dx * dx + dz * dz > f32::EPSILON {
        monkey.yaw = dx.atan2(dz);
    }
}

fn horizontal_distance(left: [f32; 3], right: [f32; 3]) -> f32 {
    let dx = left[0] - right[0];
    let dz = left[2] - right[2];
    (dx * dx + dz * dz).sqrt()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn input(player_position: [f32; 3]) -> MonkeyInput {
        MonkeyInput {
            player_position,
            coins_carried: 0,
            player_in_safe_zone: false,
            decoy_position: None,
            roamer_rehome_positions: [[0.0; 3]; ROAMER_COUNT],
        }
    }

    fn safe_zone() -> SafeZone2d {
        SafeZone2d {
            cx: 0.0,
            cz: 0.0,
            hx: 2.0,
            hz: 2.0,
            cos_y: 1.0,
            sin_y: 0.0,
            y_min: -0.5,
            y_max: 3.1,
        }
    }

    #[test]
    fn cleared_bounties_resume_from_saved_count_and_helpers_keep_reserved_slots() {
        let mut system = MonkeySystem::new(2);
        assert!(!system.monkeys()[0].active);
        assert!(!system.monkeys()[1].active);
        assert!(system.monkeys()[2].active);
        system.configure_helpers([[20.0, 0.0, 0.0], [21.0, 0.0, 0.0], [22.0, 0.0, 0.0]], 3);
        assert!(system.monkeys()[3..6].iter().all(|monkey| monkey.active));
        assert!(system.clear_bounty(2));
        assert_eq!(system.bounties_cleared(), 3);
    }

    #[test]
    fn ordinary_chase_speed_has_a_clear_run_margin_and_keeps_helper_speed() {
        let bounty = Monkey::new(0, 0);
        let helper = Monkey::new(HELPER_START, 0);
        let roamer = Monkey::new(ROAMER_START, 3);

        assert_eq!(bounty.chase_speed(), 4.8);
        assert_eq!(roamer.chase_speed(), 4.8);
        assert!((6.75 - bounty.chase_speed() - 1.95).abs() < 1e-5);
        assert_eq!(helper.chase_speed(), 6.4);
    }

    #[test]
    fn only_regular_roamers_rehome_beyond_seventy_meters() {
        let mut system = MonkeySystem::new(0);
        assert!(system.configure_bounty(0, [100.0, 0.0, 0.0], [100.0, 0.0, 0.0]));
        assert!(system.configure_roamer(0, [100.0, 0.0, 0.0]));
        let mut state = input([0.0; 3]);
        state.roamer_rehome_positions[0] = [10.0, 0.0, 0.0];
        system.step(0.016, state, safe_zone());
        assert!(horizontal_distance(system.monkeys()[0].position, state.player_position) > 70.0);
        assert_eq!(system.monkeys()[ROAMER_START].position, [10.0, 0.0, 0.0]);
        assert!(system.monkeys()[0].active);
    }

    #[test]
    fn safe_zone_halt_moves_chasing_monkeys_to_the_lawn_edge() {
        let mut system = MonkeySystem::new(3);
        assert!(system.configure_roamer(0, [10.0, 0.0, 0.0]));
        system.monkeys[ROAMER_START].state = MonkeyState::Chase;
        let mut state = input([0.0; 3]);
        state.player_in_safe_zone = true;
        for _ in 0..50 {
            system.step(0.05, state, safe_zone());
        }
        let monkey = system.monkeys()[ROAMER_START];
        assert_eq!(monkey.state, MonkeyState::BoundaryHalt);
        assert!((monkey.position[0] - 2.42).abs() < 0.5);
        assert!(!safe_zone().contains(monkey.position));
    }

    #[test]
    fn safe_zone_player_does_not_retrigger_idle_monkey_aggro() {
        let mut system = MonkeySystem::new(3);
        assert!(system.configure_roamer(0, [3.0, 0.0, 0.0]));
        let mut state = input([0.0; 3]);
        state.player_in_safe_zone = true;
        system.step(0.05, state, safe_zone());
        assert_eq!(system.monkeys()[ROAMER_START].state, MonkeyState::Idle);
    }

    #[test]
    fn distant_roamers_hibernate_until_their_anchor_is_within_seventy_meters() {
        let mut system = MonkeySystem::new(3);
        assert!(system.configure_roamer(0, [100.0, 0.0, 0.0]));
        let mut state = input([0.0; 3]);
        state.roamer_rehome_positions[0] = [100.0, 0.0, 0.0];
        system.step(0.05, state, safe_zone());
        assert!(!system.monkeys()[ROAMER_START].active);
        state.player_position = [40.0, 0.0, 0.0];
        system.step(0.05, state, safe_zone());
        assert!(system.monkeys()[ROAMER_START].active);
        assert!(
            horizontal_distance(
                system.monkeys()[ROAMER_START].position,
                state.player_position
            ) <= 70.0
        );
    }

    #[test]
    fn idle_roamers_walk_toward_their_nearest_trash_bin() {
        let mut system = MonkeySystem::new(3);
        let home = [25.0, 0.0, -15.0];
        assert!(system.configure_roamer(0, home));
        let state = input([25.0, 0.0, 20.0]);
        for _ in 0..30 {
            system.step(0.05, state, safe_zone());
        }
        assert!(horizontal_distance(system.monkeys()[ROAMER_START].position, home) > 1.0);
    }

    #[test]
    fn idle_roamers_return_to_their_lawn_anchor_after_rummaging() {
        let mut system = MonkeySystem::new(3);
        let home = [25.0, 0.0, -15.0];
        assert!(system.configure_roamer(0, home));
        let state = input([25.0, 0.0, 20.0]);
        let mut left_home = false;
        let mut returned_home = false;
        for _ in 0..200 {
            system.step(0.05, state, safe_zone());
            let gap = horizontal_distance(system.monkeys()[ROAMER_START].position, home);
            left_home |= gap > 1.0;
            if left_home && gap < 0.5 {
                returned_home = true;
                break;
            }
        }
        assert!(left_home && returned_home);
    }

    #[test]
    fn opening_chase_restriction_keeps_other_monkeys_idle_after_first_alert() {
        let mut system = MonkeySystem::new(0);
        assert!(system.configure_bounty(0, [20.0, 0.0, 2.0], [20.0, 0.0, 2.0]));
        assert!(system.configure_roamer(0, [20.0, 0.0, 0.0]));
        assert!(system.configure_roamer(1, [20.0, 0.0, 4.0]));
        let state = input([18.0, 0.0, 0.0]);

        system.step(0.05, state, safe_zone());
        assert_eq!(system.monkeys()[0].state, MonkeyState::Idle);
        assert_eq!(system.monkeys()[ROAMER_START].state, MonkeyState::Alert);
        assert_eq!(system.monkeys()[ROAMER_START + 1].state, MonkeyState::Idle);

        system.step(0.05, state, safe_zone());
        assert_eq!(system.monkeys()[0].state, MonkeyState::Idle);
        assert_eq!(system.monkeys()[ROAMER_START].state, MonkeyState::Alert);
        assert_eq!(system.monkeys()[ROAMER_START + 1].state, MonkeyState::Idle);
        assert!(!system.opening_chase_released);
    }

    #[test]
    fn opening_chase_uses_the_next_available_roamer_when_the_starter_is_out_of_range() {
        let mut system = MonkeySystem::new(0);
        assert!(system.configure_roamer(0, [40.0, 0.0, 0.0]));
        assert!(system.configure_roamer(1, [18.0, 0.0, 3.0]));
        let state = input([18.0, 0.0, 0.0]);

        system.step(0.05, state, safe_zone());

        assert_eq!(system.monkeys()[ROAMER_START].state, MonkeyState::Idle);
        assert_eq!(system.monkeys()[ROAMER_START + 1].state, MonkeyState::Alert);
        assert!(!system.opening_chase_released);
    }

    #[test]
    fn opening_chase_uses_a_bounty_when_no_roamer_is_nearby() {
        let mut system = MonkeySystem::new(0);
        assert!(system.configure_bounty(0, [18.0, 0.0, 2.0], [18.0, 0.0, 2.0]));
        let state = input([18.0, 0.0, 0.0]);

        system.step(0.05, state, safe_zone());
        assert_eq!(system.monkeys()[0].state, MonkeyState::Alert);
        assert!(system.monkeys()[ROAMER_START..]
            .iter()
            .all(|monkey| monkey.state == MonkeyState::Inactive));
        assert!(!system.opening_chase_released);
        assert!(system.clear_bounty(0));
        assert!(!system.opening_chase_released);
    }

    #[test]
    fn opening_chase_restriction_releases_beyond_the_ftue_distance() {
        let mut system = MonkeySystem::new(0);
        assert!(system.configure_bounty(0, [45.0, 0.0, 2.0], [45.0, 0.0, 2.0]));
        assert!(system.configure_roamer(0, [45.0, 0.0, 0.0]));
        assert!(system.configure_roamer(1, [45.0, 0.0, 3.0]));
        let state = input([50.0, 0.0, 0.0]);

        system.step(0.05, state, safe_zone());

        assert_eq!(system.monkeys()[0].state, MonkeyState::Alert);
        assert_eq!(system.monkeys()[ROAMER_START].state, MonkeyState::Alert);
        assert_eq!(system.monkeys()[ROAMER_START + 1].state, MonkeyState::Idle);
        assert!(system.opening_chase_released);
        assert!(system.clear_bounty(0));
        assert!(!system.monkeys()[0].active);
    }

    #[test]
    fn ambient_engagement_limit_does_not_restrict_boss_helpers() {
        let mut system = MonkeySystem::new(0);
        system.monkeys[0].state = MonkeyState::Chase;
        system.monkeys[1].state = MonkeyState::Chase;
        system.monkeys[0].position = [45.0, 0.0, 0.0];
        system.monkeys[1].position = [45.0, 0.0, 0.0];
        system.configure_helpers([[45.0, 0.0, 0.0]; HELPER_COUNT], HELPER_COUNT as u8);
        let state = input([50.0, 0.0, 0.0]);

        system.step(0.05, state, safe_zone());

        assert_eq!(system.monkeys()[0].state, MonkeyState::Chase);
        assert_eq!(system.monkeys()[1].state, MonkeyState::Chase);
        assert_eq!(system.monkeys()[HELPER_START].state, MonkeyState::Alert);
    }

    #[test]
    fn high_ground_triggers_lob_after_the_warning_hold() {
        let mut system = MonkeySystem::new(0);
        system.configure_roamer(0, [15.0, 0.0, 0.0]);
        let state = input([18.0, 2.0, 0.0]);
        let first = system.step(0.05, state, safe_zone());
        assert!(!first.anti_cheese_warn);
        let mut fired = false;
        for _ in 0..40 {
            let output = system.step(0.05, state, safe_zone());
            fired |= output.events.iter().flatten().any(|event| {
                matches!(event, MonkeyEvent::Attack(MonkeyAttack { kind: MonkeyAttackKind::AntiCheeseLob, damage, .. }) if *damage == 10.0)
            });
        }
        assert!(fired);
    }
}

use crate::{
    player::Shot,
    types::{distance, STEP_DT},
    world, Sim, SAVE_DIRTY,
};

const BOUNTY_ANCHORS: [[f32; 3]; 3] = [[32.0, 0.0, -17.0], [74.0, 0.0, -39.0], [117.0, 0.0, -39.5]];
const ROAMER_ANCHORS: [[f32; 3]; 6] = [
    [19.0, 0.0, -7.0],
    [43.0, 0.0, -25.0],
    [58.0, 0.0, -32.0],
    [85.0, 0.0, -43.0],
    [104.0, 0.0, -50.0],
    [145.0, 0.0, -62.0],
];

pub(super) fn spawn_monkeys(seed: u32, bounties: u8) -> MonkeySystem {
    let mut system = MonkeySystem::new(bounties);
    for (i, point) in BOUNTY_ANCHORS.into_iter().enumerate() {
        system.configure_bounty(i as u8, point, point);
    }
    for (i, mut point) in ROAMER_ANCHORS.into_iter().enumerate() {
        let jitter = (seed.rotate_right(i as u32 * 5) & 15) as f32 / 15.0;
        point[2] += jitter - 0.5;
        system.configure_roamer(i as u8, point);
    }
    system
}

impl Sim {
    pub(super) fn step_monkeys(&mut self, safe: bool, fire: u8, interact: bool) -> u32 {
        let pos = self.player.pos;
        let decoy = self
            .shots
            .iter()
            .find(|shot| shot.active() && shot.kind == 1 && shot.landed);
        let sealed = self.boss.sealed();
        let output = self.monkeys.step_with_collision(
            STEP_DT,
            MonkeyInput {
                player_position: pos,
                coins_carried: self.economy.carried,
                player_in_safe_zone: safe,
                decoy_position: decoy.map(|shot| shot.pos),
                roamer_rehome_positions: ROAMER_ANCHORS,
            },
            SafeZone2d::from(world::CAFE_SAFE_ZONE),
            |start, target| {
                let resolved = world::move_monkey(start, target, sealed);
                if world::is_safe(resolved) {
                    start
                } else {
                    resolved
                }
            },
        );
        let flags = self.monkey_tools(fire, interact, safe);
        for event in output.events.into_iter().flatten() {
            if self.player.dead > 0.0 {
                break;
            }
            match event {
                MonkeyEvent::Attack(attack)
                    if !self.monkeys.monkeys()[attack.slot as usize].active => {}
                MonkeyEvent::Attack(attack) if attack.kind == MonkeyAttackKind::Melee => {
                    let origin = self.monkeys.monkeys()[attack.slot as usize].position;
                    let within_reach =
                        distance(origin, pos) <= 1.35 && (origin[1] - pos[1]).abs() < 1.1;
                    if within_reach && self.damage_player(attack.damage, safe, true) {
                        self.reset_combat();
                    }
                }
                MonkeyEvent::Attack(attack) => {
                    let origin = self.monkeys.monkeys()[attack.slot as usize].position;
                    if let Some(slot) = self.shots.iter_mut().find(|slot| !slot.active()) {
                        *slot = Shot::lob(origin, attack.target_position, 5);
                    }
                }
                MonkeyEvent::Chatter { position, .. } => self.audio.emit(3, position),
            }
        }
        flags
    }

    fn monkey_tools(&mut self, fire: u8, interact: bool, safe: bool) -> u32 {
        if safe {
            return 0;
        }
        let mut dirty = 0;
        for (index, monkey) in (*self.monkeys.monkeys()).into_iter().enumerate() {
            if !monkey.active || (monkey.position[1] - self.player.pos[1]).abs() > 2.0 {
                continue;
            }
            let gap = distance(monkey.position, self.player.pos);
            let tool_hit = (fire == 2 && self.player.in_cone(monkey.position, 8.0))
                || (fire == 3 && gap <= 7.5);
            let can_tag = interact
                && gap <= 2.0
                && matches!(monkey.state, MonkeyState::Stunned | MonkeyState::Distracted);
            if tool_hit {
                self.monkeys.apply_stun(
                    index as u8,
                    if fire == 2 {
                        MonkeyStun::Blaster
                    } else {
                        MonkeyStun::Megaphone
                    },
                );
                if fire == 2 && gap > 0.01 {
                    let [x, y, z] = monkey.position;
                    let step = 4.0 * STEP_DT / gap;
                    let target = [
                        x + (x - self.player.pos[0]) * step,
                        y,
                        z + (z - self.player.pos[2]) * step,
                    ];
                    let moved = world::move_monkey(monkey.position, target, self.boss.sealed());
                    if !world::is_safe(moved) {
                        self.monkeys.monkeys[index].position = moved;
                    }
                }
            }
            let lured_to_bin = monkey.state == MonkeyState::Distracted
                && world::BOUNTY_BINS
                    .iter()
                    .any(|&bin| distance(bin, monkey.position) <= 1.35);
            if tool_hit || can_tag || lured_to_bin {
                dirty |= self.clear_monkey(index);
            }
        }
        dirty
    }

    pub(super) fn nearest_bounty(&self, pos: [f32; 3]) -> Option<[f32; 3]> {
        self.monkeys
            .monkeys()
            .iter()
            .filter(|monkey| monkey.active && matches!(monkey.kind, MonkeyKind::Bounty { .. }))
            .map(|monkey| monkey.position)
            .min_by(|&a, &b| distance(a, pos).total_cmp(&distance(b, pos)))
    }

    pub(super) fn clear_monkey(&mut self, slot: usize) -> u32 {
        let monkey = self.monkeys.monkeys()[slot];
        match monkey.kind {
            MonkeyKind::Bounty { bounty_id } if self.monkeys.clear_bounty(bounty_id) => {
                self.economy.bounties = self.monkeys.bounties_cleared();
                self.economy.carried = self.economy.carried.saturating_add(40);
                self.audio.emit(2, monkey.position);
                SAVE_DIRTY
            }
            MonkeyKind::BossHelper if self.monkeys.clear_helper(slot as u8) => {
                self.economy.add_mango(monkey.position);
                0
            }
            _ => 0,
        }
    }
}
