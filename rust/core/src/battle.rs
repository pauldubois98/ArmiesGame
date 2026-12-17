//! The battle: a deterministic fixed-timestep loop in float32.
//!
//! All units act on the state at the start of the tick; damage from one
//! tick is summed and applied at the end, so the order units are stored in
//! never decides who strikes first.
//!
//! Exactness. Only IEEE basic operations (+ − × ÷ sqrt), in a fixed order,
//! with no fused multiply-add and no parallel sums, feed the state, so
//! native and WebAssembly builds give bit-identical battles. Mirror
//! symmetry is exact too: positions are kept relative to the arena centre
//! (mirroring is a sign flip on x), starting x is snapped to a 1/1024 grid,
//! and every per-unit sum adds own-team terms first, then enemy terms, each
//! in index order, so both sides add the same numbers in the same order.

use std::cmp::Reverse;
use std::collections::BinaryHeap;

use crate::rules::{Rules, NUM_TYPES};
use crate::terrain::Terrain;

pub const BLUE: u8 = 0;
pub const RED: u8 = 1;
pub const MARCH: u8 = 0;
pub const HOLD: u8 = 1;
/// Starting x is snapped to multiples of 1/GRID.
pub const GRID: f64 = 1024.0;
/// Ticks between flow-field updates (1.5 s).
pub const FLOW_EVERY: u32 = 30;
/// Ticks between "is the straight way blocked?" checks (0.25 s).
pub const SIGHT_EVERY: u32 = 5;
/// Floats per unit in a snapshot.
pub const SNAP_FIELDS: usize = 9;
/// hold_tick of a unit that holds for the whole battle.
pub const FOREVER: u32 = u32::MAX;

/// One unit of a deployment, in arena coordinates.
#[derive(Clone, Copy, Debug)]
pub struct UnitSpec {
    pub utype: u8,
    pub x: f64,
    pub y: f64,
    pub order: u8,
    /// Seconds a HOLD unit holds before it marches; infinite = forever.
    pub hold_time: f64,
}

