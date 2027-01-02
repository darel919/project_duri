mod audio;
mod boss;
mod cafe;
mod campsite_route;
mod candidate_site;
pub mod collision;
mod economy;
mod itinerary;
mod monkey;
mod player;
mod route_corridor;
pub mod types;
pub mod world;

use std::cell::RefCell;

use audio::Audio;
use boss::{Boss, BossPhase};
use cafe::Context;
use campsite_route::RouteProgress;
use economy::Economy;
use itinerary::Itinerary;
use monkey::{spawn_monkeys, MonkeyKind, MonkeyState, MonkeySystem};
use player::{Player, Shot};
use types::{
    distance, HudDelta, InputState, MetaDelta, PickupSlots, SfxEventRing, TransformSlots, STEP_DT,
};
use world::{GroundRule, BOSS_BELL, CAFE_COUNTER, COURT_CENTER};

const HUD_DIRTY: u32 = 1;
const SAVE_DIRTY: u32 = 2;
const OPEN_SHOP: u32 = 4;
const SKIP: u32 = 0x16;

struct Sim {
    seed: u32,
    input: InputState,
    hud: HudDelta,
    meta: MetaDelta,
    transforms: TransformSlots,
    previous_transforms: TransformSlots,
    pickups: PickupSlots,
    audio: Audio,
    player: Player,
    economy: Economy,
    context: Context,
    boss: Boss,
    monkeys: MonkeySystem,
    accumulator: f32,
    elapsed: f32,
    drone_clock: u8,
    drone_target: Option<[f32; 3]>,
    last_buttons: u32,
    pending_edges: u32,
    footstep: f32,
    water_sound: f32,
    shots: [Shot; 12],
    arena_attacks: boss::ArenaAttacks,
    coconut_cooldown: f32,
    route_progress: RouteProgress,
    candidate_site: bool,
}

thread_local! {
    static SIM: RefCell<Sim> = RefCell::new(Sim::new(0));
}

impl Sim {
    fn new(seed: u32) -> Self {
        Self {
            seed,
            input: InputState::default(),
            hud: HudDelta::default(),
            meta: MetaDelta::default(),
            transforms: TransformSlots::default(),
            previous_transforms: TransformSlots::default(),
            pickups: PickupSlots::default(),
            audio: Audio::default(),
            player: Player::default(),
            economy: Economy::default(),
            context: Context::default(),
            boss: Boss::new(COURT_CENTER),
            monkeys: spawn_monkeys(seed, 0),
            accumulator: 0.0,
            elapsed: 0.0,
            drone_clock: 0,
            drone_target: None,
            last_buttons: 0,
            pending_edges: 0,
            footstep: 0.0,
            water_sound: 0.0,
            shots: [Shot::default(); 12],
            arena_attacks: boss::ArenaAttacks::default(),
            coconut_cooldown: 0.0,
            route_progress: RouteProgress::default(),
            candidate_site: false,
        }
    }

    fn frame(&mut self, dt: f32) -> u32 {
        let mut input = self.input;
        if input.flags & SKIP != 0 {
            self.input.look_dx = 0.0;
            self.input.look_dy = 0.0;
            self.pending_edges = 0;
            self.last_buttons = input.buttons;
            return 0;
        }
        self.pending_edges |= input.buttons & !self.last_buttons;
        self.last_buttons = input.buttons;
        self.accumulator += if dt.is_nan() {
            0.0
        } else {
            dt.clamp(0.0, 0.05)
        };
        let before = (self.hud, self.meta);
        let mut flags = 0;
        for _ in 0..3 {
            if self.accumulator + 1e-8 < STEP_DT {
                break;
            }
            self.accumulator = (self.accumulator - STEP_DT).max(0.0);
            let edges = std::mem::take(&mut self.pending_edges);
            self.previous_transforms.slots = self.transforms.slots;
            flags |= self.tick(input, edges);
            self.input.look_dx = 0.0;
            self.input.look_dy = 0.0;
            input.look_dx = 0.0;
            input.look_dy = 0.0;
            if flags & OPEN_SHOP != 0 {
                self.accumulator = 0.0;
                break;
            }
        }
        flags
            | if before != (self.hud, self.meta) {
                HUD_DIRTY
            } else {
                0
            }
    }

    fn bell_armed(&self) -> bool {
        matches!(
            self.boss.phase,
            BossPhase::Idle | BossPhase::RetreatOne | BossPhase::RetreatTwo
        ) && (self.economy.total >= 300 || self.economy.bounties >= 3)
            && self.court_unlocked()
    }

