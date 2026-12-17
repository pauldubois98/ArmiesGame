//! Python bindings: `armiesgame._core`. Arrays cross as little-endian bytes;
//! the Python side turns them into numpy arrays with `np.frombuffer`.

use armies_core::{battle_from_flat, Battle as CoreBattle};
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;

fn f32_bytes<'py>(py: Python<'py>, v: impl IntoIterator<Item = f32>) -> Bound<'py, PyBytes> {
    let b: Vec<u8> = v.into_iter().flat_map(f32::to_le_bytes).collect();
    PyBytes::new(py, &b)
}

fn u8_bytes<'py>(py: Python<'py>, v: impl IntoIterator<Item = u8>) -> Bound<'py, PyBytes> {
    let b: Vec<u8> = v.into_iter().collect();
    PyBytes::new(py, &b)
}

#[pyclass(module = "armiesgame._core")]
struct Battle {
    b: CoreBattle,
}

#[pymethods]
impl Battle {
    #[new]
    fn new(rules: Vec<f64>, blue: Vec<f64>, red: Vec<f64>, grid: &[u8], w: usize, h: usize) -> PyResult<Self> {
        battle_from_flat(&rules, &blue, &red, grid, w, h).map(|b| Battle { b }).map_err(PyValueError::new_err)
    }

    fn step(&mut self, py: Python<'_>, n: Option<u32>) {
        let n = n.unwrap_or(1);
        let b = &mut self.b;
        py.detach(|| (0..n).for_each(|_| b.step()));
    }

    fn run(&mut self, py: Python<'_>) {
        let b = &mut self.b;
        py.detach(|| b.run());
    }

    fn run_chunk<'py>(&mut self, py: Python<'py>, k: u32, every: u32) -> Bound<'py, PyBytes> {
        let b = &mut self.b;
        let v = py.detach(|| b.run_chunk(k, every));
        f32_bytes(py, v)
    }

    #[getter]
    fn tick(&self) -> u32 {
        self.b.tick
    }
    #[getter]
    fn done(&self) -> bool {
        self.b.done()
    }
    #[getter]
    fn winner(&self) -> Option<u8> {
        self.b.winner()
    }
    #[getter]
    fn deadlock(&self) -> bool {
        self.b.deadlock
    }
    #[getter]
    fn stall_broken(&self) -> bool {
        self.b.stall_broken
    }
    #[getter]
    fn stall_tick(&self) -> Option<u32> {
        self.b.stall_tick
    }
    #[getter]
    fn stall_ticks(&self) -> u32 {
        self.b.stall_ticks
    }
    #[getter]
    fn alive_n(&self) -> (usize, usize) {
        (self.b.alive_n[0], self.b.alive_n[1])
    }
    #[getter]
    fn damage_dealt(&self) -> (f64, f64) {
        (self.b.damage_dealt[0], self.b.damage_dealt[1])
    }
    #[getter]
    fn n_projectiles(&self) -> usize {
        self.b.projectiles.len()
    }

    /// Centre-relative positions, n × 2 float32.
    fn cpos<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        f32_bytes(py, self.b.x.iter().zip(&self.b.y).flat_map(|(&x, &y)| [x, y]))
    }
    fn hp<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        f32_bytes(py, self.b.hp.iter().copied())
    }
    fn cooldown<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        f32_bytes(py, self.b.cooldown.iter().copied())
    }
    fn facing<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        f32_bytes(py, self.b.facing.iter().copied())
    }
    fn alive<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        u8_bytes(py, self.b.alive.iter().map(|&a| a as u8))
    }
    fn order<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        u8_bytes(py, self.b.order.iter().copied())
    }
    fn detour<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        u8_bytes(py, self.b.detour.iter().map(|&a| a as u8))
    }
    /// Projectiles in flight, rows of x, y (centre-relative), target, team as float32.
    fn projectiles<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        f32_bytes(py, self.b.projectiles.iter().flat_map(|p| [p.x, p.y, p.target as f32, p.team as f32]))
    }
    fn snapshot<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        let mut v = Vec::new();
        self.b.snapshot_into(&mut v);
        f32_bytes(py, v)
    }
    fn projectile_snapshot<'py>(&self, py: Python<'py>) -> Bound<'py, PyBytes> {
        let mut v = Vec::new();
        self.b.projectile_snapshot_into(&mut v);
        f32_bytes(py, v)
    }
}

#[pymodule]
fn _core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<Battle>()?;
    m.add("RULES_LEN", armies_core::RULES_LEN)?;
    m.add("SNAP_FIELDS", armies_core::SNAP_FIELDS)?;
    Ok(())
}
