use crate::types::{distance, PickupSlots, STEP_DT};

pub const PRICES: [u32; 6] = [120, 60, 180, 250, 100, 200];

pub(crate) const PICKUP_REACH: f32 = 1.1;

const COINS: [[f32; 2]; 18] = [
    [-15.3, -16.67],
    [-27.3, -16.56],
    [-41.86, -4.81],
    [-41.85, 9.19],
    [-5.48, 38.14],
    [94.64, -206.17],
    [-75.33, -640.06],
    [-84.84, -807.61],
    [36.89, -961.27],
    [-484.26, -1082.0],
    [-743.77, -1150.24],
    [-1001.22, -1222.9],
    [-609.5, -1115.35],
    [-350.25, -1046.13],
    [-90.86, -977.42],
    [-157.47, -690.88],
    [-16.8, -509.1],
    [161.57, -308.73],
];
const CRATES: [[f32; 2]; 6] = [
    [-33.3, -16.48],
    [67.74, -410.87],
    [-224.91, -1013.14],
    [-868.97, -1183.73],
    [28.56, -869.7],
    [154.44, -92.82],
];

#[derive(Default, Clone, Copy)]
pub struct CoinDrop {
    pub pos: [f32; 3],
    pub remaining: f32,
    amount: u32,
}

#[derive(Default)]
pub struct Economy {
    pub banked: u32,
    pub total: u32,
    pub carried: u32,
    pub upgrades: u32,
    pub bounties: u8,
    pub drop: CoinDrop,
    respawn: [f32; 24],
    mangoes: [Option<[f32; 3]>; 3],
}

impl Economy {
    pub fn bank(&mut self, allowed: bool) -> bool {
        if !allowed || self.carried == 0 {
            return false;
        }
        let amount = std::mem::take(&mut self.carried);
        self.reward(amount)
    }

    pub fn reward(&mut self, amount: u32) -> bool {
        self.banked = self.banked.saturating_add(amount);
        self.total = self.total.saturating_add(amount);
        amount != 0
    }

    pub fn buy(&mut self, bit: u8) -> bool {
        let Some(&price) = PRICES.get(bit as usize) else {
            return false;
        };
        let mask = 1 << bit;
        if self.banked < price || self.upgrades & mask != 0 {
            return false;
        }
        self.banked -= price;
        self.upgrades |= mask;
        true
    }

    pub fn spill(&mut self, position: [f32; 3], discard: bool) {
        let amount = std::mem::take(&mut self.carried);
        if amount > 0 && !discard {
            self.drop = CoinDrop {
                pos: position,
                remaining: 45.0,
                amount: self.drop.amount.saturating_add(amount),
            };
        }
    }

    pub fn pickups(&mut self, pos: [f32; 3], interact: bool) -> (bool, bool) {
        let initial = self.carried;
        self.drop.remaining = (self.drop.remaining - STEP_DT).max(0.0);
        if self.drop.remaining == 0.0 {
            self.drop = CoinDrop::default();
        } else if self.drop.remaining < 44.1 && reachable(pos, self.drop.pos, 1.8) {
            self.carried = self.carried.saturating_add(self.drop.amount);
            self.drop = CoinDrop::default();
        }
        for (i, point) in points().enumerate() {
            self.respawn[i] = (self.respawn[i] - STEP_DT).max(0.0);
            let reach = if interact { 2.0 } else { PICKUP_REACH };
            if self.respawn[i] == 0.0 && reachable(pos, point, reach) {
                self.respawn[i] = 60.0;
                self.carried = self.carried.saturating_add(if i < 18 { 10 } else { 25 });
            }
        }
        let mango = self
            .mangoes
            .iter_mut()
            .find(|item| item.is_some_and(|point| reachable(pos, point, 0.95)));
        (
            initial != self.carried,
            mango.is_some_and(|item| item.take().is_some()),
        )
    }

    pub fn add_mango(&mut self, point: [f32; 3]) {
        if let Some(slot) = self.mangoes.iter_mut().find(|slot| slot.is_none()) {
            *slot = Some(point);
        }
    }

    pub fn clear_mangoes(&mut self) {
        self.mangoes.fill(None);
    }

    pub fn supply_target(&self, pos: [f32; 3], crates_only: bool) -> Option<[f32; 3]> {
        points()
            .enumerate()
            .filter(|&(index, _)| (!crates_only || index >= 18) && self.respawn[index] == 0.0)
            .map(|(_, point)| point)
            .min_by(|&a, &b| distance(a, pos).total_cmp(&distance(b, pos)))
    }

    pub fn publish(&self, output: &mut PickupSlots) {
        for (i, [x, y, z]) in points().enumerate() {
            let kind = if i < 18 { 1.0 } else { 2.0 };
            output.slots[i] = [x, y, z, if self.respawn[i] == 0.0 { kind } else { 0.0 }];
        }
        for (i, point) in self.mangoes.iter().enumerate() {
            output.slots[24 + i] = point.map_or([0.0; 4], |[x, y, z]| [x, y, z, 3.0]);
        }
    }
}

fn points() -> impl Iterator<Item = [f32; 3]> {
    COINS.into_iter().chain(CRATES).map(|[x, z]| [x, 0.0, z])
}

fn reachable(a: [f32; 3], b: [f32; 3], range: f32) -> bool {
    (a[1] - b[1]).abs() < 1.25 && distance(a, b) <= range
}

#[test]
fn bank_only_when_allowed_and_never_spend_lifetime_balance() {
    let mut economy = Economy {
        carried: 120,
        ..Economy::default()
    };
    assert!(!economy.bank(false));
    assert_eq!(economy.carried, 120);
    assert!(economy.bank(true));
    assert!(!economy.bank(true));
    assert!(economy.buy(0));
    assert_eq!(
        (economy.banked, economy.total, economy.carried),
        (0, 120, 0)
    );
}
