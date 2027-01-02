pub const BOSS_MAX_HP: f32 = 300.0;
pub const BOSS_RETREAT_SECONDS: f32 = 60.0;
pub const BOSS_REWARD_COINS: u32 = 500;
pub const BOSS_HELPER_COUNT: u8 = 3;
pub const BOSS_COURT_COCONUT_DAMAGE: f32 = 20.0;

const WAVE_ONE_FLOOR: f32 = 200.0;
const WAVE_TWO_FLOOR: f32 = 100.0;
const BOSS_LUNGE_RADIUS: f32 = 5.5;
const BOSS_DASH_SPEED: f32 = 11.5;
const BOSS_SHOCKWAVE_INNER_RADIUS: f32 = 2.0;
const BOSS_SHOCKWAVE_OUTER_RADIUS: f32 = 14.0;
const BOSS_SHOCKWAVE_SPEED: f32 = 7.5;
const BOSS_SHOCKWAVE_STAGGER: f32 = 0.7;
const BOSS_SHOCKWAVE_DURATION: f32 =
    (BOSS_SHOCKWAVE_OUTER_RADIUS - BOSS_SHOCKWAVE_INNER_RADIUS) / BOSS_SHOCKWAVE_SPEED;
const BOSS_RETREAT_CLIMB_SECONDS: f32 = 2.0;