    fn court_gate_closed(&self) -> bool {
        self.boss.sealed() || (!self.court_unlocked() && !world::is_in_court(self.player.pos))
    }

    fn court_unlocked(&self) -> bool {
        Itinerary::from_progress(self.route_progress).complete()
    }

    fn update_context(&mut self, safe: bool) {
        let pos = self.player.pos;
        let pickup = self
            .economy
            .supply_target(pos, false)
            .map(|target| distance(pos, target));
        let bounty = self.nearest_bounty(pos).map(|target| distance(pos, target));
        let coconut = (self.boss.sealed() && self.coconut_cooldown == 0.0)
            .then(|| distance(pos, coconut_supply()));
        let grab = pickup
            .into_iter()
            .chain(bounty)
            .chain(coconut)
            .min_by(f32::total_cmp);
        self.context.update([
            world::vault_distance(pos, self.boss.sealed()),
            grab,
            (safe && !self.boss.sealed()).then(|| distance(pos, CAFE_COUNTER)),
            self.bell_armed().then(|| distance(pos, BOSS_BELL)),
        ]);
    }

    fn tick(&mut self, input: InputState, edges: u32) -> u32 {
        self.elapsed = (self.elapsed + STEP_DT) % 3600.0;
        if self.player.tick_status(self.economy.upgrades) {
            self.economy.pickups([f32::INFINITY; 3], false);
            self.publish(true);
            return 0;
        }
        self.coconut_cooldown = (self.coconut_cooldown - STEP_DT).max(0.0);
        let mut edges = edges;
        if edges & 8 != 0 && self.context.id == 1 {
            edges |= 1;
        }
        self.move_player(input, edges);
        let checkpoint_reached = self.advance_route();
        let safe = world::is_safe(self.player.pos);
        self.update_context(safe);
        let interact = edges & 8 != 0;
        self.collect_supplies(interact);
        let mut dirty = self.combat(input, edges, safe);
        if safe {
            self.player.hp = (self.player.hp + 25.0 * STEP_DT).min(100.0);
        }
        if self.economy.bank(safe || checkpoint_reached) {
            self.monkeys.release_opening_chase();
            self.audio.emit(2, self.player.pos);
            dirty |= SAVE_DIRTY;
        }
        self.publish(true);
        dirty
            | if interact && self.context.id == 3 {
                OPEN_SHOP
            } else {
                0
            }
    }

    fn advance_route(&mut self) -> bool {
        let before = Itinerary::from_progress(self.route_progress);
        self.route_progress.advance(self.player.pos);
        Itinerary::from_progress(self.route_progress).reached_since(before)
    }

    fn collect_supplies(&mut self, interact: bool) {
        let (collected, mango) = self
            .economy
            .pickups(self.player.pos, interact && self.context.id == 2);
        if collected {
            self.audio.emit(2, self.player.pos);
        }
        if mango {
            self.player.hp = (self.player.hp + 15.0).min(100.0);
            self.player.stamina =
                (self.player.stamina + 40.0).min(Player::max_stamina(self.economy.upgrades));
        }
    }

    fn move_player(&mut self, input: InputState, edges: u32) {
        let delta = self.player.controls(input, edges, self.economy.upgrades);
        let (pos, grounded) = world::move_player_with_rule(
            self.player.pos,
            delta,
            self.court_gate_closed(),
            self.ground_rule(),
        );
        self.player.moved(pos, grounded);
        self.footstep = (self.footstep - STEP_DT).max(0.0);
        if grounded && self.player.speed > 0.0 && self.footstep == 0.0 {
            self.audio.emit(1, pos);
            self.footstep = if self.player.skating { 0.2 } else { 0.44 };
        }
    }

    fn ground_rule(&self) -> GroundRule {
        if self.candidate_site {
            GroundRule::CandidateSite
        } else if !self.court_unlocked() {
            GroundRule::CampWalkway(self.route_progress)
        } else {
            GroundRule::Legacy
        }
    }

