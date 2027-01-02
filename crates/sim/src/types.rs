macro_rules! abi {
    ($name:ident, $size:literal, {$($field:ident: $ty:ty = $offset:literal),+ $(,)?}) => {
        #[repr(C)]
        #[derive(Clone, Copy, Default, PartialEq)]
        pub struct $name { $(pub $field: $ty),+ }
        const _: () = {
            assert!(std::mem::size_of::<$name>() == $size);
            assert!(std::mem::align_of::<$name>() == 4);
            $(assert!(std::mem::offset_of!($name, $field) == $offset);)+
        };
    };
}

abi!(InputState, 24, {
    move_x: f32 = 0, move_y: f32 = 4, look_dx: f32 = 8, look_dy: f32 = 12,
    buttons: u32 = 16, flags: u32 = 20,
});
abi!(HudDelta, 36, {
    coins_banked: u32 = 0, coins_carried: u32 = 4, hp: f32 = 8, stamina: f32 = 12,
    boss_hp_ratio: f32 = 16, compass_rad: f32 = 20, compass_dist: f32 = 24,
    context_id: u8 = 28, boss_phase: u8 = 29, state_flags: u8 = 30, tool_id: u8 = 31,
    tool_cd_ratio: f32 = 32,
});
abi!(MetaDelta, 24, {
    upgrades_mask: u32 = 0, bounties_cleared: u8 = 4, active_monkeys: u8 = 5,
    retreat_sec: u8 = 6, secondary_compass_id: u8 = 7, drop_timer_s: f32 = 8,
    boss_windup_ratio: f32 = 12, sec_compass_rad: f32 = 16, sec_compass_dist: f32 = 20,
});
abi!(SfxEvent, 16, {event_id: u32 = 0, x: f32 = 4, y: f32 = 8, z: f32 = 12});
abi!(PickupSlots, 512, {slots: [[f32; 4]; 32] = 0});
abi!(SfxEventRing, 128, {events: [SfxEvent; 8] = 0});

#[repr(C)]
pub struct TransformSlots {
    pub slots: [[f32; 8]; 33],
}

impl Default for TransformSlots {
    fn default() -> Self {
        Self {
            slots: [[0.0; 8]; 33],
        }
    }
}

const _: () = {
    use std::mem::{align_of, offset_of, size_of};
    assert!(size_of::<TransformSlots>() == 1056);
    assert!(align_of::<TransformSlots>() == 4);
    assert!(offset_of!(TransformSlots, slots) == 0);
    assert!(
        size_of::<TransformSlots>()
            + size_of::<PickupSlots>()
            + size_of::<SfxEventRing>()
            + size_of::<InputState>()
            + size_of::<HudDelta>()
            + size_of::<MetaDelta>()
            == 1780
    );
};

pub const STEP_DT: f32 = 1.0 / 60.0;

pub fn distance(a: [f32; 3], b: [f32; 3]) -> f32 {
    (a[0] - b[0]).hypot(a[2] - b[2])
}

pub fn angle_delta(target: f32, current: f32) -> f32 {
    use std::f32::consts::{PI, TAU};
    (target - current + PI).rem_euclid(TAU) - PI
}

#[test]
fn abi_layout() {
    use std::mem::{offset_of, size_of};
    assert_eq!(
        size_of::<InputState>()
            + size_of::<HudDelta>()
            + size_of::<MetaDelta>()
            + size_of::<TransformSlots>()
            + size_of::<PickupSlots>()
            + size_of::<SfxEventRing>(),
        1780
    );
    assert_eq!(offset_of!(InputState, buttons), 16);
    assert_eq!(offset_of!(HudDelta, tool_cd_ratio), 32);
    assert_eq!(offset_of!(MetaDelta, sec_compass_dist), 20);
    assert_eq!(offset_of!(SfxEvent, z), 12);
}

use crate::{
    boss::BossPhase,
    coconut_supply,
    itinerary::{Itinerary, ROUTE_GUIDE_ID_BASE},
    world, Sim,
};

