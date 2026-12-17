//! ArmiesGame battle simulation: one float32 implementation, used from
//! Python (PyO3) and from the browser (WebAssembly).

pub mod battle;
pub mod rules;
pub mod terrain;

pub use battle::{Battle, Projectile, UnitSpec, BLUE, HOLD, MARCH, RED, SNAP_FIELDS};
pub use rules::{Rules, NUM_TERRAINS, NUM_TYPES, RULES_LEN};
pub use terrain::Terrain;

/// Build a battle from flat inputs (the form both bindings use).
pub fn battle_from_flat(rules: &[f64], blue: &[f64], red: &[f64], grid: &[u8], w: usize, h: usize) -> Result<Battle, String> {
    let rules = Rules::from_flat(rules)?;
    let terrain = Terrain::new(grid.to_vec(), w, h, &rules.impassable)?;
    Battle::new(rules, terrain, &UnitSpec::from_flat(blue)?, &UnitSpec::from_flat(red)?)
}