    fn combat(&mut self, input: InputState, edges: u32, safe: bool) -> u32 {
        let ring = edges & 8 != 0 && self.context.id == 4 && self.bell_armed();
        let fire = self.select_and_fire(input.buttons, edges);
        let target = self.boss.sealed().then_some(self.boss.position);
        if fire == 1 {
            self.launch_shot(1, self.aim_assist_target());
        }
        if edges & 8 != 0
            && self.context.id == 2
            && self.boss.sealed()
            && distance(self.player.pos, coconut_supply()) <= 2.0
            && self.coconut_cooldown == 0.0
        {
            self.launch_shot(4, target);
            self.coconut_cooldown = 1.0;
            self.audio.emit(5, self.player.pos);
        }
        let hits = self.step_shots(self.boss.sealed().then_some(self.boss.position));
        if self.damage_player(hits.hostile_damage, safe, false) {
            self.reset_combat();
            return hits.save_flags;
        }
        let boss_flags = self.step_boss(ring, fire, hits.banana, hits.coconut, safe);
        if self.player.dead > 0.0 {
            return hits.save_flags | boss_flags;
        }
        hits.save_flags
            | boss_flags
            | self.step_monkeys(safe, fire, edges & 8 != 0 && self.context.id == 2)
    }

    fn reset_combat(&mut self) {
        if self.boss.phase != BossPhase::Defeated {
            self.boss = Boss::new(COURT_CENTER);
        }
        self.arena_attacks = boss::ArenaAttacks::default();
        self.monkeys.configure_helpers(helper_positions(), 0);
        self.context = Context::default();
        self.shots.fill(Shot::default());
        self.economy.clear_mangoes();
    }

    fn apply_save(
        &mut self,
        banked: u32,
        total_banked: u32,
        packed_upgrades: u32,
        bounties: u8,
        boss_done: u8,
    ) {
        self.economy.banked = banked;
        self.economy.total = total_banked.max(banked);
        self.economy.upgrades = packed_upgrades & 63;
        self.economy.bounties = bounties.min(3);
        self.route_progress =
            RouteProgress::from_packed_cursor((packed_upgrades >> 6) as u16).unwrap_or_default();
        if let Some([x, z]) = self.route_progress.resume_position() {
            self.player.pos = [x, 0.0, z];
        }
        self.player.select(0, self.economy.upgrades);
        self.monkeys = spawn_monkeys(self.seed, self.economy.bounties);
        if self.economy.total > 0 || self.economy.bounties > 0 {
            self.monkeys.release_opening_chase();
        }
        self.boss = Boss::new(COURT_CENTER);
        if boss_done != 0 {
            self.boss.restore_defeated();
        }
        self.arena_attacks = boss::ArenaAttacks::default();
        self.shots.fill(Shot::default());
        self.update_context(world::is_safe(self.player.pos));
        self.publish(false);
    }
}

fn helper_positions() -> [[f32; 3]; 3] {
    let [x, y, z] = COURT_CENTER;
    [
        [x + 5.0, y, z - 8.0],
        [x + 9.0, y, z + 7.5],
        [x + 13.0, y, z - 1.0],
    ]
}

fn coconut_supply() -> [f32; 3] {
    [
        (BOSS_BELL[0] + COURT_CENTER[0]) * 0.5,
        0.0,
        (BOSS_BELL[2] + COURT_CENTER[2]) * 0.5,
    ]
}

#[no_mangle]
pub extern "C" fn sim_init(seed: u32) {
    SIM.with(|cell| {
        let mut sim = cell.borrow_mut();
        *sim = Sim::new(seed);
        sim.update_context(true);
        sim.publish(false);
    });
}

#[no_mangle]
pub extern "C" fn sim_step(dt_s: f32) -> u32 {
    SIM.with(|sim| sim.borrow_mut().frame(dt_s))
}

#[no_mangle]
pub extern "C" fn sim_render_alpha() -> f32 {
    SIM.with(|sim| (sim.borrow().accumulator / STEP_DT).clamp(0.0, 1.0))
}

#[no_mangle]
pub extern "C" fn sim_buy_upgrade(bit: u8) -> u8 {
    SIM.with(|sim| {
        let mut sim = sim.borrow_mut();
        if sim.boss.sealed()
            || sim.context.id != 3
            || !world::is_safe(sim.player.pos)
            || !sim.economy.buy(bit)
        {
            return 0;
        }
        let pos = sim.player.pos;
        let upgrades = sim.economy.upgrades;
        sim.player.select(0, upgrades);
        sim.audio.emit(8, pos);
        sim.publish(false);
        1
    })
}

#[no_mangle]
pub extern "C" fn sim_apply_save(
    banked: u32,
    total_banked: u32,
    packed_upgrades: u32,
    bounties: u8,
    boss_done: u8,
) {
    SIM.with(|sim| {
        sim.borrow_mut()
            .apply_save(banked, total_banked, packed_upgrades, bounties, boss_done)
    });
}

