//! Terrain grid: cell lookup, line of walk, distance fields and flow fields.
//!
//! Positions are relative to the arena centre on x, so a mirror image is a
//! sign flip, and every lookup here gives mirrored answers for mirrored
//! positions on a symmetric map.

use std::cmp::Reverse;
use std::collections::BinaryHeap;

use crate::rules::NUM_TERRAINS;

pub const FOREST: u8 = 1;

/// Step cost into a cell, orthogonal and diagonal (×1.5), in integers so
/// distances are exact on every platform. Twice the Python version's costs
/// (plain 2, forest 3); directions are the same.
const ORTHO_COST: [u32; NUM_TERRAINS] = [4, 6, 0, 4, 0];
const DIAG_COST: [u32; NUM_TERRAINS] = [6, 9, 0, 6, 0];
pub const UNREACHABLE: u32 = u32::MAX;

const NEIGHBOURS: [(i32, i32); 8] = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)];

#[derive(Clone, Debug)]
pub struct Terrain {
    pub w: usize,
    pub h: usize,
    /// grid[ix * h + iy] is the terrain of the cell [ix, ix+1) × [iy, iy+1).
    pub grid: Vec<u8>,
    pub blocked: Vec<bool>,
    pub has_obstacles: bool,
}

impl Terrain {
    pub fn new(grid: Vec<u8>, w: usize, h: usize, impassable: &[bool; NUM_TERRAINS]) -> Result<Terrain, String> {
        if grid.len() != w * h {
            return Err(format!("terrain has {} cells, expected {}×{}", grid.len(), w, h));
        }
        if !w.is_multiple_of(2) || w == 0 || h == 0 {
            return Err("terrain width must be even and both sides non-zero".into());
        }
        if let Some(&g) = grid.iter().find(|&&g| g as usize >= NUM_TERRAINS) {
            return Err(format!("unknown terrain type {g}"));
        }
        let blocked: Vec<bool> = grid.iter().map(|&g| impassable[g as usize]).collect();
        let has_obstacles = blocked.iter().any(|&b| b);
        Ok(Terrain { w, h, grid, blocked, has_obstacles })
    }

    /// Cell of a centre-relative position, clipped to the grid.
    ///
    /// x is floored symmetrically (by its absolute value), so a position and
    /// its mirror image land in mirrored cells.
    #[inline]
    pub fn cell(&self, x: f32, y: f32) -> usize {
        let half = (self.w / 2) as i32;
        let ax = x.abs() as i32; // truncation of |x| = floor
        let ix = if x.is_sign_negative() { half - 1 - ax } else { half + ax };
        let ix = ix.clamp(0, self.w as i32 - 1) as usize;
        let iy = (y as i32).clamp(0, self.h as i32 - 1) as usize; // y >= 0 inside the arena
        ix * self.h + iy
    }

    #[inline]
    pub fn at(&self, x: f32, y: f32) -> u8 {
        self.grid[self.cell(x, y)]
    }

    #[inline]
    pub fn is_blocked(&self, x: f32, y: f32) -> bool {
        self.blocked[self.cell(x, y)]
    }

    /// Does the segment a → b cross an impassable cell? Sampled every half cell or less.
    pub fn line_blocked(&self, ax: f32, ay: f32, bx: f32, by: f32) -> bool {
        let dx = bx - ax;
        let dy = by - ay;
        let len = (dx * dx + dy * dy).sqrt();
        let k = (len / 0.5).ceil() as u32 + 1;
        let kf = k as f32;
        (0..=k).any(|i| {
            let t = i as f32 / kf;
            self.is_blocked(ax + dx * t, ay + dy * t)
        })
    }

    /// Walking cost from every cell to the nearest source cell (Dijkstra,
    /// integer costs, so exact). Paths never enter impassable cells.
    pub fn distance_field(&self, sources: &[bool], dist: &mut Vec<u32>, heap: &mut BinaryHeap<Reverse<(u32, u32)>>) {
        let (w, h) = (self.w as i32, self.h as i32);
        dist.clear();
        dist.resize(self.w * self.h, UNREACHABLE);
        heap.clear();
        for (c, &s) in sources.iter().enumerate() {
            if s && !self.blocked[c] {
                dist[c] = 0;
                heap.push(Reverse((0, c as u32)));
            }
        }
        while let Some(Reverse((d, c))) = heap.pop() {
            let c = c as usize;
            if d > dist[c] {
                continue;
            }
            let (ix, iy) = ((c / self.h) as i32, (c % self.h) as i32);
            for &(ddx, ddy) in &NEIGHBOURS {
                let (nx, ny) = (ix + ddx, iy + ddy);
                if nx < 0 || ny < 0 || nx >= w || ny >= h {
                    continue;
                }
                let nc = nx as usize * self.h + ny as usize;
                if self.blocked[nc] {
                    continue;
                }
                let g = self.grid[nc] as usize;
                let nd = d + if ddx != 0 && ddy != 0 { DIAG_COST[g] } else { ORTHO_COST[g] };
                if nd < dist[nc] {
                    dist[nc] = nd;
                    heap.push(Reverse((nd, nc as u32)));
                }
            }
        }
    }

    /// Unit direction downhill on a distance field for every cell; zero if stuck.
    ///
    /// Each neighbour pulls in proportion to how much closer it is. Left and
    /// right pulls are summed separately and in the same order so the result
    /// is exactly mirror-symmetric.
    pub fn flow_directions(&self, dist: &[u32], out: &mut Vec<[f32; 2]>) {
        let (w, h) = (self.w as i32, self.h as i32);
        let diag = 0.5f32.sqrt();
        out.clear();
        out.resize(self.w * self.h, [0.0, 0.0]);
        for ix in 0..w {
            for iy in 0..h {
                let c = (ix * h + iy) as usize;
                let d = dist[c];
                if d == UNREACHABLE {
                    continue;
                }
                let gain = |ddx: i32, ddy: i32| -> f32 {
                    let (nx, ny) = (ix + ddx, iy + ddy);
                    if nx < 0 || ny < 0 || nx >= w || ny >= h {
                        return 0.0;
                    }
                    let dn = dist[(nx * h + ny) as usize];
                    if dn == UNREACHABLE || dn >= d {
                        return 0.0;
                    }
                    let g = (d - dn) as f32;
                    if ddx != 0 && ddy != 0 {
                        g * diag
                    } else {
                        g
                    }
                };
                let right = (gain(1, -1) + gain(1, 1)) + gain(1, 0);
                let left = (gain(-1, -1) + gain(-1, 1)) + gain(-1, 0);
                let down = (gain(-1, 1) + gain(1, 1)) + gain(0, 1);
                let up = (gain(-1, -1) + gain(1, -1)) + gain(0, -1);
                let vx = right - left;
                let vy = down - up;
                let n = (vx * vx + vy * vy).sqrt();
                if n > 0.0 {
                    out[c] = [vx / n, vy / n];
                }
            }
        }
    }
}