impl Sim {
    pub(super) fn publish(&mut self, tick: bool) {
        let pos = self.player.pos;
        let wave = self.boss.sealed();
        let safe = world::is_safe(pos);
        let (pivot, dir, arm) = self.player.camera_geometry(wave);
        let hit = world::camera_hit(pivot, dir, arm, wave);
        self.transforms.slots[1] = self.player.camera_slot(wave, hit, tick);
        self.transforms.slots[0] = [
            pos[0],
            pos[1],
            pos[2],
            self.player.yaw,
            1.0,
            if self.player.velocity_y.abs() > 0.01 {
                2.0
            } else if self.player.speed > 0.0 {
                1.0
            } else {
                0.0
            },
            self.elapsed,
            if self.player.skating { 1.0 } else { 0.0 },
        ];
        let drop = self.economy.drop;
        self.transforms.slots[15] = [
            drop.pos[0],
            drop.pos[1],
            drop.pos[2],
            0.0,
            if drop.remaining > 0.0 { 1.0 } else { 0.0 },
            0.0,
            0.0,
            0.0,
        ];
        self.economy.publish(&mut self.pickups);
        let [cx, cy, cz] = coconut_supply();
        self.pickups.slots[27] = [
            cx,
            cy,
            cz,
            if wave && self.coconut_cooldown == 0.0 {
                4.0
            } else {
                0.0
            },
        ];
        self.publish_monkeys();
        self.publish_boss();
        for shot in self.shots.iter().filter(|shot| shot.active()) {
            if let Some(slot) = self.transforms.slots[21..33]
                .iter_mut()
                .find(|slot| slot[4] == 0.0)
            {
                *slot = shot.transform();
            }
        }
        self.update_drone(tick);
        self.publish_hud(safe);
    }

    fn publish_boss(&mut self) {
        let [x, y, z] = self.boss.position;
        let defeat_fx = self.boss.defeat_timer;
        let visible = self.boss.visible;
        self.transforms.slots[2] = [
            x,
            y,
            z,
            angle_delta(self.boss.yaw + std::f32::consts::PI, 0.0),
            if visible { 1.0 } else { 0.0 },
            self.boss.phase as u8 as f32,
            self.elapsed,
            defeat_fx,
        ];
        self.transforms.slots[16] = world::gate_transform(self.court_gate_closed());
        self.arena_attacks
            .transforms(&mut self.transforms.slots[17..21], self.boss.windup_ratio());
        self.transforms.slots[21..33].fill([0.0; 8]);
    }

    fn publish_monkeys(&mut self) {
        for (index, monkey) in self.monkeys.monkeys().iter().enumerate() {
            let slot = match index {
                0..=2 => index + 6,
                3..=5 => index,
                _ => index + 3,
            };
            let visible = monkey.active
                && (!matches!(monkey.kind, crate::MonkeyKind::Roamer)
                    || distance(self.player.pos, monkey.position) <= 70.0);
            let [x, y, z] = monkey.position;
            self.transforms.slots[slot] = [
                x,
                y,
                z,
                angle_delta(monkey.yaw + std::f32::consts::PI, 0.0),
                if visible { 1.0 } else { 0.0 },
                monkey.state as u8 as f32,
                self.elapsed,
                match monkey.kind {
                    crate::MonkeyKind::Bounty { .. } => 1.0,
                    crate::MonkeyKind::BossHelper => 2.0,
                    _ => 0.0,
                },
            ];
        }
    }