#[no_mangle]
pub extern "C" fn sim_get_coins_total_banked() -> u32 {
    SIM.with(|sim| sim.borrow().economy.total)
}

#[no_mangle]
pub extern "C" fn sim_get_route_cursor() -> u32 {
    SIM.with(|sim| sim.borrow().route_progress.to_packed_cursor() as u32)
}

#[no_mangle]
pub extern "C" fn set_candidate_site(enabled: u32) {
    SIM.with(|sim| sim.borrow_mut().candidate_site = enabled != 0);
}

#[no_mangle]
pub extern "C" fn site_hash_ptr() -> *const u8 {
    campsite_route::SITE_HASH_HEX.as_ptr()
}

#[no_mangle]
pub extern "C" fn candidate_site_contains(x: f32, z: f32, radius: f32) -> u32 {
    u32::from(candidate_site::road_contains(x, z, radius))
}

#[no_mangle]
pub extern "C" fn candidate_walkable_contains(x: f32, z: f32, radius: f32) -> u32 {
    u32::from(candidate_site::walkable_contains(x, z, radius))
}

#[no_mangle]
pub extern "C" fn sim_reset_save() {
    let (seed, cursor, candidate_site) = SIM.with(|sim| {
        let sim = sim.borrow();
        (sim.seed, sim.audio.cursor, sim.candidate_site)
    });
    sim_init(seed);
    SIM.with(|sim| {
        let mut sim = sim.borrow_mut();
        sim.audio.cursor = cursor;
        sim.candidate_site = candidate_site;
    });
}

macro_rules! pointer {
    ($name:ident, $ty:ty, $($field:ident).+) => {
        #[no_mangle]
        pub extern "C" fn $name() -> *mut $ty {
            SIM.with(|sim| unsafe { std::ptr::addr_of_mut!((*sim.as_ptr()).$($field).+) })
        }
    };
}

pointer!(sim_input_ptr, InputState, input);
pointer!(sim_hud_ptr, HudDelta, hud);
pointer!(sim_meta_ptr, MetaDelta, meta);
pointer!(sim_transforms_ptr, TransformSlots, transforms);
pointer!(
    sim_previous_transforms_ptr,
    TransformSlots,
    previous_transforms
);
pointer!(sim_pickups_ptr, PickupSlots, pickups);
pointer!(sim_sfx_ptr, SfxEventRing, audio.ring);