impl UnitSpec {
    /// From flat rows of 5 values: type, x, y, order, hold_time (inf = forever).
    pub fn from_flat(v: &[f64]) -> Result<Vec<UnitSpec>, String> {
        if !v.len().is_multiple_of(5) {
            return Err("unit rows must have 5 values: type, x, y, order, hold_time".into());
        }
        v.chunks(5)
            .map(|r| {
                let (t, o) = (r[0], r[3]);
                if !(t >= 0.0 && (t as usize) < NUM_TYPES && t.fract() == 0.0) {
                    return Err(format!("unknown unit type {t}"));
                }
                if o != MARCH as f64 && o != HOLD as f64 {
                    return Err(format!("unknown order {o}"));
                }
                if !r[1].is_finite() || !r[2].is_finite() {
                    return Err("unit position must be finite".into());
                }
                if r[4].is_nan() || r[4] < 0.0 {
                    return Err("hold_time must be >= 0 (inf = forever)".into());
                }
                Ok(UnitSpec { utype: t as u8, x: r[1], y: r[2], order: o as u8, hold_time: r[4] })
            })
            .collect()
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Projectile {
    pub x: f32,
    pub y: f32,
    pub target: u32,
    pub damage: f32,
    pub speed: f32,
    pub team: u8,
}

#[derive(Clone, Debug)]
pub struct Battle {
    pub rules: Rules,
    pub terrain: Terrain,
    pub n: usize,
    pub n_blue: usize,
    pub half_w: f32,

    pub team: Vec<u8>,
    pub utype: Vec<u8>,
    pub order: Vec<u8>,
    /// Tick at which a HOLD unit starts to MARCH (FOREVER = never).
    pub hold_tick: Vec<u32>,
    /// Positions, x relative to the arena centre.
    pub x: Vec<f32>,
    pub y: Vec<f32>,
    pub anchor_x: Vec<f32>,
    pub anchor_y: Vec<f32>,
    pub hp: Vec<f32>,
    pub alive: Vec<bool>,
    pub cooldown: Vec<f32>,
    pub target: Vec<i32>,
    pub facing: Vec<f32>,
    /// The straight way to the target is blocked: follow the flow field.
    pub detour: Vec<bool>,
    pub projectiles: Vec<Projectile>,

    pub tick: u32,
    pub stall_ticks: u32,
    /// True once HOLD units were ordered to MARCH to break a stalemate.
    pub stall_broken: bool,
    /// Tick at which the stalemate breaker first fired.
    pub stall_tick: Option<u32>,
    /// Nothing can move or fight any more: a draw.
    pub deadlock: bool,
    pub alive_n: [usize; 2],
    pub damage_dealt: [f64; 2],
    has_timed: bool,

    // Per-team flow field: (tick computed, direction per cell).
    flow: [Option<(u32, Vec<[f32; 2]>)>; 2],
    // Scratch buffers, reused every tick.
    s: Scratch,
}

#[derive(Clone, Debug, Default)]
struct Scratch {
    idx: Vec<usize>,
    tl: Vec<usize>,
    tdist: Vec<f32>,
    dir: Vec<[f32; 2]>,
    cell: Vec<usize>,
    spd: Vec<f32>,
    in_range: Vec<bool>,
    engage: Vec<bool>,
    mv: Vec<[f32; 2]>,
    nx: Vec<f32>,
    ny: Vec<f32>,
    ox: Vec<f32>,
    oy: Vec<f32>,
    incoming: Vec<f32>,
    sources: Vec<bool>,
    dist: Vec<u32>,
    heap: BinaryHeap<Reverse<(u32, u32)>>,
}

impl Battle {
    pub fn new(rules: Rules, terrain: Terrain, blue: &[UnitSpec], red: &[UnitSpec]) -> Result<Battle, String> {
        if terrain.w as f32 != rules.width || terrain.h as f32 != rules.height {
            return Err(format!("terrain is {}×{}, arena is {}×{}", terrain.w, terrain.h, rules.width, rules.height));
        }
        let n = blue.len() + red.len();
        let half_w64 = rules.width as f64 / 2.0;
        let half_w = half_w64 as f32;
        let mut b = Battle {
            n,
            n_blue: blue.len(),
            half_w,
            team: Vec::with_capacity(n),
            utype: Vec::with_capacity(n),
            order: Vec::with_capacity(n),
            hold_tick: Vec::with_capacity(n),
            x: Vec::with_capacity(n),
            y: Vec::with_capacity(n),
            anchor_x: vec![],
            anchor_y: vec![],
            hp: Vec::with_capacity(n),
            alive: vec![true; n],
            cooldown: vec![0.0; n], // everyone can strike as soon as an enemy is in range
            target: vec![-1; n],
            facing: Vec::with_capacity(n),
            detour: vec![false; n],
            projectiles: vec![],
            tick: 0,
            stall_ticks: 0,
            stall_broken: false,
            stall_tick: None,
            deadlock: false,
            alive_n: [blue.len(), red.len()],
            damage_dealt: [0.0; 2],
            has_timed: false,
            flow: [None, None],
            s: Scratch::default(),
            rules,
            terrain,
        };
        for (team, units) in [(BLUE, blue), (RED, red)] {
            for u in units {
                let r = b.rules.radius[u.utype as usize];
                let cx = (((u.x - half_w64) * GRID).round_ties_even() / GRID) as f32;
                b.x.push(cx.max(-half_w + r).min(half_w - r));
                b.y.push((u.y as f32).max(r).min(b.rules.height - r));
                b.team.push(team);
                b.utype.push(u.utype);
                b.order.push(u.order);
                let ht = if u.hold_time.is_finite() {
                    (u.hold_time / b.rules.dt64 - 1e-6).ceil().max(0.0).min((FOREVER - 1) as f64) as u32
                } else {
                    FOREVER
                };
                b.has_timed |= ht != FOREVER;
                b.hold_tick.push(ht);
                b.hp.push(b.rules.hp[u.utype as usize]);
                b.facing.push(if team == BLUE { 0.0 } else { std::f32::consts::PI });
            }
        }
        b.anchor_x = b.x.clone();
        b.anchor_y = b.y.clone();
        Ok(b)
    }

    // ------------------------------------------------------------- state

    pub fn done(&self) -> bool {
        self.tick >= self.rules.max_ticks || self.deadlock || self.alive_n[0] == 0 || self.alive_n[1] == 0
    }

    /// Some(BLUE or RED) for a win, None for a draw or a battle still going.
    pub fn winner(&self) -> Option<u8> {
        if !self.done() {
            return None;
        }
        match (self.alive_n[0] > 0, self.alive_n[1] > 0) {
            (true, false) => Some(BLUE),
            (false, true) => Some(RED),
            _ => None,
        }
    }

    pub fn initial_value(&self, team: u8) -> u32 {
        (0..self.n).filter(|&i| self.team[i] == team).map(|i| self.rules.cost[self.utype[i] as usize]).sum()
    }

    pub fn remaining_value(&self, team: u8) -> u32 {
        (0..self.n)
            .filter(|&i| self.team[i] == team && self.alive[i])
            .map(|i| self.rules.cost[self.utype[i] as usize])
            .sum()
    }

    /// Rows of SNAP_FIELDS floats: x, y (arena coordinates), hp fraction, type,
    /// team, alive, facing, order, seconds of hold left (-1 if not on a timed hold).
    pub fn snapshot_into(&self, out: &mut Vec<f32>) {
        let r = &self.rules;
        for i in 0..self.n {
            let timed = self.order[i] == HOLD && self.hold_tick[i] != FOREVER;
            let hold_left = if timed { self.hold_tick[i].saturating_sub(self.tick) as f32 * r.dt } else { -1.0 };
            out.extend_from_slice(&[
                self.x[i] + self.half_w,
                self.y[i],
                self.hp[i] / r.hp[self.utype[i] as usize],
                self.utype[i] as f32,
                self.team[i] as f32,
                self.alive[i] as u8 as f32,
                self.facing[i],
                self.order[i] as f32,
                hold_left,
            ]);
        }
    }

    /// Rows of 3 floats: x, y (arena coordinates), team.
    pub fn projectile_snapshot_into(&self, out: &mut Vec<f32>) {
        for p in &self.projectiles {
            out.extend_from_slice(&[p.x + self.half_w, p.y, p.team as f32]);
        }
    }

    /// Step up to k ticks (fewer if the battle ends) and pack what the page draws.
    /// A record every `every` ticks and at the end: tick, projectile count p,
    /// the unit snapshot (n × 9), the projectiles (p × 3).
    pub fn run_chunk(&mut self, k: u32, every: u32) -> Vec<f32> {
        let every = every.max(1);
        let mut out = Vec::new();
        for _ in 0..k {
            if self.done() {
                break;
            }
            self.step();
            if self.tick.is_multiple_of(every) || self.done() {
                out.push(self.tick as f32);
                out.push(self.projectiles.len() as f32);
                self.snapshot_into(&mut out);
                self.projectile_snapshot_into(&mut out);
            }
        }
        out
    }

    pub fn run(&mut self) {
        while !self.done() {
            self.step();
        }
    }

    // -------------------------------------------------------------- step

    pub fn step(&mut self) {
        if self.done() {
            return;
        }
        let mut s = std::mem::take(&mut self.s);
        self.step_with(&mut s);
        self.s = s;
    }

    fn step_with(&mut self, s: &mut Scratch) {
        let r = &self.rules;
        let dt = r.dt;
        let obstacles = self.terrain.has_obstacles;

        // Timed holds that have run out become MARCH orders.
        if self.has_timed {
            for i in 0..self.n {
                if self.order[i] == HOLD && self.tick >= self.hold_tick[i] {
                    self.order[i] = MARCH;
                }
            }
        }

        s.idx.clear();
        s.idx.extend((0..self.n).filter(|&i| self.alive[i])); // living blue units come first
        let m = s.idx.len();
        let nb = self.alive_n[BLUE as usize];
        let idx = &s.idx;
        let (x, y) = (&self.x, &self.y);
        let rad = |i: usize| r.radius[self.utype[i] as usize];

        // --- targeting: nearest enemy, edge to edge
        s.tl.clear();
        s.tdist.clear();
        s.dir.clear();
        for k in 0..m {
            let i = idx[k];
            let (px, py, ri) = (x[i], y[i], rad(i));
            let enemies = if k < nb { nb..m } else { 0..nb };
            let mut best = f32::INFINITY;
            let mut bl = enemies.start;
            let (mut bdx, mut bdy, mut bdist) = (0.0f32, 0.0f32, 0.0f32);
            for l in enemies {
                let j = idx[l];
                let dx = x[j] - px;
                let dy = y[j] - py;
                let dist = (dx * dx + dy * dy).sqrt();
                let e = dist - (ri + rad(j));
                if e < best {
                    best = e;
                    bl = l;
                    bdx = dx;
                    bdy = dy;
                    bdist = dist;
                }
            }
            let inv = 1.0 / bdist.max(1e-9);
            s.tl.push(bl);
            s.tdist.push(best);
            s.dir.push([bdx * inv, bdy * inv]);
        }

        // --- per-unit terrain, speed and intended movement
        s.cell.clear();
        s.spd.clear();
        s.in_range.clear();
        s.engage.clear();
        s.mv.clear();
        for k in 0..m {
            let i = idx[k];
            let tg = idx[s.tl[k]];
            self.target[i] = tg as i32;
            let [dxu, dyu] = s.dir[k];
            self.facing[i] = atan2(dyu, dxu); // display only
            let ut = self.utype[i] as usize;
            let c = self.terrain.cell(x[i], y[i]);
            let ground = self.terrain.grid[c] as usize;
            let spd = r.speed[ut] * r.speed_mult[ground][ut] * dt;
            let rng = r.range[ut];
            let in_range = s.tdist[k] <= rng;
            let hold = self.order[i] == HOLD;
            let (tax, tay) = (x[tg] - self.anchor_x[i], y[tg] - self.anchor_y[i]);
            let anchor_edge = (tax * tax + tay * tay).sqrt() - rad(i) - rad(tg);
            let engage = !hold || anchor_edge <= rng + r.hold_leash;
            let step_len = if in_range { 0.0 } else { spd.min(s.tdist[k] - 0.8 * rng) };
            let f = if engage { step_len } else { 0.0 };
            let mut mv = [dxu * f, dyu * f];
            if hold && !engage {
                // HOLD units with nothing to fight walk back to their post.
                let (ax, ay) = (self.anchor_x[i] - x[i], self.anchor_y[i] - y[i]);
                let la = (ax * ax + ay * ay).sqrt();
                let (inv, st) = (la.max(1e-9), spd.min(la));
                mv = [ax / inv * st, ay / inv * st];
            }
            s.cell.push(c);
            s.spd.push(spd);
            s.in_range.push(in_range);
            s.engage.push(engage);
            s.mv.push(mv);
        }

        // --- around obstacles: if the straight line to the target is blocked,
        // follow the team's flow field towards the nearest reachable enemy.
        if obstacles {
            let look = self.tick.is_multiple_of(SIGHT_EVERY);
            for k in 0..m {
                if !(s.engage[k] && !s.in_range[k]) {
                    continue;
                }
                let i = idx[k];
                if look {
                    let tg = idx[s.tl[k]];
                    self.detour[i] = self.terrain.line_blocked(x[i], y[i], x[tg], y[tg]);
                }
                if !self.detour[i] {
                    continue;
                }
                let team = self.team[i] as usize;
                let stale = match &self.flow[team] {
                    Some((t, _)) => self.tick - t >= FLOW_EVERY,
                    None => true,
                };
                if stale {
                    // Distance from the living enemies of `team`.
                    s.sources.clear();
                    s.sources.resize(self.terrain.w * self.terrain.h, false);
                    for j in 0..self.n {
                        if self.alive[j] && self.team[j] as usize != team {
                            s.sources[self.terrain.cell(x[j], y[j])] = true;
                        }
                    }
                    self.terrain.distance_field(&s.sources, &mut s.dist, &mut s.heap);
                    let mut dirs = self.flow[team].take().map(|(_, d)| d).unwrap_or_default();
                    self.terrain.flow_directions(&s.dist, &mut dirs);
                    self.flow[team] = Some((self.tick, dirs));
                }
                let f = self.flow[team].as_ref().unwrap().1[s.cell[k]];
                // No way round (e.g. no bridge): keep walking straight up to the
                // obstacle; ranged units may then be in range.
                if f[0] != 0.0 || f[1] != 0.0 {
                    s.mv[k] = [f[0] * s.spd[k], f[1] * s.spd[k]];
                }
            }
        }

        // --- separation, leash, arena and obstacles: the new positions
        s.nx.clear();
        s.ny.clear();
        let sep = r.separation;
        let mut moved = 0.0f32;
        for k in 0..m {
            let i = idx[k];
            let (px, py, ri, mi) = (x[i], y[i], rad(i), r.mass[self.utype[i] as usize]);
            let ti = self.team[i];
            let (own, enemy) = if k < nb { (0..nb, nb..m) } else { (nb..m, 0..nb) };
            let (mut sx, mut sy) = (0.0f32, 0.0f32);
            // Own team first, then enemies, each in index order.
            for l in own.chain(enemy) {
                if l == k {
                    continue;
                }
                let j = idx[l];
                let dx = x[j] - px;
                let dy = y[j] - py;
                let d2 = dx * dx + dy * dy;
                let reach = ri + rad(j);
                if d2 >= reach * reach * 1.0001 + 1e-6 {
                    continue; // certainly not overlapping
                }
                let dist = d2.sqrt();
                let e = dist - reach;
                if e >= 0.0 || e.is_nan() {
                    continue;
                }
                let mj = r.mass[self.utype[j] as usize];
                let w = -e * mj / (mi + mj);
                let (ux, uy) = if dist < 1e-9 {
                    // Same spot: enemies each step back towards their own side;
                    // teammates split vertically (lower index downwards).
                    if self.team[j] != ti {
                        (if ti == BLUE { 1.0 } else { -1.0 }, 0.0)
                    } else {
                        (0.0, if l > k { 1.0 } else { -1.0 })
                    }
                } else {
                    (dx / dist, dy / dist)
                };
                sx += -w * ux * sep;
                sy += -w * uy * sep;
            }
            let [mx, my] = s.mv[k];
            let mut nx = px + mx + sx;
            let mut ny = py + my + sy;
            if self.order[i] == HOLD {
                let (ox, oy) = (nx - self.anchor_x[i], ny - self.anchor_y[i]);
                let lo = (ox * ox + oy * oy).sqrt();
                if lo > r.hold_leash {
                    nx = self.anchor_x[i] + ox / lo * r.hold_leash;
                    ny = self.anchor_y[i] + oy / lo * r.hold_leash;
                }
            }
            nx = nx.max(-self.half_w + ri).min(self.half_w - ri); // stay in the arena
            ny = ny.max(ri).min(r.height - ri);
            if obstacles && self.terrain.is_blocked(nx, ny) && !self.terrain.blocked[s.cell[k]] {
                // Don't walk into rivers or rocks: slide along them if possible.
                if !self.terrain.is_blocked(nx, py) {
                    ny = py;
                } else if !self.terrain.is_blocked(px, ny) {
                    nx = px;
                } else {
                    nx = px;
                    ny = py;
                }
            }
            moved = moved.max((nx - px).abs()).max((ny - py).abs());
            s.nx.push(nx);
            s.ny.push(ny);
        }
        s.ox.clear();
        s.oy.clear();
        for k in 0..m {
            let i = idx[k];
            s.ox.push(self.x[i]);
            s.oy.push(self.y[i]);
            self.x[i] = s.nx[k];
            self.y[i] = s.ny[k];
        }

        // --- attacks (from where the attacker stood at the start of the tick)
        s.incoming.clear();
        s.incoming.resize(self.n, 0.0);
        for k in 0..m {
            let i = idx[k];
            let ut = self.utype[i] as usize;
            let mut cd = self.cooldown[i] - dt;
            if s.in_range[k] && cd <= 0.0 {
                let tg = idx[s.tl[k]];
                let ground = self.terrain.grid[s.cell[k]] as usize;
                let dmg = r.damage[ut] * r.bonus[ut][self.utype[tg] as usize] * r.dealt_mult[ground][ut];
                if r.ranged[ut] {
                    self.projectiles.push(Projectile {
                        x: s.ox[k], // where the shooter stood at the start of the tick
                        y: s.oy[k],
                        target: tg as u32,
                        damage: dmg,
                        speed: r.proj_speed[ut],
                        team: self.team[i],
                    });
                } else {
                    s.incoming[tg] += dmg;
                    self.damage_dealt[self.team[i] as usize] += dmg as f64;
                }
                cd = r.interval[ut];
            }
            self.cooldown[i] = cd.max(0.0);
        }

        // --- projectiles fly towards the target's current position
        let mut any_proj = false;
        if !self.projectiles.is_empty() {
            let terrain = &self.terrain;
            let (x, y, alive, utype) = (&self.x, &self.y, &self.alive, &self.utype);
            let dealt = &mut self.damage_dealt;
            let incoming = &mut s.incoming;
            self.projectiles.retain_mut(|p| {
                let t = p.target as usize;
                let (vx, vy) = (x[t] - p.x, y[t] - p.y);
                let pd = (vx * vx + vy * vy).sqrt();
                let stride = p.speed * dt;
                if !alive[t] {
                    return false; // fizzles
                }
                if pd <= stride + r.radius[utype[t] as usize] {
                    let landed = p.damage * r.ranged_taken[terrain.at(x[t], y[t]) as usize];
                    incoming[t] += landed;
                    dealt[p.team as usize] += landed as f64;
                    return false;
                }
                let inv = pd.max(1e-9);
                p.x += vx / inv * stride;
                p.y += vy / inv * stride;
                true
            });
            any_proj = !self.projectiles.is_empty();
        }

        // --- resolve damage simultaneously
        let any_damage = s.incoming.iter().any(|&d| d != 0.0);
        if any_damage {
            for i in 0..self.n {
                self.hp[i] -= s.incoming[i];
                self.alive[i] &= self.hp[i] > 0.0;
            }
            let nb_alive = self.alive[..self.n_blue].iter().filter(|&&a| a).count();
            let nr_alive = self.alive[self.n_blue..].iter().filter(|&&a| a).count();
            self.alive_n = [nb_alive, nr_alive];
        }
        self.tick += 1;

        // --- stalemate breaker: e.g. both armies on HOLD, out of each other's reach
        let quiet = moved < 1e-3 && !any_damage && !any_proj;
        self.stall_ticks = if quiet { self.stall_ticks + 1 } else { 0 };
        if r.stall_ticks > 0 && self.stall_ticks >= r.stall_ticks {
            let mut any_hold = false;
            for i in 0..self.n {
                if self.alive[i] && self.order[i] == HOLD {
                    self.order[i] = MARCH;
                    any_hold = true;
                }
            }
            if any_hold {
                if !self.stall_broken {
                    self.stall_tick = Some(self.tick);
                }
                self.stall_broken = true;
            } else {
                self.deadlock = true; // e.g. the armies can't reach each other: a draw
            }
            self.stall_ticks = 0;
        }
    }
}

/// atan2 from basic operations only (error about 1e-6 rad), so it gives
/// the same bits everywhere; libm's atan2 differs between native and WebAssembly.
fn atan2(y: f32, x: f32) -> f32 {
    let (ax, ay) = (x.abs(), y.abs());
    let (lo, hi) = if ax < ay { (ax, ay) } else { (ay, ax) };
    if hi == 0.0 {
        return 0.0;
    }
    let a = lo / hi;
    let s = a * a;
    let mut r = a * (0.999_977_26 + s * (-0.332_623_47 + s * (0.193_543_46 + s * (-0.116_432_87 + s * (0.052_653_32 + s * -0.011_721_2)))));
    if ay > ax {
        r = std::f32::consts::FRAC_PI_2 - r;
    }
    if x < 0.0 {
        r = std::f32::consts::PI - r;
    }
    if y < 0.0 {
        -r
    } else {
        r
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn atan2_is_close_to_libm() {
        for i in 0..3600 {
            let t = i as f32 * 0.1f32.to_radians() - 3.0;
            let (y, x) = (t.sin() * 2.5, t.cos() * 2.5);
            let e = (super::atan2(y, x) - y.atan2(x)).abs();
            assert!(e < 5e-6, "{t} {e}");
        }
    }
}
