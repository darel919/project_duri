use crate::types::{SfxEvent, SfxEventRing};

#[derive(Default)]
pub struct Audio {
    pub ring: SfxEventRing,
    pub cursor: u32,
}

impl Audio {
    pub fn emit(&mut self, event_id: u32, [x, y, z]: [f32; 3]) {
        self.ring.events[self.cursor as usize % 8] = SfxEvent { event_id, x, y, z };
        self.cursor = self.cursor.wrapping_add(1);
    }
}