#[no_mangle]
pub extern "C" fn sim_sfx_write_idx() -> u32 {
    SIM.with(|sim| sim.borrow().audio.cursor)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn opening_alert() -> (Sim, usize, f32) {
        let mut sim = Sim::new(1);
        unlock_camp_route(&mut sim);
        sim.input.move_y = 1.0;
        for _ in 0..600 {
            sim.frame(STEP_DT);
            if let Some(slot) = sim
                .monkeys
                .monkeys()
                .iter()
                .position(|monkey| monkey.state == MonkeyState::Alert)
            {
                let cafe_distance = world::safe_distance(sim.player.pos);
                return (sim, slot, cafe_distance);
            }
        }
        panic!("opening route should alert a monkey");
    }

    fn unlock_camp_route(sim: &mut Sim) {
        let complete_cursor = (crate::campsite_route::TOTAL_ROUTE_SEGMENT_COUNT as u16) << 8;
        sim.route_progress = RouteProgress::from_packed_cursor(complete_cursor)
            .expect("completed route cursor should be valid");
    }

    fn place_player_near_opening_pursuers(sim: &mut Sim) {
        sim.player.pos = [21.5, 0.0, -10.5];
        assert!((15.0..=40.0).contains(&world::safe_distance(sim.player.pos)));
    }

    fn opening_alert_count(sim: &Sim) -> usize {
        sim.monkeys
            .monkeys()
            .iter()
            .filter(|monkey| monkey.state == MonkeyState::Alert)
            .count()
    }

    #[test]
    fn fixed_steps_consume_look_once_and_pause_does_not_advance() {
        let mut sim = Sim::new(1);
        sim.publish(false);
        let initial_yaw = sim.player.camera_yaw;
        sim.input.look_dx = 0.4;
        sim.frame(0.001);
        assert_eq!(sim.input.look_dx, 0.4);
        sim.frame(1.0);
        assert_eq!(sim.input.look_dx, 0.0);
        assert!((sim.player.camera_yaw - initial_yaw - 0.4).abs() < 1e-5);
        let pos = sim.player.pos;
        sim.input.move_y = 1.0;
        for flag in [2, 4, 16] {
            sim.input.flags = flag;
            assert_eq!(sim.frame(1.0), 0);
            assert_eq!(sim.player.pos, pos);
        }
    }

    #[test]
    fn previous_pose_is_the_state_before_the_latest_tick() {
        let mut sim = Sim::new(1);
        sim.publish(false);
        sim.input.move_y = 1.0;
        sim.frame(STEP_DT);
        let before = sim.transforms.slots[0];
        sim.frame(STEP_DT);
        assert_eq!(sim.previous_transforms.slots[0], before);
        assert_ne!(sim.transforms.slots[0], before);
    }

    #[test]
    fn carried_coins_point_the_return_compass_at_the_next_checkpoint_while_locked() {
        let mut sim = Sim::new(1);
        let segment = crate::campsite_route::CAMPSITE_ROUTE_SEGMENTS[40];
        sim.route_progress = RouteProgress::from_packed_cursor(40 << 8).unwrap();
        sim.player.pos = [segment[0], 0.0, segment[1]];
        sim.economy.carried = 10;
        sim.publish(false);
        let checkpoint = [segment[2], segment[3]];
        let expected_distance =
            types::distance(sim.player.pos, [checkpoint[0], 0.0, checkpoint[1]]);
        assert!((sim.hud.compass_dist - expected_distance).abs() < 1e-3);
        let expected_bearing = types::angle_delta(
            (segment[0] - checkpoint[0]).atan2(segment[1] - checkpoint[1]),
            sim.player.camera_yaw,
        );
        assert!((sim.hud.compass_rad - expected_bearing).abs() < 1e-4);
    }

    #[test]
    fn spawn_banks_and_heals_through_frame_entry() {
        let mut sim = Sim::new(9);
        sim.economy.carried = 25;
        sim.player.hp = 60.0;
        assert_eq!(sim.frame(STEP_DT) & SAVE_DIRTY, SAVE_DIRTY);
        assert_eq!((sim.hud.coins_banked, sim.hud.coins_carried), (25, 0));
        assert_eq!(sim.economy.total, 25);
        assert!(sim.hud.hp > 60.0);
        assert_ne!(sim.hud.state_flags & 1, 0);
    }

    #[test]
    fn first_bank_releases_opening_chase_limiter() {
        let mut sim = Sim::new(1);
        unlock_camp_route(&mut sim);
        sim.economy.carried = 10;
        assert_eq!(sim.frame(STEP_DT) & SAVE_DIRTY, SAVE_DIRTY);
        assert_eq!(sim.economy.banked, 10);

        place_player_near_opening_pursuers(&mut sim);
        sim.frame(STEP_DT);
        assert_eq!(opening_alert_count(&sim), 2);
    }

    #[test]
    fn loading_save_with_lifetime_bank_releases_opening_chase_limiter() {
        let mut sim = Sim::new(1);
        sim.apply_save(0, 1, 0, 0, 0);
        assert_eq!(sim.economy.total, 1);
        unlock_camp_route(&mut sim);

        place_player_near_opening_pursuers(&mut sim);
        sim.frame(STEP_DT);
        assert_eq!(opening_alert_count(&sim), 2);
    }

    #[test]
    fn loading_save_resumes_route_position_without_unlocking_the_court_early() {
        let segment = crate::campsite_route::CAMPSITE_ROUTE_SEGMENTS[0];
        let resume_position = [
            (segment[0] + segment[2]) * 0.5,
            0.0,
            (segment[1] + segment[3]) * 0.5,
        ];
        let mut route_progress = RouteProgress::default();
        route_progress.advance(resume_position);
        assert_ne!(route_progress.to_packed_cursor() & 0xff, 0);
        let packed_upgrades = (route_progress.to_packed_cursor() as u32) << 6;

        let mut sim = Sim::new(1);
        sim.apply_save(0, 300, packed_upgrades, 0, 0);

        assert_eq!(
            sim.route_progress.to_packed_cursor(),
            route_progress.to_packed_cursor()
        );
        let restored_position = sim.player.pos;
        assert!((restored_position[0] - resume_position[0]).abs() < 0.03);
        assert!((restored_position[2] - resume_position[2]).abs() < 0.03);
        assert_eq!(
            Itinerary::from_progress(sim.route_progress).next_checkpoint(),
            Some(0)
        );
        assert!(!sim.bell_armed());
    }

    #[test]
    fn reset_save_clears_route_cursor() {
        sim_init(1);
        set_candidate_site(1);
        sim_apply_save(0, 0, (1_u32 << 8 | 128) << 6, 0, 0);
        assert_ne!(sim_get_route_cursor(), 0);

        sim_reset_save();

        assert_eq!(sim_get_route_cursor(), 0);
        assert!(SIM.with(|sim| sim.borrow().candidate_site));
        set_candidate_site(0);
    }

    #[test]
    fn candidate_site_overrides_the_court_lock_corridor() {
        let mut sim = Sim::new(0);
        sim.candidate_site = true;
        assert_eq!(sim.ground_rule(), GroundRule::CandidateSite);
        sim.candidate_site = false;
        assert!(matches!(sim.ground_rule(), GroundRule::CampWalkway(_)));
    }

    #[test]
    fn candidate_site_toggle_does_not_rewrite_ordered_route_progress() {
        let mut sim = Sim::new(0);
        let segment = crate::campsite_route::CAMPSITE_ROUTE_SEGMENTS[0];
        sim.route_progress.advance([segment[2], 0.0, segment[3]]);
        let route_cursor = sim.route_progress.to_packed_cursor();
        sim.candidate_site = true;
        assert_eq!(sim.route_progress.to_packed_cursor(), route_cursor);
        sim.candidate_site = false;
        assert_eq!(sim.route_progress.to_packed_cursor(), route_cursor);
    }

    #[test]
    fn loaded_lifetime_bank_keeps_first_checkpoint_requirement() {
        let mut sim = Sim::new(1);
        sim.apply_save(0, 300, 0, 0, 0);

        assert_eq!(sim.economy.total, 300);
        assert!(!sim.bell_armed());
        assert_eq!(
            sim.meta.secondary_compass_id,
            crate::itinerary::ROUTE_GUIDE_ID_BASE
        );
    }

    #[test]
    fn loading_save_with_bounty_progress_releases_opening_chase_limiter() {
        let mut sim = Sim::new(1);
        sim.apply_save(0, 0, 0, 1, 0);
        assert_eq!(sim.economy.bounties, 1);
        unlock_camp_route(&mut sim);
        assert!(sim
            .monkeys
            .configure_bounty(1, [21.5, 0.0, -10.5], [21.5, 0.0, -10.5]));

        place_player_near_opening_pursuers(&mut sim);
        sim.frame(STEP_DT);
        assert_eq!(opening_alert_count(&sim), 2);
    }

    #[test]
    fn court_bell_cannot_start_first_wave_before_route_checkpoint() {
        let mut sim = Sim::new(1);
        sim.economy.total = 300;
        sim.player.pos = BOSS_BELL;
        sim.publish(false);

        assert!(!sim.bell_armed());
        assert_eq!(
            sim.meta.secondary_compass_id,
            crate::itinerary::ROUTE_GUIDE_ID_BASE
        );
        let position = sim.player.pos;
        sim.step_boss(true, 0, false, false, false);
        assert_eq!(sim.boss.phase, BossPhase::Idle);
        assert_eq!(sim.player.pos, position);
    }

    #[test]
    fn route_locked_gate_blocks_outsiders_but_not_a_player_already_inside() {
        let mut sim = Sim::new(1);
        sim.player.pos = COURT_CENTER;
        assert!(!sim.court_gate_closed());
        sim.player.pos = [
            world::COURT_GATE_CENTER[0] - 2.0,
            0.0,
            world::COURT_GATE_CENTER[2],
        ];
        assert!(sim.court_gate_closed());
    }

    fn steer_toward(sim: &mut Sim, target: [f32; 2]) -> u32 {
        let [x, _, z] = sim.player.pos;
        let yaw = (x - target[0]).atan2(z - target[1]);
        sim.player.camera_yaw = yaw;
        sim.player.yaw = yaw;
        sim.input.move_y = 1.0;
        sim.frame(STEP_DT)
    }

    fn planar_distance(position: [f32; 3], target: [f32; 2]) -> f32 {
        (position[0] - target[0]).hypot(position[2] - target[1])
    }

    fn walk_toward(
        sim: &mut Sim,
        frames: usize,
        target: impl Fn(&Sim) -> Option<[f32; 2]>,
        done: impl Fn(&Sim) -> bool,
    ) -> bool {
        for _ in 0..frames {
            if done(sim) {
                return true;
            }
            let Some(point) = target(sim) else {
                return false;
            };
            steer_toward(sim, point);
        }
        done(sim)
    }

    #[test]
    fn camp_pass_reaches_every_fixed_pickup_and_the_cafe_is_reachable_after_the_route() {
        let mut sim = Sim::new(1);
        sim.publish(false);
        let pickups: Vec<[f32; 3]> = sim.pickups.slots[..24]
            .iter()
            .map(|slot| [slot[0], slot[1], slot[2]])
            .collect();
        let pass_value: u32 = sim.pickups.slots[..24]
            .iter()
            .map(|slot| if slot[3] == 2.0 { 25 } else { 10 })
            .sum();
        assert!(pass_value >= 300 + 30, "one pass yields {pass_value} coins");
        let mut reached = [false; 24];
        let mut first_pickup = None;
        let mut checkpoint_banks = 0;
        for frame in 0..120_000 {
            if sim.court_unlocked() {
                break;
            }
            let Some(target) = sim.route_progress.next_target(sim.player.pos) else {
                break;
            };
            let itinerary_before = Itinerary::from_progress(sim.route_progress);
            let banked_before = sim.economy.banked;
            let flags = steer_toward(&mut sim, target);
            if Itinerary::from_progress(sim.route_progress).reached_since(itinerary_before) {
                assert!(!world::is_safe(sim.player.pos));
                assert_eq!(sim.economy.carried, 0, "checkpoint left coins carried");
                if sim.economy.banked > banked_before {
                    assert_ne!(flags & SAVE_DIRTY, 0, "checkpoint bank did not save");
                    checkpoint_banks += 1;
                }
            }
            if first_pickup.is_none() && sim.economy.carried != 0 {
                first_pickup = Some((frame, world::safe_distance(sim.player.pos)));
            }
            for (index, pickup) in pickups.iter().enumerate() {
                reached[index] |= types::distance(sim.player.pos, *pickup) <= economy::PICKUP_REACH;
            }
        }
        assert!(sim.court_unlocked(), "route walk stalled");
        assert!(checkpoint_banks > 0, "no checkpoint banked carried coins");
        let (first_frame, first_safe_distance) = first_pickup.expect("no pickup was collected");
        assert!(first_frame <= 900);
        assert!((15.0..=40.0).contains(&first_safe_distance));
        let unreached: Vec<usize> = (0..24).filter(|index| !reached[*index]).collect();
        assert!(unreached.is_empty(), "unreachable pickups {unreached:?}");

        assert!(walk_toward(
            &mut sim,
            3600,
            |_| Some([0.0, 0.0]),
            |sim| world::is_safe(sim.player.pos),
        ));
    }

    #[test]
    fn checkpoint_restored_from_save_does_not_bank_again_on_reentry() {
        let mut sim = Sim::new(1);
        let checkpoint = crate::itinerary::CHECKPOINT_SEGMENTS[0];
        let route = crate::campsite_route::CAMPSITE_ROUTE_SEGMENTS;
        let vertex = [route[checkpoint][0], route[checkpoint][1]];
        let previous = route[checkpoint - 1];
        let before_vertex = [
            (previous[0] + previous[2]) * 0.5,
            (previous[1] + previous[3]) * 0.5,
        ];
        sim.apply_save(0, 0, ((checkpoint as u32) << 8) << 6, 0, 0);
        sim.economy.carried = 25;

        assert!(walk_toward(
            &mut sim,
            1800,
            |_| Some(before_vertex),
            |sim| planar_distance(sim.player.pos, before_vertex) < 0.5,
        ));
        assert!(walk_toward(
            &mut sim,
            1800,
            |_| Some(vertex),
            |sim| planar_distance(sim.player.pos, vertex) < 0.5,
        ));
        assert_eq!(sim.economy.banked, 0);
        assert!(sim.economy.carried >= 25);
    }

    #[test]
    fn opening_route_starts_one_chase_in_the_ftue_distance() {
        let (sim, _, cafe_distance) = opening_alert();
        assert!((15.0..=40.0).contains(&cafe_distance));
        assert_eq!(
            sim.monkeys
                .monkeys()
                .iter()
                .filter(|monkey| monkey.state == MonkeyState::Alert)
                .count(),
            1
        );
    }

    #[test]
    fn opening_alert_emits_directional_chatter_and_last_045_seconds() {
        let (mut sim, slot, _) = opening_alert();
        let monkey = sim.monkeys.monkeys()[slot];
        assert!(sim.audio.ring.events.iter().any(|event| {
            event.event_id == 3 && [event.x, event.y, event.z] == monkey.position
        }));

        let mut alert_steps = 0;
        while sim.monkeys.monkeys()[slot].state == MonkeyState::Alert {
            sim.frame(STEP_DT);
            alert_steps += 1;
            assert!(alert_steps <= 30, "alert should transition into chase");
        }
        assert_eq!(sim.monkeys.monkeys()[slot].state, MonkeyState::Chase);
        assert!((alert_steps as f32 * STEP_DT - 0.45).abs() <= STEP_DT);
    }

    #[test]
    fn unupgraded_sprint_outpaces_an_ordinary_chase_and_returns_to_the_cafe() {
        let mut sim = Sim::new(1);
        unlock_camp_route(&mut sim);
        let outward = player::heading(world::SPAWN_YAW);
        let return_distance = 40.0;
        let route_radius = return_distance + world::CAFE_SAFE_ZONE.hz;
        let return_start = [outward[0] * route_radius, 0.0, outward[2] * route_radius];
        assert!((world::safe_distance(return_start) - return_distance).abs() < 1e-4);
        sim.player.pos = return_start;
        let chaser_position = [
            return_start[0] + outward[0] * 12.0,
            return_start[1],
            return_start[2] + outward[1] * 12.0,
        ];
        sim.monkeys = MonkeySystem::new(3);
        assert!(sim.monkeys.configure_roamer(0, chaser_position));
        sim.player.stamina = 100.0;
        let return_yaw = return_start[0].atan2(return_start[2]);
        sim.player.camera_yaw = return_yaw;
        sim.player.yaw = return_yaw;
        sim.economy.carried = 10;
        sim.input = InputState {
            move_y: 1.0,
            flags: player::INPUT_SPRINT_FLAG,
            ..InputState::default()
        };

        sim.step_monkeys(false, 0, false);
        let slot = sim
            .monkeys
            .monkeys()
            .iter()
            .position(|monkey| monkey.active)
            .expect("ordinary chaser should be active");
        assert_eq!(sim.monkeys.monkeys()[slot].state, MonkeyState::Alert);
        for _ in 0..30 {
            if sim.monkeys.monkeys()[slot].state == MonkeyState::Chase {
                break;
            }
            sim.step_monkeys(false, 0, false);
        }
        assert_eq!(sim.monkeys.monkeys()[slot].state, MonkeyState::Chase);

        let start_player = sim.player.pos;
        let start_monkey = sim.monkeys.monkeys()[slot].position;
        let start_gap = distance(start_player, start_monkey);
        sim.frame(STEP_DT);
        let player_speed = distance(start_player, sim.player.pos) / STEP_DT;
        let monkey_speed = distance(start_monkey, sim.monkeys.monkeys()[slot].position) / STEP_DT;
        let speed_margin = player_speed - monkey_speed;
        assert!((player_speed - 6.75).abs() < 0.05);
        assert!((monkey_speed - 4.8).abs() < 0.05);
        assert!(
            (speed_margin - 1.95).abs() < 0.1,
            "measured chase margin should be 1.95 m/s: player={player_speed:.2}, monkey={monkey_speed:.2}, margin={speed_margin:.2}"
        );
        assert!(distance(sim.player.pos, sim.monkeys.monkeys()[slot].position) > start_gap);

        let mut returned = false;
        for _ in 0..600 {
            if world::is_safe(sim.player.pos) {
                returned = true;
                break;
            }
            sim.frame(STEP_DT);
        }
        assert!(
            returned,
            "sprinting route should return to the cafe safe zone"
        );
        assert_eq!(sim.economy.carried, 0);
        assert!(sim.economy.banked >= 10);
        assert!(sim.player.stamina > 0.0);
        assert_eq!(sim.monkeys.monkeys()[slot].state, MonkeyState::BoundaryHalt);
        assert!(!world::is_safe(sim.monkeys.monkeys()[slot].position));
    }

    #[test]
    fn banana_aim_assist_selects_a_nearby_active_roamer() {
        let mut sim = Sim::new(9);
        sim.player.camera_yaw = 0.0;
        sim.monkeys = MonkeySystem::new(3);
        assert!(sim.monkeys.configure_roamer(0, [2.0, 0.0, -8.0]));
        sim.economy.upgrades |= 1 << 1;
        sim.combat(InputState::default(), 4, false);
        assert!(sim.shots[0].pos[0] > 0.0);
    }
}