    fn publish_hud(&mut self, safe: bool) {
        let pos = self.player.pos;
        let (secondary_id, secondary) = self.secondary_target();
        let checkpoint = self
            .carried_checkpoint(secondary_id, secondary)
            .filter(|_| !safe);
        let armed = self.bell_armed();
        self.hud = HudDelta {
            coins_banked: self.economy.banked,
            coins_carried: self.economy.carried,
            hp: self.player.hp,
            stamina: self.player.stamina,
            boss_hp_ratio: self.boss.hp_ratio(),
            compass_rad: if safe {
                0.0
            } else {
                self.bearing(checkpoint.unwrap_or(world::SPAWN_POS))
            },
            compass_dist: checkpoint
                .map_or(world::safe_distance(pos), |target| distance(pos, target)),
            context_id: if self.player.dead > 0.0 {
                0
            } else {
                self.context.id
            },
            boss_phase: self.boss.phase as u8,
            state_flags: u8::from(safe)
                | (u8::from(self.boss.sealed()) << 1)
                | (u8::from(self.player.skating) << 2)
                | (u8::from(self.player.dead > 0.0) << 3)
                | (u8::from(armed) << 4)
                | (u8::from(secondary_id == 3) << 5)
                | (u8::from(secondary_id == 1) << 6)
                | (u8::from(
                    self.monkeys
                        .monkeys()
                        .iter()
                        .any(|monkey| monkey.state == crate::MonkeyState::AntiCheeseLob),
                ) << 7),
            tool_id: self.player.tool,
            tool_cd_ratio: self.player.tool_ratio(),
        };
        self.meta = MetaDelta {
            upgrades_mask: self.economy.upgrades,
            bounties_cleared: self.economy.bounties,
            active_monkeys: self
                .monkeys
                .monkeys()
                .iter()
                .filter(|monkey| {
                    monkey.active
                        && (!matches!(monkey.kind, crate::MonkeyKind::Roamer)
                            || distance(pos, monkey.position) <= 70.0)
                })
                .count() as u8,
            retreat_sec: self.boss.retreat_seconds(),
            secondary_compass_id: secondary_id,
            drop_timer_s: self.economy.drop.remaining,
            boss_windup_ratio: self.boss.windup_ratio(),
            sec_compass_rad: secondary.map_or(0.0, |p| self.bearing(p)),
            sec_compass_dist: secondary.map_or(0.0, |p| distance(pos, p)),
        };
    }

    fn bearing(&self, target: [f32; 3]) -> f32 {
        let [x, _, z] = self.player.pos;
        angle_delta((x - target[0]).atan2(z - target[2]), self.player.camera_yaw)
    }

    fn carried_checkpoint(
        &self,
        secondary_id: u8,
        secondary: Option<[f32; 3]>,
    ) -> Option<[f32; 3]> {
        if self.economy.carried > 0 && secondary_id >= ROUTE_GUIDE_ID_BASE {
            secondary
        } else {
            None
        }
    }

    fn secondary_target(&self) -> (u8, Option<[f32; 3]>) {
        if self.economy.drop.remaining > 0.0 {
            return (3, Some(self.economy.drop.pos));
        }
        if !self.boss.sealed() && self.boss.phase != BossPhase::Defeated {
            if self.bell_armed() {
                return (2, Some(world::BOSS_BELL));
            }
            let Some(checkpoint) = Itinerary::from_progress(self.route_progress).next_checkpoint()
            else {
                return (5, Some(world::BOSS_BELL));
            };
            let target = self
                .route_progress
                .next_target(self.player.pos)
                .map(|[x, z]| [x, 0.0, z]);
            return (ROUTE_GUIDE_ID_BASE + checkpoint as u8, target);
        }
        if let Some(target) = self.drone_target {
            return (1, Some(target));
        }
        (0, None)
    }

    fn update_drone(&mut self, tick: bool) {
        if self.economy.upgrades & 32 == 0 {
            self.drone_target = None;
            return;
        }
        if tick {
            self.drone_clock = (self.drone_clock + 1) % 12;
            if self.drone_clock != 0 {
                return;
            }
        }
        let pos = self.player.pos;
        self.drone_target = self
            .economy
            .supply_target(pos, true)
            .into_iter()
            .chain(self.nearest_bounty(pos))
            .min_by(|&a, &b| distance(a, pos).total_cmp(&distance(b, pos)));
    }
}
