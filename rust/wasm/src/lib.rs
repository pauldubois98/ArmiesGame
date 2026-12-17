//! WebAssembly bindings for the browser worker (web/sim-worker.js).

use armies_core::{battle_from_flat, Battle};
use wasm_bindgen::prelude::*;

#[wasm_bindgen]
pub struct WasmBattle {
    b: Battle,
}

#[wasm_bindgen]
impl WasmBattle {
    /// rules: the flat rules vector (web/data.json); blue/red: rows of
    /// type, x, y, order, hold_time (Infinity = forever); grid: terrain cells
    /// in [ix * h + iy] order.
    #[wasm_bindgen(constructor)]
    pub fn new(rules: &[f64], blue: &[f64], red: &[f64], grid: &[u8], w: usize, h: usize) -> Result<WasmBattle, JsError> {
        battle_from_flat(rules, blue, red, grid, w, h).map(|b| WasmBattle { b }).map_err(|e| JsError::new(&e))
    }

    /// Step up to k ticks; records of [tick, projectile count, units × 9, projectiles × 3].
    pub fn run_chunk(&mut self, k: u32, every: u32) -> Vec<f32> {
        self.b.run_chunk(k, every)
    }

    pub fn run(&mut self) {
        self.b.run()
    }

    #[wasm_bindgen(getter)]
    pub fn tick(&self) -> u32 {
        self.b.tick
    }
    #[wasm_bindgen(getter)]
    pub fn done(&self) -> bool {
        self.b.done()
    }
    /// 0 blue, 1 red, -1 draw or not finished.
    #[wasm_bindgen(getter)]
    pub fn winner(&self) -> i32 {
        self.b.winner().map_or(-1, |w| w as i32)
    }
    #[wasm_bindgen(getter)]
    pub fn stall_broken(&self) -> bool {
        self.b.stall_broken
    }
    /// Tick at which the stalemate breaker first fired, -1 if never.
    #[wasm_bindgen(getter)]
    pub fn stall_tick(&self) -> i32 {
        self.b.stall_tick.map_or(-1, |t| t as i32)
    }
    #[wasm_bindgen(getter)]
    pub fn units(&self) -> usize {
        self.b.n
    }
    pub fn survivors(&self, team: u8) -> usize {
        self.b.alive_n[team as usize & 1]
    }
    pub fn initial_value(&self, team: u8) -> u32 {
        self.b.initial_value(team)
    }
    pub fn remaining_value(&self, team: u8) -> u32 {
        self.b.remaining_value(team)
    }
}
