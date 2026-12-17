//! Game rules: arena settings, unit stats and terrain effects.
//!
//! The numbers live in the Python package (`armiesgame.sim.units`,
//! `terrain`, `config`), which flattens them into one vector of f64
//! (`armiesgame.sim.battle.rules_vector`); the browser gets the same vector
//! from `web/data.json`. This keeps a single source of truth for the rules.

pub const NUM_TYPES: usize = 4;
pub const NUM_TERRAINS: usize = 5;

/// Length of the flat rules vector.
pub const RULES_LEN: usize = 7 + 9 * NUM_TYPES + NUM_TYPES * NUM_TYPES + NUM_TERRAINS * (2 + 2 * NUM_TYPES);

#[derive(Clone, Debug)]
pub struct Rules {
    pub width: f32,
    pub height: f32,
    pub dt: f32,
    pub dt64: f64,
    pub max_ticks: u32,
    pub hold_leash: f32,
    /// Quiet ticks before the stalemate breaker fires; 0 = never.
    pub stall_ticks: u32,
    pub separation: f32,

    pub hp: [f32; NUM_TYPES],
    pub damage: [f32; NUM_TYPES],
    pub interval: [f32; NUM_TYPES],
    pub range: [f32; NUM_TYPES],
    pub speed: [f32; NUM_TYPES],
    pub radius: [f32; NUM_TYPES],
    pub ranged: [bool; NUM_TYPES],
    pub proj_speed: [f32; NUM_TYPES],
    pub cost: [u32; NUM_TYPES],
    pub mass: [f32; NUM_TYPES],
    /// bonus[attacker][target] multiplies damage.
    pub bonus: [[f32; NUM_TYPES]; NUM_TYPES],

    pub impassable: [bool; NUM_TERRAINS],
    /// speed_mult[terrain][unit type]
    pub speed_mult: [[f32; NUM_TYPES]; NUM_TERRAINS],
    /// dealt_mult[terrain the attacker stands on][attacker type]
    pub dealt_mult: [[f32; NUM_TYPES]; NUM_TERRAINS],
    /// ranged_taken[terrain the target stands on]
    pub ranged_taken: [f32; NUM_TERRAINS],
}

impl Rules {
    /// Layout (all f64):
    /// width, height, dt, max_ticks, hold_leash, stall_seconds, separation;
    /// per unit type: hp, damage, interval, range, speed, radius, ranged (0/1), projectile speed, cost;
    /// bonus (4×4, attacker-major);
    /// per terrain: impassable (0/1), speed_mult × 4, dealt_mult × 4, ranged_taken.
    pub fn from_flat(v: &[f64]) -> Result<Rules, String> {
        if v.len() != RULES_LEN {
            return Err(format!("rules vector has {} values, expected {}", v.len(), RULES_LEN));
        }
        let mut it = v.iter().copied();
        let mut next = || it.next().unwrap();
        let width = next();
        let height = next();
        let dt64 = next();
        let max_ticks = next();
        let hold_leash = next();
        let stall_seconds = next();
        let separation = next();
        if [dt64, width, height].iter().any(|&v| v.is_nan() || v <= 0.0) {
            return Err("width, height and dt must be positive".into());
        }
        let stall_ticks = if stall_seconds > 0.0 { (stall_seconds / dt64 - 1e-9).ceil().max(1.0) as u32 } else { 0 };
        let mut r = Rules {
            width: width as f32,
            height: height as f32,
            dt: dt64 as f32,
            dt64,
            max_ticks: max_ticks as u32,
            hold_leash: hold_leash as f32,
            stall_ticks,
            separation: separation as f32,
            hp: [0.0; NUM_TYPES],
            damage: [0.0; NUM_TYPES],
            interval: [0.0; NUM_TYPES],
            range: [0.0; NUM_TYPES],
            speed: [0.0; NUM_TYPES],
            radius: [0.0; NUM_TYPES],
            ranged: [false; NUM_TYPES],
            proj_speed: [0.0; NUM_TYPES],
            cost: [0; NUM_TYPES],
            mass: [0.0; NUM_TYPES],
            bonus: [[1.0; NUM_TYPES]; NUM_TYPES],
            impassable: [false; NUM_TERRAINS],
            speed_mult: [[1.0; NUM_TYPES]; NUM_TERRAINS],
            dealt_mult: [[1.0; NUM_TYPES]; NUM_TERRAINS],
            ranged_taken: [1.0; NUM_TERRAINS],
        };
        for t in 0..NUM_TYPES {
            r.hp[t] = next() as f32;
            r.damage[t] = next() as f32;
            r.interval[t] = next() as f32;
            r.range[t] = next() as f32;
            r.speed[t] = next() as f32;
            r.radius[t] = next() as f32;
            r.ranged[t] = next() != 0.0;
            r.proj_speed[t] = next() as f32;
            r.cost[t] = next() as u32;
            r.mass[t] = r.radius[t] * r.radius[t];
        }
        for row in r.bonus.iter_mut() {
            for v in row.iter_mut() {
                *v = next() as f32;
            }
        }
        for g in 0..NUM_TERRAINS {
            r.impassable[g] = next() != 0.0;
            for v in r.speed_mult[g].iter_mut() {
                *v = next() as f32;
            }
            for v in r.dealt_mult[g].iter_mut() {
                *v = next() as f32;
            }
            r.ranged_taken[g] = next() as f32;
        }
        Ok(r)
    }
}
