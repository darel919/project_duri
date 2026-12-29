use crate::types::STEP_DT;

#[derive(Default)]
pub struct Context {
    pub id: u8,
    outside: f32,
}

impl Context {
    pub fn update(&mut self, distances: [Option<f32>; 4]) {
        let radii = [(1.4, 1.9), (2.0, 2.6), (2.5, 3.2), (2.6, 3.3)];
        let next = (0..4)
            .rev()
            .find(|&i| distances[i].is_some_and(|d| d <= radii[i].0));
        let next = next.map_or(0, |i| (i + 1) as u8);
        if self.id != 0 {
            let index = usize::from(self.id - 1);
            if let Some(distance) = distances[index] {
                if distance <= radii[index].1 {
                    self.outside = 0.0;
                } else {
                    self.outside += STEP_DT;
                }
                if next <= self.id && self.outside < 0.15 - f32::EPSILON {
                    return;
                }
            }
        }
        self.id = next;
        self.outside = 0.0;
    }
}

#[test]
fn counter_holds_through_exit_band_and_bell_takes_priority() {
    let mut context = Context::default();
    context.update([None, None, Some(2.5), None]);
    assert_eq!(context.id, 3);
    for _ in 0..12 {
        context.update([None, None, Some(3.1), None]);
    }
    assert_eq!(context.id, 3);
    for _ in 0..8 {
        context.update([None, None, Some(3.4), None]);
    }
    assert_eq!(context.id, 3);
    context.update([None, None, Some(3.4), Some(2.6)]);
    assert_eq!(context.id, 4);
}