#[repr(u8)]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BossPhase {
    Idle = 0,
    WaveOne = 1,
    RetreatOne = 11,
    WaveTwo = 2,
    RetreatTwo = 12,
    WaveThree = 3,
    Defeated = 99,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BossPlayerAttack {
    BananaDirectHit,
    WaterBlasterStream,
    MegaphoneBlast,
    CourtCoconutImpact,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BossMoveKind {
    LeapSlam,
    TrashBinToss,
    DoubleHoopDash,
    ShockwaveRing,
    CoconutVolley,
    ChestBeatCharge,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BossInput {
    pub player_position: [f32; 3],
    pub player_in_court: bool,
    pub shop_open: bool,
    pub bell_interact: bool,
    pub coins_total_banked: u32,
    pub bounties_cleared: u8,
    pub route_complete: bool,
    pub player_attack: Option<BossPlayerAttack>,
}

impl BossInput {
    fn bell_armed(self) -> bool {
        self.route_complete && (self.coins_total_banked >= 300 || self.bounties_cleared >= 3)
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BossTelegraph {
    pub kind: BossMoveKind,
    pub origin: [f32; 3],
    pub target: [f32; 3],
    pub windup_s: f32,
    pub radius: f32,
    pub lane_width: f32,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BossAttack {
    pub kind: BossMoveKind,
    pub origin: [f32; 3],
    pub target: [f32; 3],
    pub damage: f32,
    pub inner_radius: f32,
    pub outer_radius: f32,
    pub speed: f32,
    pub count: u8,
    pub stagger_s: f32,
    pub active_s: f32,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum BossEvent {
    PhaseChanged { phase: BossPhase, hp: f32 },
    Telegraph(BossTelegraph),
    Attack(BossAttack),
    HelpersRequested { count: u8 },
    ChestBeatInterrupted,
    Defeated { coin_reward: u32, free_skate: bool },
}

pub const BOSS_EVENT_CAPACITY: usize = 8;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct BossOutput {
    pub phase: BossPhase,
    pub hp: f32,
    pub hp_ratio: f32,
    pub position: [f32; 3],
    pub yaw: f32,
    pub gate_open: bool,
    pub shop_locked: bool,
    pub visible: bool,
    pub defeat_timer: f32,
    pub bell_armed: bool,
    pub retreat_seconds: u8,
    pub windup_ratio: f32,
    pub events: [Option<BossEvent>; BOSS_EVENT_CAPACITY],
    pub event_count: u8,
}

impl BossOutput {
    fn push(&mut self, event: BossEvent) {
        let index = self.event_count as usize;
        if index < self.events.len() {
            self.events[index] = Some(event);
            self.event_count += 1;
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum BossAction {
    Idle,
    Recovery,
    LeapWindup,
    TrashWindup,
    DashWindup,
    Pant,
    ChestBeatWindup,
    Stunned,
}

pub struct Boss {
    pub phase: BossPhase,
    pub hp: f32,
    court_center: [f32; 3],
    pub position: [f32; 3],
    pub yaw: f32,
    action: BossAction,
    action_timer: f32,
    action_duration: f32,
    attack_target: [f32; 3],
    retreat_origin: [f32; 3],
    retreat_climb_elapsed: f32,
    retreat_timer: f64,
    retreat_exited: bool,
    attack_serial: u32,
    pub(crate) visible: bool,
    pub(crate) defeat_timer: f32,
}

impl Boss {
    pub fn new(court_center: [f32; 3]) -> Self {
        let position = crate::world::modeled_far_hoop_rim(court_center);
        Self {
            phase: BossPhase::Idle,
            hp: BOSS_MAX_HP,
            court_center,
            position,
            yaw: crate::world::modeled_far_hoop_away_yaw(court_center),
            action: BossAction::Idle,
            action_timer: 0.0,
            action_duration: 0.0,
            attack_target: court_center,
            retreat_origin: position,
            retreat_climb_elapsed: BOSS_RETREAT_CLIMB_SECONDS,
            retreat_timer: 0.0,
            retreat_exited: false,
            attack_serial: 0,
            visible: true,
            defeat_timer: 0.0,
        }
    }

    pub fn restore_defeated(&mut self) {
        self.phase = BossPhase::Defeated;
        self.hp = 0.0;
        self.action = BossAction::Idle;
        self.action_timer = 0.0;
        self.retreat_timer = 0.0;
        self.visible = false;
        self.defeat_timer = 0.0;
    }

    pub fn step(&mut self, dt: f32, input: BossInput) -> BossOutput {
        let dt = if dt.is_finite() {
            dt.clamp(0.0, 0.05)
        } else {
            0.0
        };
        let mut output = self.output(input);
        if self.phase == BossPhase::Idle && input.bell_interact && input.bell_armed() {
            self.begin_wave(BossPhase::WaveOne, &mut output);
        } else if matches!(self.phase, BossPhase::RetreatOne | BossPhase::RetreatTwo)
            && input.bell_interact
            && input.route_complete
        {
            self.begin_next_wave(&mut output);
        }
        self.apply_player_attack(dt, input, &mut output);
        match self.phase {
            BossPhase::RetreatOne | BossPhase::RetreatTwo => {
                self.step_retreat(dt, input, &mut output);
            }
            BossPhase::WaveOne | BossPhase::WaveTwo | BossPhase::WaveThree => {
                self.step_attack(dt, input.player_position, &mut output);
            }
            BossPhase::Defeated => {
                self.defeat_timer = (self.defeat_timer - dt).max(0.0);
                self.visible = self.defeat_timer > 0.0;
            }
            BossPhase::Idle => {}
        }
        self.fill_snapshot(input, &mut output);
        output
    }

    fn output(&self, input: BossInput) -> BossOutput {
        BossOutput {
            phase: self.phase,
            hp: self.hp,
            hp_ratio: self.hp / BOSS_MAX_HP,
            position: self.position,
            yaw: self.yaw,
            gate_open: matches!(
                self.phase,
                BossPhase::Idle
                    | BossPhase::RetreatOne
                    | BossPhase::RetreatTwo
                    | BossPhase::Defeated
            ),
            shop_locked: matches!(
                self.phase,
                BossPhase::WaveOne | BossPhase::WaveTwo | BossPhase::WaveThree
            ),
            visible: self.visible,
            defeat_timer: self.defeat_timer,
            bell_armed: input.bell_armed(),
            retreat_seconds: self.retreat_timer.ceil().clamp(0.0, 60.0) as u8,
            windup_ratio: self.windup_ratio(),
            events: [None; BOSS_EVENT_CAPACITY],
            event_count: 0,
        }
    }

    fn begin_wave(&mut self, phase: BossPhase, output: &mut BossOutput) {
        self.phase = phase;
        self.position = self.court_center;
        self.retreat_origin = self.court_center;
        self.retreat_climb_elapsed = BOSS_RETREAT_CLIMB_SECONDS;
        self.hp = match phase {
            BossPhase::WaveOne => BOSS_MAX_HP,
            BossPhase::WaveTwo => WAVE_ONE_FLOOR,
            BossPhase::WaveThree => WAVE_TWO_FLOOR,
            BossPhase::Idle
            | BossPhase::RetreatOne
            | BossPhase::RetreatTwo
            | BossPhase::Defeated => self.hp,
        };
        self.action = BossAction::Idle;
        self.action_timer = 0.0;
        self.action_duration = 0.0;
        self.retreat_timer = 0.0;
        self.retreat_exited = false;
        self.attack_serial = 0;
        self.yaw = face_yaw(self.position, self.attack_target);
        output.push(BossEvent::PhaseChanged {
            phase: self.phase,
            hp: self.hp,
        });
        if phase == BossPhase::WaveTwo {
            output.push(BossEvent::HelpersRequested {
                count: BOSS_HELPER_COUNT,
            });
        }
    }

    fn begin_next_wave(&mut self, output: &mut BossOutput) {
        match self.phase {
            BossPhase::RetreatOne => self.begin_wave(BossPhase::WaveTwo, output),
            BossPhase::RetreatTwo => self.begin_wave(BossPhase::WaveThree, output),
            BossPhase::Idle
            | BossPhase::WaveOne
            | BossPhase::WaveTwo
            | BossPhase::WaveThree
            | BossPhase::Defeated => {}
        }
    }

    fn begin_retreat(&mut self, phase: BossPhase, player_in_court: bool, output: &mut BossOutput) {
        self.phase = phase;
        self.retreat_origin = self.position;
        self.retreat_climb_elapsed = 0.0;
        self.yaw = crate::world::modeled_far_hoop_away_yaw(self.court_center);
        self.retreat_timer = f64::from(BOSS_RETREAT_SECONDS);
        self.retreat_exited = !player_in_court;
        self.action = BossAction::Idle;
        self.action_timer = 0.0;
        self.action_duration = 0.0;
        output.push(BossEvent::PhaseChanged {
            phase: self.phase,
            hp: self.hp,
        });
    }

    fn apply_player_attack(&mut self, dt: f32, input: BossInput, output: &mut BossOutput) {
        if !matches!(
            self.phase,
            BossPhase::WaveOne | BossPhase::WaveTwo | BossPhase::WaveThree
        ) {
            return;
        }
        let Some(attack) = input.player_attack else {
            return;
        };
        let within_megaphone_range =
            horizontal_distance(self.position, input.player_position) <= 7.5;
        let chest_beat_interrupted = self.phase == BossPhase::WaveThree
            && self.action == BossAction::ChestBeatWindup
            && (attack == BossPlayerAttack::WaterBlasterStream
                || (attack == BossPlayerAttack::MegaphoneBlast && within_megaphone_range));
        let damage = match attack {
            BossPlayerAttack::BananaDirectHit if self.action == BossAction::Pant => 25.0,
            BossPlayerAttack::BananaDirectHit => 0.0,
            BossPlayerAttack::WaterBlasterStream if chest_beat_interrupted => 24.0 * dt,
            BossPlayerAttack::WaterBlasterStream => 12.0 * dt,
            BossPlayerAttack::MegaphoneBlast if within_megaphone_range => 35.0,
            BossPlayerAttack::MegaphoneBlast => 0.0,
            BossPlayerAttack::CourtCoconutImpact => BOSS_COURT_COCONUT_DAMAGE,
        };
        if chest_beat_interrupted {
            self.action = BossAction::Stunned;
            self.action_timer = 3.0;
            self.action_duration = 0.0;
            output.push(BossEvent::ChestBeatInterrupted);
        }
        if damage > 0.0 {
            if attack == BossPlayerAttack::BananaDirectHit {
                self.action = BossAction::Stunned;
                self.action_timer = 1.5;
                self.action_duration = 0.0;
            }
            self.damage(damage, input.player_in_court, output);
        }
    }

    fn damage(&mut self, damage: f32, player_in_court: bool, output: &mut BossOutput) {
        let floor = match self.phase {
            BossPhase::WaveOne => WAVE_ONE_FLOOR,
            BossPhase::WaveTwo => WAVE_TWO_FLOOR,
            BossPhase::WaveThree => 0.0,
            BossPhase::Idle
            | BossPhase::RetreatOne
            | BossPhase::RetreatTwo
            | BossPhase::Defeated => return,
        };
        self.hp = (self.hp - damage).max(floor);
        match self.phase {
            BossPhase::WaveOne if self.hp <= WAVE_ONE_FLOOR => {
                self.begin_retreat(BossPhase::RetreatOne, player_in_court, output);
            }
            BossPhase::WaveTwo if self.hp <= WAVE_TWO_FLOOR => {
                self.begin_retreat(BossPhase::RetreatTwo, player_in_court, output);
            }
            BossPhase::WaveThree if self.hp <= 0.0 => {
                self.phase = BossPhase::Defeated;
                self.hp = 0.0;
                self.action = BossAction::Idle;
                self.action_timer = 0.0;
                self.visible = true;
                self.defeat_timer = 2.0;
                output.push(BossEvent::PhaseChanged {
                    phase: BossPhase::Defeated,
                    hp: 0.0,
                });
                output.push(BossEvent::Defeated {
                    coin_reward: BOSS_REWARD_COINS,
                    free_skate: true,
                });
            }
            _ => {}
        }
    }

    fn step_retreat(&mut self, dt: f32, input: BossInput, output: &mut BossOutput) {
        self.step_retreat_climb(dt);
        if !input.player_in_court {
            self.retreat_exited = true;
        }
        if input.shop_open {
            return;
        }
        self.retreat_timer = (self.retreat_timer - f64::from(dt)).max(0.0);
        if self.retreat_timer <= 0.0 {
            if input.player_in_court && self.retreat_exited {
                self.begin_next_wave(output);
                return;
            }
            if !input.player_in_court {
                let floor = if self.phase == BossPhase::RetreatOne {
                    WAVE_ONE_FLOOR
                } else {
                    WAVE_TWO_FLOOR
                };
                self.hp = (self.hp + 10.0 * dt).min(floor);
            }
        }
    }

    fn step_retreat_climb(&mut self, dt: f32) {
        if self.retreat_climb_elapsed >= BOSS_RETREAT_CLIMB_SECONDS {
            self.position = crate::world::modeled_far_hoop_rim(self.court_center);
            return;
        }
        self.retreat_climb_elapsed =
            (self.retreat_climb_elapsed + dt).min(BOSS_RETREAT_CLIMB_SECONDS);
        let progress = self.retreat_climb_elapsed / BOSS_RETREAT_CLIMB_SECONDS;
        let eased = progress * progress * (3.0 - 2.0 * progress);
        let perch = crate::world::modeled_far_hoop_rim(self.court_center);
        self.position = std::array::from_fn(|axis| {
            self.retreat_origin[axis] + (perch[axis] - self.retreat_origin[axis]) * eased
        });
        self.yaw = crate::world::modeled_far_hoop_away_yaw(self.court_center);
    }

    fn step_attack(&mut self, dt: f32, player_position: [f32; 3], output: &mut BossOutput) {
        self.yaw = face_yaw(self.position, player_position);
        match self.action {
            BossAction::Idle => self.start_next_attack(player_position, output),
            BossAction::Recovery => {
                self.action_timer -= dt;
                if self.action_timer <= 0.0 {
                    self.action = BossAction::Idle;
                }
            }
            BossAction::LeapWindup => {
                self.action_timer -= dt;
                if self.action_timer <= 0.0 {
                    output.push(BossEvent::Attack(BossAttack {
                        kind: BossMoveKind::LeapSlam,
                        origin: self.position,
                        target: self.attack_target,
                        damage: 25.0,
                        inner_radius: 0.0,
                        outer_radius: BOSS_LUNGE_RADIUS,
                        speed: 0.0,
                        count: 1,
                        stagger_s: 0.0,
                        active_s: 0.0,
                    }));
                    self.action = BossAction::Pant;
                    self.action_timer = 2.5;
                    self.action_duration = 2.5;
                }
            }
            BossAction::TrashWindup => {
                self.action_timer -= dt;
                if self.action_timer <= 0.0 {
                    output.push(BossEvent::Attack(BossAttack {
                        kind: BossMoveKind::TrashBinToss,
                        origin: self.position,
                        target: self.attack_target,
                        damage: 20.0,
                        inner_radius: 0.0,
                        outer_radius: 0.0,
                        speed: 0.0,
                        count: 1,
                        stagger_s: 0.0,
                        active_s: 0.0,
                    }));
                    self.start_recovery(0.9);
                }
            }
            BossAction::DashWindup => {
                self.action_timer -= dt;
                if self.action_timer <= 0.0 {
                    output.push(BossEvent::Attack(BossAttack {
                        kind: BossMoveKind::DoubleHoopDash,
                        origin: self.position,
                        target: self.attack_target,
                        damage: 25.0,
                        inner_radius: 0.0,
                        outer_radius: 0.0,
                        speed: BOSS_DASH_SPEED,
                        count: 2,
                        stagger_s: 0.0,
                        active_s: 0.0,
                    }));
                    self.start_recovery(1.1);
                }
            }
            BossAction::Pant => {
                self.action_timer -= dt;
                if self.action_timer <= 0.0 {
                    self.start_recovery(0.7);
                }
            }
            BossAction::ChestBeatWindup => {
                self.action_timer -= dt;
                if self.action_timer <= 0.0 {
                    output.push(BossEvent::Attack(BossAttack {
                        kind: BossMoveKind::ChestBeatCharge,
                        origin: self.position,
                        target: self.attack_target,
                        damage: 0.0,
                        inner_radius: 0.0,
                        outer_radius: 0.0,
                        speed: 0.0,
                        count: 1,
                        stagger_s: 0.0,
                        active_s: 0.0,
                    }));
                    self.start_recovery(1.0);
                }
            }
            BossAction::Stunned => {
                self.action_timer -= dt;
                if self.action_timer <= 0.0 {
                    self.action = BossAction::Idle;
                }
            }
        }
    }

    fn start_next_attack(&mut self, player_position: [f32; 3], output: &mut BossOutput) {
        self.attack_target = player_position;
        let serial = self.attack_serial;
        self.attack_serial = self.attack_serial.wrapping_add(1);
        match self.phase {
            BossPhase::WaveOne if serial % 2 == 0 => {
                self.start_windup(BossAction::LeapWindup, 1.2);
                output.push(BossEvent::Telegraph(BossTelegraph {
                    kind: BossMoveKind::LeapSlam,
                    origin: self.position,
                    target: player_position,
                    windup_s: 1.2,
                    radius: BOSS_LUNGE_RADIUS,
                    lane_width: 0.0,
                }));
            }
            BossPhase::WaveOne => {
                self.start_windup(BossAction::TrashWindup, 0.8);
                output.push(BossEvent::Telegraph(BossTelegraph {
                    kind: BossMoveKind::TrashBinToss,
                    origin: self.position,
                    target: player_position,
                    windup_s: 0.8,
                    radius: 0.0,
                    lane_width: 1.5,
                }));
            }
            BossPhase::WaveTwo => {
                self.start_windup(BossAction::DashWindup, 0.9);
                output.push(BossEvent::Telegraph(BossTelegraph {
                    kind: BossMoveKind::DoubleHoopDash,
                    origin: self.position,
                    target: player_position,
                    windup_s: 0.9,
                    radius: 0.0,
                    lane_width: 1.8,
                }));
            }
            BossPhase::WaveThree if serial % 3 == 0 => {
                output.push(BossEvent::Telegraph(BossTelegraph {
                    kind: BossMoveKind::ShockwaveRing,
                    origin: self.position,
                    target: self.position,
                    windup_s: 0.0,
                    radius: BOSS_SHOCKWAVE_OUTER_RADIUS,
                    lane_width: 0.0,
                }));
                output.push(BossEvent::Attack(BossAttack {
                    kind: BossMoveKind::ShockwaveRing,
                    origin: self.position,
                    target: self.position,
                    damage: 20.0,
                    inner_radius: BOSS_SHOCKWAVE_INNER_RADIUS,
                    outer_radius: BOSS_SHOCKWAVE_OUTER_RADIUS,
                    speed: BOSS_SHOCKWAVE_SPEED,
                    count: 3,
                    stagger_s: BOSS_SHOCKWAVE_STAGGER,
                    active_s: BOSS_SHOCKWAVE_DURATION,
                }));
                self.start_recovery(1.4);
            }
            BossPhase::WaveThree if serial % 3 == 1 => {
                output.push(BossEvent::Telegraph(BossTelegraph {
                    kind: BossMoveKind::CoconutVolley,
                    origin: self.position,
                    target: player_position,
                    windup_s: 0.0,
                    radius: 0.0,
                    lane_width: 0.0,
                }));
                output.push(BossEvent::Attack(BossAttack {
                    kind: BossMoveKind::CoconutVolley,
                    origin: self.position,
                    target: player_position,
                    damage: 15.0,
                    inner_radius: 0.0,
                    outer_radius: 0.0,
                    speed: 0.0,
                    count: 5,
                    stagger_s: 0.0,
                    active_s: 0.0,
                }));
                self.start_recovery(1.0);
            }
            BossPhase::WaveThree => {
                self.start_windup(BossAction::ChestBeatWindup, 2.2);
                output.push(BossEvent::Telegraph(BossTelegraph {
                    kind: BossMoveKind::ChestBeatCharge,
                    origin: self.position,
                    target: player_position,
                    windup_s: 2.2,
                    radius: 6.5,
                    lane_width: 0.0,
                }));
            }
            BossPhase::Idle
            | BossPhase::RetreatOne
            | BossPhase::RetreatTwo
            | BossPhase::Defeated => {}
        }
    }

    fn start_windup(&mut self, action: BossAction, duration: f32) {
        self.action = action;
        self.action_timer = duration;
        self.action_duration = duration;
    }

    fn start_recovery(&mut self, duration: f32) {
        self.action = BossAction::Recovery;
        self.action_timer = duration;
        self.action_duration = 0.0;
    }

    pub(crate) fn windup_ratio(&self) -> f32 {
        if matches!(
            self.action,
            BossAction::LeapWindup
                | BossAction::TrashWindup
                | BossAction::DashWindup
                | BossAction::ChestBeatWindup
        ) {
            (1.0 - self.action_timer / self.action_duration).clamp(0.0, 1.0)
        } else {
            0.0
        }
    }

    fn fill_snapshot(&self, input: BossInput, output: &mut BossOutput) {
        output.phase = self.phase;
        output.hp = self.hp;
        output.hp_ratio = self.hp / BOSS_MAX_HP;
        output.position = self.position;
        output.yaw = self.yaw;
        output.gate_open = matches!(
            self.phase,
            BossPhase::Idle | BossPhase::RetreatOne | BossPhase::RetreatTwo | BossPhase::Defeated
        );
        output.shop_locked = matches!(
            self.phase,
            BossPhase::WaveOne | BossPhase::WaveTwo | BossPhase::WaveThree
        );
        output.visible = self.visible;
        output.defeat_timer = self.defeat_timer;
        output.bell_armed = input.bell_armed();
        output.retreat_seconds = self.retreat_timer.ceil().clamp(0.0, 60.0) as u8;
        output.windup_ratio = self.windup_ratio();
    }
}

fn horizontal_distance(left: [f32; 3], right: [f32; 3]) -> f32 {
    let dx = left[0] - right[0];
    let dz = left[2] - right[2];
    (dx * dx + dz * dz).sqrt()
}

fn face_yaw(origin: [f32; 3], target: [f32; 3]) -> f32 {
    let dx = target[0] - origin[0];
    let dz = target[2] - origin[2];
    if dx * dx + dz * dz > f32::EPSILON {
        dx.atan2(dz)
    } else {
        0.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn input() -> BossInput {
        BossInput {
            player_position: [5.0, 0.0, 0.0],
            player_in_court: true,
            shop_open: false,
            bell_interact: false,
            coins_total_banked: 0,
            bounties_cleared: 0,
            route_complete: true,
            player_attack: None,
        }
    }

    #[test]
    fn bell_unlock_starts_locked_wave_and_retreat_skip_requests_helpers() {
        let mut boss = Boss::new([0.0; 3]);
        let mut state = input();
        state.coins_total_banked = 300;
        state.bell_interact = true;
        let started = boss.step(0.05, state);
        assert_eq!(started.phase, BossPhase::WaveOne);
        assert!(!started.gate_open);
        assert!(started.shop_locked);

        for _ in 0..5 {
            state.bell_interact = false;
            state.player_attack = Some(BossPlayerAttack::CourtCoconutImpact);
            boss.step(0.05, state);
        }
        assert_eq!(boss.phase, BossPhase::RetreatOne);
        state.bell_interact = true;
        let wave_two = boss.step(0.05, state);
        assert_eq!(wave_two.phase, BossPhase::WaveTwo);
        assert_eq!(wave_two.position, [0.0; 3]);
        assert!(wave_two
            .events
            .iter()
            .flatten()
            .any(|event| { matches!(event, BossEvent::HelpersRequested { count: 3 }) }));
    }

    #[test]
    fn first_wave_cannot_start_before_the_route_checkpoint() {
        let mut boss = Boss::new([0.0; 3]);
        let mut state = input();
        state.coins_total_banked = 300;
        state.bell_interact = true;
        state.route_complete = false;
        let output = boss.step(0.05, state);

        assert_eq!(output.phase, BossPhase::Idle);
        assert!(!output.bell_armed);
    }

    #[test]
    fn bounty_threshold_still_unlocks_after_route_completion() {
        let mut boss = Boss::new([0.0; 3]);
        let mut state = input();
        state.bounties_cleared = 3;
        state.bell_interact = true;
        let output = boss.step(0.05, state);

        assert_eq!(output.phase, BossPhase::WaveOne);
        assert!(output.bell_armed);
    }

    #[test]
    fn retreat_countdown_pauses_for_shop_and_reentry_starts_next_wave() {
        let mut boss = Boss::new([0.0; 3]);
        let mut state = input();
        state.coins_total_banked = 300;
        state.bell_interact = true;
        boss.step(0.05, state);
        state.bell_interact = false;
        state.player_attack = Some(BossPlayerAttack::CourtCoconutImpact);
        for _ in 0..5 {
            boss.step(0.05, state);
        }
        state.player_attack = None;
        state.shop_open = true;
        let paused = boss.step(0.05, state);
        assert_eq!(paused.retreat_seconds, 60);
        state.shop_open = false;
        state.player_in_court = false;
        for _ in 0..1200 {
            boss.step(0.05, state);
        }
        state.player_in_court = true;
        let resumed = boss.step(0.05, state);
        assert_eq!(resumed.phase, BossPhase::WaveTwo);
        assert_eq!(resumed.position, [0.0; 3]);
    }

    #[test]
    fn idle_and_retreat_use_modeled_far_hoop_without_breaking_reentry_or_anti_stall() {
        let court_center = crate::world::COURT_CENTER;
        let perch = crate::world::modeled_far_hoop_rim(court_center);
        let mut boss = Boss::new(court_center);
        let mut state = input();
        state.coins_total_banked = 300;

        assert_eq!(boss.phase, BossPhase::Idle);
        assert_eq!(boss.position, perch);
        assert!(crate::world::is_in_court(boss.position));

        state.bell_interact = true;
        let wave_one = boss.step(0.05, state);
        assert_eq!(wave_one.phase, BossPhase::WaveOne);
        assert_eq!(wave_one.position, court_center);

        state.bell_interact = false;
        state.player_attack = Some(BossPlayerAttack::CourtCoconutImpact);
        let mut retreat = wave_one;
        for _ in 0..5 {
            retreat = boss.step(0.05, state);
        }
        assert_eq!(retreat.phase, BossPhase::RetreatOne);
        assert!(retreat.position[1] > court_center[1]);
        assert!(retreat.position[1] < perch[1]);
        assert!(!boss.sealed());

        state.player_attack = None;
        for _ in 0..39 {
            retreat = boss.step(0.05, state);
        }
        assert_eq!(retreat.position, perch);

        state.player_attack = Some(BossPlayerAttack::CourtCoconutImpact);
        let hp = boss.hp;
        boss.step(0.05, state);
        assert_eq!(boss.hp, hp);

        boss.hp = WAVE_ONE_FLOOR - 5.0;
        state.player_attack = None;
        state.player_in_court = false;
        for _ in 0..1200 {
            retreat = boss.step(0.05, state);
        }
        assert_eq!(retreat.phase, BossPhase::RetreatOne);
        assert_eq!(retreat.retreat_seconds, 0);
        assert_eq!(boss.hp, WAVE_ONE_FLOOR);
        assert_eq!(retreat.position, perch);

        state.player_in_court = true;
        let wave_two = boss.step(0.05, state);
        assert_eq!(wave_two.phase, BossPhase::WaveTwo);
        assert_eq!(wave_two.position, court_center);
        assert!(wave_two
            .events
            .iter()
            .flatten()
            .any(|event| matches!(event, BossEvent::HelpersRequested { count: 3 })));
    }

    #[test]
    fn pending_dash_cannot_move_boss_back_down_when_retreat_starts() {
        let mut sim = Sim::new(0);
        sim.boss.phase = BossPhase::WaveTwo;
        sim.boss.hp = WAVE_TWO_FLOOR + BOSS_COURT_COCONUT_DAMAGE;
        sim.boss.position = crate::world::COURT_CENTER;
        sim.arena_attacks.dash = Some(Dash {
            origin: sim.boss.position,
            end: [sim.boss.position[0] + 10.0, 0.0, sim.boss.position[2]],
            progress: 0.0,
            speed: BOSS_DASH_SPEED,
            damage: 25.0,
            hit: false,
        });

        sim.step_boss(false, 0, false, true, false);

        assert_eq!(sim.boss.phase, BossPhase::RetreatTwo);
        assert!(sim.boss.position[1] > crate::world::COURT_CENTER[1]);
        assert!(sim.arena_attacks.dash.is_none());
    }

    #[test]
    fn banana_needs_pant_and_boss_defeat_rewards_once() {
        let mut boss = Boss::new([0.0; 3]);
        let mut state = input();
        state.coins_total_banked = 300;
        state.bell_interact = true;
        boss.step(0.05, state);
        state.bell_interact = false;
        state.player_attack = Some(BossPlayerAttack::BananaDirectHit);
        let before = boss.hp;
        boss.step(0.05, state);
        assert_eq!(boss.hp, before);
        state.player_attack = Some(BossPlayerAttack::CourtCoconutImpact);
        for _ in 0..5 {
            boss.step(0.05, state);
        }
        state.player_attack = None;
        state.bell_interact = true;
        boss.step(0.05, state);
        state.bell_interact = false;
        for _ in 0..5 {
            state.player_attack = Some(BossPlayerAttack::CourtCoconutImpact);
            boss.step(0.05, state);
        }
        state.player_attack = None;
        state.bell_interact = true;
        boss.step(0.05, state);
        state.bell_interact = false;
        for _ in 0..5 {
            state.player_attack = Some(BossPlayerAttack::CourtCoconutImpact);
            let output = boss.step(0.05, state);
            if output.phase == BossPhase::Defeated {
                assert!(output.events.iter().flatten().any(|event| {
                    matches!(
                        event,
                        BossEvent::Defeated {
                            coin_reward: 500,
                            free_skate: true
                        }
                    )
                }));
                return;
            }
        }
        panic!();
    }
}

use crate::types::{distance, STEP_DT};

#[derive(Clone, Copy)]
struct Ring {
    center: [f32; 3],
    delay: f32,
    radius: f32,
    outer: f32,
    speed: f32,
    damage: f32,
    hit: bool,
}

#[derive(Clone, Copy)]
struct Dash {
    origin: [f32; 3],
    end: [f32; 3],
    progress: f32,
    speed: f32,
    damage: f32,
    hit: bool,
}

#[derive(Default)]
pub(crate) struct ArenaAttacks {
    pub(crate) telegraph: Option<BossTelegraph>,
    rings: [Option<Ring>; 3],
    dash: Option<Dash>,
}

impl ArenaAttacks {
    pub(crate) fn emit(&mut self, attack: BossAttack, pos: [f32; 3]) -> f32 {
        self.telegraph = None;
        match attack.kind {
            BossMoveKind::LeapSlam => {
                if distance(pos, attack.target) <= attack.outer_radius && pos[1] < 1.2 {
                    return attack.damage;
                }
            }
            BossMoveKind::ShockwaveRing => {
                for (i, slot) in self
                    .rings
                    .iter_mut()
                    .take(attack.count as usize)
                    .enumerate()
                {
                    *slot = Some(Ring {
                        center: attack.origin,
                        delay: i as f32 * attack.stagger_s,
                        radius: attack.inner_radius,
                        outer: attack.outer_radius,
                        speed: attack.speed,
                        damage: attack.damage,
                        hit: false,
                    });
                }
            }
            BossMoveKind::DoubleHoopDash => {
                let [x, _, z] = attack.target;
                if distance(attack.origin, attack.target) > 0.15 {
                    self.dash = Some(Dash {
                        origin: attack.origin,
                        end: [x, 0.0, z],
                        progress: 0.0,
                        speed: attack.speed,
                        damage: attack.damage,
                        hit: false,
                    });
                }
            }
            BossMoveKind::ChestBeatCharge if distance(pos, attack.origin) < 6.5 && pos[1] < 1.0 => {
                return 25.0;
            }
            _ => {}
        }
        0.0
    }

    pub(crate) fn tick(&mut self, player: [f32; 3], boss: &mut Boss) -> f32 {
        let mut damage: f32 = 0.0;
        for slot in &mut self.rings {
            let Some(ring) = slot else { continue };
            ring.delay -= STEP_DT;
            if ring.delay > 0.0 {
                continue;
            }
            let inner = ring.radius - 0.45;
            ring.radius += ring.speed * STEP_DT;
            let range = distance(player, ring.center);
            if !ring.hit && player[1] < 0.75 && (inner..=ring.radius + 0.45).contains(&range) {
                ring.hit = true;
                damage = damage.max(ring.damage);
            }
            if ring.radius >= ring.outer {
                *slot = None;
            }
        }
        if let Some(dash) = &mut self.dash {
            damage = damage.max(dash.tick(player, boss));
            if dash.progress >= 2.0 {
                self.dash = None;
            }
        }
        damage
    }

    pub(crate) fn transforms(&self, output: &mut [[f32; 8]], progress: f32) {
        output.fill([0.0; 8]);
        for (index, ring) in self.rings.iter().enumerate() {
            if let Some(ring) = ring.filter(|ring| ring.delay <= 0.0) {
                let [x, y, z] = ring.center;
                output[index] = [
                    x,
                    y,
                    z,
                    ring.radius - 0.45,
                    ring.radius + 0.45,
                    4.0,
                    ring.radius / ring.outer,
                    1.0,
                ];
            }
        }
        if let Some(mark) = self.telegraph {
            let [x, y, z] = mark.target;
            let extent = if mark.radius > 0.0 {
                mark.radius
            } else {
                distance(mark.origin, mark.target)
            };
            output[3] = [
                x,
                y,
                z,
                mark.lane_width,
                extent,
                mark.kind as u8 as f32 + 1.0,
                progress,
                1.0,
            ];
        }
    }
}

impl Dash {
    fn tick(&mut self, player: [f32; 3], boss: &mut Boss) -> f32 {
        let before = self.progress;
        self.progress = (before + self.speed * STEP_DT / distance(self.origin, self.end)).min(2.0);
        if before < 1.0 && self.progress >= 1.0 {
            self.hit = false;
        }
        let t = 1.0 - (self.progress - 1.0).abs();
        let previous = boss.position;
        boss.position =
            std::array::from_fn(|i| self.origin[i] + t * (self.end[i] - self.origin[i]));
        boss.yaw = face_yaw(previous, boss.position);
        if !self.hit && player[1] < 1.2 && distance(player, boss.position) < 1.8 {
            self.hit = true;
            self.damage
        } else {
            0.0
        }
    }
}

impl Boss {
    pub(crate) fn sealed(&self) -> bool {
        matches!(
            self.phase,
            BossPhase::WaveOne | BossPhase::WaveTwo | BossPhase::WaveThree
        )
    }

    pub(crate) fn retreat_seconds(&self) -> u8 {
        self.retreat_timer.ceil().clamp(0.0, 60.0) as u8
    }

    pub(crate) fn hp_ratio(&self) -> f32 {
        if self.phase == BossPhase::Idle {
            0.0
        } else {
            self.hp / BOSS_MAX_HP
        }
    }
}

use crate::{
    cafe::Context,
    helper_positions,
    itinerary::Itinerary,
    player::Shot,
    world::{self, BOSS_BELL},
    Sim, SAVE_DIRTY,
};

impl Sim {
    pub(super) fn step_boss(
        &mut self,
        ring: bool,
        fire: u8,
        banana: bool,
        coconut: bool,
        safe: bool,
    ) -> u32 {
        let ring = ring && self.bell_armed();
        if ring && !world::is_in_court(self.player.pos) {
            self.player.pos = world::COURT_ENTRY;
            self.player.velocity_y = 0.0;
        }
        let player = self.player.pos;
        let boss = self.boss.position;
        let attack = if coconut {
            Some(BossPlayerAttack::CourtCoconutImpact)
        } else if banana {
            Some(BossPlayerAttack::BananaDirectHit)
        } else if fire == 2 && self.player.in_cone(boss, 8.0) {
            Some(BossPlayerAttack::WaterBlasterStream)
        } else if fire == 3 && distance(player, boss) <= 7.5 {
            Some(BossPlayerAttack::MegaphoneBlast)
        } else {
            None
        };
        let output = self.boss.step(
            STEP_DT,
            BossInput {
                player_position: player,
                player_in_court: world::is_in_court(player),
                shop_open: false,
                bell_interact: ring,
                coins_total_banked: self.economy.total,
                bounties_cleared: self.economy.bounties,
                route_complete: Itinerary::from_progress(self.route_progress).complete(),
                player_attack: attack,
            },
        );
        let mut flags = 0;
        let mut damage = if self.boss.sealed() {
            self.arena_attacks.tick(player, &mut self.boss)
        } else {
            0.0
        };
        for event in output.events.into_iter().flatten() {
            match event {
                BossEvent::PhaseChanged { phase, .. } => self.boss_phase_changed(phase),
                BossEvent::Telegraph(mark) => self.arena_attacks.telegraph = Some(mark),
                BossEvent::Attack(attack) => damage = damage.max(self.boss_attack(attack)),
                BossEvent::HelpersRequested { count } => {
                    self.monkeys.configure_helpers(helper_positions(), count)
                }
                BossEvent::ChestBeatInterrupted => self.arena_attacks.telegraph = None,
                BossEvent::Defeated {
                    coin_reward,
                    free_skate,
                } => {
                    self.economy.reward(coin_reward);
                    if free_skate {
                        self.economy.upgrades |= 1;
                    }
                    flags |= SAVE_DIRTY;
                }
            }
        }
        if self.boss.sealed() && self.damage_player(damage, safe, false) {
            self.reset_combat();
        }
        flags
    }

    fn boss_phase_changed(&mut self, phase: BossPhase) {
        self.arena_attacks = ArenaAttacks::default();
        self.context = Context::default();
        if phase != BossPhase::WaveTwo {
            self.monkeys.configure_helpers(helper_positions(), 0);
        }
        if !self.boss.sealed() {
            for shot in &mut self.shots {
                if shot.kind >= 5 {
                    shot.land();
                }
            }
        }
        self.audio.emit(6, BOSS_BELL);
    }

    fn boss_attack(&mut self, attack: BossAttack) -> f32 {
        let impact = if attack.kind == BossMoveKind::LeapSlam && world::is_in_court(attack.target) {
            self.boss.position = [attack.target[0], 0.0, attack.target[2]];
            self.boss.position
        } else {
            attack.origin
        };
        self.audio.emit(7, impact);
        if matches!(
            attack.kind,
            BossMoveKind::CoconutVolley | BossMoveKind::TrashBinToss
        ) {
            let [x, y, z] = attack.target;
            for n in 0..attack.count {
                let offset = n as f32 - (attack.count - 1) as f32 * 0.5;
                let [ox, _, oz] = attack.origin;
                let gap = distance(attack.origin, attack.target).max(0.001);
                let target = [
                    x + (z - oz) / gap * offset * 1.8,
                    y,
                    z - (x - ox) / gap * offset * 1.8,
                ];
                let kind = if attack.kind == BossMoveKind::CoconutVolley {
                    6
                } else {
                    7
                };
                if let Some(shot) = self.shots.iter_mut().find(|shot| !shot.active()) {
                    *shot = Shot::lob(attack.origin, target, kind);
                }
            }
        }
        self.arena_attacks.emit(attack, self.player.pos)
    }
}
